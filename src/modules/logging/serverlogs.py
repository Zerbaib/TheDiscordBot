"""Server logs: messages, members, roles."""

import time

import disnake
from disnake.ext import commands

from src.utils.guildconfig import guild_lang
from src.utils.hints import Lang
from src.utils.logger import Log
from src.utils.modlog import (
    get_log_channel,
    record_manual_sanction,
    send_log,
)

NEW_ACCOUNT_AGE = 7 * 24 * 60 * 60
# An audit log entry older than this (seconds) is about another action
AUDIT_MAX_AGE = 15


def cut(text: str | None, limit: int = 1024) -> str | None:
    """Shorten a text to fit in an embed field."""
    if not text:
        return None
    return text if len(text) <= limit else text[: limit - 3] + "..."


def mention(target: object) -> str:
    """Mention of a channel or a user, its name if it can't be mentioned."""
    value = getattr(target, "mention", None)
    return str(value) if value else str(target)


class ServerLogs(commands.Cog):
    """Cog sending the server logs."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    async def make_embed(
        self,
        guild: disnake.Guild,
        key: str,
        color: disnake.Color,
        **kwargs: object,
    ) -> tuple[disnake.Embed, Lang]:
        """Build a log embed from the lang file."""
        lang = await guild_lang(guild)
        embed = disnake.Embed(
            title=lang["Logs"][key]["title"],
            description=lang["Logs"][key]["description"].format(**kwargs),
            color=color,
        )
        return embed, lang["Logs"]["fields"]

    async def get_audit_entry(
        self,
        guild: disnake.Guild,
        action: disnake.AuditLogAction,
        target_id: int,
        changed: str | None = None,
    ) -> disnake.AuditLogEntry | None:
        """Find who did an action in the audit log.

        Needs the View Audit Log permission. Only recent entries are used,
        an older one would be about another action.

        Args:
            guild (disnake.Guild): the guild
            action (disnake.AuditLogAction): the action to look for
            target_id (int): id of the target of the action
            changed (str): only keep the entries changing this attribute
        """
        try:
            async for entry in guild.audit_logs(limit=5, action=action):
                if (
                    entry.target
                    and entry.target.id == target_id
                    and (changed is None or hasattr(entry.after, changed))
                    and time.time() - entry.created_at.timestamp()
                    < AUDIT_MAX_AGE
                ):
                    return entry
        except disnake.Forbidden:
            pass
        return None

    def by_bot(self, entry: disnake.AuditLogEntry) -> bool:
        """Tell whether an audit log action was done by the bot itself."""
        return entry.user is not None and entry.user.id == self.bot.user.id

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🧰 Server logs have been loaded")

    @commands.Cog.listener()
    async def on_message_delete(self, message: disnake.Message) -> None:
        """Log the message delete event."""
        try:
            if not message.guild or message.author.bot:
                return
            embed, fields = await self.make_embed(
                message.guild,
                "messageDelete",
                disnake.Color.red(),
                author=message.author.mention,
                channel=mention(message.channel),
            )
            embed.set_author(
                name=str(message.author),
                icon_url=message.author.display_avatar.url,
            )
            embed.add_field(
                name=fields["content"],
                value=cut(message.content) or fields["none"],
                inline=False,
            )
            if message.attachments:
                embed.add_field(
                    name=fields["attachments"],
                    value=cut(
                        "\n".join(a.filename for a in message.attachments)
                    ),
                    inline=False,
                )
            embed.set_footer(
                text=f"User ID: {message.author.id} | Message ID: {message.id}"
            )
            await send_log(message.guild, embed)
        except Exception as e:
            Log.warn("Failed to log message delete")
            Log.warn(e)

    @commands.Cog.listener()
    async def on_message_edit(
        self, before: disnake.Message, after: disnake.Message
    ) -> None:
        """Log the message edit event."""
        try:
            if (
                not after.guild
                or after.author.bot
                or before.content == after.content
            ):
                return
            embed, fields = await self.make_embed(
                after.guild,
                "messageEdit",
                disnake.Color.blurple(),
                author=after.author.mention,
                channel=mention(after.channel),
                url=after.jump_url,
            )
            embed.set_author(
                name=str(after.author),
                icon_url=after.author.display_avatar.url,
            )
            embed.add_field(
                name=fields["before"],
                value=cut(before.content) or fields["none"],
                inline=False,
            )
            embed.add_field(
                name=fields["after"],
                value=cut(after.content) or fields["none"],
                inline=False,
            )
            embed.set_footer(
                text=f"User ID: {after.author.id} | Message ID: {after.id}"
            )
            await send_log(after.guild, embed)
        except Exception as e:
            Log.warn("Failed to log message edit")
            Log.warn(e)

    @commands.Cog.listener()
    async def on_member_join(self, member: disnake.Member) -> None:
        """Log the member join event."""
        try:
            created = int(member.created_at.timestamp())
            embed, fields = await self.make_embed(
                member.guild,
                "memberJoin",
                disnake.Color.green(),
                member=member.mention,
                tag=str(member),
                created=created,
                count=member.guild.member_count,
            )
            embed.set_thumbnail(url=member.display_avatar.url)
            if time.time() - created < NEW_ACCOUNT_AGE:
                embed.add_field(
                    name="⚠️", value=fields["newAccount"], inline=False
                )
            embed.set_footer(text=f"User ID: {member.id}")
            await send_log(member.guild, embed)
        except Exception as e:
            Log.warn("Failed to log member join")
            Log.warn(e)

    @commands.Cog.listener()
    async def on_member_remove(self, member: disnake.Member) -> None:
        """Log the member remove event."""
        try:
            joined = (
                int(member.joined_at.timestamp())
                if member.joined_at
                else int(time.time())
            )
            embed, fields = await self.make_embed(
                member.guild,
                "memberLeave",
                disnake.Color.dark_red(),
                member=member.mention,
                tag=str(member),
                joined=joined,
                count=member.guild.member_count,
            )
            embed.set_thumbnail(url=member.display_avatar.url)
            roles = [
                role.mention
                for role in reversed(member.roles)
                if not role.is_default()
            ]
            if roles:
                embed.add_field(
                    name=fields["roles"],
                    value=cut(" ".join(roles)),
                    inline=False,
                )
            embed.set_footer(text=f"User ID: {member.id}")
            await send_log(member.guild, embed)
            # Kicks done with /kick are already saved with their case number
            entry = await self.get_audit_entry(
                member.guild, disnake.AuditLogAction.kick, member.id
            )
            if entry and not self.by_bot(entry):
                await record_manual_sanction(
                    member.guild, member, entry, "kick"
                )
        except Exception as e:
            Log.warn("Failed to log member remove")
            Log.warn(e)

    @commands.Cog.listener()
    async def on_member_update(
        self, before: disnake.Member, after: disnake.Member
    ) -> None:
        """Log the member update event."""
        try:
            guild = after.guild
            if before.nick != after.nick:
                embed, fields = await self.make_embed(
                    guild,
                    "nickname",
                    disnake.Color.blurple(),
                    member=after.mention,
                )
                embed.add_field(
                    name=fields["before"],
                    value=before.nick or fields["none"],
                    inline=True,
                )
                embed.add_field(
                    name=fields["after"],
                    value=after.nick or fields["none"],
                    inline=True,
                )
                embed.set_footer(text=f"User ID: {after.id}")
                await send_log(guild, embed)

            added = [role for role in after.roles if role not in before.roles]
            removed = [
                role for role in before.roles if role not in after.roles
            ]
            if added or removed:
                embed, fields = await self.make_embed(
                    guild,
                    "roles",
                    disnake.Color.blurple(),
                    member=after.mention,
                )
                if added:
                    embed.add_field(
                        name=fields["added"],
                        value=cut(" ".join(r.mention for r in added)),
                        inline=False,
                    )
                if removed:
                    embed.add_field(
                        name=fields["removed"],
                        value=cut(" ".join(r.mention for r in removed)),
                        inline=False,
                    )
                entry = await self.get_audit_entry(
                    guild, disnake.AuditLogAction.member_role_update, after.id
                )
                if entry:
                    embed.add_field(
                        name=fields["by"],
                        value=mention(entry.user),
                        inline=False,
                    )
                embed.set_footer(text=f"User ID: {after.id}")
                await send_log(guild, embed)

            if before.current_timeout != after.current_timeout:
                await self.log_timeout(after)
        except Exception as e:
            Log.warn("Failed to log member update")
            Log.warn(e)

    async def log_timeout(self, member: disnake.Member) -> None:
        """Save and log a timeout given or removed without the bot.

        Timeouts given with /timeout or by an auto-sanction are done by
        the bot and already saved with their case number.
        """
        entry = await self.get_audit_entry(
            member.guild,
            disnake.AuditLogAction.member_update,
            member.id,
            changed="timeout",
        )
        if not entry or self.by_bot(entry):
            return
        until = member.current_timeout
        if until is None:
            await record_manual_sanction(
                member.guild, member, entry, "untimeout"
            )
            return
        seconds = max(int(until.timestamp() - time.time()), 1)
        await record_manual_sanction(
            member.guild, member, entry, "timeout", seconds
        )

    @commands.Cog.listener()
    async def on_member_ban(
        self, guild: disnake.Guild, user: disnake.User
    ) -> None:
        """Log the member ban event."""
        try:
            entry = await self.get_audit_entry(
                guild, disnake.AuditLogAction.ban, user.id
            )
            # Bans done with /ban are already logged with their case number
            if entry and self.by_bot(entry):
                return
            if entry and await record_manual_sanction(
                guild, user, entry, "ban"
            ):
                return
            embed, fields = await self.make_embed(
                guild,
                "ban",
                disnake.Color.red(),
                user=user.mention,
                tag=str(user),
            )
            embed.set_thumbnail(url=user.display_avatar.url)
            if entry:
                embed.add_field(
                    name=fields["by"], value=mention(entry.user), inline=False
                )
                embed.add_field(
                    name=fields["reason"],
                    value=entry.reason or fields["none"],
                    inline=False,
                )
            embed.set_footer(text=f"User ID: {user.id}")
            await send_log(guild, embed)
        except Exception as e:
            Log.warn("Failed to log member ban")
            Log.warn(e)

    @commands.Cog.listener()
    async def on_member_unban(
        self, guild: disnake.Guild, user: disnake.User
    ) -> None:
        """Log the member unban event."""
        try:
            entry = await self.get_audit_entry(
                guild, disnake.AuditLogAction.unban, user.id
            )
            if entry and self.by_bot(entry):
                return
            if entry and await record_manual_sanction(
                guild, user, entry, "unban"
            ):
                return
            embed, fields = await self.make_embed(
                guild,
                "unban",
                disnake.Color.green(),
                user=user.mention,
                tag=str(user),
            )
            if entry:
                embed.add_field(
                    name=fields["by"], value=mention(entry.user), inline=False
                )
            embed.set_footer(text=f"User ID: {user.id}")
            await send_log(guild, embed)
        except Exception as e:
            Log.warn("Failed to log member unban")
            Log.warn(e)

    @commands.Cog.listener()
    async def on_guild_channel_create(
        self, channel: disnake.abc.GuildChannel
    ) -> None:
        """Log the guild channel create event."""
        try:
            embed, fields = await self.make_embed(
                channel.guild,
                "channelCreate",
                disnake.Color.green(),
                channel=channel.mention,
                name=channel.name,
            )
            entry = await self.get_audit_entry(
                channel.guild,
                disnake.AuditLogAction.channel_create,
                channel.id,
            )
            if entry:
                embed.add_field(
                    name=fields["by"], value=mention(entry.user), inline=False
                )
            await send_log(channel.guild, embed)
        except Exception as e:
            Log.warn("Failed to log channel create")
            Log.warn(e)

    @commands.Cog.listener()
    async def on_guild_channel_delete(
        self, channel: disnake.abc.GuildChannel
    ) -> None:
        """Log the guild channel delete event."""
        try:
            # No log channel (or the log channel itself was deleted):
            # skip the audit log request
            if await get_log_channel(channel.guild) is None:
                return
            embed, fields = await self.make_embed(
                channel.guild,
                "channelDelete",
                disnake.Color.red(),
                name=channel.name,
            )
            entry = await self.get_audit_entry(
                channel.guild,
                disnake.AuditLogAction.channel_delete,
                channel.id,
            )
            if entry:
                embed.add_field(
                    name=fields["by"], value=mention(entry.user), inline=False
                )
            await send_log(channel.guild, embed)
        except Exception as e:
            Log.warn("Failed to log channel delete")
            Log.warn(e)

    @commands.Cog.listener()
    async def on_guild_role_create(self, role: disnake.Role) -> None:
        """Log the guild role create event."""
        try:
            embed, fields = await self.make_embed(
                role.guild,
                "roleCreate",
                disnake.Color.green(),
                role=role.mention,
                name=role.name,
            )
            entry = await self.get_audit_entry(
                role.guild, disnake.AuditLogAction.role_create, role.id
            )
            if entry:
                embed.add_field(
                    name=fields["by"], value=mention(entry.user), inline=False
                )
            await send_log(role.guild, embed)
        except Exception as e:
            Log.warn("Failed to log role create")
            Log.warn(e)

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: disnake.Role) -> None:
        """Log the guild role delete event."""
        try:
            embed, fields = await self.make_embed(
                role.guild, "roleDelete", disnake.Color.red(), name=role.name
            )
            entry = await self.get_audit_entry(
                role.guild, disnake.AuditLogAction.role_delete, role.id
            )
            if entry:
                embed.add_field(
                    name=fields["by"], value=mention(entry.user), inline=False
                )
            await send_log(role.guild, embed)
        except Exception as e:
            Log.warn("Failed to log role delete")
            Log.warn(e)

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: disnake.Member,
        before: disnake.VoiceState,
        after: disnake.VoiceState,
    ) -> None:
        """Handle a voice state change."""
        try:
            if member.bot or before.channel == after.channel:
                return
            if before.channel is None:
                embed, _ = await self.make_embed(
                    member.guild,
                    "voiceJoin",
                    disnake.Color.green(),
                    member=member.mention,
                    channel=mention(after.channel),
                )
            elif after.channel is None:
                embed, _ = await self.make_embed(
                    member.guild,
                    "voiceLeave",
                    disnake.Color.dark_red(),
                    member=member.mention,
                    channel=mention(before.channel),
                )
            else:
                embed, _ = await self.make_embed(
                    member.guild,
                    "voiceMove",
                    disnake.Color.blurple(),
                    member=member.mention,
                    before=mention(before.channel),
                    after=mention(after.channel),
                )
            embed.set_footer(text=f"User ID: {member.id}")
            await send_log(member.guild, embed)
        except Exception as e:
            Log.warn("Failed to log voice state")
            Log.warn(e)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(ServerLogs(bot))
