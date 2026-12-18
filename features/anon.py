from typing import Literal

import asyncio
import logging

from collections import defaultdict

import aiohttp
import discord

from discord.ext import commands

from bot import Bot
from config import Settings
from helpers.context import Context
from helpers.queue import ChannelQueue
from helpers.stamp import stamp
from helpers.webhooks import AnonWebhooks, Channel

RelayQueue = ChannelQueue[discord.Message, discord.WebhookMessage]

logger = logging.getLogger(__name__)
RELAY_ERRORS = (
    discord.HTTPException,
    aiohttp.ClientError,
    OSError,
    asyncio.TimeoutError,
)


def parent_channel(channel: discord.abc.Messageable) -> Channel | None:
    if isinstance(channel, discord.Thread):
        return channel.parent
    if isinstance(channel, discord.TextChannel):
        return channel
    return None


class Anon(commands.Cog):
    def __init__(self, bot: Bot) -> None:
        self.bot = bot
        self.db = bot.db
        self.hooks = AnonWebhooks(bot)
        self.locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
        self.workers = asyncio.Semaphore(Settings.relay_concurrency)
        self.queues: dict[int, RelayQueue] = {}
        self.pending: set[int] = set()
        self.exempt: dict[int, set[int]] = defaultdict(set)

    def new_queue(self) -> RelayQueue:
        return RelayQueue(
            self.repost,
            self.delete_original,
            capacity=Settings.relay_queue_size,
            workers=self.workers,
        )

    async def cog_unload(self) -> None:
        queues = list(self.queues.values())
        self.queues.clear()
        await asyncio.gather(*(queue.close() for queue in queues))

    async def cog_load(self) -> None:
        rows = await self.db.fetchall("SELECT guild_id FROM anon")
        self.queues = {row[0]: self.new_queue() for row in rows}
        for guild_id, target_id in await self.db.fetchall(
            "SELECT guild_id, target_id FROM anon_whitelist",
        ):
            self.exempt[guild_id].add(target_id)

    @commands.group(
        name="anon",
        aliases=["anonymous"],
        invoke_without_command=True,
        ignore_extra=False,
    )
    @commands.has_guild_permissions(administrator=True)
    async def anon(
        self,
        context: Context,
        enabled: Literal["on", "off"] = "on",
    ) -> None:
        """Enable or disable webhook reposts for this server."""
        guild_id = context.guild.id
        async with self.locks[guild_id]:
            if enabled == "off":
                await self.db.execute(
                    "DELETE FROM anon WHERE guild_id = ?",
                    (guild_id,),
                )
                queue = self.queues.pop(guild_id, None)
                if queue:
                    await queue.close()
                failed = await self.hooks.remove_all(guild_id)
                reply = "Webhook reposts are off for this server."
                if failed:
                    reply += (
                        f" I couldn't remove {failed} webhook(s)."
                        " Check Manage Webhooks and run this command again."
                    )
            else:
                channel = parent_channel(context.channel)
                if channel is None:
                    await context.error("Run this in a server text channel.")
                    return

                perms = context.channel.permissions_for(context.guild.me)
                if not (perms.manage_messages and perms.manage_webhooks):
                    await context.error(
                        "I need Manage Messages and Manage Webhooks here.",
                    )
                    return

                if guild_id not in self.queues:
                    await self.hooks.get(channel)
                    await self.db.execute(
                        "INSERT OR IGNORE INTO anon (guild_id) VALUES (?)",
                        (guild_id,),
                    )
                    self.queues[guild_id] = self.new_queue()
                reply = (
                    "Webhook reposts are on in eligible server channels."
                    " Each repost shows the sender's display name and avatar."
                )
        await context.send(reply)

    @anon.group(
        name="whitelist",
        aliases=["wl"],
        invoke_without_command=True,
    )
    @commands.has_guild_permissions(administrator=True)
    async def anon_whitelist(self, context: Context) -> None:
        """Manage members and roles whose messages stay unchanged."""
        name = f"{context.clean_prefix}anon whitelist"
        await context.send(
            f"Use `{name} add <member or role>`, "
            f"`{name} remove <member or role>` or `{name} list`.",
        )

    @anon_whitelist.command(name="add")
    @commands.has_guild_permissions(administrator=True)
    async def anon_whitelist_add(
        self,
        context: Context,
        *,
        target: discord.Role | discord.Member,
    ) -> None:
        """Exempt a member or everyone with a role."""
        guild_id = context.guild.id
        cursor = await self.db.execute(
            """
            INSERT OR IGNORE INTO anon_whitelist
                (guild_id, target_id, kind, added_by)
            VALUES (?, ?, ?, ?)
            """,
            (
                guild_id,
                target.id,
                "role" if isinstance(target, discord.Role) else "user",
                context.author.id,
            ),
        )
        self.exempt[guild_id].add(target.id)
        if cursor.rowcount:
            await context.confirm("Added to the whitelist.")
        else:
            await context.warn("Already on the whitelist.")

    @anon_whitelist.command(name="remove")
    @commands.has_guild_permissions(administrator=True)
    async def anon_whitelist_remove(
        self,
        context: Context,
        *,
        target: discord.Role | discord.Member,
    ) -> None:
        """Remove a member or role exemption."""
        guild_id = context.guild.id
        cursor = await self.db.execute(
            """
            DELETE FROM anon_whitelist
            WHERE guild_id = ? AND target_id = ?
            """,
            (guild_id, target.id),
        )
        self.exempt[guild_id].discard(target.id)
        if cursor.rowcount:
            await context.confirm("Removed from the whitelist.")
        else:
            await context.warn("That member or role isn't on the whitelist.")

    @anon_whitelist.command(name="list")
    @commands.has_guild_permissions(administrator=True)
    async def anon_whitelist_list(self, context: Context) -> None:
        """List exempt members and roles."""
        rows = await self.db.fetchall(
            """
            SELECT target_id, kind, added_by, created_at
            FROM anon_whitelist
            WHERE guild_id = ?
            ORDER BY created_at DESC, rowid DESC
            """,
            (context.guild.id,),
        )
        await context.paginate(
            [
                f"<@{'&' if kind == 'role' else ''}{target}> "
                f"added by <@{author}> {stamp(created)}"
                for target, kind, author, created in rows
            ],
            title="Anon Whitelist",
            empty="Nobody is whitelisted.",
        )

    @commands.Cog.listener()
    async def on_webhooks_update(self, channel: Channel) -> None:
        self.hooks.cache.pop(channel.id, None)

    @commands.Cog.listener()
    async def on_raw_message_delete(
        self,
        event: discord.RawMessageDeleteEvent,
    ) -> None:
        self.pending.discard(event.message_id)

    @commands.Cog.listener()
    async def on_raw_bulk_message_delete(
        self,
        event: discord.RawBulkMessageDeleteEvent,
    ) -> None:
        self.pending.difference_update(event.message_ids)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        """Replace ordinary messages in place after a confirmed repost."""
        if (
            not message.guild
            or message.guild.id not in self.queues
            or message.author.bot
            or message.webhook_id
            or message.type
            not in (discord.MessageType.default, discord.MessageType.reply)
            or not isinstance(message.author, discord.Member)
        ):
            return

        # Leave messages intact if a webhook cannot reproduce their content.
        if (
            not (message.content or message.attachments)
            or len(message.content) > 2000
            or message.stickers
            or message.poll
            or message.flags.voice
            or getattr(message, "message_snapshots", None)
            or (
                isinstance(message.channel, discord.Thread)
                and message.id == message.channel.id
            )
        ):
            return

        channel = parent_channel(message.channel)
        if channel is None or message.id in self.pending:
            return

        queue = self.queues[message.guild.id]
        self.pending.add(message.id)
        try:
            if not await queue.submit(channel.id, message):
                logger.debug("Skipped queued relay in channel %s", channel.id)
        except RELAY_ERRORS as error:
            # Network exceptions can contain a webhook token in the URL.
            logger.warning(
                "Webhook relay failed in channel %s (%s)",
                message.channel.id,
                type(error).__name__,
            )
        finally:
            self.pending.discard(message.id)

    async def repost(
        self,
        message: discord.Message,
    ) -> discord.WebhookMessage | None:
        """Check current permissions and exemptions once our turn arrives."""
        channel = parent_channel(message.channel)
        if (
            channel is None
            or not message.guild.me
            or message.id not in self.pending
        ):
            return

        guild_id = message.guild.id
        exempt = self.exempt[guild_id]
        if message.author.id in exempt or any(
            role.id in exempt for role in message.author.roles
        ):
            return

        perms = message.channel.permissions_for(message.guild.me)
        if not (perms.manage_webhooks and perms.manage_messages):
            return
        if (await self.bot.get_context(message)).valid:
            return

        return await self.hooks.send(channel, message)

    @staticmethod
    async def delete_original(
        message: discord.Message,
        copy: discord.WebhookMessage,
    ) -> None:
        try:
            await message.delete()
        except (discord.Forbidden, discord.NotFound):
            # Avoid leaving a duplicate if the original could not be removed.
            await copy.delete()
            raise


async def setup(bot: Bot) -> None:
    await bot.add_cog(Anon(bot))
