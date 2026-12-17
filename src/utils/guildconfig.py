"""Read and change the config of a guild.

The config is read for many events (each log, each voice join...): it is
kept in a cache, emptied by the saver on every write to the guilds table.
"""

import disnake
import mysql.connector

from src.utils.cache import TableCache
from src.utils.hints import Lang
from src.utils.logger import Log
from src.utils.saver import Saver, run_async

# Columns of the guilds table that /set can change, with their kind
settings = {
    "welcome_channel": "channel",
    "leave_channel": "channel",
    "log_channel": "channel",
    "voice_table_channel": "channel",
    "ticket_category": "channel",
    "ticket_panel_channel": "channel",
    "support_role": "role",
    "suggestion_channel": "channel",
}

GuildConfig = dict[str, int | None]

_cache: TableCache[int, GuildConfig] = TableCache("guilds")


async def ensure_config(guild_id: int) -> None:
    """Create the config row of the guild if it does not exist."""
    if not await Saver.query(
        "SELECT 1 FROM guilds WHERE guild_id = %s", (guild_id,)
    ):
        await Saver.execute(
            "INSERT INTO guilds (guild_id) VALUES (%s)", (guild_id,)
        )


def text_channel(
    guild: disnake.Guild, channel_id: int | None
) -> disnake.TextChannel | None:
    """Get a text channel of the guild, None if missing or of another kind."""
    channel = guild.get_channel(channel_id) if channel_id else None
    return channel if isinstance(channel, disnake.TextChannel) else None


async def get_config(guild_id: int) -> GuildConfig:
    """Get the config of a guild.

    Returns:
        dict: {column: value} for every column of settings
            (missing values are None, all of them on a database error)
    """

    async def load() -> GuildConfig:
        columns = ", ".join(settings)
        rows, _ = await run_async(
            f"SELECT {columns} FROM guilds WHERE guild_id = %s", (guild_id,)
        )
        values = rows[0] if rows else [None] * len(settings)
        return {
            key: (value or None)
            for key, value in zip(settings, values, strict=False)
        }

    try:
        # A copy: the callers must not change the cached dict
        return dict(await _cache.get(guild_id, load))
    except mysql.connector.Error as e:
        # Not cached: the next call tries again
        Log.error("Failed to read the guild config")
        Log.error(e)
        return dict.fromkeys(settings)


async def set_config(guild_id: int, key: str, value: int | None) -> None:
    """Change one setting of a guild (value None = unset)."""
    if key not in settings:
        raise KeyError(key)
    await ensure_config(guild_id)
    await Saver.execute(
        f"UPDATE guilds SET {key} = %s WHERE guild_id = %s", (value, guild_id)
    )


async def format_config(guild: disnake.Guild, lang: Lang) -> str:
    """Build the lines describing the config of a guild."""
    texts = lang["Config"]
    config = await get_config(guild.id)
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
