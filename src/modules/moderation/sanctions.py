import time
from datetime import timedelta

import disnake
from disnake.ext import commands, tasks
from src.utils.duration import format_duration, parse_duration
from src.utils.error import error_embed as error
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.modlog import add_sanction, check_target, dm_sanction, log_sanction, mod_error, mod_success
from src.utils.saver import Saver

guildOnly = disnake.InteractionContextTypes(guild=True)
maxTimeout = 28 * 24 * 60 * 60


class Sanctions(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def cog_unload(self):
        self.check_tempbans.cancel()

    @commands.Cog.listener()
    async def on_ready(self):
        Log.info('🔩 /timeout /untimeout /kick /softban /ban /unban have been loaded')
        # on_ready fires again on reconnect: only start the loop once
        if not self.check_tempbans.is_running():
            self.check_tempbans.start()

    @commands.slash_command(name="timeout", description="Timeout a member", default_member_permissions=disnake.Permissions(moderate_members=True), contexts=guildOnly)
    async def timeout(
        self,
        inter: disnake.ApplicationCommandInteraction,
        member: disnake.Member = commands.Param(description="Member to timeout"),
        duration: str = commands.Param(description="Duration, e.g. 10m, 2h, 1d12h (max 28d)"),
        reason: str = commands.Param(default=None, max_length=512, description="Reason of the timeout")
    ):
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            reason = reason or lang["Moderation"]["noReason"]
            errorKey = check_target(inter, member)
            if errorKey:
                return await inter.response.send_message(embed=mod_error(lang, errorKey), ephemeral=True)
            seconds = parse_duration(duration)
            if not seconds:
                return await inter.response.send_message(embed=mod_error(lang, "invalidDuration"), ephemeral=True)
            if seconds > maxTimeout:
                return await inter.response.send_message(embed=mod_error(lang, "tooLong"), ephemeral=True)
            await inter.response.defer()

            until = int(time.time()) + seconds
            await member.timeout(duration=seconds, reason=f"{inter.author}: {reason}")
            caseId = add_sanction(inter.guild, member, inter.author, "timeout", reason, until)
            await dm_sanction(inter.guild, member, "timeout", reason, until)
            await inter.edit_original_response(embed=mod_success(lang, "timeout", member, caseId, reason, format_duration(seconds)))
            await log_sanction(inter.guild, member, inter.author, "timeout", reason, caseId, format_duration(seconds))
            Log.log(f"TIMEOUT on {inter.guild.id} user {member.id} for {seconds}s by {inter.author.id} (case {caseId})")
        except Exception as e:
            Log.error("Failed to execute /timeout")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @commands.slash_command(name="untimeout", description="Remove the timeout of a member", default_member_permissions=disnake.Permissions(moderate_members=True), contexts=guildOnly)
    async def untimeout(
        self,
        inter: disnake.ApplicationCommandInteraction,
        member: disnake.Member = commands.Param(description="Member to untimeout"),
        reason: str = commands.Param(default=None, max_length=512, description="Reason")
    ):
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            reason = reason or lang["Moderation"]["noReason"]
            if not member.current_timeout:
                return await inter.response.send_message(embed=mod_error(lang, "notTimedOut"), ephemeral=True)
            await inter.response.defer()

            await member.timeout(duration=None, reason=f"{inter.author}: {reason}")
            caseId = add_sanction(inter.guild, member, inter.author, "untimeout", reason)
            await inter.edit_original_response(embed=mod_success(lang, "untimeout", member, caseId, reason))
            await log_sanction(inter.guild, member, inter.author, "untimeout", reason, caseId)
            Log.log(f"UNTIMEOUT on {inter.guild.id} user {member.id} by {inter.author.id} (case {caseId})")
        except Exception as e:
            Log.error("Failed to execute /untimeout")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @commands.slash_command(name="kick", description="Kick a member", default_member_permissions=disnake.Permissions(kick_members=True), contexts=guildOnly)
    async def kick(
        self,
        inter: disnake.ApplicationCommandInteraction,
        member: disnake.Member = commands.Param(description="Member to kick"),
        reason: str = commands.Param(default=None, max_length=512, description="Reason of the kick")
    ):
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            reason = reason or lang["Moderation"]["noReason"]
            errorKey = check_target(inter, member)
            if errorKey:
                return await inter.response.send_message(embed=mod_error(lang, errorKey), ephemeral=True)
            await inter.response.defer()

            # DM before the kick: the bot can't reach the member once they left
            await dm_sanction(inter.guild, member, "kick", reason)
            await member.kick(reason=f"{inter.author}: {reason}")
            caseId = add_sanction(inter.guild, member, inter.author, "kick", reason)
            await inter.edit_original_response(embed=mod_success(lang, "kick", member, caseId, reason))
            await log_sanction(inter.guild, member, inter.author, "kick", reason, caseId)
            Log.log(f"KICK on {inter.guild.id} user {member.id} by {inter.author.id} (case {caseId})")
        except Exception as e:
            Log.error("Failed to execute /kick")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @commands.slash_command(name="ban", description="Ban a user (temporarily if a duration is given)", default_member_permissions=disnake.Permissions(ban_members=True), contexts=guildOnly)
    async def ban(
        self,
        inter: disnake.ApplicationCommandInteraction,
        user: disnake.User = commands.Param(description="User to ban"),
        duration: str = commands.Param(default=None, description="Duration for a temporary ban, e.g. 1d, 1w (empty = permanent)"),
        delete_messages: int = commands.Param(default=0, choices={"Nothing": 0, "Last hour": 1, "Last 24 hours": 24, "Last 7 days": 168}, description="Delete the recent messages of the user"),
        reason: str = commands.Param(default=None, max_length=512, description="Reason of the ban")
    ):
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            reason = reason or lang["Moderation"]["noReason"]
            member = inter.guild.get_member(user.id)
            errorKey = check_target(inter, member or user)
            if errorKey:
                return await inter.response.send_message(embed=mod_error(lang, errorKey), ephemeral=True)
            seconds = None
            if duration:
                seconds = parse_duration(duration)
                if not seconds:
                    return await inter.response.send_message(embed=mod_error(lang, "invalidDuration"), ephemeral=True)
            await inter.response.defer()

            sanction = "tempban" if seconds else "ban"
            until = int(time.time()) + seconds if seconds else None
            if member:
                await dm_sanction(inter.guild, member, sanction, reason, until)
            await inter.guild.ban(user, clean_history_duration=timedelta(hours=delete_messages), reason=f"{inter.author}: {reason}")
            caseId = add_sanction(inter.guild, user, inter.author, sanction, reason, until)
            durationText = format_duration(seconds) if seconds else None
            await inter.edit_original_response(embed=mod_success(lang, sanction, user, caseId, reason, durationText))
            await log_sanction(inter.guild, user, inter.author, sanction, reason, caseId, durationText)
            Log.log(f"{sanction.upper()} on {inter.guild.id} user {user.id} by {inter.author.id} (case {caseId})")
        except Exception as e:
            Log.error("Failed to execute /ban")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @commands.slash_command(name="softban", description="Kick a member and delete their recent messages", default_member_permissions=disnake.Permissions(ban_members=True), contexts=guildOnly)
    async def softban(
        self,
        inter: disnake.ApplicationCommandInteraction,
        member: disnake.Member = commands.Param(description="Member to softban"),
        delete_messages: int = commands.Param(default=168, choices={"Last hour": 1, "Last 24 hours": 24, "Last 7 days": 168}, description="Messages to delete"),
        reason: str = commands.Param(default=None, max_length=512, description="Reason of the softban")
    ):
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            reason = reason or lang["Moderation"]["noReason"]
            errorKey = check_target(inter, member)
            if errorKey:
                return await inter.response.send_message(embed=mod_error(lang, errorKey), ephemeral=True)
            await inter.response.defer()

            # Ban + immediate unban: the member is kicked and their messages are deleted
            await dm_sanction(inter.guild, member, "softban", reason)
            await inter.guild.ban(member, clean_history_duration=timedelta(hours=delete_messages), reason=f"{inter.author}: {reason}")
            await inter.guild.unban(member, reason=f"{inter.author}: softban")
            caseId = add_sanction(inter.guild, member, inter.author, "softban", reason)
            await inter.edit_original_response(embed=mod_success(lang, "softban", member, caseId, reason))
            await log_sanction(inter.guild, member, inter.author, "softban", reason, caseId)
            Log.log(f"SOFTBAN on {inter.guild.id} user {member.id} by {inter.author.id} (case {caseId})")
        except Exception as e:
            Log.error("Failed to execute /softban")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @commands.slash_command(name="unban", description="Unban a user", default_member_permissions=disnake.Permissions(ban_members=True), contexts=guildOnly)
    async def unban(
        self,
        inter: disnake.ApplicationCommandInteraction,
        user_id: commands.LargeInt = commands.Param(description="ID of the banned user"),
        reason: str = commands.Param(default=None, max_length=512, description="Reason of the unban")
    ):
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            reason = reason or lang["Moderation"]["noReason"]
            try:
                ban = await inter.guild.fetch_ban(disnake.Object(user_id))
            except disnake.NotFound:
                return await inter.response.send_message(embed=mod_error(lang, "notBanned"), ephemeral=True)
            await inter.response.defer()

            await inter.guild.unban(ban.user, reason=f"{inter.author}: {reason}")
            Saver.execute("UPDATE sanctions SET active = 0 WHERE guildID = %s AND userID = %s AND type = 'tempban'", (inter.guild.id, ban.user.id))
            caseId = add_sanction(inter.guild, ban.user, inter.author, "unban", reason)
            await inter.edit_original_response(embed=mod_success(lang, "unban", ban.user, caseId, reason))
            await log_sanction(inter.guild, ban.user, inter.author, "unban", reason, caseId)
            Log.log(f"UNBAN on {inter.guild.id} user {ban.user.id} by {inter.author.id} (case {caseId})")
        except Exception as e:
            Log.error("Failed to execute /unban")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @tasks.loop(seconds=60)
    async def check_tempbans(self):
        try:
            rows = Saver.query(
                "SELECT id, guildID, userID FROM sanctions WHERE type = 'tempban' AND active = 1 AND expiresAt <= %s",
                (int(time.time()),)
            ) or []
            for caseId, guildId, userId in rows:
                Saver.execute("UPDATE sanctions SET active = 0 WHERE id = %s", (caseId,))
                guild = self.bot.get_guild(guildId)
                if not guild:
                    continue
                lang = get_language_file(guild.preferred_locale)
                reason = lang["Moderation"]["tempbanExpired"].format(id=caseId)
                try:
                    user = await self.bot.fetch_user(userId)
                    await guild.unban(user, reason=reason)
                except disnake.NotFound:
                    continue
                newCaseId = add_sanction(guild, user, guild.me, "unban", reason)
                await log_sanction(guild, user, guild.me, "unban", reason, newCaseId)
                Log.log(f"UNBAN on {guild.id} user {userId} (tempban case {caseId} expired)")
        except Exception as e:
            Log.error("Failed to check temporary bans")
            Log.error(e)

def setup(bot):
    bot.add_cog(Sanctions(bot))
