"""The /voice command of the temporary voice channels."""

import asyncio
from unittest.mock import MagicMock

import disnake
import pytest

from src.modules.community import voicecontrol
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
    sql,
)

TEXTS = LANG["Voice"]


@pytest.fixture
def guild():
    """Guild with a temporary channel, its owner and a guest."""
    guild = make_guild()
    guild.owner_of = make_member(guild, MEMBER_ID, "owner")
    guild.guest = make_member(guild, name="guest")
    guild.room = make_channel(guild, disnake.VoiceChannel, "room")
    guild.room.members = [guild.owner_of, guild.guest]
    guild.room.overwrites_for.side_effect = lambda _: (
        disnake.PermissionOverwrite(speak=False)
    )
    for member in guild.room.members:
        member.voice = MagicMock(spec=disnake.VoiceState, channel=guild.room)
    sql(
        "INSERT INTO temp_voice_channels VALUES (%s, %s, %s, 0)",
        guild.room.id,
        guild.id,
        MEMBER_ID,
    )
    return guild


@pytest.fixture
def cog():
    """Cog of the /voice command."""
    return voicecontrol.VoiceControl(make_bot())


async def run(cog, guild, name, /, author=None, **options):
    """Run a sub command after its group, return the text of the answer."""
    inter = make_inter(guild, author or guild.owner_of)
    await call(cog.voice, cog, inter)
    inter.response.defer.assert_awaited_once_with(ephemeral=True)
    await call(getattr(cog, name), cog, inter, **options)
    inter.edit_original_response.assert_awaited_once()
    return embed_of(inter.edit_original_response).description


def rights(guild, target):
    """Read the last rights given to a member or a role."""
    calls = guild.room.set_permissions.await_args_list
    return [c.kwargs["overwrite"] for c in calls if c.args[0] is target][-1]


async def test_rename_and_limit(guild, cog):
    text = await run(cog, guild, "rename", name="Chill")
    assert text == TEXTS["done"]["rename"].format(name="Chill")
    guild.room.edit.assert_awaited_with(name="Chill")
    text = await run(cog, guild, "limit", places=4)
    assert text == TEXTS["done"]["limit"].format(places=4)
    guild.room.edit.assert_awaited_with(user_limit=4)
    text = await run(cog, guild, "limit", places=0)
    assert text == TEXTS["done"]["noLimit"]


async def test_lock_keeps_the_access_of_the_bot(guild, cog):
    assert await run(cog, guild, "lock") == TEXTS["done"]["lock"]
    targets = [c.args[0] for c in guild.room.set_permissions.await_args_list]
    assert targets == [guild.me, guild.default_role]
    assert rights(guild, guild.me).connect is True
    everyone = rights(guild, guild.default_role)
    assert everyone.connect is False
    # The other rights of the channel are kept
    assert everyone.speak is False
    assert await run(cog, guild, "unlock") == TEXTS["done"]["unlock"]
    assert rights(guild, guild.default_role).connect is True


async def test_kick(guild, cog):
    text = await run(cog, guild, "kick", member=guild.guest)
    assert guild.guest.mention in text
    guild.guest.edit.assert_awaited_once_with(voice_channel=None)
    for other in (guild.owner_of, make_member(guild)):
        text = await run(cog, guild, "kick", member=other)
        error = TEXTS["errors"]["notInChannel"]
        assert text == error.format(member=other.mention)
        other.edit.assert_not_called()


async def test_transfer(guild, cog):
    robot = make_member(guild, bot=True)
    guild.room.members.append(robot)
    text = await run(cog, guild, "transfer", member=robot)
    assert text == TEXTS["errors"]["bot"]
    await run(cog, guild, "transfer", member=guild.guest)
    assert rights(guild, guild.guest).manage_channels
    assert rights(guild, guild.owner_of).manage_channels is None
    owners = sql("SELECT ownerID FROM temp_voice_channels")
    assert owners == [(guild.guest.id,)]
    # The old owner lost the control, the new one has it
    text = await run(cog, guild, "lock")
    error = TEXTS["errors"]["notOwner"]
    assert text == error.format(owner=guild.guest.mention)
    text = await run(cog, guild, "lock", author=guild.guest)
    assert text == TEXTS["done"]["lock"]


@pytest.mark.parametrize(
    ("name", "options"),
    [
        ("rename", {"name": "x"}),
        ("limit", {"places": 1}),
        ("lock", {}),
        ("unlock", {}),
        ("kick", {"member": None}),
        ("transfer", {"member": None}),
    ],
)
async def test_only_in_an_owned_temporary_channel(guild, cog, name, options):
    text = await run(cog, guild, name, author=guild.guest, **options)
    error = TEXTS["errors"]["notOwner"]
    assert text == error.format(owner=guild.owner_of.mention)
    sql("DELETE FROM temp_voice_channels")
    text = await run(cog, guild, name, **options)
    assert text == TEXTS["errors"]["notTemporary"]
    guild.owner_of.voice = None
    text = await run(cog, guild, name, **options)
    assert text == TEXTS["errors"]["notTemporary"]
    guild.room.edit.assert_not_called()
    guild.room.set_permissions.assert_not_called()


async def test_discord_refuses_the_change(guild, cog, monkeypatch):
    guild.room.edit.side_effect = http_error(disnake.Forbidden, 403)
    text = await run(cog, guild, "rename", name="x")
    assert text == TEXTS["errors"]["forbidden"]

    async def wait(**_):
        await asyncio.sleep(60)

    monkeypatch.setattr(voicecontrol, "EDIT_TIMEOUT", 0.01)
    guild.room.edit.side_effect = wait
    text = await run(cog, guild, "rename", name="x")
    assert text == TEXTS["errors"]["tooFast"]


async def test_failed_transfer_keeps_the_owner(guild, cog):
    error = http_error(disnake.Forbidden, 403)
    guild.room.set_permissions.side_effect = error
    text = await run(cog, guild, "transfer", member=guild.guest)
    assert text == TEXTS["errors"]["forbidden"]
    owners = sql("SELECT ownerID FROM temp_voice_channels")
    assert owners == [(MEMBER_ID,)]
