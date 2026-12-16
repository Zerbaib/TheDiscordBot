"""The /profile command."""

import disnake
from disnake.ext import commands

from src.utils.error import error_embed as error
from src.utils.hints import GuildInter, option
from src.utils.lang import get_language_file
from src.utils.logger import Log


class ProfileCommand(commands.Cog):
    """Cog of the /profile command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /profile has been loaded")

    @commands.slash_command(
        name="profile",
        description="Customize the bot on this server",
        default_member_permissions=disnake.Permissions(administrator=True),
        contexts=disnake.InteractionContextTypes(guild=True),
    )
    async def profile(self, inter: GuildInter) -> None:
        """Run /profile: customize the bot on this server."""
        pass

    @profile.sub_command(
        name="nickname",
        description="Change the nickname of the bot on this server",
    )
    async def nickname(
        self,
        inter: GuildInter,
        nickname: str = option(
            default=None,
            max_length=32,
            description="New nickname (empty = reset)",
        ),
    ) -> None:
        """Run /profile nickname: change the nickname of the bot here."""
        try:
            texts = get_language_file(inter.guild.preferred_locale)["Profile"]
            await inter.guild.me.edit(nick=nickname)
            description = (
                texts["nickname"].format(nickname=nickname)
                if nickname
                else texts["nicknameReset"]
            )
            embed = disnake.Embed(
                title=texts["title"],
                description=description,
                color=disnake.Color.green(),
            )
            await inter.response.send_message(embed=embed, ephemeral=True)
            Log.info(
                "PROFILE BOT nickname has been updated by "
                f"{inter.author.name} in {inter.guild.name}"
            )
        except Exception as e:
            Log.error("Failed to execute /profile nickname")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(ProfileCommand(bot))
