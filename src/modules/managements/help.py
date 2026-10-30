import disnake
from disnake.ext import commands
from src.utils.error import error_embed as error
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
themeChoices = {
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


def get_theme(command):
    """
    Get the theme of a command from its module path (src.modules.<theme>.<file>)
    """
    parts = command.cog.__module__.split(".") if command.cog else []
    return parts[2] if len(parts) > 3 and parts[:2] == ["src", "modules"] else None


def usage(name, options):
    """
    Build "/name <required> [optional]"
    """
    args = [f"<{o.name}>" if o.required else f"[{o.name}]" for o in options]
    return " ".join([f"/{name}", *args])


class Help(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self):
        Log.info('🔩 /help has been loaded')

    async def available_commands(self, inter):
        """
        Group the commands the author can use by theme
        """
        isOwner = await self.bot.is_owner(inter.author)
        authorPermissions = inter.author.guild_permissions if inter.guild else disnake.Permissions.all()
        grouped = {theme: [] for theme in themes}
        for command in self.bot.slash_commands:
            theme = get_theme(command)
            if theme not in grouped or (theme == "owner" and not isOwner):
                continue
            required = command.default_member_permissions
            if required and not required <= authorPermissions:
                continue
            grouped[theme].append(command)
        return {theme: sorted(cmds, key=lambda c: c.name) for theme, cmds in grouped.items() if cmds}

    def command_lines(self, command):
        """
        One line per command (or per sub command), clickable when the command is synced
        """
        synced = self.bot.get_global_command_named(command.name)
        lines = []
        entries = [(f"{command.name} {name}", sub.body.description, sub.body.options) for name, sub in command.children.items()] \
            or [(command.name, command.body.description, command.body.options)]
        for fullName, description, options in entries:
            mention = f"</{fullName}:{synced.id}>" if synced else f"`/{fullName}`"
            lines.append(f"{mention} — {description}")
            if options:
                lines.append(f"└ `{usage(fullName, options)}`")
        return lines

    @commands.slash_command(name="help", description="List the commands of the bot by theme")
    async def help(
        self,
        inter: disnake.ApplicationCommandInteraction,
        theme: str = commands.Param(default=None, choices=themeChoices, description="Theme to show (empty = list of themes)")
    ):
        try:
            lang = get_language_file(inter.guild.preferred_locale if inter.guild else None)
            texts = lang["Help"]
            grouped = await self.available_commands(inter)

            if theme is None:
                embed = disnake.Embed(title=texts["title"], description=texts["description"], color=disnake.Color.blurple())
                for name, cmds in grouped.items():
                    embed.add_field(
                        name=f"{themes[name]} {texts['themes'][name]['name']}",
                        value=f"{texts['themes'][name]['description']}\n" + texts["count"].format(count=len(cmds)),
                        inline=True
                    )
                embed.set_footer(text=texts["footer"])
                return await inter.response.send_message(embed=embed, ephemeral=True)

            embed = disnake.Embed(
                title=f"{themes[theme]} {texts['themes'][theme]['name']}",
                color=disnake.Color.blurple()
            )
            if theme not in grouped:
                embed.description = texts["empty"]
                return await inter.response.send_message(embed=embed, ephemeral=True)

            lines = [line for command in grouped[theme] for line in self.command_lines(command)]
            embed.description = texts["themes"][theme]["description"] + "\n\n" + "\n".join(lines)
            embed.set_footer(text=texts["legend"])
            await inter.response.send_message(embed=embed, ephemeral=True)
        except Exception as e:
            Log.error("Failed to execute /help")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

def setup(bot):
    bot.add_cog(Help(bot))
