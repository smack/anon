import logging

from discord.ext import commands

from bot import Bot
from helpers.context import Context

logger = logging.getLogger(__name__)


class Developer(commands.Cog):
    def __init__(self, bot: Bot) -> None:
        self.bot = bot

    async def cog_check(self, context: Context) -> bool:
        if not await self.bot.is_owner(context.author):
            raise commands.NotOwner()
        return True

    @commands.group(
        name="developer",
        aliases=["dev"],
        invoke_without_command=True,
        hidden=True,
    )
    async def developer(self, context: Context) -> None:
        await context.send("use `dev reload [feature]` or `dev sync`")

    @developer.command(name="reload", aliases=["rl"])
    async def reload(
        self,
        context: Context,
        feature: str | None = None,
    ) -> None:
        """Reload a feature or all loaded features."""
        names = (
            [f"features.{feature}"] if feature else list(self.bot.extensions)
        )
        for name in names:
            try:
                await self.bot.reload_extension(name)
            except commands.ExtensionError:
                logger.exception("Could not reload %s", name)
                await context.error(
                    f"failed to reload `{name}`, check the log",
                )
                return

        await context.confirm(f"reloaded **{len(names)}** feature(s)")

    @developer.command(name="sync")
    async def sync(self, context: Context) -> None:
        """Publish the current global slash commands to Discord."""
        synced = await self.bot.tree.sync()
        await context.confirm(f"synced **{len(synced)}** commands globally")


async def setup(bot: Bot) -> None:
    await bot.add_cog(Developer(bot))
