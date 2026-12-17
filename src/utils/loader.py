"""Load the cogs."""

import sys
from pathlib import Path

from disnake.ext import commands

from src.data.var import folders
from src.utils.logger import Log


class Loader:
    """Load every cog of src/modules."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot
        self.load_cogs()

    def load_cogs(self) -> None:
        """Load the cogs, exit if one fails."""
        for folder in Path(folders["cogs"]).iterdir():
            if not folder.is_dir():
                continue
            for file in folder.glob("*.py"):
                try:
                    self.bot.load_extension(
                        f"src.modules.{folder.name}.{file.stem}"
                    )
                    Log.info(f"Loaded {file.name}")
                except commands.ExtensionError as e:
                    Log.error(f"Failed to load {file.name}")
                    Log.error(e)
                    sys.exit(1)
