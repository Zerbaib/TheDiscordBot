"""Ticket panel, opening and closing."""

import disnake
import pytest

from src.modules.ticket import ticket, ticket_close, ticket_open
from src.utils.guildconfig import get_config, set_config
from src.utils.ticket import CLOSE_ID, CLOSE_MODAL_ID, MAX_TYPES, OPEN_PREFIX
from tests.helpers import (
    LANG,
    MEMBER_ID,
    MOD_ID,
    aiter_of,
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
    make_role,
    make_user,
    sql,
)

TEXTS = LANG["Ticket"]


@pytest.fixture
async def guild(monkeypatch):
    """Guild with the tickets configured."""
    monkeypatch.setattr(ticket_close, "CLOSE_DELAY", 0)
    guild = make_guild()
    guild.category = make_channel(guild, disnake.CategoryChannel, "tickets")
    guild.support = make_role(guild, name="support")
    guild.client = make_member(guild, MEMBER_ID, "client")
    guild.logs = make_channel(guild, name="logs")
    await set_config(guild.id, "ticket_category", guild.category.id)
    await set_config(guild.id, "support_role", guild.support.id)
    await set_config(guild.id, "log_channel", guild.logs.id)

    def create(name, **_):
        channel = make_channel(guild, name=name)
        channel.history.side_effect = lambda **_: aiter_of([])
        return channel

    guild.create_text_channel.side_effect = create
    return guild


@pytest.fixture
def inter(guild):
    """Command run by an administrator."""
    return make_inter(guild, make_member(guild, MOD_ID, "admin"))


async def open_ticket(guild, member=None, type_id=0):
    """Click on a button of the panel, return the interaction."""
    cog = ticket_open.TicketOpen(make_bot(guild))
    click = make_click(
        guild, member or guild.client, f"{OPEN_PREFIX}{type_id}"
    )
    await cog.on_button_click(click)
    return click


def ticket_channel(guild):
    """Channel of the last ticket."""
    rows = sql("SELECT channelID FROM tickets ORDER BY id DESC LIMIT 1")
    return guild.get_channel(rows[0][0])


def error_of(inter):
    """Get the error answered to the interaction."""
    return embed_of(inter.response.send_message).description


async def test_setup_and_panel(guild, inter):
    cog = ticket.TicketAdmin(make_bot())
    channel = make_channel(guild)
    await call(cog.ticket, cog, inter)
    await call(cog.ticket_type, cog, inter)
    await call(
        cog.setup_tickets,
        cog,
        inter,
        category=guild.category,
        channel=channel,
        support_role=make_role(guild, role_id=77),
    )
    config = await get_config(guild.id)
    assert config["ticket_panel_channel"] == channel.id
    assert config["support_role"] == 77
    await call(
        cog.setup_tickets,
        cog,
        inter,
        category=guild.category,
        channel=channel,
    )
    assert (await get_config(guild.id))["support_role"] == 77
    await call(cog.panel, cog, inter)
    assert channel.send.await_count == 3
    link = channel.sent[-1].jump_url
    content = inter.edit_original_response.await_args.kwargs["content"]
    assert link in content


async def test_panel_needs_the_configuration(inter):
    cog = ticket.TicketAdmin(make_bot())
    await call(cog.panel, cog, inter)
    assert error_of(inter) == TEXTS["errors"]["notConfigured"]


async def test_types(inter):
    cog = ticket.TicketAdmin(make_bot())
    send = inter.response.send_message
    await call(cog.type_list, cog, inter)
    assert embed_of(send).description == TEXTS["types"]["empty"]
    await call(cog.type_add, cog, inter, name="Support", emoji=" 🛠️ ")
    await call(cog.type_add, cog, inter, name="Report", description="Rude")
    rows = sql("SELECT name, emoji, description FROM ticket_types")
    assert rows == [("Support", "🛠️", None), ("Report", None, "Rude")]
    await call(cog.type_list, cog, inter)
    assert "Rude" in embed_of(send).description
    assert await cog.type_autocomplete(inter, "sup") == ["Support"]
    await call(cog.type_remove, cog, inter, name="Support")
    await call(cog.type_remove, cog, inter, name="Support")
    text = TEXTS["errors"]["typeNotFound"].format(name="Support")
    assert error_of(inter) == text
    assert await cog.type_autocomplete(inter, "") == ["Report"]


async def test_type_errors(inter):
    cog = ticket.TicketAdmin(make_bot())
    await call(cog.type_add, cog, inter, name="A", emoji="nope")
    assert error_of(inter) == TEXTS["errors"]["invalidEmoji"]
    await call(cog.type_add, cog, inter, name="A")
    await call(cog.type_add, cog, inter, name="a")
    assert error_of(inter) == TEXTS["errors"]["typeExists"].format(name="a")
    for n in range(MAX_TYPES):
        await call(cog.type_add, cog, inter, name=f"type {n}")
    assert sql("SELECT COUNT(*) FROM ticket_types") == [(MAX_TYPES,)]
    text = TEXTS["errors"]["tooManyTypes"].format(max=MAX_TYPES)
    assert error_of(inter) == text


async def test_type_refused_by_discord_is_removed(guild, inter):
    cog = ticket.TicketAdmin(make_bot())
    channel = make_channel(guild)
    await call(
        cog.setup_tickets,
        cog,
        inter,
        category=guild.category,
        channel=channel,
    )
    edit = channel.get_partial_message.return_value.edit
    edit.side_effect = [http_error(status=400), None]
    await call(cog.type_add, cog, inter, name="A", emoji="🎫")
    embed = embed_of(inter.edit_original_response)
    assert embed.description == TEXTS["errors"]["invalidEmoji"]
    assert sql("SELECT COUNT(*) FROM ticket_types") == [(0,)]
    assert edit.await_count == 2


async def test_open_ticket(guild):
    click = await open_ticket(guild)
    options = guild.create_text_channel.await_args.kwargs
    assert options["name"] == "ticket-0001"
    assert options["category"] is guild.category
    access = options["overwrites"]
    assert access[guild.default_role].view_channel is False
    for allowed in (guild.client, guild.support, guild.me):
        assert access[allowed].view_channel
    channel = ticket_channel(guild)
    welcome = channel.send.await_args.kwargs
    assert guild.support.mention in welcome["content"]
    assert welcome["components"][0].custom_id == CLOSE_ID
    content = click.edit_original_response.await_args.kwargs["content"]
    assert channel.mention in content


async def test_one_open_ticket_per_member(guild):
    await open_ticket(guild)
    channel = ticket_channel(guild)
    click = await open_ticket(guild)
    text = TEXTS["errors"]["alreadyOpen"].format(channel=channel.mention)
    assert error_of(click) == text
    # The channel was deleted while the bot was offline
    del guild.channel_map[channel.id]
    await open_ticket(guild)
    assert sql("SELECT number, open FROM tickets") == [(1, 0), (2, 1)]
    await open_ticket(guild, make_member(guild))
    assert sql("SELECT MAX(number) FROM tickets") == [(3,)]


async def test_open_ticket_of_a_type(guild, inter):
    cog = ticket.TicketAdmin(make_bot())
    await call(cog.type_add, cog, inter, name="Report")
    type_id = sql("SELECT id FROM ticket_types")[0][0]
    click = await open_ticket(guild, type_id=type_id + 1)
    assert error_of(click) == TEXTS["errors"]["typeGone"]
    await set_config(guild.id, "support_role", None)
    await open_ticket(guild, type_id=type_id)
    assert sql("SELECT typeName FROM tickets") == [("Report",)]
    welcome = ticket_channel(guild).send.await_args.kwargs
    assert welcome["content"] == guild.client.mention


async def test_open_ticket_without_configuration(guild):
    await set_config(guild.id, "ticket_category", None)
    click = await open_ticket(guild)
    assert error_of(click) == TEXTS["errors"]["notConfigured"]


async def test_open_ignores_other_buttons_and_reports_errors(guild, logs):
    cog = ticket_open.TicketOpen(make_bot(guild))
    for click in (
        make_click(guild, guild.client, "other"),
        make_click(guild, guild.client, None),
        make_click(None, make_user(), f"{OPEN_PREFIX}0"),
        make_click(guild, make_user(), f"{OPEN_PREFIX}0"),
    ):
        await cog.on_button_click(click)
        click.response.send_message.assert_not_called()
        click.send.assert_not_called()
    no_guild = make_click(None, make_user(), "x")
    assert await cog.check_request(no_guild, LANG, 0) is None
    click = await open_ticket(guild, type_id="abc")
    assert embed_of(click.send).title == LANG["Error"]["title"]
    assert "Failed to execute ticket opening" in logs()


async def click_close(guild, author, channel):
    """Click on the close button of a ticket."""
    cog = ticket_close.TicketClose(make_bot(guild))
    click = make_click(guild, author, CLOSE_ID, make_message(channel))
    await cog.on_button_click(click)
    return click


async def submit_close(guild, author, channel, reason="", bot=None):
    """Submit the modal asking the reason of the closing."""
    cog = ticket_close.TicketClose(bot or make_bot(guild))
    modal = make_inter(guild, author, channel, disnake.ModalInteraction)
    modal.custom_id = CLOSE_MODAL_ID
    modal.text_values = {"reason": reason}
    await cog.on_modal_submit(modal)
    return modal


async def test_close_button(guild):
    await open_ticket(guild)
    channel = ticket_channel(guild)
    staff = make_member(guild)
    staff.roles.append(guild.support)
    for author in (guild.client, staff):
        click = await click_close(guild, author, channel)
        modal = click.response.send_modal.await_args.kwargs
        assert modal["custom_id"] == CLOSE_MODAL_ID
    click = await click_close(guild, make_member(guild), channel)
    assert error_of(click) == TEXTS["errors"]["noPermission"]
    for other in (make_channel(guild), guild.category):
        click = await click_close(guild, guild.client, other)
        assert error_of(click) == TEXTS["errors"]["notTicket"]


async def test_close_ticket_sends_the_transcript(guild):
    await open_ticket(guild)
    channel = ticket_channel(guild)
    channel.history.side_effect = lambda **_: aiter_of(
        [make_message(channel, guild.client, "my problem")]
    )
    staff = make_member(guild, name="staff", manage_channels=True)
    await submit_close(guild, staff, channel, " solved ")
    assert sql("SELECT open, closedBy, closeReason FROM tickets") == [
        (0, staff.id, "solved")
    ]
    for target in (guild.client, staff, guild.logs):
        sent = target.send.await_args.kwargs
        assert b"my problem" in sent["file"].fp.read()
        assert sent["file"].filename == "transcript-ticket-0001.txt"
        assert sent["embed"].fields[-1].value == "solved"
    channel.delete.assert_awaited_once()


async def test_close_by_the_owner_with_closed_dms(guild, logs):
    await open_ticket(guild)
    channel = ticket_channel(guild)
    guild.client.send.side_effect = http_error(disnake.Forbidden, 403)
    guild.logs.send.side_effect = http_error(disnake.Forbidden, 403)
    await submit_close(guild, guild.client, channel)
    guild.client.send.assert_awaited_once()
    assert "can't DM the transcript" in logs()
    assert "can't send the transcript log" in logs()
    reason = LANG["Moderation"]["noReason"]
    assert sql("SELECT closeReason FROM tickets") == [(reason,)]
    channel.delete.assert_awaited_once()


@pytest.mark.parametrize("found", [True, False])
async def test_close_when_the_owner_left(guild, found):
    await open_ticket(guild)
    channel = ticket_channel(guild)
    del guild.member_map[MEMBER_ID]
    await set_config(guild.id, "log_channel", None)
    bot, gone = make_bot(guild), make_user(MEMBER_ID)
    bot.fetch_user.side_effect = (
        None if found else http_error(disnake.NotFound, 404)
    )
    bot.fetch_user.return_value = gone
    staff = make_member(guild, manage_channels=True)
    await submit_close(guild, staff, channel, bot=bot)
    assert gone.send.await_count == int(found)
    staff.send.assert_awaited_once()


async def test_close_twice(guild):
    await open_ticket(guild)
    channel = ticket_channel(guild)
    await submit_close(guild, guild.client, channel)
    modal = await submit_close(guild, guild.client, channel)
    assert error_of(modal) == TEXTS["errors"]["notTicket"]


async def test_close_ignores_the_other_interactions(guild):
    cog = ticket_close.TicketClose(make_bot(guild))
    click = make_click(guild, guild.client, None)
    await cog.on_button_click(click)
    click.response.send_message.assert_not_called()
    modal = make_inter(guild, guild.client, kind=disnake.ModalInteraction)
    modal.custom_id = "other"
    await cog.on_modal_submit(modal)
    modal.response.send_message.assert_not_called()


async def test_close_errors_are_reported(guild, logs):
    await open_ticket(guild)
    channel = ticket_channel(guild)
    cog = ticket_close.TicketClose(make_bot(guild))
    click = make_click(guild, guild.client, CLOSE_ID, make_message(channel))
    click.response.send_modal.side_effect = http_error()
    await cog.on_button_click(click)
    assert embed_of(click.send).title == LANG["Error"]["title"]
    channel.delete.side_effect = http_error()
    modal = await submit_close(guild, guild.client, channel)
    assert embed_of(modal.send).title == LANG["Error"]["title"]
    assert "ticket button" in logs()
    assert "ticket closing" in logs()


async def test_channel_deleted_by_hand_closes_the_ticket(guild):
    await open_ticket(guild)
    cog = ticket_close.TicketClose(make_bot(guild))
    await cog.on_guild_channel_delete(ticket_channel(guild))
    rows = sql("SELECT open, closedAt IS NOT NULL FROM tickets")
    assert rows == [(0, 1)]
