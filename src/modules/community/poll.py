"""The /poll command."""

# B008: disnake reads the slash options from commands.Param defaults

from datetime import timedelta

import disnake
from disnake.ext import commands

from src.utils.error import error_embed as error
from src.utils.hints import GuildInter, option
from src.utils.lang import get_language_file
from src.utils.logger import Log

# Limits of Discord native polls
MIN_ANSWERS = 2
MAX_ANSWERS = 10
MAX_ANSWER_LENGTH = 55


class Poll(commands.Cog):
    """Cog of the /poll command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /poll has been loaded")

    @commands.slash_command(
        name="poll",
        description="Create a poll",
        contexts=disnake.InteractionContextTypes(guild=True),
    )
    async def poll(  # noqa: PLR0913, PLR0917 - one parameter per option
        self,
        inter: GuildInter,
        question: str = option(
            max_length=300, description="The question of the poll"
        ),
        answers: str = option(
            description="Answers separated by | e.g. Pizza | Burger | Sushi "
            "(2 to 10)"
        ),
        duration: int = option(
            default=24,
            min_value=1,
            max_value=768,
            description="Duration in hours (max 768 = 32 days)",
        ),
        multiple: bool = option(
            default=False, description="Allow to choose several answers"
        ),
    ) -> None:
        """Run /poll: create a poll."""
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            texts = lang["Poll"]
            items = [
                answer.strip()
                for answer in answers.split("|")
                if answer.strip()
            ]

            error_key = None
            if not MIN_ANSWERS <= len(items) <= MAX_ANSWERS:
                error_key = "answers"
            elif any(len(answer) > MAX_ANSWER_LENGTH for answer in items):
                error_key = "answerLength"
            if error_key:
                embed = disnake.Embed(
                    title=texts["errors"]["title"],
                    description=texts["errors"][error_key],
                    color=disnake.Color.red(),
                )
                await inter.response.send_message(embed=embed, ephemeral=True)
                return

            poll = disnake.Poll(
                question,
                answers=list[str | disnake.PollAnswer](items),
                duration=timedelta(hours=duration),
                allow_multiselect=multiple,
            )
            await inter.response.send_message(
                content=texts["by"].format(user=inter.author.mention),
                poll=poll,
                allowed_mentions=disnake.AllowedMentions.none(),
            )
            Log.log(
                f"POLL on {inter.guild.id} by {inter.author.id} "
                f"({len(items)} answers, {duration}h)"
            )
        except Exception as e:
            Log.error("Failed to execute /poll")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Poll(bot))
