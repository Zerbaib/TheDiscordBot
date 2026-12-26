"""The /remind command and the loop sending the reminders."""

import asyncio
import time

import disnake
import pytest

from src.modules.community import remind
from tests.helpers import (
    LANG,
    MEMBER_ID,
    call,
    embed_of,
    http_error,
    make_bot,
    make_channel,
    make_guild,
    make_inter,
    make_member,
    make_user,
    sql,
)

TEXTS = LANG["Remind"]


@pytest.fixture
def inter():
    """Command run by a member in a text channel."""
    guild = make_guild()
    member = make_member(guild, MEMBER_ID)
    return make_inter(guild, member, make_channel(guild))


@pytest.fixture
def cog(inter):
    """Cog of the reminders, its bot knows the member and the channel."""
    bot = make_bot(inter.guild)
    bot.get_user.side_effect = inter.guild.member_map.get
    bot.get_channel.side_effect = inter.guild.channel_map.get
    return remind.Remind(bot)


async def add(cog, inter, duration="1h", text="Feed the cat"):
    """Add a reminder, return the text of the answer."""
    await call(cog.add, cog, inter, duration=duration, text=text)
    answer = inter.response.send_message.await_args
    assert answer.kwargs["ephemeral"]
    embed = answer.kwargs.get("embed")
    return embed.description if embed else answer.args[0]


def count():
    """Count the saved reminders."""
    return sql("SELECT COUNT(*) FROM reminders")[0][0]


async def test_add_list_remove(inter, cog):
    await call(cog.remind, cog, inter)
    await call(cog.list_reminders, cog, inter)
    send = inter.response.send_message
    assert embed_of(send).description == TEXTS["empty"]
    await add(cog, inter, "2h", "later")
    answer = await add(cog, inter, "1h", "**soon**\nreally")
    case, when = sql("SELECT id, remindAt FROM reminders ORDER BY remindAt")[0]
    assert abs(when - time.time() - 3600) < 5
    assert answer == TEXTS["added"].format(id=case, time=when)
    await call(cog.list_reminders, cog, inter)
    first, second = embed_of(send).description.splitlines()
    assert r"\*\*soon\*\* really" in first
    assert "later" in second

    await call(cog.remove, cog, inter, number=case)
    send.assert_awaited_with(TEXTS["removed"].format(id=case), ephemeral=True)
    assert count() == 1


async def test_reminders_are_private(inter, cog):
    await add(cog, inter)
    case = sql("SELECT id FROM reminders")[0][0]
    inter.author = make_member(inter.guild)
    await call(cog.list_reminders, cog, inter)
    send = inter.response.send_message
    assert embed_of(send).description == TEXTS["empty"]
    await call(cog.remove, cog, inter, number=case)
    error = TEXTS["errors"]["notFound"].format(id=case)
    assert embed_of(send).description == error
    assert count() == 1


@pytest.mark.parametrize(
    ("duration", "key"),
    [("soon", "invalidDuration"), ("366d", "tooLong")],
)
async def test_invalid_durations(inter, cog, duration, key):
    assert await add(cog, inter, duration) == TEXTS["errors"][key]
    assert count() == 0


async def test_limit_holds_with_simultaneous_commands(inter, cog):
    for _ in range(remind.MAX_REMINDERS - 1):
        await add(cog, inter)
    await asyncio.gather(*[add(cog, inter) for _ in range(3)])
    assert count() == remind.MAX_REMINDERS
    error = TEXTS["errors"]["tooMany"].format(max=remind.MAX_REMINDERS)
    assert await add(cog, inter) == error


async def test_database_error_is_told(inter, cog, monkeypatch):
    async def failed(*_):  # noqa: RUF029 - replaces an async method
        return None

    monkeypatch.setattr(remind.Saver, "execute", failed)
    assert await add(cog, inter) == TEXTS["errors"]["notSaved"]


async def test_due_reminders_are_sent_once(inter, cog):
    await add(cog, inter, text="now")
    sql("UPDATE reminders SET remindAt = 1")
    await add(cog, inter, text="later")
    await cog.check_reminders()
    await cog.check_reminders()
    inter.author.send.assert_awaited_once()
    assert embed_of(inter.author.send).description == "now"
    inter.channel.send.assert_not_called()
    assert sql("SELECT content FROM reminders") == [("later",)]


async def test_closed_dms_fall_back_to_the_channel(inter, cog, logs):
    forbidden = http_error(disnake.Forbidden, 403)
    inter.author.send.side_effect = forbidden
    await add(cog, inter)
    sql("UPDATE reminders SET remindAt = 1")
    await cog.check_reminders()
    assert inter.channel.send.await_args.args == (f"<@{MEMBER_ID}>",)
    assert count() == 0

    for prepare in (
        lambda: setattr(inter.channel.send, "side_effect", forbidden),
        inter.guild.channel_map.clear,
    ):
        await add(cog, inter)
        sql("UPDATE reminders SET remindAt = 1")
        prepare()
        await cog.check_reminders()
        assert count() == 0
    assert "can't send it" in logs()
    assert "nowhere to send it" in logs()


async def test_a_failed_reminder_is_tried_again(inter, cog, logs):
    other = make_user()
    cog.bot.fetch_user.return_value = other
    await add(cog, inter)
    sql(
        "INSERT INTO reminders (userID, guildID, channelID, content, "
        "createdAt, remindAt) VALUES (%s, 404, 404, 'x', 1, 2)",
        other.id,
    )
    sql("UPDATE reminders SET remindAt = 1 WHERE userID = %s", MEMBER_ID)
    inter.author.send.side_effect = http_error()
    await cog.check_reminders()
    # The next reminder is not blocked
    other.send.assert_awaited_once()
    assert sql("SELECT userID FROM reminders") == [(MEMBER_ID,)]
    assert "Failed to send the reminder" in logs()
    inter.author.send.side_effect = None
    await cog.check_reminders()
    assert count() == 0


async def test_loop_starts_once(cog):
    await cog.on_ready()
    task = cog.check_reminders.get_task()
    await cog.on_ready()
    assert cog.check_reminders.get_task() is task
    cog.cog_unload()
