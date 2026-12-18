from typing import (
    Any,
    AsyncIterator,
    Iterable,
    Iterator,
    Optional,
    Sequence,
)

import asyncio
import contextlib
import itertools
import logging
import os
import sqlite3

from os.path import dirname, join

import aiosqlite

logger: logging.Logger = logging.getLogger(__name__)

SCHEMA = join(dirname(__file__), "schema", "tables.sql")

# columns added to a table after it first shipped: CREATE TABLE IF NOT
# EXISTS leaves an existing table alone, so these are added on connect
ADDED_COLUMNS: dict[str, dict[str, str]] = {}

# how long a statement waits for another connection's lock, in milliseconds
BUSY_TIMEOUT = 5000

# rows removed per statement when pruning, so writes are never held up long
PRUNE_BATCH = 5000

Parameters = Sequence[Any]


class Database:
    """
    SQLite wrapper with one writer and a few readers.

    Every write goes through a single connection, one at a time, and is
    committed before it returns. Reads are spread over separate read-only
    connections when SQLite supports write-ahead logging.
    """

    def __init__(self, db_path: str, readers: int = 4) -> None:
        self.db_path = db_path
        self.readers = readers
        self._writer: Optional[aiosqlite.Connection] = None
        self._readers: list[aiosqlite.Connection] = []
        self._next: Iterator[aiosqlite.Connection] = iter(())
        self._lock = asyncio.Lock()

    @property
    def connected(self) -> bool:
        return self._writer is not None

    async def connect(self) -> None:
        """
        Open the connections and bring the schema up to date
        """
        if self._writer is not None:
            return

        db_dir = dirname(self.db_path)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)

        writer = await aiosqlite.connect(self.db_path)
        writer.row_factory = aiosqlite.Row
        try:
            wal = await self._configure(writer)
            await self._migrate(writer)
        except BaseException:
            await writer.close()
            raise

        # without the write-ahead log a reader would block the writer,
        # so reads share the one connection instead
        readers = []
        if wal and self.db_path != ":memory:":
            try:
                for _ in range(self.readers):
                    reader = await aiosqlite.connect(self.db_path)
                    reader.row_factory = aiosqlite.Row
                    readers.append(reader)
                    await reader.execute(
                        f"PRAGMA busy_timeout = {BUSY_TIMEOUT}",
                    )
                    await reader.execute("PRAGMA query_only = ON")
                    await reader.execute("PRAGMA cache_size = -16000")
            except BaseException:
                for reader in readers:
                    await reader.close()
                await writer.close()
                raise

        self._writer = writer
        self._readers = readers
        self._next = itertools.cycle(readers or [writer])

    async def _configure(self, conn: aiosqlite.Connection) -> bool:
        """
        Tune the writer. Returns whether the write-ahead log is in use.
        """
        await conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT}")
        await conn.execute("PRAGMA foreign_keys = ON")
        await conn.execute("PRAGMA temp_store = MEMORY")
        await conn.execute("PRAGMA cache_size = -64000")

        try:
            async with conn.execute("PRAGMA journal_mode = WAL") as cursor:
                row = await cursor.fetchone()
        except sqlite3.OperationalError as e:
            row = None
            logger.warning(f"could not turn on the write-ahead log: {e}")

        wal = bool(row) and str(row[0]).lower() == "wal"
        if wal:
            # safe with the write-ahead log, and saves a sync on every commit
            await conn.execute("PRAGMA synchronous = NORMAL")
            await conn.execute("PRAGMA journal_size_limit = 67108864")
        elif self.db_path != ":memory:":
            logger.warning(
                "the database is not using the write-ahead log, "
                "reads and writes will wait on each other",
            )

        return wal

    async def _migrate(self, conn: aiosqlite.Connection) -> None:
        with open(SCHEMA, encoding="utf-8") as file:
            await conn.executescript(file.read())

        for table, columns in ADDED_COLUMNS.items():
            async with conn.execute(f"PRAGMA table_info({table})") as cursor:
                existing = {row[1] for row in await cursor.fetchall()}

            for name, definition in columns.items():
                if name not in existing:
                    await conn.execute(
                        f"ALTER TABLE {table} ADD COLUMN {name} {definition}",
                    )

        await conn.commit()

    def _reader(self) -> aiosqlite.Connection:
        if self._writer is None:
            raise RuntimeError("the database is not connected")

        return next(self._next)

    #
    # Writing
    #

    @contextlib.asynccontextmanager
    async def transaction(self) -> AsyncIterator[aiosqlite.Connection]:
        """
        Run several statements as one: all of them are kept, or none

            async with db.transaction() as conn:
                await conn.execute(...)
                await conn.execute(...)
        """
        if self._writer is None:
            raise RuntimeError("the database is not connected")

        async with self._lock:
            try:
                yield self._writer
            except BaseException:
                await self._writer.rollback()
                raise
            else:
                await self._writer.commit()

    async def execute(
        self,
        query: str,
        params: Parameters = (),
    ) -> aiosqlite.Cursor:
        """Execute a query and commit"""
        async with self.transaction() as conn:
            return await conn.execute(query, params)

    async def executemany(
        self,
        query: str,
        params: Iterable[Parameters],
    ) -> aiosqlite.Cursor:
        """Execute a query once per set of parameters and commit"""
        async with self.transaction() as conn:
            return await conn.executemany(query, params)

    async def prune(self, table: str, where: str, params: Parameters) -> int:
        """
        Delete the matching rows a batch at a time, letting other writes
        in between. Returns how many rows were removed.

        `table` and `where` are written by the caller, never by a member.
        """
        removed = 0
        while True:
            cursor = await self.execute(
                f"""
                DELETE FROM {table}
                WHERE rowid IN (
                    SELECT rowid
                    FROM {table}
                    WHERE {where}
                    LIMIT {PRUNE_BATCH}
                )
                """,
                params,
            )
            removed += cursor.rowcount
            if cursor.rowcount < PRUNE_BATCH:
                return removed

            await asyncio.sleep(0)

    async def optimize(self) -> None:
        """
        Keep the query planner's statistics fresh and the log file small
        """
        if self._writer is None:
            return

        async with self._lock:
            await self._writer.execute("PRAGMA optimize")
            await self._writer.execute("PRAGMA wal_checkpoint(PASSIVE)")

    #
    # Reading
    #

    async def fetchone(
        self,
        query: str,
        params: Parameters = (),
    ) -> Optional[sqlite3.Row]:
        """Execute a query and fetch one result"""
        async with self._reader().execute(query, params) as cursor:
            return await cursor.fetchone()

    async def fetchall(
        self,
        query: str,
        params: Parameters = (),
    ) -> list[sqlite3.Row]:
        """Execute a query and fetch all results"""
        async with self._reader().execute(query, params) as cursor:
            return list(await cursor.fetchall())

    async def close(self) -> None:
        """Close every connection"""
        writer, readers = self._writer, self._readers
        self._writer, self._readers, self._next = None, [], iter(())

        for reader in readers:
            await reader.close()

        if writer:
            try:
                await writer.execute("PRAGMA optimize")
            except sqlite3.Error:
                pass

            await writer.close()
