"""Shared code of the sanctions and of the tickets."""

import time
from datetime import timedelta
from unittest.mock import MagicMock

import disnake
import pytest

from src.utils import modlog, ticket
from src.utils.guildconfig import set_config
from src.utils.modlog import Sanction
from tests.helpers import (
    BOT_ID,
    LANG,
    MEMBER_ID,
    MOD_ID,
    OWNER_ID,
    aiter_of,
    audit_entry,
    embed_of,
    field,
    http_error,
    make_channel,
    make_guild,
    make_inter,
    make_member,
    make_message,
    make_role,
    make_user,
    sql,
)

FIELDS = LANG["Logs"]["fields"]


@pytest.fixture
async def server():
    """Guild with a log channel, a moderator and a member."""
    guild = make_guild()
    guild.logs = make_channel(guild, name="logs")
    guild.mod = make_member(guild, MOD_ID, "mod", position=10)
    guild.target = make_member(guild, MEMBER_ID, "target")
    await set_config(guild.id, "log_channel", guild.logs.id)
    return guild


async def test_send_log(server, logs):
    embed = disnake.Embed(title="x")
    await modlog.send_log(server, embed)
    assert embed_of(server.logs.send) is embed
    assert embed.timestamp
    server.logs.send.side_effect = http_error()
    await modlog.send_log(server, embed)
    assert "Failed to send log" in logs()
    await set_config(server.id, "log_channel", None)
    server.logs.send.reset_mock()
    await modlog.send_log(server, embed)
    server.logs.send.assert_not_called()


async def test_finish_sanction_saves_answers_and_logs(server):
    inter = make_inter(server, server.mod)
    sanction = Sanction(
        server, server.target, server.mod, "timeout", "spam", 90
    )
    now = int(time.time())
    await modlog.finish_sanction(inter, LANG, sanction)
    rows = sql(
        "SELECT id, userID, moderatorID, type, reason, expiresAt, active "
        "FROM sanctions"
    )
    assert rows[0][:5] == (
        sanction.case_id,
        MEMBER_ID,
        MOD_ID,
        "timeout",
        "spam",
    )
    assert rows[0][5] - now in {90, 91}
    assert rows[0][6] == 1
    answer = embed_of(inter.edit_original_response)
    assert "spam" in answer.description
    assert "1m 30s" in answer.description
    log = embed_of(server.logs.send)
    assert field(log, FIELDS["duration"]) == "1m 30s"
    assert field(log, FIELDS["reason"]) == "spam"
    assert str(MEMBER_ID) in field(log, FIELDS["member"])


async def test_permanent_sanction_shows_no_duration(server):
    sanction = Sanction(server, server.target, server.mod, "kick", "x")
    assert (sanction.until, sanction.duration) == (None, None)
    assert sanction.audit_reason == "mod: x"
    await modlog.log_sanction(sanction)
    names = [f.name for f in embed_of(server.logs.send).fields]
    assert FIELDS["duration"] not in names


async def test_dm_sanction(server):
    sanction = Sanction(server, server.target, server.mod, "tempban", "x", 60)
    await modlog.dm_sanction(sanction)
    embed = embed_of(server.target.send)
    assert str(sanction.until) in embed.description
    assert server.name in embed.title
    server.target.send.side_effect = http_error(disnake.Forbidden, 403)
    await modlog.dm_sanction(sanction)


def test_check_target(server):
    inter = make_inter(server, server.mod)
    above = make_member(server, position=20)
    same_role = make_member(server)
    same_role.top_role = server.mod.top_role
    over_bot = make_member(server, position=60)

    def check(target, author=server.mod):
        inter.author = author
        return modlog.check_target(inter, target)

    owner = server.get_member(OWNER_ID)
    assert check(server.target) is None
    assert check(make_user()) is None
    assert check(server.mod) == "self"
    assert check(owner, owner) == "self"
    assert check(owner) == "owner"
    assert check(server.get_member(BOT_ID)) == "bot"
    assert check(above) == "hierarchy"
    assert check(same_role) == "hierarchy"
    assert check(above, owner) is None
    assert check(over_bot, owner) == "botHierarchy"


async def add_rule(action, duration=None, warns=1):
    """Add an auto-sanction rule."""
    sql(
        "INSERT INTO auto_sanctions VALUES (%s, %s, %s, %s)",
        1000,
        warns,
        action,
        duration,
    )


async def warn(guild):
    """Save one warn of the target."""
    await modlog.add_sanction(
        Sanction(guild, guild.target, guild.mod, "warn", "x")
    )


@pytest.mark.parametrize("action", modlog.AUTO_ACTIONS)
async def test_auto_sanction_actions(server, action):
    seconds = 3600 if action in {"timeout", "tempban"} else None
    await add_rule(action, seconds)
    await warn(server)
    sanction = await modlog.apply_auto_sanction(server, server.target)
    assert (sanction.action, sanction.seconds) == (action, seconds)
    assert sanction.moderator is server.me
    called = {
        "timeout": server.target.timeout,
        "kick": server.target.kick,
    }.get(action, server.ban)
    called.assert_awaited_once()
    if action == "timeout":
        assert called.await_args.kwargs["duration"] == 3600
    elif action != "kick":
        kwargs = called.await_args.kwargs
        assert kwargs["clean_history_duration"] == timedelta(0)
    server.target.send.assert_awaited_once()
    assert (action,) in sql("SELECT type FROM sanctions")


async def test_auto_sanction_is_skipped(server, logs):
    await warn(server)
    assert await modlog.apply_auto_sanction(server, server.target) is None
    await add_rule("kick", warns=2)
    assert await modlog.apply_auto_sanction(server, server.target) is None
    await warn(server)
    server.target.top_role = make_role(server, position=70)
    assert await modlog.apply_auto_sanction(server, server.target) is None
    server.target.kick.assert_not_called()
    assert "member above the bot" in logs()


async def test_manual_sanction_uses_the_audit_log(server):
    entry = audit_entry(server.mod, MEMBER_ID, reason="rude")
    sanction = await modlog.record_manual_sanction(
        server, server.target, entry, "ban"
    )
    assert (sanction.moderator, sanction.reason) == (server.mod, "rude")
    entry = audit_entry(disnake.Object(MOD_ID), MEMBER_ID)
    sanction = await modlog.record_manual_sanction(
        server, server.target, entry, "timeout", 60
    )
    assert sanction.moderator is server.mod
    assert sanction.reason == LANG["Moderation"]["noReason"]
    for unknown in (None, disnake.Object(999)):
        entry = audit_entry(unknown, MEMBER_ID)
        assert not await modlog.record_manual_sanction(
            server, server.target, entry, "ban"
        )
    assert sql("SELECT COUNT(*) FROM sanctions") == [(2,)]


@pytest.mark.parametrize(
    ("emoji", "valid"),
    [
        ("🎫", True),
        ("<:name:123456789012345678>", True),
        ("<a:name:123456789012345678>", True),
        ("<:name:12>", False),
        ("abc", False),
        ("🎫 🎫", False),
        ("🎫" * 9, False),
    ],
)
def test_valid_emoji(emoji, valid):
    assert ticket.valid_emoji(emoji) is valid


def add_type(guild, name, emoji=None, description=None):
    """Add a ticket type, return its id."""
    sql(
        "INSERT INTO ticket_types (guildID, name, emoji, description) "
        "VALUES (%s, %s, %s, %s)",
        guild.id,
        name,
        emoji,
        description,
    )
    return sql("SELECT MAX(id) FROM ticket_types")[0][0]


async def test_panel_without_type_has_a_default_button(server):
    embed, buttons = await ticket.build_panel(server, LANG)
    assert [b.custom_id for b in buttons] == [f"{ticket.OPEN_PREFIX}0"]
    assert embed.thumbnail.url is None


async def test_panel_has_one_button_per_type(server):
    first = add_type(server, "Support", "🛠️", "Get help")
    second = add_type(server, "Report")
    server.icon = MagicMock(url="https://cdn.test/icon.png")
    embed, buttons = await ticket.build_panel(server, LANG)
    assert [b.custom_id for b in buttons] == [
        f"{ticket.OPEN_PREFIX}{first}",
        f"{ticket.OPEN_PREFIX}{second}",
    ]
    assert [b.label for b in buttons] == ["Support", "Report"]
    assert "Get help" in embed.description
    assert embed.thumbnail.url == server.icon.url


async def test_send_panel_replaces_the_previous_one(server, logs):
    channel = make_channel(server)
    assert await ticket.refresh_panel(server)
    first = await ticket.send_panel(server, channel, LANG)
    old = channel.get_partial_message.return_value
    old.delete.assert_not_called()
    second = await ticket.send_panel(server, channel, LANG)
    channel.get_partial_message.assert_called_with(first.id)
    old.delete.assert_awaited_once()
    assert sql(
        "SELECT ticket_panel_channel, ticket_panel_message FROM guilds"
    ) == [(channel.id, second.id)]

    assert await ticket.refresh_panel(server)
    old.edit.assert_awaited_once()
    old.edit.side_effect = http_error(disnake.NotFound, 404)
    assert await ticket.refresh_panel(server)
    old.edit.side_effect = http_error(status=400)
    assert not await ticket.refresh_panel(server)
    assert "Failed to refresh the ticket panel" in logs()

    del server.channel_map[channel.id]
    assert await ticket.refresh_panel(server)
    await ticket.send_panel(server, make_channel(server), LANG)
    old.delete.assert_awaited_once()


def test_is_staff(server):
    role = make_role(server)
    config = {"support_role": None}
    assert not ticket.is_staff(server.target, config)
    config["support_role"] = role.id
    assert not ticket.is_staff(server.target, config)
    server.target.roles.append(role)
    assert ticket.is_staff(server.target, config)
    admin = make_member(server, manage_channels=True)
    assert ticket.is_staff(admin, {"support_role": None})


async def test_transcript(server):
    channel = make_channel(server)
    text = make_message(channel, server.target, "hello")
    rich = make_message(channel, server.me)
    rich.embeds = [
        disnake.Embed(title="Title", description="Body"),
        disnake.Embed(),
    ]
    rich.attachments = [MagicMock(url="https://cdn.test/a.png")]
    channel.history.side_effect = lambda **_: aiter_of([text, rich])
    row = (1, server.id, 7, channel.id, MEMBER_ID, "Support", 0)
    closing = ticket.Closing(channel, row, server.mod, "done", closed_at=3600)
    data, count = await ticket.build_transcript(closing, LANG)
    lines = data.decode()
    assert count == 2
    assert closing.number == "0007"
    assert "0007" in lines
    assert "1970-01-01 01:00" in lines
    assert "[2024-05-01 12:30] target : hello" in lines
    assert "[Embed] Title — Body" in lines
    assert "https://cdn.test/a.png" in lines
    del server.member_map[MEMBER_ID]
    data, _ = await ticket.build_transcript(closing, LANG)
    assert f"{MEMBER_ID} ({MEMBER_ID})" in data.decode()
