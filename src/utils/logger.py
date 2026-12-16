"""Console, file and network logs."""

import contextlib
import socket
import threading
from datetime import datetime
from pathlib import Path

from src.data import var
from src.data.var import Color, load_config

cat = ["[ERROR]", "[WARN] ", "[INFO] ", "[LOG]  ", "[SQL]  "]
# Categories shown for each logLevel of config.json ("-" or other: none)
LEVELS = {
    "all": set(cat),
    "info": {cat[0], cat[1], cat[2]},
    "warn": {cat[0], cat[1]},
    "error": {cat[0]},
    "sql": {cat[4]},
}
LOG_PORT = 9999

clients: list[socket.socket] = []


def client_handler(client_socket: socket.socket) -> None:
    """Keep a log client until it disconnects."""
    while True:
        try:
            message = client_socket.recv(1024)
        except OSError:
            break
        if not message:
            break
    client_socket.close()
    clients.remove(client_socket)


def start_server() -> None:
    """Accept the clients of the log server."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("0.0.0.0", LOG_PORT))
    server.listen(5)
    print(f"Server started on port {LOG_PORT}")
    while True:
        client_socket, _ = server.accept()
        clients.append(client_socket)
        threading.Thread(target=client_handler, args=(client_socket,)).start()


def write(category: str, message: object) -> None:
    """Write log message to log file and send to connected clients.

    Args:
        category (str): category of the log message
        message (object): log message
    """
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    log_message = f"{timestamp} - {category} - {message}\n"
    with Path(var.Run.log_file).open("a", encoding="utf-8") as f:
        f.write(log_message)
    for client in clients.copy():
        try:
            client.send(log_message.encode("utf-8"))
        except OSError:
            with contextlib.suppress(ValueError):
                clients.remove(client)


def check_leveling_log(cate: str) -> bool:
    """Check the level of loggings (all, info, warn, error, sql, none).

    Args:
        cate (str): category of the log message

    Returns:
        bool: True if the message must be logged
    """
    return cate in LEVELS.get(str(load_config("logLevel")), set())


def emit(category: str, color: str, message: object) -> None:
    """Print and save a message if its category is enabled."""
    if check_leveling_log(category):
        print(f"{color}{category}{Color.reset} {message}")
        write(category, message)


class Log:
    """Print and save the logs by category."""

    @staticmethod
    def error(message: object) -> None:
        """Print an error message in red."""
        emit(cat[0], Color.red, message)

    @staticmethod
    def warn(message: object) -> None:
        """Print a warning message in orange."""
        emit(cat[1], Color.orange, message)

    @staticmethod
    def info(message: object) -> None:
        """Print an info message in green."""
        emit(cat[2], Color.green, message)

    @staticmethod
    def log(message: object) -> None:
        """Print a log message in white."""
        emit(cat[3], Color.reset, message)

    @staticmethod
    def sql(message: object) -> None:
        """Print a SQL message in blue."""
        emit(cat[4], Color.blue, message)
