"""Startup of the bot: files, logs, cogs and main.py."""

import json
import runpy
import socket
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock

import disnake
import pytest
from disnake.ext import commands

from src.data import var
from src.utils import creator, loader, logger, saver, starter
from src.utils.logger import Log
from src.utils.version import VersionStatus
from tests.helpers import make_bot, make_guild

ROOT = Path(__file__).resolve().parent.parent


def wait_until(condition, timeout=5):
    """Wait for the threads of the log server."""
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timeout"
        time.sleep(0.01)


def set_config(path, **values):
    """Change some keys of config.json (None removes the key)."""
    config = json.loads(path.read_text(encoding="utf-8")) | values
    config = {k: v for k, v in config.items() if v is not None}
    path.write_text(json.dumps(config), encoding="utf-8")


@pytest.fixture
def new_files(tmp_path, monkeypatch):
    """Point the bot to folders that do not exist yet."""
    for name in ("config", "logs"):
        monkeypatch.setitem(var.folders, name, f"{tmp_path / name}/")
    for name in ("config", "emojis"):
        path = tmp_path / "config" / f"{name}.json"
        monkeypatch.setitem(var.files, name, str(path))
    monkeypatch.setattr(var.Run, "log_file", str(tmp_path / "logs" / "a.log"))
    return tmp_path


def test_first_launch_creates_the_files_then_stops(new_files, capsys):
    with pytest.raises(SystemExit) as stop:
        creator.Creator()
    assert stop.value.code == 1
    folder = new_files / "config"
    template = json.loads((folder / "config.json").read_text())
    assert template == var.data
    assert json.loads((folder / "emojis.json").read_text()) == var.EMOJIS_ID
    assert (new_files / "logs" / "a.log").exists()
    assert "First launch" in capsys.readouterr().out


def test_complete_config_starts(monkeypatch, capsys):
    opened = MagicMock()
    monkeypatch.setattr(saver, "Saver", opened)
    creator.Creator()
    opened.assert_called_once_with()
    Path(var.Run.log_file).touch()
    creator.Creator()
    assert "Log file already exists" in capsys.readouterr().out


def test_incomplete_config_lists_the_missing_keys(config_file, capsys):
    set_config(config_file, token="your_token", dbHost=None, logPort=None)
    with pytest.raises(SystemExit):
        creator.Creator()
    out = capsys.readouterr().out
    assert "- token" in out
    assert "- dbHost" in out
    assert "logPort" not in out
    assert "- prefix" not in out


def test_unwritable_files_are_reported(new_files, monkeypatch, capsys):
    monkeypatch.setattr(var, "load_config", lambda _: "error")
    monkeypatch.setattr(logger, "load_config", lambda _: "error")
    monkeypatch.setattr(logger, "write", MagicMock())
    # A file where the folders should be: mkdir and open both fail
    (new_files / "config").touch()
    (new_files / "logs").touch()
    maker = creator.Creator.__new__(creator.Creator)
    maker.emojis_file()
    maker.log_file()
    with pytest.raises(SystemExit):
        maker.config_file()
    creator.make_folder(str(new_files / "logs" / "sub"), "Sub")
    out = capsys.readouterr().out
    for name in ("emoji file", "log file", "config file", "sub folder"):
        assert f"Failed to create {name}" in out


@pytest.mark.parametrize(
    ("level", "shown"),
    [
        ("all", "ewils"),
        ("info", "ewi"),
        ("warn", "ew"),
        ("error", "e"),
        ("sql", "s"),
        ("-", ""),
    ],
)
def test_log_levels(config_file, capsys, logs, level, shown):
    set_config(config_file, logLevel=level)
    for write, text in (
        (Log.error, "e"),
        (Log.warn, "w"),
        (Log.info, "i"),
        (Log.log, "l"),
        (Log.sql, "s"),
    ):
        write(f"msg-{text}")
    for output in (capsys.readouterr().out, logs()):
        lines = [line for line in output.splitlines() if "msg-" in line]
        assert "".join(line[-1] for line in lines) == shown


def test_colors_only_in_a_terminal(monkeypatch, capsys, logs):
    monkeypatch.setattr(logger, "COLORED", True)
    Log.error("boom")
    assert var.Color.red in capsys.readouterr().out
    assert var.Color.red not in logs()


def test_console_is_switched_to_utf8(monkeypatch, tmp_path):
    with (tmp_path / "out").open("w", encoding="cp1252") as stream:
        monkeypatch.setattr(sys, "stdout", stream)
        logger.utf8_console()
        assert stream.encoding == "utf-8"


def test_log_server_address(config_file):
    set_config(config_file, logHost="-", logPort="abc")
    assert logger.log_host() == logger.DEFAULT_HOST
    assert logger.log_port() == logger.DEFAULT_PORT
    set_config(config_file, logHost="10.0.0.1", logPort="1234")
    assert (logger.log_host(), logger.log_port()) == ("10.0.0.1", 1234)


def test_live_logs_send_the_history_then_the_new_lines(logs):
    Log.info("before 🔩")
    logger.start_server()
    address = (logger.log_host(), logger.log_port())
    with socket.create_connection(address, timeout=5) as client:
        wait_until(lambda: logger.clients)
        Log.info("after")
        data = b""
        while b"after" not in data:
            data += client.recv(4096)
        assert "before 🔩" in data.decode()
    wait_until(lambda: not logger.clients)

    # The port is still used by the first server
    logger.start_server()
    assert "Live log server not started" in logs()


def test_stuck_log_client_is_dropped(monkeypatch):
    client = MagicMock(spec=socket.socket)
    pending = logger.queue.Queue()
    pending.put(b"waiting")
    monkeypatch.setattr(logger, "MAX_PENDING", 0)
    monkeypatch.setitem(logger.clients, client, pending)
    Log.info("one more line")
    wait_until(lambda: client.close.called)
    assert client not in logger.clients


def test_broken_log_client_is_dropped():
    client = MagicMock(spec=socket.socket)
    client.recv.side_effect = OSError
    client.sendall.side_effect = OSError
    logger.client_handler(client)
    assert client not in logger.clients
    pending = logger.queue.Queue()
    pending.put(b"line")
    logger.clients[client] = pending
    logger.sender(client, pending)
    assert client not in logger.clients
    assert client.close.called


async def test_every_cog_loads_and_logs_that_it_is_ready(logs):
    bot = commands.Bot(
        command_prefix="!",
        intents=disnake.Intents.all(),
        command_sync_flags=commands.CommandSyncFlags.none(),
    )
    try:
        loader.Loader(bot)
        files = list((ROOT / "src" / "modules").glob("*/*.py"))
        assert len(bot.extensions) == len(files)
        names = {command.name for command in bot.slash_commands}
        assert {"ban", "daily", "help", "rank", "ticket", "suggest"} <= names
        # These cogs start background work, tested in their own file
        busy = {"EcoCheck", "CustomVoiceCog", "SysRank", "Sanctions"}
        for name, cog in bot.cogs.items():
            if name not in busy | {"Giveaway", "Remind"} and hasattr(
                cog, "on_ready"
            ):
                before = len(logs())
                await cog.on_ready()
                assert "loaded" in logs()[before:], name
    finally:
        for name in list(bot.extensions):
            bot.unload_extension(name)
        await bot.close()


def test_loader_stops_on_a_broken_cog(tmp_path, monkeypatch, logs):
    (tmp_path / "theme").mkdir()
    (tmp_path / "theme" / "broken.py").touch()
    (tmp_path / "readme.txt").touch()
    monkeypatch.setitem(var.folders, "cogs", str(tmp_path))
    bot = MagicMock(spec=commands.Bot)
    bot.load_extension.side_effect = commands.ExtensionNotFound("broken")
    with pytest.raises(SystemExit):
        loader.Loader(bot)
    bot.load_extension.assert_called_once_with("src.modules.theme.broken")
    assert "Failed to load broken.py" in logs()


async def test_launch_runs_the_bot_and_reports_when_ready(monkeypatch, logs):
    bot = make_bot(make_guild())
    starter.Launch(bot)
    bot.run.assert_called_once_with("test-token")
    monkeypatch.setattr(var.Version, "get_online", lambda: None)
    on_ready = bot.event.call_args.args[0]
    await on_ready()
    assert "Can't open online version" in logs()
    assert "On 1 guilds" in logs()


def test_launch_stops_on_an_invalid_token(logs):
    bot = make_bot()
    bot.run.side_effect = disnake.LoginFailure("bad token")
    with pytest.raises(SystemExit):
        starter.Launch(bot)
    assert "bad token" in logs()


@pytest.mark.parametrize(
    ("status", "text"),
    [
        (VersionStatus.OUTDATED, "New version available: v2"),
        (VersionStatus.AHEAD, "is newer than"),
        (VersionStatus.OFFLINE, "Can't open online version"),
        (VersionStatus.INVALID, "Can't compare versions"),
        (VersionStatus.UP_TO_DATE, ""),
    ],
)
def test_version_status_log(monkeypatch, logs, status, text):
    monkeypatch.setattr(starter, "compare_versions", lambda *_: status)
    starter.log_version_status("v1", "v2")
    assert text in logs()
    assert bool(logs()) is bool(text)


@pytest.fixture
def main_steps(monkeypatch):
    """Replace the steps of main.py, the bot itself is not started."""
    monkeypatch.setattr(var, "folders", dict(var.folders))
    monkeypatch.setattr(var, "init_time", MagicMock())
    monkeypatch.setattr(commands, "Bot", MagicMock(spec=commands.Bot))
    steps = MagicMock()
    monkeypatch.setattr(creator, "Creator", steps.creator)
    monkeypatch.setattr(logger, "start_server", steps.server)
    monkeypatch.setattr(loader, "Loader", steps.loader)
    monkeypatch.setattr(starter, "Launch", steps.launch)
    return steps


def test_main_runs_the_steps_in_order(main_steps):
    runpy.run_path(str(ROOT / "main.py"), run_name="__main__")
    names = [c[0] for c in main_steps.mock_calls]
    assert names == ["creator", "server", "loader", "launch"]
    options = commands.Bot.call_args.kwargs
    assert options["owner_id"] == 42
    assert options["command_prefix"] == "!"


def test_main_exits_with_1_on_an_error(main_steps, logs):
    main_steps.loader.side_effect = RuntimeError("broken cog")
    with pytest.raises(SystemExit) as stop:
        runpy.run_path(str(ROOT / "main.py"), run_name="__main__")
    assert stop.value.code == 1
    assert "broken cog" in logs()


def test_main_does_nothing_when_imported(main_steps):
    runpy.run_path(str(ROOT / "main.py"), run_name="main")
    assert not main_steps.mock_calls
