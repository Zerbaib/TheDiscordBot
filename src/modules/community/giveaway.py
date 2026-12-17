"""The /giveaway command."""

# B008: disnake reads the slash options from commands.Param defaults
# ruff: noqa: B008

import asyncio
import random
import time

import disnake
from disnake.ext import commands, tasks

from src.utils.duration import parse_duration
from src.utils.guildconfig import text_channel
from src.utils.hints import GuildInter, Lang, MessageInter, Row, option
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.saver import Saver

# Fixed custom_id: the button keeps working after a restart,
# the giveaway is found by message id
JOIN_ID = "giveaway:join"
MAX_DURATION = 60 * 24 * 60 * 60
columns = (
    "messageID, guildID, channelID, hostID, prize, winners, endTime, ended"
)


def join_button(
    lang: Lang, count: int, disabled: bool = False
) -> disnake.ui.Button[None]:
    """Build the button to join a giveaway."""
    return disnake.ui.Button(
        style=disnake.ButtonStyle.green,
        label=lang["Giveaway"]["button"].format(count=count),
        emoji="🎉",
        custom_id=JOIN_ID,
        disabled=disabled,
    )


def giveaway_error(lang: Lang, key: str) -> disnake.Embed:
    """Build an error embed for a giveaway."""
    return disnake.Embed(
        title=lang["Giveaway"]["errors"]["title"],
        description=lang["Giveaway"]["errors"][key],
        color=disnake.Color.red(),
    )


async def count_entries(message_id: int) -> int:
    """Count the entries of a giveaway."""
    return (
        await Saver.query(
            "SELECT COUNT(*) FROM giveaway_entries WHERE messageID = %s",
            (message_id,),
        )
    )[0][0]


async def get_giveaway(guild_id: int, message_id: int) -> Row | None:
    """Get a giveaway of the guild by message id."""
    rows = await Saver.query(
        f"SELECT {columns} FROM giveaways WHERE messageID = %s AND guildID = "
        "%s",
        (message_id, guild_id),
    )
    return rows[0] if rows else None


class Giveaway(commands.Cog):
    """Cog of the /giveaway command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot
        # The loop and /giveaway end can end the same giveaway at once
        self.end_lock = asyncio.Lock()

    def cog_unload(self) -> None:
        """Stop the giveaway loop."""
        self.check_giveaways.cancel()

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /giveaway has been loaded")
        if not self.check_giveaways.is_running():
            self.check_giveaways.start()

    async def draw(
        self, guild: disnake.Guild, message_id: int, count: int
    ) -> list[int]:
        """Pick random winners among the entries still in the guild."""
        entries = [
            row[0]
            for row in await Saver.query(
                "SELECT userID FROM giveaway_entries WHERE messageID = %s",
                (message_id,),
            )
            or []
        ]
        entries = [user_id for user_id in entries if guild.get_member(user_id)]
        return random.sample(entries, min(count, len(entries)))

    async def end_giveaway(self, giveaway: Row) -> bool:
        """Close the giveaway once, unless it is already ended.

        Returns:
            bool: True if this call ended it
        """
        async with self.end_lock:
            rows = await Saver.query(
                "SELECT ended FROM giveaways WHERE messageID = %s",
                (giveaway[0],),
            )
            if not rows or rows[0][0]:
                return False
            await Saver.execute(
                "UPDATE giveaways SET ended = 1 WHERE messageID = %s",
                (giveaway[0],),
            )
        await self.announce_winners(giveaway)
        return True

    async def announce_winners(self, giveaway: Row) -> None:
        """Draw the winners and show them on the giveaway message."""
        (
            message_id,
            guild_id,
            channel_id,
            host_id,
            prize,
            winners,
            end_time,
            _,
        ) = giveaway
        guild = self.bot.get_guild(guild_id)
        channel = text_channel(guild, channel_id) if guild else None
        if not guild or not channel:
            return
        lang = get_language_file(guild.preferred_locale)
        texts = lang["Giveaway"]
        winner_ids = await self.draw(guild, message_id, winners)
        mentions = ", ".join(f"<@{user_id}>" for user_id in winner_ids)

        embed = disnake.Embed(
            title=texts["embed"]["title"].format(prize=prize),
            description=texts["ended"]["description"].format(
                winners=mentions or texts["ended"]["noWinner"],
                end=min(end_time, int(time.time())),
                host=f"<@{host_id}>",
            ),
            color=disnake.Color.dark_grey(),
        )
        embed.set_footer(text=texts["ended"]["footer"])
        message = None
        try:
            message = await channel.fetch_message(message_id)
            await message.edit(
                embed=embed,
                components=[
                    join_button(
                        lang, await count_entries(message_id), disabled=True
                    )
                ],
            )
        except disnake.NotFound:
            pass

        announce = (
            texts["announce"].format(winners=mentions, prize=prize)
            if winner_ids
            else texts["announceNoWinner"].format(prize=prize)
        )
        # Answer the giveaway message, unless it was deleted
        await (message.reply(announce) if message else channel.send(announce))
        Log.log(
            f"GIVEAWAY on {guild_id} message {message_id} ended, winners: "
            f"{winner_ids}"
        )

    @tasks.loop(seconds=15)
    async def check_giveaways(self) -> None:
        """End the giveaways whose time is over."""
        try:
            rows = (
                await Saver.query(
                    f"SELECT {columns} FROM giveaways WHERE ended = 0 AND "
                    "endTime <= %s",
                    (int(time.time()),),
                )
                or []
            )
            for giveaway in rows:
                await self.end_giveaway(giveaway)
        except Exception as e:
            Log.error("Failed to check giveaways")
            Log.error(e)

    @commands.slash_command(
        name="giveaway",
        default_member_permissions=disnake.Permissions(manage_guild=True),
        contexts=disnake.InteractionContextTypes(guild=True),
    )
    async def giveaway(self, inter: GuildInter) -> None:
        """Group the /giveaway sub commands."""
        pass

    @giveaway.sub_command(name="start", description="Start a giveaway")
    async def start(  # noqa: PLR0913, PLR0917 - one parameter per option
        self,
        inter: GuildInter,
        prize: str = option(
            max_length=256, description="What the winners get"
        ),
        duration: str = option(
            description="Duration, e.g. 30m, 2h, 1d, 1w (max 60d)"
        ),
        winners: int = option(
            default=1,
            min_value=1,
            max_value=20,
            description="Number of winners",
        ),
        channel: disnake.TextChannel = option(
            default=None,
            description="Channel of the giveaway (default: this one)",
        ),
    ) -> None:
        """Run /giveaway start: start a giveaway."""
        lang = get_language_file(inter.guild.preferred_locale)
        texts = lang["Giveaway"]
        seconds = parse_duration(duration)
        if not seconds:
            await inter.response.send_message(
                embed=giveaway_error(lang, "invalidDuration"),
                ephemeral=True,
            )
            return
        if seconds > MAX_DURATION:
            await inter.response.send_message(
                embed=giveaway_error(lang, "tooLong"), ephemeral=True
            )
            return
        await inter.response.defer(ephemeral=True)

        channel = channel or inter.channel
        end_time = int(time.time()) + seconds
        embed = disnake.Embed(
            title=texts["embed"]["title"].format(prize=prize),
            description=texts["embed"]["description"].format(
                winners=winners, end=end_time, host=inter.author.mention
            ),
            color=disnake.Color.gold(),
        )
        embed.set_footer(text=texts["embed"]["footer"])
        message = await channel.send(
            embed=embed, components=[join_button(lang, 0)]
        )
        await Saver.execute(
            "INSERT INTO giveaways (messageID, guildID, channelID, "
            "hostID, prize, winners, endTime) VALUES (%s, %s, %s, %s, "
            "%s, %s, %s)",
            (
                message.id,
                inter.guild.id,
                channel.id,
                inter.author.id,
                prize,
                winners,
                end_time,
            ),
        )
        await inter.edit_original_response(
            content=texts["started"].format(
                channel=channel.mention, id=message.id
            )
        )
        Log.log(
            f"GIVEAWAY on {inter.guild.id} message {message.id} started "
            f"by {inter.author.id}"
        )

    @giveaway.sub_command(name="end", description="End a giveaway now")
    async def end(
        self,
        inter: GuildInter,
        message_id: commands.LargeInt = option(
            description="Message ID of the giveaway"
        ),
    ) -> None:
        """Run /giveaway end: end a giveaway now."""
        lang = get_language_file(inter.guild.preferred_locale)
        giveaway = await get_giveaway(inter.guild.id, message_id)
        if not giveaway:
            await inter.response.send_message(
                embed=giveaway_error(lang, "notFound"), ephemeral=True
            )
            return
        if giveaway[7]:
            await inter.response.send_message(
                embed=giveaway_error(lang, "alreadyEnded"), ephemeral=True
            )
            return
        await inter.response.defer(ephemeral=True)
        if not await self.end_giveaway(giveaway):
            await inter.edit_original_response(
                embed=giveaway_error(lang, "alreadyEnded")
            )
            return
        await inter.edit_original_response(
            content=lang["Giveaway"]["endedEarly"]
        )

    @giveaway.sub_command(
        name="reroll", description="Draw new winners for an ended giveaway"
    )
    async def reroll(
        self,
        inter: GuildInter,
        message_id: commands.LargeInt = option(
            description="Message ID of the giveaway"
        ),
        winners: int = option(
            default=1,
            min_value=1,
            max_value=20,
            description="Number of new winners",
        ),
    ) -> None:
        """Run /giveaway reroll: draw new winners for an ended giveaway."""
        lang = get_language_file(inter.guild.preferred_locale)
        giveaway = await get_giveaway(inter.guild.id, message_id)
        if not giveaway:
            await inter.response.send_message(
                embed=giveaway_error(lang, "notFound"), ephemeral=True
            )
            return
        if not giveaway[7]:
            await inter.response.send_message(
                embed=giveaway_error(lang, "notEnded"), ephemeral=True
            )
            return
        winner_ids = await self.draw(inter.guild, message_id, winners)
        if not winner_ids:
            await inter.response.send_message(
                embed=giveaway_error(lang, "noEntries"), ephemeral=True
            )
            return

        mentions = ", ".join(f"<@{user_id}>" for user_id in winner_ids)
        await inter.response.send_message(
            lang["Giveaway"]["reroll"].format(
                winners=mentions, prize=giveaway[4]
            )
        )
        Log.log(
            f"GIVEAWAY on {inter.guild.id} message {message_id} "
            f"rerolled, winners: {winner_ids}"
        )

    @commands.Cog.listener()
    async def on_button_click(self, inter: MessageInter) -> None:
        """Handle a click on a button."""
        if inter.component.custom_id != JOIN_ID or not inter.guild:
            return
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            texts = lang["Giveaway"]
            rows = await Saver.query(
                "SELECT ended FROM giveaways WHERE messageID = %s",
                (inter.message.id,),
            )
            if not rows or rows[0][0]:
                await inter.response.send_message(
                    texts["errors"]["isEnded"], ephemeral=True
                )
                return

            params = (inter.message.id, inter.author.id)
            if await Saver.query(
                "SELECT 1 FROM giveaway_entries WHERE messageID = %s AND "
                "userID = %s",
                params,
            ):
                await Saver.execute(
                    "DELETE FROM giveaway_entries WHERE messageID = %s AND "
                    "userID = %s",
                    params,
                )
                answer = texts["left"]
            else:
                await Saver.execute(
                    "INSERT IGNORE INTO giveaway_entries (messageID, userID) "
                    "VALUES (%s, %s)",
                    params,
                )
                answer = texts["joined"]

            await inter.response.edit_message(
                components=[
                    join_button(lang, await count_entries(inter.message.id))
                ]
            )
            await inter.followup.send(answer, ephemeral=True)
        except Exception as e:
            Log.error("Failed to handle giveaway button")
            Log.error(e)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Giveaway(bot))
