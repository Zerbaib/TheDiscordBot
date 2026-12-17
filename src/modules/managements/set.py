"""The /set command."""

# B008: disnake reads the slash options from commands.Param defaults
# ruff: noqa: B008

import disnake
from disnake.ext import commands

from src.utils.guildconfig import format_config, set_config, settings
from src.utils.hints import GuildInter, option
from src.utils.lang import get_language_file
from src.utils.logger import Log

GUILD_ONLY = disnake.InteractionContextTypes(guild=True)
RESET_CHOICES = {
    "Welcome channel": "welcome_channel",
    "Leave channel": "leave_channel",
    "Log channel": "log_channel",
    "Voice creation channel": "voice_table_channel",
    "Ticket category": "ticket_category",
    "Ticket panel channel": "ticket_panel_channel",
    "Support role": "support_role",
    "Suggestion channel": "suggestion_channel",
}


class Set(commands.Cog):
    """Cog of the /set command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /set has been loaded")

    async def save(
        self,
        inter: GuildInter,
        key: str,
        target: disnake.abc.GuildChannel | disnake.Role | None,
    ) -> None:
        """Save a setting and answer with the new config."""
        lang = get_language_file(inter.guild.preferred_locale)
        texts = lang["Config"]
        await set_config(inter.guild.id, key, target.id if target else None)
        description = texts["updated"].format(
            key=texts["keys"][key],
            value=target.mention if target else texts["notSet"],
        )
        embed = disnake.Embed(
            title=texts["title"],
            description=description,
            color=disnake.Color.green(),
        )
        embed.add_field(
            name=texts["current"],
            value=await format_config(inter.guild, lang),
            inline=False,
        )
        await inter.response.send_message(embed=embed, ephemeral=True)
        Log.log(
            f"SETTING on {inter.guild.id} [+] {key} = "
            f"{target.id if target else None} by {inter.author.id}"
        )

    @commands.slash_command(
        name="set",
        description="Configure the bot",
        default_member_permissions=disnake.Permissions(administrator=True),
        contexts=GUILD_ONLY,
    )
    async def set_command(self, inter: GuildInter) -> None:
        """Run /set: configure the bot."""
        pass

    @set_command.sub_command(
        name="welcome",
        description="Channel where the new members are welcomed",
    )
    async def welcome(
        self,
        inter: GuildInter,
        channel: disnake.TextChannel = option(description="Welcome channel"),
    ) -> None:
        """Run /set welcome: channel where the new members are welcomed."""
        await self.save(inter, "welcome_channel", channel)

    @set_command.sub_command(
        name="leave", description="Channel where the departures are announced"
    )
    async def leave(
        self,
        inter: GuildInter,
        channel: disnake.TextChannel = option(description="Leave channel"),
    ) -> None:
        """Run /set leave: channel where the departures are announced."""
        await self.save(inter, "leave_channel", channel)

    @set_command.sub_command(
        name="logs", description="Channel of the server logs and sanctions"
    )
    async def logs(
        self,
        inter: GuildInter,
        channel: disnake.TextChannel = option(description="Log channel"),
    ) -> None:
        """Run /set logs: channel of the server logs and sanctions."""
        await self.save(inter, "log_channel", channel)

    @set_command.sub_command(
        name="voice",
        description="Voice channel to join to create a temporary one",
    )
    async def voice(
        self,
        inter: GuildInter,
        channel: disnake.VoiceChannel = option(
            description="Voice creation channel"
        ),
    ) -> None:
        """Run /set voice: channel to join to create a temporary one."""
        await self.save(inter, "voice_table_channel", channel)

    @set_command.sub_command(
        name="support",
        description="Role of the support team (access to the tickets)",
    )
    async def support(
        self,
        inter: GuildInter,
        role: disnake.Role = option(description="Support role"),
    ) -> None:
        """Run /set support: role of the support team (sees the tickets)."""
        await self.save(inter, "support_role", role)

    @set_command.sub_command(
        name="suggestions",
        description="Channel where the suggestions are posted and voted",
    )
    async def suggestions(
        self,
        inter: GuildInter,
        channel: disnake.TextChannel = option(
            description="Suggestion channel"
        ),
    ) -> None:
        """Run /set suggestions: channel of the suggestions."""
        await self.save(inter, "suggestion_channel", channel)

    @set_command.sub_command(name="reset", description="Unset a setting")
    async def reset(
        self,
        inter: GuildInter,
        setting: str = option(
            choices=RESET_CHOICES, description="Setting to unset"
        ),
    ) -> None:
        """Run /set reset: unset a setting."""
        if setting not in settings:
            return
        await self.save(inter, setting, None)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Set(bot))
