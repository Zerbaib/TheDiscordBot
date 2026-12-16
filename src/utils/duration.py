"""Parse and format durations like 1d12h."""

import re

units = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}


def parse_duration(text: str | None) -> int | None:
    """Parse a duration like "30s", "10m", "2h", "1d12h" or "1w".

    Args:
        text (str): duration text

    Returns:
        int: duration in seconds, None if invalid
    """
    if not text:
        return None
    text = text.lower().replace(" ", "")
    parts = re.findall(r"(\d+)([smhdw])", text)
    if not parts or "".join(f"{n}{u}" for n, u in parts) != text:
        return None
    seconds = sum(int(n) * units[u] for n, u in parts)
    return seconds if seconds > 0 else None


def format_duration(seconds: int) -> str:
    """Format seconds into a readable duration like "1d 2h 30m".

    Args:
        seconds (int): duration in seconds

    Returns:
        str: formatted duration
    """
    result: list[str] = []
    for unit, value in (("d", 86400), ("h", 3600), ("m", 60), ("s", 1)):
        if seconds >= value:
            result.append(f"{seconds // value}{unit}")
            seconds %= value
    return " ".join(result) if result else "0s"
