"""The /remind command: personal reminders sent by DM."""
# B008: disnake reads the slash options from commands.Param defaults
# ruff: noqa: B008

import time

import disnake
from disnake.ext import commands, tasks

from src.utils.duration import parse_duration
from src.utils.guildconfig import guild_lang
from src.utils.hints import GuildInter, Lang, Row, option
from src.utils.locks import KeyedLock
from src.utils.logger import Log
from src.utils.saver import Saver

MAX_REMINDERS = 25
MAX_DURATION = 365 * 24 * 60 * 60
MAX_LENGTH = 1000
# Length of a reminder in /remind list: 25 of them fit in an embed
SHOWN_LENGTH = 80


def remind_error(lang: Lang, key: str, **values: object) -> disnake.Embed:
    """Build an error embed for the reminders."""
    texts = lang["Remind"]["errors"]
    return disnake.Embed(
        title=texts["title"],
        description=texts[key].format(**values),
        color=disnake.Color.red(),
    )


class Remind(commands.Cog):
    """Cog of the /remind command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot
        # Two /remind add at once must not go over the limit
        self.locks = KeyedLock()

    def cog_unload(self) -> None:
        """Stop the reminder loop."""
        self.check_reminders.cancel()

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded and start the loop."""
        Log.info("🔩 /remind has been loaded")
        # on_ready fires again on reconnect: only start the loop once
        if not self.check_reminders.is_running():
            self.check_reminders.start()

    @commands.slash_command(
        name="remind",
        contexts=disnake.InteractionContextTypes(guild=True),
    )
    async def remind(self, inter: GuildInter) -> None:
        """Group the /remind sub commands."""
        pass

    @remind.sub_command(name="add", description="Remind me something later")
    async def add(
        self,
        inter: GuildInter,
        duration: str = option(
            description="When, e.g. 30m, 2h, 1d12h, 1w (max 1 year)"
        ),
        text: str = option(
            max_length=MAX_LENGTH, description="What to remind you"
        ),
    ) -> None:
        """Run /remind add: remind the author something later."""
        lang = await guild_lang(inter.guild)
        seconds = parse_duration(duration)
        if not seconds or seconds > MAX_DURATION:
            key = "tooLong" if seconds else "invalidDuration"
            await inter.response.send_message(
                embed=remind_error(lang, key), ephemeral=True
            )
            return
        now = int(time.time())
        async with self.locks.hold((0, inter.author.id)):
            rows = await Saver.query(
                "SELECT COUNT(*) FROM reminders WHERE userID = %s",
                (inter.author.id,),
            )
            full = bool(rows) and rows[0][0] >= MAX_REMINDERS
            case = (
                None
                if full
                else await Saver.execute(
                    "INSERT INTO reminders (userID, guildID, channelID, "
                    "content, createdAt, remindAt) "
                    "VALUES (%s, %s, %s, %s, %s, %s)",
                    (
                        inter.author.id,
                        inter.guild.id,
                        inter.channel.id,
                        text,
                        now,
                        now + seconds,
                    ),
                )
            )
        if case is None:
            key = "tooMany" if full else "notSaved"
            await inter.response.send_message(
                embed=remind_error(lang, key, max=MAX_REMINDERS),
                ephemeral=True,
            )
            return
        await inter.response.send_message(
            lang["Remind"]["added"].format(id=case, time=now + seconds),
            ephemeral=True,
        )

    @remind.sub_command(name="list", description="Show your reminders")
    async def list_reminders(self, inter: GuildInter) -> None:
        """Run /remind list: show the reminders of the author."""
        texts = (await guild_lang(inter.guild))["Remind"]
        rows = await Saver.query(
            "SELECT id, remindAt, content FROM reminders WHERE userID = %s "
            "ORDER BY remindAt",
            (inter.author.id,),
        )
        lines = [
            texts["line"].format(
                id=case,
                time=remind_at,
                text=disnake.utils.escape_markdown(
                    " ".join(content.split())[:SHOWN_LENGTH]
                ),
            )
            for case, remind_at, content in rows
        ]
        embed = disnake.Embed(
            title=texts["title"],
            description="\n".join(lines) or texts["empty"],
            color=disnake.Color.blurple(),
        )
        await inter.response.send_message(embed=embed, ephemeral=True)

    @remind.sub_command(name="remove", description="Remove a reminder")
    async def remove(
        self,
        inter: GuildInter,
        number: int = option(
            min_value=1, description="Number of the reminder (/remind list)"
        ),
    ) -> None:
        """Run /remind remove: remove a reminder of the author."""
        lang = await guild_lang(inter.guild)
        params = (number, inter.author.id)
        if not await Saver.query(
            "SELECT 1 FROM reminders WHERE id = %s AND userID = %s", params
        ):
            await inter.response.send_message(
                embed=remind_error(lang, "notFound", id=number),
                ephemeral=True,
            )
            return
        await Saver.execute(
            "DELETE FROM reminders WHERE id = %s AND userID = %s", params
        )
        await inter.response.send_message(
            lang["Remind"]["removed"].format(id=number), ephemeral=True
        )

    async def send(self, reminder: Row) -> None:
        """Send a reminder by DM, or in its channel if the DMs are closed."""
        case, user_id, guild_id, channel_id, content, created_at = reminder
        texts = (await guild_lang(self.bot.get_guild(guild_id)))["Remind"]
        embed = disnake.Embed(
            title=texts["reminder"],
            description=content,
            color=disnake.Color.blurple(),
        )
        embed.add_field(name=texts["asked"], value=f"<t:{created_at}:R>")
        try:
            user = self.bot.get_user(user_id) or await self.bot.fetch_user(
                user_id
            )
            await user.send(embed=embed)
        except (disnake.Forbidden, disnake.NotFound):
            channel = self.bot.get_channel(channel_id)
            if not isinstance(channel, disnake.abc.Messageable):
                Log.warn(f"REMINDER {case}: nowhere to send it")
                return
            try:
                await channel.send(f"<@{user_id}>", embed=embed)
            except (disnake.Forbidden, disnake.NotFound):
                Log.warn(f"REMINDER {case}: can't send it")

    @tasks.loop(seconds=15)
    async def check_reminders(self) -> None:
        """Send the reminders whose time has come."""
        rows = await Saver.query(
            "SELECT id, userID, guildID, channelID, content, createdAt "
            "FROM reminders WHERE remindAt <= %s ORDER BY remindAt",
            (int(time.time()),),
        )
        for reminder in rows:
            # Kept when Discord fails, to be tried again
            try:
                await self.send(reminder)
            except Exception as e:
                Log.error(f"Failed to send the reminder {reminder[0]}")
                Log.error(e)
                continue
            await Saver.execute(
                "DELETE FROM reminders WHERE id = %s", (reminder[0],)
            )


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Remind(bot))
