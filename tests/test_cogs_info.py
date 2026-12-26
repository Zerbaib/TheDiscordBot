"""Ranking, information, configuration, owner and fun commands."""

import sys
from pathlib import Path
from unittest.mock import MagicMock

import disnake
import pytest
from disnake.ext import commands
from PIL import Image

from src.data import var
from src.modules.fun import joke
from src.modules.managements import (
    botinfo,
    profile,
    serverinfo,
    show,
    userinfo,
)
from src.modules.managements import help as help_module
from src.modules.managements import set as set_module
from src.modules.owner import (
    inviteget,
    query,
    restart,
    serverlist,
    stats,
    stop,
)
from src.modules.ranking import leaderboard, rank
from src.modules.test import test as ping
from src.utils.guildconfig import (
    LANGUAGES,
    format_config,
    get_config,
    guild_lang,
    set_language,
    settings,
)
from src.utils.lang import get_language_file
from src.utils.loader import Loader
from tests.helpers import (
    GUILD_ID,
    LANG,
    MEMBER_ID,
    OWNER_ID,
    call,
    embed_of,
    field,
    http_error,
    make_bot,
    make_channel,
    make_guild,
    make_inter,
    make_member,
    make_role,
    make_user,
    sql,
)

INFO = LANG["Info"]
RANKING = LANG["Ranking"]


@pytest.fixture
def guild():
    """Guild of the commands."""
    return make_guild()


@pytest.fixture
def inter(guild):
    """Command run by a member."""
    return make_inter(guild, make_member(guild, MEMBER_ID))


def add_rank(user_id, xp, level=1, grade=None):
    """Add a member to the ranking."""
    sql(
        "INSERT INTO ranking (guildID, userID, xp, level, grade) "
        "VALUES (%s, %s, %s, %s, %s)",
        GUILD_ID,
        user_id,
        xp,
        level,
        grade,
    )


async def test_leaderboard(inter, logs):
    users = {
        10: make_user(10, "first"),
        11: make_user(11, "robot", bot=True),
        13: make_user(13, "last"),
    }

    def fetch(user_id):
        if user_id not in users:
            raise http_error(disnake.NotFound, 404)
        return users[user_id]

    bot = make_bot()
    bot.fetch_user.side_effect = fetch
    cog = leaderboard.Leaderboard(bot)
    await call(cog.leaderboard, cog, inter)
    embed = embed_of(inter.edit_original_response)
    assert embed.fields[0].value == RANKING["leaderboard"]["empty"]

    add_rank(10, 900, 5, "Gold II")
    add_rank(11, 800)
    add_rank(12, 700)
    add_rank(13, 100, 2, "Unknown")
    await call(cog.leaderboard, cog, inter)
    names = [f.name for f in embed_of(inter.edit_original_response).fields]
    icon = f"<:gold2:{var.EMOJIS_ID['gold2']}>"
    assert names == [f"1. {icon} first", "2.  last"]
    left = sql("SELECT userID FROM ranking ORDER BY userID")
    assert left == [(10,), (12,), (13,)]
    assert "Failed to fetch user 12" in logs()


@pytest.mark.parametrize("grade", [None, "Gold I", "Unknown"])
async def test_rank_draws_a_card(inter, logs, grade):
    add_rank(MEMBER_ID, 750, 5, grade)
    cog = rank.Rank(make_bot())
    await call(cog.rank, cog, inter, member=None)
    inter.response.defer.assert_awaited_once()
    file = inter.send.await_args.kwargs["file"]
    card = Image.open(file.fp)
    assert card.format == "PNG"
    assert card.size == Image.open(var.files["wallpaper"]).size
    # Center of the red avatar
    assert card.convert("RGB").getpixel((762, 92)) == (255, 0, 0)
    assert ("No icon for the grade" in logs()) is (grade == "Unknown")


@pytest.mark.parametrize(("bot", "key"), [(True, "isBot"), (False, "notRank")])
async def test_rank_without_card(guild, inter, bot, key):
    member = make_member(guild, bot=bot)
    cog = rank.Rank(make_bot())
    await call(cog.rank, cog, inter, member=member)
    text = RANKING["rank"]["errors"][key].format(mention=member.mention)
    assert embed_of(inter.send).description == text


@pytest.mark.parametrize(
    ("grade", "xp", "progress"),
    [("a", 5, 0.5), (None, 0, 0.0), ("x", 99, 1.0), ("b", 10, 1.0)],
)
def test_grade_progress(grade, xp, progress):
    grades = {"a": 0, "b": 10}
    assert rank.grade_progress(grades, grade, xp) == progress


async def test_joke(inter):
    cog = joke.Joke(make_bot())
    await call(cog.joke, cog, inter)
    send = inter.response.send_message
    assert embed_of(send).description in LANG["Joke"]["jokes"]
    inter.guild, inter.locale = None, disnake.Locale.fr
    await call(cog.joke, cog, inter)
    assert embed_of(send).description not in LANG["Joke"]["jokes"]


async def test_ping(inter):
    cog = ping.PingCommand(make_bot())
    await call(cog.ping, cog, inter)
    assert "50ms" in embed_of(inter.send).description


async def test_ping_and_botinfo_are_translated(guild, inter):
    await set_language(GUILD_ID, "FR")
    french = get_language_file("FR")
    cog = ping.PingCommand(make_bot())
    await call(cog.ping, cog, inter)
    assert "Latence" in embed_of(inter.send).description
    bot = make_bot(guild)
    bot.slash_commands = set()
    bot.get_user.return_value = make_user(OWNER_ID)
    info = botinfo.BotInfo(bot)
    await call(info.botinfo, info, inter)
    names = {f.name for f in embed_of(inter.send).fields}
    assert names < set(french["BotInfo"].values())


@pytest.mark.parametrize("known", [True, False])
async def test_botinfo(guild, inter, known):
    bot = make_bot(guild)
    bot.slash_commands = {1, 2, 3}
    owner = make_user(OWNER_ID, "the-owner")
    bot.get_user.return_value = owner if known else None
    bot.fetch_user.return_value = owner
    if not known:
        bot.owner_id = None
        bot.application_info.return_value = MagicMock(owner=owner)
    cog = botinfo.BotInfo(bot)
    await call(cog.botinfo, cog, inter)
    embed = embed_of(inter.send)
    assert "the-owner" in field(embed, "Owner")
    assert var.Version.get_local() in field(embed, "Bot Version")
    assert field(embed, "Slash Commands") == "```3```"


async def test_serverinfo(guild, inter):
    cog = serverinfo.ServerInfo(make_bot())
    await call(cog.serverinfo, cog, inter)
    embed = embed_of(inter.response.send_message)
    assert field(embed, INFO["fields"]["members"]) == "12"
    assert field(embed, INFO["fields"]["owner"]) == f"<@{OWNER_ID}>"
    assert embed.thumbnail.url is None
    guild.icon = MagicMock(url="https://cdn.test/icon.png")
    await call(cog.serverinfo, cog, inter)
    embed = embed_of(inter.response.send_message)
    assert embed.thumbnail.url == guild.icon.url


async def test_userinfo(guild, inter):
    cog = userinfo.Userinfo(make_bot())
    await call(cog.userinfo, cog, inter)
    embed = embed_of(inter.response.send_message)
    assert field(embed, INFO["fields"]["userId"]) == str(MEMBER_ID)
    assert field(embed, INFO["fields"]["nickname"]) == INFO["none"]
    other = make_member(guild)
    other.nick, other.joined_at = "Nick", None
    await call(cog.userinfo, cog, inter, member=other)
    embed = embed_of(inter.response.send_message)
    assert field(embed, INFO["fields"]["nickname"]) == "Nick"
    assert field(embed, INFO["fields"]["joinedServer"]) == INFO["none"]


async def test_profile_nickname(guild, inter):
    cog = profile.ProfileCommand(make_bot())
    await call(cog.profile, cog, inter)
    for nickname in ("Botty", None):
        await call(cog.nickname, cog, inter, nickname=nickname)
        guild.me.edit.assert_awaited_with(nick=nickname)
    text = LANG["Profile"]["nicknameReset"]
    assert embed_of(inter.response.send_message).description == text


@pytest.mark.parametrize(
    ("command", "option", "key"),
    [
        ("welcome", "channel", "welcome_channel"),
        ("leave", "channel", "leave_channel"),
        ("logs", "channel", "log_channel"),
        ("voice", "channel", "voice_table_channel"),
        ("suggestions", "channel", "suggestion_channel"),
        ("support", "role", "support_role"),
    ],
)
async def test_set_then_reset(guild, inter, command, option, key):
    cog = set_module.Set(make_bot())
    target = make_role(guild) if option == "role" else make_channel(guild)
    await call(cog.set_command, cog, inter)
    await call(getattr(cog, command), cog, inter, **{option: target})
    assert (await get_config(GUILD_ID))[key] == target.id
    embed = embed_of(inter.response.send_message)
    assert target.mention in embed.description
    assert target.mention in embed.fields[0].value
    await call(cog.reset, cog, inter, setting=key)
    assert (await get_config(GUILD_ID))[key] is None


async def test_set_language(guild, inter):
    cog = set_module.Set(make_bot())
    french = get_language_file("FR")["Config"]
    for choice, texts in (("FR", french), ("auto", LANG["Config"])):
        await call(cog.language, cog, inter, language=choice)
        embed = embed_of(inter.response.send_message)
        assert texts["languages"][choice] in embed.description
        assert texts["languages"][choice] in await format_config(
            guild, {"Config": texts}
        )
    guild.preferred_locale = disnake.Locale.fr
    assert await guild_lang(guild) == get_language_file("FR")
    await call(cog.language, cog, inter, language="EN")
    assert await guild_lang(guild) == LANG
    with pytest.raises(ValueError, match="DE"):
        await set_language(GUILD_ID, "DE")


def test_every_language_can_be_chosen():
    folders = {path.name for path in Path(var.folders["lang"]).iterdir()}
    assert set(LANGUAGES) == folders
    choices = set(set_module.LANGUAGE_CHOICES.values())
    assert choices == folders | {"auto"}
    assert choices == LANG["Config"]["languages"].keys()


async def test_set_reset_choices(inter):
    assert set(set_module.RESET_CHOICES.values()) == set(settings)
    cog = set_module.Set(make_bot())
    await call(cog.reset, cog, inter, setting="unknown")
    inter.response.send_message.assert_not_called()


async def test_show(guild, inter):
    cog = show.Show(make_bot())
    guild.icon = MagicMock(url="https://cdn.test/icon.png")
    await call(cog.show, cog, inter)
    embed = embed_of(inter.response.send_message)
    assert embed.description.count(LANG["Config"]["notSet"]) == len(settings)
    assert embed.thumbnail.url == guild.icon.url


@pytest.fixture
async def full_bot():
    """Real bot with every cog, not connected to Discord."""
    bot = commands.Bot(
        command_prefix="!",
        intents=disnake.Intents.all(),
        command_sync_flags=commands.CommandSyncFlags.none(),
        owner_id=OWNER_ID,
    )
    Loader(bot)
    yield bot
    for name in list(bot.extensions):
        bot.unload_extension(name)
    await bot.close()


async def show_help(bot, inter, theme=None):
    """Run /help and return its embed."""
    cog = bot.get_cog("Help")
    await call(cog.help, cog, inter, theme=theme)
    return embed_of(inter.response.send_message)


async def test_help_only_lists_the_allowed_themes(full_bot, guild, inter):
    themes = LANG["Help"]["themes"]

    def shown(embed):
        return {
            key
            for key, theme in themes.items()
            if any(theme["name"] in f.name for f in embed.fields)
        }

    member = shown(await show_help(full_bot, inter))
    assert {"economy", "casino", "fun"} <= member
    assert not {"owner", "moderation"} & member
    inter.author = make_member(
        guild, OWNER_ID, administrator=True, moderate_members=True
    )
    assert {"owner", "moderation"} <= shown(await show_help(full_bot, inter))
    inter.guild = None
    assert "moderation" in shown(await show_help(full_bot, inter))


async def test_help_theme(full_bot, guild, inter, monkeypatch):
    embed = await show_help(full_bot, inter, "owner")
    assert embed.description == LANG["Help"]["empty"]
    embed = await show_help(full_bot, inter, "economy")
    assert "`/pay <user> <amount>`" in embed.description
    monkeypatch.setattr(
        full_bot, "get_global_command_named", lambda _: MagicMock(id=77)
    )
    inter.author = make_member(guild, manage_guild=True)
    embed = await show_help(full_bot, inter, "community")
    assert "</giveaway start:77>" in embed.description
    assert "[winners]" in embed.description


def test_help_knows_every_theme_with_commands():
    assert set(help_module.THEME_CHOICES.values()) == set(help_module.themes)
    assert help_module.themes.keys() == LANG["Help"]["themes"].keys()
    assert help_module.get_theme(MagicMock(cog=None)) is None


async def test_inviteget(guild, inter):
    guild.text_channels = [make_channel(guild)]
    create = guild.text_channels[0].create_invite
    create.return_value = "https://discord.gg/x"
    cog = inviteget.InviteGet(make_bot(guild))
    await call(cog.inviteget, cog, inter, server_id="abc")
    inter.send.assert_awaited_with("Invalid server ID", ephemeral=True)
    await call(cog.inviteget, cog, inter, server_id="404")
    inter.send.assert_awaited_with("Server not found", ephemeral=True)
    await call(cog.inviteget, cog, inter, server_id=str(guild.id))
    assert "https://discord.gg/x" in embed_of(inter.send).description


async def test_query(inter):
    cog = query.Query(make_bot())
    await call(cog.query, cog, inter, request="SELECT 40 + 2")
    assert "42" in embed_of(inter.send).description
    await call(cog.query, cog, inter, request="DELETE FROM economy")
    assert "No return" in embed_of(inter.send).title


async def test_stats(guild, inter):
    add_rank(1, 1)
    bot = make_bot(guild)
    bot.application_commands = {1, 2}
    cog = stats.Stats(bot)
    await call(cog.stats, cog, inter)
    text = embed_of(inter.send).description
    assert "**Commands:** ``2``" in text
    assert "**Users in Ranking DB:** ``1``" in text
    assert "**Users in Economy DB:** ``0``" in text


async def test_serverlist(inter, logs):
    guilds = [make_guild(n) for n in range(1, 12)]
    cog = serverlist.ServerList(make_bot(*guilds[:10]))
    await call(cog.serverlist, cog, inter)
    text = embed_of(inter.send).description
    assert len(text.splitlines()) == 10
    assert "Test guild - 1 - 12 members" in text
    cog = serverlist.ServerList(make_bot(*guilds))
    await call(cog.serverlist, cog, inter)
    assert "too many servers" in embed_of(inter.send).description
    assert "Test guild - 11 - 12 members" in logs()


async def test_stop(inter):
    bot = make_bot()
    cog = stop.Stop(bot)
    await call(cog.stop, cog, inter)
    bot.close.assert_awaited_once()


async def test_restart_closes_before_starting_again(inter, monkeypatch):
    steps = MagicMock()
    bot = make_bot()
    steps.attach_mock(bot.close, "close")
    monkeypatch.setattr(restart.os, "execv", steps.execv)
    monkeypatch.setattr(sys, "argv", ["main.py"])
    cog = restart.Restart(bot)
    await call(cog.restart, cog, inter)
    assert [c[0] for c in steps.mock_calls] == ["close", "execv"]
    steps.execv.assert_called_with(sys.executable, ["python", "main.py"])


@pytest.mark.parametrize(
    "command",
    [
        inviteget.InviteGet.inviteget,
        query.Query.query,
        restart.Restart.restart,
        serverlist.ServerList.serverlist,
        stats.Stats.stats,
        stop.Stop.stop,
    ],
)
async def test_owner_commands_are_refused_to_the_others(command, inter):
    inter.bot = make_bot()
    inter.bot.is_owner.return_value = False
    with pytest.raises(commands.NotOwner):
        await command.checks[0](inter)
    inter.bot.is_owner.return_value = True
    assert await command.checks[0](inter)
