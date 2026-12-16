"""The /joke command."""

import random

import disnake
from disnake.ext import commands

from src.utils.hints import GuildInter
from src.utils.lang import get_language_file
from src.utils.logger import Log


class Joke(commands.Cog):
    """Cog of the /joke command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /joke has been loaded")

    @commands.slash_command(name="joke", description="Get a random joke !")
    async def joke(self, inter: GuildInter) -> None:
        """Run /joke: get a random joke !."""
        texts = get_language_file(
            inter.guild.preferred_locale if inter.guild else inter.locale
        )["Joke"]
        embed = disnake.Embed(
            title=texts["title"],
            description=random.choice(texts["jokes"]),
            color=disnake.Color.green(),
        )
        await inter.response.send_message(embed=embed)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Joke(bot))
