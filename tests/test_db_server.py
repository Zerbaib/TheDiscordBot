"""Portable MariaDB of Windows: nothing is downloaded nor started."""

import hashlib
import io
import json
import os
import runpy
import subprocess
import sys
import zipfile
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import db_server

PASSWORDS = {"root": "root-pass", "bot": "bot-pass"}


@pytest.fixture
def base(monkeypatch, tmp_path):
    """Move every path of the script to a temporary folder."""
    folder = tmp_path / ".mariadb"
    for name, path in {
        "ROOT": tmp_path,
        "BASE": folder,
        "BIN": folder / "server" / "bin",
        "DATA_DIR": folder / "data",
        "LOG_FILE": folder / "mariadb.log",
        "SECRETS_FILE": folder / "secrets.json",
        "CONFIG_FILE": tmp_path / "config" / "config.json",
    }.items():
        monkeypatch.setattr(db_server, name, path)
    monkeypatch.setattr(db_server, "time", MagicMock())
    folder.mkdir()
    return folder


@pytest.fixture
def run(monkeypatch):
    """Replace subprocess.run."""
    result = SimpleNamespace(returncode=0, stdout="out", stderr="err")
    mock = MagicMock(return_value=result)
    monkeypatch.setattr(db_server.subprocess, "run", mock)
    return mock


@pytest.fixture
def archive(monkeypatch):
    """Replace the download by a small archive."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("server/bin/mariadbd.exe", "binary")
    content = buffer.getvalue()
    digest = hashlib.sha256(content).hexdigest()
    monkeypatch.setattr(db_server, "SHA256", digest)

    def retrieve(_, path, progress):
        path.write_bytes(content)
        progress(0, 1, -1)
        progress(3, 50, 100)

    mock = MagicMock(side_effect=retrieve)
    monkeypatch.setattr(db_server.urllib.request, "urlretrieve", mock)
    return mock


@pytest.mark.usefixtures("base")
def test_download_once(archive, capsys):
    db_server.download()
    db_server.download()
    archive.assert_called_once()
    assert (db_server.BIN / "mariadbd.exe").read_text() == "binary"
    assert not list(db_server.BASE.glob("*.zip"))
    assert "100%" in capsys.readouterr().out


@pytest.mark.usefixtures("archive")
def test_corrupted_download_is_not_extracted(base, monkeypatch, capsys):
    monkeypatch.setattr(db_server, "SHA256", "0" * 64)
    with pytest.raises(SystemExit):
        db_server.download()
    assert "Checksum mismatch" in capsys.readouterr().out
    assert list(base.iterdir()) == []


@pytest.mark.usefixtures("base")
def test_secrets_are_kept():
    first = db_server.load_secrets()
    assert first.keys() == PASSWORDS.keys()
    assert first["root"] != first["bot"]
    assert db_server.load_secrets() == first


def test_init_datadir(base, run, capsys):
    db_server.init_datadir(PASSWORDS)
    assert "--password=root-pass" in run.call_args.args[0]
    run.return_value.returncode = 1
    with pytest.raises(SystemExit):
        db_server.init_datadir(PASSWORDS)
    assert "mariadb-install-db failed" in capsys.readouterr().out
    (base / "data").mkdir()
    db_server.init_datadir(PASSWORDS)
    assert run.call_count == 2


def test_port_open(monkeypatch):
    with db_server.socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        monkeypatch.setattr(db_server, "PORT", listener.getsockname()[1])
        assert db_server.port_open()
    assert not db_server.port_open()


@pytest.fixture
def server(monkeypatch):
    """Replace subprocess.Popen, the server keeps running."""
    process = MagicMock(spec=subprocess.Popen)
    process.poll.return_value = None
    popen = MagicMock(return_value=process)
    monkeypatch.setattr(db_server.subprocess, "Popen", popen)
    process.popen = popen
    return process


def set_port(monkeypatch, states):
    """Choose the successive results of port_open."""
    values = iter(states)
    monkeypatch.setattr(
        db_server, "port_open", lambda: next(values, states[-1])
    )


@pytest.mark.usefixtures("base")
def test_start_server_waits_for_the_port(server, monkeypatch):
    set_port(monkeypatch, [False, False, True])
    assert db_server.start_server() is server
    assert "--bind-address=127.0.0.1" in server.popen.call_args.args[0]


@pytest.mark.usefixtures("base")
@pytest.mark.parametrize(
    ("ports", "code", "message"),
    [
        ([True], None, "already used"),
        ([False], 1, "stopped during startup"),
        ([False], None, "did not start in 30 seconds"),
    ],
)
def test_start_server_errors(
    server, monkeypatch, capsys, ports, code, message
):
    set_port(monkeypatch, ports)
    server.poll.return_value = code
    with pytest.raises(SystemExit):
        db_server.start_server()
    assert message in capsys.readouterr().out
    assert server.terminate.called is ("30 seconds" in message)


@pytest.mark.usefixtures("base")
def test_setup_database_hides_the_root_password(run, capsys):
    db_server.setup_database(PASSWORDS)
    command = run.call_args.args[0]
    assert "root-pass" not in " ".join(command)
    assert run.call_args.kwargs["env"]["MYSQL_PWD"] == "root-pass"
    assert "IDENTIFIED BY 'bot-pass'" in command[-1]
    run.return_value.returncode = 1
    with pytest.raises(SystemExit):
        db_server.setup_database(PASSWORDS)
    assert "SQL failed: err" in capsys.readouterr().out


@pytest.mark.usefixtures("base")
def test_update_config():
    db_server.update_config(PASSWORDS)
    config = json.loads(db_server.CONFIG_FILE.read_text())
    assert config["dbPass"] == "bot-pass"
    config["token"] = "mine"
    db_server.CONFIG_FILE.write_text(json.dumps(config))
    db_server.update_config({**PASSWORDS, "bot": "new"})
    config = json.loads(db_server.CONFIG_FILE.read_text())
    assert (config["token"], config["dbPass"]) == ("mine", "new")


def test_stop_server(run, server):
    db_server.stop_server(server, PASSWORDS)
    assert run.call_args.args[0][-1] == "shutdown"
    server.kill.assert_not_called()
    server.wait.side_effect = subprocess.TimeoutExpired("mariadbd", 30)
    db_server.stop_server(server, PASSWORDS)
    server.kill.assert_called_once_with()


@pytest.fixture
def steps(monkeypatch):
    """Replace the steps of serve."""
    mock = MagicMock()
    for name in ("setup_database", "update_config", "stop_server"):
        monkeypatch.setattr(db_server, name, getattr(mock, name))
    return mock


def test_serve_the_database_only(steps, server):
    assert db_server.serve(server, PASSWORDS, with_bot=False) == 0
    server.popen.assert_not_called()
    names = [c[0] for c in steps.mock_calls]
    assert names == ["setup_database", "update_config", "stop_server"]


def test_serve_returns_the_code_of_the_bot(steps, server):
    bot = server.popen.return_value = MagicMock()
    bot.wait.return_value = bot.poll.return_value = 3
    assert db_server.serve(server, PASSWORDS, with_bot=True) == 3
    assert server.popen.call_args.args[0] == [sys.executable, "main.py"]
    bot.terminate.assert_not_called()
    steps.stop_server.assert_called_once()


def test_ctrl_c_stops_the_bot_and_the_database(steps, server):
    bot = server.popen.return_value = MagicMock()
    bot.wait.side_effect = KeyboardInterrupt
    bot.poll.return_value = None
    assert db_server.serve(server, PASSWORDS, with_bot=True) == 0
    bot.terminate.assert_called_once_with()
    steps.stop_server.assert_called_once()


@pytest.mark.parametrize("with_bot", [True, False])
def test_main_on_windows(monkeypatch, with_bot):
    windows = SimpleNamespace(name="nt", environ=os.environ)
    monkeypatch.setattr(db_server, "os", windows)
    arguments = ["db_server.py", "--bot"][: 1 + with_bot]
    monkeypatch.setattr(sys, "argv", arguments)
    steps = MagicMock()
    steps.serve.return_value = 5
    for name in (
        "download",
        "load_secrets",
        "init_datadir",
        "start_server",
        "serve",
    ):
        monkeypatch.setattr(db_server, name, getattr(steps, name))
    with pytest.raises(SystemExit) as stop:
        db_server.main()
    assert stop.value.code == 5
    assert steps.serve.call_args.kwargs == {"with_bot": with_bot}
    steps.download.assert_called_once_with()


@pytest.mark.skipif(os.name == "nt", reason="refused elsewhere only")
def test_refused_outside_windows(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["db_server.py"])
    with pytest.raises(SystemExit) as stop:
        runpy.run_path(db_server.__file__, run_name="__main__")
    assert stop.value.code == 1
    assert "only supports Windows" in capsys.readouterr().out


def test_colors_in_a_terminal(monkeypatch, capsys):
    monkeypatch.setattr(db_server, "COLORED", True)
    db_server.step("hello")
    with pytest.raises(SystemExit):
        db_server.fail("broken")
    out = capsys.readouterr().out
    assert "\033[34m[DB]" in out
    assert "\033[31m[DB] broken" in out
