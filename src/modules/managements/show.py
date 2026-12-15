import disnake
from disnake.ext import commands
from src.utils.error import error_embed as error
from src.utils.guildconfig import format_config
from src.utils.lang import get_language_file
from src.utils.logger import Log


class Show(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self):
        Log.info('🔩 /show has been loaded')

    @commands.slash_command(name="show", description="Show the bot's configuration", default_member_permissions=disnake.Permissions(administrator=True), contexts=disnake.InteractionContextTypes(guild=True))
    async def show(self, inter: disnake.ApplicationCommandInteraction):
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            embed = disnake.Embed(
                title=lang["Config"]["showTitle"].format(guild=inter.guild.name),
                description=format_config(inter.guild, lang),
                color=disnake.Color.blurple()
            )
            if inter.guild.icon:
                embed.set_thumbnail(url=inter.guild.icon.url)
            embed.set_footer(text=lang["Config"]["footer"])
            await inter.response.send_message(embed=embed, ephemeral=True)
        except Exception as e:
            Log.error("Failed to execute /show")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

def setup(bot):
    bot.add_cog(Show(bot))
