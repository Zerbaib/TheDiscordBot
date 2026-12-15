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


def ensure_config(guildId):
    """
    Create the config row of the guild if it does not exist
    """
    if not Saver.query("SELECT 1 FROM guilds WHERE guild_id = %s", (guildId,)):
        Saver.execute("INSERT INTO guilds (guild_id) VALUES (%s)", (guildId,))


def get_config(guildId):
    """
    Get the config of a guild

    Returns:
        dict: {column: value} for every column of settings (missing values are None)
    """
    columns = ", ".join(settings)
    rows = Saver.query(f"SELECT {columns} FROM guilds WHERE guild_id = %s", (guildId,))
    values = rows[0] if rows else [None] * len(settings)
    return {key: (value or None) for key, value in zip(settings, values)}


def set_config(guildId, key, value):
    """
    Change one setting of a guild (value None = unset)
    """
    if key not in settings:
        raise KeyError(key)
    ensure_config(guildId)
    Saver.execute(f"UPDATE guilds SET {key} = %s WHERE guild_id = %s", (value, guildId))


def format_config(guild, lang):
    """
    Build the lines describing the config of a guild
    """
    texts = lang["Config"]
    config = get_config(guild.id)
    lines = []
    for key, kind in settings.items():
        target = None
        if config[key]:
            target = guild.get_role(config[key]) if kind == "role" else guild.get_channel(config[key])
        value = target.mention if target else texts["notSet"]
        lines.append(texts["line"].format(key=texts["keys"][key], value=value))
    return "\n".join(lines)
