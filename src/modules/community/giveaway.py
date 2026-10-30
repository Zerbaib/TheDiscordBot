import random
import time

import disnake
from disnake.ext import commands, tasks
from src.utils.duration import parse_duration
from src.utils.error import error_embed as error
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.saver import Saver

# Fixed custom_id: the button keeps working after a restart, the giveaway is found by message id
joinId = "giveaway:join"
maxDuration = 60 * 24 * 60 * 60
columns = "messageID, guildID, channelID, hostID, prize, winners, endTime, ended"


def join_button(lang, count, disabled=False):
    return disnake.ui.Button(
        style=disnake.ButtonStyle.green,
        label=lang["Giveaway"]["button"].format(count=count),
        emoji="🎉",
        custom_id=joinId,
        disabled=disabled
    )


def giveaway_error(lang, key):
    return disnake.Embed(
        title=lang["Giveaway"]["errors"]["title"],
        description=lang["Giveaway"]["errors"][key],
        color=disnake.Color.red()
    )


def count_entries(messageId):
    return Saver.query("SELECT COUNT(*) FROM giveaway_entries WHERE messageID = %s", (messageId,))[0][0]


def get_giveaway(guildId, messageId):
    rows = Saver.query(f"SELECT {columns} FROM giveaways WHERE messageID = %s AND guildID = %s", (messageId, guildId))
    return rows[0] if rows else None


class Giveaway(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def cog_unload(self):
        self.check_giveaways.cancel()

    @commands.Cog.listener()
    async def on_ready(self):
        Log.info('🔩 /giveaway has been loaded')
        if not self.check_giveaways.is_running():
            self.check_giveaways.start()

    def draw(self, guild, messageId, count):
        """
        Pick random winners among the entries still in the guild
        """
        entries = [row[0] for row in Saver.query("SELECT userID FROM giveaway_entries WHERE messageID = %s", (messageId,)) or []]
        entries = [userId for userId in entries if guild.get_member(userId)]
        return random.sample(entries, min(count, len(entries)))

    async def end_giveaway(self, giveaway):
        messageId, guildId, channelId, hostId, prize, winners, endTime, _ = giveaway
        Saver.execute("UPDATE giveaways SET ended = 1 WHERE messageID = %s", (messageId,))
        guild = self.bot.get_guild(guildId)
        channel = guild.get_channel(channelId) if guild else None
        if not channel:
            return
        lang = get_language_file(guild.preferred_locale)
        texts = lang["Giveaway"]
        winnerIds = self.draw(guild, messageId, winners)
        mentions = ", ".join(f"<@{userId}>" for userId in winnerIds)

        embed = disnake.Embed(
            title=texts["embed"]["title"].format(prize=prize),
            description=texts["ended"]["description"].format(
                winners=mentions or texts["ended"]["noWinner"],
                end=min(endTime, int(time.time())),
                host=f"<@{hostId}>"
            ),
            color=disnake.Color.dark_grey()
        )
        embed.set_footer(text=texts["ended"]["footer"])
        message = None
        try:
            message = await channel.fetch_message(messageId)
            await message.edit(embed=embed, components=[join_button(lang, count_entries(messageId), disabled=True)])
        except disnake.NotFound:
            pass

        if winnerIds:
            await channel.send(texts["announce"].format(winners=mentions, prize=prize), reference=message)
        else:
            await channel.send(texts["announceNoWinner"].format(prize=prize), reference=message)
        Log.log(f"GIVEAWAY on {guildId} message {messageId} ended, winners: {winnerIds}")

    @tasks.loop(seconds=15)
    async def check_giveaways(self):
        try:
            rows = Saver.query(f"SELECT {columns} FROM giveaways WHERE ended = 0 AND endTime <= %s", (int(time.time()),)) or []
            for giveaway in rows:
                await self.end_giveaway(giveaway)
        except Exception as e:
            Log.error("Failed to check giveaways")
            Log.error(e)

    @commands.slash_command(name="giveaway", default_member_permissions=disnake.Permissions(manage_guild=True), contexts=disnake.InteractionContextTypes(guild=True))
    async def giveaway(self, inter):
        pass

    @giveaway.sub_command(name="start", description="Start a giveaway")
    async def start(
        self,
        inter: disnake.ApplicationCommandInteraction,
        prize: str = commands.Param(max_length=256, description="What the winners get"),
        duration: str = commands.Param(description="Duration, e.g. 30m, 2h, 1d, 1w (max 60d)"),
        winners: int = commands.Param(default=1, min_value=1, max_value=20, description="Number of winners"),
        channel: disnake.TextChannel = commands.Param(default=None, description="Channel of the giveaway (default: this one)")
    ):
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            texts = lang["Giveaway"]
            seconds = parse_duration(duration)
            if not seconds:
                return await inter.response.send_message(embed=giveaway_error(lang, "invalidDuration"), ephemeral=True)
            if seconds > maxDuration:
                return await inter.response.send_message(embed=giveaway_error(lang, "tooLong"), ephemeral=True)
            await inter.response.defer(ephemeral=True)

            channel = channel or inter.channel
            endTime = int(time.time()) + seconds
            embed = disnake.Embed(
                title=texts["embed"]["title"].format(prize=prize),
                description=texts["embed"]["description"].format(winners=winners, end=endTime, host=inter.author.mention),
                color=disnake.Color.gold()
            )
            embed.set_footer(text=texts["embed"]["footer"])
            message = await channel.send(embed=embed, components=[join_button(lang, 0)])
            Saver.execute(
                "INSERT INTO giveaways (messageID, guildID, channelID, hostID, prize, winners, endTime) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (message.id, inter.guild.id, channel.id, inter.author.id, prize, winners, endTime)
            )
            await inter.edit_original_response(content=texts["started"].format(channel=channel.mention, id=message.id))
            Log.log(f"GIVEAWAY on {inter.guild.id} message {message.id} started by {inter.author.id}")
        except Exception as e:
            Log.error("Failed to execute /giveaway start")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @giveaway.sub_command(name="end", description="End a giveaway now")
    async def end(
        self,
        inter: disnake.ApplicationCommandInteraction,
        message_id: commands.LargeInt = commands.Param(description="Message ID of the giveaway")
    ):
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            giveaway = get_giveaway(inter.guild.id, message_id)
            if not giveaway:
                return await inter.response.send_message(embed=giveaway_error(lang, "notFound"), ephemeral=True)
            if giveaway[7]:
                return await inter.response.send_message(embed=giveaway_error(lang, "alreadyEnded"), ephemeral=True)
            await inter.response.defer(ephemeral=True)
            await self.end_giveaway(giveaway)
            await inter.edit_original_response(content=lang["Giveaway"]["endedEarly"])
        except Exception as e:
            Log.error("Failed to execute /giveaway end")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @giveaway.sub_command(name="reroll", description="Draw new winners for an ended giveaway")
    async def reroll(
        self,
        inter: disnake.ApplicationCommandInteraction,
        message_id: commands.LargeInt = commands.Param(description="Message ID of the giveaway"),
        winners: int = commands.Param(default=1, min_value=1, max_value=20, description="Number of new winners")
    ):
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            giveaway = get_giveaway(inter.guild.id, message_id)
            if not giveaway:
                return await inter.response.send_message(embed=giveaway_error(lang, "notFound"), ephemeral=True)
            if not giveaway[7]:
                return await inter.response.send_message(embed=giveaway_error(lang, "notEnded"), ephemeral=True)
            winnerIds = self.draw(inter.guild, message_id, winners)
            if not winnerIds:
                return await inter.response.send_message(embed=giveaway_error(lang, "noEntries"), ephemeral=True)

            mentions = ", ".join(f"<@{userId}>" for userId in winnerIds)
            await inter.response.send_message(lang["Giveaway"]["reroll"].format(winners=mentions, prize=giveaway[4]))
            Log.log(f"GIVEAWAY on {inter.guild.id} message {message_id} rerolled, winners: {winnerIds}")
        except Exception as e:
            Log.error("Failed to execute /giveaway reroll")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @commands.Cog.listener()
    async def on_button_click(self, inter: disnake.MessageInteraction):
        if inter.component.custom_id != joinId:
            return
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            texts = lang["Giveaway"]
            rows = Saver.query("SELECT ended FROM giveaways WHERE messageID = %s", (inter.message.id,))
            if not rows or rows[0][0]:
                return await inter.response.send_message(texts["errors"]["isEnded"], ephemeral=True)

            params = (inter.message.id, inter.author.id)
            if Saver.query("SELECT 1 FROM giveaway_entries WHERE messageID = %s AND userID = %s", params):
                Saver.execute("DELETE FROM giveaway_entries WHERE messageID = %s AND userID = %s", params)
                answer = texts["left"]
            else:
                Saver.execute("INSERT IGNORE INTO giveaway_entries (messageID, userID) VALUES (%s, %s)", params)
                answer = texts["joined"]

            await inter.response.edit_message(components=[join_button(lang, count_entries(inter.message.id))])
            await inter.followup.send(answer, ephemeral=True)
        except Exception as e:
            Log.error("Failed to handle giveaway button")
            Log.error(e)

def setup(bot):
    bot.add_cog(Giveaway(bot))
