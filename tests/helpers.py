"""Simulated Discord objects and shortcuts shared by the tests.

The mocks use the disnake classes as spec: an attribute or a method that
does not exist in disnake raises, and isinstance() works as in the bot.
"""

import inspect
import itertools
from collections.abc import AsyncIterator, Iterable
from datetime import UTC, datetime, timedelta
from io import BytesIO
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import disnake
from disnake.ext import commands
from PIL import Image

from src.utils.lang import get_language_file
from src.utils.saver import run

GUILD_ID = 1000
OWNER_ID = 1
BOT_ID = 2
MOD_ID = 3
MEMBER_ID = 4
LANG = get_language_file("EN")

_ids = itertools.count(500_000)


def next_id() -> int:
    """Get a new unique Discord id."""
    return next(_ids)


def sql(query: str, *params: object) -> list[Any]:
    """Run a query on the test database."""
    return run(query, params)[0]


def http_error(
    cls: type[disnake.HTTPException] = disnake.HTTPException,
    status: int = 500,
) -> disnake.HTTPException:
    """Build an error of the Discord API."""
    return cls(MagicMock(status=status, reason="test"), "test error")


async def aiter_of(items: Iterable[Any]) -> AsyncIterator[Any]:
    """Iterate asynchronously over a list."""
    for item in items:
        yield item


def png_bytes(size: int = 64) -> bytes:
    """Build a small red avatar."""
    buffer = BytesIO()
    Image.new("RGB", (size, size), "red").save(buffer, "PNG")
    return buffer.getvalue()


def make_role(
    guild: Any, position: int = 1, name: str = "role", role_id: int = 0
) -> disnake.Role:
    """Build a real role: roles are compared by position."""
    role = disnake.Role(
        guild=guild,
        state=MagicMock(),
        data={
            "id": str(role_id or next_id()),
            "name": name,
            "permissions": "0",
            "position": position,
            "colors": {
                "primary_color": 0,
                "secondary_color": None,
                "tertiary_color": None,
            },
            "hoist": False,
            "managed": False,
            "mentionable": False,
        },
    )
    guild.role_map[role.id] = role
    return role


def fill_user(user: Any, user_id: int, name: str, bot: bool) -> Any:
    """Set the attributes shared by the users and the members."""
    user.id = user_id
    user.name = user.display_name = name
    user.mention = f"<@{user_id}>"
    user.bot = bot
    user.created_at = datetime(2020, 1, 1, tzinfo=UTC)
    user.__str__.return_value = name
    user.display_avatar.url = f"https://cdn.test/{user_id}.png"
    user.display_avatar.with_size.return_value.read = AsyncMock(
        return_value=png_bytes()
    )
    return user


def make_user(user_id: int = 0, name: str = "user", bot: bool = False) -> Any:
    """Build a user who is not in the guild."""
    user = MagicMock(spec=disnake.User)
    return fill_user(user, user_id or next_id(), name, bot)


def make_member(
    guild: Any,
    user_id: int = 0,
    name: str = "member",
    position: int = 1,
    bot: bool = False,
    **permissions: bool,
) -> Any:
    """Build a member of the guild, position is the one of their top role."""
    member = MagicMock(spec=disnake.Member)
    fill_user(member, user_id or next_id(), name, bot)
    member.guild = guild
    member.nick = None
    member.voice = None
    member.current_timeout = None
    member.joined_at = datetime(2021, 1, 1, tzinfo=UTC)
    member.color = disnake.Color.blue()
    member.guild_permissions = disnake.Permissions(**permissions)
    member.top_role = make_role(guild, position, f"top-{name}")
    member.roles = [guild.default_role, member.top_role]
    guild.member_map[member.id] = member
    guild.members.append(member)
    return member


def make_guild(guild_id: int = GUILD_ID, locale: str = "en-US") -> Any:
    """Build a guild with its owner and the bot."""
    guild = MagicMock(spec=disnake.Guild)
    guild.id = guild_id
    guild.name = "Test guild"
    guild.preferred_locale = disnake.Locale(locale)
    guild.icon = None
    guild.members = []
    guild.emojis = []
    guild.member_count = 12
    guild.premium_subscription_count = 3
    guild.created_at = datetime(2019, 1, 1, tzinfo=UTC)
    guild.member_map, guild.role_map, guild.channel_map = {}, {}, {}
    guild.audit_entries = []
    guild.get_member.side_effect = guild.member_map.get
    guild.get_role.side_effect = guild.role_map.get
    guild.get_channel.side_effect = guild.channel_map.get
    guild.audit_logs.side_effect = lambda **_: aiter_of(guild.audit_entries)
    guild.default_role = make_role(guild, 0, "@everyone", guild_id)
    guild.roles = [guild.default_role]
    guild.owner_id = OWNER_ID
    make_member(guild, OWNER_ID, "owner", position=100)
    guild.me = make_member(guild, BOT_ID, "bot", position=50, bot=True)
    return guild


def make_message(
    channel: Any, author: Any = None, content: str = "", message_id: int = 0
) -> Any:
    """Build a message of a channel."""
    message = MagicMock(spec=disnake.Message)
    message.id = message_id or next_id()
    message.channel = channel
    message.guild = channel.guild
    message.author = author
    message.content = message.clean_content = content
    message.attachments = []
    message.embeds = []
    message.type = disnake.MessageType.default
    message.created_at = datetime(2024, 5, 1, 12, 30, tzinfo=UTC)
    message.jump_url = f"https://discord.test/{message.id}"
    return message


def make_channel(
    guild: Any,
    kind: type[Any] = disnake.TextChannel,
    name: str = "channel",
    channel_id: int = 0,
) -> Any:
    """Build a channel of the guild, sending in it returns a new message."""
    channel = MagicMock(spec=kind)
    channel.id = channel_id or next_id()
    channel.name = name
    channel.guild = guild
    channel.mention = f"<#{channel.id}>"
    channel.__str__.return_value = name
    if kind is not disnake.CategoryChannel:
        channel.sent = []

        def send(*_: object, **__: object) -> Any:
            channel.sent.append(make_message(channel, guild.me))
            return channel.sent[-1]

        channel.send.side_effect = send
        partial = MagicMock(spec=disnake.PartialMessage)
        channel.get_partial_message.return_value = partial
    guild.channel_map[channel.id] = channel
    return channel


def make_inter(
    guild: Any,
    author: Any,
    channel: Any = None,
    kind: type[Any] = disnake.ApplicationCommandInteraction,
) -> Any:
    """Build an interaction of a member."""
    inter = MagicMock(spec=kind)
    inter.guild = guild
    inter.author = author
    inter.channel = channel
    inter.locale = disnake.Locale.en_US
    inter.created_at = datetime.now(UTC)
    inter.response = MagicMock(spec=disnake.InteractionResponse)
    inter.followup = MagicMock(spec=disnake.Webhook)
    return inter


def make_click(
    guild: Any, author: Any, custom_id: str | None, message: Any = None
) -> Any:
    """Build a click on a button."""
    channel = message.channel if message else None
    inter = make_inter(guild, author, channel, disnake.MessageInteraction)
    inter.component = MagicMock(custom_id=custom_id)
    inter.message = message
    return inter


def make_bot(*guilds: Any) -> Any:
    """Build the bot, in some guilds."""
    bot = MagicMock(spec=commands.Bot)
    bot.user = make_user(BOT_ID, "bot", bot=True)
    bot.guilds = list(guilds)
    bot.users = [bot.user]
    bot.latency = 0.05
    bot.owner_id = OWNER_ID
    by_id = {guild.id: guild for guild in guilds}
    bot.get_guild.side_effect = by_id.get
    return bot


def audit_entry(
    user: Any, target_id: int, age: int = 0, reason: str | None = None
) -> Any:
    """Build an audit log entry, age is in seconds."""
    entry = MagicMock(spec=disnake.AuditLogEntry)
    entry.user = user
    entry.target = disnake.Object(target_id)
    entry.reason = reason
    entry.created_at = datetime.now(UTC) - timedelta(seconds=age)
    entry.after = MagicMock(spec=[])
    return entry


async def call(command: Any, cog: Any, inter: Any, **options: object) -> Any:
    """Run a slash command, with the defaults Discord would give."""
    params = inspect.signature(command.callback).parameters
    for name, param in params.items():
        if name not in options and isinstance(
            param.default, commands.ParamInfo
        ):
            assert not param.default.required, f"missing option {name}"
            options[name] = param.default.default
    return await command.callback(cog, inter, **options)


def embed_of(mock: Any) -> disnake.Embed:
    """Embed of the last call of a send or edit method."""
    mock.assert_awaited()
    return mock.await_args.kwargs["embed"]


def field(embed: disnake.Embed, name: str) -> str:
    """Value of a field of an embed."""
    return next(f.value for f in embed.fields if f.name == name)
