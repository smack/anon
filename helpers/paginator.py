from typing import Optional, Sequence, Union

import discord

import config

Page = Union[str, discord.Embed]

# how long the buttons keep working after the last press
TIMEOUT = 120


def chunk(
    lines: Sequence[str],
    *,
    title: Optional[str] = None,
    per_page: int = 10,
    numbered: bool = True,
) -> list[discord.Embed]:
    """
    Split lines into embeds of `per_page` lines each, for a Paginator
    """
    pages = []
    total = len(lines)

    for start in range(0, total, per_page):
        embed = discord.Embed(
            title=title,
            color=config.Color.default,
            description="\n".join(
                f"`{start + offset + 1}` {line}" if numbered else line
                for offset, line in enumerate(lines[start : start + per_page])
            ),
        )
        embed.set_footer(
            text=(
                f"Page {start // per_page + 1}/{-(-total // per_page)} "
                f"({total} {'entry' if total == 1 else 'entries'})"
            ),
        )
        pages.append(embed)

    return pages


class Jump(discord.ui.Modal, title="Go to page"):
    number = discord.ui.TextInput(
        label="Page number",
        style=discord.TextStyle.short,
        max_length=6,
    )

    def __init__(self, paginator: "Paginator") -> None:
        super().__init__()
        self.paginator = paginator
        self.number.placeholder = f"1 to {len(paginator.pages)}"

    async def on_submit(self, interaction: discord.Interaction) -> None:
        text = self.number.value.strip()
        if not text.isdigit() or not 1 <= int(text) <= len(
            self.paginator.pages,
        ):
            await interaction.response.send_message(
                f"pick a page from 1 to {len(self.paginator.pages)}",
                ephemeral=True,
            )
            return

        await self.paginator.show(interaction, int(text) - 1)


class Paginator(discord.ui.View):
    """
    Pages of text or embeds, turned with buttons by whoever asked for them.

    The buttons wrap around: back from the first page is the last one.
    A single page is sent as it is, without buttons.

        await Paginator(chunk(lines, title="Whitelist"), context.author).start(
            context,
        )
    """

    def __init__(
        self,
        pages: Sequence[Page],
        author: discord.abc.User,
        *,
        timeout: Optional[float] = TIMEOUT,
    ) -> None:
        super().__init__(timeout=timeout)
        self.pages = list(pages)
        self.author = author
        self.index = 0
        self.message: Optional[discord.Message] = None

    def content(self) -> dict[str, Optional[Page]]:
        """
        The current page, as arguments for sending or editing a message
        """
        page = self.pages[self.index]
        embed = isinstance(page, discord.Embed)

        return {
            "content": None if embed else page,
            "embed": page if embed else None,
        }

    async def start(
        self,
        destination: discord.abc.Messageable,
    ) -> Optional[discord.Message]:
        if not self.pages:
            return None

        if len(self.pages) == 1:
            self.stop()
            return await destination.send(**self.content())

        self.counter.label = f"{self.index + 1}/{len(self.pages)}"
        self.message = await destination.send(**self.content(), view=self)
        return self.message

    async def show(self, interaction: discord.Interaction, index: int) -> None:
        self.index = index % len(self.pages)
        self.counter.label = f"{self.index + 1}/{len(self.pages)}"
        await interaction.response.edit_message(**self.content(), view=self)

    async def interaction_check(
        self,
        interaction: discord.Interaction,
    ) -> bool:
        if interaction.user.id == self.author.id:
            return True

        await interaction.response.send_message(
            "this isn't for you",
            ephemeral=True,
        )
        return False

    async def on_timeout(self) -> None:
        for child in self.children:
            child.disabled = True

        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass

    @discord.ui.button(emoji="⏮️", style=discord.ButtonStyle.grey)
    async def first(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self.show(interaction, 0)

    @discord.ui.button(emoji="◀️", style=discord.ButtonStyle.grey)
    async def back(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self.show(interaction, self.index - 1)

    @discord.ui.button(label="1/1", style=discord.ButtonStyle.blurple)
    async def counter(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        """
        Shows where you are, and takes a page number to go to
        """
        await interaction.response.send_modal(Jump(self))

    @discord.ui.button(emoji="▶️", style=discord.ButtonStyle.grey)
    async def next(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self.show(interaction, self.index + 1)

    @discord.ui.button(emoji="⏭️", style=discord.ButtonStyle.grey)
    async def last(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self.show(interaction, len(self.pages) - 1)

    @discord.ui.button(emoji="⏹️", style=discord.ButtonStyle.red, row=1)
    async def close(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await interaction.response.defer()
        await interaction.delete_original_response()
        self.stop()
