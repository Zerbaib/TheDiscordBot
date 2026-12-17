"""Open a ticket from the panel."""

import time

import disnake
from disnake.ext import commands

from src.utils.error import error_embed as error
from src.utils.guildconfig import get_config
from src.utils.hints import Lang, MessageInter, Row
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.saver import Saver
from src.utils.ticket import CLOSE_ID, OPEN_PREFIX, ticket_error


async def ticket_type(guild_id: int, type_id: int, default: str) -> str | None:
    """Name of a ticket type, None if it was deleted."""
    if not type_id:
        return default
    rows = await Saver.query(
        "SELECT name FROM ticket_types WHERE id = %s AND guildID = %s",
        (type_id, guild_id),
    )
    return rows[0][0] if rows else None


async def open_channel(
    guild: disnake.Guild, user_id: int
) -> disnake.abc.GuildChannel | None:
    """Channel of the ticket already opened by a member, if any."""
    rows = await Saver.query(
        "SELECT channelID FROM tickets "
        "WHERE guildID = %s AND ownerID = %s AND open = 1",
        (guild.id, user_id),
    )
    for (channel_id,) in rows or []:
        channel = guild.get_channel(channel_id)
        if channel:
            return channel
        # The channel was deleted while the bot was offline
        await Saver.execute(
            "UPDATE tickets SET open = 0, closedAt = %s WHERE channelID = %s",
            (int(time.time()), channel_id),
        )
    return None


def ticket_overwrites(
    guild: disnake.Guild,
    user: disnake.Member,
    support_role: disnake.Role | None,
) -> dict[disnake.Role | disnake.Member, disnake.PermissionOverwrite]:
    """Permissions of the ticket channel: the author, the staff and the bot."""
    access = disnake.PermissionOverwrite(
        view_channel=True,
        send_messages=True,
        read_message_history=True,
        attach_files=True,
        embed_links=True,
    )
    overwrites: dict[
        disnake.Role | disnake.Member, disnake.PermissionOverwrite
    ] = {
        guild.default_role: disnake.PermissionOverwrite(view_channel=False),
        guild.me: disnake.PermissionOverwrite(
            view_channel=True,
            send_messages=True,
            read_message_history=True,
            manage_channels=True,
            embed_links=True,
            attach_files=True,
        ),
        user: access,
    }
    if support_role:
        overwrites[support_role] = access
    return overwrites


def welcome_embed(
    texts: Lang, user: disnake.Member, ticket: Row
) -> disnake.Embed:
    """First message of a ticket, ticket is (number, type name)."""
    number, type_name = ticket
    embed = disnake.Embed(
        title=texts["welcome"]["title"].format(number=number, type=type_name),
        description=texts["welcome"]["description"].format(user=user.mention),
        color=disnake.Color.blurple(),
    )
    embed.set_footer(text=texts["welcome"]["footer"])
    return embed


class TicketOpen(commands.Cog):
    """Panel buttons: create the ticket channel with an incremented number."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🧰 Ticket opening has been loaded")

    @staticmethod
    async def check_request(
        inter: MessageInter, lang: Lang, type_id: int
    ) -> tuple[disnake.CategoryChannel, str] | None:
        """Get (category, type name) of a new ticket.

        Answers with the error when the ticket can't be opened.
        """
        guild = inter.guild
        if not guild:
            return None
        category = guild.get_channel(
            (await get_config(guild.id))["ticket_category"] or 0
        )
        type_name = await ticket_type(
            guild.id, type_id, lang["Ticket"]["panel"]["defaultButton"]
        )
        existing = await open_channel(guild, inter.author.id)
        if not isinstance(category, disnake.CategoryChannel):
            error_embed = ticket_error(lang, "notConfigured")
        elif type_name is None:
            error_embed = ticket_error(lang, "typeGone")
        elif existing:
            error_embed = ticket_error(
                lang, "alreadyOpen", channel=existing.mention
            )
        else:
            return category, type_name
        await inter.response.send_message(embed=error_embed, ephemeral=True)
        return None

    async def open_ticket(self, inter: MessageInter, type_id: int) -> None:
        """Create the ticket channel of a member."""
        guild, user = inter.guild, inter.author
        if not guild or not isinstance(user, disnake.Member):
            return
        lang = get_language_file(guild.preferred_locale)
        texts = lang["Ticket"]
        request = await self.check_request(inter, lang, type_id)
        if not request:
            return
        category, type_name = request
        await inter.response.defer(ephemeral=True)

        number = (
            await Saver.query(
                "SELECT COALESCE(MAX(number), 0) + 1 FROM tickets "
                "WHERE guildID = %s",
                (guild.id,),
            )
        )[0][0]
        support_role = guild.get_role(
            (await get_config(guild.id))["support_role"] or 0
        )
        channel = await guild.create_text_channel(
            name=f"ticket-{number:04d}",
            category=category,
            overwrites=ticket_overwrites(guild, user, support_role),
            topic=texts["topic"].format(
                number=f"{number:04d}", type=type_name, user=user, id=user.id
            ),
            reason=f"Ticket #{number:04d} ({user})",
        )
        await Saver.execute(
            "INSERT INTO tickets (guildID, number, channelID, ownerID, "
            "typeName, createdAt) VALUES (%s, %s, %s, %s, %s, %s)",
            (
                guild.id,
                number,
                channel.id,
                user.id,
                type_name,
                int(time.time()),
            ),
        )
        close_button = disnake.ui.Button(
            style=disnake.ButtonStyle.red,
            label=texts["closeButton"],
            emoji="🔒",
            custom_id=CLOSE_ID,
        )
        await channel.send(
            content=" ".join(
                role.mention for role in (user, support_role) if role
            ),
            embed=welcome_embed(texts, user, (f"{number:04d}", type_name)),
            components=[close_button],
        )
        await inter.edit_original_response(
            content=texts["created"].format(
                channel=channel.mention, number=f"{number:04d}"
            )
        )
        Log.log(
            f"TICKET on {guild.id} #{number} ({type_name}) "
            f"opened by {user.id} in {channel.id}"
        )

    @commands.Cog.listener()
    async def on_button_click(self, inter: MessageInter) -> None:
        """Handle a click on a button."""
        custom_id = inter.component.custom_id or ""
        if not custom_id.startswith(OPEN_PREFIX) or not inter.guild:
            return
        try:
            type_id = int(custom_id[len(OPEN_PREFIX) :] or 0)
            await self.open_ticket(inter, type_id)
        except Exception as e:
            Log.error("Failed to open a ticket")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(TicketOpen(bot))
