"""Rules of the automod: settings of a guild and detection."""

import re
import time
import unicodedata
from collections import deque
from dataclasses import dataclass, field

import disnake
import mysql.connector

from src.utils.cache import TableCache
from src.utils.logger import Log
from src.utils.saver import run_async

# Filters, the columns of the automod table
FILTERS = ("spam", "links", "invites", "words")

# This many messages of a member within SPAM_SECONDS is spam
SPAM_MESSAGES = 6
SPAM_SECONDS = 6
# Number of members followed before the old ones are forgotten
MAX_TRACKED = 1000

INVITE = re.compile(
    r"\b(?:discord(?:app)?\.com/invite|discord\.gg|dsc\.gg)/\w", re.IGNORECASE
)
LINK = re.compile(r"\bhttps?://\w|\bwww\.\w", re.IGNORECASE)


def normalize(text: str) -> str:
    """Remove what hides a word: case, accents, invisible characters."""
    kept = (
        c
        for c in unicodedata.normalize("NFKD", text)
        if unicodedata.category(c) not in {"Mn", "Cf"}
    )
    return " ".join("".join(kept).casefold().split())


@dataclass
class AutoModConfig:
    """Settings of the automod of a guild, everything off by default."""

    filters: frozenset[str] = frozenset()
    words: tuple[str, ...] = ()
    roles: frozenset[int] = frozenset()
    channels: frozenset[int] = frozenset()
    pattern: re.Pattern[str] | None = field(init=False)

    def __post_init__(self) -> None:
        """Build the pattern finding the banned words, as whole words."""
        words = "|".join(map(re.escape, self.words))
        self.pattern = (
            re.compile(rf"(?<!\w)(?:{words})(?!\w)") if words else None
        )

    def broken_rule(self, content: str) -> str | None:
        """Get the filter that refuses a text, None if it is accepted."""
        if "invites" in self.filters and INVITE.search(content):
            return "invites"
        if "links" in self.filters and (
            LINK.search(content) or INVITE.search(content)
        ):
            return "links"
        if (
            "words" in self.filters
            and self.pattern
            and self.pattern.search(normalize(content))
        ):
            return "words"
        return None

    def is_exempt(self, message: disnake.Message) -> bool:
        """Tell if a message is not checked: staff, exempt role or channel."""
        member = message.author
        if member.bot or not isinstance(member, disnake.Member):
            return True
        rights = member.guild_permissions
        if (
            rights.administrator
            or rights.manage_messages
            or rights.moderate_members
        ):
            return True
        channel = message.channel
        # The parent of a thread, the category of a channel
        places = {
            channel.id,
            getattr(channel, "parent_id", None),
            getattr(channel, "category_id", None),
        }
        return bool(
            places & self.channels
            or any(role.id in self.roles for role in member.roles)
        )


_cache: TableCache[int, AutoModConfig] = TableCache(
    "automod", "automod_words", "automod_exempt"
)


async def get_automod(guild_id: int) -> AutoModConfig:
    """Get the automod settings of a guild (cached: read on each message)."""

    async def load() -> AutoModConfig:
        params = (guild_id,)
        filters, _ = await run_async(
            "SELECT spam, links, invites, words FROM automod "
            "WHERE guildID = %s",
            params,
        )
        words, _ = await run_async(
            "SELECT word FROM automod_words WHERE guildID = %s ORDER BY word",
            params,
        )
        exempt, _ = await run_async(
            "SELECT targetID, kind FROM automod_exempt WHERE guildID = %s",
            params,
        )
        enabled = filters[0] if filters else (0,) * len(FILTERS)
        return AutoModConfig(
            filters=frozenset(
                name for name, on in zip(FILTERS, enabled, strict=True) if on
            ),
            words=tuple(word for (word,) in words),
            roles=frozenset(i for i, kind in exempt if kind == "role"),
            channels=frozenset(i for i, kind in exempt if kind == "channel"),
        )

    try:
        return await _cache.get(guild_id, load)
    except mysql.connector.Error as e:
        Log.error("Failed to read the automod settings")
        Log.error(e)
        return AutoModConfig()


class SpamTracker:
    """Last messages of the members, to find who sends too many."""

    def __init__(self) -> None:
        """Follow nobody yet."""
        self.recent: dict[
            tuple[int, int], deque[tuple[float, disnake.Message]]
        ] = {}

    def add(
        self, key: tuple[int, int], message: disnake.Message
    ) -> list[disnake.Message]:
        """Follow a message of the member key (guild id, user id).

        Returns:
            list: the messages of the spam, empty if there is none
        """
        now = time.monotonic()
        if len(self.recent) > MAX_TRACKED:
            self.recent = {
                member: sent
                for member, sent in self.recent.items()
                if now - sent[-1][0] < SPAM_SECONDS
            }
        sent = self.recent.setdefault(key, deque())
        sent.append((now, message))
        while now - sent[0][0] >= SPAM_SECONDS:
            sent.popleft()
        if len(sent) < SPAM_MESSAGES:
            return []
        del self.recent[key]
        return [message for _, message in sent]
