"""The /serverlist command."""

import disnake
from disnake.ext import commands

from src.utils.error import error_embed as error
from src.utils.hints import Inter
from src.utils.logger import Log

# More servers than this are printed in the console only
MAX_LISTED = 10


class ServerList(commands.Cog):
    """Cog of the /serverlist command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /serverlist has been loaded")
        pass

    @commands.slash_command(
        name="serverlist",
        description="Get the list of servers where the bot is in",
    )
    @commands.is_owner()
    async def serverlist(self, ctx: Inter) -> None:
        """Run /serverlist: get the list of servers where the bot is in."""
        try:
            servers = self.bot.guilds
            server_list: list[str] = []
            for server in servers:
                server_list.append(
                    f"{server.name} - {server.id} - {server.member_count} "
                    "members"
                )
            if len(server_list) > MAX_LISTED:
                embed = disnake.Embed(
                    title="📜 Server List",
                    description=(
                        "There are too many servers to display. Please check "
                        "the console for the list."
                    ),
                    color=disnake.Color.green(),
                )
                await ctx.send(embed=embed, ephemeral=True)
                Log.info("Server List:")
                for server in server_list:
                    Log.info(server)
            else:
                embed = disnake.Embed(
                    title="📜 Server List",
                    description="\n".join(server_list),
                    color=disnake.Color.green(),
                )
                await ctx.send(embed=embed, ephemeral=True)
        except Exception as e:
            Log.error("Failed to execute /serverlist")
            Log.error(e)
            await ctx.send(embed=error(e))
            return


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(ServerList(bot))
