"""XP for messages and voice time."""

import asyncio
import datetime
import json
import random
from pathlib import Path

import disnake
from disnake.ext import commands, tasks

from src.data.var import RATE_LIMIT_XP_DAILY, files, get_rank_info_config
from src.utils.logger import Log
from src.utils.saver import Saver

VOICE_XP = 5
VOICE_DELAY = 60
MESSAGE_XP = (1, 5)
# Daily XP loss: (maximum XP of the step, XP lost), above the last step: 50
XP_DECAY = ((0, 0), (50, 0), (100, 5), (500, 10), (1000, 20), (2500, 30))
XP_DECAY_MAX = 50
# Every day at 23:00, local time of the machine
RESET_TIME = datetime.time(
    23, 0, tzinfo=datetime.datetime.now().astimezone().tzinfo
)


def decayed_xp(xp: int) -> int:
    """XP after the daily loss."""
    for max_xp, loss in XP_DECAY:
        if xp <= max_xp:
            return max(xp - loss, 0)
    return xp - XP_DECAY_MAX


def next_level_xp(level: int) -> int:
    """XP needed to pass a level."""
    return 5 * (level**2) + 10 * level + 10


def where(guild_id: int, user_id: int) -> list[str]:
    """Conditions selecting a member in the ranking table."""
    return [f"guildID = {guild_id}", f"userID = {user_id}"]


class SysRank(commands.Cog):
    """Cog giving XP for messages and voice time."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot
        self.data_tables = "ranking"
        self.table_liaison = get_rank_info_config("liaison")
        self.rank_grade = get_rank_info_config("grade")

    def cog_unload(self) -> None:
        """Stop the daily reset."""
        self.reset_rate_daly.cancel()

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded and start the daily reset."""
        Log.info("🧰 Ranking system has been loaded")
        if not self.reset_rate_daly.is_running():
            self.reset_rate_daly.start()

    def get_account(self, member: disnake.Member) -> tuple[int, int, int]:
        """Get (xp, level, rate) of a member, create the account if needed."""
        presision = where(member.guild.id, member.id)
        rows = Saver.fetch(
            self.data_tables, presision, ["xp", "level", "rate"]
        )
        if not rows:
            Saver.save(
                self.data_tables,
                {
                    "guildID": member.guild.id,
                    "userID": member.id,
                    "xp": 0,
                    "level": 0,
                    "rate": RATE_LIMIT_XP_DAILY,
                },
            )
            return 0, 0, RATE_LIMIT_XP_DAILY
        xp, level, rate = rows[0]
        return (
            xp or 0,
            level or 0,
            RATE_LIMIT_XP_DAILY if rate is None else rate,
        )

    def grade_of(self, xp: int) -> str | None:
        """Highest grade reached with this XP."""
        grade = None
        for name, value in self.rank_grade.items():
            if xp >= value:
                grade = name
        return grade

    def grade_emoji(self, grade: str) -> str:
        """Discord emoji of a grade (empty if unknown)."""
        liaison_name = self.table_liaison.get(grade)
        with Path(files["emojis"]).open(encoding="utf-8") as f:
            emoji_id = json.load(f).get(liaison_name)
        if not liaison_name or not emoji_id:
            Log.warn(f"Failed to get emoji id {grade}")
            return ""
        return f"<:{liaison_name}:{emoji_id}>"

    async def check_grade(
        self, member: disnake.Member, xp: int, channel: disnake.abc.Messageable
    ) -> None:
        """Save and announce a new grade."""
        grade = self.grade_of(xp)
        presision = where(member.guild.id, member.id)
        old_grade = Saver.fetch(self.data_tables, presision, "grade")[0][0]
        if not grade or grade == old_grade:
            return
        Saver.update(self.data_tables, presision, {"grade": grade})
        await channel.send(
            f"Congratulations {member.mention} :fire:, you have been promoted "
            f"to grade **{grade}** {self.grade_emoji(grade)} !"
        )
        Log.log(
            f"GRADE on {member.guild.id} user {member.id} [+] "
            f"{old_grade} -> {grade}"
        )

    def add_xp(self, member: disnake.Member, amount: int) -> int | None:
        """Give XP within the daily limit.

        Returns:
            int: the new XP, None if the daily limit is reached
        """
        xp, _, rate = self.get_account(member)
        presision = where(member.guild.id, member.id)
        if rate <= 0:
            return None
        new_rate = max(rate - amount, 0)
        Saver.update(
            self.data_tables, presision, {"rate": new_rate, "xp": xp + amount}
        )
        if new_rate == 0:
            Log.log(
                f"RATE LIMIT on {member.guild.id} user {member.id} [+] "
                f"{rate} -> 0"
            )
        Log.log(f"XP on {member.guild.id} user {member.id} [+] {amount}")
        return xp + amount

    def check_level(self, member: disnake.Member, xp: int) -> None:
        """Pass to the next level if the member has enough XP."""
        _, level, _ = self.get_account(member)
        if xp > next_level_xp(level):
            presision = where(member.guild.id, member.id)
            Saver.update(self.data_tables, presision, {"level": level + 1})
            Log.log(
                f"LEVEL on {member.guild.id} user {member.id} [+] "
                f"{level} -> {level + 1}"
            )

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: disnake.Member,
        before: disnake.VoiceState,
        after: disnake.VoiceState,
    ) -> None:
        """Give XP every minute while the member stays in voice."""
        # Only when joining: mute or stream changes must not start a new loop
        if member.bot or before.channel or not after.channel:
            return
        try:
            while member.voice and member.voice.channel:
                await asyncio.sleep(VOICE_DELAY)
                if not member.voice or not member.voice.channel:
                    return
                new_xp = self.add_xp(member, VOICE_XP)
                if new_xp is None:
                    return
                await self.check_grade(member, new_xp, member.voice.channel)
        except (disnake.HTTPException, TypeError) as e:
            Log.warn("Failed to add XP on voice channel")
            Log.warn(e)

    @tasks.loop(time=RESET_TIME)
    async def reset_rate_daly(self) -> None:
        """Reset the daily XP limit and decay XP."""
        rows = Saver.query("SELECT guildID, userID, xp FROM ranking") or []
        for guild_id, user_id, xp in rows:
            new_xp = decayed_xp(xp or 0)
            changes: dict[str, int | str] = {
                "xp": new_xp,
                "rate": RATE_LIMIT_XP_DAILY,
            }
            grade = self.grade_of(new_xp)
            if grade:
                changes["grade"] = grade
            Saver.update(self.data_tables, where(guild_id, user_id), changes)
        Log.log("RATE LIMIT RESET")

    @commands.Cog.listener()
    async def on_message(self, message: disnake.Message) -> None:
        """Give XP for a message."""
        member = message.author
        # A guild message is sent by a Member, a DM by a User
        if member.bot or not isinstance(member, disnake.Member):
            return
        try:
            new_xp = self.add_xp(member, random.randint(*MESSAGE_XP))
            if new_xp is None:
                return
            await self.check_grade(member, new_xp, message.channel)
            self.check_level(member, new_xp)
        except (disnake.HTTPException, TypeError) as e:
            Log.warn("Failed to update user xp")
            Log.warn(e)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(SysRank(bot))
