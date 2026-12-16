"""The /serverinfo command."""

import disnake
from disnake.ext import commands

from src.utils.error import error_embed as error
from src.utils.hints import GuildInter
from src.utils.lang import get_language_file
from src.utils.logger import Log


class ServerInfo(commands.Cog):
    """Cog of the /serverinfo command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /serverinfo has been loaded")

    @commands.slash_command(
        name="serverinfo",
        description="Get information about the server",
        contexts=disnake.InteractionContextTypes(guild=True),
    )
    async def serverinfo(self, inter: GuildInter) -> None:
        """Run /serverinfo: get information about the server."""
        try:
            texts = get_language_file(inter.guild.preferred_locale)["Info"]
            fields = texts["fields"]
            guild = inter.guild
            embed = disnake.Embed(
                title=texts["server"].format(name=guild.name),
                color=disnake.Color.blue(),
                timestamp=disnake.utils.utcnow(),
            )
            if guild.icon:
                embed.set_thumbnail(url=guild.icon.url)
            embed.add_field(
                name=fields["serverId"], value=guild.id, inline=True
            )
            embed.add_field(
                name=fields["owner"], value=f"<@{guild.owner_id}>", inline=True
            )
            embed.add_field(
                name=fields["members"], value=guild.member_count, inline=True
            )
            embed.add_field(
                name=fields["roles"], value=len(guild.roles), inline=True
            )
            embed.add_field(
                name=fields["emojis"], value=len(guild.emojis), inline=True
            )
            embed.add_field(
                name=fields["boosts"],
                value=guild.premium_subscription_count,
                inline=True,
            )
            embed.add_field(
                name=fields["createdAt"],
                value=disnake.utils.format_dt(guild.created_at, "F"),
                inline=False,
            )
            embed.set_footer(
                text=texts["requestedBy"].format(
                    user=inter.author.display_name
                ),
                icon_url=inter.author.display_avatar.url,
            )
            await inter.response.send_message(embed=embed, ephemeral=True)
        except Exception as e:
            Log.error("Failed to get server information")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(ServerInfo(bot))
