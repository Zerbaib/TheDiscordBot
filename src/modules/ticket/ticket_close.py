"""Close a ticket and send its transcript."""

import asyncio
import io
import time

import disnake
from disnake.ext import commands

from src.utils.duration import format_duration
from src.utils.error import error_embed, report_error
from src.utils.guildconfig import get_config
from src.utils.hints import Lang, MessageInter, ModalInter, Row
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.modlog import get_log_channel
from src.utils.saver import Saver
from src.utils.ticket import (
    CLOSE_DELAY,
    CLOSE_ID,
    CLOSE_MODAL_ID,
    Closing,
    build_transcript,
    get_open_ticket,
    is_staff,
    ticket_error,
)


def summary_embed(closing: Closing, texts: Lang, count: int) -> disnake.Embed:
    """Summary of a closed ticket, sent with its transcript."""
    texts = texts["closed"]
    summary = disnake.Embed(
        title=texts["title"].format(number=closing.number),
        color=disnake.Color.red(),
        timestamp=disnake.utils.utcnow(),
    )
    duration = max(closing.closed_at - closing.created_at, 1)
    for key, value in (
        ("server", closing.channel.guild.name),
        ("type", closing.type_name),
        ("messages", str(count)),
        ("openedBy", f"<@{closing.owner_id}>"),
        ("closedBy", closing.closer.mention),
        ("duration", format_duration(duration)),
    ):
        summary.add_field(name=texts[key], value=value, inline=True)
    summary.add_field(name=texts["reason"], value=closing.reason, inline=False)
    return summary


async def send_copy(
    target: disnake.abc.Messageable,
    summary: disnake.Embed,
    transcript: bytes,
    file_name: str,
) -> bool:
    """Send the summary and the transcript, False if it failed."""
    try:
        await target.send(
            embed=summary,
            file=disnake.File(io.BytesIO(transcript), filename=file_name),
        )
    except disnake.HTTPException:
        return False
    return True


class TicketClose(commands.Cog):
    """Close button and reason modal, the transcript is sent to everyone."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🧰 Ticket closing has been loaded")

    async def recipients(
        self, closing: Closing
    ) -> list[disnake.User | disnake.Member]:
        """Members who receive the transcript by DM: owner and closer."""
        guild, owner_id = closing.channel.guild, closing.owner_id
        owner = guild.get_member(owner_id)
        if not owner:
            try:
                owner = await self.bot.fetch_user(owner_id)
            except disnake.HTTPException:
                owner = None
        targets: list[disnake.User | disnake.Member] = [owner] if owner else []
        if closing.closer.id != owner_id:
            targets.append(closing.closer)
        return targets

    async def close_ticket(self, closing: Closing) -> None:
        """Send the transcript to everyone, then delete the channel."""
        channel, guild = closing.channel, closing.channel.guild
        lang = get_language_file(guild.preferred_locale)
        # Closed first so that a second click on the button finds no ticket
        await Saver.execute(
            "UPDATE tickets SET open = 0, closedAt = %s, closedBy = %s, "
            "closeReason = %s WHERE id = %s",
            (
                closing.closed_at,
                closing.closer.id,
                closing.reason,
                closing.ticket[0],
            ),
        )
        transcript, count = await build_transcript(closing, lang)
        summary = summary_embed(closing, lang["Ticket"], count)
        file_name = f"transcript-ticket-{closing.number}.txt"
        for target in await self.recipients(closing):
            if not await send_copy(target, summary, transcript, file_name):
                Log.warn(
                    f"TICKET on {guild.id} #{closing.number}: "
                    f"can't DM the transcript to {target.id}"
                )
        log_channel = await get_log_channel(guild)
        if log_channel and not await send_copy(
            log_channel, summary, transcript, file_name
        ):
            Log.warn(f"TICKET on {guild.id}: can't send the transcript log")

        await channel.send(
            lang["Ticket"]["closing"].format(seconds=CLOSE_DELAY)
        )
        await asyncio.sleep(CLOSE_DELAY)
        await channel.delete(
            reason=f"Ticket #{closing.number} closed by {closing.closer}"
        )
        Log.log(
            f"TICKET on {guild.id} #{closing.number} "
            f"closed by {closing.closer.id}"
        )

    @staticmethod
    async def get_ticket(
        inter: MessageInter | ModalInter, lang: Lang
    ) -> tuple[disnake.TextChannel, disnake.Member, Row] | None:
        """Get (channel, author, ticket) if the author can close the ticket.

        Answers with the error when there is no ticket or no permission.
        """
        channel, author = inter.channel, inter.author
        ticket = (
            await get_open_ticket(channel.id)
            if isinstance(channel, disnake.TextChannel)
            else None
        )
        if not ticket or not isinstance(channel, disnake.TextChannel):
            key = "notTicket"
        elif isinstance(author, disnake.Member) and (
            author.id == ticket[4]
            or is_staff(author, await get_config(channel.guild.id))
        ):
            return channel, author, ticket
        else:
            key = "noPermission"
        await inter.response.send_message(
            embed=ticket_error(lang, key), ephemeral=True
        )
        return None

    @commands.Cog.listener()
    async def on_button_click(self, inter: MessageInter) -> None:
        """Handle a click on a button."""
        custom_id = inter.component.custom_id or ""
        if custom_id != CLOSE_ID or not inter.guild:
            return
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            if not await self.get_ticket(inter, lang):
                return
            texts = lang["Ticket"]["modal"]
            await inter.response.send_modal(
                title=texts["title"],
                custom_id=CLOSE_MODAL_ID,
                components=[
                    disnake.ui.TextInput(
                        label=texts["label"],
                        placeholder=texts["placeholder"],
                        custom_id="reason",
                        style=disnake.TextInputStyle.paragraph,
                        required=False,
                        max_length=500,
                    )
                ],
            )
        except Exception as e:
            code = report_error("ticket button", e)
            lang = get_language_file(inter.locale)
            await inter.send(embed=error_embed(lang, code), ephemeral=True)

    @commands.Cog.listener()
    async def on_modal_submit(self, inter: ModalInter) -> None:
        """Handle a submitted modal."""
        if inter.custom_id != CLOSE_MODAL_ID or not inter.guild:
            return
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            found = await self.get_ticket(inter, lang)
            if not found:
                return
            channel, author, ticket = found
            reason = (inter.text_values.get("reason") or "").strip() or lang[
                "Moderation"
            ]["noReason"]
            await inter.response.send_message(
                lang["Ticket"]["closingBy"].format(
                    user=author.mention, reason=reason
                )
            )
            await self.close_ticket(Closing(channel, ticket, author, reason))
        except Exception as e:
            code = report_error("ticket closing", e)
            lang = get_language_file(inter.locale)
            await inter.send(embed=error_embed(lang, code), ephemeral=True)

    @commands.Cog.listener()
    async def on_guild_channel_delete(
        self, channel: disnake.abc.GuildChannel
    ) -> None:
        """Close in the database a ticket whose channel was deleted by hand."""
        await Saver.execute(
            "UPDATE tickets SET open = 0, closedAt = %s "
            "WHERE channelID = %s AND open = 1",
            (int(time.time()), channel.id),
        )


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(TicketClose(bot))
