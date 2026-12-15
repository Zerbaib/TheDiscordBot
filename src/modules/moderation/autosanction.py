import disnake
from disnake.ext import commands
from src.utils.duration import format_duration, parse_duration
from src.utils.error import error_embed as error
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.modlog import maxTimeout, mod_error
from src.utils.saver import Saver

guildOnly = disnake.InteractionContextTypes(guild=True)
actionChoices = {"Timeout": "timeout", "Kick": "kick", "Temporary ban": "tempban", "Ban": "ban"}
maxRules = 10


class AutoSanction(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self):
        Log.info('🔩 /autosanction has been loaded')

    @commands.slash_command(name="autosanction", default_member_permissions=disnake.Permissions(manage_guild=True), contexts=guildOnly)
    async def autosanction(self, inter):
        pass

    @autosanction.sub_command(name="add", description="Sanction a member automatically when they reach a number of warns")
    async def add(
        self,
        inter: disnake.ApplicationCommandInteraction,
        warns: int = commands.Param(min_value=1, max_value=50, description="Number of warns that triggers the sanction"),
        action: str = commands.Param(choices=actionChoices, description="Sanction to apply"),
        duration: str = commands.Param(default=None, description="Duration for timeout / temporary ban, e.g. 1h, 1d, 1w")
    ):
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            texts = lang["AutoSanction"]
            seconds = None
            if action in ("timeout", "tempban"):
                seconds = parse_duration(duration)
                if not seconds:
                    return await inter.response.send_message(embed=mod_error(lang, "invalidDuration"), ephemeral=True)
                if action == "timeout" and seconds > maxTimeout:
                    return await inter.response.send_message(embed=mod_error(lang, "tooLong"), ephemeral=True)

            exists = Saver.query("SELECT 1 FROM auto_sanctions WHERE guildID = %s AND warns = %s", (inter.guild.id, warns))
            count = Saver.query("SELECT COUNT(*) FROM auto_sanctions WHERE guildID = %s", (inter.guild.id,))[0][0]
            if not exists and count >= maxRules:
                return await inter.response.send_message(texts["tooMany"].format(max=maxRules), ephemeral=True)

            Saver.execute(
                "REPLACE INTO auto_sanctions (guildID, warns, action, duration) VALUES (%s, %s, %s, %s)",
                (inter.guild.id, warns, action, seconds)
            )
            actionName = lang["Moderation"]["actions"][action]
            if seconds:
                actionName += f" ({format_duration(seconds)})"
            await inter.response.send_message(texts["added"].format(warns=warns, action=actionName), ephemeral=True)
            Log.log(f"AUTOSANCTION on {inter.guild.id} rule {warns} warns -> {action} {seconds} by {inter.author.id}")
        except Exception as e:
            Log.error("Failed to execute /autosanction add")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @autosanction.sub_command(name="remove", description="Remove an auto-sanction rule")
    async def remove(
        self,
        inter: disnake.ApplicationCommandInteraction,
        warns: int = commands.Param(min_value=1, max_value=50, description="Number of warns of the rule to remove")
    ):
        try:
            texts = get_language_file(inter.guild.preferred_locale)["AutoSanction"]
            if not Saver.query("SELECT 1 FROM auto_sanctions WHERE guildID = %s AND warns = %s", (inter.guild.id, warns)):
                return await inter.response.send_message(texts["notFound"].format(warns=warns), ephemeral=True)
            Saver.execute("DELETE FROM auto_sanctions WHERE guildID = %s AND warns = %s", (inter.guild.id, warns))
            await inter.response.send_message(texts["removed"].format(warns=warns), ephemeral=True)
        except Exception as e:
            Log.error("Failed to execute /autosanction remove")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @autosanction.sub_command(name="list", description="Show the auto-sanction rules")
    async def list_rules(self, inter: disnake.ApplicationCommandInteraction):
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            texts = lang["AutoSanction"]
            rows = Saver.query("SELECT warns, action, duration FROM auto_sanctions WHERE guildID = %s ORDER BY warns", (inter.guild.id,)) or []
            lines = []
            for warns, action, seconds in rows:
                actionName = lang["Moderation"]["actions"].get(action, action)
                if seconds:
                    actionName += f" ({format_duration(seconds)})"
                lines.append(texts["line"].format(warns=warns, action=actionName))
            embed = disnake.Embed(
                title=texts["title"],
                description="\n".join(lines) if lines else texts["empty"],
                color=disnake.Color.orange()
            )
            await inter.response.send_message(embed=embed, ephemeral=True)
        except Exception as e:
            Log.error("Failed to execute /autosanction list")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

def setup(bot):
    bot.add_cog(AutoSanction(bot))
