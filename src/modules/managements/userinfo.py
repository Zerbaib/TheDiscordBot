"""The /userinfo command."""

# B008: disnake reads the slash options from commands.Param defaults
# ruff: noqa: B008

import disnake
from disnake.ext import commands

from src.utils.error import error_embed as error
from src.utils.hints import GuildInter, option
from src.utils.lang import get_language_file
from src.utils.logger import Log


class Userinfo(commands.Cog):
    """Cog of the /userinfo command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /userinfo has been loaded")

    @commands.slash_command(
        name="userinfo",
        description="Get information about a user",
        contexts=disnake.InteractionContextTypes(guild=True),
    )
    async def userinfo(
        self,
        inter: GuildInter,
        member: disnake.Member = option(
            default=None, description="Member to check (default: you)"
        ),
    ) -> None:
        """Run /userinfo: get information about a user."""
        try:
            member = member or inter.author
            texts = get_language_file(inter.guild.preferred_locale)["Info"]
            fields = texts["fields"]
            embed = disnake.Embed(
                title=texts["user"].format(name=member.display_name),
                color=member.color,
                timestamp=disnake.utils.utcnow(),
            )
            embed.set_thumbnail(url=member.display_avatar.url)
            embed.add_field(
                name=fields["username"], value=member.name, inline=True
            )
            embed.add_field(
                name=fields["userId"], value=member.id, inline=True
            )
            embed.add_field(
                name=fields["nickname"],
                value=member.nick or texts["none"],
                inline=True,
            )
            embed.add_field(
                name=fields["accountCreated"],
                value=disnake.utils.format_dt(member.created_at, "F"),
                inline=False,
            )
            embed.add_field(
                name=fields["joinedServer"],
                value=disnake.utils.format_dt(member.joined_at, "F")
                if member.joined_at
                else texts["none"],
                inline=False,
            )
            embed.add_field(
                name=fields["topRole"],
                value=member.top_role.mention,
                inline=True,
            )
            embed.set_footer(
                text=texts["requestedBy"].format(
                    user=inter.author.display_name
                ),
                icon_url=inter.author.display_avatar.url,
            )
            await inter.response.send_message(embed=embed, ephemeral=True)
        except Exception as e:
            Log.error("Failed to get user information")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Userinfo(bot))
