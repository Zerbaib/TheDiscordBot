"""The /rolepanel command: members pick their roles with buttons."""
# B008: disnake reads the slash options from commands.Param defaults
# ruff: noqa: B008

import contextlib

import disnake
from disnake.ext import commands

from src.utils.error import error_embed, report_error
from src.utils.guildconfig import guild_lang, text_channel
from src.utils.hints import GuildInter, Lang, MessageInter, Row, option
from src.utils.locks import KeyedLock
from src.utils.logger import Log
from src.utils.saver import Saver
from src.utils.ticket import valid_emoji

# Fixed custom_ids: the buttons keep working after a restart
ROLE_PREFIX = "rolepanel:"
MAX_ROLES = 25
MAX_LABEL_LENGTH = 80
MAX_TITLE_LENGTH = 200
MAX_DESCRIPTION_LENGTH = 2000

# A role with one of these permissions is never given by a button
STAFF_PERMISSIONS = disnake.Permissions(
    administrator=True,
    ban_members=True,
    deafen_members=True,
    kick_members=True,
    manage_channels=True,
    manage_emojis=True,
    manage_events=True,
    manage_guild=True,
    manage_messages=True,
    manage_nicknames=True,
    manage_roles=True,
    manage_threads=True,
    manage_webhooks=True,
    mention_everyone=True,
    moderate_members=True,
    move_members=True,
    mute_members=True,
    view_audit_log=True,
)


def role_problem(role: disnake.Role) -> str | None:
    """Tell why a button can't give a role.

    Returns:
        str: the error key in lang["RolePanel"]["errors"], None if it can
    """
    if role.is_default() or role.managed:
        return "notAssignable"
    if not role.is_assignable():
        return "aboveBot"
    if role.permissions.value & STAFF_PERMISSIONS.value:
        return "staffRole"
    return None


def role_buttons(roles: list[Row]) -> list[disnake.ui.Button[None]]:
    """Build one button per role, from rows (role id, label, emoji)."""
    return [
        disnake.ui.Button(
            label=label,
            emoji=emoji,
            style=disnake.ButtonStyle.secondary,
            custom_id=f"{ROLE_PREFIX}{role_id}",
        )
        for role_id, label, emoji in roles
    ]


async def get_roles(panel_id: int) -> list[Row]:
    """Get the roles of a panel, as rows (role id, label, emoji)."""
    return await Saver.query(
        "SELECT roleID, label, emoji FROM role_panel_roles "
        "WHERE panelID = %s ORDER BY id",
        (panel_id,),
    )


async def forget_panel(panel_id: int) -> None:
    """Delete a panel from the database."""
    await Saver.execute(
        "DELETE FROM role_panel_roles WHERE panelID = %s", (panel_id,)
    )
    await Saver.execute("DELETE FROM role_panels WHERE id = %s", (panel_id,))


async def find_message(
    guild: disnake.Guild, panel_id: int
) -> disnake.PartialMessage | None:
    """Get the message of a panel of the guild."""
    rows = await Saver.query(
        "SELECT channelID, messageID FROM role_panels "
        "WHERE id = %s AND guildID = %s",
        (panel_id, guild.id),
    )
    channel = text_channel(guild, rows[0][0]) if rows else None
    return channel.get_partial_message(rows[0][1]) if channel else None


class RolePanel(commands.Cog):
    """Cog of the /rolepanel command and of the role buttons."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot
        # Two changes of a panel at once must not lose a button
        self.locks = KeyedLock()

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /rolepanel has been loaded")

    @staticmethod
    async def answer(
        inter: GuildInter, texts: Lang, key: str, **values: object
    ) -> None:
        """Answer with a text of the errors, or of the done actions."""
        failed = key in texts["errors"]
        text = texts["errors"][key] if failed else texts["done"][key]
        await inter.edit_original_response(
            embed=disnake.Embed(
                title=texts["title"],
                description=text.format(**values),
                color=disnake.Color.red() if failed else disnake.Color.green(),
            )
        )

    @staticmethod
    async def edit_buttons(
        message: disnake.PartialMessage, panel_id: int, roles: list[Row]
    ) -> str | None:
        """Show the buttons of a panel.

        Returns:
            str: the error key in lang["RolePanel"]["errors"], None if done
        """
        try:
            await message.edit(components=role_buttons(roles))
        except disnake.NotFound:
            await forget_panel(panel_id)
            return "notFound"
        except disnake.Forbidden:
            return "forbidden"
        except disnake.HTTPException as e:
            # Most of the time an emoji that Discord does not know
            Log.warn(f"ROLE PANEL {panel_id}: buttons refused")
            Log.warn(e)
            return "refused"
        return None

    @commands.slash_command(
        name="rolepanel",
        default_member_permissions=disnake.Permissions(manage_roles=True),
        contexts=disnake.InteractionContextTypes(guild=True),
    )
    async def rolepanel(self, inter: GuildInter) -> None:
        """Group the /rolepanel sub commands."""
        await inter.response.defer(ephemeral=True)

    @rolepanel.sub_command(
        name="create", description="Send a panel of role buttons here"
    )
    async def create(
        self,
        inter: GuildInter,
        title: str = option(
            max_length=MAX_TITLE_LENGTH, description="Title of the panel"
        ),
        description: str = option(
            default=None,
            max_length=MAX_DESCRIPTION_LENGTH,
            description="Text of the panel",
        ),
    ) -> None:
        """Run /rolepanel create: send a panel in this channel."""
        texts = (await guild_lang(inter.guild))["RolePanel"]
        channel = text_channel(inter.guild, inter.channel.id)
        if not channel:
            await self.answer(inter, texts, "notText")
            return
        embed = disnake.Embed(
            title=title,
            description=description or texts["defaultDescription"],
            color=disnake.Color.blurple(),
        )
        try:
            message = await channel.send(embed=embed)
        except disnake.Forbidden:
            await self.answer(inter, texts, "forbidden")
            return
        panel_id = await Saver.execute(
            "INSERT INTO role_panels (guildID, channelID, messageID) "
            "VALUES (%s, %s, %s)",
            (inter.guild.id, channel.id, message.id),
        )
        if not panel_id:
            await message.delete()
            await self.answer(inter, texts, "notSaved")
            return
        # The number is what the other sub commands ask for
        embed.set_footer(text=texts["footer"].format(id=panel_id))
        await message.edit(embed=embed)
        await self.answer(inter, texts, "create", id=panel_id)
        Log.log(
            f"ROLE PANEL on {inter.guild.id} [+] {panel_id} "
            f"by {inter.author.id}"
        )

    @rolepanel.sub_command(name="add", description="Add a role to a panel")
    async def add(
        self,
        inter: GuildInter,
        panel: int = option(
            min_value=1, description="Number at the bottom of the panel"
        ),
        role: disnake.Role = option(description="Role to give"),
        label: str = option(
            default=None,
            max_length=MAX_LABEL_LENGTH,
            description="Text of the button (default: name of the role)",
        ),
        emoji: str = option(default=None, description="Emoji of the button"),
    ) -> None:
        """Run /rolepanel add: add a role to a panel."""
        texts = (await guild_lang(inter.guild))["RolePanel"]
        problem = role_problem(role)
        if (
            not problem
            and inter.author.id != inter.guild.owner_id
            and role >= inter.author.top_role
        ):
            problem = "aboveAuthor"
        if not problem and emoji and not valid_emoji(emoji):
            problem = "refused"
        if problem:
            await self.answer(inter, texts, problem, role=role.mention)
            return
        async with self.locks.hold((inter.guild.id, panel)):
            key = await self.add_role(
                inter.guild,
                panel,
                (role.id, label or role.name[:MAX_LABEL_LENGTH], emoji),
            )
        await self.answer(
            inter, texts, key, role=role.mention, id=panel, max=MAX_ROLES
        )

    async def add_role(
        self, guild: disnake.Guild, panel_id: int, new: Row
    ) -> str:
        """Add a role (role id, label, emoji), return the key of the answer."""
        message = await find_message(guild, panel_id)
        if not message:
            return "notFound"
        roles = await get_roles(panel_id)
        if any(row[0] == new[0] for row in roles):
            return "alreadyAdded"
        if len(roles) >= MAX_ROLES:
            return "tooMany"
        # Shown first: a button refused by Discord is not saved
        error = await self.edit_buttons(message, panel_id, [*roles, new])
        if error:
            return error
        await Saver.execute(
            "INSERT INTO role_panel_roles (panelID, roleID, label, emoji) "
            "VALUES (%s, %s, %s, %s)",
            (panel_id, *new),
        )
        return "add"

    async def remove_role(
        self, guild: disnake.Guild, panel_id: int, role_id: int
    ) -> str:
        """Remove a role from a panel, return the key of the answer."""
        message = await find_message(guild, panel_id)
        if not message:
            return "notFound"
        roles = await get_roles(panel_id)
        kept = [row for row in roles if row[0] != role_id]
        if len(kept) == len(roles):
            return "notInPanel"
        # Saved first: the button does nothing any more even if it stays
        await Saver.execute(
            "DELETE FROM role_panel_roles WHERE panelID = %s AND roleID = %s",
            (panel_id, role_id),
        )
        return await self.edit_buttons(message, panel_id, kept) or "remove"

    @rolepanel.sub_command(
        name="remove", description="Remove a role from a panel"
    )
    async def remove(
        self,
        inter: GuildInter,
        panel: int = option(
            min_value=1, description="Number at the bottom of the panel"
        ),
        role: disnake.Role = option(description="Role to remove"),
    ) -> None:
        """Run /rolepanel remove: remove a role from a panel."""
        texts = (await guild_lang(inter.guild))["RolePanel"]
        async with self.locks.hold((inter.guild.id, panel)):
            key = await self.remove_role(inter.guild, panel, role.id)
        await self.answer(inter, texts, key, role=role.mention, id=panel)

    @rolepanel.sub_command(name="delete", description="Delete a panel")
    async def delete(
        self,
        inter: GuildInter,
        panel: int = option(
            min_value=1, description="Number at the bottom of the panel"
        ),
    ) -> None:
        """Run /rolepanel delete: delete a panel, the members keep roles."""
        texts = (await guild_lang(inter.guild))["RolePanel"]
        if not await Saver.query(
            "SELECT 1 FROM role_panels WHERE id = %s AND guildID = %s",
            (panel, inter.guild.id),
        ):
            await self.answer(inter, texts, "notFound", id=panel)
            return
        async with self.locks.hold((inter.guild.id, panel)):
            message = await find_message(inter.guild, panel)
            if message:
                # Already deleted by hand
                with contextlib.suppress(disnake.NotFound):
                    await message.delete()
            await forget_panel(panel)
        await self.answer(inter, texts, "delete", id=panel)
        Log.log(
            f"ROLE PANEL on {inter.guild.id} [-] {panel} by {inter.author.id}"
        )

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: disnake.Role) -> None:
        """Remove the buttons of a deleted role."""
        try:
            rows = await Saver.query(
                "SELECT panelID FROM role_panel_roles WHERE roleID = %s",
                (role.id,),
            )
            for (panel_id,) in rows:
                async with self.locks.hold((role.guild.id, panel_id)):
                    await self.remove_role(role.guild, panel_id, role.id)
        except Exception as e:
            Log.error("Failed to remove a deleted role from the panels")
            Log.error(e)

    @commands.Cog.listener()
    async def on_button_click(self, inter: MessageInter) -> None:
        """Give or take the role of the button."""
        custom_id = inter.component.custom_id or ""
        if (
            not custom_id.startswith(ROLE_PREFIX)
            or not inter.guild
            or not isinstance(inter.author, disnake.Member)
        ):
            return
        await inter.response.defer(ephemeral=True, with_message=True)
        lang = await guild_lang(inter.guild)
        texts = lang["RolePanel"]
        role_id = int(custom_id.removeprefix(ROLE_PREFIX))
        try:
            key = await self.toggle(inter.author, inter.message.id, role_id)
        except disnake.Forbidden:
            key = "forbidden"
        except Exception as e:
            code = report_error("role button", e)
            await inter.edit_original_response(embed=error_embed(lang, code))
            return
        text = texts["errors"].get(key) or texts["done"][key]
        await inter.edit_original_response(text.format(role=f"<@&{role_id}>"))

    @staticmethod
    async def toggle(
        member: disnake.Member, message_id: int, role_id: int
    ) -> str:
        """Give or take a role, return the key of the answer."""
        role = member.guild.get_role(role_id)
        if not role or not await Saver.query(
            "SELECT 1 FROM role_panel_roles r JOIN role_panels p "
            "ON p.id = r.panelID WHERE p.messageID = %s AND r.roleID = %s",
            (message_id, role_id),
        ):
            return "notInPanel"
        # Checked again: the role may have changed since it was added
        problem = role_problem(role)
        if problem:
            return problem
        if role in member.roles:
            await member.remove_roles(role, reason="Role panel")
            return "taken"
        await member.add_roles(role, reason="Role panel")
        return "given"


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(RolePanel(bot))
