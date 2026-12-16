"""The /timeout, /untimeout, /kick, /ban, /softban and /unban commands."""

# B008: disnake reads the slash options from commands.Param defaults
# ruff: noqa: B008

import time
from datetime import timedelta

import disnake
from disnake.ext import commands, tasks

from src.utils.duration import parse_duration
from src.utils.error import error_embed as error
from src.utils.hints import GuildInter, option
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.modlog import (
    MAX_TIMEOUT,
    Sanction,
    add_sanction,
    check_target,
    dm_sanction,
    finish_sanction,
    log_sanction,
    mod_error,
)
from src.utils.saver import Saver

GUILD_ONLY = disnake.InteractionContextTypes(guild=True)
DELETE_CHOICES = {"Last hour": 1, "Last 24 hours": 24, "Last 7 days": 168}


class Sanctions(commands.Cog):
    """Cog of the timeout, kick and ban commands."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    def cog_unload(self) -> None:
        """Stop the temporary ban loop."""
        self.check_tempbans.cancel()

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info(
            "🔩 /timeout /untimeout /kick /softban /ban /unban have been "
            "loaded"
        )
        # on_ready fires again on reconnect: only start the loop once
        if not self.check_tempbans.is_running():
            self.check_tempbans.start()

    @commands.slash_command(
        name="timeout",
        description="Timeout a member",
        default_member_permissions=disnake.Permissions(moderate_members=True),
        contexts=GUILD_ONLY,
    )
    async def timeout(
        self,
        inter: GuildInter,
        member: disnake.Member = option(description="Member to timeout"),
        duration: str = option(
            description="Duration, e.g. 10m, 2h, 1d12h (max 28d)"
        ),
        reason: str = option(
            default=None, max_length=512, description="Reason of the timeout"
        ),
    ) -> None:
        """Run /timeout: timeout a member."""
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            reason = reason or lang["Moderation"]["noReason"]
            error_key = check_target(inter, member)
            if error_key:
                await inter.response.send_message(
                    embed=mod_error(lang, error_key), ephemeral=True
                )
                return
            seconds = parse_duration(duration)
            if not seconds:
                await inter.response.send_message(
                    embed=mod_error(lang, "invalidDuration"), ephemeral=True
                )
                return
            if seconds > MAX_TIMEOUT:
                await inter.response.send_message(
                    embed=mod_error(lang, "tooLong"), ephemeral=True
                )
                return
            await inter.response.defer()

            sanction = Sanction(
                inter.guild, member, inter.author, "timeout", reason, seconds
            )
            await member.timeout(
                duration=seconds, reason=sanction.audit_reason
            )
            await dm_sanction(sanction)
            await finish_sanction(inter, lang, sanction)
        except Exception as e:
            Log.error("Failed to execute /timeout")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @commands.slash_command(
        name="untimeout",
        description="Remove the timeout of a member",
        default_member_permissions=disnake.Permissions(moderate_members=True),
        contexts=GUILD_ONLY,
    )
    async def untimeout(
        self,
        inter: GuildInter,
        member: disnake.Member = option(description="Member to untimeout"),
        reason: str = option(
            default=None, max_length=512, description="Reason"
        ),
    ) -> None:
        """Run /untimeout: remove the timeout of a member."""
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            reason = reason or lang["Moderation"]["noReason"]
            if not member.current_timeout:
                await inter.response.send_message(
                    embed=mod_error(lang, "notTimedOut"), ephemeral=True
                )
                return
            await inter.response.defer()

            sanction = Sanction(
                inter.guild, member, inter.author, "untimeout", reason
            )
            await member.timeout(duration=None, reason=sanction.audit_reason)
            await finish_sanction(inter, lang, sanction)
        except Exception as e:
            Log.error("Failed to execute /untimeout")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @commands.slash_command(
        name="kick",
        description="Kick a member",
        default_member_permissions=disnake.Permissions(kick_members=True),
        contexts=GUILD_ONLY,
    )
    async def kick(
        self,
        inter: GuildInter,
        member: disnake.Member = option(description="Member to kick"),
        reason: str = option(
            default=None, max_length=512, description="Reason of the kick"
        ),
    ) -> None:
        """Run /kick: kick a member."""
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            reason = reason or lang["Moderation"]["noReason"]
            error_key = check_target(inter, member)
            if error_key:
                await inter.response.send_message(
                    embed=mod_error(lang, error_key), ephemeral=True
                )
                return
            await inter.response.defer()

            sanction = Sanction(
                inter.guild, member, inter.author, "kick", reason
            )
            # DM before the kick: the bot can't reach the member once they left
            await dm_sanction(sanction)
            await member.kick(reason=sanction.audit_reason)
            await finish_sanction(inter, lang, sanction)
        except Exception as e:
            Log.error("Failed to execute /kick")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @commands.slash_command(
        name="ban",
        description="Ban a user (temporarily if a duration is given)",
        default_member_permissions=disnake.Permissions(ban_members=True),
        contexts=GUILD_ONLY,
    )
    async def ban(  # noqa: PLR0913, PLR0917 - one parameter per option
        self,
        inter: GuildInter,
        user: disnake.User = option(description="User to ban"),
        duration: str = option(
            default=None,
            description="Duration of a temporary ban, e.g. 1d, 1w "
            "(empty = permanent)",
        ),
        delete_messages: int = option(
            default=0,
            choices={"Nothing": 0, **DELETE_CHOICES},
            description="Delete the recent messages of the user",
        ),
        reason: str = option(
            default=None, max_length=512, description="Reason of the ban"
        ),
    ) -> None:
        """Run /ban: ban a user (temporarily if a duration is given)."""
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            reason = reason or lang["Moderation"]["noReason"]
            member = inter.guild.get_member(user.id)
            error_key = check_target(inter, member or user)
            if error_key:
                await inter.response.send_message(
                    embed=mod_error(lang, error_key), ephemeral=True
                )
                return
            seconds = None
            if duration:
                seconds = parse_duration(duration)
                if not seconds:
                    await inter.response.send_message(
                        embed=mod_error(lang, "invalidDuration"),
                        ephemeral=True,
                    )
                    return
            await inter.response.defer()

            sanction = Sanction(
                inter.guild,
                user,
                inter.author,
                "tempban" if seconds else "ban",
                reason,
                seconds,
            )
            if member:
                await dm_sanction(sanction)
            await inter.guild.ban(
                user,
                clean_history_duration=timedelta(hours=delete_messages),
                reason=sanction.audit_reason,
            )
            await finish_sanction(inter, lang, sanction)
        except Exception as e:
            Log.error("Failed to execute /ban")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @commands.slash_command(
        name="softban",
        description="Kick a member and delete their recent messages",
        default_member_permissions=disnake.Permissions(ban_members=True),
        contexts=GUILD_ONLY,
    )
    async def softban(
        self,
        inter: GuildInter,
        member: disnake.Member = option(description="Member to softban"),
        delete_messages: int = option(
            default=168,
            choices=DELETE_CHOICES,
            description="Messages to delete",
        ),
        reason: str = option(
            default=None, max_length=512, description="Reason of the softban"
        ),
    ) -> None:
        """Run /softban: kick a member and delete their recent messages."""
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            reason = reason or lang["Moderation"]["noReason"]
            error_key = check_target(inter, member)
            if error_key:
                await inter.response.send_message(
                    embed=mod_error(lang, error_key), ephemeral=True
                )
                return
            await inter.response.defer()

            sanction = Sanction(
                inter.guild, member, inter.author, "softban", reason
            )
            # Ban + immediate unban: kicks the member, deletes their messages
            await dm_sanction(sanction)
            await inter.guild.ban(
                member,
                clean_history_duration=timedelta(hours=delete_messages),
                reason=sanction.audit_reason,
            )
            await inter.guild.unban(member, reason=f"{inter.author}: softban")
            await finish_sanction(inter, lang, sanction)
        except Exception as e:
            Log.error("Failed to execute /softban")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @commands.slash_command(
        name="unban",
        description="Unban a user",
        default_member_permissions=disnake.Permissions(ban_members=True),
        contexts=GUILD_ONLY,
    )
    async def unban(
        self,
        inter: GuildInter,
        user_id: commands.LargeInt = option(
            description="ID of the banned user"
        ),
        reason: str = option(
            default=None, max_length=512, description="Reason of the unban"
        ),
    ) -> None:
        """Run /unban: unban a user."""
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            reason = reason or lang["Moderation"]["noReason"]
            try:
                ban = await inter.guild.fetch_ban(disnake.Object(user_id))
            except disnake.NotFound:
                await inter.response.send_message(
                    embed=mod_error(lang, "notBanned"), ephemeral=True
                )
                return
            await inter.response.defer()

            sanction = Sanction(
                inter.guild, ban.user, inter.author, "unban", reason
            )
            await inter.guild.unban(ban.user, reason=sanction.audit_reason)
            Saver.execute(
                "UPDATE sanctions SET active = 0 WHERE guildID = %s "
                "AND userID = %s AND type = 'tempban'",
                (inter.guild.id, ban.user.id),
            )
            await finish_sanction(inter, lang, sanction)
        except Exception as e:
            Log.error("Failed to execute /unban")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @tasks.loop(seconds=60)
    async def check_tempbans(self) -> None:
        """Unban the members whose ban is over."""
        try:
            rows = (
                Saver.query(
                    "SELECT id, guildID, userID FROM sanctions "
                    "WHERE type = 'tempban' AND active = 1 AND expiresAt <= "
                    "%s",
                    (int(time.time()),),
                )
                or []
            )
            for case_id, guild_id, user_id in rows:
                Saver.execute(
                    "UPDATE sanctions SET active = 0 WHERE id = %s", (case_id,)
                )
                guild = self.bot.get_guild(guild_id)
                if not guild:
                    continue
                lang = get_language_file(guild.preferred_locale)
                reason = lang["Moderation"]["tempbanExpired"].format(
                    id=case_id
                )
                try:
                    user = await self.bot.fetch_user(user_id)
                    await guild.unban(user, reason=reason)
                except disnake.NotFound:
                    continue
                sanction = Sanction(guild, user, guild.me, "unban", reason)
                add_sanction(sanction)
                await log_sanction(sanction)
                Log.log(
                    f"UNBAN on {guild.id} user {user_id} "
                    f"(tempban case {case_id} expired)"
                )
        except Exception as e:
            Log.error("Failed to check temporary bans")
            Log.error(e)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Sanctions(bot))
