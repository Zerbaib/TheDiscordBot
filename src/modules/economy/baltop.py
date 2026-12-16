"""The /baltop command."""

import disnake
from disnake.ext import commands

from src.utils.error import error_embed as error
from src.utils.hints import GuildInter
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.saver import Saver


class Baltop(commands.Cog):
    """Cog of the /baltop command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /baltop has been loaded")
        pass

    @commands.slash_command(
        name="baltop",
        description="See the top 10 users with the highest balances",
    )
    async def baltop(self, ctx: GuildInter) -> None:
        """Run /baltop: see the top 10 users with the highest balances."""
        try:
            lang = get_language_file(ctx.guild.preferred_locale)

            guild_id = ctx.guild.id
            top_users = Saver.query(
                "SELECT userID, coins FROM economy WHERE guildID = "
                f"{guild_id} ORDER BY coins DESC LIMIT 10"
            )

            message = "\n".join(
                [
                    lang["Economy"]["baltop"]["fields"].format(
                        i=i + 1, userId=user[0], userBal=user[1]
                    )
                    for i, user in enumerate(top_users)
                ]
            )

            embed = disnake.Embed(
                title=lang["Economy"]["baltop"]["title"],
                description=message
                if message
                else lang["Economy"]["baltop"]["errors"]["noUser"],
                color=disnake.Color.gold(),
            )
            await ctx.send(embed=embed)
        except Exception as e:
            Log.error("Failed to execute /baltop")
            Log.error(e)
            await ctx.send(embed=error(e))
            return


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Baltop(bot))
