"""The /rolepanel command and the role buttons."""

import asyncio

import disnake
import pytest

from src.modules.community import rolepanel
from tests.helpers import (
    LANG,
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
    make_role,
    sql,
)

TEXTS = LANG["RolePanel"]


@pytest.fixture
def guild():
    """Guild with a moderator and a text channel."""
    guild = make_guild()
    guild.mod = make_member(guild, MOD_ID, "mod", position=20)
    guild.chat = make_channel(guild)
    return guild


@pytest.fixture
def cog(guild):
    """Cog of the role panels."""
    return rolepanel.RolePanel(make_bot(guild))


async def run(cog, guild, name, author=None, **options):
    """Run a sub command after its group, return the text of the answer."""
    inter = make_inter(guild, author or guild.mod, guild.chat)
    await call(cog.rolepanel, cog, inter)
    await call(getattr(cog, name), cog, inter, **options)
    inter.edit_original_response.assert_awaited_once()
    return embed_of(inter.edit_original_response).description


async def create(cog, guild):
    """Create a panel, return its number."""
    await run(cog, guild, "create", title="Colors")
    return sql("SELECT MAX(id) FROM role_panels")[0][0]


def buttons(guild):
    """Labels of the last buttons shown in the panel."""
    edit = guild.chat.get_partial_message.return_value.edit
    return [b.label for b in edit.await_args.kwargs["components"]]


async def click(cog, guild, member, role_id, message_id=None):
    """Click a role button, return the answer."""
    if message_id is None:
        message_id = sql("SELECT messageID FROM role_panels")[0][0]
    message = make_message(guild.chat, message_id=message_id)
    inter = make_click(guild, member, f"rolepanel:{role_id}", message)
    await cog.on_button_click(inter)
    return inter.edit_original_response.await_args


async def test_create_add_remove_delete(guild, cog):
    panel = await create(cog, guild)
    message = guild.chat.sent[0]
    footer = embed_of(message.edit).footer.text
    assert footer == TEXTS["footer"].format(id=panel)
    red, blue = make_role(guild, name="Red"), make_role(guild, name="Blue")
    text = await run(cog, guild, "add", panel=panel, role=red)
    assert text == TEXTS["done"]["add"].format(role=red.mention, id=panel)
    await run(
        cog, guild, "add", panel=panel, role=blue, label="Sea", emoji="🌊"
    )
    assert buttons(guild) == ["Red", "Sea"]
    text = await run(cog, guild, "add", panel=panel, role=red)
    error = TEXTS["errors"]["alreadyAdded"]
    assert text == error.format(role=red.mention, id=panel)

    await run(cog, guild, "remove", panel=panel, role=red)
    assert buttons(guild) == ["Sea"]
    text = await run(cog, guild, "remove", panel=panel, role=red)
    assert text == TEXTS["errors"]["notInPanel"].format(role=red.mention)

    text = await run(cog, guild, "delete", panel=panel)
    assert text == TEXTS["done"]["delete"].format(id=panel)
    guild.chat.get_partial_message.return_value.delete.assert_awaited_once()
    assert sql("SELECT * FROM role_panels") == []
    assert sql("SELECT * FROM role_panel_roles") == []


async def test_click_gives_then_takes_the_role(guild, cog):
    panel = await create(cog, guild)
    role = make_role(guild)
    await run(cog, guild, "add", panel=panel, role=role)
    member = make_member(guild)
    answer = await click(cog, guild, member, role.id)
    member.add_roles.assert_awaited_once_with(role, reason="Role panel")
    assert answer.args[0] == TEXTS["done"]["given"].format(role=role.mention)
    member.roles.append(role)
    answer = await click(cog, guild, member, role.id)
    member.remove_roles.assert_awaited_once_with(role, reason="Role panel")
    assert answer.args[0] == TEXTS["done"]["taken"].format(role=role.mention)


async def test_refused_roles(guild, cog):
    panel = await create(cog, guild)
    managed, staff = make_role(guild), make_role(guild)
    managed.managed = True
    staff._permissions = disnake.Permissions(ban_members=True).value
    for role, key in (
        (guild.default_role, "notAssignable"),
        (managed, "notAssignable"),
        (make_role(guild, 60), "aboveBot"),
        (staff, "staffRole"),
        (make_role(guild, 30), "aboveAuthor"),
    ):
        text = await run(cog, guild, "add", panel=panel, role=role)
        assert text == TEXTS["errors"][key].format(role=role.mention)
    assert sql("SELECT * FROM role_panel_roles") == []
    # The owner of the server is above every role
    owner = guild.get_member(guild.owner_id)
    owner.top_role = guild.default_role
    role = make_role(guild, 30)
    text = await run(cog, guild, "add", owner, panel=panel, role=role)
    assert text == TEXTS["done"]["add"].format(role=role.mention, id=panel)


async def test_role_that_became_dangerous_is_not_given(guild, cog):
    panel = await create(cog, guild)
    role = make_role(guild)
    await run(cog, guild, "add", panel=panel, role=role)
    role._permissions = disnake.Permissions(administrator=True).value
    member = make_member(guild)
    answer = await click(cog, guild, member, role.id)
    error = TEXTS["errors"]["staffRole"]
    assert answer.args[0] == error.format(role=role.mention)
    member.add_roles.assert_not_called()


async def test_click_on_an_old_button(guild, cog):
    panel = await create(cog, guild)
    role = make_role(guild)
    await run(cog, guild, "add", panel=panel, role=role)
    member = make_member(guild)
    # Deleted role, then a role that is in another panel only
    for role_id, message_id in ((404, None), (role.id, 405)):
        answer = await click(cog, guild, member, role_id, message_id)
        error = TEXTS["errors"]["notInPanel"]
        assert answer.args[0] == error.format(role=f"<@&{role_id}>")
    member.add_roles.assert_not_called()


async def test_click_errors(guild, cog, logs):
    panel = await create(cog, guild)
    role = make_role(guild)
    await run(cog, guild, "add", panel=panel, role=role)
    member = make_member(guild)
    member.add_roles.side_effect = http_error(disnake.Forbidden, 403)
    answer = await click(cog, guild, member, role.id)
    assert answer.args[0] == TEXTS["errors"]["forbidden"]
    member.add_roles.side_effect = http_error()
    answer = await click(cog, guild, member, role.id)
    assert answer.kwargs["embed"].title == LANG["Error"]["title"]
    assert "role button" in logs()


async def test_other_buttons_are_ignored(guild, cog):
    for inter in (
        make_click(guild, guild.mod, "ticket:close"),
        make_click(guild, guild.mod, None),
        make_click(None, guild.mod, "rolepanel:1"),
    ):
        await cog.on_button_click(inter)
        inter.response.defer.assert_not_called()


@pytest.mark.parametrize(
    ("error", "key", "kept"),
    [
        (http_error(disnake.NotFound, 404), "notFound", 0),
        (http_error(disnake.Forbidden, 403), "forbidden", 1),
        (http_error(status=400), "refused", 1),
    ],
)
async def test_buttons_refused_by_discord(guild, cog, error, key, kept):
    panel = await create(cog, guild)
    guild.chat.get_partial_message.return_value.edit.side_effect = error
    role = make_role(guild)
    text = await run(cog, guild, "add", panel=panel, role=role)
    assert text == TEXTS["errors"][key].format(id=panel)
    assert sql("SELECT * FROM role_panel_roles") == []
    assert len(sql("SELECT * FROM role_panels")) == kept


async def test_unknown_panel_and_emoji(guild, cog):
    role = make_role(guild)
    error = TEXTS["errors"]["notFound"].format(id=9)
    assert await run(cog, guild, "add", panel=9, role=role) == error
    assert await run(cog, guild, "remove", panel=9, role=role) == error
    assert await run(cog, guild, "delete", panel=9) == error
    text = await run(cog, guild, "add", panel=9, role=role, emoji="abc")
    assert text == TEXTS["errors"]["refused"]


async def test_panel_of_another_server(guild, cog):
    panel = await create(cog, guild)
    sql("UPDATE role_panels SET guildID = 77")
    text = await run(cog, guild, "delete", panel=panel)
    assert text == TEXTS["errors"]["notFound"].format(id=panel)
    assert len(sql("SELECT * FROM role_panels")) == 1


async def test_limit_holds_with_simultaneous_commands(guild, cog):
    panel = await create(cog, guild)
    for number in range(rolepanel.MAX_ROLES - 1):
        sql(
            "INSERT INTO role_panel_roles (panelID, roleID, label) "
            "VALUES (%s, %s, 'x')",
            panel,
            number,
        )
    texts = await asyncio.gather(
        *[
            run(cog, guild, "add", panel=panel, role=make_role(guild))
            for _ in range(3)
        ]
    )
    error = TEXTS["errors"]["tooMany"].format(max=rolepanel.MAX_ROLES)
    assert texts.count(error) == 2
    assert len(buttons(guild)) == rolepanel.MAX_ROLES


async def test_deleted_role_leaves_the_panels(guild, cog, logs, monkeypatch):
    panel = await create(cog, guild)
    red, blue = make_role(guild, name="Red"), make_role(guild, name="Blue")
    for role in (red, blue):
        await run(cog, guild, "add", panel=panel, role=role)
    await cog.on_guild_role_delete(red)
    assert buttons(guild) == ["Blue"]
    monkeypatch.setattr(cog, "remove_role", None)
    await cog.on_guild_role_delete(blue)
    assert "Failed to remove a deleted role" in logs()


async def test_create_errors(guild, cog, monkeypatch):
    text_channel = guild.chat
    guild.chat = make_channel(guild, disnake.Thread)
    text = await run(cog, guild, "create", title="x")
    assert text == TEXTS["errors"]["notText"]

    guild.chat = text_channel

    async def failed(*_):  # noqa: RUF029 - replaces an async method
        return None

    with monkeypatch.context() as patch:
        patch.setattr(rolepanel.Saver, "execute", failed)
        text = await run(cog, guild, "create", title="x")
    assert text == TEXTS["errors"]["notSaved"]
    guild.chat.sent[0].delete.assert_awaited_once()

    guild.chat.send.side_effect = http_error(disnake.Forbidden, 403)
    text = await run(cog, guild, "create", title="x")
    assert text == TEXTS["errors"]["forbidden"]


async def test_delete_a_panel_whose_message_is_gone(guild, cog):
    panel = await create(cog, guild)
    delete = guild.chat.get_partial_message.return_value.delete
    delete.side_effect = http_error(disnake.NotFound, 404)
    text = await run(cog, guild, "delete", panel=panel)
    assert text == TEXTS["done"]["delete"].format(id=panel)
    panel = await create(cog, guild)
    guild.channel_map.clear()
    text = await run(cog, guild, "delete", panel=panel)
    assert text == TEXTS["done"]["delete"].format(id=panel)
    assert sql("SELECT * FROM role_panels") == []
