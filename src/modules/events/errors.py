"""Global error handler of the slash commands.

The commands do not catch their own exceptions: every error ends up here,
is logged with its traceback and an error code, and the user gets the
generic error embed with that code.
"""

import disnake
from disnake.ext import commands

from src.modules.events.health import interaction_age
from src.utils.error import error_embed, refused_embed, report_error
from src.utils.guildconfig import guild_lang
from src.utils.hints import Inter
from src.utils.logger import Log

SUB_COMMANDS = (
    disnake.OptionType.sub_command,
    disnake.OptionType.sub_command_group,
)


def command_path(inter: Inter) -> str:
    """Return the full name of the command, like /ticket type add."""
    parts = [inter.data.name]
    options = inter.data.options
    while options and options[0].type in SUB_COMMANDS:
        parts.append(options[0].name)
        options = options[0].options
    return "/" + " ".join(parts)


class Errors(commands.Cog):
    """Cog answering the failed slash commands."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 Error handler has been loaded")

    @commands.Cog.listener()
    async def on_slash_command_error(
        self, inter: Inter, error: commands.CommandError
    ) -> None:
        """Log the error of a slash command and tell the user."""
        name = command_path(inter)
        original = (
            error.original
            if isinstance(error, commands.CommandInvokeError)
            else error
        )
        if isinstance(original, disnake.InteractionTimedOut):
            # Discord already dropped the interaction: nothing can be sent
            # and the traceback says nothing, the timing does
            Log.warn(
                f"{name} answered too late: interaction "
                f"{interaction_age(inter):.1f}s old, gateway latency "
                f"{self.bot.latency * 1000:.0f} ms"
            )
            return
        lang = await guild_lang(inter.guild, inter.locale)
        if isinstance(error, commands.CheckFailure):
            # Expected refusal (owner only, missing permission...): no
            # traceback, the reason is enough
            Log.warn(f"{name} refused for {inter.author.id}: {error}")
            embed = refused_embed(lang)
        else:
            embed = error_embed(lang, report_error(name, original))
        try:
            # send answers the interaction, or follows up if it was already
            # answered or deferred
            await inter.send(embed=embed, ephemeral=True)
        except disnake.HTTPException as e:
            Log.error(f"Failed to send the error of {name}")
            Log.error(e)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Errors(bot))
