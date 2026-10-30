import disnake
from disnake.ext import commands
from src.utils.error import error_embed as error
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.modlog import send_log


class Purge(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self):
        Log.info('🔩 /purge has been loaded')

    @commands.slash_command(name="purge", description="Delete the last messages of the channel", default_member_permissions=disnake.Permissions(manage_messages=True), contexts=disnake.InteractionContextTypes(guild=True))
    async def purge(
        self,
        inter: disnake.ApplicationCommandInteraction,
        amount: int = commands.Param(min_value=1, max_value=100, description="Number of messages to check (1-100)"),
        member: disnake.Member = commands.Param(default=None, description="Only delete the messages of this member")
    ):
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            await inter.response.defer(ephemeral=True)

            deleted = await inter.channel.purge(
                limit=amount,
                check=lambda message: member is None or message.author.id == member.id
            )
            embed = disnake.Embed(
                title=lang["Moderation"]["purge"]["title"],
                description=lang["Moderation"]["purge"]["description"].format(count=len(deleted)),
                color=disnake.Color.green()
            )
            await inter.edit_original_response(embed=embed)

            fields = lang["Logs"]["fields"]
            logEmbed = disnake.Embed(
                title=lang["Logs"]["purge"]["title"],
                description=lang["Logs"]["purge"]["description"].format(count=len(deleted), channel=inter.channel.mention),
                color=disnake.Color.orange()
            )
            logEmbed.add_field(name=fields["moderator"], value=f"{inter.author.mention} (`{inter.author}`)", inline=False)
            if member:
                logEmbed.add_field(name=fields["member"], value=f"{member.mention} (`{member}`)", inline=False)
            await send_log(inter.guild, logEmbed)
            Log.log(f"PURGE on {inter.guild.id} channel {inter.channel.id} ({len(deleted)}) by {inter.author.id}")
        except Exception as e:
            Log.error("Failed to execute /purge")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

def setup(bot):
    bot.add_cog(Purge(bot))
