"""The /purge command."""

# B008: disnake reads the slash options from commands.Param defaults
# ruff: noqa: B008

import disnake
from disnake.ext import commands

from src.utils.error import error_embed as error
from src.utils.hints import GuildInter, option
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.modlog import send_log


class Purge(commands.Cog):
    """Cog of the /purge command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /purge has been loaded")

    @commands.slash_command(
        name="purge",
        description="Delete the last messages of the channel",
        default_member_permissions=disnake.Permissions(manage_messages=True),
        contexts=disnake.InteractionContextTypes(guild=True),
    )
    async def purge(
        self,
        inter: GuildInter,
        amount: int = option(
            min_value=1,
            max_value=100,
            description="Number of messages to check (1-100)",
        ),
        member: disnake.Member | None = option(
            default=None, description="Only delete the messages of this member"
        ),
    ) -> None:
        """Run /purge: delete the last messages of the channel."""
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            channel = inter.channel
            # Only these channels have a message history that can be purged
            if not isinstance(
                channel,
                disnake.TextChannel | disnake.Thread | disnake.VoiceChannel,
            ):
                return
            await inter.response.defer(ephemeral=True)

            def selected(message: disnake.Message) -> bool:
                """Keep only the messages of the chosen member, if any."""
                return member is None or message.author.id == member.id

            deleted = await channel.purge(limit=amount, check=selected)
            embed = disnake.Embed(
                title=lang["Moderation"]["purge"]["title"],
                description=lang["Moderation"]["purge"]["description"].format(
                    count=len(deleted)
                ),
                color=disnake.Color.green(),
            )
            await inter.edit_original_response(embed=embed)

            fields = lang["Logs"]["fields"]
            log_embed = disnake.Embed(
                title=lang["Logs"]["purge"]["title"],
                description=lang["Logs"]["purge"]["description"].format(
                    count=len(deleted), channel=channel.mention
                ),
                color=disnake.Color.orange(),
            )
            log_embed.add_field(
                name=fields["moderator"],
                value=f"{inter.author.mention} (`{inter.author}`)",
                inline=False,
            )
            if member:
                log_embed.add_field(
                    name=fields["member"],
                    value=f"{member.mention} (`{member}`)",
                    inline=False,
                )
            await send_log(inter.guild, log_embed)
            Log.log(
                f"PURGE on {inter.guild.id} channel {channel.id} "
                f"({len(deleted)}) by {inter.author.id}"
            )
        except Exception as e:
            Log.error("Failed to execute /purge")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Purge(bot))
