"""The /stop command."""

import disnake
from disnake.ext import commands

from src.utils.hints import Inter
from src.utils.logger import Log


class Stop(commands.Cog):
    """Cog of the /stop command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /stop has been loaded")
        pass

    @commands.slash_command(name="stop", description="Stop the bot")
    @commands.is_owner()
    async def stop(self, ctx: Inter) -> None:
        """Run /stop: stop the bot."""
        embed = disnake.Embed(
            title="🛑 Stopping",
            description="Stopping the bot...",
            color=disnake.Color.red(),
        )
        await ctx.send(embed=embed, ephemeral=True)
        await self.bot.close()


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Stop(bot))
