import random

import disnake
from disnake.ext import commands
from src.utils.lang import get_language_file
from src.utils.logger import Log


class Joke(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self):
        Log.info('🔩 /joke has been loaded')

    @commands.slash_command(name="joke", description="Get a random joke !")
    async def joke(self, inter: disnake.ApplicationCommandInteraction):
        texts = get_language_file(inter.guild.preferred_locale if inter.guild else inter.locale)["Joke"]
        embed = disnake.Embed(
            title=texts["title"],
            description=random.choice(texts["jokes"]),
            color=disnake.Color.green()
        )
        await inter.response.send_message(embed=embed)

def setup(bot):
    bot.add_cog(Joke(bot))
