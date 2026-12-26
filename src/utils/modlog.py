"""Sanctions: history, DMs, logs and auto-sanctions."""

import contextlib
import time
from dataclasses import dataclass, field
from datetime import timedelta

import disnake

from src.utils.duration import format_duration
from src.utils.guildconfig import get_config, text_channel
from src.utils.hints import GuildInter, Lang
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.saver import Saver

SANCTION_COLORS = {
    "warn": disnake.Color.yellow(),
    "timeout": disnake.Color.orange(),
    "untimeout": disnake.Color.green(),
    "kick": disnake.Color.orange(),
    "ban": disnake.Color.red(),
    "tempban": disnake.Color.red(),
    "unban": disnake.Color.green(),
    "softban": disnake.Color.orange(),
}

# Actions after which an earlier temporary ban no longer decides when the
# user is unbanned
BAN_ACTIONS = ("ban", "tempban", "softban", "unban")

# Actions an auto-sanction rule can trigger (see /autosanction)
AUTO_ACTIONS = ("timeout", "kick", "tempban", "ban")
MAX_TIMEOUT = 28 * 24 * 60 * 60


async def get_log_channel(guild: disnake.Guild) -> disnake.TextChannel | None:
    """Get the log channel configured with /set log_channel.

    Args:
        guild (disnake.Guild): the guild

    Returns:
        disnake.TextChannel: the log channel, None if not configured
    """
    config = await get_config(guild.id)
    return text_channel(guild, config["log_channel"])


async def send_log(guild: disnake.Guild, embed: disnake.Embed) -> None:
    """Send an embed in the log channel of the guild (if configured).

    Args:
        guild (disnake.Guild): the guild
        embed (disnake.Embed): the embed to send
    """
    channel = await get_log_channel(guild)
    if not channel:
        return
    try:
        embed.timestamp = disnake.utils.utcnow()
        await channel.send(embed=embed)
    except Exception as e:
        Log.warn(f"Failed to send log on {guild.id}")
        Log.warn(e)


@dataclass
class Sanction:
    """A sanction given to a user."""

    guild: disnake.Guild
    user: disnake.User | disnake.Member
    moderator: disnake.User | disnake.Member
    action: str
    reason: str
    seconds: int | None = None
    case_id: int | None = None
    until: int | None = field(init=False)

    def __post_init__(self) -> None:
        """Compute the end of the sanction."""
        self.until = int(time.time()) + self.seconds if self.seconds else None

    @property
    def duration(self) -> str | None:
        """Readable duration of the sanction, None if permanent."""
        return format_duration(self.seconds) if self.seconds else None

    @property
    def audit_reason(self) -> str:
        """Reason shown in the audit log of the guild."""
        return f"{self.moderator}: {self.reason}"


async def add_sanction(sanction: Sanction) -> int | None:
    """Save a sanction in the database and store its case id.

    Returns:
        int: the case id
    """
    if sanction.action in BAN_ACTIONS:
        # Otherwise its end would lift the new ban
        await Saver.execute(
            "UPDATE sanctions SET active = 0 WHERE guildID = %s "
            "AND userID = %s AND type = 'tempban'",
            (sanction.guild.id, sanction.user.id),
        )
    sanction.case_id = await Saver.execute(
        "INSERT INTO sanctions (guildID, userID, moderatorID, type, reason, "
        "createdAt, expiresAt) VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (
            sanction.guild.id,
            sanction.user.id,
            sanction.moderator.id,
            sanction.action,
            sanction.reason,
            int(time.time()),
            sanction.until,
        ),
    )
    return sanction.case_id


async def log_sanction(sanction: Sanction) -> None:
    """Send the sanction in the log channel."""
    guild, user, moderator = sanction.guild, sanction.user, sanction.moderator
    lang = get_language_file(guild.preferred_locale)
    fields = lang["Logs"]["fields"]
    embed = disnake.Embed(
        title=lang["Logs"]["moderation"]["title"].format(
            action=lang["Moderation"]["actions"][sanction.action],
            id=sanction.case_id,
        ),
        color=SANCTION_COLORS.get(sanction.action, disnake.Color.blurple()),
    )
    embed.set_thumbnail(url=user.display_avatar.url)
    embed.add_field(
        name=fields["member"],
        value=f"{user.mention} (`{user}` | `{user.id}`)",
        inline=False,
    )
    embed.add_field(
        name=fields["moderator"],
        value=f"{moderator.mention} (`{moderator}`)",
        inline=False,
    )
    if sanction.duration:
        embed.add_field(
            name=fields["duration"], value=sanction.duration, inline=False
        )
    embed.add_field(name=fields["reason"], value=sanction.reason, inline=False)
    await send_log(guild, embed)


async def dm_sanction(sanction: Sanction) -> None:
    """Warn the user by DM (ignored if their DMs are closed)."""
    lang = get_language_file(sanction.guild.preferred_locale)
    dm = lang["Moderation"]["dm"]
    description = dm["description"].format(
        action=lang["Moderation"]["actions"][sanction.action],
        reason=sanction.reason,
    )
    if sanction.until:
        description += "\n" + dm["until"].format(until=sanction.until)
    embed = disnake.Embed(
        title=dm["title"].format(guild=sanction.guild.name),
        description=description,
        color=SANCTION_COLORS.get(sanction.action, disnake.Color.blurple()),
    )
    with contextlib.suppress(disnake.HTTPException):
        await sanction.user.send(embed=embed)


def mod_error(lang: Lang, key: str, **kwargs: object) -> disnake.Embed:
    """Build an error embed from lang["Moderation"]["errors"][key]."""
    return disnake.Embed(
        title=lang["Moderation"]["errors"]["title"],
        description=lang["Moderation"]["errors"][key].format(**kwargs),
        color=disnake.Color.red(),
    )


def mod_success(lang: Lang, sanction: Sanction) -> disnake.Embed:
    """Build the confirmation embed of a sanction."""
    success = lang["Moderation"]["success"]
    description = success["description"].format(
        user=sanction.user.mention, id=sanction.case_id, reason=sanction.reason
    )
    if sanction.duration:
        description += "\n" + success["duration"].format(
            duration=sanction.duration
        )
    return disnake.Embed(
        title=success["title"].format(
            action=lang["Moderation"]["actions"][sanction.action]
        ),
        description=description,
        color=SANCTION_COLORS.get(sanction.action, disnake.Color.blurple()),
    )


async def finish_sanction(
    inter: GuildInter,
    lang: Lang,
    sanction: Sanction,
) -> None:
    """Save, confirm and log a sanction given by a command."""
    await add_sanction(sanction)
    await inter.edit_original_response(embed=mod_success(lang, sanction))
    await log_sanction(sanction)
    Log.log(
        f"{sanction.action.upper()} on {sanction.guild.id} "
        f"user {sanction.user.id} by {sanction.moderator.id} "
        f"(case {sanction.case_id})"
    )


def check_target(
    inter: GuildInter, member: disnake.Member | disnake.User
) -> str | None:
    """Check if the author can sanction the member.

    Returns:
        str: the error key in lang["Moderation"]["errors"], None if allowed
    """
    guild = inter.guild
    # The last key wins: sanctioning yourself is reported before the rest
    special = {
        guild.owner_id: "owner",
        guild.me.id: "bot",
        inter.author.id: "self",
    }
    if member.id in special:
        return special[member.id]
    if not isinstance(member, disnake.Member):
        return None
    if (
        inter.author.id != guild.owner_id
        and member.top_role >= inter.author.top_role
    ):
        return "hierarchy"
    return "botHierarchy" if member.top_role >= guild.me.top_role else None


async def count_warns(
    guild: disnake.Guild, user: disnake.User | disnake.Member
) -> int:
    """Count the warns of a member still in the history."""
    rows = await Saver.query(
        "SELECT COUNT(*) FROM sanctions "
        "WHERE guildID = %s AND userID = %s AND type = 'warn'",
        (guild.id, user.id),
    )
    return rows[0][0] if rows else 0


async def punish(sanction: Sanction, member: disnake.Member) -> None:
    """Apply an automatic sanction to a member, with its DM."""
    if sanction.action == "timeout":
        await member.timeout(
            duration=min(sanction.seconds or MAX_TIMEOUT, MAX_TIMEOUT),
            reason=sanction.audit_reason,
        )
        await dm_sanction(sanction)
        return
    # DM before the kick or ban: the bot can't reach them once they left
    await dm_sanction(sanction)
    if sanction.action == "kick":
        await member.kick(reason=sanction.audit_reason)
    else:
        await sanction.guild.ban(
            member,
            clean_history_duration=timedelta(0),
            reason=sanction.audit_reason,
        )


async def apply_auto_sanction(
    guild: disnake.Guild, member: disnake.Member
) -> Sanction | None:
    """Apply the auto-sanction rule matching the warns of the member.

    Returns:
        Sanction: the applied sanction, None if no rule matched
    """
    warns = await count_warns(guild, member)
    rows = await Saver.query(
        "SELECT action, duration FROM auto_sanctions "
        "WHERE guildID = %s AND warns = %s",
        (guild.id, warns),
    )
    if not rows or rows[0][0] not in AUTO_ACTIONS:
        return None
    action, seconds = rows[0]
    if member.top_role >= guild.me.top_role:
        Log.warn(
            f"AUTOSANCTION on {guild.id} user {member.id}: "
            f"member above the bot, {action} skipped"
        )
        return None

    lang = get_language_file(guild.preferred_locale)
    reason = lang["Moderation"]["autoReason"].format(count=warns)
    sanction = Sanction(guild, member, guild.me, action, reason, seconds)
    await punish(sanction, member)
    await add_sanction(sanction)
    await log_sanction(sanction)
    Log.log(
        f"AUTOSANCTION {action.upper()} on {guild.id} user {member.id} "
        f"after {warns} warns (case {sanction.case_id})"
    )
    return sanction


async def record_manual_sanction(
    guild: disnake.Guild,
    user: disnake.User | disnake.Member,
    entry: disnake.AuditLogEntry,
    action: str,
    seconds: int | None = None,
) -> Sanction | None:
    """Save and log a sanction given without the bot (Discord menus).

    The moderator comes from the audit log entry, so these sanctions
    appear in /warnings and in the log channel like the ones given by
    the commands.

    Returns:
        Sanction: the saved sanction, None if the moderator is unknown
    """
    moderator = entry.user
    if not isinstance(moderator, (disnake.User, disnake.Member)):
        moderator = guild.get_member(moderator.id) if moderator else None
    if moderator is None:
        return None
    lang = get_language_file(guild.preferred_locale)
    reason = entry.reason or lang["Moderation"]["noReason"]
    sanction = Sanction(guild, user, moderator, action, reason, seconds)
    await add_sanction(sanction)
    await log_sanction(sanction)
    Log.log(
        f"MANUAL {action.upper()} on {guild.id} user {user.id} "
        f"by {moderator.id} (case {sanction.case_id})"
    )
    return sanction
