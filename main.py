"""Main entry point for the Discord bot.

This script initializes the bot,
loads configurations, and starts the bot's event loop.
"""

import sys
from datetime import datetime

import disnake
from disnake.ext import commands

import src.utils.creator
import src.utils.loader
import src.utils.starter
from src.data.var import init_time, load_config, load_owner_id
from src.utils.logger import Log, start_server

prefix = load_config("prefix")
OWNER_ID = load_owner_id()

bot = commands.Bot(
    command_prefix=prefix or commands.when_mentioned,
    intents=disnake.Intents.all(),
    case_insensitive=True,
    owner_id=OWNER_ID,
)


class Main:
    """Entry point: create the files, load the cogs, start."""

    def __init__(self) -> None:
        """Prepare and start the bot."""
        init_time(datetime.now())
        self.bot = bot
        src.utils.creator.Creator()
        start_server()
        src.utils.loader.Loader(self.bot)
        src.utils.starter.Launch(self.bot)


if __name__ == "__main__":
    try:
        Main()
    except Exception as e:
        Log.error("Failed to start bot")
        Log.error(e)
        sys.exit(1)
