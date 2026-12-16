"""Database access."""

import json
import sys
from pathlib import Path
from typing import Any

import mysql.connector
from mysql.connector.abstracts import (
    MySQLConnectionAbstract,
    MySQLCursorAbstract,
)
from mysql.connector.pooling import PooledMySQLConnection
from tabulate import tabulate

from src.data.var import files
from src.utils.hints import Row
from src.utils.logger import Log

Connection = MySQLConnectionAbstract | PooledMySQLConnection

DB_INSTRUCTIONS = Path(files["instructions"]).read_text(encoding="utf-8")
with Path(files["config"]).open(encoding="utf-8") as config_file:
    config = json.load(config_file)
DB_USER = config["dbUser"]
DB_PASS = config["dbPass"]
DB_HOST = config["dbHost"]
DB_PORT = int(config["dbPort"])
DB_NAME = config["dbName"]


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
        sys.exit()
    return conn.cursor(), conn


def create_db() -> tuple[MySQLCursorAbstract, Connection]:
    """Create the tables from structure.sql."""
    cur, conn = connect_db()
    try:
        for statement in DB_INSTRUCTIONS.split(";"):
            if statement.strip():
                cur.execute(statement)
        conn.commit()
    except mysql.connector.Error as e:
        Log.error("Failed to create database")
        Log.error(e)
        sys.exit()
    return cur, conn


def where(presision: list[str]) -> str:
    """Build the WHERE clause of a list of conditions."""
    return " WHERE " + " AND ".join(presision) if presision else ""


def run(query: str, params: Row | None = None) -> tuple[list[Any], int | None]:
    """Run and commit a query.

    Returns:
        tuple: (rows, id of the inserted row)
    """
    cur, conn = connect_db()
    try:
        cur.execute(query, params or ())
        # description is set only for the queries that return rows
        rows = cur.fetchall() if cur.description is not None else []
        conn.commit()
        last_id = cur.lastrowid
    finally:
        conn.close()
    Log.sql(f"{query} {params}" if params else query)
    return rows, last_id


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
            sys.exit()
        Log.info("Database initialized")
        return table_data

    @staticmethod
    def fetch(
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
            return run(query)[0]
        except mysql.connector.Error as e:
            Log.error("Failed to fetch data")
            Log.error(e)
            return []

    @staticmethod
    def save(data_table: str, data: dict[str, Any]) -> None:
        """Save data to the database.

        Args:
            data_table (str): The table to save data to
            data (dict): The data to save
        """
        columns = ", ".join(data)
        values = ", ".join(str(value) for value in data.values())
        try:
            run(f"INSERT INTO {data_table} ({columns}) VALUES ({values})")
        except mysql.connector.Error as e:
            Log.error("Failed to save data")
            Log.error(e)

    @staticmethod
    def update(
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
            run(f"UPDATE {data_table} SET {changes}{where(presision)}")
        except mysql.connector.Error as e:
            Log.error("Failed to update data")
            Log.error(e)

    @staticmethod
    def query(query: str, params: Row | None = None) -> list[Row]:
        """Execute a query.

        Args:
            query (str): The query, with %s placeholders for params
            params (tuple): The values bound to the placeholders

        Returns:
            list: The rows, empty without result or on failure
        """
        try:
            return run(query, params)[0]
        except mysql.connector.Error as e:
            Log.error("Failed to execute query")
            Log.error(e)
            return []

    @staticmethod
    def execute(query: str, params: Row | None = None) -> int | None:
        """Execute a write query (INSERT/UPDATE/DELETE).

        Args:
            query (str): The query, with %s placeholders for params
            params (tuple): The values bound to the placeholders

        Returns:
            int: The id of the inserted row, None on failure
        """
        try:
            return run(query, params)[1]
        except mysql.connector.Error as e:
            Log.error("Failed to execute query")
            Log.error(e)
            return None

    def close(self) -> None:
        """Close the connection."""
        self.conn.close()


def sql_cur_fetchall(query: str) -> list[Row]:
    """Run a query and return every row."""
    return run(query)[0]
