"""The /pay command."""

import disnake
from disnake.ext import commands

from src.utils.economy import add_coins, economy_lock, get_coins
from src.utils.hints import GuildInter, Lang
from src.utils.lang import get_language_file
from src.utils.logger import Log


def pay_error(lang: Lang, key: str) -> disnake.Embed:
    """Build an error embed of /pay."""
    texts = lang["Economy"]["pay"]["errors"]
    return disnake.Embed(
        title=texts["title"], description=texts[key], color=disnake.Color.red()
    )


class Pay(commands.Cog):
    """Cog of the /pay command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /pay has been loaded")

    @commands.slash_command(name="pay", description="Pay someone")
    async def pay(
        self,
        ctx: GuildInter,
        user: disnake.User,
        amount: int,
    ) -> None:
        """Run /pay: pay someone."""
        lang = get_language_file(ctx.guild.preferred_locale)
        guild = ctx.guild
        sender, receiver = (guild.id, ctx.author.id), (guild.id, user.id)
        error_key = None
        sender_coins = receiver_coins = 0
        if sender == receiver:
            error_key = "selfPay"
        elif amount < 1:
            error_key = "invalidAmount"
        else:
            async with economy_lock.hold(sender, receiver):
                sender_coins = (await get_coins(*sender))[0] - amount
                if sender_coins < 0:
                    error_key = "noCoins"
                else:
                    receiver_coins = (await get_coins(*receiver))[0] + amount
                    await add_coins(*sender, -amount)
                    await add_coins(*receiver, amount)
        if error_key:
            await ctx.send(embed=pay_error(lang, error_key))
            return

        embed = disnake.Embed(
            title=lang["Economy"]["pay"]["title"],
            description=lang["Economy"]["pay"]["description"].format(
                userReciever=user.mention,
                amount=amount,
                userSenderBal=sender_coins,
                userRecieverBal=receiver_coins,
            ),
            color=disnake.Color.blurple(),
        )
        await ctx.send(embed=embed)
        Log.log(
            f"COINS on {guild.id} user {ctx.author.id} [-{amount}] "
            f"to {user.id} -> {receiver_coins}"
        )


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Pay(bot))
