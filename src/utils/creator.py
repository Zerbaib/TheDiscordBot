"""Create the files the bot needs on first launch."""

import json
import sys
from pathlib import Path

from src.data import var
from src.data.var import EMOJIS_ID, Color, data, files, folders
from src.utils.logger import Log

# Keys whose default value is a valid setting (logLevel "-" disables logs,
# logPassword "-" keeps the live log server on this machine). They may also
# be missing: older config files do not have them
optional_keys = ["logLevel", "logPort", "logPassword"]


def config_exit(lines: list[str]) -> None:
    """Explain how to fill config.json, then exit."""
    # print instead of Log: the log level may hide these messages
    print(f"{Color.orange}{'=' * 60}{Color.reset}")
    for line in lines:
        print(f"{Color.orange}{line}{Color.reset}")
    print(f"{Color.orange}{'=' * 60}{Color.reset}")
    sys.exit(1)


def make_folder(folder: str, name: str) -> None:
    """Create a folder if it does not exist."""
    path = Path(folder)
    if path.exists():
        Log.log(f"{name} folder already exists")
        return
    try:
        path.mkdir(parents=True)
        Log.info(f"{name} folder created")
    except OSError as e:
        Log.error(f"Failed to create {name.lower()} folder")
        Log.error(e)


class Creator:
    """Create the config, emojis and log files."""

    def __init__(self) -> None:
        """Create every missing file."""
        self.log_file()
        self.emojis_file()
        self.config_file()
        # saver reads config.json when imported: only once it is filled
        from src.utils.saver import Saver  # noqa: PLC0415

        Saver()

    def config_folder(self) -> None:
        """Create the config folder."""
        make_folder(folders["config"], "Config")

    def config_file(self) -> None:
        """Create config.json from the template, or check it."""
        path = Path(files["config"])
        if not path.exists():
            self.create_config(path)
        with path.open(encoding="utf-8") as f:
            data_conf = json.load(f)
        missing_or_default_keys = [
            key
            for key, default_value in data.items()
            if key not in optional_keys
            and (key not in data_conf or data_conf[key] == default_value)
        ]
        if missing_or_default_keys:
            config_exit(
                [
                    "Config file is incomplete.",
                    f"Please fill these keys in {files['config']}:",
                    *[f"  - {key}" for key in missing_or_default_keys],
                    "Then restart the bot.",
                ]
            )
        Log.log("Config file already exists")

    def create_config(self, path: Path) -> None:
        """Write the config template and ask to fill it."""
        try:
            self.config_folder()
            with path.open("w", encoding="utf-8") as f:
                json.dump(data, f, indent=4)
        except OSError as e:
            Log.error("Failed to create config file")
            Log.error(e)
            sys.exit(1)
        config_exit(
            [
                "First launch: config file created.",
                f"Please fill {files['config']} with your settings:",
                "  - token, prefix, ownerId",
                "  - dbUser, dbPass, dbHost, dbPort, dbName",
                "  - logLevel (all, info, warn, error, sql or - for none)",
                "  - logPassword (optional: live logs from another machine)",
                "Then restart the bot.",
            ]
        )

    def emojis_file(self) -> None:
        """Create emojis.json with the rank emojis."""
        path = Path(files["emojis"])
        if path.exists():
            return
        try:
            self.config_folder()
            with path.open("w", encoding="utf-8") as f:
                json.dump(EMOJIS_ID, f, indent=4)
            Log.info("Emoji file created")
        except OSError as e:
            Log.error("Failed to create emoji file")
            Log.error(e)

    def log_folder(self) -> None:
        """Create the log folder."""
        make_folder(folders["logs"], "Log")

    def log_file(self) -> None:
        """Create the log file of this run."""
        path = Path(var.Run.log_file)
        if path.exists():
            Log.log("Log file already exists")
            return
        try:
            self.log_folder()
            path.touch()
            Log.info("Log file created")
        except OSError as e:
            Log.error("Failed to create log file")
            Log.error(e)
