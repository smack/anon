import logging

from contextlib import ExitStack

import discord

from bot import Bot

logger = logging.getLogger(__name__)
Channel = discord.TextChannel | discord.ForumChannel


class AnonWebhooks:
    """Keep webhook tokens in memory and persist only the IDs we created."""

    def __init__(self, bot: Bot) -> None:
        self.bot = bot
        self.cache: dict[int, discord.Webhook] = {}

    async def get(self, channel: Channel) -> discord.Webhook:
        if channel.id in self.cache:
            return self.cache[channel.id]

        key = (channel.guild.id, channel.id)
        row = await self.bot.db.fetchone(
            """
            SELECT webhook_id FROM anon_webhooks
            WHERE guild_id = ? AND channel_id = ?
            """,
            key,
        )
        if row:
            try:
                hook = await self.bot.fetch_webhook(row[0])
            except discord.NotFound:
                pass
            else:
                if hook.channel_id == channel.id and hook.token:
                    self.cache[channel.id] = hook
                    return hook

        hook = await channel.create_webhook(
            name="Message Relay",
            reason="Webhook reposts enabled",
        )
        try:
            await self.bot.db.execute(
                """
                INSERT INTO anon_webhooks (guild_id, channel_id, webhook_id)
                VALUES (?, ?, ?)
                ON CONFLICT(guild_id, channel_id)
                DO UPDATE SET webhook_id = excluded.webhook_id
                """,
                (*key, hook.id),
            )
        except Exception:
            await hook.delete(reason="Failed to save anonymous webhook")
            raise

        self.cache[channel.id] = hook
        return hook

    async def send(
        self,
        channel: Channel,
        message: discord.Message,
    ) -> discord.WebhookMessage | None:
        hook = await self.get(channel)
        try:
            return await self._send(message, hook)
        except discord.NotFound as error:
            # Retry a missing webhook once, never an ambiguous send.
            if error.code != 10015:
                raise
            self.cache.pop(channel.id, None)
            return await self._send(message, await self.get(channel))

    async def _send(
        self,
        message: discord.Message,
        hook: discord.Webhook,
    ) -> discord.WebhookMessage | None:
        destination = {}
        if isinstance(message.channel, discord.Thread):
            destination["thread"] = message.channel
        with ExitStack() as stack:
            files = []
            for attachment in message.attachments:
                file = await attachment.to_file(
                    spoiler=attachment.is_spoiler(),
                )
                stack.callback(file.close)
                files.append(file)

            copy = await hook.send(
                content=message.content or None,
                username=message.author.display_name,
                avatar_url=message.author.display_avatar.url,
                allowed_mentions=discord.AllowedMentions(
                    users=True,
                    roles=False,
                    everyone=False,
                    replied_user=False,
                ),
                files=files,
                wait=True,
                silent=True,
                suppress_embeds=message.flags.suppress_embeds,
                **destination,
            )

        if copy.channel.id != message.channel.id:
            # The webhook was moved while the message was in flight.
            self.cache.pop(hook.channel_id, None)
            await copy.delete()
            return

        return copy

    async def remove_all(self, guild_id: int) -> int:
        """Return the number of webhooks still awaiting cleanup."""
        rows = await self.bot.db.fetchall(
            """
            SELECT channel_id, webhook_id FROM anon_webhooks
            WHERE guild_id = ?
            """,
            (guild_id,),
        )
        failed = 0
        for channel_id, webhook_id in rows:
            hook = self.cache.pop(channel_id, None)
            try:
                if hook is None or hook.id != webhook_id:
                    hook = await self.bot.fetch_webhook(webhook_id)
                await hook.delete(reason="Webhook reposts disabled")
            except discord.NotFound:
                pass
            except discord.HTTPException:
                logger.warning("Could not remove webhook %s", webhook_id)
                failed += 1
                continue
            await self.bot.db.execute(
                """
                DELETE FROM anon_webhooks
                WHERE guild_id = ? AND channel_id = ?
                """,
                (guild_id, channel_id),
            )
        return failed
