import disnake
from disnake.ext import commands
from src.utils.error import error_embed as error
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.modlog import add_sanction, apply_auto_sanction, check_target, dm_sanction, log_sanction, mod_error, mod_success
from src.utils.saver import Saver

guildOnly = disnake.InteractionContextTypes(guild=True)


class Warn(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self):
        Log.info('🔩 /warn /warnings /delwarn /clearwarns have been loaded')

    @commands.slash_command(name="warn", description="Warn a member", default_member_permissions=disnake.Permissions(moderate_members=True), contexts=guildOnly)
    async def warn(
        self,
        inter: disnake.ApplicationCommandInteraction,
        member: disnake.Member = commands.Param(description="Member to warn"),
        reason: str = commands.Param(default=None, max_length=512, description="Reason of the warn")
    ):
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            reason = reason or lang["Moderation"]["noReason"]
            errorKey = check_target(inter, member)
            if errorKey:
                return await inter.response.send_message(embed=mod_error(lang, errorKey), ephemeral=True)
            await inter.response.defer()

            caseId = add_sanction(inter.guild, member, inter.author, "warn", reason)
            await dm_sanction(inter.guild, member, "warn", reason)
            await inter.edit_original_response(embed=mod_success(lang, "warn", member, caseId, reason))
            await log_sanction(inter.guild, member, inter.author, "warn", reason, caseId)
            Log.log(f"WARN on {inter.guild.id} user {member.id} by {inter.author.id} (case {caseId})")

            auto = await apply_auto_sanction(inter.guild, member)
            if auto:
                action, autoCaseId, durationText = auto
                actionName = lang["Moderation"]["actions"][action] + (f" ({durationText})" if durationText else "")
                await inter.followup.send(lang["AutoSanction"]["applied"].format(user=member.mention, action=actionName, id=autoCaseId))
        except Exception as e:
            Log.error("Failed to execute /warn")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @commands.slash_command(name="warnings", description="Show the sanctions of a member", default_member_permissions=disnake.Permissions(moderate_members=True), contexts=guildOnly)
    async def warnings(
        self,
        inter: disnake.ApplicationCommandInteraction,
        user: disnake.User = commands.Param(description="Member to check")
    ):
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            texts = lang["Moderation"]["warnings"]
            rows = Saver.query(
                "SELECT id, type, reason, moderatorID, createdAt FROM sanctions WHERE guildID = %s AND userID = %s ORDER BY id DESC",
                (inter.guild.id, user.id)
            ) or []

            if not rows:
                embed = disnake.Embed(
                    title=texts["title"].format(user=user.display_name),
                    description=texts["empty"].format(user=user.mention),
                    color=disnake.Color.green()
                )
                return await inter.response.send_message(embed=embed, ephemeral=True)

            lines = [
                texts["line"].format(id=caseId, action=lang["Moderation"]["actions"].get(sanction, sanction), date=createdAt, moderator=moderatorID, reason=reason)
                for caseId, sanction, reason, moderatorID, createdAt in rows[:10]
            ]
            counts = {}
            for row in rows:
                counts[row[1]] = counts.get(row[1], 0) + 1
            summary = " • ".join(f"{lang['Moderation']['actions'].get(k, k)}: `{v}`" for k, v in counts.items())

            embed = disnake.Embed(
                title=texts["title"].format(user=user.display_name),
                description=summary + "\n\n" + "\n".join(lines),
                color=disnake.Color.orange()
            )
            embed.set_thumbnail(url=user.display_avatar.url)
            embed.set_footer(text=texts["footer"].format(count=len(rows)))
            await inter.response.send_message(embed=embed, ephemeral=True)
        except Exception as e:
            Log.error("Failed to execute /warnings")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @commands.slash_command(name="delwarn", description="Remove a sanction from the history", default_member_permissions=disnake.Permissions(moderate_members=True), contexts=guildOnly)
    async def delwarn(
        self,
        inter: disnake.ApplicationCommandInteraction,
        case: int = commands.Param(min_value=1, description="Case number (see /warnings)")
    ):
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            if not Saver.query("SELECT id FROM sanctions WHERE id = %s AND guildID = %s", (case, inter.guild.id)):
                return await inter.response.send_message(embed=mod_error(lang, "notFound", id=case), ephemeral=True)

            Saver.execute("DELETE FROM sanctions WHERE id = %s AND guildID = %s", (case, inter.guild.id))
            embed = disnake.Embed(
                title=lang["Moderation"]["delwarn"]["title"],
                description=lang["Moderation"]["delwarn"]["description"].format(id=case),
                color=disnake.Color.green()
            )
            await inter.response.send_message(embed=embed, ephemeral=True)
            Log.log(f"DELWARN on {inter.guild.id} case {case} by {inter.author.id}")
        except Exception as e:
            Log.error("Failed to execute /delwarn")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @commands.slash_command(name="clearwarns", description="Remove all the warns of a member", default_member_permissions=disnake.Permissions(moderate_members=True), contexts=guildOnly)
    async def clearwarns(
        self,
        inter: disnake.ApplicationCommandInteraction,
        user: disnake.User = commands.Param(description="Member to clear")
    ):
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            count = Saver.query(
                "SELECT COUNT(*) FROM sanctions WHERE guildID = %s AND userID = %s AND type = 'warn'",
                (inter.guild.id, user.id)
            )[0][0]
            Saver.execute("DELETE FROM sanctions WHERE guildID = %s AND userID = %s AND type = 'warn'", (inter.guild.id, user.id))
            embed = disnake.Embed(
                title=lang["Moderation"]["clearwarns"]["title"],
                description=lang["Moderation"]["clearwarns"]["description"].format(count=count, user=user.mention),
                color=disnake.Color.green()
            )
            await inter.response.send_message(embed=embed, ephemeral=True)
            Log.log(f"CLEARWARNS on {inter.guild.id} user {user.id} ({count}) by {inter.author.id}")
        except Exception as e:
            Log.error("Failed to execute /clearwarns")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

def setup(bot):
    bot.add_cog(Warn(bot))
