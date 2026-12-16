"""The /help command."""

import disnake
from disnake.ext import commands

from src.utils.error import error_embed as error
from src.utils.hints import GuildInter, option
from src.utils.lang import get_language_file
from src.utils.logger import Log

# Theme = folder of the module in src/modules/, in display order
themes = {
    "economy": "💰",
    "casino": "🎰",
    "ranking": "📊",
    "community": "🎉",
    "moderation": "🔨",
    "managements": "⚙️",
    "ticket": "🎫",
    "fun": "🃏",
    "test": "🏓",
    "owner": "👑",
}
# Commands live in src.modules.<theme>.<file>
MODULE_DEPTH = 4
THEME_CHOICES = {
    "💰 Economy": "economy",
    "🎰 Casino": "casino",
    "📊 Ranking": "ranking",
    "🎉 Community": "community",
    "🔨 Moderation": "moderation",
    "⚙️ Management": "managements",
    "🎫 Ticket": "ticket",
    "🃏 Fun": "fun",
    "🏓 Utility": "test",
    "👑 Owner": "owner",
}


def get_theme(command: commands.InvokableSlashCommand) -> str | None:
    """Get the theme of a command from its module path.

    The module of a command is src.modules.<theme>.<file>.
    """
    parts = command.cog.__module__.split(".") if command.cog else []
    if parts[:2] == ["src", "modules"] and len(parts) >= MODULE_DEPTH:
        return parts[2]
    return None


def usage(name: str, options: list[disnake.Option]) -> str:
    """Build "/name <required> [optional]"."""
    args = [f"<{o.name}>" if o.required else f"[{o.name}]" for o in options]
    return " ".join([f"/{name}", *args])


class Help(commands.Cog):
    """Cog of the /help command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /help has been loaded")

    async def available_commands(
        self, inter: GuildInter
    ) -> dict[str, list[commands.InvokableSlashCommand]]:
        """Group the commands the author can use by theme."""
        is_owner = await self.bot.is_owner(inter.author)
        author_permissions = (
            inter.author.guild_permissions
            if inter.guild
            else disnake.Permissions.all()
        )
        grouped: dict[str, list[commands.InvokableSlashCommand]] = {
            theme: [] for theme in themes
        }
        for command in self.bot.slash_commands:
            theme = get_theme(command)
            if theme not in grouped or (theme == "owner" and not is_owner):
                continue
            required = command.default_member_permissions
            if required and not required <= author_permissions:
                continue
            grouped[theme].append(command)
        return {
            theme: sorted(cmds, key=lambda c: c.name)
            for theme, cmds in grouped.items()
            if cmds
        }

    def command_lines(
        self, command: commands.InvokableSlashCommand
    ) -> list[str]:
        """One line per command (or sub command), clickable once synced."""
        synced = self.bot.get_global_command_named(command.name)
        lines: list[str] = []
        entries = [
            (f"{command.name} {name}", sub.body.description, sub.body.options)
            for name, sub in command.children.items()
        ] or [(command.name, command.body.description, command.body.options)]
        for full_name, description, options in entries:
            mention = (
                f"</{full_name}:{synced.id}>" if synced else f"`/{full_name}`"
            )
            lines.append(f"{mention} — {description}")
            if options:
                lines.append(f"└ `{usage(full_name, options)}`")
        return lines

    @commands.slash_command(
        name="help", description="List the commands of the bot by theme"
    )
    async def help(
        self,
        inter: GuildInter,
        theme: str | None = option(
            default=None,
            choices=THEME_CHOICES,
            description="Theme to show (empty = list of themes)",
        ),
    ) -> None:
        """Run /help: list the commands of the bot by theme."""
        try:
            lang = get_language_file(
                inter.guild.preferred_locale if inter.guild else None
            )
            texts = lang["Help"]
            grouped = await self.available_commands(inter)

            if theme is None:
                embed = disnake.Embed(
                    title=texts["title"],
                    description=texts["description"],
                    color=disnake.Color.blurple(),
                )
                for name, cmds in grouped.items():
                    embed.add_field(
                        name=f"{themes[name]} {texts['themes'][name]['name']}",
                        value=f"{texts['themes'][name]['description']}\n"
                        + texts["count"].format(count=len(cmds)),
                        inline=True,
                    )
                embed.set_footer(text=texts["footer"])
                await inter.response.send_message(embed=embed, ephemeral=True)
                return

            embed = disnake.Embed(
                title=f"{themes[theme]} {texts['themes'][theme]['name']}",
                color=disnake.Color.blurple(),
            )
            if theme not in grouped:
                embed.description = texts["empty"]
                await inter.response.send_message(embed=embed, ephemeral=True)
                return

            lines = [
                line
                for command in grouped[theme]
                for line in self.command_lines(command)
            ]
            embed.description = (
                texts["themes"][theme]["description"]
                + "\n\n"
                + "\n".join(lines)
            )
            embed.set_footer(text=texts["legend"])
            await inter.response.send_message(embed=embed, ephemeral=True)
        except Exception as e:
            Log.error("Failed to execute /help")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Help(bot))
