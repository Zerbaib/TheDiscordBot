"""Console, file and network logs.

Live log server: a TCP client connects to the bot, sends one line
"AUTH <password>" and receives "OK", the lines already written by this
run, then every new line as UTF-8 text. A wrong password gets "DENIED".

Without "logPassword" in config.json the server only listens on
127.0.0.1 and accepts every client of this machine, without the AUTH
line. With a password it listens on every interface (0.0.0.0) so the
log viewer can follow the bot from another machine.
"""

import contextlib
import hmac
import io
import queue
import socket
import sys
import threading
import time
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
LOCAL_HOST = "127.0.0.1"
REMOTE_HOST = "0.0.0.0"  # noqa: S104 - only with a password
DEFAULT_PORT = 9999
DISABLED = "-"  # value of logPassword in the config template
AUTH_TIMEOUT = 10  # seconds to send the AUTH line
AUTH_FAIL_DELAY = 2  # slows down password guessing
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


def log_password() -> str | None:
    """Password of the live log server, None when not set."""
    password = load_config("logPassword")
    return password if password and password != DISABLED else None


def log_port() -> int:
    """Port of the live log server (logPort, 9999 by default)."""
    port = load_config("logPort")
    return int(port) if port and port.isdigit() else DEFAULT_PORT


def read_line(client_socket: socket.socket) -> str:
    """Read the first line sent by a client (at most 1 KB)."""
    data = b""
    while b"\n" not in data and len(data) < 1024:  # noqa: PLR2004
        chunk = client_socket.recv(1024)
        if not chunk:
            break
        data += chunk
    return data.split(b"\n", 1)[0].decode("utf-8", "replace").strip()


def authenticate(client_socket: socket.socket, password: str) -> bool:
    """Check the AUTH line of a remote client."""
    client_socket.settimeout(AUTH_TIMEOUT)
    try:
        line = read_line(client_socket)
    except OSError:
        return False
    finally:
        client_socket.settimeout(None)
    given = line.removeprefix("AUTH ").encode()
    if line.startswith("AUTH ") and hmac.compare_digest(
        given, password.encode()
    ):
        return True
    time.sleep(AUTH_FAIL_DELAY)
    with contextlib.suppress(OSError):
        client_socket.sendall(b"DENIED\n")
    return False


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


def register(client_socket: socket.socket, history: bool) -> None:
    """Queue OK and the history of this run, then follow the new lines."""
    pending: queue.Queue[bytes | None] = queue.Queue()
    with lock:
        if history:
            pending.put(b"OK\n")
            path = Path(var.Run.log_file)
            if path.exists():
                pending.put(path.read_bytes())
        clients[client_socket] = pending
    threading.Thread(
        target=sender, args=(client_socket, pending), daemon=True
    ).start()


def client_handler(client_socket: socket.socket, password: str | None) -> None:
    """Check a client, then keep it until it disconnects."""
    if password is not None and not authenticate(client_socket, password):
        client_socket.close()
        return
    register(client_socket, history=password is not None)
    try:
        while True:
            message = client_socket.recv(1024)
            if not message:
                break
            # local clients may still send AUTH: answer like a server
            # with a password (the lines are already streaming)
            if password is None and message.startswith(b"AUTH "):
                with lock:
                    pending = clients.get(client_socket)
                    if pending is not None:
                        pending.put(b"OK\n")
    except OSError:
        pass
    drop(client_socket)


def accept_clients(server: socket.socket, password: str | None) -> None:
    """Accept the clients of the log server, forever."""
    while True:
        client_socket, _ = server.accept()
        threading.Thread(
            target=client_handler,
            args=(client_socket, password),
            daemon=True,
        ).start()


def start_server() -> None:
    """Start the live log server in the background."""
    password = log_password()
    host = REMOTE_HOST if password else LOCAL_HOST
    port = log_port()
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        server.bind((host, port))
    except OSError as e:
        server.close()
        Log.warn(f"Live log server not started on port {port}: {e}")
        return
    server.listen(5)
    threading.Thread(
        target=accept_clients, args=(server, password), daemon=True
    ).start()
    mode = "password required" if password else "this machine only"
    Log.info(f"Live log server on {host}:{port} ({mode})")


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
