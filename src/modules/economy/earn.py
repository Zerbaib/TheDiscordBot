"""The /earn command."""

import time

import disnake
from disnake.ext import commands

from src.data.var import COIN_EARN
from src.utils.economy import get_coins
from src.utils.error import error_embed as error
from src.utils.hints import GuildInter
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.saver import Saver

COOLDOWN = 2 * 60 * 60


class Earn(commands.Cog):
    """Cog of the /earn command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /earn has been loaded")

    @commands.slash_command(name="earn", description="Earn some coins")
    async def earn(self, ctx: GuildInter) -> None:
        """Run /earn: earn some coins."""
        try:
            texts = get_language_file(ctx.guild.preferred_locale)["Economy"]
            user, guild = ctx.author, ctx.guild
            coins, last_earn, _ = get_coins(guild.id, user.id)
            now = int(time.time())
            remaining = COOLDOWN - (now - last_earn)
            if remaining > 0:
                hours, remainder = divmod(remaining, 3600)
                minutes, seconds = divmod(remainder, 60)
                embed = disnake.Embed(
                    title=texts["earn"]["cooldown"]["title"],
                    description=texts["earn"]["cooldown"][
                        "description"
                    ].format(hours=hours, minutes=minutes, seconds=seconds),
                    color=disnake.Color.red(),
                )
                await ctx.send(embed=embed)
                return

            coins += COIN_EARN
            Saver.execute(
                "UPDATE economy SET coins = %s, cooldown = %s "
                "WHERE guildID = %s AND userID = %s",
                (coins, now, guild.id, user.id),
            )
            embed = disnake.Embed(
                title=texts["earn"]["title"],
                description=texts["earn"]["description"].format(
                    coinEarn=COIN_EARN, userBal=coins
                ),
                color=disnake.Color.blurple(),
            )
            await ctx.send(embed=embed)
            Log.log(
                f"COINS on {guild.id} user {user.id} [+] {COIN_EARN} -> "
                f"{coins}"
            )
        except Exception as e:
            Log.error("An error occurred while executing /earn command")
            Log.error(e)
            await ctx.send(embed=error(e))


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Earn(bot))
