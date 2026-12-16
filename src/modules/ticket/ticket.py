"""The /ticket command."""

# B008: disnake reads the slash options from commands.Param defaults
# ruff: noqa: B008

import disnake
from disnake.ext import commands

from src.utils.error import error_embed as error
from src.utils.guildconfig import get_config, set_config
from src.utils.hints import GuildInter, option
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.saver import Saver
from src.utils.ticket import (
    MAX_TYPES,
    get_types,
    refresh_panel,
    send_panel,
    ticket_error,
    valid_emoji,
)

GUILD_ONLY = disnake.InteractionContextTypes(guild=True)


class TicketAdmin(commands.Cog):
    """/ticket setup, /ticket panel and /ticket type add|remove|list."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /ticket has been loaded")

    @commands.slash_command(
        name="ticket",
        default_member_permissions=disnake.Permissions(manage_guild=True),
        contexts=GUILD_ONLY,
    )
    async def ticket(self, inter: GuildInter) -> None:
        """Group the /ticket sub commands."""
        pass

    @ticket.sub_command(
        name="setup", description="Configure the tickets and send the panel"
    )
    async def setup_tickets(
        self,
        inter: GuildInter,
        category: disnake.CategoryChannel = option(
            description="Category where the tickets are created"
        ),
        channel: disnake.TextChannel = option(
            description="Channel where the panel is sent"
        ),
        support_role: disnake.Role = option(
            default=None, description="Role that can see and close the tickets"
        ),
    ) -> None:
        """Run /ticket setup: configure the tickets and send the panel."""
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            await inter.response.defer(ephemeral=True)
            set_config(inter.guild.id, "ticket_category", category.id)
            if support_role:
                set_config(inter.guild.id, "support_role", support_role.id)
            message = await send_panel(inter.guild, channel, lang)
            await inter.edit_original_response(
                content=lang["Ticket"]["setupDone"].format(
                    category=category.name, link=message.jump_url
                )
            )
            Log.log(
                f"TICKET on {inter.guild.id} setup: category {category.id}, "
                f"panel {channel.id} by {inter.author.id}"
            )
        except Exception as e:
            Log.error("Failed to execute /ticket setup")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @ticket.sub_command(
        name="panel", description="Send the ticket panel again"
    )
    async def panel(
        self,
        inter: GuildInter,
        channel: disnake.TextChannel = option(
            default=None,
            description="Channel of the panel (default: the configured one)",
        ),
    ) -> None:
        """Run /ticket panel: send the ticket panel again."""
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            config = get_config(inter.guild.id)
            channel = channel or inter.guild.get_channel(
                config["ticket_panel_channel"] or 0
            )
            if not channel or not config["ticket_category"]:
                await inter.response.send_message(
                    embed=ticket_error(lang, "notConfigured"), ephemeral=True
                )
                return
            await inter.response.defer(ephemeral=True)
            message = await send_panel(inter.guild, channel, lang)
            await inter.edit_original_response(
                content=lang["Ticket"]["panelSent"].format(
                    link=message.jump_url
                )
            )
        except Exception as e:
            Log.error("Failed to execute /ticket panel")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @ticket.sub_command_group(name="type")
    async def ticket_type(self, inter: GuildInter) -> None:
        """Group the /ticket type sub commands."""
        pass

    @ticket_type.sub_command(
        name="add",
        description="Add a type of ticket (one button on the panel)",
    )
    async def type_add(
        self,
        inter: GuildInter,
        name: str = option(
            max_length=80,
            description="Name of the type, e.g. Support, Report, Partnership",
        ),
        emoji: str | None = option(
            default=None, max_length=64, description="Emoji of the button"
        ),
        description: str | None = option(
            default=None,
            max_length=100,
            description="Short description shown on the panel",
        ),
    ) -> None:
        """Run /ticket_type add: add a type of ticket (a panel button)."""
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            texts = lang["Ticket"]["types"]
            emoji = emoji.strip() if emoji else None
            if emoji and not valid_emoji(emoji):
                await inter.response.send_message(
                    embed=ticket_error(lang, "invalidEmoji"), ephemeral=True
                )
                return
            types = get_types(inter.guild.id)
            if len(types) >= MAX_TYPES:
                await inter.response.send_message(
                    embed=ticket_error(lang, "tooManyTypes", max=MAX_TYPES),
                    ephemeral=True,
                )
                return
            if any(t[1].lower() == name.lower() for t in types):
                await inter.response.send_message(
                    embed=ticket_error(lang, "typeExists", name=name),
                    ephemeral=True,
                )
                return
            await inter.response.defer(ephemeral=True)

            type_id = Saver.execute(
                "INSERT INTO ticket_types (guildID, name, emoji, "
                "description) VALUES (%s, %s, %s, %s)",
                (inter.guild.id, name, emoji, description),
            )
            if not await refresh_panel(inter.guild):
                Saver.execute(
                    "DELETE FROM ticket_types WHERE id = %s", (type_id,)
                )
                await refresh_panel(inter.guild)
                await inter.edit_original_response(
                    embed=ticket_error(lang, "invalidEmoji")
                )
                return
            await inter.edit_original_response(
                content=texts["added"].format(name=name)
            )
        except Exception as e:
            Log.error("Failed to execute /ticket type add")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @ticket_type.sub_command(
        name="remove", description="Remove a type of ticket"
    )
    async def type_remove(
        self,
        inter: GuildInter,
        name: str = option(description="Name of the type to remove"),
    ) -> None:
        """Run /ticket_type remove: remove a type of ticket."""
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            rows = Saver.query(
                "SELECT id FROM ticket_types WHERE guildID = %s AND name = %s",
                (inter.guild.id, name),
            )
            if not rows:
                await inter.response.send_message(
                    embed=ticket_error(lang, "typeNotFound", name=name),
                    ephemeral=True,
                )
                return
            await inter.response.defer(ephemeral=True)
            Saver.execute(
                "DELETE FROM ticket_types WHERE id = %s", (rows[0][0],)
            )
            await refresh_panel(inter.guild)
            await inter.edit_original_response(
                content=lang["Ticket"]["types"]["removed"].format(name=name)
            )
        except Exception as e:
            Log.error("Failed to execute /ticket type remove")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    # disnake types this decorator with unknown callables
    @type_remove.autocomplete("name")  # pyright: ignore[reportUnknownMemberType]
    async def type_autocomplete(
        self, inter: GuildInter, current: str
    ) -> list[str]:
        """Suggest the ticket types of the guild."""
        return [
            name
            for _, name, _, _ in get_types(inter.guild.id)
            if current.lower() in name.lower()
        ][:25]

    @ticket_type.sub_command(
        name="list", description="Show the types of ticket"
    )
    async def type_list(self, inter: GuildInter) -> None:
        """Run /ticket_type list: show the types of ticket."""
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            texts = lang["Ticket"]["types"]
            types = get_types(inter.guild.id)
            lines = [
                lang["Ticket"]["panel"]["line"].format(
                    emoji=emoji or "🎫",
                    name=name,
                    description=f" — {description}" if description else "",
                )
                for _, name, emoji, description in types
            ]
            embed = disnake.Embed(
                title=texts["title"].format(count=len(types)),
                description="\n".join(lines) if lines else texts["empty"],
                color=disnake.Color.blurple(),
            )
            await inter.response.send_message(embed=embed, ephemeral=True)
        except Exception as e:
            Log.error("Failed to execute /ticket type list")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(TicketAdmin(bot))
