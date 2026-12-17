"""Locks keeping the read-then-write sequences on one row atomic.

The queries run in threads, so two commands of the same member can now
interleave: both read 100 coins, both add 50, the account ends with 150
instead of 200. A command reading a row then writing it from what it read
holds the lock of that row for the whole sequence.
"""

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

# (guild_id, user_id) of a member
Key = tuple[int, int]


class KeyedLock:
    """One asyncio lock per member, removed once nobody uses it."""

    def __init__(self) -> None:
        """Start without any lock."""
        self._locks: dict[Key, asyncio.Lock] = {}
        self._users: dict[Key, int] = {}

    @asynccontextmanager
    async def hold(self, *keys: Key) -> AsyncGenerator[None]:
        """Hold the locks of every member, taken in a fixed order.

        The order is the same for every call (sorted), so two calls
        holding the same members never wait for each other forever.
        """
        ordered = sorted(set(keys))
        for key in ordered:
            self._users[key] = self._users.get(key, 0) + 1
        acquired: list[asyncio.Lock] = []
        try:
            for key in ordered:
                lock = self._locks.setdefault(key, asyncio.Lock())
                await lock.acquire()
                acquired.append(lock)
            yield
        finally:
            for lock in reversed(acquired):
                lock.release()
            for key in ordered:
                self._users[key] -= 1
                if not self._users[key]:
                    del self._users[key]
                    del self._locks[key]
