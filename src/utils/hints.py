"""Type aliases shared by the cogs.

They are plain assignments (not `type` statements): disnake reads the
annotation of the interaction parameter at runtime to find it.
"""

from typing import Any

import disnake
from disnake.ext import commands

# Slash command usable anywhere (owner commands)
Inter = disnake.ApplicationCommandInteraction[commands.Bot]
# Slash command restricted to guilds: guild and author are always set
GuildInter = disnake.GuildCommandInteraction[commands.Bot]
MessageInter = disnake.MessageInteraction[commands.Bot]
ModalInter = disnake.ModalInteraction[commands.Bot]

# Content of a lang.json file
Lang = dict[str, Any]
# One row returned by the database
Row = tuple[Any, ...]


def option(default: Any = ..., **kwargs: Any) -> Any:  # noqa: ANN401
    """Describe a slash option, like commands.Param.

    disnake types the autocomplete argument of commands.Param with an
    unparameterized interaction, which makes every call "partially unknown"
    in strict mode: the call is wrapped once here. The result is the
    default value of an option of any type, hence Any.
    """
    return commands.Param(default, **kwargs)  # pyright: ignore[reportUnknownMemberType]
