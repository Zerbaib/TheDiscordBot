import disnake
from disnake.ext import commands
from src.utils.error import error_embed as error
from src.utils.guildconfig import get_config, set_config
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.saver import Saver
from src.utils.ticket import get_types, maxTypes, refresh_panel, send_panel, ticket_error, valid_emoji

guildOnly = disnake.InteractionContextTypes(guild=True)


class TicketAdmin(commands.Cog):
    """
    /ticket setup, /ticket panel and /ticket type add|remove|list
    """
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self):
        Log.info('🔩 /ticket has been loaded')

    @commands.slash_command(name="ticket", default_member_permissions=disnake.Permissions(manage_guild=True), contexts=guildOnly)
    async def ticket(self, inter):
        pass

    @ticket.sub_command(name="setup", description="Configure the tickets and send the panel")
    async def setup_tickets(
        self,
        inter: disnake.ApplicationCommandInteraction,
        category: disnake.CategoryChannel = commands.Param(description="Category where the tickets are created"),
        channel: disnake.TextChannel = commands.Param(description="Channel where the panel is sent"),
        support_role: disnake.Role = commands.Param(default=None, description="Role that can see and close the tickets")
    ):
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            await inter.response.defer(ephemeral=True)
            set_config(inter.guild.id, "ticket_category", category.id)
            if support_role:
                set_config(inter.guild.id, "support_role", support_role.id)
            message = await send_panel(inter.guild, channel, lang)
            await inter.edit_original_response(content=lang["Ticket"]["setupDone"].format(category=category.name, link=message.jump_url))
            Log.log(f"TICKET on {inter.guild.id} setup: category {category.id}, panel {channel.id} by {inter.author.id}")
        except Exception as e:
            Log.error("Failed to execute /ticket setup")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @ticket.sub_command(name="panel", description="Send the ticket panel again")
    async def panel(
        self,
        inter: disnake.ApplicationCommandInteraction,
        channel: disnake.TextChannel = commands.Param(default=None, description="Channel of the panel (default: the configured one)")
    ):
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            config = get_config(inter.guild.id)
            channel = channel or inter.guild.get_channel(config["ticket_panel_channel"] or 0)
            if not channel or not config["ticket_category"]:
                return await inter.response.send_message(embed=ticket_error(lang, "notConfigured"), ephemeral=True)
            await inter.response.defer(ephemeral=True)
            message = await send_panel(inter.guild, channel, lang)
            await inter.edit_original_response(content=lang["Ticket"]["panelSent"].format(link=message.jump_url))
        except Exception as e:
            Log.error("Failed to execute /ticket panel")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @ticket.sub_command_group(name="type")
    async def ticket_type(self, inter):
        pass

    @ticket_type.sub_command(name="add", description="Add a type of ticket (one button on the panel)")
    async def type_add(
        self,
        inter: disnake.ApplicationCommandInteraction,
        name: str = commands.Param(max_length=80, description="Name of the type, e.g. Support, Report, Partnership"),
        emoji: str = commands.Param(default=None, max_length=64, description="Emoji of the button"),
        description: str = commands.Param(default=None, max_length=100, description="Short description shown on the panel")
    ):
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            texts = lang["Ticket"]["types"]
            emoji = emoji.strip() if emoji else None
            if emoji and not valid_emoji(emoji):
                return await inter.response.send_message(embed=ticket_error(lang, "invalidEmoji"), ephemeral=True)
            types = get_types(inter.guild.id)
            if len(types) >= maxTypes:
                return await inter.response.send_message(embed=ticket_error(lang, "tooManyTypes", max=maxTypes), ephemeral=True)
            if any(t[1].lower() == name.lower() for t in types):
                return await inter.response.send_message(embed=ticket_error(lang, "typeExists", name=name), ephemeral=True)
            await inter.response.defer(ephemeral=True)

            typeId = Saver.execute(
                "INSERT INTO ticket_types (guildID, name, emoji, description) VALUES (%s, %s, %s, %s)",
                (inter.guild.id, name, emoji, description)
            )
            if not await refresh_panel(inter.guild):
                Saver.execute("DELETE FROM ticket_types WHERE id = %s", (typeId,))
                await refresh_panel(inter.guild)
                return await inter.edit_original_response(embed=ticket_error(lang, "invalidEmoji"))
            await inter.edit_original_response(content=texts["added"].format(name=name))
        except Exception as e:
            Log.error("Failed to execute /ticket type add")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @ticket_type.sub_command(name="remove", description="Remove a type of ticket")
    async def type_remove(
        self,
        inter: disnake.ApplicationCommandInteraction,
        name: str = commands.Param(description="Name of the type to remove")
    ):
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            rows = Saver.query("SELECT id FROM ticket_types WHERE guildID = %s AND name = %s", (inter.guild.id, name))
            if not rows:
                return await inter.response.send_message(embed=ticket_error(lang, "typeNotFound", name=name), ephemeral=True)
            await inter.response.defer(ephemeral=True)
            Saver.execute("DELETE FROM ticket_types WHERE id = %s", (rows[0][0],))
            await refresh_panel(inter.guild)
            await inter.edit_original_response(content=lang["Ticket"]["types"]["removed"].format(name=name))
        except Exception as e:
            Log.error("Failed to execute /ticket type remove")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @type_remove.autocomplete("name")
    async def type_autocomplete(self, inter: disnake.ApplicationCommandInteraction, current: str):
        return [name for _, name, _, _ in get_types(inter.guild.id) if current.lower() in name.lower()][:25]

    @ticket_type.sub_command(name="list", description="Show the types of ticket")
    async def type_list(self, inter: disnake.ApplicationCommandInteraction):
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            texts = lang["Ticket"]["types"]
            types = get_types(inter.guild.id)
            lines = [lang["Ticket"]["panel"]["line"].format(emoji=emoji or "🎫", name=name, description=f" — {description}" if description else "") for _, name, emoji, description in types]
            embed = disnake.Embed(
                title=texts["title"].format(count=len(types)),
                description="\n".join(lines) if lines else texts["empty"],
                color=disnake.Color.blurple()
            )
            await inter.response.send_message(embed=embed, ephemeral=True)
        except Exception as e:
            Log.error("Failed to execute /ticket type list")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

def setup(bot):
    bot.add_cog(TicketAdmin(bot))
