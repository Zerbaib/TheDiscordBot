"""Read and change the config of a guild."""

import disnake

from src.utils.hints import Lang
from src.utils.saver import Saver

# Columns of the guilds table that /set can change, with their kind
settings = {
    "welcome_channel": "channel",
    "leave_channel": "channel",
    "log_channel": "channel",
    "voice_table_channel": "channel",
    "ticket_category": "channel",
    "ticket_panel_channel": "channel",
    "support_role": "role",
}


def ensure_config(guild_id: int) -> None:
    """Create the config row of the guild if it does not exist."""
    if not Saver.query(
        "SELECT 1 FROM guilds WHERE guild_id = %s", (guild_id,)
    ):
        Saver.execute("INSERT INTO guilds (guild_id) VALUES (%s)", (guild_id,))


def text_channel(
    guild: disnake.Guild, channel_id: int | None
) -> disnake.TextChannel | None:
    """Get a text channel of the guild, None if missing or of another kind."""
    channel = guild.get_channel(channel_id) if channel_id else None
    return channel if isinstance(channel, disnake.TextChannel) else None


def get_config(guild_id: int) -> dict[str, int | None]:
    """Get the config of a guild.

    Returns:
        dict: {column: value} for every column of settings
            (missing values are None)
    """
    columns = ", ".join(settings)
    rows = Saver.query(
        f"SELECT {columns} FROM guilds WHERE guild_id = %s", (guild_id,)
    )
    values = rows[0] if rows else [None] * len(settings)
    return {
        key: (value or None)
        for key, value in zip(settings, values, strict=False)
    }


def set_config(guild_id: int, key: str, value: int | None) -> None:
    """Change one setting of a guild (value None = unset)."""
    if key not in settings:
        raise KeyError(key)
    ensure_config(guild_id)
    Saver.execute(
        f"UPDATE guilds SET {key} = %s WHERE guild_id = %s", (value, guild_id)
    )


def format_config(guild: disnake.Guild, lang: Lang) -> str:
    """Build the lines describing the config of a guild."""
    texts = lang["Config"]
    config = get_config(guild.id)
    lines: list[str] = []
    for key, kind in settings.items():
        target = None
        target_id = config[key]
        if target_id:
            target = (
                guild.get_role(target_id)
                if kind == "role"
                else guild.get_channel(target_id)
            )
        value = target.mention if target else texts["notSet"]
        lines.append(texts["line"].format(key=texts["keys"][key], value=value))
    return "\n".join(lines)
