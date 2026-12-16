"""The /inviteget command."""

import disnake
from disnake.ext import commands

from src.utils.error import error_embed as error
from src.utils.hints import Inter
from src.utils.logger import Log


class InviteGet(commands.Cog):
    """Cog of the /inviteget command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /inviteget has been loaded")
        pass

    @commands.slash_command(
        name="inviteget",
        description="Get an invite link of a server where the bot is in",
    )
    @commands.is_owner()
    async def inviteget(self, ctx: Inter, server_id: str) -> None:
        """Run /inviteget: get an invite link of a server of the bot."""
        if not server_id.isdigit():
            await ctx.send(embed=error("Invalid server ID"))
            return
        guild_id = int(server_id)
        try:
            get_server = self.bot.get_guild(guild_id)
            if not get_server:
                await ctx.send(embed=error("Server not found"))
                return
            invite = await get_server.text_channels[0].create_invite(
                max_age=0, max_uses=0, unique=False
            )
            embed = disnake.Embed(
                title="🔗 Invite",
                description=f"Here is the invite link of the server: {invite}",
                color=disnake.Color.green(),
            )
            await ctx.send(embed=embed, ephemeral=True)
        except Exception as e:
            Log.error("Failed to execute /inviteget")
            Log.error(e)
            await ctx.send(embed=error(e))
            return


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(InviteGet(bot))
