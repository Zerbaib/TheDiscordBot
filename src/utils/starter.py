"""Start the bot."""

import platform
import sys
from datetime import datetime

import disnake
from disnake.ext import commands

from src.data.var import Version, load_config
from src.utils.logger import Log


class Launch:
    """Check the version and run the bot."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.token = load_config("token")
        self.bot = bot
        self.setup_events()
        self.start()

    def setup_events(self) -> None:
        """Register the events of the bot."""

        @self.bot.event
        async def on_ready() -> None:
            online = Version.get_online()
            if online is None:
                Log.warn("Can't open online version")
            elif Version.get_local() != online:
                Log.warn("🛑 New version available")
                Log.warn("🛑 Please update the bot")
            Log.info("=" * 25)
            Log.info(f"🔱 Python Version {platform.python_version()}")
            Log.info(f"🔱 Disnake Version {disnake.__version__}")
            Log.info(f"🔱 Version local: {Version.get_local()}")
            Log.info(f"🔱 Version online: {online}")
            Log.info(f"🔱 On {len(self.bot.guilds)} guilds")
            Log.info(
                f"🔱 Logged in as {self.bot.user} (ID: {self.bot.user.id})"
            )
            Log.info(
                "🔱 Connected at "
                f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
            )
            Log.info("=" * 25)

    def start(self) -> None:
        """Connect the bot to Discord."""
        try:
            self.bot.run(self.token)
        except Exception as e:
            Log.error("Failed to start bot")
            Log.error(e)
            sys.exit(1)
