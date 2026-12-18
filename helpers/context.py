from typing import Optional, Sequence

import discord

from discord.ext.commands import Context as DiscordContext

import config

from helpers.paginator import Paginator, chunk


class Context(DiscordContext):
    """Feedback helpers for prefix and slash commands."""

    async def _feedback(
        self,
        message: Optional[str],
        emoji: Optional[str],
    ) -> Optional[discord.Message]:
        if message:
            return await self.send(f"{emoji} {message}" if emoji else message)

        if not emoji:
            return None

        # A slash invocation has no user message to react to.
        if self.interaction:
            return await self.send(emoji, ephemeral=True)

        await self.message.add_reaction(emoji)

    async def confirm(
        self,
        message: Optional[str] = None,
        emoji: Optional[str] = config.Emoji.Context.success,
    ) -> Optional[discord.Message]:
        return await self._feedback(message, emoji)

    async def error(
        self,
        message: Optional[str] = None,
        emoji: Optional[str] = config.Emoji.Context.error,
    ) -> Optional[discord.Message]:
        return await self._feedback(message, emoji)

    async def warn(
        self,
        message: Optional[str] = None,
        emoji: Optional[str] = config.Emoji.Context.warning,
    ) -> Optional[discord.Message]:
        return await self._feedback(message, emoji)

    async def paginate(
        self,
        lines: Sequence[str],
        *,
        title: Optional[str] = None,
        empty: str = "nothing to show",
        per_page: int = 10,
    ) -> Optional[discord.Message]:
        """
        Send a list a page at a time, with buttons to turn the pages
        """
        if not lines:
            return await self.send(empty)

        return await Paginator(
            chunk(lines, title=title, per_page=per_page),
            self.author,
        ).start(self)
