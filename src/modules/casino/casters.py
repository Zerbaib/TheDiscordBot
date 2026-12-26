"""The /caster command."""

import asyncio
import random

import disnake
from disnake.ext import commands

from src.utils.casino import place_bet, set_balance
from src.utils.economy import economy_lock
from src.utils.hints import GuildInter, Lang
from src.utils.lang import get_language_file
from src.utils.logger import Log

NUMBERS = ["00", *[str(n) for n in range(33)]]
RED = {1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32}
COLORS = {
    "odd": {str(n) for n in range(1, 33, 2)},
    "even": {str(n) for n in range(2, 33, 2)},
    "red": {str(n) for n in RED},
    "black": {str(n) for n in range(1, 33) if n not in RED},
}
CHOICES = [*COLORS, *NUMBERS]
# 34 cases: the players get back 94.1% of their bets on average, whether
# they choose a color or a number
COLOR_MULTIPLIER = 2
NUMBER_MULTIPLIER = 32
SPIN_DELAY = 4
GIF_SPIN = "https://i.giphy.com/media/v1.Y2lkPTc5MGI3NjExczR2ZW1vM2lkeGZmZ2tkMDVmZDQ3azNpZ3Z0ZXpsM2w5MzNhYnNrOCZlcD12MV9pbnRlcm5hbF9naWZfYnlfaWQmY3Q9Zw/26uf2YTgF5upXUTm0/giphy.gif"
GIF_WIN = "https://i.giphy.com/media/v1.Y2lkPTc5MGI3NjExcHNnMXhrMW1yd3R1Z2ltdGEzOW54bHJrOTV3NjR2OHJoamV4M3gweCZlcD12MV9pbnRlcm5hbF9naWZfYnlfaWQmY3Q9Zw/3o6Mb5XHOPtD2qT4RO/giphy.gif"
GIF_LOSE = "https://i.giphy.com/media/v1.Y2lkPTc5MGI3NjExcHJvejVwNjZscnpteWd2YTlpZWczOXY2MzhmeGVleW5nZ3VkMjBraCZlcD12MV9pbnRlcm5hbF9naWZfYnlfaWQmY3Q9Zw/26uflBhaGt5lQsaCA/giphy.gif"


def winning_cases(choice: str) -> tuple[set[str], int]:
    """Cases that win for a choice, and the multiplier of the bet."""
    if choice in COLORS:
        return COLORS[choice], COLOR_MULTIPLIER
    return {choice}, NUMBER_MULTIPLIER


class Caster(commands.Cog):
    """Cog of the /caster command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /caster has been loaded")

    @commands.slash_command(name="caster", description="nothing goes anymore")
    async def caster(
        self,
        inter: GuildInter,
        choice: str,
        bet: int,
    ) -> None:
        """Run /caster: nothing goes anymore."""
        lang = get_language_file(inter.guild.preferred_locale)
        texts = lang["Casino"]["casters"]
        choice = choice.lower()
        if choice not in CHOICES:
            embed = disnake.Embed(
                title=texts["errors"]["title"],
                description=texts["errors"]["invalidChoice"],
                color=disnake.Color.red(),
            )
            embed.add_field(name="\u200b", value=", ".join(CHOICES))
            await inter.send(embed=embed, ephemeral=True)
            return
        async with economy_lock.hold((inter.guild.id, inter.author.id)):
            balance = await place_bet(inter, lang, "casters", bet)
            if balance is None:
                return
            await self.spin(inter, lang, choice, (bet, balance))

    async def spin(
        self,
        inter: GuildInter,
        lang: Lang,
        choice: str,
        stake: tuple[int, int],
    ) -> None:
        """Turn the roulette and pay the author."""
        texts = lang["Casino"]["casters"]
        bet, balance = stake
        spinning = disnake.Embed(
            title=texts["title"],
            description=lang["Casino"]["slot"]["spinning"],
            color=disnake.Color.blurple(),
        )
        spinning.set_image(url=GIF_SPIN)
        await inter.send(embed=spinning)

        result = random.choice(NUMBERS)
        cases, multiplier = winning_cases(choice)
        won = result in cases
        balance += bet * multiplier - bet if won else -bet
        await set_balance(inter, balance)

        outcome = texts["win" if won else "lose"]
        embed = disnake.Embed(
            title=outcome["title"],
            description=outcome["description"].format(
                result=result,
                win=bet * multiplier,
                lose=bet,
                mention=inter.author.mention,
            ),
            color=disnake.Color.green() if won else disnake.Color.red(),
        )
        embed.set_image(url=GIF_WIN if won else GIF_LOSE)
        embed.set_footer(
            text=texts["footer"].format(
                displayName=inter.author.display_name, userBal=balance
            )
        )
        await asyncio.sleep(SPIN_DELAY)
        await inter.edit_original_response(embed=embed)
        Log.log(
            f"CASINO on {inter.guild.id} user {inter.author.id} "
            f"[{choice}] {result} -> {balance}"
        )


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Caster(bot))
