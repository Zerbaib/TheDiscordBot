"""The /ping command."""

import disnake
from disnake.ext import commands

from src.utils.guildconfig import guild_lang
from src.utils.hints import Inter
from src.utils.logger import Log


class PingCommand(commands.Cog):
    """Cog of the /ping command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /ping has been loaded")

    @commands.slash_command(name="ping", description="Check the bot's latency")
    async def ping(self, ctx: Inter) -> None:
        """Run /ping: check the bot's latency."""
        texts = (await guild_lang(ctx.guild, ctx.locale))["Ping"]
        embed = disnake.Embed(
            title=texts["title"],
            description=texts["description"].format(
                latency=round(self.bot.latency * 1000)
            ),
            color=disnake.Color.blurple(),
        )
        await ctx.response.defer()
        await ctx.send(ephemeral=True, embed=embed)
        Log.log(f"🏓 Pong! Latency: {round(self.bot.latency * 1000)}ms")


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(PingCommand(bot))
