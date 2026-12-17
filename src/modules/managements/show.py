"""The /show command."""

import disnake
from disnake.ext import commands

from src.utils.guildconfig import format_config
from src.utils.hints import GuildInter
from src.utils.lang import get_language_file
from src.utils.logger import Log


class Show(commands.Cog):
    """Cog of the /show command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /show has been loaded")

    @commands.slash_command(
        name="show",
        description="Show the bot's configuration",
        default_member_permissions=disnake.Permissions(administrator=True),
        contexts=disnake.InteractionContextTypes(guild=True),
    )
    async def show(self, inter: GuildInter) -> None:
        """Run /show: show the bot's configuration."""
        lang = get_language_file(inter.guild.preferred_locale)
        embed = disnake.Embed(
            title=lang["Config"]["showTitle"].format(guild=inter.guild.name),
            description=await format_config(inter.guild, lang),
            color=disnake.Color.blurple(),
        )
        if inter.guild.icon:
            embed.set_thumbnail(url=inter.guild.icon.url)
        embed.set_footer(text=lang["Config"]["footer"])
        await inter.response.send_message(embed=embed, ephemeral=True)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Show(bot))
