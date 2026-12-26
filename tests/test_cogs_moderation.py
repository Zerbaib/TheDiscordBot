"""Sanction, warn, auto-sanction and purge commands."""

import time
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import disnake
import pytest

from src.modules.moderation import autosanction, purge, sanctions, warn
from src.utils.guildconfig import set_config
from src.utils.modlog import MAX_TIMEOUT, record_manual_sanction
from tests.helpers import (
    GUILD_ID,
    LANG,
    MEMBER_ID,
    MOD_ID,
    audit_entry,
    call,
    embed_of,
    field,
    http_error,
    make_bot,
    make_channel,
    make_guild,
    make_inter,
    make_member,
    make_message,
    make_user,
    next_id,
    sql,
)

MOD = LANG["Moderation"]
AUTO = LANG["AutoSanction"]


@pytest.fixture
async def guild():
    """Guild with a log channel and a member to sanction."""
    guild = make_guild()
    guild.logs = make_channel(guild, name="logs")
    guild.target = make_member(guild, MEMBER_ID, "target")
    await set_config(guild.id, "log_channel", guild.logs.id)
    return guild


@pytest.fixture
def inter(guild):
    """Command run by a moderator."""
    return make_inter(guild, make_member(guild, MOD_ID, "mod", position=10))


@pytest.fixture
def cog(guild):
    """Cog of the sanctions."""
    return sanctions.Sanctions(make_bot(guild))


def saved():
    """Sanctions of the database: (type, user, reason, active)."""
    return sql("SELECT type, userID, reason, active FROM sanctions")


def error_of(inter):
    """Error shown to the moderator."""
    kwargs = inter.response.send_message.await_args.kwargs
    assert kwargs["ephemeral"]
    return kwargs["embed"].description


async def test_timeout(guild, inter, cog):
    await call(
        cog.timeout, cog, inter, member=guild.target, duration="1h", reason="x"
    )
    guild.target.timeout.assert_awaited_once_with(
        duration=3600, reason="mod: x"
    )
    guild.target.send.assert_awaited_once()
    assert saved() == [("timeout", MEMBER_ID, "x", 1)]
    guild.logs.send.assert_awaited_once()


@pytest.mark.parametrize(
    ("duration", "key"),
    [("abc", "invalidDuration"), (f"{MAX_TIMEOUT + 1}s", "tooLong")],
)
async def test_timeout_checks_the_duration(guild, inter, cog, duration, key):
    await call(cog.timeout, cog, inter, member=guild.target, duration=duration)
    assert error_of(inter) == MOD["errors"][key]
    guild.target.timeout.assert_not_called()
    assert saved() == []


async def test_untimeout(guild, inter, cog):
    await call(cog.untimeout, cog, inter, member=guild.target)
    assert error_of(inter) == MOD["errors"]["notTimedOut"]
    guild.target.current_timeout = datetime.now(UTC) + timedelta(hours=1)
    await call(cog.untimeout, cog, inter, member=guild.target)
    assert guild.target.timeout.await_args.kwargs["duration"] is None
    assert saved() == [("untimeout", MEMBER_ID, MOD["noReason"], 1)]


async def test_kick_sends_the_dm_first(guild, inter, cog):
    await call(cog.kick, cog, inter, member=guild.target)
    names = [c[0] for c in guild.target.mock_calls]
    assert names.index("send") < names.index("kick")
    assert saved() == [("kick", MEMBER_ID, MOD["noReason"], 1)]


async def test_softban_bans_then_unbans(guild, inter, cog):
    await call(cog.softban, cog, inter, member=guild.target)
    names = [c[0] for c in guild.mock_calls if c[0] in {"ban", "unban"}]
    assert names == ["ban", "unban"]
    kept = guild.ban.await_args.kwargs["clean_history_duration"]
    assert kept == timedelta(days=7)
    assert saved()[0][0] == "softban"


async def test_ban_member_and_outside_user(guild, inter, cog):
    await call(cog.ban, cog, inter, user=guild.target, delete_messages=24)
    guild.target.send.assert_awaited_once()
    kept = guild.ban.await_args.kwargs["clean_history_duration"]
    assert kept == timedelta(days=1)
    user = make_user()
    await call(cog.ban, cog, inter, user=user, duration="1d")
    user.send.assert_not_called()
    assert [row[0] for row in saved()] == ["ban", "tempban"]
    expires = sql("SELECT expiresAt FROM sanctions ORDER BY id")
    assert expires[0] == (None,)
    assert abs(expires[1][0] - time.time() - 86400) < 5


async def test_ban_checks_the_duration(guild, inter, cog):
    await call(cog.ban, cog, inter, user=guild.target, duration="soon")
    assert error_of(inter) == MOD["errors"]["invalidDuration"]
    guild.ban.assert_not_called()


@pytest.mark.parametrize("name", ["timeout", "kick", "ban", "softban"])
async def test_sanctions_respect_the_hierarchy(guild, inter, cog, name):
    admin = make_member(guild, position=40)
    options = {"user" if name == "ban" else "member": admin}
    if name == "timeout":
        options["duration"] = "1h"
    await call(getattr(cog, name), cog, inter, **options)
    assert error_of(inter) == MOD["errors"]["hierarchy"]
    guild.ban.assert_not_called()
    admin.kick.assert_not_called()
    admin.timeout.assert_not_called()
    assert saved() == []


async def test_unban(guild, inter, cog):
    guild.fetch_ban.side_effect = http_error(disnake.NotFound, 404)
    await call(cog.unban, cog, inter, user_id=MEMBER_ID)
    assert error_of(inter) == MOD["errors"]["notBanned"]

    await call(cog.ban, cog, inter, user=guild.target, duration="1d")
    guild.fetch_ban.side_effect = None
    guild.fetch_ban.return_value = MagicMock(user=guild.target)
    await call(cog.unban, cog, inter, user_id=MEMBER_ID)
    guild.unban.assert_awaited_once()
    assert [(row[0], row[3]) for row in saved()] == [
        ("tempban", 0),
        ("unban", 1),
    ]


def add_tempban(guild_id=GUILD_ID, user_id=MEMBER_ID, ends_in=-1):
    """Save a temporary ban."""
    now = int(time.time())
    sql(
        "INSERT INTO sanctions (guildID, userID, moderatorID, type, "
        "createdAt, expiresAt) VALUES (%s, %s, %s, 'tempban', %s, %s)",
        guild_id,
        user_id,
        MOD_ID,
        now,
        now + ends_in,
    )


async def test_expired_tempbans_are_lifted_once(guild, cog):
    cog.bot.fetch_user.return_value = guild.target
    add_tempban()
    add_tempban(user_id=99, ends_in=3600)
    add_tempban(guild_id=404)
    await cog.check_tempbans()
    await cog.check_tempbans()
    guild.unban.assert_awaited_once()
    active = sql(
        "SELECT userID FROM sanctions WHERE active AND type = 'tempban'"
    )
    assert active == [(99,)]
    guild.logs.send.assert_awaited_once()


async def test_expired_tempban_already_lifted_by_hand(guild, cog):
    guild.unban.side_effect = http_error(disnake.NotFound, 404)
    add_tempban()
    await cog.check_tempbans()
    assert [row[0] for row in saved()] == ["tempban"]


async def test_tempban_check_survives_an_error(guild, cog, logs):
    guild.unban.side_effect = http_error()
    add_tempban()
    await cog.check_tempbans()
    assert "Failed to check temporary bans" in logs()


async def test_failed_unban_is_tried_again(guild, cog):
    cog.bot.fetch_user.side_effect = make_user
    add_tempban(user_id=98)
    add_tempban(user_id=99)
    # Discord fails for the first user only
    guild.unban.side_effect = [http_error(), None]
    await cog.check_tempbans()
    active = "SELECT userID FROM sanctions WHERE active AND type = 'tempban'"
    assert sql(active) == [(98,)]
    guild.unban.side_effect = None
    await cog.check_tempbans()
    assert sql(active) == []
    assert guild.unban.await_args.args[0].id == 98
    await cog.check_tempbans()
    assert guild.unban.await_count == 3


async def test_a_new_ban_replaces_the_previous_tempban(guild, inter, cog):
    # Otherwise the end of the old one lifts the permanent ban
    await call(cog.ban, cog, inter, user=guild.target, duration="1d")
    await call(cog.ban, cog, inter, user=guild.target)
    sql("UPDATE sanctions SET expiresAt = 1 WHERE type = 'tempban'")
    await cog.check_tempbans()
    guild.unban.assert_not_called()


async def test_a_manual_unban_ends_the_tempban(guild, inter, cog):
    await call(cog.ban, cog, inter, user=guild.target, duration="1d")
    entry = audit_entry(inter.author, MEMBER_ID)
    await record_manual_sanction(guild, guild.target, entry, "unban")
    # Another member and another action change nothing
    add_tempban(user_id=99, ends_in=3600)
    await call(cog.kick, cog, inter, member=make_member(guild, 99))
    active = sql(
        "SELECT userID FROM sanctions WHERE active AND type = 'tempban'"
    )
    assert active == [(99,)]


async def test_tempban_loop_starts_once(cog):
    await cog.on_ready()
    task = cog.check_tempbans.get_task()
    await cog.on_ready()
    assert cog.check_tempbans.get_task() is task
    cog.cog_unload()


async def test_warn_applies_the_auto_sanction(guild, inter):
    rules = autosanction.AutoSanction(make_bot())
    await call(
        rules.add, rules, inter, warns=2, action="timeout", duration="1h"
    )
    cog = warn.Warn(make_bot())
    await call(cog.warn, cog, inter, member=guild.target, reason="a")
    inter.followup.send.assert_not_called()
    guild.target.timeout.assert_not_called()
    await call(cog.warn, cog, inter, member=guild.target, reason="b")
    guild.target.timeout.assert_awaited_once()
    assert "(1h)" in inter.followup.send.await_args.args[0]
    assert [row[0] for row in saved()] == ["warn", "warn", "timeout"]


async def test_warn_without_duration_and_hierarchy(guild, inter):
    rules = autosanction.AutoSanction(make_bot())
    await call(rules.add, rules, inter, warns=1, action="kick")
    cog = warn.Warn(make_bot())
    await call(cog.warn, cog, inter, member=guild.target)
    guild.target.kick.assert_awaited_once()
    await call(cog.warn, cog, inter, member=inter.author)
    assert error_of(inter) == MOD["errors"]["self"]


async def test_warnings_history(guild, inter):
    cog = warn.Warn(make_bot())
    await call(cog.warnings, cog, inter, user=guild.target)
    text = MOD["warnings"]["empty"].format(user=guild.target.mention)
    assert error_of(inter) == text
    for n in range(12):
        await call(cog.warn, cog, inter, member=guild.target, reason=f"why{n}")
    await call(cog.warnings, cog, inter, user=guild.target)
    embed = embed_of(inter.response.send_message)
    assert "`12`" in embed.description
    assert "why11" in embed.description
    assert "why1\n" not in embed.description
    assert "12" in embed.footer.text


async def test_delwarn(guild, inter):
    cog = warn.Warn(make_bot())
    await call(cog.delwarn, cog, inter, case=1)
    assert error_of(inter) == MOD["errors"]["notFound"].format(id=1)
    await call(cog.warn, cog, inter, member=guild.target)
    case = sql("SELECT id FROM sanctions")[0][0]
    guild.logs.send.reset_mock()
    await call(cog.delwarn, cog, inter, case=case)
    assert saved() == []
    assert guild.target.mention in embed_of(guild.logs.send).description

    # A case of another guild can't be removed
    add_tempban(guild_id=404)
    case = sql("SELECT id FROM sanctions")[0][0]
    await call(cog.delwarn, cog, inter, case=case)
    assert len(saved()) == 1


async def test_delwarn_refuses_a_running_tempban(guild, inter, cog):
    # Its row holds the end of the ban: without it, nobody is unbanned
    warns = warn.Warn(make_bot())
    await call(cog.ban, cog, inter, user=guild.target, duration="1d")
    case = sql("SELECT id FROM sanctions")[0][0]
    await call(warns.delwarn, warns, inter, case=case)
    assert len(saved()) == 1
    assert error_of(inter) == MOD["errors"]["activeTempban"].format(id=case)
    # Once the ban is over, the case can be removed
    sql("UPDATE sanctions SET active = 0")
    await call(warns.delwarn, warns, inter, case=case)
    assert saved() == []


async def test_clearwarns_keeps_the_other_sanctions(guild, inter):
    cog = warn.Warn(make_bot())
    await call(cog.clearwarns, cog, inter, user=guild.target)
    guild.logs.send.assert_not_called()
    await call(cog.warn, cog, inter, member=guild.target)
    add_tempban()
    guild.logs.send.reset_mock()
    await call(cog.clearwarns, cog, inter, user=guild.target)
    assert [row[0] for row in saved()] == ["tempban"]
    guild.logs.send.assert_awaited_once()


async def test_autosanction_rules(inter):
    cog = autosanction.AutoSanction(make_bot())
    send = inter.response.send_message
    await call(cog.autosanction, cog, inter)
    await call(cog.list_rules, cog, inter)
    assert embed_of(send).description == AUTO["empty"]
    await call(cog.add, cog, inter, warns=5, action="ban", duration="1h")
    await call(cog.add, cog, inter, warns=3, action="tempban", duration="1d")
    await call(cog.add, cog, inter, warns=5, action="kick")
    assert sql("SELECT warns, action, duration FROM auto_sanctions") == [
        (3, "tempban", 86400),
        (5, "kick", None),
    ]
    await call(cog.list_rules, cog, inter)
    lines = embed_of(send).description.splitlines()
    assert len(lines) == 2
    assert "(1d)" in lines[0]
    await call(cog.remove, cog, inter, warns=3)
    send.assert_awaited_with(AUTO["removed"].format(warns=3), ephemeral=True)
    await call(cog.remove, cog, inter, warns=3)
    send.assert_awaited_with(AUTO["notFound"].format(warns=3), ephemeral=True)


@pytest.mark.parametrize(
    ("action", "duration", "key"),
    [
        ("timeout", None, "invalidDuration"),
        ("tempban", "x", "invalidDuration"),
        ("timeout", "29d", "tooLong"),
    ],
)
async def test_autosanction_checks_the_duration(inter, action, duration, key):
    cog = autosanction.AutoSanction(make_bot())
    await call(cog.add, cog, inter, warns=1, action=action, duration=duration)
    assert error_of(inter) == MOD["errors"][key]
    assert sql("SELECT COUNT(*) FROM auto_sanctions") == [(0,)]


async def test_autosanction_limit(inter):
    cog = autosanction.AutoSanction(make_bot())
    for warns in range(1, autosanction.MAX_RULES + 2):
        await call(cog.add, cog, inter, warns=warns, action="kick")
    count = sql("SELECT COUNT(*) FROM auto_sanctions")
    assert count == [(autosanction.MAX_RULES,)]
    # An existing rule can still be changed
    await call(cog.add, cog, inter, warns=1, action="ban")
    assert sql("SELECT action FROM auto_sanctions WHERE warns = 1") == [
        ("ban",)
    ]


async def test_purge(guild, inter):
    channel = inter.channel = make_channel(guild)
    messages = [make_message(channel, guild.target) for _ in range(2)]
    messages.append(make_message(channel, inter.author))

    async def purge_messages(limit, check):  # noqa: RUF029 - async in disnake
        return [m for m in messages[:limit] if check(m)]

    channel.purge.side_effect = purge_messages
    cog = purge.Purge(make_bot())
    await call(cog.purge, cog, inter, amount=100)
    answer = embed_of(inter.edit_original_response).description
    assert answer == MOD["purge"]["description"].format(count=3)
    await call(cog.purge, cog, inter, amount=100, member=guild.target)
    answer = embed_of(inter.edit_original_response).description
    assert answer == MOD["purge"]["description"].format(count=2)
    log = embed_of(guild.logs.send)
    assert "target" in field(log, LANG["Logs"]["fields"]["member"])


async def test_purge_ignores_the_other_channels(guild, inter):
    inter.channel = make_channel(guild, disnake.CategoryChannel)
    cog = purge.Purge(make_bot())
    await call(cog.purge, cog, inter, amount=next_id())
    inter.response.defer.assert_not_called()
