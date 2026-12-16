"""Economy accounts shared by the economy commands."""

from src.utils.saver import Saver


def get_coins(guild_id: int, user_id: int) -> tuple[int, int, bool]:
    """Get (coins, last /earn timestamp, created) of a member.

    The account is created with 0 coins if it does not exist.
    """
    rows = Saver.query(
        "SELECT coins, cooldown FROM economy WHERE guildID = %s AND userID = "
        "%s",
        (guild_id, user_id),
    )
    if rows:
        coins, cooldown = rows[0]
        return coins or 0, cooldown or 0, False
    Saver.execute(
        "INSERT INTO economy (guildID, userID, coins, cooldown) "
        "VALUES (%s, %s, 0, 0)",
        (guild_id, user_id),
    )
    return 0, 0, True


def add_coins(guild_id: int, user_id: int, amount: int) -> None:
    """Add (or remove with a negative amount) coins to a member."""
    Saver.execute(
        "UPDATE economy SET coins = coins + %s "
        "WHERE guildID = %s AND userID = %s",
        (amount, guild_id, user_id),
    )
