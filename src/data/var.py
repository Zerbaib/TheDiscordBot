"""Paths, settings and constants of the bot."""

import json
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

folders = {
    "config": "./config/",
    "cogs": "./src/modules/",
    "logs": "./logs/",
    "data": "./src/data/",
    "migrations": "./src/data/migrations/",
    "assets": "./assets/",
    "img": "./assets/img/",
    "lang": "./src/lang/",
}
files = {
    "config": f"{folders['config']}config.json",
    "emojis": f"{folders['config']}emojis.json",
    "police": f"{folders['assets']}arialbd.ttf",
    "wallpaper": f"{folders['img']}wallpaper.png",
    "join_banner": f"{folders['img']}join_banner.jpg",
    "rank": f"{folders['config']}rank.json",
    "version": f"{folders['data']}version",
}

COIN_EARN = 100
RATE_LIMIT_XP_DAILY = 400
DAILY_REWARD = 250
DAILY_STREAK_BONUS = 25
DAILY_MAX_STREAK = 7
WEEKLY_REWARD = 1500


class Run:
    """Start time and log file of the current run."""

    start_timestamp = ""
    log_file = ""


def init_time(value: datetime) -> None:
    """Set the start timestamp and the log file name."""
    Run.start_timestamp = value.strftime("%Hh%M_%d-%m-%Y")
    Run.log_file = f"{folders['logs']}{Run.start_timestamp}.log"


class Color:
    """ANSI colors for the console."""

    reset = "\033[0m"
    red = "\033[31m"
    orange = "\033[33m"
    green = "\033[32m"
    blue = "\033[34m"


CONFIG_KEYS = (
    "token",
    "prefix",
    "ownerId",
    "logLevel",
    "logPort",
    "logHost",
)


def read_config() -> dict[str, Any]:
    """Read config.json, empty if it does not exist or is invalid."""
    path = Path(files["config"])
    if not path.exists():
        return {}
    try:
        with path.open(encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print(e)
        return {}


def load_config(value: str) -> str | None:
    """Read one value of config.json."""
    if value not in CONFIG_KEYS:
        print(f"Invalid config key {value!r}, expected one of {CONFIG_KEYS}")
        return None
    data = read_config().get(value)
    return None if data is None else str(data)


def load_owner_id() -> int | None:
    """Read the id of the owner of the bot in config.json."""
    owner_id = load_config("ownerId")
    return int(owner_id) if owner_id and owner_id.isdigit() else None


def current_branch() -> str:
    """Read the git branch of the bot, "main" without git (Docker image)."""
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return "main"


class Git:
    """Links to the GitHub repository of the bot."""

    link = "https://github.com"
    RAW_LINK = "https://raw.githubusercontent.com"
    branch = "/" + current_branch()
    repos = "/Zerbaib/TheDiscordBot"


class Version:
    """Local and online version of the bot."""

    file_name = "version"
    LOCAL_VERSION_FILE = files["version"]
    DEFAULT_BRANCH = "main"

    @staticmethod
    def online_url(branch: str) -> str:
        """Link to the version file of a branch on GitHub."""
        return (
            f"{Git.RAW_LINK}{Git.repos}/{branch}/src/data/{Version.file_name}"
        )

    @staticmethod
    def get_local() -> str:
        """Read the local version."""
        return (
            Path(Version.LOCAL_VERSION_FILE)
            .read_text(encoding="utf-8")
            .strip()
        )

    @staticmethod
    def get_online() -> str | None:
        """Read the version on GitHub (None if offline).

        Uses the current branch, or main when the branch is not on GitHub
        (never pushed, detached HEAD).
        """
        branches = [Git.branch.lstrip("/")]
        if branches[0] != Version.DEFAULT_BRANCH:
            branches.append(Version.DEFAULT_BRANCH)
        for branch in branches:
            try:
                response = requests.get(Version.online_url(branch), timeout=10)
            except requests.RequestException:
                return None
            if response.ok:
                return response.text.strip()
        return None


def get_rank_info_config(index: str) -> dict[str, Any]:
    """Read one section of rank.json (empty if missing)."""
    with Path(files["rank"]).open(encoding="utf-8") as f:
        data_rank_files = json.load(f)
    return data_rank_files.get(index) or {}


EMOJIS_ID = {
    "bronze1": 1318555597993410600,
    "bronze2": 1318555647863816254,
    "bronze3": 1318555696282730536,
    "silver1": 1318556065092079687,
    "silver2": 1318556134147231795,
    "silver3": 1318556211498717286,
    "gold1": 1318558600825929798,
    "gold2": 1318558661504798771,
    "gold3": 1318558775245803520,
    "diamond1": 1318560168690061332,
    "diamond2": 1318560260558163968,
    "diamond3": 1318560342728773695,
    "platinium1": 1318559481696620545,
    "platinium2": 1318559687008063599,
    "platinium3": 1318559810874249337,
    "champion1": 1318560751769616407,
    "champion2": 1318560818635472927,
    "champion3": 1318560853624098876,
    "grandchampion": 1318560972478349352,
}
data = {
    "token": "your_token",
    "prefix": "your_prefix",
    "ownerId": "your_owner_id",
    "dbUser": "your_db_user",
    "dbPass": "your_db_pass",
    "dbHost": "your_db_host",
    "dbPort": "your_db_port",
    "dbName": "your_db_name",
    "logLevel": "-",
    "logPort": "9999",
    "logHost": "0.0.0.0",  # noqa: S104 - live logs from the network
}
