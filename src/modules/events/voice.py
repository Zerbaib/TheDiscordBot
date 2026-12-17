"""Temporary voice channels."""

import asyncio

import disnake
from disnake.ext import commands

from src.utils.guildconfig import get_config
from src.utils.logger import Log

# Seconds before an empty temporary channel is deleted
EMPTY_DELAY = 3


class CustomVoiceCog(commands.Cog):
    """Cog of the temporary voice channels."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot
        # id of a temporary channel -> loop time of its creation
        self.temp_channels: dict[int, float] = {}

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🧰 CustomVoice has been loaded")
        self.bot.loop.create_task(self.delete_temporary_channels())
        pass

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: disnake.Member,
        before: disnake.VoiceState,
        after: disnake.VoiceState,
    ) -> None:
        """Handle a voice state change."""
        if not after.channel or after.channel == before.channel:
            return
        target_channel = (await get_config(member.guild.id))[
            "voice_table_channel"
        ]
        if not target_channel or after.channel.id != target_channel:
            return
        guild = member.guild
        category = after.channel.category
        # The bot needs these permissions where the temporary channel
        # is created
        permissions = (category or after.channel).permissions_for(guild.me)
        missing = [
            name
            for name in ("manage_channels", "move_members", "connect")
            if not getattr(permissions, name)
        ]
        if missing:
            Log.warn(
                f"TEMPORARY CHANNEL on {guild.id}: missing permissions "
                f"{', '.join(missing)} in {category or after.channel}"
            )
            return
        try:
            overwrites: dict[
                disnake.Role | disnake.Member, disnake.PermissionOverwrite
            ] = {
                guild.default_role: disnake.PermissionOverwrite(connect=True),
                member: disnake.PermissionOverwrite(
                    connect=True, manage_channels=True
                ),
            }
            channel = await guild.create_voice_channel(
                name=member.display_name,
                category=category,
                overwrites=overwrites,
                user_limit=10,
            )
            self.temp_channels[channel.id] = asyncio.get_event_loop().time()
            Log.log(
                f"TEMPORARY CHANNEL CREATED: {channel.name} (ID: "
                f"{channel.id}) on {guild.name} (ID: {guild.id})"
            )
            await member.move_to(channel)
        except disnake.HTTPException as e:
            Log.warn(
                f"TEMPORARY CHANNEL on {guild.id}: failed to create or move "
                f"({e})"
            )

    async def delete_temporary_channels(self) -> None:
        """Delete the empty temporary channels."""
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            current_time = asyncio.get_event_loop().time()
            for channel_id, created_time in list(self.temp_channels.items()):
                channel = self.bot.get_channel(channel_id)
                if not isinstance(channel, disnake.VoiceChannel):
                    self.temp_channels.pop(channel_id)
                    continue
                if (
                    len(channel.members) == 0
                    and current_time - created_time >= EMPTY_DELAY
                ):
                    await channel.delete()
                    Log.log(
                        f"TEMPORARY CHANNEL DELETED: {channel.name} (ID: "
                        f"{channel.id}) on {channel.guild.name} (ID: "
                        f"{channel.guild.id})"
                    )
                    self.temp_channels.pop(channel_id)
            await asyncio.sleep(1)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(CustomVoiceCog(bot))
