"""Saver, migrations, caches, locks and the helpers reading the tables."""

import asyncio
import json
from unittest.mock import MagicMock

import disnake
import mysql.connector
import pytest

from src.utils import cache, guildconfig, migrations, saver, ticket
from src.utils.cache import TableCache
from src.utils.economy import add_coins, get_coins
from src.utils.locks import KeyedLock
from src.utils.saver import Saver
from tests.helpers import (
    GUILD_ID,
    LANG,
    make_channel,
    make_guild,
    make_role,
    sql,
)


async def test_saver_round_trip():
    row = {"guildID": 1, "userID": 2, "coins": 5}
    await Saver.save("economy", row)
    where = ["guildID = 1", "userID = 2"]
    assert await Saver.fetch("economy", where, "coins") == [(5,)]
    await Saver.update("economy", where, {"coins": 9})
    assert await Saver.fetch("economy", where, ["coins", "userID"]) == [(9, 2)]
    assert len(await Saver.fetch("economy", [])) == 1
    await Saver.save("ranking", {"guildID": 1, "userID": 2})
    await Saver.update("ranking", [], {"grade": "Gold I"})
    assert sql("SELECT grade FROM ranking") == [("Gold I",)]


async def test_execute_returns_the_inserted_id():
    query = "INSERT INTO ticket_types (guildID, name) VALUES (%s, %s)"
    first = await Saver.execute(query, (1, "a"))
    assert await Saver.execute(query, (1, "b")) == first + 1


async def test_saver_errors_are_logged_not_raised(logs):
    assert await Saver.fetch("missing", []) == []
    assert await Saver.query("SELECT * FROM missing") == []
    assert await Saver.execute("DELETE FROM missing") is None
    await Saver.save("missing", {"a": 1})
    await Saver.update("missing", [], {"a": 1})
    for text in ("fetch data", "execute query", "save data", "update data"):
        assert f"Failed to {text}" in logs()


def test_saver_startup(capsys, monkeypatch):
    bot_saver = Saver()
    bot_saver.close()
    assert "guilds" in capsys.readouterr().out
    monkeypatch.setattr(Saver, "init_db", lambda _: [])
    Saver().close()
    assert "Aucune donnée" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("name", "error"),
    [
        ("connect", mysql.connector.Error("down")),
        ("migrate", migrations.MigrationError("newer")),
        ("run", mysql.connector.Error("broken")),
    ],
)
def test_saver_startup_errors_stop_the_bot(monkeypatch, logs, name, error):
    target = mysql.connector if name == "connect" else saver
    monkeypatch.setattr(target, name, MagicMock(side_effect=error))
    with pytest.raises(SystemExit) as stop:
        Saver()
    assert stop.value.code == 1
    assert str(error) in logs()


def write_scripts(folder, *names):
    """Create migration scripts, each one creating its own table."""
    for name in names:
        table = f"tmp_{name.split('_')[0]}"
        (folder / name).write_text(f"CREATE TABLE {table} (id INT);\n;")


def test_migrations_run_once_and_in_order(tmp_path, monkeypatch):
    monkeypatch.setattr(
        migrations,
        "list_migrations",
        lambda real=migrations.list_migrations: real(tmp_path),
    )
    cur, commit = MagicMock(), MagicMock()
    cur.fetchall.return_value = [(1,)]
    write_scripts(tmp_path, "010_c.sql", "001_a.sql", "002_b.sql")
    assert migrations.migrate(cur, commit) == 10
    queries = [c.args[0] for c in cur.execute.call_args_list]
    created = [q for q in queries if q.startswith("CREATE TABLE tmp")]
    assert created == [
        "CREATE TABLE tmp_002 (id INT)",
        "CREATE TABLE tmp_010 (id INT)",
    ]
    cur.fetchall.return_value = [(10,)]
    assert migrations.migrate(cur, commit) == 10
    cur.fetchall.return_value = [(11,)]
    with pytest.raises(migrations.MigrationError, match="update the bot"):
        migrations.migrate(cur, commit)


def test_real_database_is_at_the_last_version():
    last = migrations.list_migrations()[-1].version
    assert sql("SELECT version FROM schema_version") == [(last,)]


@pytest.mark.parametrize(
    ("names", "message"),
    [
        (["first.sql"], "Invalid migration name"),
        (["001_a.sql", "1_b.sql"], "used twice"),
    ],
)
def test_invalid_migration_files(tmp_path, names, message):
    write_scripts(tmp_path, *names)
    with pytest.raises(migrations.MigrationError, match=message):
        migrations.list_migrations(tmp_path)


async def test_cache_is_emptied_by_writes_only():
    values = iter(range(10))

    async def load():
        await asyncio.sleep(0)
        return next(values)

    table_cache = TableCache("economy")
    assert await table_cache.get("k", load) == 0
    assert await table_cache.get("k", load) == 0
    await Saver.query("SELECT 1 FROM economy")
    await Saver.execute("DELETE FROM ranking")
    assert await table_cache.get("k", load) == 0
    await Saver.execute("DELETE FROM economy")
    assert await table_cache.get("k", load) == 1
    cache.clear_all()
    assert await table_cache.get("k", load) == 2


async def test_cache_expires_and_ignores_stale_loads():
    expired = TableCache("economy", ttl=-1)
    calls = []

    async def load():
        calls.append(1)
        await asyncio.sleep(0)
        return len(calls)

    assert [await expired.get("k", load) for _ in range(2)] == [1, 2]

    stale = TableCache("economy")

    async def load_during_write():
        await asyncio.sleep(0)
        stale.clear()
        return "old"

    assert await stale.get("k", load_during_write) == "old"
    assert await stale.get("k", load) == 3


async def test_keyed_lock_serializes_the_same_member():
    lock, order = KeyedLock(), []

    async def job(name, *keys):
        async with lock.hold(*keys):
            order.append(f"{name}+")
            await asyncio.sleep(0.01)
            order.append(f"{name}-")

    # Opposite orders would deadlock without the sort
    await asyncio.wait_for(
        asyncio.gather(
            job("a", (1, 1), (1, 2)), job("b", (1, 2), (1, 1), (1, 1))
        ),
        timeout=5,
    )
    assert order == ["a+", "a-", "b+", "b-"]
    order.clear()
    await asyncio.gather(job("a", (1, 1)), job("b", (1, 2)))
    assert order[:2] == ["a+", "b+"]
    assert not lock._locks
    assert not lock._users


async def wait_for_lock(lock):
    """Take the lock and release it at once."""
    async with lock.hold((1, 1)):
        pass


async def test_keyed_lock_is_released_when_a_waiter_is_cancelled():
    lock = KeyedLock()
    async with lock.hold((1, 1)):
        waiter = asyncio.create_task(wait_for_lock(lock))
        await asyncio.sleep(0)
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter
    assert not lock._locks


async def test_economy_account():
    assert await get_coins(1, 2) == (0, 0, True)
    await add_coins(1, 2, 30)
    await add_coins(1, 2, -10)
    assert await get_coins(1, 2) == (20, 0, False)


async def test_guild_config_changes():
    empty = dict.fromkeys(guildconfig.settings)
    assert await guildconfig.get_config(GUILD_ID) == empty
    await guildconfig.set_config(GUILD_ID, "log_channel", 7)
    config = await guildconfig.get_config(GUILD_ID)
    assert config == {**empty, "log_channel": 7}
    config["log_channel"] = 8
    assert (await guildconfig.get_config(GUILD_ID))["log_channel"] == 7
    await guildconfig.set_config(GUILD_ID, "log_channel", None)
    assert await guildconfig.get_config(GUILD_ID) == empty
    assert sql("SELECT COUNT(*) FROM guilds") == [(1,)]
    with pytest.raises(KeyError):
        await guildconfig.set_config(GUILD_ID, "id = 1; --", 1)


async def test_reads_survive_a_database_error(monkeypatch, logs):
    async def broken(*_):
        await asyncio.sleep(0)
        msg = "gone away"
        raise mysql.connector.Error(msg)

    monkeypatch.setattr(guildconfig, "run_async", broken)
    monkeypatch.setattr(ticket, "run_async", broken)
    config = await guildconfig.get_config(GUILD_ID)
    assert set(config.values()) == {None}
    assert await ticket.get_types(GUILD_ID) == []
    assert await guildconfig.guild_lang(make_guild()) == LANG
    assert "Failed to read the guild config" in logs()
    assert "Failed to read the guild language" in logs()
    assert "Failed to read the ticket types" in logs()


async def test_format_config_shows_every_setting():
    guild = make_guild()
    channel, role = make_channel(guild), make_role(guild)
    await guildconfig.set_config(guild.id, "log_channel", channel.id)
    await guildconfig.set_config(guild.id, "support_role", role.id)
    await guildconfig.set_config(guild.id, "leave_channel", 404)
    text = await guildconfig.format_config(guild, LANG)
    assert len(text.splitlines()) >= len(guildconfig.settings)
    assert channel.mention in text
    assert role.mention in text
    unset = len(guildconfig.settings) - 2
    assert text.count(LANG["Config"]["notSet"]) == unset


def test_text_channel_ignores_other_kinds():
    guild = make_guild()
    text = make_channel(guild)
    voice = make_channel(guild, disnake.VoiceChannel)
    assert guildconfig.text_channel(guild, text.id) is text
    assert guildconfig.text_channel(guild, voice.id) is None
    assert guildconfig.text_channel(guild, None) is None


def test_test_database_is_not_the_real_one(config_file):
    config = json.loads(config_file.read_text(encoding="utf-8"))
    assert config["dbName"].endswith("_test")
    assert config["dbName"] == saver.DB_NAME
