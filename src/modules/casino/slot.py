"""The /slot command."""

import asyncio
import random

import disnake
from disnake.ext import commands

from src.utils.casino import place_bet, set_balance
from src.utils.error import error_embed as error
from src.utils.hints import GuildInter, Lang
from src.utils.lang import get_language_file
from src.utils.logger import Log

SLOT_EMOJIS = ["🍒", "7️⃣", "💰", "💎", "💵", "💳", "💿", "📀", "🎉"]
SPIN_DELAY = 2
THREE_SAME = 10
TWO_SAME = 3
GIF_SPIN = "https://media.tenor.com/exsQ1OPTGKUAAAAi/maquina-traga-monedas.gif"
GIF_RESULT = (
    "https://media1.tenor.com/m/WUWygJ0Fwz8AAAAd/jago33-slot-machine.gif"
)


def multiplier_of(slots: list[str]) -> int:
    """Multiplier of the bet: 10 for three same, 3 for two same, else 0."""
    different = len(set(slots))
    if different == 1:
        return THREE_SAME
    return TWO_SAME if different == len(slots) - 1 else 0


class Slot(commands.Cog):
    """Cog of the /slot command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /slot has been loaded")

    @commands.slash_command(name="slot", description="Play a slot machine")
    async def slot(self, ctx: GuildInter, bet: int) -> None:
        """Run /slot: play a slot machine."""
        try:
            lang = get_language_file(ctx.guild.preferred_locale)
            balance = await place_bet(ctx, lang, "slot", bet)
            if balance is None:
                return
            await self.spin(ctx, lang, (bet, balance))
        except Exception as e:
            Log.error("Failed to execute /slot")
            Log.error(e)
            await ctx.send(embed=error(e))

    async def spin(
        self,
        ctx: GuildInter,
        lang: Lang,
        stake: tuple[int, int],
    ) -> None:
        """Spin the three slots and pay the author."""
        texts = lang["Casino"]["slot"]
        bet, balance = stake
        spinning = disnake.Embed(
            title=texts["title"],
            description=texts["spinning"],
            color=disnake.Color.blurple(),
        )
        spinning.set_image(url=GIF_SPIN)
        await ctx.send(embed=spinning, delete_after=SPIN_DELAY)

        slots = [random.choice(SLOT_EMOJIS) for _ in range(3)]
        multiplier = multiplier_of(slots)
        balance += bet * multiplier - bet
        set_balance(ctx, balance)
        message = (
            texts["win"].format(win=bet * multiplier)
            if multiplier
            else texts["lose"].format(bet=bet)
        )

        embed = disnake.Embed(
            title=texts["title"],
            description=message,
            color=disnake.Color.blurple(),
        )
        embed.add_field(name=texts["result"], value=" ".join(slots))
        embed.set_image(url=GIF_RESULT)
        embed.set_footer(
            text=texts["footer"].format(
                displayName=ctx.author.display_name, userBal=balance
            )
        )
        await asyncio.sleep(SPIN_DELAY)
        await ctx.send(embed=embed)
        Log.log(
            f"CASINO on {ctx.guild.id} by {ctx.author.id} - "
            f"{' '.join(slots)} - {balance}"
        )


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Slot(bot))
