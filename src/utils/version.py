"""Read and compare versions of the bot, like "BETA v1.11.3".

A version is an optional stage (ALPHA, BETA, RC), then numbers separated
by dots, with or without a "v". Numbers are compared first, so
"BETA v1.12.0" is newer than "v1.11.3". The stage only decides between two
versions with the same numbers: ALPHA < BETA < RC < no stage.
"""

import re
from dataclasses import dataclass
from enum import Enum
from functools import total_ordering

STAGES = {"ALPHA": 0, "BETA": 1, "RC": 2, "": 3, "STABLE": 3, "RELEASE": 3}
NUMBERS_LENGTH = 3
VERSION_PATTERN = re.compile(
    r"^(?:(?P<stage>[A-Za-z]+)\s+)?v?(?P<numbers>\d+(?:\.\d+)*)$",
    re.IGNORECASE,
)


@total_ordering
@dataclass(frozen=True)
class BotVersion:
    """A parsed version of the bot."""

    stage: str
    numbers: tuple[int, ...]

    @staticmethod
    def parse(text: str) -> "BotVersion | None":
        """Read a version, None if the text is not a version."""
        match = VERSION_PATTERN.match(text.strip())
        if match is None:
            return None
        stage = (match.group("stage") or "").upper()
        if stage not in STAGES:
            return None
        numbers = tuple(int(n) for n in match.group("numbers").split("."))
        return BotVersion(stage, numbers)

    def key(self) -> tuple[tuple[int, ...], int]:
        """Sort key: numbers (missing ones are 0), then the stage."""
        missing = max(NUMBERS_LENGTH - len(self.numbers), 0)
        return self.numbers + (0,) * missing, STAGES[self.stage]

    def __eq__(self, other: object) -> bool:
        """Equal when the numbers and the stage are the same."""
        if not isinstance(other, BotVersion):
            return NotImplemented
        return self.key() == other.key()

    def __hash__(self) -> int:
        """Hash consistent with __eq__."""
        return hash(self.key())

    def __lt__(self, other: "BotVersion") -> bool:
        """Older than the other version."""
        return self.key() < other.key()


class VersionStatus(Enum):
    """Result of the comparison of the local and online versions."""

    UP_TO_DATE = "up_to_date"
    OUTDATED = "outdated"
    AHEAD = "ahead"
    OFFLINE = "offline"
    INVALID = "invalid"


def compare_versions(local: str, online: str | None) -> VersionStatus:
    """Compare the local version with the one on GitHub."""
    if online is None:
        return VersionStatus.OFFLINE
    local_version = BotVersion.parse(local)
    online_version = BotVersion.parse(online)
    if local_version is None or online_version is None:
        return VersionStatus.INVALID
    if local_version < online_version:
        return VersionStatus.OUTDATED
    if local_version > online_version:
        return VersionStatus.AHEAD
    return VersionStatus.UP_TO_DATE
