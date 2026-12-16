"""Log when the bot joins or leaves a guild."""

import disnake
from disnake.ext import commands

from src.utils.logger import Log


class Server(commands.Cog):
    """Cog logging when the bot joins or leaves."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🧰 Guilds log has been loaded")
        pass

    @commands.Cog.listener()
    async def on_guild_join(self, guild: disnake.Guild) -> None:
        """Log the guild join event."""
        Log.log(
            f"GUILD [+] {guild.name} (ID: {guild.id}) with "
            f"{len(guild.members)} members | Guilds: {len(self.bot.guilds)}"
        )
        pass

    @commands.Cog.listener()
    async def on_guild_remove(self, guild: disnake.Guild) -> None:
        """Log the guild remove event."""
        Log.log(
            f"GUILD [-] {guild.name} (ID: {guild.id}) with "
            f"{len(guild.members)} members | Guilds: {len(self.bot.guilds)}"
        )
        pass


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Server(bot))
