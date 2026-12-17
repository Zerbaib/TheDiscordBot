"""Bets shared by the casino games."""

import disnake

from src.utils.hints import GuildInter, Lang
from src.utils.saver import Saver

TABLE = "economy"


def account(inter: GuildInter) -> list[str]:
    """Conditions selecting the economy account of the author."""
    return [f"userID = {inter.author.id}", f"guildID = {inter.guild.id}"]


async def set_balance(inter: GuildInter, coins: int) -> None:
    """Save the new balance of the author."""
    await Saver.update(TABLE, account(inter), {"coins": coins})


async def place_bet(
    inter: GuildInter,
    lang: Lang,
    game: str,
    bet: int,
) -> int | None:
    """Check the bet and return the balance, or answer with the error.

    Args:
        inter: the interaction of the game
        lang: the language file
        game: the key of the game in lang["Casino"]
        bet: the amount of coins bet

    Returns:
        int: the balance before the bet, None if the game must stop
    """
    texts = lang["Casino"]
    rows = await Saver.fetch(TABLE, account(inter), "coins")
    if bet < 1 or (rows and rows[0][0] < bet):
        key = "invalidAmount" if bet < 1 else "noCoins"
        await inter.send(
            embed=disnake.Embed(
                title=texts[game]["errors"]["title"],
                description=texts[game]["errors"][key],
                color=disnake.Color.red(),
            )
        )
        return None
    if not rows:
        await Saver.save(
            TABLE,
            {
                "guildID": inter.guild.id,
                "userID": inter.author.id,
                "coins": 0,
            },
        )
        await inter.send(
            embed=disnake.Embed(
                title=texts["created"]["title"],
                description=texts["created"]["description"],
                color=disnake.Color.green(),
            )
        )
        return None
    return rows[0][0]
