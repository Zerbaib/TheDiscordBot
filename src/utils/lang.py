"""Load the language file of a guild."""

import json
from pathlib import Path

import disnake

from src.data.var import folders
from src.utils.hints import Lang


def get_language_file(server_language: str | disnake.Locale | None) -> Lang:
    """Get the language file depending on the server language.

    Args:
        server_language: the locale of the guild, e.g. "fr"

    Returns:
        dict: language file content
    """
    lang_folder = Path(folders["lang"])
    path = lang_folder / str(server_language or "EN").upper() / "lang.json"
    if not path.exists():
        path = lang_folder / "EN" / "lang.json"
    with path.open(encoding="utf-8") as file:
        return json.load(file)
