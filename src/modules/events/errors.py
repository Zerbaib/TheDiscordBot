"""Global error handler of the slash commands.

The commands do not catch their own exceptions: every error ends up here,
is logged with its traceback and answered with the error embed.
"""

import traceback

import disnake
from disnake.ext import commands

from src.utils.error import error_embed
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
        if isinstance(error, commands.CheckFailure):
            # Expected refusal (owner only, missing permission...): no
            # traceback, the reason is enough
            Log.warn(f"{name} refused for {inter.author.id}: {error}")
            shown: Exception = error
        else:
            shown = (
                error.original
                if isinstance(error, commands.CommandInvokeError)
                else error
            )
            Log.error(f"Failed to execute {name}")
            Log.error("".join(traceback.format_exception(shown)).rstrip())
        try:
            # send answers the interaction, or follows up if it was already
            # answered or deferred
            await inter.send(embed=error_embed(shown), ephemeral=True)
        except disnake.HTTPException as e:
            Log.error(f"Failed to send the error of {name}")
            Log.error(e)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Errors(bot))
