import disnake
from disnake.ext import commands
from src.utils.error import error_embed as error
from src.utils.guildconfig import format_config, set_config, settings
from src.utils.lang import get_language_file
from src.utils.logger import Log

guildOnly = disnake.InteractionContextTypes(guild=True)
resetChoices = {
    "Welcome channel": "welcome_channel",
    "Leave channel": "leave_channel",
    "Log channel": "log_channel",
    "Voice creation channel": "voice_table_channel",
    "Ticket category": "ticket_category",
    "Ticket panel channel": "ticket_panel_channel",
    "Support role": "support_role",
}


class Set(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self):
        Log.info('🔩 /set has been loaded')

    async def save(self, inter, key, target):
        """
        Save a setting and answer with the new config
        """
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            texts = lang["Config"]
            set_config(inter.guild.id, key, target.id if target else None)
            description = texts["updated"].format(key=texts["keys"][key], value=target.mention if target else texts["notSet"])
            embed = disnake.Embed(title=texts["title"], description=description, color=disnake.Color.green())
            embed.add_field(name=texts["current"], value=format_config(inter.guild, lang), inline=False)
            await inter.response.send_message(embed=embed, ephemeral=True)
            Log.log(f"SETTING on {inter.guild.id} [+] {key} = {target.id if target else None} by {inter.author.id}")
        except Exception as e:
            Log.error(f"Failed to execute /set ({key})")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @commands.slash_command(name="set", description="Configure the bot", default_member_permissions=disnake.Permissions(administrator=True), contexts=guildOnly)
    async def set(self, inter):
        pass

    @set.sub_command(name="welcome", description="Channel where the new members are welcomed")
    async def welcome(self, inter, channel: disnake.TextChannel = commands.Param(description="Welcome channel")):
        await self.save(inter, "welcome_channel", channel)

    @set.sub_command(name="leave", description="Channel where the departures are announced")
    async def leave(self, inter, channel: disnake.TextChannel = commands.Param(description="Leave channel")):
        await self.save(inter, "leave_channel", channel)

    @set.sub_command(name="logs", description="Channel of the server logs and sanctions")
    async def logs(self, inter, channel: disnake.TextChannel = commands.Param(description="Log channel")):
        await self.save(inter, "log_channel", channel)

    @set.sub_command(name="voice", description="Voice channel to join to create a temporary voice channel")
    async def voice(self, inter, channel: disnake.VoiceChannel = commands.Param(description="Voice creation channel")):
        await self.save(inter, "voice_table_channel", channel)

    @set.sub_command(name="support", description="Role of the support team (access to the tickets)")
    async def support(self, inter, role: disnake.Role = commands.Param(description="Support role")):
        await self.save(inter, "support_role", role)

    @set.sub_command(name="reset", description="Unset a setting")
    async def reset(self, inter, setting: str = commands.Param(choices=resetChoices, description="Setting to unset")):
        if setting not in settings:
            return
        await self.save(inter, setting, None)

def setup(bot):
    bot.add_cog(Set(bot))
