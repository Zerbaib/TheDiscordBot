"""The suggestion channel: /suggest, /suggestion and the vote buttons.

A member posts an idea with /suggest, or writes a plain message in the
suggestion channel (it is turned into a suggestion). The bot posts an
embed with two buttons to vote for or against, and opens a thread to
discuss it. The staff answers with /suggestion accept, deny or consider.
"""

# B008: disnake reads the slash options from commands.Param defaults
# ruff: noqa: B008

import contextlib
import time
from dataclasses import dataclass, replace
from datetime import UTC, datetime

import disnake
from disnake.ext import commands

from src.utils.error import error_embed, report_error
from src.utils.guildconfig import get_config, text_channel
from src.utils.hints import GuildInter, Lang, MessageInter, Row, option
from src.utils.lang import get_language_file
from src.utils.locks import KeyedLock
from src.utils.logger import Log
from src.utils.saver import Saver

# Fixed custom_ids: the buttons keep working after a restart, the
# suggestion is found by message id
UP_ID = "suggestion:up"
DOWN_ID = "suggestion:down"
VOTES = {UP_ID: 1, DOWN_ID: -1}
MAX_LENGTH = 2000
THREAD_NAME_LENGTH = 90

# Status: (embed color, voting still open)
STATUSES = {
    "open": (disnake.Color.blurple(), True),
    "considered": (disnake.Color.orange(), True),
    "accepted": (disnake.Color.green(), False),
    "denied": (disnake.Color.red(), False),
}
COLUMNS = (
    "id, guildID, number, channelID, messageID, authorID, content, status, "
    "createdAt, reviewerID, reason"
)

# One lock per guild for the numbering, one per suggestion for the votes
# (the key of a guild is (guild_id, 0), of a suggestion (0, id))
locks = KeyedLock()


@dataclass(frozen=True)
class Suggestion:
    """One row of the suggestions table."""

    id: int
    guild_id: int
    number: int
    channel_id: int
    message_id: int
    author_id: int
    content: str
    status: str
    created_at: int
    reviewer_id: int | None
    reason: str | None

    @classmethod
    def from_row(cls, row: Row) -> "Suggestion":
        """Build a suggestion from a row selected with COLUMNS."""
        return cls(*row)

    @property
    def is_open(self) -> bool:
        """Tell if the members can still vote."""
        return STATUSES.get(self.status, STATUSES["open"])[1]


async def get_suggestion(where: str, params: Row) -> Suggestion | None:
    """Get one suggestion, None if missing."""
    rows = await Saver.query(
        f"SELECT {COLUMNS} FROM suggestions WHERE {where}", params
    )
    return Suggestion.from_row(rows[0]) if rows else None


async def count_votes(suggestion_id: int) -> tuple[int, int]:
    """Count the votes for and against a suggestion."""
    rows = await Saver.query(
        "SELECT COALESCE(SUM(vote = 1), 0), COALESCE(SUM(vote = -1), 0) "
        "FROM suggestion_votes WHERE suggestionID = %s",
        (suggestion_id,),
    )
    return (int(rows[0][0]), int(rows[0][1])) if rows else (0, 0)


def vote_buttons(
    votes: tuple[int, int], disabled: bool = False
) -> list[disnake.ui.Button[None]]:
    """Build the buttons to vote for and against a suggestion."""
    up, down = votes
    return [
        disnake.ui.Button(
            style=disnake.ButtonStyle.green,
            label=str(up),
            emoji="👍",
            custom_id=UP_ID,
            disabled=disabled,
        ),
        disnake.ui.Button(
            style=disnake.ButtonStyle.red,
            label=str(down),
            emoji="👎",
            custom_id=DOWN_ID,
            disabled=disabled,
        ),
    ]


def suggestion_embed(
    lang: Lang,
    suggestion: Suggestion,
    author: disnake.Member | disnake.User | None,
) -> disnake.Embed:
    """Build the embed of a suggestion."""
    texts = lang["Suggestion"]
    color = STATUSES.get(suggestion.status, STATUSES["open"])[0]
    embed = disnake.Embed(
        title=texts["embed"]["title"].format(number=suggestion.number),
        description=suggestion.content,
        color=color,
    )
    if author:
        embed.set_author(
            name=author.display_name, icon_url=author.display_avatar.url
        )
    embed.add_field(
        name=texts["embed"]["author"], value=f"<@{suggestion.author_id}>"
    )
    embed.add_field(
        name=texts["embed"]["status"],
        value=texts["status"].get(suggestion.status, suggestion.status),
    )
    if suggestion.reviewer_id:
        embed.add_field(
            name=texts["embed"]["response"],
            value=texts["embed"]["responseValue"].format(
                reviewer=f"<@{suggestion.reviewer_id}>",
                reason=suggestion.reason or texts["noReason"],
            ),
            inline=False,
        )
    embed.set_footer(text=texts["embed"]["footer"])
    embed.timestamp = datetime.fromtimestamp(suggestion.created_at, tz=UTC)
    return embed


def suggestion_error(lang: Lang, key: str) -> disnake.Embed:
    """Build an error embed for a suggestion."""
    return disnake.Embed(
        title=lang["Suggestion"]["errors"]["title"],
        description=lang["Suggestion"]["errors"][key],
        color=disnake.Color.red(),
    )


class SuggestionCog(commands.Cog):
    """Cog of the suggestion channel."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /suggest has been loaded")

    async def post(
        self,
        channel: disnake.TextChannel,
        author: disnake.Member,
        content: str,
    ) -> Suggestion | None:
        """Post a suggestion in the channel and save it.

        Returns:
            Suggestion: the new suggestion, None if it was not saved
        """
        guild = channel.guild
        lang = get_language_file(guild.preferred_locale)
        async with locks.hold((guild.id, 0)):
            rows = await Saver.query(
                "SELECT COALESCE(MAX(number), 0) FROM suggestions WHERE "
                "guildID = %s",
                (guild.id,),
            )
            number = int(rows[0][0]) + 1 if rows else 1
            now = int(time.time())
            draft = Suggestion(
                0,
                guild.id,
                number,
                channel.id,
                0,
                author.id,
                content,
                "open",
                now,
                None,
                None,
            )
            message = await channel.send(
                embed=suggestion_embed(lang, draft, author),
                components=vote_buttons((0, 0)),
                allowed_mentions=disnake.AllowedMentions.none(),
            )
            suggestion_id = await Saver.execute(
                "INSERT INTO suggestions (guildID, number, channelID, "
                "messageID, authorID, content, createdAt) VALUES (%s, %s, "
                "%s, %s, %s, %s, %s)",
                (
                    guild.id,
                    number,
                    channel.id,
                    message.id,
                    author.id,
                    content,
                    now,
                ),
            )
        if not suggestion_id:
            # Not saved: the buttons would answer "not found"
            await message.delete()
            return None

        try:
            title = lang["Suggestion"]["thread"].format(number=number)
            await message.create_thread(
                name=f"{title} {content}"[:THREAD_NAME_LENGTH]
            )
        except disnake.HTTPException:
            # Missing permission to create threads: the vote still works
            pass
        Log.log(
            f"SUGGESTION on {guild.id} #{number} by {author.id} "
            f"(message {message.id})"
        )
        return replace(draft, id=suggestion_id, message_id=message.id)

    async def refresh(
        self, guild: disnake.Guild, suggestion: Suggestion
    ) -> None:
        """Edit the message of a suggestion to show its current state."""
        channel = text_channel(guild, suggestion.channel_id)
        if not channel:
            return
        lang = get_language_file(guild.preferred_locale)
        author = guild.get_member(suggestion.author_id)
        try:
            message = channel.get_partial_message(suggestion.message_id)
            await message.edit(
                embed=suggestion_embed(lang, suggestion, author),
                components=vote_buttons(
                    await count_votes(suggestion.id),
                    disabled=not suggestion.is_open,
                ),
            )
        except disnake.NotFound:
            pass

    @commands.slash_command(
        name="suggest",
        description="Post a suggestion in the suggestion channel",
        contexts=disnake.InteractionContextTypes(guild=True),
    )
    async def suggest(
        self,
        inter: GuildInter,
        idea: str = option(
            max_length=MAX_LENGTH, description="Your suggestion"
        ),
    ) -> None:
        """Run /suggest: post a suggestion in the suggestion channel."""
        lang = get_language_file(inter.guild.preferred_locale)
        config = await get_config(inter.guild.id)
        channel = text_channel(inter.guild, config["suggestion_channel"])
        if not channel:
            await inter.response.send_message(
                embed=suggestion_error(lang, "noChannel"), ephemeral=True
            )
            return
        await inter.response.defer(ephemeral=True)
        suggestion = await self.post(channel, inter.author, idea.strip())
        if not suggestion:
            await inter.edit_original_response(
                embed=suggestion_error(lang, "notSaved")
            )
            return
        link = (
            f"https://discord.com/channels/{inter.guild.id}/"
            f"{channel.id}/{suggestion.message_id}"
        )
        await inter.edit_original_response(
            content=lang["Suggestion"]["posted"].format(
                number=suggestion.number, link=link
            )
        )

    @commands.slash_command(
        name="suggestion",
        default_member_permissions=disnake.Permissions(manage_guild=True),
        contexts=disnake.InteractionContextTypes(guild=True),
    )
    async def suggestion(self, inter: GuildInter) -> None:
        """Group the /suggestion sub commands."""
        pass

    async def review(
        self, inter: GuildInter, number: int, status: str, reason: str | None
    ) -> None:
        """Give the answer of the staff to a suggestion."""
        lang = get_language_file(inter.guild.preferred_locale)
        texts = lang["Suggestion"]
        suggestion = await get_suggestion(
            "guildID = %s AND number = %s", (inter.guild.id, number)
        )
        if not suggestion:
            await inter.response.send_message(
                embed=suggestion_error(lang, "notFound"), ephemeral=True
            )
            return
        await inter.response.defer(ephemeral=True)
        await Saver.execute(
            "UPDATE suggestions SET status = %s, reviewerID = %s, reason = %s "
            "WHERE id = %s",
            (
                status,
                inter.author.id if status != "open" else None,
                reason,
                suggestion.id,
            ),
        )
        reviewed = replace(
            suggestion,
            status=status,
            reviewer_id=inter.author.id if status != "open" else None,
            reason=reason,
        )
        await self.refresh(inter.guild, reviewed)

        # Tell the author, unless their DMs are closed
        author = inter.guild.get_member(suggestion.author_id)
        if author and author.id != inter.author.id:
            with contextlib.suppress(disnake.HTTPException):
                await author.send(
                    texts["dm"].format(
                        number=number,
                        guild=inter.guild.name,
                        status=texts["status"][status],
                        reason=reason or texts["noReason"],
                    )
                )

        await inter.edit_original_response(
            content=texts["reviewed"].format(
                number=number, status=texts["status"][status]
            )
        )
        Log.log(
            f"SUGGESTION on {inter.guild.id} #{number} {status} by "
            f"{inter.author.id}"
        )

    @suggestion.sub_command(name="accept", description="Accept a suggestion")
    async def accept(
        self,
        inter: GuildInter,
        number: int = option(min_value=1, description="Suggestion number"),
        reason: str | None = option(
            default=None, max_length=1000, description="Answer to the author"
        ),
    ) -> None:
        """Run /suggestion accept: accept a suggestion."""
        await self.review(inter, number, "accepted", reason)

    @suggestion.sub_command(name="deny", description="Deny a suggestion")
    async def deny(
        self,
        inter: GuildInter,
        number: int = option(min_value=1, description="Suggestion number"),
        reason: str | None = option(
            default=None, max_length=1000, description="Answer to the author"
        ),
    ) -> None:
        """Run /suggestion deny: deny a suggestion."""
        await self.review(inter, number, "denied", reason)

    @suggestion.sub_command(
        name="consider",
        description="Mark a suggestion as under consideration",
    )
    async def consider(
        self,
        inter: GuildInter,
        number: int = option(min_value=1, description="Suggestion number"),
        reason: str | None = option(
            default=None, max_length=1000, description="Answer to the author"
        ),
    ) -> None:
        """Run /suggestion consider: mark a suggestion as considered."""
        await self.review(inter, number, "considered", reason)

    @suggestion.sub_command(
        name="reopen", description="Open the vote of a suggestion again"
    )
    async def reopen(
        self,
        inter: GuildInter,
        number: int = option(min_value=1, description="Suggestion number"),
    ) -> None:
        """Run /suggestion reopen: open the vote of a suggestion again."""
        await self.review(inter, number, "open", None)

    @commands.Cog.listener()
    async def on_message(self, message: disnake.Message) -> None:
        """Turn a plain message of the suggestion channel into a suggestion.

        Messages with files are left as they are: deleting them would lose
        the files.
        """
        if message.author.bot:
            return
        if (
            not isinstance(message.author, disnake.Member)
            or not isinstance(message.channel, disnake.TextChannel)
            or message.type is not disnake.MessageType.default
            or message.attachments
            or not message.content.strip()
        ):
            return
        try:
            config = await get_config(message.channel.guild.id)
            if message.channel.id != config["suggestion_channel"]:
                return
            content = message.content.strip()[:MAX_LENGTH]
            if await self.post(message.channel, message.author, content):
                await message.delete()
        except disnake.Forbidden:
            # Missing permission to delete: the message stays
            pass
        except Exception as e:
            report_error("suggestion message", e)

    @commands.Cog.listener()
    async def on_button_click(self, inter: MessageInter) -> None:
        """Handle a click on a vote button."""
        custom_id = inter.component.custom_id or ""
        if custom_id not in VOTES or not inter.guild:
            return
        lang = get_language_file(inter.guild.preferred_locale)
        try:
            await self.vote(inter, lang, VOTES[custom_id])
        except Exception as e:
            code = report_error("suggestion vote", e)
            await inter.send(embed=error_embed(lang, code), ephemeral=True)

    async def vote(self, inter: MessageInter, lang: Lang, vote: int) -> None:
        """Add, change or remove the vote of a member."""
        texts = lang["Suggestion"]
        suggestion = await get_suggestion(
            "messageID = %s", (inter.message.id,)
        )
        if not suggestion:
            await inter.response.send_message(
                embed=suggestion_error(lang, "notFound"), ephemeral=True
            )
            return
        if not suggestion.is_open:
            await inter.response.send_message(texts["closed"], ephemeral=True)
            return

        # The whole read-then-write holds the lock of the suggestion, so
        # the counts shown on the buttons are never older than a vote
        async with locks.hold((0, suggestion.id)):
            params = (suggestion.id, inter.author.id)
            rows = await Saver.query(
                "SELECT vote FROM suggestion_votes WHERE suggestionID = %s "
                "AND userID = %s",
                params,
            )
            if rows and rows[0][0] == vote:
                await Saver.execute(
                    "DELETE FROM suggestion_votes WHERE suggestionID = %s "
                    "AND userID = %s",
                    params,
                )
                answer = texts["removed"]
            else:
                await Saver.execute(
                    "INSERT INTO suggestion_votes (suggestionID, userID, "
                    "vote) VALUES (%s, %s, %s) ON DUPLICATE KEY UPDATE "
                    "vote = VALUES(vote)",
                    (*params, vote),
                )
                answer = texts["for" if vote > 0 else "against"]
            await inter.response.edit_message(
                components=vote_buttons(await count_votes(suggestion.id))
            )
        await inter.followup.send(answer, ephemeral=True)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(SuggestionCog(bot))
