"""Test environment: temporary config, temporary database, no network.

The real config/config.json and the real database are never used. The
paths of src.data.var are redirected to a temporary folder before any
other module of the bot is imported, and the database is either:
- a private MariaDB server started in that folder (default), or
- the server described by the TEST_DB_* variables (GitHub Actions).
"""

import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import mysql.connector
import pytest

from src.data import var

ROOT = Path(__file__).resolve().parent.parent
DB_NAME = "thediscordbot_test"
START_TIMEOUT = 60

_state: dict[str, object] = {}


def free_port() -> int:
    """Find a free TCP port."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def find_program(name: str) -> str:
    """Find a MariaDB program, sbin is not always in the PATH."""
    path = shutil.which(name, path=f"{os.environ['PATH']}:/usr/sbin")
    if path is None:
        msg = (
            f"{name} not found: install mariadb-server, or set TEST_DB_HOST, "
            "TEST_DB_PORT, TEST_DB_USER and TEST_DB_PASS"
        )
        raise pytest.UsageError(msg)
    return path


def start_mariadb(folder: Path) -> dict[str, str]:
    """Start a private MariaDB server, return its db* settings."""
    data, port = folder / "data", free_port()
    # MariaDB cleans its temporary folder at startup: in a shared /tmp, two
    # test runs at the same time would delete the files of each other
    (folder / "tmp").mkdir()
    env = {**os.environ, "TMPDIR": str(folder / "tmp")}
    install = subprocess.run(
        [
            find_program("mariadb-install-db"),
            "--no-defaults",
            f"--datadir={data}",
            "--auth-root-authentication-method=normal",
            "--skip-test-db",
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if install.returncode != 0:
        msg = f"mariadb-install-db failed:\n{install.stdout}{install.stderr}"
        raise pytest.UsageError(msg)
    with (folder / "mariadb.log").open("w", encoding="utf-8") as log:
        _state["server"] = subprocess.Popen(
            [
                find_program("mariadbd"),
                "--no-defaults",
                f"--datadir={data}",
                f"--socket={folder / 'db.sock'}",
                f"--port={port}",
                "--bind-address=127.0.0.1",
                # Nothing to keep: do not wait for the disk
                "--innodb-flush-log-at-trx-commit=0",
            ],
            env=env,
            stdout=log,
            stderr=log,
        )
    return {
        "dbUser": "root",
        "dbPass": "",
        "dbHost": "127.0.0.1",
        "dbPort": str(port),
    }


def create_database(settings: dict[str, str]) -> None:
    """Wait for the server, then create an empty test database."""
    deadline = time.monotonic() + START_TIMEOUT
    while True:
        try:
            conn = mysql.connector.connect(
                user=settings["dbUser"],
                password=settings["dbPass"],
                host=settings["dbHost"],
                port=int(settings["dbPort"]),
            )
            break
        except mysql.connector.Error:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.2)
    cur = conn.cursor()
    cur.execute(f"DROP DATABASE IF EXISTS {DB_NAME}")
    cur.execute(f"CREATE DATABASE {DB_NAME}")
    conn.close()


def pytest_configure() -> None:
    """Prepare the config and the database before the tests are imported."""
    folder = Path(tempfile.mkdtemp(prefix="discordbot-tests-"))
    _state["folder"] = folder
    for paths in (var.folders, var.files):
        for key, path in paths.items():
            paths[key] = str(ROOT / path) + ("/" if path[-1] == "/" else "")
    for name in ("config", "logs"):
        (folder / name).mkdir()
        var.folders[name] = f"{folder / name}/"
    var.files["config"] = str(folder / "config" / "config.json")
    var.files["emojis"] = str(folder / "config" / "emojis.json")
    var.Run.log_file = str(folder / "logs" / "session.log")

    if "TEST_DB_HOST" in os.environ:
        settings = {
            "dbUser": os.environ.get("TEST_DB_USER", "root"),
            "dbPass": os.environ.get("TEST_DB_PASS", ""),
            "dbHost": os.environ["TEST_DB_HOST"],
            "dbPort": os.environ.get("TEST_DB_PORT", "3306"),
        }
    else:
        settings = start_mariadb(folder)
    create_database(settings)
    config = {
        "token": "test-token",
        "prefix": "!",
        "ownerId": "42",
        **settings,
        "dbName": DB_NAME,
        "logLevel": "all",
        "logHost": "127.0.0.1",
        "logPort": str(free_port()),
    }
    Path(var.files["config"]).write_text(json.dumps(config), encoding="utf-8")
    Path(var.files["emojis"]).write_text(
        json.dumps(var.EMOJIS_ID), encoding="utf-8"
    )


def pytest_unconfigure() -> None:
    """Stop the private server and delete the temporary folder."""
    server = _state.pop("server", None)
    if isinstance(server, subprocess.Popen):
        server.terminate()
        server.wait(timeout=30)
    folder = _state.pop("folder", None)
    if isinstance(folder, Path):
        shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture(scope="session", autouse=True)
def _schema() -> Iterator[None]:
    """Create the tables with the real migration scripts."""
    from src.utils.saver import Saver  # noqa: PLC0415

    saver = Saver()
    yield
    saver.close()


@pytest.fixture(autouse=True)
def _clean_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Start each test with empty tables, caches and logs."""
    from src.utils import cache  # noqa: PLC0415
    from src.utils.saver import run  # noqa: PLC0415

    for (table,) in run("SHOW TABLES")[0]:
        if table != "schema_version":
            run(f"DELETE FROM {table}")
    cache.clear_all()
    monkeypatch.setattr(var.Run, "log_file", str(tmp_path / "bot.log"))


@pytest.fixture
def logs() -> Callable[[], str]:
    """Read what the bot logged during the test."""

    def read() -> str:
        path = Path(var.Run.log_file)
        return path.read_text(encoding="utf-8") if path.exists() else ""

    return read


@pytest.fixture
def config_file() -> Iterator[Path]:
    """Path of the test config.json, restored after the test."""
    path = Path(var.files["config"])
    content = path.read_text(encoding="utf-8")
    yield path
    path.write_text(content, encoding="utf-8")
