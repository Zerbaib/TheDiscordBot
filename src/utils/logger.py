"""Console, file and network logs.

Live log server: a TCP client connects to the bot and receives the lines
already written by this run, then every new line, as UTF-8 text. It
listens on logHost:logPort of config.json (0.0.0.0:9999 by default, so
the log viewer can follow the bot from another machine; "127.0.0.1"
keeps it on this machine).
"""

import contextlib
import io
import queue
import socket
import sys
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
DEFAULT_HOST = "0.0.0.0"  # noqa: S104 - every interface, on purpose
DEFAULT_PORT = 9999
MAX_PENDING = 5000  # lines waiting for a slow client before it is dropped


def utf8_console() -> None:
    """Write the console output in UTF-8.

    Without a real terminal (VS Code Code Runner, redirection to a file),
    Python on Windows uses cp1252, which cannot encode the emojis of the
    logs and makes every print fail.
    """
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")


utf8_console()
# ANSI colors only in a terminal: elsewhere they show up as raw codes
COLORED = sys.stdout.isatty()

# Lines waiting to be sent to each client. A sender thread per client
# empties its queue, so a slow or stuck client never blocks the bot
clients: dict[socket.socket, "queue.Queue[bytes | None]"] = {}
# Held while a line is written and queued, and while a new client gets
# the history: no line is lost or sent twice
lock = threading.RLock()


def log_host() -> str:
    """Address of the live log server (logHost, 0.0.0.0 by default)."""
    host = load_config("logHost")
    return host if host and host != "-" else DEFAULT_HOST


def log_port() -> int:
    """Port of the live log server (logPort, 9999 by default)."""
    port = load_config("logPort")
    return int(port) if port and port.isdigit() else DEFAULT_PORT


def sender(
    client_socket: socket.socket, pending: "queue.Queue[bytes | None]"
) -> None:
    """Send the queued lines to one client until it is dropped."""
    while (data := pending.get()) is not None:
        try:
            client_socket.sendall(data)
        except OSError:
            break
    drop(client_socket)


def drop(client_socket: socket.socket) -> None:
    """Forget a client and close its connection."""
    with lock:
        pending = clients.pop(client_socket, None)
    if pending is not None:
        pending.put(None)
    with contextlib.suppress(OSError):
        client_socket.shutdown(socket.SHUT_RDWR)
    client_socket.close()


def register(client_socket: socket.socket) -> None:
    """Queue the history of this run, then follow the new lines."""
    pending: queue.Queue[bytes | None] = queue.Queue()
    with lock:
        path = Path(var.Run.log_file)
        if path.exists():
            pending.put(path.read_bytes())
        clients[client_socket] = pending
    threading.Thread(
        target=sender, args=(client_socket, pending), daemon=True
    ).start()


def client_handler(client_socket: socket.socket) -> None:
    """Keep a log client until it disconnects."""
    register(client_socket)
    try:
        while client_socket.recv(1024):
            pass
    except OSError:
        pass
    drop(client_socket)


def accept_clients(server: socket.socket) -> None:
    """Accept the clients of the log server, forever."""
    while True:
        client_socket, _ = server.accept()
        threading.Thread(
            target=client_handler, args=(client_socket,), daemon=True
        ).start()


def start_server() -> None:
    """Start the live log server in the background."""
    host, port = log_host(), log_port()
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        server.bind((host, port))
    except OSError as e:
        server.close()
        Log.warn(f"Live log server not started on {host}:{port}: {e}")
        return
    server.listen(5)
    threading.Thread(
        target=accept_clients, args=(server,), daemon=True
    ).start()
    Log.info(f"Live log server on {host}:{port}")


def write(category: str, message: object) -> None:
    """Write log message to log file and send to connected clients.

    Args:
        category (str): category of the log message
        message (object): log message
    """
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    log_message = f"{timestamp} - {category} - {message}\n"
    with lock:
        with Path(var.Run.log_file).open("a", encoding="utf-8") as f:
            f.write(log_message)
        data = log_message.encode("utf-8")
        for client, pending in list(clients.items()):
            if pending.qsize() > MAX_PENDING:
                threading.Thread(target=drop, args=(client,)).start()
            else:
                pending.put(data)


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
    if not check_leveling_log(category):
        return
    shown = f"{color}{category}{Color.reset}" if COLORED else category
    print(f"{shown} {message}", flush=True)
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
