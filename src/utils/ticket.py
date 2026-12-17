"""Shared code of the ticket system."""

import contextlib
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime

import disnake
import mysql.connector

from src.utils.cache import TableCache
from src.utils.guildconfig import set_config, text_channel
from src.utils.hints import Lang, Row
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.saver import Saver, run_async

# Fixed custom_ids: the buttons keep working after a restart
OPEN_PREFIX = "ticket:open:"
CLOSE_ID = "ticket:close"
CLOSE_MODAL_ID = "ticket:close_modal"
MAX_TYPES = 25
CLOSE_DELAY = 5
CUSTOM_EMOJI = re.compile(r"^<a?:\w{2,32}:\d{15,25}>$")
# Longest unicode emoji accepted (flags and families use several code points)
MAX_EMOJI_LENGTH = 8
DATE_FORMAT = "%Y-%m-%d %H:%M"

_types_cache: TableCache[int, list[Row]] = TableCache("ticket_types")


@dataclass
class Closing:
    """A ticket being closed.

    ticket is the row (id, guildID, number, channelID, ownerID, typeName,
    createdAt) of the tickets table.
    """

    channel: disnake.TextChannel
    ticket: Row
    closer: disnake.Member
    reason: str
    closed_at: int = field(default_factory=lambda: int(time.time()))

    @property
    def number(self) -> str:
        """Number of the ticket, on 4 digits."""
        return f"{self.ticket[2]:04d}"

    @property
    def owner_id(self) -> int:
        """Id of the member who opened the ticket."""
        return self.ticket[4]

    @property
    def type_name(self) -> str:
        """Name of the ticket type."""
        return self.ticket[5]

    @property
    def created_at(self) -> int:
        """Timestamp of the opening."""
        return self.ticket[6]


def ticket_error(lang: Lang, key: str, **kwargs: object) -> disnake.Embed:
    """Build an error embed for the tickets."""
    return disnake.Embed(
        title=lang["Ticket"]["errors"]["title"],
        description=lang["Ticket"]["errors"][key].format(**kwargs),
        color=disnake.Color.red(),
    )


def valid_emoji(emoji: str) -> bool:
    """Accept a custom emoji (<:name:id>) or a short unicode emoji."""
    if CUSTOM_EMOJI.match(emoji):
        return True
    return len(emoji) <= MAX_EMOJI_LENGTH and not any(
        c.isascii() and (c.isalnum() or c.isspace()) for c in emoji
    )


async def get_types(guild_id: int) -> list[Row]:
    """Get the ticket types of a guild (cached until a type changes)."""

    async def load() -> list[Row]:
        rows, _ = await run_async(
            "SELECT id, name, emoji, description FROM ticket_types WHERE "
            "guildID = %s ORDER BY id",
            (guild_id,),
        )
        return rows

    try:
        return list(await _types_cache.get(guild_id, load))
    except mysql.connector.Error as e:
        Log.error("Failed to read the ticket types")
        Log.error(e)
        return []


async def get_open_ticket(channel_id: int) -> Row | None:
    """Get the open ticket of a channel."""
    rows = await Saver.query(
        "SELECT id, guildID, number, channelID, ownerID, typeName, createdAt "
        "FROM tickets WHERE channelID = %s AND open = 1",
        (channel_id,),
    )
    return rows[0] if rows else None


async def build_panel(
    guild: disnake.Guild, lang: Lang
) -> tuple[disnake.Embed, list[disnake.ui.Button[None]]]:
    """Build the embed and the buttons (one per type) of the ticket panel."""
    texts = lang["Ticket"]["panel"]
    types = await get_types(guild.id)
    embed = disnake.Embed(title=texts["title"], color=disnake.Color.blurple())
    if types:
        lines = [
            texts["line"].format(
                emoji=emoji or "🎫",
                name=name,
                description=f" — {description}" if description else "",
            )
            for _, name, emoji, description in types
        ]
        embed.description = texts["description"] + "\n\n" + "\n".join(lines)
        buttons = [
            disnake.ui.Button(
                style=disnake.ButtonStyle.blurple,
                label=name,
                emoji=emoji or "🎫",
                custom_id=f"{OPEN_PREFIX}{type_id}",
            )
            for type_id, name, emoji, _ in types
        ]
    else:
        embed.description = texts["description"]
        buttons = [
            disnake.ui.Button(
                style=disnake.ButtonStyle.blurple,
                label=texts["defaultButton"],
                emoji="🎫",
                custom_id=f"{OPEN_PREFIX}0",
            )
        ]
    embed.set_footer(text=texts["footer"].format(count=len(types) or 1))
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    return embed, buttons


def is_staff(member: disnake.Member, config: Lang) -> bool:
    """Support role, or permission to manage the channels."""
    if member.guild_permissions.manage_channels:
        return True
    return bool(config["support_role"]) and any(
        role.id == config["support_role"] for role in member.roles
    )


def format_message(message: disnake.Message, texts: Lang) -> str:
    """One line of the transcript, with its embeds and attachments."""
    parts = [message.clean_content] if message.clean_content else []
    for embed in message.embeds:
        content = [part for part in (embed.title, embed.description) if part]
        if content:
            parts.append("[Embed] " + " — ".join(content))
    parts.extend(
        f"[{texts['attachment']}] {attachment.url}"
        for attachment in message.attachments
    )
    date = message.created_at.strftime(DATE_FORMAT)
    return f"[{date}] {message.author} : " + "\n".join(parts)


def format_date(timestamp: int) -> str:
    """Date of a timestamp in the transcript."""
    return datetime.fromtimestamp(timestamp, UTC).strftime(DATE_FORMAT)


async def build_transcript(closing: Closing, lang: Lang) -> tuple[bytes, int]:
    """Text transcript of the whole ticket channel.

    Returns:
        tuple: (the transcript, the number of messages)
    """
    texts = lang["Ticket"]["transcript"]
    guild, owner_id = closing.channel.guild, closing.owner_id
    lines = [
        texts["header"].format(number=closing.number, guild=guild.name),
        texts["type"].format(type=closing.type_name),
        texts["opened"].format(
            user=f"{guild.get_member(owner_id) or owner_id} ({owner_id})",
            date=format_date(closing.created_at),
        ),
        texts["closed"].format(
            user=f"{closing.closer} ({closing.closer.id})",
            date=format_date(closing.closed_at),
        ),
        texts["reason"].format(reason=closing.reason),
        "=" * 60,
        "",
    ]
    history = closing.channel.history(limit=None, oldest_first=True)
    messages = [format_message(message, texts) async for message in history]
    lines.extend(messages)
    return "\n".join(lines).encode("utf-8"), len(messages)


async def refresh_panel(guild: disnake.Guild) -> bool:
    """Edit the panel message after a change of the ticket types.

    Returns:
        bool: False if the panel could not be edited (invalid emoji)
    """
    rows = await Saver.query(
        "SELECT ticket_panel_channel, ticket_panel_message FROM guilds WHERE "
        "guild_id = %s",
        (guild.id,),
    )
    if not rows or not rows[0][0] or not rows[0][1]:
        return True
    channel = text_channel(guild, rows[0][0])
    if not channel:
        return True
    try:
        message = channel.get_partial_message(rows[0][1])
        embed, buttons = await build_panel(
            guild, get_language_file(guild.preferred_locale)
        )
        await message.edit(embed=embed, components=buttons)
    except disnake.NotFound:
        pass
    except disnake.HTTPException as e:
        Log.warn(f"Failed to refresh the ticket panel on {guild.id}")
        Log.warn(e)
        return False
    return True


async def send_panel(
    guild: disnake.Guild, channel: disnake.TextChannel, lang: Lang
) -> disnake.Message:
    """Send a new panel (and delete the previous one)."""
    rows = await Saver.query(
        "SELECT ticket_panel_channel, ticket_panel_message FROM guilds WHERE "
        "guild_id = %s",
        (guild.id,),
    )
    if rows and rows[0][0] and rows[0][1]:
        old_channel = text_channel(guild, rows[0][0])
        if old_channel:
            with contextlib.suppress(disnake.HTTPException):
                await old_channel.get_partial_message(rows[0][1]).delete()
    embed, buttons = await build_panel(guild, lang)
    message = await channel.send(embed=embed, components=buttons)
    await set_config(guild.id, "ticket_panel_channel", channel.id)
    await Saver.execute(
        "UPDATE guilds SET ticket_panel_message = %s WHERE guild_id = %s",
        (message.id, guild.id),
    )
    return message
