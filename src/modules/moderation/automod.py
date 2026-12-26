"""The /automod command and the check of the messages."""
# B008: disnake reads the slash options from commands.Param defaults
# ruff: noqa: B008

import time

import disnake
from disnake.ext import commands

from src.utils.automod import (
    FILTERS,
    SpamTracker,
    get_automod,
    normalize,
)
from src.utils.guildconfig import guild_lang
from src.utils.hints import GuildInter, Lang, option
from src.utils.locks import KeyedLock
from src.utils.logger import Log
from src.utils.modlog import (
    Sanction,
    add_sanction,
    apply_auto_sanction,
    dm_sanction,
    log_sanction,
)
from src.utils.saver import Saver

FILTER_CHOICES = {
    "Spam": "spam",
    "Links": "links",
    "Discord invites": "invites",
    "Banned words": "words",
}
MAX_WORDS = 100
MAX_WORD_LENGTH = 50
MAX_EXEMPT = 50
# Messages sent in a row count as one warn: only the first one gives it, the
# next ones are just deleted
WARN_DELAY = 10
# Length of the word list in /automod show
SHOWN_LENGTH = 3000


class AutoMod(commands.Cog):
    """Cog of the /automod command and of the check of the messages."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot
        self.spam = SpamTracker()
        self.locks = KeyedLock()
        # Time of the last warn of the members (guild id, user id)
        self.warned: dict[tuple[int, int], float] = {}

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /automod has been loaded")

    @staticmethod
    async def answer(
        inter: GuildInter, texts: Lang, key: str, **values: object
    ) -> None:
        """Answer with a text of the errors, or of the done actions."""
        failed = key in texts["errors"]
        text = texts["errors"][key] if failed else texts["done"][key]
        await inter.response.send_message(
            embed=disnake.Embed(
                title=texts["title"],
                description=text.format(**values),
                color=disnake.Color.red() if failed else disnake.Color.green(),
            ),
            ephemeral=True,
        )
        if not failed:
            Log.log(
                f"AUTOMOD on {inter.guild.id}: {key} {values} "
                f"by {inter.author.id}"
            )

    @commands.slash_command(
        name="automod",
        default_member_permissions=disnake.Permissions(manage_guild=True),
        contexts=disnake.InteractionContextTypes(guild=True),
    )
    async def automod(self, inter: GuildInter) -> None:
        """Group the /automod sub commands."""
        pass

    @automod.sub_command(name="filter", description="Turn a filter on or off")
    async def set_filter(
        self,
        inter: GuildInter,
        name: str = option(
            choices=FILTER_CHOICES, description="Filter to change"
        ),
        enabled: bool = option(description="Check the messages or not"),
    ) -> None:
        """Run /automod filter: turn a filter on or off."""
        texts = (await guild_lang(inter.guild))["AutoMod"]
        if name not in FILTERS:
            raise ValueError(name)
        await Saver.execute(
            f"INSERT INTO automod (guildID, {name}) VALUES (%s, %s) "  # noqa: S608 - name is one of FILTERS
            f"ON DUPLICATE KEY UPDATE {name} = VALUES({name})",
            (inter.guild.id, int(enabled)),
        )
        await self.answer(
            inter,
            texts,
            "on" if enabled else "off",
            name=texts["filters"][name],
        )

    @automod.sub_command(
        name="word", description="Ban a word, or allow it again"
    )
    async def word(
        self,
        inter: GuildInter,
        word: str = option(
            max_length=MAX_WORD_LENGTH, description="Word or expression"
        ),
    ) -> None:
        """Run /automod word: ban a word, or allow it again."""
        texts = (await guild_lang(inter.guild))["AutoMod"]
        cleaned = normalize(word)[:MAX_WORD_LENGTH].strip()
        shown = disnake.utils.escape_markdown(cleaned)
        if not cleaned:
            await self.answer(inter, texts, "emptyWord")
            return
        async with self.locks.hold((inter.guild.id, 0)):
            words = (await get_automod(inter.guild.id)).words
            params = (inter.guild.id, cleaned)
            if cleaned in words:
                await Saver.execute(
                    "DELETE FROM automod_words "
                    "WHERE guildID = %s AND word = %s",
                    params,
                )
                key = "wordAllowed"
            elif len(words) >= MAX_WORDS:
                key = "tooManyWords"
            else:
                await Saver.execute(
                    "INSERT IGNORE INTO automod_words (guildID, word) "
                    "VALUES (%s, %s)",
                    params,
                )
                key = "wordBanned"
        await self.answer(inter, texts, key, word=shown, max=MAX_WORDS)

    async def toggle_exempt(
        self, guild_id: int, target_id: int, kind: str
    ) -> str:
        """Exempt a role or a channel, or check it again.

        Returns:
            str: the key of the answer
        """
        async with self.locks.hold((guild_id, 0)):
            config = await get_automod(guild_id)
            exempt = config.roles | config.channels
            if target_id in exempt:
                await Saver.execute(
                    "DELETE FROM automod_exempt "
                    "WHERE guildID = %s AND targetID = %s",
                    (guild_id, target_id),
                )
                return "checked"
            if len(exempt) >= MAX_EXEMPT:
                return "tooManyExempt"
            await Saver.execute(
                "INSERT IGNORE INTO automod_exempt (guildID, targetID, kind) "
                "VALUES (%s, %s, %s)",
                (guild_id, target_id, kind),
            )
            return "exempt"

    @automod.sub_command_group(name="exempt")
    async def exempt(self, inter: GuildInter) -> None:
        """Group the /automod exempt sub commands."""
        pass

    @exempt.sub_command(
        name="role", description="Ignore a role, or check it again"
    )
    async def exempt_role(
        self,
        inter: GuildInter,
        role: disnake.Role = option(description="Role to ignore"),
    ) -> None:
        """Run /automod exempt role: ignore a role, or check it again."""
        texts = (await guild_lang(inter.guild))["AutoMod"]
        key = await self.toggle_exempt(inter.guild.id, role.id, "role")
        await self.answer(
            inter, texts, key, target=role.mention, max=MAX_EXEMPT
        )

    @exempt.sub_command(
        name="channel",
        description="Ignore a channel or a category, or check it again",
    )
    async def exempt_channel(
        self,
        inter: GuildInter,
        channel: disnake.abc.GuildChannel = option(
            description="Channel or category to ignore"
        ),
    ) -> None:
        """Run /automod exempt channel: ignore a channel, or check it."""
        texts = (await guild_lang(inter.guild))["AutoMod"]
        key = await self.toggle_exempt(inter.guild.id, channel.id, "channel")
        await self.answer(
            inter, texts, key, target=channel.mention, max=MAX_EXEMPT
        )

    @automod.sub_command(name="show", description="Show the automod settings")
    async def show(self, inter: GuildInter) -> None:
        """Run /automod show: show the automod settings."""
        texts = (await guild_lang(inter.guild))["AutoMod"]
        config = await get_automod(inter.guild.id)
        lines = [
            f"{'✅' if name in config.filters else '❌'} "
            f"{texts['filters'][name]}"
            for name in FILTERS
        ]
        words = disnake.utils.escape_markdown(", ".join(config.words))
        targets = [
            *(f"<@&{role_id}>" for role_id in sorted(config.roles)),
            *(f"<#{channel_id}>" for channel_id in sorted(config.channels)),
        ]
        for title, value in (
            ("wordList", words[:SHOWN_LENGTH]),
            ("exemptList", " ".join(targets)),
        ):
            lines.append(f"\n**{texts[title]}**\n{value or texts['none']}")
        embed = disnake.Embed(
            title=texts["title"],
            description="\n".join(lines),
            color=disnake.Color.orange(),
        )
        embed.set_footer(text=texts["footer"])
        await inter.response.send_message(embed=embed, ephemeral=True)

    @commands.Cog.listener()
    async def on_message(self, message: disnake.Message) -> None:
        """Check a new message."""
        await self.check(message, is_new=True)

    @commands.Cog.listener()
    async def on_message_edit(
        self, before: disnake.Message, after: disnake.Message
    ) -> None:
        """Check an edited message: a link can be added after sending."""
        if before.content != after.content:
            await self.check(after, is_new=False)

    async def check(self, message: disnake.Message, *, is_new: bool) -> None:
        """Delete a message breaking a rule and warn its author."""
        member = message.author
        if not message.guild or not isinstance(member, disnake.Member):
            return
        try:
            config = await get_automod(message.guild.id)
            if not config.filters or config.is_exempt(message):
                return
            refused = [message]
            rule = config.broken_rule(message.content)
            if is_new and "spam" in config.filters:
                spam = self.spam.add((message.guild.id, member.id), message)
                if spam:
                    rule, refused = rule or "spam", spam
            if not rule:
                return
            for each in refused:
                await self.delete(each)
            await self.warn(member, rule)
        except Exception as e:
            Log.error(f"AUTOMOD failed on {message.guild.id}")
            Log.error(e)

    @staticmethod
    async def delete(message: disnake.Message) -> None:
        """Delete a message, already deleted or not."""
        try:
            await message.delete()
        except disnake.NotFound:
            pass
        except disnake.HTTPException as e:
            Log.warn(f"AUTOMOD can't delete the message {message.id}")
            Log.warn(e)

    async def warn(self, member: disnake.Member, rule: str) -> None:
        """Warn a member, which can trigger the /autosanction rules."""
        guild, now = member.guild, time.monotonic()
        key = (guild.id, member.id)
        if now - self.warned.get(key, -WARN_DELAY) < WARN_DELAY:
            return
        # Set before the first await: the next message must see it
        self.warned = {
            other: last
            for other, last in self.warned.items()
            if now - last < WARN_DELAY
        }
        self.warned[key] = now
        reason = (await guild_lang(guild))["AutoMod"]["reasons"][rule]
        sanction = Sanction(guild, member, guild.me, "warn", reason)
        await add_sanction(sanction)
        await log_sanction(sanction)
        await dm_sanction(sanction)
        Log.log(
            f"AUTOMOD {rule} on {guild.id} user {member.id} "
            f"(case {sanction.case_id})"
        )
        await apply_auto_sanction(guild, member)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(AutoMod(bot))
