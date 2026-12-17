"""Database access.

The cogs call the async methods of Saver: each query runs in one of the
POOL_SIZE threads of the database executor, with a connection taken from a
pool, so a slow query never blocks the event loop of the bot. The executor
has as many threads as the pool has connections: a query waits for a free
thread instead of failing on an exhausted pool.

The sync run() is for the startup only, before the event loop runs.
"""

import asyncio
import functools
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import mysql.connector
from mysql.connector.abstracts import (
    MySQLConnectionAbstract,
    MySQLCursorAbstract,
)
from mysql.connector.pooling import MySQLConnectionPool, PooledMySQLConnection
from tabulate import tabulate

from src.data.var import files
from src.utils import cache
from src.utils.hints import Row
from src.utils.logger import Log
from src.utils.migrations import MigrationError, migrate

Connection = MySQLConnectionAbstract | PooledMySQLConnection

with Path(files["config"]).open(encoding="utf-8") as config_file:
    config = json.load(config_file)
DB_USER = config["dbUser"]
DB_PASS = config["dbPass"]
DB_HOST = config["dbHost"]
DB_PORT = int(config["dbPort"])
DB_NAME = config["dbName"]

# Connections kept open, and threads running the queries
POOL_SIZE = 5

_executor = ThreadPoolExecutor(POOL_SIZE, thread_name_prefix="db")


@functools.cache
def get_pool() -> MySQLConnectionPool:
    """Create the connection pool on the first query."""
    return MySQLConnectionPool(
        pool_name="bot",
        pool_size=POOL_SIZE,
        user=DB_USER,
        password=DB_PASS,
        host=DB_HOST,
        port=DB_PORT,
        database=DB_NAME,
    )


def display_table(tables: list[dict[str, Any]]) -> None:
    """Print the tables and their columns."""
    table_data = [[table["table"], *table["columns"]] for table in tables]
    # One column per table: transpose the rows
    transposed_data = list(zip(*table_data, strict=False))
    headers = [
        *[f"Table {i + 1}" for i in range(len(transposed_data[0]))],
        "Table",
    ]
    print(tabulate(transposed_data, headers=headers, tablefmt="grid"))


def connect_db() -> tuple[MySQLCursorAbstract, Connection]:
    """Open a connection to the database."""
    try:
        conn = mysql.connector.connect(
            user=DB_USER,
            password=DB_PASS,
            host=DB_HOST,
            port=DB_PORT,
            database=DB_NAME,
        )
    except mysql.connector.Error as e:
        Log.error("Failed to connect to database")
        Log.error(e)
        sys.exit(1)
    return conn.cursor(), conn


def create_db() -> tuple[MySQLCursorAbstract, Connection]:
    """Bring the tables up to date with the migration scripts."""
    cur, conn = connect_db()
    try:
        migrate(cur, conn.commit)
    except (mysql.connector.Error, MigrationError) as e:
        Log.error("Failed to migrate database")
        Log.error(e)
        sys.exit(1)
    return cur, conn


def where(presision: list[str]) -> str:
    """Build the WHERE clause of a list of conditions."""
    return " WHERE " + " AND ".join(presision) if presision else ""


def run(query: str, params: Row | None = None) -> tuple[list[Any], int | None]:
    """Run and commit a query, blocking until it is done.

    Returns:
        tuple: (rows, id of the inserted row)
    """
    # Pool connections check they are alive and reconnect if needed
    conn = get_pool().get_connection()
    try:
        cur = conn.cursor()
        cur.execute(query, params or ())
        # description is set only for the queries that return rows
        rows: list[Any] = cur.fetchall() if cur.description is not None else []
        conn.commit()
        last_id = cur.lastrowid
        cur.close()
    finally:
        # Gives the connection back to the pool
        conn.close()
    Log.sql(f"{query} {params}" if params else query)
    return rows, last_id


async def run_async(
    query: str, params: Row | None = None
) -> tuple[list[Any], int | None]:
    """Run and commit a query in the database threads.

    The caches of the tables a write names are emptied once it is done,
    even if it failed (it may have changed some rows).
    """
    loop = asyncio.get_running_loop()
    try:
        return await loop.run_in_executor(
            _executor, functools.partial(run, query, params)
        )
    finally:
        cache.invalidate(query)


class Saver:
    """Helpers to read and write the database."""

    def __init__(self) -> None:
        """Create the tables and print them."""
        self.cursor, self.conn = create_db()
        tables = self.init_db()
        if tables:
            display_table(tables)
        else:
            print("| Aucune donnée trouvée |")

    def init_db(self) -> list[dict[str, Any]]:
        """List the tables and their columns."""
        try:
            tables = [row[0] for row in run("SHOW TABLES")[0]]
            table_data = [
                {
                    "table": table,
                    "columns": [c[0] for c in run(f"DESCRIBE {table}")[0]],
                }
                for table in tables
            ]
        except mysql.connector.Error as e:
            Log.error("Failed to initialize the database")
            Log.error(e)
            sys.exit(1)
        Log.info("Database initialized")
        return table_data

    @staticmethod
    async def fetch(
        data_table: str,
        presision: list[str],
        data_fetch: str | list[str] = "*",
    ) -> list[Row]:
        """Fetch data from the database.

        Args:
            data_table (str): The table to fetch data from
            presision (list): The conditions to fetch data
            data_fetch (str | list[str]): The columns to fetch

        Returns:
            list: The fetched rows, empty on failure
        """
        if isinstance(data_fetch, list):
            data_fetch = ", ".join(data_fetch)
        query = f"SELECT {data_fetch} FROM {data_table}{where(presision)}"
        try:
            return (await run_async(query))[0]
        except mysql.connector.Error as e:
            Log.error("Failed to fetch data")
            Log.error(e)
            return []

    @staticmethod
    async def save(data_table: str, data: dict[str, Any]) -> None:
        """Save data to the database.

        Args:
            data_table (str): The table to save data to
            data (dict): The data to save
        """
        columns = ", ".join(data)
        values = ", ".join(str(value) for value in data.values())
        try:
            await run_async(
                f"INSERT INTO {data_table} ({columns}) VALUES ({values})"
            )
        except mysql.connector.Error as e:
            Log.error("Failed to save data")
            Log.error(e)

    @staticmethod
    async def update(
        data_table: str, presision: list[str], data: dict[str, Any]
    ) -> None:
        """Update data in the database.

        Args:
            data_table (str): The table to update data in
            presision (list): The conditions to update data
            data (dict): The data to update
        """
        changes = ", ".join(
            f"{key} = '{value}'"
            if isinstance(value, str)
            else f"{key} = {value}"
            for key, value in data.items()
        )
        try:
            await run_async(
                f"UPDATE {data_table} SET {changes}{where(presision)}"
            )
        except mysql.connector.Error as e:
            Log.error("Failed to update data")
            Log.error(e)

    @staticmethod
    async def query(query: str, params: Row | None = None) -> list[Row]:
        """Execute a query.

        Args:
            query (str): The query, with %s placeholders for params
            params (tuple): The values bound to the placeholders

        Returns:
            list: The rows, empty without result or on failure
        """
        try:
            return (await run_async(query, params))[0]
        except mysql.connector.Error as e:
            Log.error("Failed to execute query")
            Log.error(e)
            return []

    @staticmethod
    async def execute(query: str, params: Row | None = None) -> int | None:
        """Execute a write query (INSERT/UPDATE/DELETE).

        Args:
            query (str): The query, with %s placeholders for params
            params (tuple): The values bound to the placeholders

        Returns:
            int: The id of the inserted row, None on failure
        """
        try:
            return (await run_async(query, params))[1]
        except mysql.connector.Error as e:
            Log.error("Failed to execute query")
            Log.error(e)
            return None

    def close(self) -> None:
        """Close the connection."""
        self.conn.close()
