"""Start the bot."""

import asyncio
import platform
import sys
from datetime import datetime

import disnake
from disnake.ext import commands

from src.data.var import Version, load_config
from src.utils.logger import Log
from src.utils.version import VersionStatus, compare_versions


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
            local = Version.get_local()
            online = await asyncio.to_thread(Version.get_online)
            log_version_status(local, online)
            Log.info("=" * 25)
            Log.info(f"🔱 Python Version {platform.python_version()}")
            Log.info(f"🔱 Disnake Version {disnake.__version__}")
            Log.info(f"🔱 Version local: {local}")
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


def log_version_status(local: str, online: str | None) -> None:
    """Tell if the bot is up to date with the version on GitHub."""
    status = compare_versions(local, online)
    if status is VersionStatus.OUTDATED:
        Log.warn(f"🛑 New version available: {online} (you have {local})")
        Log.warn("🛑 Please update the bot")
    elif status is VersionStatus.AHEAD:
        Log.info(f"🧪 Local version {local} is newer than {online}")
    elif status is VersionStatus.OFFLINE:
        Log.warn("Can't open online version")
    elif status is VersionStatus.INVALID:
        Log.warn(f"Can't compare versions {local!r} and {online!r}")
