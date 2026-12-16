"""The /daily and /weekly commands."""

import time

import disnake
from disnake.ext import commands

from src.data.var import (
    DAILY_MAX_STREAK,
    DAILY_REWARD,
    DAILY_STREAK_BONUS,
    WEEKLY_REWARD,
)
from src.utils.error import error_embed as error
from src.utils.hints import GuildInter, Row
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.saver import Saver

day = 24 * 60 * 60
week = 7 * day


def get_account(
    guild: disnake.Guild, user: disnake.User | disnake.Member
) -> Row:
    """Get (coins, daily_last, weekly_last, daily_streak) of a user.

    The account is created if needed.
    """
    rows = Saver.query(
        "SELECT COALESCE(coins, 0), COALESCE(daily_last, 0), "
        "COALESCE(weekly_last, 0), COALESCE(daily_streak, 0) FROM economy "
        "WHERE userID = %s AND guildID = %s",
        (user.id, guild.id),
    )
    if rows:
        return rows[0]
    Saver.execute(
        "INSERT INTO economy (guildID, userID, coins, cooldown, daily_last, "
        "weekly_last, daily_streak) VALUES (%s, %s, 0, 0, 0, 0, 0)",
        (guild.id, user.id),
    )
    return (0, 0, 0, 0)


class Rewards(commands.Cog):
    """Cog of the /daily and /weekly commands."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /daily and /weekly have been loaded")

    @commands.slash_command(
        name="daily", description="Claim your daily reward"
    )
    async def daily(self, ctx: GuildInter) -> None:
        """Run /daily: claim your daily reward."""
        try:
            lang = get_language_file(ctx.guild.preferred_locale)
            user = ctx.author
            guild = ctx.guild
            coins, daily_last, _, streak = get_account(guild, user)
            time_now = int(time.time())

            if time_now - daily_last < day:
                embed = disnake.Embed(
                    title=lang["Economy"]["daily"]["cooldown"]["title"],
                    description=lang["Economy"]["daily"]["cooldown"][
                        "description"
                    ].format(next=daily_last + day),
                    color=disnake.Color.red(),
                )
                await ctx.send(embed=embed, ephemeral=True)
                return

            # The streak continues if the last claim was less than 48h ago
            streak = streak + 1 if time_now - daily_last < 2 * day else 1
            reward = DAILY_REWARD + DAILY_STREAK_BONUS * (
                min(streak, DAILY_MAX_STREAK) - 1
            )
            user_bal = coins + reward

            Saver.execute(
                "UPDATE economy SET coins = %s, daily_last = %s, "
                "daily_streak = %s WHERE userID = %s AND guildID = %s",
                (user_bal, time_now, streak, user.id, guild.id),
            )
            embed = disnake.Embed(
                title=lang["Economy"]["daily"]["title"],
                description=lang["Economy"]["daily"]["description"].format(
                    reward=reward, streak=streak, userBal=user_bal
                ),
                color=disnake.Color.gold(),
            )
            if streak < DAILY_MAX_STREAK:
                embed.set_footer(
                    text=lang["Economy"]["daily"]["footer"].format(
                        bonus=DAILY_STREAK_BONUS
                    )
                )
            await ctx.send(embed=embed)
            Log.log(
                f"DAILY on {guild.id} user {user.id} [+] {reward} (streak "
                f"{streak}) -> {user_bal}"
            )
        except Exception as e:
            Log.error("Failed to execute /daily")
            Log.error(e)
            await ctx.send(embed=error(e))
            return

    @commands.slash_command(
        name="weekly", description="Claim your weekly reward"
    )
    async def weekly(self, ctx: GuildInter) -> None:
        """Run /weekly: claim your weekly reward."""
        try:
            lang = get_language_file(ctx.guild.preferred_locale)
            user = ctx.author
            guild = ctx.guild
            coins, _, weekly_last, _ = get_account(guild, user)
            time_now = int(time.time())

            if time_now - weekly_last < week:
                embed = disnake.Embed(
                    title=lang["Economy"]["weekly"]["cooldown"]["title"],
                    description=lang["Economy"]["weekly"]["cooldown"][
                        "description"
                    ].format(next=weekly_last + week),
                    color=disnake.Color.red(),
                )
                await ctx.send(embed=embed, ephemeral=True)
                return

            user_bal = coins + WEEKLY_REWARD
            Saver.execute(
                "UPDATE economy SET coins = %s, weekly_last = %s WHERE "
                "userID = %s AND guildID = %s",
                (user_bal, time_now, user.id, guild.id),
            )
            embed = disnake.Embed(
                title=lang["Economy"]["weekly"]["title"],
                description=lang["Economy"]["weekly"]["description"].format(
                    reward=WEEKLY_REWARD, userBal=user_bal
                ),
                color=disnake.Color.gold(),
            )
            await ctx.send(embed=embed)
            Log.log(
                f"WEEKLY on {guild.id} user {user.id} [+] {WEEKLY_REWARD} -> "
                f"{user_bal}"
            )
        except Exception as e:
            Log.error("Failed to execute /weekly")
            Log.error(e)
            await ctx.send(embed=error(e))
            return


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Rewards(bot))
