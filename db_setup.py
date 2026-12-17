"""Set up MariaDB for the bot on Linux (called by start.sh).

Usage:
    python db_setup.py

Every run makes sure the MariaDB service is running. The first time (as long
as the db* keys of config/config.json are not filled), it also:
    1. installs mariadb-server with apt if MariaDB is missing
    2. creates the database and the bot user with a generated password
    3. writes dbUser, dbPass, dbHost, dbPort and dbName to config.json

Root rights come from running as root, or from sudo.
"""

import json
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, NoReturn

HOST = "127.0.0.1"
PORT = 3306
DB_NAME = "thediscordbot"
DB_USER = "bot"
DB_KEYS = ("dbUser", "dbPass", "dbHost", "dbPort", "dbName")

ROOT = Path(__file__).resolve().parent
CONFIG_FILE = ROOT / "config" / "config.json"

# ANSI colors only in a terminal: elsewhere they show up as raw codes
COLORED = sys.stdout.isatty()


def step(message: str) -> None:
    """Print a progress message."""
    tag = "\033[34m[DB]\033[0m" if COLORED else "[DB]"
    print(f"{tag} {message}", flush=True)


def fail(message: str) -> NoReturn:
    """Print an error message and exit."""
    text = f"[DB] {message}"
    print(f"\033[31m{text}\033[0m" if COLORED else text, flush=True)
    sys.exit(1)


def as_root(command: list[str]) -> list[str]:
    """Prefix a command with sudo when not running as root."""
    if os.geteuid() == 0:
        return command
    if shutil.which("sudo") is None:
        fail("Root rights needed: run start.sh as root or install sudo")
    return ["sudo", *command]


def run(command: list[str], what: str) -> None:
    """Run a command as root, exit if it fails."""
    if subprocess.run(as_root(command), check=False).returncode != 0:
        fail(f"{what} failed")


def load_config() -> dict[str, Any]:
    """Read config.json, or the template when it does not exist yet."""
    if CONFIG_FILE.exists():
        config: dict[str, Any] = json.loads(
            CONFIG_FILE.read_text(encoding="utf-8")
        )
        return config
    sys.path.insert(0, str(ROOT))
    # Only on first launch: src.data.var needs the bot dependencies
    from src.data.var import data  # noqa: PLC0415

    return dict(data)


def db_configured(config: dict[str, Any]) -> bool:
    """Tell if the db* keys are filled (not missing, not the template)."""
    sys.path.insert(0, str(ROOT))
    from src.data.var import data  # noqa: PLC0415

    return all(
        key in config and config[key] not in {"", data[key]} for key in DB_KEYS
    )


def template_host() -> str:
    """Return the dbHost value of the config template."""
    sys.path.insert(0, str(ROOT))
    from src.data.var import data  # noqa: PLC0415

    return data["dbHost"]


def client() -> str | None:
    """Return the MariaDB client command, None if MariaDB is missing."""
    for name in ("mariadb", "mysql"):
        if shutil.which(name):
            return name
    return None


def install() -> str:
    """Install mariadb-server with apt if needed, return the client."""
    found = client()
    if found:
        return found
    if shutil.which("apt-get") is None:
        fail(
            "MariaDB is not installed and apt-get is not available: "
            "install mariadb-server, then restart"
        )
    step("Installing mariadb-server (apt)...")
    env = {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}
    for command in (
        ["apt-get", "update", "-q"],
        ["apt-get", "install", "-y", "-q", "mariadb-server"],
    ):
        result = subprocess.run(as_root(command), env=env, check=False)
        if result.returncode != 0:
            fail("Installing mariadb-server failed")
    return client() or fail("MariaDB client not found after install")


def start_service() -> None:
    """Start the mariadb service if it is not running."""
    if shutil.which("systemctl") and Path("/run/systemd/system").exists():
        active = subprocess.run(
            ["systemctl", "is-active", "--quiet", "mariadb"], check=False
        )
        if active.returncode != 0:
            step("Starting the mariadb service")
            run(
                ["systemctl", "enable", "--now", "mariadb"],
                "Starting MariaDB",
            )
    elif shutil.which("service"):
        status = subprocess.run(
            as_root(["service", "mariadb", "status"]),
            capture_output=True,
            check=False,
        )
        if status.returncode != 0:
            step("Starting the mariadb service")
            run(["service", "mariadb", "start"], "Starting MariaDB")


def setup_database(mariadb: str, password: str) -> None:
    """Create the database and the bot user as the MariaDB root user."""
    step(f"Creating database '{DB_NAME}' and user '{DB_USER}'...")
    statements = [f"CREATE DATABASE IF NOT EXISTS `{DB_NAME}`"]
    for host in ("localhost", "127.0.0.1"):
        statements += [
            f"CREATE USER IF NOT EXISTS '{DB_USER}'@'{host}' "
            f"IDENTIFIED BY '{password}'",
            f"ALTER USER '{DB_USER}'@'{host}' IDENTIFIED BY '{password}'",
            f"GRANT ALL PRIVILEGES ON `{DB_NAME}`.* TO '{DB_USER}'@'{host}'",
        ]
    sql = "; ".join(statements) + "; FLUSH PRIVILEGES;"
    # Root logs in through the unix socket (default on Debian / Ubuntu):
    # the SQL goes through stdin so the password is not in the process list
    result = subprocess.run(
        as_root([mariadb, "-uroot"]),
        input=sql,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        fail(
            f"SQL failed: {result.stderr.strip()}\n"
            "     Create the database and its user yourself, then fill the "
            "db* keys of config/config.json"
        )


def write_config(config: dict[str, Any], password: str) -> None:
    """Write the database settings to config.json."""
    config.update(
        {
            "dbUser": DB_USER,
            "dbPass": password,
            "dbHost": HOST,
            "dbPort": str(PORT),
            "dbName": DB_NAME,
        }
    )
    CONFIG_FILE.parent.mkdir(exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(config, indent=4), encoding="utf-8")
    step(f"Database settings written to {CONFIG_FILE.relative_to(ROOT)}")


def main() -> None:
    """Start MariaDB, and set it up on first launch."""
    config = load_config()
    local = config.get("dbHost") in {"localhost", "127.0.0.1"}
    if db_configured(config):
        if local and client():
            start_service()
        return
    if not local and config.get("dbHost") not in {None, "", template_host()}:
        # A remote server was set by hand: nothing to install here
        return
    mariadb = install()
    start_service()
    # Letters, digits, - and _ only: safe inside the SQL quotes
    password = secrets.token_urlsafe(24)
    setup_database(mariadb, password)
    write_config(config, password)


if __name__ == "__main__":
    main()
