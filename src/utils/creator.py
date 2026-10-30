import json
import os

import src.data.var as var
from src.data.var import Color, data, emojisID, files, folders
from src.utils.logger import Log

# Keys whose default value is a valid setting (logLevel "-" disables logs)
optional_keys = ["logLevel"]


def config_exit(lines):
    # Uses print instead of Log: the log level may hide these messages
    print(f"{Color.orange}{'=' * 60}{Color.reset}")
    for line in lines:
        print(f"{Color.orange}{line}{Color.reset}")
    print(f"{Color.orange}{'=' * 60}{Color.reset}")
    exit(1)


class Creator:
    def __init__(self):
        self.log_file()
        self.emojis_file()
        self.config_file()
        from src.utils.saver import Saver
        Saver()

    def config_folder(self):
        if os.path.exists(folders['config']):
            Log.log("Config folder already exists")
            return
        else:
            try:
                os.makedirs(folders['config'])
                Log.info("Config folder created")
            except Exception as e:
                Log.error("Failed to create config folder")
                Log.error(e)
                return

    def config_file(self):
        if os.path.exists(files["config"]):
            with open(files["config"], 'r') as f:
                dataConf = json.load(f)
                pass

            missing_or_default_keys = [
                key for key, default_value in data.items()
                if key not in dataConf or (dataConf[key] == default_value and key not in optional_keys)
            ]
            if missing_or_default_keys:
                config_exit([
                    "Config file is incomplete.",
                    f"Please fill these keys in {files['config']}:",
                    *[f"  - {key}" for key in missing_or_default_keys],
                    "Then restart the bot."
                ])

            Log.log("Config file already exists")
        else:
            try:
                self.config_folder()
                with open(files["config"], 'w') as f:
                    json.dump(data, f, indent=4)
            except Exception as e:
                Log.error("Failed to create config file")
                Log.error(e)
                exit()
            config_exit([
                "First launch: config file created.",
                f"Please fill {files['config']} with your settings:",
                "  - token, prefix, ownerId",
                "  - dbUser, dbPass, dbHost, dbPort, dbName",
                "  - logLevel (all, info, warn, error, sql or - for none)",
                "Then restart the bot."
            ])

    def emojis_file(self):
        if not os.path.exists(files["emojis"]):
            try:
                self.config_folder()
                with open(files["emojis"], 'w') as f:
                    json.dump(emojisID, f, indent=4)
                Log.info("Emoji file created")
            except Exception as e:
                Log.error("Failed to create emoji file")
                Log.error(e)

    def log_folder(self):
        if os.path.exists(folders['logs']):
            Log.log("Log folder already exists")
            return
        else:
            try:
                os.makedirs(folders['logs'])
                Log.info("Log folder created")
            except Exception as e:
                Log.error("Failed to create log folder")
                Log.error(e)
                return

    def log_file(self):
        if os.path.exists(var.logFile):
            Log.log("Log file already exists")
            return
        else:
            try:
                self.log_folder()
                with open(var.logFile, 'w') as f:
                    Log.info("Log file created")
            except Exception as e:
                Log.error("Failed to create log file")
                Log.error(e)
                return