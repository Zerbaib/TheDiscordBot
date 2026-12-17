"""Versioned database schema.

Each change of the schema is a numbered script in src/data/migrations/
(001_init.sql, 002_add_lang.sql...). The database stores the number of the
last script it ran in the schema_version table. At startup, migrate() runs
only the scripts above that number, in order, and saves the new number
after each one.

Rules for a new script:
- Never edit a script that is already merged: add a new one.
- Name it NNN_short_description.sql, with the next free number.
- Statements are split on ";": no ";" inside a string or a comment.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mysql.connector.abstracts import MySQLCursorAbstract

from src.data.var import folders
from src.utils.logger import Log

MIGRATIONS_DIR = Path(folders["migrations"])
FILE_PATTERN = re.compile(r"^(\d+)_\w+\.sql$")

CREATE_VERSION_TABLE = """
CREATE TABLE IF NOT EXISTS schema_version (
    id TINYINT PRIMARY KEY DEFAULT 1,
    version INT NOT NULL,
    CHECK (id = 1)
)
"""


class MigrationError(Exception):
    """The migration scripts or the database version are not consistent."""


@dataclass(frozen=True)
class Migration:
    """One numbered script of src/data/migrations/."""

    version: int
    path: Path

    def statements(self) -> list[str]:
        """Split the script into its non-empty SQL statements."""
        sql = self.path.read_text(encoding="utf-8")
        return [s.strip() for s in sql.split(";") if s.strip()]


def list_migrations(directory: Path = MIGRATIONS_DIR) -> list[Migration]:
    """List the scripts, sorted by number.

    Raises:
        MigrationError: A file has a wrong name or a number is used twice.
    """
    migrations: dict[int, Migration] = {}
    for path in directory.glob("*.sql"):
        match = FILE_PATTERN.match(path.name)
        if match is None:
            msg = (
                f"Invalid migration name {path.name!r}, expected NNN_name.sql"
            )
            raise MigrationError(msg)
        version = int(match.group(1))
        if version in migrations:
            msg = (
                f"Migration {version} used twice: "
                f"{migrations[version].path.name} and {path.name}"
            )
            raise MigrationError(msg)
        migrations[version] = Migration(version, path)
    return [migrations[v] for v in sorted(migrations)]


def current_version(cur: MySQLCursorAbstract) -> int:
    """Read the version of the database, 0 if no script ran yet."""
    cur.execute(CREATE_VERSION_TABLE)
    cur.execute("SELECT version FROM schema_version WHERE id = 1")
    # Rows are tuples with the default cursor
    rows: list[Any] = cur.fetchall()
    return int(rows[0][0]) if rows else 0


def set_version(cur: MySQLCursorAbstract, version: int) -> None:
    """Save the version of the database."""
    cur.execute(
        "INSERT INTO schema_version (id, version) VALUES (1, %s) "
        "ON DUPLICATE KEY UPDATE version = VALUES(version)",
        (version,),
    )


def migrate(cur: MySQLCursorAbstract, commit: Callable[[], None]) -> int:
    """Run the scripts newer than the database version.

    Args:
        cur: Cursor on the bot database
        commit: Commit function of the connection of cur

    Returns:
        int: The version of the database after the run

    Raises:
        MigrationError: The database is newer than the scripts of the bot.
    """
    migrations = list_migrations()
    latest = migrations[-1].version if migrations else 0
    version = current_version(cur)
    commit()
    if version > latest:
        msg = (
            f"The database is at version {version} but the bot only knows "
            f"up to {latest}: update the bot"
        )
        raise MigrationError(msg)
    pending = [m for m in migrations if m.version > version]
    if not pending:
        Log.info(f"Database schema up to date (version {version})")
        return version
    for migration in pending:
        Log.info(f"Applying migration {migration.path.name}")
        for statement in migration.statements():
            cur.execute(statement)
        # MariaDB commits each DDL statement on its own: saving the version
        # right after each script keeps it in step with the schema
        set_version(cur, migration.version)
        commit()
    Log.info(f"Database schema migrated from version {version} to {latest}")
    return latest
