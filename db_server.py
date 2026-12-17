"""Local MariaDB server for the bot (Windows, portable, no admin rights).

Usage:
    python db_server.py         Install MariaDB if needed, start it and wait
                                (Ctrl+C to stop)
    python db_server.py --bot   Same, and start the bot once the database is
                                ready

Everything lives in ./.mariadb/ (server, data, generated passwords).
The database settings (dbUser, dbPass, dbHost, dbPort, dbName) are written
to config/config.json.
"""

import argparse
import hashlib
import json
import os
import secrets
import socket
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import NoReturn

VERSION = "12.3.3"
URL = f"https://downloads.mariadb.org/rest-api/mariadb/{VERSION}/mariadb-{VERSION}-winx64.zip"
SHA256 = "4b5706b47148b47c8f36963c8352d1ddee37a1287b4690428f631a74b09b85a0"

HOST = "127.0.0.1"
PORT = 3306
DB_NAME = "thediscordbot"
DB_USER = "bot"

ROOT = Path(__file__).resolve().parent
BASE = ROOT / ".mariadb"
BIN = BASE / f"mariadb-{VERSION}-winx64" / "bin"
DATA_DIR = BASE / "data"
LOG_FILE = BASE / "mariadb.log"
SECRETS_FILE = BASE / "secrets.json"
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


def download() -> None:
    """Download and extract MariaDB if needed."""
    if (BIN / "mariadbd.exe").exists():
        return
    BASE.mkdir(exist_ok=True)
    archive = BASE / f"mariadb-{VERSION}.zip"

    step(f"Downloading MariaDB {VERSION}...")

    def progress(blocks: int, block_size: int, total: int) -> None:
        """Print the download percentage."""
        if total > 0:
            print(
                f"\r     {min(blocks * block_size * 100 // total, 100)}%",
                end="",
                flush=True,
            )

    urllib.request.urlretrieve(URL, archive, progress)
    print()

    sha = hashlib.sha256()
    with archive.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            sha.update(chunk)
    if sha.hexdigest() != SHA256:
        archive.unlink()
        fail("Checksum mismatch, the download is corrupted. Try again.")

    step("Extracting...")
    with zipfile.ZipFile(archive) as z:
        z.extractall(BASE)
    archive.unlink()


def load_secrets() -> dict[str, str]:
    """Load the passwords, create them if needed."""
    if SECRETS_FILE.exists():
        return json.loads(SECRETS_FILE.read_text())
    passwords = {
        "root": secrets.token_urlsafe(24),
        "bot": secrets.token_urlsafe(24),
    }
    BASE.mkdir(exist_ok=True)
    SECRETS_FILE.write_text(json.dumps(passwords, indent=4))
    return passwords


def init_datadir(passwords: dict[str, str]) -> None:
    """Create the data directory on first launch."""
    if DATA_DIR.exists():
        return
    step("Initializing data directory...")
    result = subprocess.run(
        [
            str(BIN / "mariadb-install-db.exe"),
            f"--datadir={DATA_DIR}",
            f"--password={passwords['root']}",
            f"--port={PORT}",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        fail(f"mariadb-install-db failed:\n{result.stdout}\n{result.stderr}")


def port_open() -> bool:
    """Tell whether something listens on the port."""
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((HOST, PORT)) == 0


def start_server() -> subprocess.Popen[bytes]:
    """Start MariaDB and wait until it accepts connections."""
    if port_open():
        fail(
            f"Port {PORT} is already used (another MariaDB/MySQL is running?)."
        )
    step(
        f"Starting MariaDB on {HOST}:{PORT} (logs: "
        f"{LOG_FILE.relative_to(ROOT)})"
    )
    # The server keeps its own handle on the log file
    with LOG_FILE.open("a", encoding="utf-8") as log:
        server = subprocess.Popen(
            [
                str(BIN / "mariadbd.exe"),
                f"--defaults-file={DATA_DIR / 'my.ini'}",
                f"--bind-address={HOST}",
                "--console",
            ],
            stdout=log,
            stderr=log,
        )
    for _ in range(60):
        if server.poll() is not None:
            fail(f"MariaDB stopped during startup, see {LOG_FILE}")
        if port_open():
            return server
        time.sleep(0.5)
    server.terminate()
    fail("MariaDB did not start in 30 seconds.")


def run_sql(sql: str, password: str) -> None:
    """Run SQL statements as root."""
    # Password goes through MYSQL_PWD so it does not appear in the process list
    env = {**os.environ, "MYSQL_PWD": password}
    result = subprocess.run(
        [
            str(BIN / "mariadb.exe"),
            "-uroot",
            f"-h{HOST}",
            f"-P{PORT}",
            "-e",
            sql,
        ],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    if result.returncode != 0:
        fail(f"SQL failed: {result.stderr.strip()}")


def setup_database(passwords: dict[str, str]) -> None:
    """Create the database and the bot user."""
    step(f"Creating database '{DB_NAME}' and user '{DB_USER}'...")
    statements = [f"CREATE DATABASE IF NOT EXISTS `{DB_NAME}`"]
    for host in ("localhost", "127.0.0.1"):
        statements += [
            f"CREATE USER IF NOT EXISTS '{DB_USER}'@'{host}' IDENTIFIED BY "
            f"'{passwords['bot']}'",
            f"ALTER USER '{DB_USER}'@'{host}' IDENTIFIED BY "
            f"'{passwords['bot']}'",
            f"GRANT ALL PRIVILEGES ON `{DB_NAME}`.* TO '{DB_USER}'@'{host}'",
        ]
    run_sql("; ".join(statements) + "; FLUSH PRIVILEGES;", passwords["root"])


def update_config(passwords: dict[str, str]) -> None:
    """Write the database settings to config.json."""
    if CONFIG_FILE.exists():
        config = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    else:
        sys.path.insert(0, str(ROOT))
        # Only on first launch: src.data.var needs the bot dependencies
        from src.data.var import data  # noqa: PLC0415

        config = dict(data)
        CONFIG_FILE.parent.mkdir(exist_ok=True)
    config.update(
        {
            "dbUser": DB_USER,
            "dbPass": passwords["bot"],
            "dbHost": HOST,
            "dbPort": str(PORT),
            "dbName": DB_NAME,
        }
    )
    CONFIG_FILE.write_text(json.dumps(config, indent=4), encoding="utf-8")
    step(f"Database settings written to {CONFIG_FILE.relative_to(ROOT)}")


def stop_server(
    server: subprocess.Popen[bytes], passwords: dict[str, str]
) -> None:
    """Shut MariaDB down cleanly."""
    step("Stopping MariaDB...")
    env = {**os.environ, "MYSQL_PWD": passwords["root"]}
    subprocess.run(
        [
            str(BIN / "mariadb-admin.exe"),
            "-uroot",
            f"-h{HOST}",
            f"-P{PORT}",
            "shutdown",
        ],
        capture_output=True,
        env=env,
        check=False,
    )
    try:
        server.wait(timeout=30)
    except subprocess.TimeoutExpired:
        server.kill()


def parse_args() -> argparse.Namespace:
    """Read the command line options."""
    parser = argparse.ArgumentParser(
        description="Run a local MariaDB server for the bot"
    )
    parser.add_argument(
        "--bot",
        action="store_true",
        help="also start the bot once the database is ready",
    )
    return parser.parse_args()


def serve(
    server: subprocess.Popen[bytes], passwords: dict[str, str], with_bot: bool
) -> int:
    """Prepare the database, then wait for the server or the bot.

    Returns:
        int: exit code of the bot (0 without the bot or on Ctrl+C)
    """
    bot = None
    code = 0
    try:
        setup_database(passwords)
        update_config(passwords)
        step("Ready. Press Ctrl+C to stop.")
        if with_bot:
            bot = subprocess.Popen([sys.executable, "main.py"], cwd=ROOT)
            code = bot.wait()
        else:
            server.wait()
    except KeyboardInterrupt:
        pass
    finally:
        if bot and bot.poll() is None:
            bot.terminate()
        stop_server(server, passwords)
    return code


def main() -> None:
    """Run the database server (and the bot with --bot)."""
    args = parse_args()
    if os.name != "nt":
        fail(
            "This script only supports Windows. On Linux, install "
            "mariadb-server with your package manager."
        )
    download()
    passwords = load_secrets()
    init_datadir(passwords)
    # Same exit code as the bot: start.bat passes it on
    sys.exit(serve(start_server(), passwords, with_bot=args.bot))


if __name__ == "__main__":
    main()
