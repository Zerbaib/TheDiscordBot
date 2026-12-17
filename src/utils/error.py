"""Errors shown to the users and written to the logs.

The users only see a generic message with a short error code: the
exception itself (SQL queries, paths...) stays in the logs, where the code
finds it back.
"""

import secrets
import traceback
from urllib.parse import quote

import disnake

from src.utils.hints import Lang
from src.utils.logger import Log

ISSUES_URL = "https://github.com/Zerbaib/TheDiscordBot/issues/new"


def report_error(context: str, error: BaseException) -> str:
    """Log an error with its traceback and return its error code.

    Args:
        context: what failed, e.g. "/balance" or "ticket button"
        error: the exception

    Returns:
        str: a short code to give to the user, also written in the log
    """
    code = secrets.token_hex(4)
    Log.error(f"[{code}] Failed to execute {context}")
    Log.error("".join(traceback.format_exception(error)).rstrip())
    return code


def error_embed(lang: Lang, code: str) -> disnake.Embed:
    """Create the embed telling a user that something failed.

    Args:
        lang: the language file of the user
        code: the error code returned by report_error

    Returns:
        disnake.Embed: the embed
    """
    texts = lang["Error"]
    link = f"{ISSUES_URL}?labels=bug&title={quote(f'[BUG] Error {code}')}"
    embed = disnake.Embed(
        title=texts["title"],
        description=texts["description"].format(code=code),
        color=disnake.Color.red(),
    )
    embed.add_field(
        name=texts["reportName"],
        value=texts["reportValue"].format(link=link),
    )
    return embed


def refused_embed(lang: Lang) -> disnake.Embed:
    """Create the embed telling a user that they cannot use a command."""
    return disnake.Embed(
        description=lang["Error"]["refused"], color=disnake.Color.red()
    )
