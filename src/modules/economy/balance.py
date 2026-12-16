"""The /balance command."""

import disnake
from disnake.ext import commands

from src.utils.error import error_embed as error
from src.utils.hints import GuildInter
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.saver import Saver


class Balance(commands.Cog):
    """Cog of the /balance command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot
        self.data_table = "economy"

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /balance has been loaded")
        pass

    @commands.slash_command(name="balance", description="Check your balance")
    async def balance(self, ctx: GuildInter) -> None:
        """Run /balance: check your balance."""
        try:
            lang = get_language_file(ctx.guild.preferred_locale)

            user = ctx.author
            guild = ctx.guild
            presision = [f"userID = {user.id}", f"guildID = {guild.id}"]

            if not Saver.fetch(self.data_table, presision):
                data = {
                    "userID": user.id,
                    "guildID": guild.id,
                    "coins": 0,
                    "cooldown": 0,
                }
                Saver.save(self.data_table, data)
                pass

            user_bal = Saver.fetch(self.data_table, presision, "coins")[0][0]

            embed = disnake.Embed(
                title=lang["Economy"]["balance"]["title"],
                description=lang["Economy"]["balance"]["description"].format(
                    coins=user_bal
                ),
                color=disnake.Color.blurple(),
            )
            await ctx.send(embed=embed)
        except Exception as e:
            Log.error("Failed to execute /balance")
            Log.error(e)
            await ctx.send(embed=error(e))
            return


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Balance(bot))
