"""Find why interactions answer late.

Discord drops an interaction that is not answered within 3 seconds. Two
things can eat that time before a command even starts:

- the interaction reaches the bot late (network, gateway lag, wrong clock):
  logged on arrival with its age;
- the event loop is blocked by synchronous code: a watchdog that should
  wake up every second logs how late it woke up.
"""

import time

import disnake
from disnake.ext import commands, tasks

from src.utils.hints import Inter
from src.utils.logger import Log

# Seconds after which an incoming interaction is reported as late
LATE_INTERACTION = 1.5
# Watchdog period and the delay after which the loop is reported as blocked
WATCHDOG_PERIOD = 1.0
BLOCKED_LOOP = 1.0


def interaction_age(inter: Inter) -> float:
    """Seconds since Discord created the interaction (its snowflake)."""
    return (disnake.utils.utcnow() - inter.created_at).total_seconds()


class Health(commands.Cog):
    """Cog logging late interactions and a blocked event loop."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance and start the watchdog."""
        self.bot = bot
        self.last_tick = time.monotonic()
        self.watchdog.start()

    def cog_unload(self) -> None:
        """Stop the watchdog."""
        self.watchdog.cancel()

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 Health checks have been loaded")

    @commands.Cog.listener()
    async def on_application_command(self, inter: Inter) -> None:
        """Log an interaction that already used most of its 3 seconds."""
        age = interaction_age(inter)
        if age > LATE_INTERACTION:
            Log.warn(
                f"/{inter.data.name} received {age:.1f}s after its creation "
                f"(gateway latency {self.bot.latency * 1000:.0f} ms): "
                "slow network, lagging gateway or wrong system clock"
            )

    @tasks.loop(seconds=WATCHDOG_PERIOD)
    async def watchdog(self) -> None:
        """Log when the event loop wakes this task up too late."""
        now = time.monotonic()
        late = now - self.last_tick - WATCHDOG_PERIOD
        self.last_tick = now
        if late > BLOCKED_LOOP:
            Log.warn(
                f"Event loop blocked for about {late:.1f}s: some synchronous "
                "code is running in the bot's loop"
            )

    @watchdog.before_loop
    async def before_watchdog(self) -> None:
        """Start counting once the loop is free."""
        self.last_tick = time.monotonic()


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Health(bot))
