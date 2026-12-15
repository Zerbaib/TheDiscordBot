import time

import disnake
from disnake.ext import commands
from src.utils.error import error_embed as error
from src.utils.guildconfig import get_config
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.saver import Saver
from src.utils.ticket import closeId, openPrefix, ticket_error



class TicketOpen(commands.Cog):
    """
    Panel buttons: create the ticket channel with an incremented number
    """
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self):
        Log.info('🧰 Ticket opening has been loaded')

    async def open_ticket(self, inter: disnake.MessageInteraction, typeId):
        lang = get_language_file(inter.guild.preferred_locale)
        texts = lang["Ticket"]
        guild, user = inter.guild, inter.author
        config = get_config(guild.id)
        category = guild.get_channel(config["ticket_category"] or 0)
        if not isinstance(category, disnake.CategoryChannel):
            return await inter.response.send_message(embed=ticket_error(lang, "notConfigured"), ephemeral=True)

        typeName = texts["panel"]["defaultButton"]
        if typeId:
            rows = Saver.query("SELECT name FROM ticket_types WHERE id = %s AND guildID = %s", (typeId, guild.id))
            if not rows:
                return await inter.response.send_message(embed=ticket_error(lang, "typeGone"), ephemeral=True)
            typeName = rows[0][0]

        for (channelId,) in Saver.query("SELECT channelID FROM tickets WHERE guildID = %s AND ownerID = %s AND open = 1", (guild.id, user.id)) or []:
            existing = guild.get_channel(channelId)
            if existing:
                return await inter.response.send_message(embed=ticket_error(lang, "alreadyOpen", channel=existing.mention), ephemeral=True)
            # The channel was deleted while the bot was offline
            Saver.execute("UPDATE tickets SET open = 0, closedAt = %s WHERE channelID = %s", (int(time.time()), channelId))
        await inter.response.defer(ephemeral=True)

        number = Saver.query("SELECT COALESCE(MAX(number), 0) + 1 FROM tickets WHERE guildID = %s", (guild.id,))[0][0]
        supportRole = guild.get_role(config["support_role"] or 0)
        access = disnake.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, attach_files=True, embed_links=True)
        overwrites = {
            guild.default_role: disnake.PermissionOverwrite(view_channel=False),
            guild.me: disnake.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, manage_channels=True, embed_links=True, attach_files=True),
            user: access,
        }
        if supportRole:
            overwrites[supportRole] = access
        channel = await guild.create_text_channel(
            name=f"ticket-{number:04d}",
            category=category,
            overwrites=overwrites,
            topic=texts["topic"].format(number=f"{number:04d}", type=typeName, user=user, id=user.id),
            reason=f"Ticket #{number:04d} ({user})"
        )
        Saver.execute(
            "INSERT INTO tickets (guildID, number, channelID, ownerID, typeName, createdAt) VALUES (%s, %s, %s, %s, %s, %s)",
            (guild.id, number, channel.id, user.id, typeName, int(time.time()))
        )

        embed = disnake.Embed(
            title=texts["welcome"]["title"].format(number=f"{number:04d}", type=typeName),
            description=texts["welcome"]["description"].format(user=user.mention),
            color=disnake.Color.blurple()
        )
        embed.set_footer(text=texts["welcome"]["footer"])
        closeButton = disnake.ui.Button(style=disnake.ButtonStyle.red, label=texts["closeButton"], emoji="🔒", custom_id=closeId)
        mentions = user.mention + (f" {supportRole.mention}" if supportRole else "")
        await channel.send(content=mentions, embed=embed, components=[closeButton])
        await inter.edit_original_response(content=texts["created"].format(channel=channel.mention, number=f"{number:04d}"))
        Log.log(f"TICKET on {guild.id} #{number} ({typeName}) opened by {user.id} in {channel.id}")

    @commands.Cog.listener()
    async def on_button_click(self, inter: disnake.MessageInteraction):
        customId = inter.component.custom_id or ""
        if not customId.startswith(openPrefix) or not inter.guild:
            return
        try:
            typeId = int(customId[len(openPrefix):] or 0)
            await self.open_ticket(inter, typeId)
        except Exception as e:
            Log.error("Failed to open a ticket")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

def setup(bot):
    bot.add_cog(TicketOpen(bot))
