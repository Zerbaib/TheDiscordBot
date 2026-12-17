"""Temporary voice channels.

Joining the creation channel (/set voice) creates a voice channel owned by
the member, who is moved into it. The channel is deleted as soon as the
last member leaves it.

The ids of the temporary channels are kept in the temp_voice_channels
table, so the channels left empty while the bot was offline are deleted at
the next start.
"""

import time

import disnake
from disnake.ext import commands

from src.utils.guildconfig import get_config
from src.utils.logger import Log
from src.utils.saver import Saver

USER_LIMIT = 10
REQUIRED_PERMISSIONS = ("manage_channels", "move_members", "connect")


class CustomVoiceCog(commands.Cog):
    """Cog of the temporary voice channels."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot
        # Ids of the temporary channels
        self.temp_channels: set[int] = set()
        self.cleaned = False

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded and clean the leftover channels."""
        Log.info("🧰 CustomVoice has been loaded")
        # on_ready runs again after each reconnection
        if self.cleaned:
            return
        self.cleaned = True
        await self.clean_leftovers()

    async def clean_leftovers(self) -> None:
        """Delete the temporary channels left empty while offline."""
        rows = await Saver.query("SELECT channelID FROM temp_voice_channels")
        for (channel_id,) in rows:
            channel = self.bot.get_channel(channel_id)
            if not isinstance(channel, disnake.VoiceChannel):
                await self.forget(channel_id)
            elif channel.members:
                self.temp_channels.add(channel_id)
            else:
                await self.delete(channel)

    async def forget(self, channel_id: int) -> None:
        """Stop tracking a temporary channel."""
        self.temp_channels.discard(channel_id)
        await Saver.execute(
            "DELETE FROM temp_voice_channels WHERE channelID = %s",
            (channel_id,),
        )

    async def delete(self, channel: disnake.VoiceChannel) -> None:
        """Delete a temporary channel and stop tracking it."""
        await self.forget(channel.id)
        try:
            await channel.delete(reason="Empty temporary voice channel")
        except disnake.NotFound:
            return
        except disnake.HTTPException as e:
            Log.warn(
                f"TEMPORARY CHANNEL on {channel.guild.id}: failed to delete "
                f"{channel.id} ({e})"
            )
            return
        Log.log(
            f"TEMPORARY CHANNEL DELETED: {channel.name} (ID: {channel.id}) "
            f"on {channel.guild.name} (ID: {channel.guild.id})"
        )

    @commands.Cog.listener()
    async def on_guild_channel_delete(
        self, channel: disnake.abc.GuildChannel
    ) -> None:
        """Stop tracking a temporary channel deleted by someone else."""
        if channel.id in self.temp_channels:
            await self.forget(channel.id)

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: disnake.Member,
        before: disnake.VoiceState,
        after: disnake.VoiceState,
    ) -> None:
        """Create or delete a temporary channel."""
        if before.channel == after.channel:
            return
        left = before.channel
        if (
            isinstance(left, disnake.VoiceChannel)
            and left.id in self.temp_channels
            and not left.members
        ):
            await self.delete(left)
        if after.channel is None:
            return
        target_channel = (await get_config(member.guild.id))[
            "voice_table_channel"
        ]
        if after.channel.id == target_channel:
            await self.create(member, after.channel)

    async def create(
        self,
        member: disnake.Member,
        source: disnake.VoiceChannel | disnake.StageChannel,
    ) -> None:
        """Create a temporary channel for the member and move them in."""
        guild = member.guild
        category = source.category
        # The bot needs these permissions where the temporary channel
        # is created
        permissions = (category or source).permissions_for(guild.me)
        missing = [
            name
            for name in REQUIRED_PERMISSIONS
            if not getattr(permissions, name)
        ]
        if missing:
            Log.warn(
                f"TEMPORARY CHANNEL on {guild.id}: missing permissions "
                f"{', '.join(missing)} in {category or source}"
            )
            return
        overwrites: dict[
            disnake.Role | disnake.Member, disnake.PermissionOverwrite
        ] = {
            guild.default_role: disnake.PermissionOverwrite(connect=True),
            member: disnake.PermissionOverwrite(
                connect=True, manage_channels=True, move_members=True
            ),
        }
        try:
            channel = await guild.create_voice_channel(
                name=member.display_name,
                category=category,
                overwrites=overwrites,
                user_limit=USER_LIMIT,
            )
        except disnake.HTTPException as e:
            Log.warn(
                f"TEMPORARY CHANNEL on {guild.id}: failed to create ({e})"
            )
            return
        self.temp_channels.add(channel.id)
        await Saver.execute(
            "INSERT INTO temp_voice_channels "
            "(channelID, guildID, ownerID, createdAt) "
            "VALUES (%s, %s, %s, %s)",
            (channel.id, guild.id, member.id, int(time.time())),
        )
        Log.log(
            f"TEMPORARY CHANNEL CREATED: {channel.name} (ID: {channel.id}) "
            f"on {guild.name} (ID: {guild.id})"
        )
        try:
            await member.move_to(channel)
        except disnake.HTTPException as e:
            # The member left before the move: nobody will ever leave the
            # channel, so delete it now
            Log.warn(f"TEMPORARY CHANNEL on {guild.id}: failed to move ({e})")
            await self.delete(channel)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(CustomVoiceCog(bot))
