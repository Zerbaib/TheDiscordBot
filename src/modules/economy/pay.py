"""The /pay command."""

import disnake
from disnake.ext import commands

from src.utils.economy import add_coins, get_coins
from src.utils.error import error_embed as error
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
        try:
            lang = get_language_file(ctx.guild.preferred_locale)
            guild = ctx.guild
            error_key = None
            if ctx.author.id == user.id:
                error_key = "selfPay"
            elif amount < 1:
                error_key = "invalidAmount"
            elif get_coins(guild.id, ctx.author.id)[0] < amount:
                error_key = "noCoins"
            if error_key:
                await ctx.send(embed=pay_error(lang, error_key))
                return

            sender_coins = get_coins(guild.id, ctx.author.id)[0] - amount
            receiver_coins = get_coins(guild.id, user.id)[0] + amount
            add_coins(guild.id, ctx.author.id, -amount)
            add_coins(guild.id, user.id, amount)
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
        except Exception as e:
            Log.error(e)
            await ctx.send(embed=error("An error occurred."))


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Pay(bot))
