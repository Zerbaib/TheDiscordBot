"""The /voice command: the owner manages their temporary voice channel."""
# B008: disnake reads the slash options from commands.Param defaults
# ruff: noqa: B008

import asyncio
from collections.abc import Awaitable

import disnake
from disnake.ext import commands

from src.utils.guildconfig import guild_lang
from src.utils.hints import GuildInter, Lang, option
from src.utils.logger import Log
from src.utils.saver import Saver

# Discord allows 2 renames per 10 minutes, and disnake waits for the next one:
# answer the member instead
EDIT_TIMEOUT = 5
MAX_NAME_LENGTH = 100
MAX_USERS = 99
OWNER_RIGHTS = disnake.PermissionOverwrite(
    connect=True, manage_channels=True, move_members=True
)


class VoiceControl(commands.Cog):
    """Cog of the /voice command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /voice has been loaded")

    @staticmethod
    async def answer(
        inter: GuildInter, texts: Lang, key: str, **values: object
    ) -> None:
        """Answer with a text of the errors, or of the done actions."""
        failed = key in texts["errors"]
        text = texts["errors"][key] if failed else texts["done"][key]
        await inter.edit_original_response(
            embed=disnake.Embed(
                title=texts["title"],
                description=text.format(**values),
                color=disnake.Color.red() if failed else disnake.Color.green(),
            )
        )

    async def owned_channel(
        self, inter: GuildInter, texts: Lang
    ) -> disnake.VoiceChannel | None:
        """Get the temporary channel the author is in and owns.

        Answers with the error when there is none.
        """
        state = inter.author.voice
        channel = state.channel if state else None
        rows = (
            await Saver.query(
                "SELECT ownerID FROM temp_voice_channels WHERE channelID = %s",
                (channel.id,),
            )
            if isinstance(channel, disnake.VoiceChannel)
            else []
        )
        if not rows or not isinstance(channel, disnake.VoiceChannel):
            await self.answer(inter, texts, "notTemporary")
            return None
        if rows[0][0] != inter.author.id:
            await self.answer(
                inter, texts, "notOwner", owner=f"<@{rows[0][0]}>"
            )
            return None
        return channel

    async def apply(
        self,
        inter: GuildInter,
        texts: Lang,
        change: Awaitable[object],
    ) -> bool:
        """Do a change on Discord, answer with the error if it fails."""
        try:
            await asyncio.wait_for(change, EDIT_TIMEOUT)
        except TimeoutError:
            await self.answer(inter, texts, "tooFast")
        except disnake.Forbidden:
            await self.answer(inter, texts, "forbidden")
        else:
            Log.log(
                f"TEMPORARY CHANNEL on {inter.guild.id}: "
                f"{inter.data.name} by {inter.author.id}"
            )
            return True
        return False

    @commands.slash_command(
        name="voice",
        contexts=disnake.InteractionContextTypes(guild=True),
    )
    async def voice(self, inter: GuildInter) -> None:
        """Group the /voice sub commands."""
        await inter.response.defer(ephemeral=True)

    @voice.sub_command(name="rename", description="Rename your voice channel")
    async def rename(
        self,
        inter: GuildInter,
        name: str = option(
            max_length=MAX_NAME_LENGTH, description="New name of the channel"
        ),
    ) -> None:
        """Run /voice rename: rename your voice channel."""
        texts = (await guild_lang(inter.guild))["Voice"]
        channel = await self.owned_channel(inter, texts)
        if channel and await self.apply(inter, texts, channel.edit(name=name)):
            await self.answer(inter, texts, "rename", name=name)

    @voice.sub_command(
        name="limit", description="Limit the places of your voice channel"
    )
    async def limit(
        self,
        inter: GuildInter,
        places: int = option(
            min_value=0,
            max_value=MAX_USERS,
            description="Number of places (0 = no limit)",
        ),
    ) -> None:
        """Run /voice limit: limit the places of your voice channel."""
        texts = (await guild_lang(inter.guild))["Voice"]
        channel = await self.owned_channel(inter, texts)
        if channel and await self.apply(
            inter, texts, channel.edit(user_limit=places)
        ):
            key = "limit" if places else "noLimit"
            await self.answer(inter, texts, key, places=places)

    @staticmethod
    async def set_open(channel: disnake.VoiceChannel, is_open: bool) -> None:
        """Let everyone join the channel, or nobody."""
        guild = channel.guild
        if not is_open:
            # Before the rest: without the right to connect, the bot could
            # not manage nor delete the channel any more
            rights = channel.overwrites_for(guild.me)
            rights.update(connect=True, view_channel=True)
            await channel.set_permissions(guild.me, overwrite=rights)
        rights = channel.overwrites_for(guild.default_role)
        rights.update(connect=is_open)
        await channel.set_permissions(guild.default_role, overwrite=rights)

    @voice.sub_command(
        name="lock", description="Nobody else can join your voice channel"
    )
    async def lock(self, inter: GuildInter) -> None:
        """Run /voice lock: nobody else can join your voice channel."""
        texts = (await guild_lang(inter.guild))["Voice"]
        channel = await self.owned_channel(inter, texts)
        if channel and await self.apply(
            inter, texts, self.set_open(channel, is_open=False)
        ):
            await self.answer(inter, texts, "lock")

    @voice.sub_command(
        name="unlock", description="Everyone can join your voice channel"
    )
    async def unlock(self, inter: GuildInter) -> None:
        """Run /voice unlock: everyone can join your voice channel."""
        texts = (await guild_lang(inter.guild))["Voice"]
        channel = await self.owned_channel(inter, texts)
        if channel and await self.apply(
            inter, texts, self.set_open(channel, is_open=True)
        ):
            await self.answer(inter, texts, "unlock")

    async def other_member(
        self,
        inter: GuildInter,
        texts: Lang,
        channel: disnake.VoiceChannel,
        member: disnake.Member,
    ) -> bool:
        """Check that a member is someone else in the channel."""
        if member.id != inter.author.id and any(
            other.id == member.id for other in channel.members
        ):
            return True
        await self.answer(inter, texts, "notInChannel", member=member.mention)
        return False

    @voice.sub_command(
        name="kick", description="Disconnect a member from your voice channel"
    )
    async def kick(
        self,
        inter: GuildInter,
        member: disnake.Member = option(description="Member to disconnect"),
    ) -> None:
        """Run /voice kick: disconnect a member from your voice channel."""
        texts = (await guild_lang(inter.guild))["Voice"]
        channel = await self.owned_channel(inter, texts)
        if (
            channel
            and await self.other_member(inter, texts, channel, member)
            and await self.apply(inter, texts, member.edit(voice_channel=None))
        ):
            await self.answer(inter, texts, "kick", member=member.mention)

    @staticmethod
    async def give(
        channel: disnake.VoiceChannel,
        old: disnake.Member,
        new: disnake.Member,
    ) -> None:
        """Move the rights of the owner to another member."""
        await channel.set_permissions(new, overwrite=OWNER_RIGHTS)
        # The old owner can still come back in a locked channel
        await channel.set_permissions(
            old, overwrite=disnake.PermissionOverwrite(connect=True)
        )

    @voice.sub_command(
        name="transfer", description="Give your voice channel to a member"
    )
    async def transfer(
        self,
        inter: GuildInter,
        member: disnake.Member = option(description="New owner"),
    ) -> None:
        """Run /voice transfer: give your voice channel to a member."""
        texts = (await guild_lang(inter.guild))["Voice"]
        channel = await self.owned_channel(inter, texts)
        if not channel or not await self.other_member(
            inter, texts, channel, member
        ):
            return
        if member.bot:
            await self.answer(inter, texts, "bot")
            return
        if await self.apply(
            inter, texts, self.give(channel, inter.author, member)
        ):
            await Saver.execute(
                "UPDATE temp_voice_channels SET ownerID = %s "
                "WHERE channelID = %s",
                (member.id, channel.id),
            )
            await self.answer(inter, texts, "transfer", member=member.mention)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(VoiceControl(bot))
