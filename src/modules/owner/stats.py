"""The /stats command."""

import disnake
from disnake.ext import commands

from src.utils.error import error_embed as error
from src.utils.hints import Inter
from src.utils.logger import Log
from src.utils.saver import Saver


class Stats(commands.Cog):
    """Cog of the /stats command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /stats has been loaded")
        pass

    @commands.slash_command(name="stats", description="Stats of the bot")
    @commands.is_owner()
    async def stats(self, ctx: Inter) -> None:
        """Run /stats: stats of the bot."""
        try:
            number_of_guilds = f"``{len(self.bot.guilds)}``"
            number_of_users = f"``{len(self.bot.users)}``"
            number_of_commands = f"``{len(self.bot.application_commands)}``"

            number_of_user_in_ranking_db = (
                f"``{Saver.query('SELECT COUNT(*) FROM ranking')[0][0]}``"
            )
            number_of_users_in_economy_db = (
                f"``{Saver.query('SELECT COUNT(*) FROM economy')[0][0]}``"
            )
            number_of_guild_in_settings_db = (
                f"``{Saver.query('SELECT COUNT(*) FROM guilds')[0][0]}``"
            )

            msg = (
                f"**Guilds:** {number_of_guilds}\n**Users:** "
                f"{number_of_users}\n**Commands:** "
                f"{number_of_commands}\n**Users in Ranking DB:** "
                f"{number_of_user_in_ranking_db}\n**Users in Economy DB:** "
                f"{number_of_users_in_economy_db}\n**Guilds in Settings "
                f"DB:** {number_of_guild_in_settings_db}"
            )

            embed = disnake.Embed(
                title="📊 Stats", description=msg, color=disnake.Color.green()
            )
            await ctx.send(embed=embed, ephemeral=True)
        except Exception as e:
            Log.error("Failed to execute /query")
            Log.error(e)
            await ctx.send(embed=error(e))
            return


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Stats(bot))
