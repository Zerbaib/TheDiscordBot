"""The /automod command and the check of the messages."""

import asyncio

import disnake
import pytest

from src.modules.moderation import automod
from src.utils import automod as rules
from tests.helpers import (
    LANG,
    MEMBER_ID,
    MOD_ID,
    call,
    embed_of,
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

TEXTS = LANG["AutoMod"]


@pytest.fixture
def guild():
    """Guild with a member, a moderator and a channel."""
    guild = make_guild()
    guild.fan = make_member(guild, MEMBER_ID, "fan")
    guild.mod = make_member(
        guild, MOD_ID, "mod", position=20, manage_messages=True
    )
    guild.chat = make_channel(guild)
    return guild


@pytest.fixture
def cog(guild):
    """Cog of the automod."""
    return automod.AutoMod(make_bot(guild))


async def run(cog, guild, name, /, **options):
    """Run a sub command, return the text of the answer."""
    inter = make_inter(guild, guild.mod, guild.chat)
    await call(getattr(cog, name), cog, inter, **options)
    return embed_of(inter.response.send_message).description


async def send(cog, guild, content, author=None, channel=None):
    """Send a message, tell if it has been deleted."""
    message = make_message(channel or guild.chat, author or guild.fan, content)
    await cog.on_message(message)
    return message.delete.await_count == 1


def warns():
    """Read the reasons of the warns."""
    rows = sql("SELECT reason FROM sanctions WHERE type = 'warn' ORDER BY id")
    return [reason for (reason,) in rows]


async def test_everything_is_off_by_default(guild, cog):
    for _ in range(rules.SPAM_MESSAGES * 2):
        assert not await send(cog, guild, "https://x.test discord.gg/abc")
    assert warns() == []


@pytest.mark.parametrize(
    ("name", "refused", "accepted"),
    [
        ("invites", "join DISCORD.gg/abc", "https://example.test"),
        ("invites", "https://discord.com/invite/abc", "discord is nice"),
        ("links", "see https://example.test", "http is a protocol"),
        ("links", "www.example.test", "awww.cute"),
        ("links", "discord.gg/abc", "1.5/2"),
        ("words", "What a BÀD\u200b word", "badge"),
        ("words", "so  very\nrude!", "very, rude"),
    ],
)
async def test_filters(guild, cog, name, refused, accepted):
    await run(cog, guild, "word", word="Bad")
    await run(cog, guild, "word", word="véry rude")
    assert not await send(cog, guild, refused)
    text = await run(cog, guild, "set_filter", name=name, enabled=True)
    assert text == TEXTS["done"]["on"].format(name=TEXTS["filters"][name])
    assert not await send(cog, guild, accepted)
    assert await send(cog, guild, refused)
    assert warns() == [TEXTS["reasons"][name]]
    guild.fan.send.assert_awaited_once()
    text = await run(cog, guild, "set_filter", name=name, enabled=False)
    assert text == TEXTS["done"]["off"].format(name=TEXTS["filters"][name])
    assert not await send(cog, guild, refused)


async def test_filters_do_not_change_each_other(guild, cog):
    await run(cog, guild, "set_filter", name="links", enabled=True)
    await run(cog, guild, "set_filter", name="spam", enabled=True)
    await run(cog, guild, "set_filter", name="spam", enabled=False)
    assert (await rules.get_automod(guild.id)).filters == {"links"}
    with pytest.raises(ValueError, match="guildID"):
        await run(cog, guild, "set_filter", name="guildID", enabled=True)


async def test_spam(guild, cog, monkeypatch):
    await run(cog, guild, "set_filter", name="spam", enabled=True)
    sent = [
        make_message(guild.chat, guild.fan, "hi")
        for _ in range(rules.SPAM_MESSAGES)
    ]
    for message in sent[:-1]:
        await cog.on_message(message)
        message.delete.assert_not_called()
    # Someone else does not count
    await send(cog, guild, "hello", make_member(guild))
    await cog.on_message(sent[-1])
    for message in sent:
        message.delete.assert_awaited_once()
    assert warns() == [TEXTS["reasons"]["spam"]]
    # Slow messages are not spam
    now = [0.0]
    clock = type("Clock", (), {"monotonic": lambda: now[0]})
    monkeypatch.setattr(rules, "time", clock)
    for _ in range(rules.SPAM_MESSAGES * 2):
        now[0] += rules.SPAM_SECONDS / 2
        assert not await send(cog, guild, "slow")


async def test_spam_tracker_forgets_old_members(guild, monkeypatch):
    now = [0.0]
    clock = type("Clock", (), {"monotonic": lambda: now[0]})
    monkeypatch.setattr(rules, "time", clock)
    monkeypatch.setattr(rules, "MAX_TRACKED", 3)
    tracker = rules.SpamTracker()
    message = make_message(guild.chat, guild.fan)
    for user_id in range(4):
        tracker.add((1, user_id), message)
    now[0] = rules.SPAM_SECONDS
    tracker.add((1, 9), message)
    assert set(tracker.recent) == {(1, 9)}


async def test_messages_in_a_row_give_one_warn(guild, cog, monkeypatch):
    sql(
        "INSERT INTO auto_sanctions (guildID, warns, action, duration) "
        "VALUES (%s, 2, 'timeout', 60)",
        guild.id,
    )
    await run(cog, guild, "set_filter", name="links", enabled=True)
    deleted = await asyncio.gather(
        *[send(cog, guild, "https://x.test") for _ in range(4)]
    )
    assert all(deleted)
    assert len(warns()) == 1
    guild.fan.timeout.assert_not_called()
    # Later, the second warn triggers the rule of /autosanction
    monkeypatch.setattr(automod, "WARN_DELAY", 0)
    assert await send(cog, guild, "https://x.test")
    assert len(warns()) == 2
    guild.fan.timeout.assert_awaited_once()


async def test_edited_message(guild, cog):
    await run(cog, guild, "set_filter", name="links", enabled=True)
    before = make_message(guild.chat, guild.fan, "hello")
    after = make_message(guild.chat, guild.fan, "https://x.test")
    await cog.on_message_edit(after, after)
    after.delete.assert_not_called()
    await cog.on_message_edit(before, after)
    after.delete.assert_awaited_once()


async def test_who_is_ignored(guild, cog):
    await run(cog, guild, "set_filter", name="links", enabled=True)
    link = "https://x.test"
    admin = make_member(guild, administrator=True)
    helper = make_member(guild, moderate_members=True)
    robot = make_member(guild, bot=True)
    for author in (guild.mod, admin, helper, robot, make_user()):
        assert not await send(cog, guild, link, author)
    private = make_channel(guild)
    private.guild = None
    assert not await send(cog, guild, link, channel=private)


async def test_exempt_roles_and_channels(guild, cog):
    await run(cog, guild, "set_filter", name="links", enabled=True)
    link = "https://x.test"
    role = make_role(guild)
    text = await run(cog, guild, "exempt_role", role=role)
    assert text == TEXTS["done"]["exempt"].format(target=role.mention)
    vip = make_member(guild)
    assert await send(cog, guild, link, vip)
    vip.roles.append(role)
    assert not await send(cog, guild, link, vip)
    text = await run(cog, guild, "exempt_role", role=role)
    assert text == TEXTS["done"]["checked"].format(target=role.mention)
    assert await send(cog, guild, link, vip)

    category = make_channel(guild, disnake.CategoryChannel)
    guild.chat.category_id = category.id
    thread = make_channel(guild, disnake.Thread)
    thread.parent_id = guild.chat.id
    assert await send(cog, guild, link)
    await run(cog, guild, "exempt_channel", channel=category)
    assert not await send(cog, guild, link)
    await run(cog, guild, "exempt_channel", channel=guild.chat)
    assert not await send(cog, guild, link, channel=thread)


async def test_words_and_show(guild, cog):
    text = await run(cog, guild, "show")
    assert text.count(TEXTS["none"]) == 2
    assert "✅" not in text
    text = await run(cog, guild, "word", word=" Été_ ")
    assert text == TEXTS["done"]["wordBanned"].format(word=r"ete\_")
    role = make_role(guild)
    await run(cog, guild, "exempt_role", role=role)
    await run(cog, guild, "exempt_channel", channel=guild.chat)
    await run(cog, guild, "set_filter", name="words", enabled=True)
    text = await run(cog, guild, "show")
    for shown in (r"ete\_", role.mention, guild.chat.mention, "✅"):
        assert shown in text
    text = await run(cog, guild, "word", word="ÉTÉ_")
    assert text == TEXTS["done"]["wordAllowed"].format(word=r"ete\_")
    assert not await send(cog, guild, "ete_")
    text = await run(cog, guild, "word", word="\u200b")
    assert text == TEXTS["errors"]["emptyWord"]


async def test_limits(guild, cog, monkeypatch):
    monkeypatch.setattr(automod, "MAX_WORDS", 1)
    monkeypatch.setattr(automod, "MAX_EXEMPT", 1)
    await asyncio.gather(
        *[run(cog, guild, "word", word=word) for word in ("a", "b", "c")]
    )
    assert len(sql("SELECT * FROM automod_words")) == 1
    text = await run(cog, guild, "word", word="d")
    assert text == TEXTS["errors"]["tooManyWords"].format(max=1)
    await run(cog, guild, "exempt_channel", channel=guild.chat)
    text = await run(cog, guild, "exempt_role", role=make_role(guild))
    assert text == TEXTS["errors"]["tooManyExempt"].format(max=1)


async def test_errors_of_discord(guild, cog, logs, monkeypatch):
    await run(cog, guild, "set_filter", name="links", enabled=True)
    for error in (
        http_error(disnake.NotFound, 404),
        http_error(disnake.Forbidden, 403),
    ):
        message = make_message(guild.chat, guild.fan, "https://x.test")
        message.delete.side_effect = error
        await cog.on_message(message)
        assert len(warns()) == 1
    assert logs().count("can't delete the message") == 1
    monkeypatch.setattr(cog, "warn", None)
    await cog.on_message(message)
    assert "AUTOMOD failed" in logs()


async def test_database_error_turns_the_automod_off(guild, logs, monkeypatch):
    async def failed(*_):  # noqa: RUF029 - replaces an async function
        raise rules.mysql.connector.Error

    monkeypatch.setattr(rules, "run_async", failed)
    assert not (await rules.get_automod(guild.id)).filters
    assert "Failed to read the automod settings" in logs()
