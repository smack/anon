import logging

import discord

from discord.ext import commands

from config import Settings
from helpers.context import Context
from helpers.database import Database

logger = logging.getLogger(__name__)


async def get_prefix(bot: "Bot", message: discord.Message) -> list[str]:
    prefix = await bot.guild_prefix(message)
    return commands.when_mentioned_or(prefix)(bot, message)


class Bot(commands.AutoShardedBot):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        intents.message_content = True

        super().__init__(
            command_prefix=get_prefix,
            allowed_mentions=discord.AllowedMentions(
                roles=False,
                everyone=False,
                users=True,
            ),
            intents=intents,
            help_command=None,
        )
        self.db = Database(Settings.db_path)
        self.prefixes: dict[int, str] = {}

    async def guild_prefix(self, message: discord.Message) -> str:
        if message.guild is None:
            return Settings.default_prefix
        return await self.prefix_for(message.guild.id)

    async def prefix_for(self, guild_id: int) -> str:
        if guild_id not in self.prefixes:
            row = await self.db.fetchone(
                "SELECT prefix FROM prefixes WHERE guild_id = ?",
                (guild_id,),
            )
            self.prefixes[guild_id] = (
                row[0] if row else Settings.default_prefix
            )
        return self.prefixes[guild_id]

    async def set_prefix(self, guild_id: int, prefix: str | None) -> None:
        """Store a server prefix or pass None to restore the default."""
        if prefix:
            await self.db.execute(
                """
                INSERT INTO prefixes (guild_id, prefix) VALUES (?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET prefix = excluded.prefix
                """,
                (guild_id, prefix),
            )
        else:
            await self.db.execute(
                "DELETE FROM prefixes WHERE guild_id = ?",
                (guild_id,),
            )
        self.prefixes[guild_id] = prefix or Settings.default_prefix

    async def on_guild_remove(self, guild: discord.Guild) -> None:
        self.prefixes.pop(guild.id, None)

    async def get_context(
        self,
        origin: discord.Message | discord.Interaction,
        *,
        cls: type[Context] = Context,
    ) -> Context:
        return await super().get_context(origin, cls=cls)

    async def setup_hook(self) -> None:
        await self.db.connect()
        for feature in Settings.features:
            await self.load_extension(f"features.{feature}")
            logger.info("Loaded %s", feature)

    async def close(self) -> None:
        try:
            await super().close()
        finally:
            await self.db.close()

    async def on_ready(self) -> None:
        logger.info("Logged in as %s", self.user)

    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot:
            return

        if self.user and message.content.strip() in (
            self.user.mention,
            f"<@!{self.user.id}>",
        ):
            try:
                await message.channel.send(
                    f"my prefix here is `{await self.guild_prefix(message)}`",
                )
            except discord.HTTPException:
                pass
            return

        await self.process_commands(message)

    async def on_command_error(
        self,
        context: commands.Context,
        exception: commands.CommandError,
    ) -> None:
        if context.command and context.command.has_error_handler():
            return
        if context.cog and context.cog.has_error_handler():
            return

        if isinstance(
            exception,
            (
                commands.CommandNotFound,
                commands.DisabledCommand,
                commands.NotOwner,
            ),
        ):
            return

        if isinstance(exception, commands.CommandOnCooldown):
            reply = f"slow down, try again in {exception.retry_after:.1f}s"
        elif isinstance(
            exception,
            (
                commands.UserInputError,
                commands.CheckFailure,
                commands.MaxConcurrencyReached,
            ),
        ):
            reply = str(exception)
        else:
            original = getattr(exception, "original", exception)
            if isinstance(original, discord.Forbidden):
                reply = "i don't have the permissions to do that"
            else:
                logger.error(
                    "Command %s failed",
                    context.command,
                    exc_info=original,
                )
                reply = "something went wrong while running this command"

        try:
            await context.send(reply, ephemeral=True)
        except discord.HTTPException:
            pass
