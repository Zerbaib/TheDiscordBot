"""Database setup on Linux: no command is really run."""

import json
import runpy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import db_setup
from src.data.var import data


@pytest.fixture
def commands(monkeypatch, tmp_path):
    """Replace the commands and the config, record what is run."""
    run = MagicMock(return_value=SimpleNamespace(returncode=0, stderr=""))
    monkeypatch.setattr(db_setup.subprocess, "run", run)
    monkeypatch.setattr(db_setup, "ROOT", tmp_path)
    config = tmp_path / "config" / "config.json"
    monkeypatch.setattr(db_setup, "CONFIG_FILE", config)
    monkeypatch.setattr(db_setup.os, "geteuid", lambda: 1000)
    set_programs(monkeypatch, "sudo", "apt-get", "mariadb", "systemctl")
    run.lines = lambda: [" ".join(c.args[0]) for c in run.call_args_list]
    return run


def set_programs(monkeypatch, *names):
    """Choose the programs installed on the machine."""
    monkeypatch.setattr(
        db_setup.shutil, "which", lambda name: name if name in names else None
    )


def write_config(**values):
    """Write a config.json based on the template."""
    db_setup.CONFIG_FILE.parent.mkdir(exist_ok=True)
    db_setup.CONFIG_FILE.write_text(json.dumps({**data, **values}))


def read_config():
    """Read config.json."""
    return json.loads(db_setup.CONFIG_FILE.read_text())


FILLED = {
    "dbUser": "me",
    "dbPass": "x",
    "dbHost": "localhost",
    "dbPort": "3306",
    "dbName": "db",
}


def test_first_launch(commands, capsys):
    db_setup.main()
    config = read_config()
    assert config["dbUser"] == "bot"
    assert config["dbHost"] == "127.0.0.1"
    assert config["token"] == data["token"]
    sql = commands.call_args.kwargs["input"]
    assert f"IDENTIFIED BY '{config['dbPass']}'" in sql
    assert "CREATE DATABASE IF NOT EXISTS `thediscordbot`" in sql
    # The password is neither in the process list nor in the console
    assert config["dbPass"] not in " ".join(commands.lines())
    assert config["dbPass"] not in capsys.readouterr().out
    assert commands.lines()[-1] == "sudo mariadb -uroot"


def test_first_launch_keeps_the_other_settings(commands):
    write_config(token="mine")
    db_setup.main()
    assert read_config()["token"] == "mine"
    assert commands.called


@pytest.mark.parametrize(
    ("host", "checked"), [("localhost", True), ("db.example.com", False)]
)
def test_configured_database_is_only_started(commands, host, checked):
    write_config(**{**FILLED, "dbHost": host})
    db_setup.main()
    lines = ["systemctl is-active --quiet mariadb"] if checked else []
    assert [line for line in commands.lines() if "ctl" in line] == lines
    assert read_config()["dbPass"] == "x"


def test_incomplete_remote_server_is_left_alone(commands):
    write_config(dbHost="db.example.com")
    db_setup.main()
    commands.assert_not_called()


def test_install_with_apt(commands, monkeypatch):
    set_programs(monkeypatch, "sudo", "apt-get")

    def run(command, **_):
        if "install" in command:
            set_programs(monkeypatch, "sudo", "apt-get", "mysql")
        return SimpleNamespace(returncode=0)

    commands.side_effect = run
    assert db_setup.install() == "mysql"
    assert commands.lines() == [
        "sudo apt-get update -q",
        "sudo apt-get install -y -q mariadb-server",
    ]


@pytest.mark.parametrize(
    ("programs", "code", "message"),
    [
        ((), 0, "apt-get is not available"),
        (("sudo", "apt-get"), 1, "Installing mariadb-server failed"),
        (("sudo", "apt-get"), 0, "client not found after install"),
    ],
)
def test_install_errors(
    commands, monkeypatch, capsys, programs, code, message
):
    set_programs(monkeypatch, *programs)
    commands.return_value.returncode = code
    with pytest.raises(SystemExit):
        db_setup.install()
    assert message in capsys.readouterr().out


def test_root_rights(monkeypatch, capsys):
    monkeypatch.setattr(db_setup.os, "geteuid", lambda: 0)
    assert db_setup.as_root(["ls"]) == ["ls"]
    monkeypatch.setattr(db_setup.os, "geteuid", lambda: 1000)
    set_programs(monkeypatch)
    with pytest.raises(SystemExit):
        db_setup.as_root(["ls"])
    assert "install sudo" in capsys.readouterr().out


@pytest.mark.parametrize("systemd", [True, False])
def test_stopped_service_is_started(commands, monkeypatch, systemd):
    monkeypatch.setattr(db_setup.Path, "exists", lambda _: systemd)
    set_programs(monkeypatch, "sudo", "systemctl", "service")
    commands.side_effect = [
        SimpleNamespace(returncode=3),
        SimpleNamespace(returncode=0),
    ]
    db_setup.start_service()
    assert commands.lines()[-1] == (
        "sudo systemctl enable --now mariadb"
        if systemd
        else "sudo service mariadb start"
    )


def test_running_service_and_unknown_system(commands, monkeypatch):
    set_programs(monkeypatch, "sudo", "service")
    db_setup.start_service()
    assert commands.lines() == ["sudo service mariadb status"]
    set_programs(monkeypatch)
    db_setup.start_service()
    assert commands.call_count == 1


def test_failures_stop_the_script(commands, monkeypatch, capsys):
    monkeypatch.setattr(db_setup, "COLORED", True)
    commands.return_value = SimpleNamespace(returncode=1, stderr="denied\n")
    with pytest.raises(SystemExit) as stop:
        db_setup.setup_database("mariadb", "x")
    assert stop.value.code == 1
    with pytest.raises(SystemExit):
        db_setup.run(["false"], "Starting MariaDB")
    out = capsys.readouterr().out
    assert "SQL failed: denied" in out
    assert "Starting MariaDB failed" in out
    assert "\033[34m[DB]" in out


def test_run_as_a_script(commands, tmp_path):
    # A copy: the script writes config.json next to itself
    script = tmp_path / "db_setup.py"
    script.write_text(Path(db_setup.__file__).read_text(encoding="utf-8"))
    write_config(**{**FILLED, "dbHost": "db.example.com"})
    runpy.run_path(str(script), run_name="__main__")
    commands.assert_not_called()
