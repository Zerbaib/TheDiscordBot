import time

import disnake
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.saver import Saver

sanctionColors = {
    "warn": disnake.Color.yellow(),
    "timeout": disnake.Color.orange(),
    "untimeout": disnake.Color.green(),
    "kick": disnake.Color.orange(),
    "ban": disnake.Color.red(),
    "tempban": disnake.Color.red(),
    "unban": disnake.Color.green(),
}


def get_log_channel(guild):
    """
    Get the log channel configured with /set log_channel

    Args:
        guild (disnake.Guild): the guild

    Returns:
        disnake.TextChannel: the log channel, None if not configured
    """
    rows = Saver.query("SELECT log_channel FROM guilds WHERE guild_id = %s", (guild.id,))
    if not rows or not rows[0][0]:
        return None
    return guild.get_channel(rows[0][0])


async def send_log(guild, embed):
    """
    Send an embed in the log channel of the guild (if configured)

    Args:
        guild (disnake.Guild): the guild
        embed (disnake.Embed): the embed to send
    """
    channel = get_log_channel(guild)
    if not channel:
        return
    try:
        embed.timestamp = disnake.utils.utcnow()
        await channel.send(embed=embed)
    except Exception as e:
        Log.warn(f"Failed to send log on {guild.id}")
        Log.warn(e)


def add_sanction(guild, user, moderator, sanction, reason, expiresAt=None):
    """
    Save a sanction in the database

    Returns:
        int: the case id
    """
    return Saver.execute(
        "INSERT INTO sanctions (guildID, userID, moderatorID, type, reason, createdAt, expiresAt) VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (guild.id, user.id, moderator.id, sanction, reason, int(time.time()), expiresAt)
    )


async def log_sanction(guild, user, moderator, sanction, reason, caseId, duration=None):
    """
    Send the sanction in the log channel
    """
    lang = get_language_file(guild.preferred_locale)
    fields = lang["Logs"]["fields"]
    embed = disnake.Embed(
        title=lang["Logs"]["moderation"]["title"].format(action=lang["Moderation"]["actions"][sanction], id=caseId),
        color=sanctionColors.get(sanction, disnake.Color.blurple())
    )
    embed.set_thumbnail(url=user.display_avatar.url)
    embed.add_field(name=fields["member"], value=f"{user.mention} (`{user}` | `{user.id}`)", inline=False)
    embed.add_field(name=fields["moderator"], value=f"{moderator.mention} (`{moderator}`)", inline=False)
    if duration:
        embed.add_field(name=fields["duration"], value=duration, inline=False)
    embed.add_field(name=fields["reason"], value=reason, inline=False)
    await send_log(guild, embed)


async def dm_sanction(guild, user, sanction, reason, until=None):
    """
    Warn the user by DM (ignored if their DMs are closed)
    """
    lang = get_language_file(guild.preferred_locale)
    dm = lang["Moderation"]["dm"]
    description = dm["description"].format(action=lang["Moderation"]["actions"][sanction], reason=reason)
    if until:
        description += "\n" + dm["until"].format(until=until)
    embed = disnake.Embed(
        title=dm["title"].format(guild=guild.name),
        description=description,
        color=sanctionColors.get(sanction, disnake.Color.blurple())
    )
    try:
        await user.send(embed=embed)
    except Exception:
        pass


def mod_error(lang, key, **kwargs):
    """
    Build an error embed from lang["Moderation"]["errors"][key]
    """
    return disnake.Embed(
        title=lang["Moderation"]["errors"]["title"],
        description=lang["Moderation"]["errors"][key].format(**kwargs),
        color=disnake.Color.red()
    )


def mod_success(lang, sanction, user, caseId, reason, duration=None):
    """
    Build the confirmation embed of a sanction
    """
    success = lang["Moderation"]["success"]
    description = success["description"].format(user=user.mention, id=caseId, reason=reason)
    if duration:
        description += "\n" + success["duration"].format(duration=duration)
    return disnake.Embed(
        title=success["title"].format(action=lang["Moderation"]["actions"][sanction]),
        description=description,
        color=sanctionColors.get(sanction, disnake.Color.blurple())
    )


def check_target(inter, member):
    """
    Check if the author can sanction the member

    Returns:
        str: the error key in lang["Moderation"]["errors"], None if allowed
    """
    guild = inter.guild
    if member.id == inter.author.id:
        return "self"
    if member.id == guild.me.id:
        return "bot"
    if member.id == guild.owner_id:
        return "owner"
    if not isinstance(member, disnake.Member):
        return None
    if inter.author.id != guild.owner_id and member.top_role >= inter.author.top_role:
        return "hierarchy"
    if member.top_role >= guild.me.top_role:
        return "botHierarchy"
    return None
