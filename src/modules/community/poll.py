from datetime import timedelta

import disnake
from disnake.ext import commands
from src.utils.error import error_embed as error
from src.utils.lang import get_language_file
from src.utils.logger import Log

# Limits of Discord native polls
maxAnswers = 10
maxAnswerLength = 55


class Poll(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self):
        Log.info('🔩 /poll has been loaded')

    @commands.slash_command(name="poll", description="Create a poll", contexts=disnake.InteractionContextTypes(guild=True))
    async def poll(
        self,
        inter: disnake.ApplicationCommandInteraction,
        question: str = commands.Param(max_length=300, description="The question of the poll"),
        answers: str = commands.Param(description="Answers separated by | e.g. Pizza | Burger | Sushi (2 to 10)"),
        duration: int = commands.Param(default=24, min_value=1, max_value=768, description="Duration in hours (max 768 = 32 days)"),
        multiple: bool = commands.Param(default=False, description="Allow to choose several answers")
    ):
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            texts = lang["Poll"]
            items = [answer.strip() for answer in answers.split("|") if answer.strip()]

            errorKey = None
            if not 2 <= len(items) <= maxAnswers:
                errorKey = "answers"
            elif any(len(answer) > maxAnswerLength for answer in items):
                errorKey = "answerLength"
            if errorKey:
                embed = disnake.Embed(
                    title=texts["errors"]["title"],
                    description=texts["errors"][errorKey],
                    color=disnake.Color.red()
                )
                return await inter.response.send_message(embed=embed, ephemeral=True)

            poll = disnake.Poll(
                question,
                answers=items,
                duration=timedelta(hours=duration),
                allow_multiselect=multiple
            )
            await inter.response.send_message(
                content=texts["by"].format(user=inter.author.mention),
                poll=poll,
                allowed_mentions=disnake.AllowedMentions.none()
            )
            Log.log(f"POLL on {inter.guild.id} by {inter.author.id} ({len(items)} answers, {duration}h)")
        except Exception as e:
            Log.error("Failed to execute /poll")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

def setup(bot):
    bot.add_cog(Poll(bot))
