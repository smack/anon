"""Bounded FIFO processing for events that already have an asyncio task."""

from typing import Awaitable, Callable, Generic, TypeVar

import asyncio

from collections import defaultdict
from dataclasses import dataclass, field

Item = TypeVar("Item")
Result = TypeVar("Result")


@dataclass
class _Channel:
    # asyncio.Lock wakes waiters in arrival order.
    turn: asyncio.Lock = field(default_factory=asyncio.Lock)
    pending: int = 0


class ChannelQueue(Generic[Item, Result]):
    """Serialize work per channel, then finish each item independently.

    Callers await their own item, so cancellation and exceptions stay with
    the event that submitted it. Capacity includes unfinished follow-up work.
    """

    def __init__(
        self,
        process: Callable[[Item], Awaitable[Result | None]],
        finish: Callable[[Item, Result], Awaitable[None]],
        *,
        capacity: int,
        workers: asyncio.Semaphore,
    ) -> None:
        if capacity < 1:
            raise ValueError("Queue capacity must be positive")
        self._process = process
        self._finish = finish
        self._capacity = capacity
        self._workers = workers
        self._channels: dict[int, _Channel] = defaultdict(_Channel)
        self._closed = False
        self._idle = asyncio.Event()
        self._idle.set()

    async def submit(self, channel_id: int, item: Item) -> bool:
        """Return False immediately when closed or at capacity."""
        if self._closed:
            return False

        channel = self._channels[channel_id]
        if channel.pending >= self._capacity:
            return False

        channel.pending += 1
        self._idle.clear()
        try:
            async with channel.turn:
                if self._closed:
                    return False
                async with self._workers:
                    if self._closed:
                        return False
                    result = await self._process(item)

            # A slow follow-up must not hold the next item's turn.
            if result is not None:
                await self._finish(item, result)
            return True
        finally:
            channel.pending -= 1
            if not channel.pending:
                del self._channels[channel_id]
            if not self._channels:
                self._idle.set()

    async def close(self) -> None:
        """Skip waiting items and let active work finish before cleanup."""
        self._closed = True
        await self._idle.wait()
