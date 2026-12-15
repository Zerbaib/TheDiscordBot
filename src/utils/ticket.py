import re
import time
from datetime import datetime, timezone

import disnake
from src.utils.guildconfig import set_config
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.saver import Saver

# Fixed custom_ids: the buttons keep working after a restart
openPrefix = "ticket:open:"
closeId = "ticket:close"
closeModalId = "ticket:close_modal"
maxTypes = 25
closeDelay = 5
customEmoji = re.compile(r"^<a?:\w{2,32}:\d{15,25}>$")


def ticket_error(lang, key, **kwargs):
    return disnake.Embed(
        title=lang["Ticket"]["errors"]["title"],
        description=lang["Ticket"]["errors"][key].format(**kwargs),
        color=disnake.Color.red()
    )


def valid_emoji(emoji):
    """
    Accept a custom emoji (<:name:id>) or a short text without letters/digits (unicode emoji)
    """
    if customEmoji.match(emoji):
        return True
    return len(emoji) <= 8 and not any(c.isascii() and (c.isalnum() or c.isspace()) for c in emoji)


def get_types(guildId):
    return Saver.query("SELECT id, name, emoji, description FROM ticket_types WHERE guildID = %s ORDER BY id", (guildId,)) or []


def get_open_ticket(channelId):
    rows = Saver.query(
        "SELECT id, guildID, number, channelID, ownerID, typeName, createdAt FROM tickets WHERE channelID = %s AND open = 1",
        (channelId,)
    )
    return rows[0] if rows else None


def build_panel(guild, lang):
    """
    Build the embed and the buttons of the ticket panel (one button per ticket type)
    """
    texts = lang["Ticket"]["panel"]
    types = get_types(guild.id)
    embed = disnake.Embed(title=texts["title"], color=disnake.Color.blurple())
    if types:
        lines = [
            texts["line"].format(emoji=emoji or "🎫", name=name, description=f" — {description}" if description else "")
            for _, name, emoji, description in types
        ]
        embed.description = texts["description"] + "\n\n" + "\n".join(lines)
        buttons = [
            disnake.ui.Button(style=disnake.ButtonStyle.blurple, label=name, emoji=emoji or "🎫", custom_id=f"{openPrefix}{typeId}")
            for typeId, name, emoji, _ in types
        ]
    else:
        embed.description = texts["description"]
        buttons = [disnake.ui.Button(style=disnake.ButtonStyle.blurple, label=texts["defaultButton"], emoji="🎫", custom_id=f"{openPrefix}0")]
    embed.set_footer(text=texts["footer"].format(count=len(types) or 1))
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    return embed, buttons


def is_staff(member, config):
    """
    Support role, or permission to manage the channels
    """
    if member.guild_permissions.manage_channels:
        return True
    return bool(config["support_role"]) and any(role.id == config["support_role"] for role in member.roles)


async def build_transcript(channel, ticket, closer, reason, lang):
    """
    Text transcript of the whole ticket channel
    """
    texts = lang["Ticket"]["transcript"]
    _, _, number, _, ownerId, typeName, createdAt = ticket
    now = int(time.time())
    fmt = "%Y-%m-%d %H:%M"
    lines = [
        texts["header"].format(number=f"{number:04d}", guild=channel.guild.name),
        texts["type"].format(type=typeName),
        texts["opened"].format(user=f"{channel.guild.get_member(ownerId) or ownerId} ({ownerId})", date=datetime.fromtimestamp(createdAt, timezone.utc).strftime(fmt)),
        texts["closed"].format(user=f"{closer} ({closer.id})", date=datetime.fromtimestamp(now, timezone.utc).strftime(fmt)),
        texts["reason"].format(reason=reason),
        "=" * 60,
        "",
    ]
    count = 0
    async for message in channel.history(limit=None, oldest_first=True):
        count += 1
        date = message.created_at.strftime(fmt)
        content = message.clean_content or ""
        for embed in message.embeds:
            parts = [part for part in (embed.title, embed.description) if part]
            if parts:
                content += ("\n" if content else "") + "[Embed] " + " — ".join(parts)
        for attachment in message.attachments:
            content += ("\n" if content else "") + f"[{texts['attachment']}] {attachment.url}"
        lines.append(f"[{date}] {message.author} : {content}")
    return "\n".join(lines).encode("utf-8"), count


async def refresh_panel(guild):
    """
    Edit the panel message after a change of the ticket types

    Returns:
        bool: False if the panel could not be edited because of an invalid emoji
    """
    rows = Saver.query("SELECT ticket_panel_channel, ticket_panel_message FROM guilds WHERE guild_id = %s", (guild.id,))
    if not rows or not rows[0][0] or not rows[0][1]:
        return True
    channel = guild.get_channel(rows[0][0])
    if not channel:
        return True
    try:
        message = channel.get_partial_message(rows[0][1])
        embed, buttons = build_panel(guild, get_language_file(guild.preferred_locale))
        await message.edit(embed=embed, components=buttons)
    except disnake.NotFound:
        pass
    except disnake.HTTPException as e:
        Log.warn(f"Failed to refresh the ticket panel on {guild.id}")
        Log.warn(e)
        return False
    return True

async def send_panel(guild, channel, lang):
    """
    Send a new panel (and delete the previous one)
    """
    rows = Saver.query("SELECT ticket_panel_channel, ticket_panel_message FROM guilds WHERE guild_id = %s", (guild.id,))
    if rows and rows[0][0] and rows[0][1]:
        oldChannel = guild.get_channel(rows[0][0])
        if oldChannel:
            try:
                await oldChannel.get_partial_message(rows[0][1]).delete()
            except disnake.HTTPException:
                pass
    embed, buttons = build_panel(guild, lang)
    message = await channel.send(embed=embed, components=buttons)
    set_config(guild.id, "ticket_panel_channel", channel.id)
    Saver.execute("UPDATE guilds SET ticket_panel_message = %s WHERE guild_id = %s", (message.id, guild.id))
    return message
