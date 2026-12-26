"""Giveaways, polls, suggestions and temporary voice channels."""

import asyncio
import time
from unittest.mock import MagicMock

import disnake
import pytest

from src.modules.community import giveaway, poll, suggestion
from src.modules.events import voice
from src.utils.guildconfig import set_config
from tests.helpers import (
    GUILD_ID,
    LANG,
    MEMBER_ID,
    MOD_ID,
    call,
    embed_of,
    http_error,
    make_bot,
    make_channel,
    make_click,
    make_guild,
    make_inter,
    make_member,
    make_message,
    make_user,
    sql,
)

GIVEAWAY = LANG["Giveaway"]
SUGGESTION = LANG["Suggestion"]


@pytest.fixture
def guild():
    """Guild with a member."""
    guild = make_guild()
    guild.fan = make_member(guild, MEMBER_ID, "fan")
    return guild


@pytest.fixture
def inter(guild):
    """Command run by an administrator in a text channel."""
    return make_inter(
        guild, make_member(guild, MOD_ID, "admin"), make_channel(guild)
    )


def error_of(inter):
    """Get the error answered to the interaction."""
    return embed_of(inter.response.send_message).description


@pytest.fixture
def raffle(guild):
    """Cog of the giveaways."""
    return giveaway.Giveaway(make_bot(guild))


async def start(cog, inter, **options):
    """Start a giveaway, return the message of its channel."""
    options = {"prize": "Cake", "duration": "1h", **options}
    await call(cog.start, cog, inter, **options)
    message = options.get("channel", inter.channel).sent[-1]
    message.channel.fetch_message.return_value = message
    return message


async def join(cog, member, message):
    """Click on the button of a giveaway."""
    click = make_click(member.guild, member, giveaway.JOIN_ID, message)
    await cog.on_button_click(click)
    return click


async def test_giveaway_start(guild, inter, raffle):
    await call(raffle.giveaway, raffle, inter)
    other = make_channel(guild)
    message = await start(raffle, inter, winners=2, channel=other)
    rows = sql("SELECT messageID, channelID, prize, winners FROM giveaways")
    assert rows == [(message.id, other.id, "Cake", 2)]
    ends = sql("SELECT endTime FROM giveaways")[0][0]
    assert abs(ends - time.time() - 3600) < 5


@pytest.mark.parametrize(
    ("duration", "key"), [("soon", "invalidDuration"), ("61d", "tooLong")]
)
async def test_giveaway_checks_the_duration(inter, raffle, duration, key):
    await call(raffle.start, raffle, inter, prize="x", duration=duration)
    assert error_of(inter) == GIVEAWAY["errors"][key]
    assert sql("SELECT COUNT(*) FROM giveaways") == [(0,)]


async def test_giveaway_join_and_leave(guild, inter, raffle):
    message = await start(raffle, inter)
    click = await join(raffle, guild.fan, message)
    click.followup.send.assert_awaited_with(GIVEAWAY["joined"], ephemeral=True)
    button = click.response.edit_message.await_args.kwargs["components"][0]
    assert button.label == GIVEAWAY["button"].format(count=1)
    click = await join(raffle, guild.fan, message)
    click.followup.send.assert_awaited_with(GIVEAWAY["left"], ephemeral=True)
    assert await giveaway.count_entries(message.id) == 0


async def test_giveaway_end(guild, inter, raffle):
    message = await start(raffle, inter)
    gone = make_member(guild)
    await join(raffle, guild.fan, message)
    await join(raffle, gone, message)
    del guild.member_map[gone.id]
    await call(raffle.end, raffle, inter, message_id=message.id)
    announce = message.reply.await_args.args[0]
    assert guild.fan.mention in announce
    assert gone.mention not in announce
    edited = message.edit.await_args.kwargs
    assert edited["components"][0].disabled

    await call(raffle.end, raffle, inter, message_id=message.id)
    assert error_of(inter) == GIVEAWAY["errors"]["alreadyEnded"]
    click = await join(raffle, guild.fan, message)
    click.response.send_message.assert_awaited_with(
        GIVEAWAY["errors"]["isEnded"], ephemeral=True
    )
    await call(raffle.reroll, raffle, inter, message_id=message.id)
    sent = inter.response.send_message.await_args.args[0]
    assert guild.fan.mention in sent


async def test_giveaway_ended_twice_at_once(inter, raffle, monkeypatch):
    message = await start(raffle, inter)
    row = await giveaway.get_giveaway(GUILD_ID, message.id)
    results = await asyncio.gather(
        raffle.end_giveaway(row), raffle.end_giveaway(row)
    )
    assert sorted(results) == [False, True]
    message.reply.assert_awaited_once()

    # The loop ended it between the read and the lock of /giveaway end
    async def old_row(*_):  # noqa: RUF029 - replaces an async function
        return row

    monkeypatch.setattr(giveaway, "get_giveaway", old_row)
    await call(raffle.end, raffle, inter, message_id=message.id)
    embed = embed_of(inter.edit_original_response)
    assert embed.description == GIVEAWAY["errors"]["alreadyEnded"]


async def test_giveaway_errors(inter, raffle):
    for command in (raffle.end, raffle.reroll):
        await call(command, raffle, inter, message_id=1)
        assert error_of(inter) == GIVEAWAY["errors"]["notFound"]
    message = await start(raffle, inter)
    await call(raffle.reroll, raffle, inter, message_id=message.id)
    assert error_of(inter) == GIVEAWAY["errors"]["notEnded"]
    await call(raffle.end, raffle, inter, message_id=message.id)
    text = GIVEAWAY["announceNoWinner"].format(prize="Cake")
    message.reply.assert_awaited_with(text)
    await call(raffle.reroll, raffle, inter, message_id=message.id)
    assert error_of(inter) == GIVEAWAY["errors"]["noEntries"]


async def test_giveaway_loop_ends_the_finished_ones(guild, inter, raffle):
    ended = await start(raffle, inter)
    sql("UPDATE giveaways SET endTime = 1")
    running = await start(raffle, inter)
    # The message was deleted: the winners are announced in the channel
    error = http_error(disnake.NotFound, 404)
    inter.channel.fetch_message.side_effect = error
    sent = inter.channel.send.await_count
    await raffle.check_giveaways()
    assert inter.channel.send.await_count == sent + 1
    ended.edit.assert_not_called()
    rows = sql("SELECT messageID FROM giveaways WHERE ended = 0")
    assert rows == [(running.id,)]
    # The channel was deleted: nothing to announce
    sql("UPDATE giveaways SET endTime = 1")
    del guild.channel_map[inter.channel.id]
    await raffle.check_giveaways()
    assert sql("SELECT MIN(ended) FROM giveaways") == [(1,)]
    assert inter.channel.send.await_count == sent + 1


async def test_giveaway_loop_survives_an_error(inter, raffle, logs):
    await start(raffle, inter)
    sql("UPDATE giveaways SET endTime = 1")
    inter.channel.fetch_message.side_effect = http_error()
    await raffle.check_giveaways()
    assert "Failed to check giveaways" in logs()


async def test_giveaway_button_ignores_others_and_logs_errors(
    guild, inter, raffle, logs
):
    click = make_click(guild, guild.fan, "other")
    await raffle.on_button_click(click)
    click.response.send_message.assert_not_called()
    message = await start(raffle, inter)
    click = make_click(guild, guild.fan, giveaway.JOIN_ID, message)
    click.response.edit_message.side_effect = http_error()
    await raffle.on_button_click(click)
    assert "Failed to handle giveaway button" in logs()


async def test_giveaway_loop_starts_once(raffle):
    await raffle.on_ready()
    task = raffle.check_giveaways.get_task()
    await raffle.on_ready()
    assert raffle.check_giveaways.get_task() is task
    raffle.cog_unload()


async def test_poll(inter):
    cog = poll.Poll(make_bot())
    await call(cog.poll, cog, inter, question="Q?", answers=" A | B || C ")
    sent = inter.response.send_message.await_args.kwargs
    assert [a.media.text for a in sent["poll"].answers] == ["A", "B", "C"]
    assert sent["poll"].duration.total_seconds() == 24 * 3600
    assert not sent["poll"].allow_multiselect


@pytest.mark.parametrize(
    ("answers", "key"),
    [
        ("alone |", "answers"),
        ("|".join("abcdefghijk"), "answers"),
        ("ok | " + "x" * 56, "answerLength"),
    ],
)
async def test_poll_errors(inter, answers, key):
    cog = poll.Poll(make_bot())
    await call(cog.poll, cog, inter, question="Q?", answers=answers)
    assert error_of(inter) == LANG["Poll"]["errors"][key]


@pytest.fixture
async def ideas(guild):
    """Cog of the suggestions, with a configured channel."""
    guild.ideas = make_channel(guild, name="ideas")
    await set_config(guild.id, "suggestion_channel", guild.ideas.id)
    return suggestion.SuggestionCog(make_bot(guild))


async def suggest(cog, guild, text="More cats"):
    """Post a suggestion, return its message."""
    inter = make_inter(guild, guild.fan)
    await call(cog.suggest, cog, inter, idea=text)
    return guild.ideas.sent[-1]


async def vote(cog, member, message, custom_id=suggestion.UP_ID):
    """Click on a vote button."""
    click = make_click(member.guild, member, custom_id, message)
    await cog.on_button_click(click)
    return click


def labels(click):
    """Read the counts shown on the vote buttons."""
    buttons = click.response.edit_message.await_args.kwargs["components"]
    return [button.label for button in buttons]


async def test_suggest(guild, ideas):
    first = await suggest(ideas, guild)
    second = await suggest(ideas, guild, "x" * 200)
    rows = sql(
        "SELECT number, messageID, authorID, status FROM suggestions "
        "ORDER BY number"
    )
    assert rows == [
        (1, first.id, MEMBER_ID, "open"),
        (2, second.id, MEMBER_ID, "open"),
    ]
    embed = guild.ideas.send.await_args_list[0].kwargs["embed"]
    assert embed.description == "More cats"
    name = second.create_thread.await_args.kwargs["name"]
    assert len(name) == suggestion.THREAD_NAME_LENGTH


async def test_suggest_without_channel(guild, inter, ideas):
    await set_config(guild.id, "suggestion_channel", None)
    await call(ideas.suggest, ideas, inter, idea="x")
    assert error_of(inter) == SUGGESTION["errors"]["noChannel"]


async def test_suggestion_not_saved_is_deleted(
    guild, inter, ideas, monkeypatch
):
    async def failed(*_):  # noqa: RUF029 - replaces an async method
        return None

    monkeypatch.setattr(suggestion.Saver, "execute", failed)
    await call(ideas.suggest, ideas, inter, idea="x")
    embed = embed_of(inter.edit_original_response)
    assert embed.description == SUGGESTION["errors"]["notSaved"]
    guild.ideas.sent[-1].delete.assert_awaited_once()


async def test_votes(guild, ideas):
    message = await suggest(ideas, guild)
    other = make_member(guild)
    assert labels(await vote(ideas, guild.fan, message)) == ["1", "0"]
    down = suggestion.DOWN_ID
    assert labels(await vote(ideas, other, message, down)) == ["1", "1"]
    click = await vote(ideas, guild.fan, message, down)
    assert labels(click) == ["0", "2"]
    click.followup.send.assert_awaited_with(
        SUGGESTION["against"], ephemeral=True
    )
    click = await vote(ideas, guild.fan, message, down)
    assert labels(click) == ["0", "1"]
    click.followup.send.assert_awaited_with(
        SUGGESTION["removed"], ephemeral=True
    )


async def test_vote_refused(guild, ideas, logs):
    click = await vote(ideas, guild.fan, make_message(guild.ideas))
    assert error_of(click) == SUGGESTION["errors"]["notFound"]
    click = await vote(ideas, guild.fan, make_message(guild.ideas), "other")
    click.response.send_message.assert_not_called()
    message = await suggest(ideas, guild)
    click = make_click(guild, guild.fan, suggestion.UP_ID, message)
    click.response.edit_message.side_effect = http_error()
    await ideas.on_button_click(click)
    assert embed_of(click.send).title == LANG["Error"]["title"]
    assert "suggestion vote" in logs()


@pytest.mark.parametrize(
    ("command", "status", "is_open"),
    [
        ("accept", "accepted", False),
        ("deny", "denied", False),
        ("consider", "considered", True),
    ],
)
async def test_review(guild, inter, ideas, command, status, is_open):
    message = await suggest(ideas, guild)
    await call(ideas.suggestion, ideas, inter)
    await call(
        getattr(ideas, command), ideas, inter, number=1, reason="Because"
    )
    rows = sql("SELECT status, reviewerID, reason FROM suggestions")
    assert rows == [(status, MOD_ID, "Because")]
    edited = guild.ideas.get_partial_message.return_value.edit.await_args
    assert edited.kwargs["components"][0].disabled is not is_open
    assert "Because" in edited.kwargs["embed"].fields[-1].value
    assert "Because" in guild.fan.send.await_args.args[0]
    click = await vote(ideas, guild.fan, message)
    assert click.response.edit_message.called is is_open

    await call(ideas.reopen, ideas, inter, number=1)
    rows = sql("SELECT status, reviewerID, reason FROM suggestions")
    assert rows == [("open", None, None)]


async def test_review_edge_cases(guild, inter, ideas):
    await call(ideas.accept, ideas, inter, number=1)
    assert error_of(inter) == SUGGESTION["errors"]["notFound"]
    await suggest(ideas, guild)
    # Closed DMs and deleted message
    guild.fan.send.side_effect = http_error(disnake.Forbidden, 403)
    partial = guild.ideas.get_partial_message.return_value
    partial.edit.side_effect = http_error(disnake.NotFound, 404)
    await call(ideas.accept, ideas, inter, number=1)
    # The author left and the channel was deleted
    del guild.member_map[MEMBER_ID]
    del guild.channel_map[guild.ideas.id]
    await call(ideas.deny, ideas, inter, number=1)
    assert sql("SELECT status FROM suggestions") == [("denied",)]
    partial.edit.assert_awaited_once()


async def test_message_becomes_a_suggestion(guild, ideas):
    message = make_message(guild.ideas, guild.fan, "  More dogs ")
    await ideas.on_message(message)
    assert sql("SELECT content FROM suggestions") == [("More dogs",)]
    message.delete.assert_awaited_once()
    # Without the permissions to delete and to create threads
    message = make_message(guild.ideas, guild.fan, "Again")
    message.delete.side_effect = http_error(disnake.Forbidden, 403)
    send = guild.ideas.send.side_effect

    def send_without_thread(**options):
        sent = send(**options)
        sent.create_thread.side_effect = http_error(disnake.Forbidden, 403)
        return sent

    guild.ideas.send.side_effect = send_without_thread
    await ideas.on_message(message)
    assert sql("SELECT COUNT(*) FROM suggestions") == [(2,)]


async def test_other_messages_are_not_suggestions(guild, ideas, logs):
    with_file = make_message(guild.ideas, guild.fan, "x")
    with_file.attachments = [MagicMock()]
    for message in (
        with_file,
        make_message(guild.ideas, guild.me, "bot"),
        make_message(guild.ideas, make_user(), "webhook"),
        make_message(guild.ideas, guild.fan, "  "),
        make_message(make_channel(guild), guild.fan, "elsewhere"),
    ):
        await ideas.on_message(message)
        message.delete.assert_not_called()
    assert sql("SELECT COUNT(*) FROM suggestions") == [(0,)]
    guild.ideas.send.side_effect = http_error()
    await ideas.on_message(make_message(guild.ideas, guild.fan, "x"))
    assert "suggestion message" in logs()


@pytest.fixture
async def lobby(guild):
    """Channel creating the temporary voice channels."""
    lobby = make_channel(guild, disnake.VoiceChannel, "lobby")
    lobby.category = None
    lobby.permissions_for.return_value = disnake.Permissions.all()
    await set_config(guild.id, "voice_table_channel", lobby.id)

    def create(name, **_):
        channel = make_channel(guild, disnake.VoiceChannel, name)
        channel.members = []
        return channel

    guild.create_voice_channel.side_effect = create
    return lobby


def tracked():
    """Read the ids of the temporary channels."""
    return [row[0] for row in sql("SELECT channelID FROM temp_voice_channels")]


async def move(cog, member, before, after):
    """Move a member between two voice channels."""
    await cog.on_voice_state_update(
        member, MagicMock(channel=before), MagicMock(channel=after)
    )


async def test_temporary_channel_life(guild, lobby):
    cog = voice.CustomVoiceCog(make_bot(guild))
    await move(cog, guild.fan, None, lobby)
    channel = guild.get_channel(tracked()[0])
    assert channel.name == "fan"
    guild.fan.move_to.assert_awaited_once_with(channel)
    options = guild.create_voice_channel.await_args.kwargs
    assert options["overwrites"][guild.fan].manage_channels

    channel.members = [guild.fan]
    await move(cog, make_member(guild), channel, None)
    await move(cog, guild.fan, channel, channel)
    channel.delete.assert_not_called()
    channel.members = []
    await move(cog, guild.fan, channel, make_channel(guild))
    channel.delete.assert_awaited_once()
    assert tracked() == []


async def test_temporary_channel_without_permission(guild, lobby, logs):
    lobby.permissions_for.return_value = disnake.Permissions(connect=True)
    cog = voice.CustomVoiceCog(make_bot(guild))
    await move(cog, guild.fan, None, lobby)
    guild.create_voice_channel.assert_not_called()
    assert "missing permissions manage_channels, move_members" in logs()


async def test_temporary_channel_errors(guild, lobby, logs):
    cog = voice.CustomVoiceCog(make_bot(guild))
    guild.fan.move_to.side_effect = http_error(status=400)
    await move(cog, guild.fan, None, lobby)
    assert "failed to move" in logs()
    assert tracked() == []
    guild.create_voice_channel.side_effect = http_error()
    await move(cog, guild.fan, None, lobby)
    assert "failed to create" in logs()
    assert tracked() == []


async def test_leftover_channels_are_cleaned_once(guild, lobby, logs):
    channels = [
        make_channel(guild, disnake.VoiceChannel, f"voice{n}")
        for n in range(4)
    ]
    for channel in channels:
        channel.members = []
    used, empty, gone, stuck = channels
    used.members = [guild.fan]
    gone.delete.side_effect = http_error(disnake.NotFound, 404)
    stuck.delete.side_effect = http_error(disnake.Forbidden, 403)
    for channel_id in (404, *(c.id for c in channels)):
        sql(
            "INSERT INTO temp_voice_channels VALUES (%s, %s, %s, 0)",
            channel_id,
            guild.id,
            MEMBER_ID,
        )
    bot = make_bot(guild)
    bot.get_channel.side_effect = guild.channel_map.get
    cog = voice.CustomVoiceCog(bot)
    await cog.on_ready()
    await cog.on_ready()
    assert tracked() == [used.id]
    empty.delete.assert_awaited_once()
    lobby.delete.assert_not_called()
    assert "failed to delete" in logs()

    await cog.on_guild_channel_delete(lobby)
    assert tracked() == [used.id]
    await cog.on_guild_channel_delete(used)
    assert tracked() == []
