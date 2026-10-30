import time

import disnake
from disnake.ext import commands
from src.data.var import dailyMaxStreak, dailyReward, dailyStreakBonus, weeklyReward
from src.utils.error import error_embed as error
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.saver import Saver

day = 24 * 60 * 60
week = 7 * day


def get_account(guild, user):
    """
    Get (coins, daily_last, weekly_last, daily_streak) of a user, create the account if needed
    """
    rows = Saver.query(
        "SELECT COALESCE(coins, 0), COALESCE(daily_last, 0), COALESCE(weekly_last, 0), COALESCE(daily_streak, 0) FROM economy WHERE userID = %s AND guildID = %s",
        (user.id, guild.id)
    )
    if rows:
        return rows[0]
    Saver.execute(
        "INSERT INTO economy (guildID, userID, coins, cooldown, daily_last, weekly_last, daily_streak) VALUES (%s, %s, 0, 0, 0, 0, 0)",
        (guild.id, user.id)
    )
    return (0, 0, 0, 0)


class Rewards(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self):
        Log.info('🔩 /daily and /weekly have been loaded')

    @commands.slash_command(name="daily", description="Claim your daily reward")
    async def daily(self, ctx):
        try:
            lang = get_language_file(ctx.guild.preferred_locale)
            user = ctx.author
            guild = ctx.guild
            coins, dailyLast, _, streak = get_account(guild, user)
            timeNow = int(time.time())

            if timeNow - dailyLast < day:
                embed = disnake.Embed(
                    title=lang["Economy"]["daily"]["cooldown"]["title"],
                    description=lang["Economy"]["daily"]["cooldown"]["description"].format(next=dailyLast + day),
                    color=disnake.Color.red()
                )
                return await ctx.send(embed=embed, ephemeral=True)

            # The streak continues if the last claim was less than 48h ago
            streak = streak + 1 if timeNow - dailyLast < 2 * day else 1
            reward = dailyReward + dailyStreakBonus * (min(streak, dailyMaxStreak) - 1)
            userBal = coins + reward

            Saver.execute(
                "UPDATE economy SET coins = %s, daily_last = %s, daily_streak = %s WHERE userID = %s AND guildID = %s",
                (userBal, timeNow, streak, user.id, guild.id)
            )
            embed = disnake.Embed(
                title=lang["Economy"]["daily"]["title"],
                description=lang["Economy"]["daily"]["description"].format(reward=reward, streak=streak, userBal=userBal),
                color=disnake.Color.gold()
            )
            if streak < dailyMaxStreak:
                embed.set_footer(text=lang["Economy"]["daily"]["footer"].format(bonus=dailyStreakBonus))
            await ctx.send(embed=embed)
            Log.log(f"DAILY on {guild.id} user {user.id} [+] {reward} (streak {streak}) -> {userBal}")
        except Exception as e:
            Log.error("Failed to execute /daily")
            Log.error(e)
            return await ctx.send(embed=error(e))

    @commands.slash_command(name="weekly", description="Claim your weekly reward")
    async def weekly(self, ctx):
        try:
            lang = get_language_file(ctx.guild.preferred_locale)
            user = ctx.author
            guild = ctx.guild
            coins, _, weeklyLast, _ = get_account(guild, user)
            timeNow = int(time.time())

            if timeNow - weeklyLast < week:
                embed = disnake.Embed(
                    title=lang["Economy"]["weekly"]["cooldown"]["title"],
                    description=lang["Economy"]["weekly"]["cooldown"]["description"].format(next=weeklyLast + week),
                    color=disnake.Color.red()
                )
                return await ctx.send(embed=embed, ephemeral=True)

            userBal = coins + weeklyReward
            Saver.execute(
                "UPDATE economy SET coins = %s, weekly_last = %s WHERE userID = %s AND guildID = %s",
                (userBal, timeNow, user.id, guild.id)
            )
            embed = disnake.Embed(
                title=lang["Economy"]["weekly"]["title"],
                description=lang["Economy"]["weekly"]["description"].format(reward=weeklyReward, userBal=userBal),
                color=disnake.Color.gold()
            )
            await ctx.send(embed=embed)
            Log.log(f"WEEKLY on {guild.id} user {user.id} [+] {weeklyReward} -> {userBal}")
        except Exception as e:
            Log.error("Failed to execute /weekly")
            Log.error(e)
            return await ctx.send(embed=error(e))

def setup(bot):
    bot.add_cog(Rewards(bot))
