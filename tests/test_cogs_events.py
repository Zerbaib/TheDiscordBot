"""Levels, welcome messages, server logs, health and error handler."""

import asyncio
import time
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import disnake
import pytest
from disnake.ext import commands
from PIL import Image

from src.data.var import RATE_LIMIT_XP_DAILY, files
from src.modules.events import errors, health, sysRank
from src.modules.logging import guilds, members, serverlogs
from src.utils.guildconfig import set_config, set_language
from src.utils.lang import get_language_file
from tests.helpers import (
    BOT_ID,
    GUILD_ID,
    LANG,
    MEMBER_ID,
    MOD_ID,
    audit_entry,
    embed_of,
    field,
    http_error,
    make_bot,
    make_channel,
    make_guild,
    make_inter,
    make_member,
    make_message,
    make_role,
    make_user,
    sql,
)

LOGS = LANG["Logs"]
FIELDS = LOGS["fields"]


@pytest.fixture
async def guild():
    """Guild with a log channel, a moderator and a member."""
    guild = make_guild()
    guild.logs = make_channel(guild, name="logs")
    guild.chat = make_channel(guild, name="chat")
    guild.fan = make_member(guild, MEMBER_ID, "fan")
    guild.mod = make_member(guild, MOD_ID, "mod", position=10)
    await set_config(guild.id, "log_channel", guild.logs.id)
    return guild


# Levels


@pytest.fixture
def levels(guild, monkeypatch):
    """Cog of the levels, each message gives 5 XP."""
    monkeypatch.setattr(sysRank, "MESSAGE_XP", (5, 5))
    monkeypatch.setattr(sysRank, "VOICE_DELAY", 0)
    return sysRank.SysRank(make_bot(guild))


def set_rank(xp, level=0, rate=RATE_LIMIT_XP_DAILY, grade=None):
    """Create the ranking row of the member."""
    sql(
        "INSERT INTO ranking (guildID, userID, xp, level, rate, grade) "
        "VALUES (%s, %s, %s, %s, %s, %s)",
        GUILD_ID,
        MEMBER_ID,
        xp,
        level,
        rate,
        grade,
    )


def rank_row():
    """Read (xp, level, rate, grade) of the member."""
    return sql("SELECT xp, level, rate, grade FROM ranking")


async def test_message_xp(guild, levels):
    message = make_message(guild.chat, guild.fan, "hi")
    await levels.on_message(message)
    assert rank_row() == [(5, 0, RATE_LIMIT_XP_DAILY - 5, None)]
    guild.chat.send.assert_not_called()
    await levels.on_message(message)
    # 10 XP: first grade (6 XP), but the level needs more than 10
    assert rank_row() == [(10, 0, RATE_LIMIT_XP_DAILY - 10, "Bronze I")]
    text = guild.chat.send.await_args.args[0]
    assert "**Bronze I** <:bronze1:" in text
    await levels.on_message(message)
    assert rank_row()[0][:2] == (15, 1)
    guild.chat.send.assert_awaited_once()


async def test_message_xp_stops_at_the_daily_limit(guild, levels, logs):
    set_rank(100, 9, rate=3, grade="Bronze I")
    message = make_message(guild.chat, guild.fan, "hi")
    await levels.on_message(message)
    await levels.on_message(message)
    assert rank_row() == [(105, 9, 0, "Bronze I")]
    assert "RATE LIMIT on" in logs()


async def test_message_xp_ignores_bots_and_dms(guild, levels, logs):
    await levels.on_message(make_message(guild.chat, guild.me))
    await levels.on_message(make_message(guild.chat, make_user()))
    assert rank_row() == []
    set_rank(10)
    guild.chat.send.side_effect = http_error(disnake.Forbidden, 403)
    await levels.on_message(make_message(guild.chat, guild.fan))
    assert "Failed to update user xp" in logs()


def test_grade_emoji_unknown(levels, logs):
    assert not levels.grade_emoji("Wood")
    assert "Failed to get emoji id Wood" in logs()


def voice_state(channel, **changes):
    """Build the state of a member in a channel."""
    names = ("afk", "deaf", "self_deaf", "mute", "self_mute")
    options = {**dict.fromkeys(names, False), **changes}
    return MagicMock(spec=disnake.VoiceState, channel=channel, **options)


def voice_states(channel):
    """Build the states of a member joining someone in a channel."""
    channel.members = [channel.guild.fan, channel.guild.mod]
    return voice_state(None), voice_state(channel)


def leave_after(guild, monkeypatch, minutes):
    """Make the member leave voice after some minutes."""
    slept = []

    async def sleep(_):  # noqa: RUF029 - replaces asyncio.sleep
        slept.append(1)
        if len(slept) > minutes:
            guild.fan.voice = None

    monkeypatch.setattr(sysRank, "asyncio", MagicMock(sleep=sleep))


@pytest.mark.parametrize("minutes", [1, 3])
async def test_voice_xp_per_minute(guild, levels, monkeypatch, minutes):
    channel = make_channel(guild, disnake.VoiceChannel)
    before, after = voice_states(channel)
    guild.fan.voice = after
    leave_after(guild, monkeypatch, minutes)
    await levels.on_voice_state_update(guild.fan, before, after)
    assert rank_row()[0][0] == minutes * sysRank.VOICE_XP


@pytest.mark.parametrize(
    "reason", ["alone", "afk", "deaf", "self_deaf", "mute", "self_mute"]
)
async def test_no_voice_xp_without_taking_part(
    guild, levels, monkeypatch, reason
):
    channel = make_channel(guild, disnake.VoiceChannel)
    before, after = voice_states(channel)
    if reason == "alone":
        channel.members = [guild.fan, guild.me]
    else:
        after = voice_state(channel, **{reason: True})
    guild.fan.voice = after
    leave_after(guild, monkeypatch, 3)
    await levels.on_voice_state_update(guild.fan, before, after)
    assert rank_row() == []


async def test_voice_xp_starts_again_with_company(guild, levels, monkeypatch):
    channel = make_channel(guild, disnake.VoiceChannel)
    before, after = voice_states(channel)
    company, channel.members = channel.members, [guild.fan]
    guild.fan.voice = after
    slept = []

    async def sleep(_):  # noqa: RUF029 - replaces asyncio.sleep
        slept.append(1)
        if len(slept) == 3:
            channel.members = company
        elif len(slept) == 5:
            guild.fan.voice = None

    monkeypatch.setattr(sysRank, "asyncio", MagicMock(sleep=sleep))
    await levels.on_voice_state_update(guild.fan, before, after)
    assert rank_row()[0][0] == 2 * sysRank.VOICE_XP


async def test_coming_back_does_not_double_the_voice_xp(
    guild, levels, monkeypatch
):
    monkeypatch.setattr(sysRank, "VOICE_DELAY", 60)
    before, after = voice_states(make_channel(guild, disnake.VoiceChannel))
    guild.fan.voice = after
    first = asyncio.create_task(
        levels.on_voice_state_update(guild.fan, before, after)
    )
    await asyncio.sleep(0)
    # The first loop still waits: the second event starts nothing
    await asyncio.wait_for(
        levels.on_voice_state_update(guild.fan, before, after), timeout=1
    )
    assert len(levels.in_voice) == 1
    first.cancel()
    await asyncio.wait([first])
    assert not levels.in_voice


def test_no_voice_xp_outside_voice(guild):
    assert not sysRank.earns_voice_xp(guild.fan)


async def test_member_leaving_voice_keeps_the_new_grade(guild, levels):
    channel = make_channel(guild, disnake.VoiceChannel)
    before, after = voice_states(channel)
    guild.fan.voice = after
    set_rank(5)

    async def add_xp(member, amount, real=levels.add_xp):
        xp = await real(member, amount)
        member.voice = None
        return xp

    levels.add_xp = add_xp
    await levels.on_voice_state_update(guild.fan, before, after)
    assert rank_row()[0][3] == "Bronze I"
    channel.send.assert_awaited_once()


async def test_voice_xp_ends(guild, levels, logs):
    channel = make_channel(guild, disnake.VoiceChannel)
    before, after = voice_states(channel)
    # Mute, bot and departure: no loop
    await levels.on_voice_state_update(guild.fan, after, after)
    await levels.on_voice_state_update(guild.fan, after, before)
    await levels.on_voice_state_update(guild.me, before, after)
    assert rank_row() == []
    # Not in voice any more when the event arrives
    await levels.on_voice_state_update(guild.fan, before, after)
    assert rank_row() == []
    # Daily limit reached
    guild.fan.voice = after
    set_rank(50, rate=0)
    await levels.on_voice_state_update(guild.fan, before, after)
    assert rank_row()[0][0] == 50
    # The new grade can't be announced
    sql("UPDATE ranking SET rate = 400")
    channel.send.side_effect = http_error(disnake.Forbidden, 403)
    await levels.on_voice_state_update(guild.fan, before, after)
    assert "Failed to add XP on voice channel" in logs()


@pytest.mark.parametrize(
    ("xp", "left"),
    [
        (0, 0),
        (50, 50),
        (100, 95),
        (101, 91),
        (1000, 980),
        (2500, 2470),
        (3000, 2950),
    ],
)
def test_decayed_xp(xp, left):
    assert sysRank.decayed_xp(xp) == left


async def test_daily_reset(levels):
    set_rank(153, 3, rate=0, grade="Bronze II")
    await levels.reset_rate_daly()
    assert rank_row() == [(143, 3, RATE_LIMIT_XP_DAILY, "Bronze I")]
    sql("UPDATE ranking SET xp = NULL, grade = NULL, rate = NULL")
    await levels.reset_rate_daly()
    assert rank_row() == [(0, 3, RATE_LIMIT_XP_DAILY, None)]
    # Removed from the ranking during the reset
    await levels.reset_member(GUILD_ID, 999)
    assert len(rank_row()) == 1


async def test_daily_reset_starts_once(levels):
    await levels.on_ready()
    task = levels.reset_rate_daly.get_task()
    await levels.on_ready()
    assert levels.reset_rate_daly.get_task() is task
    levels.cog_unload()


# Arrivals and departures


async def test_guild_join_and_leave(guild, logs):
    cog = guilds.Server(make_bot(guild))
    await cog.on_guild_join(guild)
    await cog.on_guild_remove(guild)
    assert "GUILD [+] Test guild" in logs()
    assert "GUILD [-] Test guild" in logs()


async def test_welcome_banner(guild):
    cog = members.Members(make_bot(guild))
    await cog.on_member_join(guild.fan)
    guild.chat.send.assert_not_called()
    await set_config(guild.id, "welcome_channel", guild.chat.id)
    await cog.on_member_join(guild.fan)
    banner = Image.open(guild.chat.send.await_args.kwargs["file"].fp)
    assert banner.format == "JPEG"
    assert banner.size == Image.open(files["join_banner"]).size
    red, green, blue = banner.getpixel((300, 175))
    assert red > 200
    assert max(green, blue) < 50


async def test_welcome_without_avatar(guild, logs):
    await set_config(guild.id, "welcome_channel", guild.chat.id)
    avatar = guild.fan.display_avatar.with_size.return_value
    avatar.read.side_effect = http_error()
    cog = members.Members(make_bot(guild))
    await cog.on_member_join(guild.fan)
    assert guild.fan.mention in embed_of(guild.chat.send).description
    assert "test error" in logs()


async def test_member_messages_are_translated(guild, levels, monkeypatch):
    await set_language(guild.id, "FR")
    french = get_language_file("FR")
    for key in ("welcome_channel", "leave_channel"):
        await set_config(guild.id, key, guild.chat.id)
    cog = members.Members(make_bot(guild))
    drawn = MagicMock(return_value=None)
    monkeypatch.setattr(members, "draw_banner", drawn)
    await cog.on_member_join(guild.fan)
    assert drawn.call_args.args[2] == "Bienvenue sur Test guild"
    title = french["Members"]["join"]["title"]
    assert embed_of(guild.chat.send).title == title
    await cog.on_member_remove(guild.fan)
    title = french["Members"]["leave"]["title"]
    assert embed_of(guild.chat.send).title == title
    set_rank(5)
    await levels.on_message(make_message(guild.chat, guild.fan))
    assert "Félicitations" in guild.chat.send.await_args.args[0]


async def test_leave_message(guild):
    cog = members.Members(make_bot(guild))
    await cog.on_member_remove(guild.fan)
    guild.chat.send.assert_not_called()
    await set_config(guild.id, "leave_channel", guild.chat.id)
    await cog.on_member_remove(guild.fan)
    assert guild.fan.mention in embed_of(guild.chat.send).description


# Server logs


@pytest.fixture
def journal(guild):
    """Cog of the server logs."""
    return serverlogs.ServerLogs(make_bot(guild))


def titles(guild):
    """Read the titles of the logs sent."""
    return [c.kwargs["embed"].title for c in guild.logs.send.await_args_list]


def test_cut_and_mention():
    assert serverlogs.cut("") is None
    assert serverlogs.cut("abc") == "abc"
    assert serverlogs.cut("abcdef", 5) == "ab..."
    assert serverlogs.mention(None) == "None"


async def test_message_delete_log(guild, journal):
    message = make_message(guild.chat, guild.fan, "x" * 2000)
    message.attachments = [MagicMock(filename="cat.png")]
    await journal.on_message_delete(message)
    embed = embed_of(guild.logs.send)
    assert len(field(embed, FIELDS["content"])) == 1024
    assert field(embed, FIELDS["attachments"]) == "cat.png"
    await journal.on_message_delete(make_message(guild.chat, guild.fan))
    embed = embed_of(guild.logs.send)
    assert field(embed, FIELDS["content"]) == FIELDS["none"]
    await journal.on_message_delete(make_message(guild.chat, guild.me))
    assert guild.logs.send.await_count == 2


async def test_message_edit_log(guild, journal):
    before = make_message(guild.chat, guild.fan, "old")
    after = make_message(guild.chat, guild.fan, "new")
    await journal.on_message_edit(before, after)
    embed = embed_of(guild.logs.send)
    assert field(embed, FIELDS["before"]) == "old"
    assert field(embed, FIELDS["after"]) == "new"
    assert after.jump_url in embed.description
    # A link preview edits the message without changing its text
    await journal.on_message_edit(after, after)
    guild.logs.send.assert_awaited_once()


async def test_member_join_log(guild, journal):
    await journal.on_member_join(guild.fan)
    assert not embed_of(guild.logs.send).fields
    guild.fan.created_at = datetime.now(UTC)
    await journal.on_member_join(guild.fan)
    assert field(embed_of(guild.logs.send), "⚠️") == FIELDS["newAccount"]


async def test_member_leave_log(guild, journal):
    await journal.on_member_remove(guild.fan)
    roles = field(embed_of(guild.logs.send), FIELDS["roles"])
    assert roles == guild.fan.top_role.mention
    guild.fan.roles, guild.fan.joined_at = [guild.default_role], None
    await journal.on_member_remove(guild.fan)
    assert not embed_of(guild.logs.send).fields
    assert sql("SELECT COUNT(*) FROM sanctions") == [(0,)]


@pytest.mark.parametrize(
    ("author", "target", "age", "saved"),
    [
        (MOD_ID, MEMBER_ID, 0, True),
        (BOT_ID, MEMBER_ID, 0, False),
        (MOD_ID, 999, 0, False),
        (MOD_ID, MEMBER_ID, 60, False),
    ],
)
async def test_manual_kick_is_saved(
    guild, journal, author, target, age, saved
):
    entry = audit_entry(guild.get_member(author), target, age)
    guild.audit_entries = [entry]
    await journal.on_member_remove(guild.fan)
    rows = sql("SELECT type, moderatorID FROM sanctions")
    assert rows == ([("kick", MOD_ID)] if saved else [])


async def test_missing_audit_permission_is_ignored(guild, journal, logs):
    guild.audit_logs.side_effect = http_error(disnake.Forbidden, 403)
    await journal.on_member_remove(guild.fan)
    assert titles(guild) == [LOGS["memberLeave"]["title"]]
    assert "Failed" not in logs()


def changed(guild, **attributes):
    """Copy the member with some changes."""
    member = make_member(guild, MEMBER_ID, "fan")
    member.roles = list(guild.fan.roles)
    for name, value in attributes.items():
        setattr(member, name, value)
    return member


async def test_nickname_log(guild, journal):
    await journal.on_member_update(guild.fan, changed(guild, nick="New"))
    embed = embed_of(guild.logs.send)
    assert field(embed, FIELDS["before"]) == FIELDS["none"]
    assert field(embed, FIELDS["after"]) == "New"


async def test_role_logs(guild, journal):
    role = make_role(guild)
    after = changed(guild, roles=[*guild.fan.roles, role])
    guild.audit_entries = [audit_entry(guild.mod, MEMBER_ID)]
    await journal.on_member_update(guild.fan, after)
    embed = embed_of(guild.logs.send)
    assert field(embed, FIELDS["added"]) == role.mention
    assert field(embed, FIELDS["by"]) == guild.mod.mention
    guild.audit_entries = []
    await journal.on_member_update(after, guild.fan)
    embed = embed_of(guild.logs.send)
    assert field(embed, FIELDS["removed"]) == role.mention
    assert len(embed.fields) == 1


async def test_manual_timeout_logs(guild, journal):
    until = datetime.now(UTC) + timedelta(minutes=10)
    muted = changed(guild, current_timeout=until)
    entry = audit_entry(guild.mod, MEMBER_ID)
    guild.audit_entries = [entry]
    # The entry is about something else than the timeout
    await journal.on_member_update(guild.fan, muted)
    assert sql("SELECT COUNT(*) FROM sanctions") == [(0,)]
    entry.after = MagicMock(spec=["timeout"])
    await journal.on_member_update(guild.fan, muted)
    await journal.on_member_update(muted, guild.fan)
    rows = sql("SELECT type, expiresAt FROM sanctions ORDER BY id")
    assert [row[0] for row in rows] == ["timeout", "untimeout"]
    assert abs(rows[0][1] - until.timestamp()) < 5


@pytest.mark.parametrize("action", ["ban", "unban"])
async def test_ban_logs(guild, journal, action):
    listener = getattr(journal, f"on_member_{action}")
    user = make_user()
    await listener(guild, user)
    assert titles(guild) == [LOGS[action]["title"]]
    # Unknown moderator: logged without a case
    guild.audit_entries = [audit_entry(None, user.id, reason="spam")]
    await listener(guild, user)
    by = field(embed_of(guild.logs.send), FIELDS["by"])
    assert by == "None"
    # Done by the bot: already logged by the command
    guild.audit_entries = [audit_entry(guild.me, user.id)]
    await listener(guild, user)
    assert guild.logs.send.await_count == 2
    guild.audit_entries = [audit_entry(guild.mod, user.id)]
    await listener(guild, user)
    assert sql("SELECT type FROM sanctions") == [(action,)]


@pytest.mark.parametrize("known", [True, False])
async def test_channel_and_role_logs(guild, journal, known):
    channel, role = make_channel(guild), make_role(guild)
    for target, listener in (
        (channel, journal.on_guild_channel_create),
        (channel, journal.on_guild_channel_delete),
        (role, journal.on_guild_role_create),
        (role, journal.on_guild_role_delete),
    ):
        if known:
            guild.audit_entries = [audit_entry(guild.mod, target.id)]
        await listener(target)
        embed = embed_of(guild.logs.send)
        assert len(embed.fields) == int(known)
        assert target.name in embed.description
    keys = ("channelCreate", "channelDelete", "roleCreate", "roleDelete")
    assert titles(guild) == [LOGS[key]["title"] for key in keys]


async def test_deleted_log_channel_skips_the_audit_log(guild, journal):
    del guild.channel_map[guild.logs.id]
    await journal.on_guild_channel_delete(guild.logs)
    guild.audit_logs.assert_not_called()


async def test_voice_logs(guild, journal):
    rooms = [make_channel(guild, disnake.VoiceChannel) for _ in range(2)]
    first, second = (MagicMock(channel=room) for room in rooms)
    nowhere = MagicMock(channel=None)
    await journal.on_voice_state_update(guild.fan, nowhere, first)
    await journal.on_voice_state_update(guild.fan, first, first)
    await journal.on_voice_state_update(guild.fan, first, second)
    await journal.on_voice_state_update(guild.fan, second, nowhere)
    await journal.on_voice_state_update(guild.me, nowhere, first)
    keys = ("voiceJoin", "voiceMove", "voiceLeave")
    assert titles(guild) == [LOGS[key]["title"] for key in keys]


async def test_a_failed_log_never_raises(guild, journal, logs, monkeypatch):
    monkeypatch.setattr(
        journal, "make_embed", MagicMock(side_effect=KeyError("text"))
    )
    message = make_message(guild.chat, guild.fan, "a")
    edited = make_message(guild.chat, guild.fan, "b")
    state = MagicMock(channel=None), MagicMock(channel=guild.chat)
    role = make_role(guild)
    for name, call in {
        "message delete": journal.on_message_delete(message),
        "message edit": journal.on_message_edit(message, edited),
        "member join": journal.on_member_join(guild.fan),
        "member remove": journal.on_member_remove(guild.fan),
        "member update": journal.on_member_update(
            guild.fan, changed(guild, nick="x")
        ),
        "member ban": journal.on_member_ban(guild, guild.fan),
        "member unban": journal.on_member_unban(guild, guild.fan),
        "channel create": journal.on_guild_channel_create(guild.chat),
        "channel delete": journal.on_guild_channel_delete(guild.chat),
        "role create": journal.on_guild_role_create(role),
        "role delete": journal.on_guild_role_delete(role),
        "voice state": journal.on_voice_state_update(guild.fan, *state),
    }.items():
        await call
        assert f"Failed to log {name}" in logs()


# Health and errors


def make_command(guild, age=0, options=()):
    """Build a slash command sent some seconds ago."""
    inter = make_inter(guild, guild.fan)
    inter.created_at = datetime.now(UTC) - timedelta(seconds=age)
    inter.data = MagicMock(options=list(options))
    inter.data.name = "ticket"
    return inter


async def test_late_interactions_are_logged(guild, logs):
    cog = health.Health(make_bot())
    try:
        await cog.on_application_command(make_command(guild))
        assert "after its creation" not in logs()
        await cog.on_application_command(make_command(guild, age=2))
        assert "/ticket received 2." in logs()
    finally:
        cog.cog_unload()


async def test_blocked_loop_is_logged(logs):
    cog = health.Health(make_bot())
    try:
        await cog.before_watchdog()
        await cog.watchdog()
        assert "blocked" not in logs()
        cog.last_tick = time.monotonic() - 5
        await cog.watchdog()
        assert "Event loop blocked for about 4.0s" in logs()
    finally:
        cog.cog_unload()


def test_command_path(guild):
    option = MagicMock(type=disnake.OptionType.string, options=[])
    add = MagicMock(type=disnake.OptionType.sub_command, options=[option])
    add.name = "add"
    group = MagicMock(type=disnake.OptionType.sub_command_group, options=[add])
    group.name = "type"
    assert errors.command_path(make_command(guild)) == "/ticket"
    inter = make_command(guild, options=[group])
    assert errors.command_path(inter) == "/ticket type add"


async def test_command_error_gives_a_code(guild, logs):
    cog, inter = errors.Errors(make_bot()), make_command(guild)
    error = commands.CommandInvokeError(ValueError("secret"))
    await cog.on_slash_command_error(inter, error)
    embed = embed_of(inter.send)
    assert embed.title == LANG["Error"]["title"]
    assert "secret" not in embed.description
    assert "ValueError: secret" in logs()
    inter.send.side_effect = http_error()
    await cog.on_slash_command_error(inter, error)
    assert "Failed to send the error of /ticket" in logs()


async def test_refused_and_late_commands(guild, logs):
    cog, inter = errors.Errors(make_bot()), make_command(guild)
    await cog.on_slash_command_error(inter, commands.NotOwner("no"))
    assert embed_of(inter.send).description == LANG["Error"]["refused"]
    assert "Traceback" not in logs()
    inter.send.reset_mock()
    late = commands.CommandInvokeError(disnake.InteractionTimedOut(inter))
    await cog.on_slash_command_error(inter, late)
    inter.send.assert_not_called()
    assert "answered too late" in logs()
