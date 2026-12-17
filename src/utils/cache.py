"""In-memory cache of database reads.

A TableCache keeps values read from some tables, for example the config
of each guild. The saver empties it each time a query writes to one of
these tables, so the bot never reads a value older than its own writes.
Values also expire after `ttl` seconds, in case the database is changed
by hand from outside the bot.

Reads and writes can overlap (they run in threads): each cache counts
its invalidations, and a value loaded while an invalidation happened is
returned but not kept.
"""

import re
import time
from collections.abc import Awaitable, Callable, Hashable
from typing import Any

# First word of the queries that never write
READ_ONLY = re.compile(
    r"^\s*\(?\s*(SELECT|SHOW|DESCRIBE|DESC|EXPLAIN)\b", re.IGNORECASE
)

DEFAULT_TTL = 600.0

_caches: list["TableCache[Any, Any]"] = []


class TableCache[K: Hashable, V]:
    """Values read from some tables, emptied when one of them is written."""

    def __init__(self, *tables: str, ttl: float = DEFAULT_TTL) -> None:
        """Create the cache and register it for the writes to `tables`."""
        self.ttl = ttl
        self._values: dict[K, tuple[float, V]] = {}
        self._generation = 0
        self._pattern = re.compile(
            r"\b(" + "|".join(map(re.escape, tables)) + r")\b", re.IGNORECASE
        )
        _caches.append(self)

    def touches(self, query: str) -> bool:
        """Tell if the query names one of the tables of the cache."""
        return self._pattern.search(query) is not None

    async def get(self, key: K, load: Callable[[], Awaitable[V]]) -> V:
        """Get the value of key, loading it on a miss."""
        cached = self._values.get(key)
        if cached is not None and cached[0] > time.monotonic():
            return cached[1]
        generation = self._generation
        value = await load()
        # Not kept if a write happened during the load: it may be stale
        if generation == self._generation:
            self._values[key] = (time.monotonic() + self.ttl, value)
        return value

    def clear(self) -> None:
        """Forget every value."""
        self._generation += 1
        self._values.clear()


def is_write(query: str) -> bool:
    """Tell if the query may change the database."""
    return READ_ONLY.match(query) is None


def invalidate(query: str) -> None:
    """Empty the caches of the tables a write query names."""
    if not is_write(query):
        return
    for cache in _caches:
        if cache.touches(query):
            cache.clear()


def clear_all() -> None:
    """Empty every cache."""
    for cache in _caches:
        cache.clear()
