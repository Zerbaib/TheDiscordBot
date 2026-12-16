"""The /leaderboard command."""

import json
from pathlib import Path

import disnake
from disnake.ext import commands

from src.data.var import files, get_rank_info_config
from src.utils.error import error_embed as error
from src.utils.hints import GuildInter
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.saver import Saver

TOP_SIZE = 10


class Leaderboard(commands.Cog):
    """Cog of the /leaderboard command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot
        self.table_liaison = get_rank_info_config("liaison")

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /leaderboard has been loaded")

    def grade_emoji(self, grade: str | None) -> str:
        """Discord emoji of a grade (empty if unknown)."""
        liaison_name = self.table_liaison.get(grade or "")
        with Path(files["emojis"]).open(encoding="utf-8") as f:
            emoji_id = json.load(f).get(liaison_name)
        if liaison_name and emoji_id:
            return f"<:{liaison_name}:{emoji_id}>"
        return ""

    async def fetch_player(
        self, guild_id: int, user_id: int
    ) -> disnake.User | None:
        """Fetch a ranked user, remove it from the ranking if it is a bot."""
        try:
            user = await self.bot.fetch_user(int(user_id))
        except disnake.HTTPException as e:
            Log.warn(f"Failed to fetch user {user_id}")
            Log.warn(e)
            return None
        if user.bot:
            Saver.execute(
                "DELETE FROM ranking WHERE userID = %s AND guildID = %s",
                (user_id, guild_id),
            )
            Log.warn(f"Bot user {user.id} has been removed from leaderboard")
            return None
        return user

    @commands.slash_command(
        name="leaderboard", description="Check the leaderboard"
    )
    async def leaderboard(self, inter: GuildInter) -> None:
        """Run /leaderboard: check the leaderboard."""
        try:
            texts = get_language_file(inter.guild.preferred_locale)["Ranking"]
            await inter.response.defer()
            embed = disnake.Embed(
                title=texts["leaderboard"]["title"],
                color=disnake.Color.blurple(),
            )
            rows = Saver.query(
                "SELECT userID, xp, level, grade FROM ranking "
                "WHERE guildID = %s ORDER BY xp DESC LIMIT %s",
                (inter.guild.id, TOP_SIZE),
            )
            for user_id, xp, level, grade in rows or []:
                user = await self.fetch_player(inter.guild.id, user_id)
                if user:
                    embed.add_field(
                        name=f"{len(embed.fields) + 1}. "
                        f"{self.grade_emoji(grade)} {user.display_name}",
                        value=texts["leaderboard"]["fields"].format(
                            level=level, xp=xp
                        ),
                        inline=False,
                    )
            if not embed.fields:
                embed.add_field(
                    name="📊 Leaderboard", value="No user found", inline=False
                )
            await inter.edit_original_response(embed=embed)
        except Exception as e:
            Log.error("Failed to execute /leaderboard")
            Log.error(e)
            await inter.send(embed=error(e))


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Leaderboard(bot))
