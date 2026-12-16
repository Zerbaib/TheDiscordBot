"""The /dice command."""

import asyncio
import random

import disnake
from disnake.ext import commands

from src.utils.casino import place_bet, set_balance
from src.utils.error import error_embed as error
from src.utils.hints import GuildInter, Lang
from src.utils.lang import get_language_file
from src.utils.logger import Log

ROLL_DELAY = 2
GIF_ROLL = (
    "https://media1.tenor.com/m/jby_bYZfACwAAAAd/the-weeknd-run-it-up.gif"
)
GIF_WIN = "https://media.tenor.com/ljG-wtgMFd0AAAAi/rollbit-stake.gif"
GIF_LOSE = "https://media1.tenor.com/m/F1srlDHEYlEAAAAd/luigi-casino.gif"


class Dice(commands.Cog):
    """Cog of the /dice command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /dice has been loaded")

    @commands.slash_command(name="dice", description="Roll a dice")
    async def dice(self, ctx: GuildInter, bet: int) -> None:
        """Run /dice: roll a dice."""
        try:
            lang = get_language_file(ctx.guild.preferred_locale)
            balance = await place_bet(ctx, lang, "dice", bet)
            if balance is None:
                return
            await self.roll(ctx, lang, (bet, balance))
        except Exception as e:
            Log.error(e)
            await ctx.send(embed=error(e))

    async def roll(
        self,
        ctx: GuildInter,
        lang: Lang,
        stake: tuple[int, int],
    ) -> None:
        """Roll the dice: a double wins the bet times the dice value."""
        texts = lang["Casino"]["dice"]
        bet, balance = stake
        rolling = disnake.Embed(
            title=texts["title"],
            description=". . .",
            color=disnake.Color.blurple(),
        )
        rolling.set_image(url=GIF_ROLL)
        await ctx.send(embed=rolling, delete_after=ROLL_DELAY)

        dice1, dice2 = random.randint(1, 6), random.randint(1, 6)
        won = dice1 == dice2
        balance += bet * dice1 if won else -bet
        set_balance(ctx, balance)

        outcome = texts["win" if won else "lose"]
        embed = disnake.Embed(
            title=outcome["title"],
            description=outcome["description"].format(
                dice1=dice1, dice2=dice2, win=bet * dice1, bet=bet
            ),
            color=disnake.Color.green() if won else disnake.Color.red(),
        )
        embed.set_image(url=GIF_WIN if won else GIF_LOSE)
        embed.set_footer(
            text=texts["footer"].format(
                displayName=ctx.author.display_name, userBal=balance
            )
        )
        await asyncio.sleep(ROLL_DELAY)
        await ctx.send(embed=embed)
        Log.log(
            f"CASINO on {ctx.guild.id} by {ctx.author.id} - "
            f"{dice1} and {dice2} - {balance}"
        )


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Dice(bot))
