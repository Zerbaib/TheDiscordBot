import asyncio
import io
import time

import disnake
from disnake.ext import commands
from src.utils.duration import format_duration
from src.utils.error import error_embed as error
from src.utils.guildconfig import get_config
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.modlog import get_log_channel
from src.utils.saver import Saver
from src.utils.ticket import build_transcript, closeDelay, closeId, closeModalId, get_open_ticket, is_staff, ticket_error



class TicketClose(commands.Cog):
    """
    Close button + reason modal: transcript sent to the author, the closer and the log channel
    """
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self):
        Log.info('🧰 Ticket closing has been loaded')

    async def close_ticket(self, channel, ticket, closer, reason):
        """
        Send the transcript to the owner, the closer and the log channel, then delete the channel
        """
        guild = channel.guild
        lang = get_language_file(guild.preferred_locale)
        texts = lang["Ticket"]
        ticketId, _, number, _, ownerId, typeName, createdAt = ticket
        now = int(time.time())
        # Closed first so that a second click on the button finds no open ticket
        Saver.execute(
            "UPDATE tickets SET open = 0, closedAt = %s, closedBy = %s, closeReason = %s WHERE id = %s",
            (now, closer.id, reason, ticketId)
        )
        transcript, count = await build_transcript(channel, ticket, closer, reason, lang)

        summary = disnake.Embed(
            title=texts["closed"]["title"].format(number=f"{number:04d}"),
            color=disnake.Color.red(),
            timestamp=disnake.utils.utcnow()
        )
        summary.add_field(name=texts["closed"]["server"], value=guild.name, inline=True)
        summary.add_field(name=texts["closed"]["type"], value=typeName, inline=True)
        summary.add_field(name=texts["closed"]["messages"], value=str(count), inline=True)
        summary.add_field(name=texts["closed"]["openedBy"], value=f"<@{ownerId}>", inline=True)
        summary.add_field(name=texts["closed"]["closedBy"], value=closer.mention, inline=True)
        summary.add_field(name=texts["closed"]["duration"], value=format_duration(max(now - createdAt, 1)), inline=True)
        summary.add_field(name=texts["closed"]["reason"], value=reason, inline=False)
        fileName = f"transcript-ticket-{number:04d}.txt"

        recipients = []
        owner = guild.get_member(ownerId)
        if not owner:
            try:
                owner = await self.bot.fetch_user(ownerId)
            except disnake.HTTPException:
                owner = None
        if owner:
            recipients.append(owner)
        if closer.id != ownerId:
            recipients.append(closer)
        for recipient in recipients:
            try:
                await recipient.send(embed=summary, file=disnake.File(io.BytesIO(transcript), filename=fileName))
            except disnake.HTTPException:
                Log.warn(f"TICKET on {guild.id} #{number}: can't DM the transcript to {recipient.id}")
        logChannel = get_log_channel(guild)
        if logChannel:
            try:
                await logChannel.send(embed=summary, file=disnake.File(io.BytesIO(transcript), filename=fileName))
            except disnake.HTTPException as e:
                Log.warn(e)

        await channel.send(texts["closing"].format(seconds=closeDelay))
        await asyncio.sleep(closeDelay)
        await channel.delete(reason=f"Ticket #{number:04d} closed by {closer}")
        Log.log(f"TICKET on {guild.id} #{number} closed by {closer.id}")

    @commands.Cog.listener()
    async def on_button_click(self, inter: disnake.MessageInteraction):
        customId = inter.component.custom_id or ""
        if customId != closeId or not inter.guild:
            return
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            ticket = get_open_ticket(inter.channel.id)
            if not ticket:
                return await inter.response.send_message(embed=ticket_error(lang, "notTicket"), ephemeral=True)
            if inter.author.id != ticket[4] and not is_staff(inter.author, get_config(inter.guild.id)):
                return await inter.response.send_message(embed=ticket_error(lang, "noPermission"), ephemeral=True)
            texts = lang["Ticket"]["modal"]
            await inter.response.send_modal(
                title=texts["title"],
                custom_id=closeModalId,
                components=[disnake.ui.TextInput(
                    label=texts["label"],
                    placeholder=texts["placeholder"],
                    custom_id="reason",
                    style=disnake.TextInputStyle.paragraph,
                    required=False,
                    max_length=500
                )]
            )
        except Exception as e:
            Log.error("Failed to handle ticket button")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @commands.Cog.listener()
    async def on_modal_submit(self, inter: disnake.ModalInteraction):
        if inter.custom_id != closeModalId:
            return
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            ticket = get_open_ticket(inter.channel.id)
            if not ticket:
                return await inter.response.send_message(embed=ticket_error(lang, "notTicket"), ephemeral=True)
            if inter.author.id != ticket[4] and not is_staff(inter.author, get_config(inter.guild.id)):
                return await inter.response.send_message(embed=ticket_error(lang, "noPermission"), ephemeral=True)
            reason = (inter.text_values.get("reason") or "").strip() or lang["Moderation"]["noReason"]
            await inter.response.send_message(lang["Ticket"]["closingBy"].format(user=inter.author.mention, reason=reason))
            await self.close_ticket(inter.channel, ticket, inter.author, reason)
        except Exception as e:
            Log.error("Failed to close the ticket")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel):
        # Ticket channel deleted by hand: close it in the database
        Saver.execute("UPDATE tickets SET open = 0, closedAt = %s WHERE channelID = %s AND open = 1", (int(time.time()), channel.id))

def setup(bot):
    bot.add_cog(TicketClose(bot))
