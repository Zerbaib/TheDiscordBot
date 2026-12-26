"""Economy accounts check."""

import asyncio

from disnake.ext import commands

from src.utils.logger import Log
from src.utils.saver import Saver


class EcoCheck(commands.Cog):
    """Cog keeping the economy accounts in sync."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot
        self.data_table = "economy"
        self.task: asyncio.Task[None] | None = None

    def cog_unload(self) -> None:
        """Stop the check."""
        if self.task:
            self.task.cancel()

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /ecoCheck has been loaded")
        # on_ready fires again on reconnect: only start the loop once
        if self.task is None or self.task.done():
            self.task = self.bot.loop.create_task(self.check_index())

    async def check_index(self) -> None:
        """Create the missing economy accounts."""
        while True:
            try:
                query = (
                    "SELECT userID, guildID, COUNT(*) FROM "
                    f"{self.data_table} GROUP BY userID, guildID HAVING "
                    "COUNT(*) > 1"
                )
                results = await Saver.query(query)
                if results:
                    for result in results:
                        user_id, guild_id, count = result
                        Log.warn(
                            f"Duplicate entry found: userID={user_id}, "
                            f"guildID={guild_id}, count={count}"
                        )
                        query = (
                            f"DELETE FROM {self.data_table} WHERE userID = "
                            f"{user_id} AND guildID = {guild_id} LIMIT "
                            f"{count - 1}"
                        )
                        await Saver.query(query)
                        Log.info(f"Deleted {count - 1} duplicate entries")
            except Exception as e:
                Log.error(f"Error checking index: {e}")
            await asyncio.sleep(3600)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(EcoCheck(bot))
