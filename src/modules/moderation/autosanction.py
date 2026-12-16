"""The /autosanction command."""

import disnake
from disnake.ext import commands

from src.utils.duration import format_duration, parse_duration
from src.utils.error import error_embed as error
from src.utils.hints import GuildInter, option
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.modlog import MAX_TIMEOUT, mod_error
from src.utils.saver import Saver

GUILD_ONLY = disnake.InteractionContextTypes(guild=True)
ACTION_CHOICES = {
    "Timeout": "timeout",
    "Kick": "kick",
    "Temporary ban": "tempban",
    "Ban": "ban",
}
MAX_RULES = 10


class AutoSanction(commands.Cog):
    """Cog of the /autosanction command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /autosanction has been loaded")

    @commands.slash_command(
        name="autosanction",
        default_member_permissions=disnake.Permissions(manage_guild=True),
        contexts=GUILD_ONLY,
    )
    async def autosanction(self, inter: GuildInter) -> None:
        """Group the /autosanction sub commands."""
        pass

    @autosanction.sub_command(
        name="add",
        description=(
            "Sanction a member automatically when they reach a number of warns"
        ),
    )
    async def add(
        self,
        inter: GuildInter,
        warns: int = option(
            min_value=1,
            max_value=50,
            description="Number of warns that triggers the sanction",
        ),
        action: str = option(
            choices=ACTION_CHOICES, description="Sanction to apply"
        ),
        duration: str = option(
            default=None,
            description="Duration for timeout / temporary ban, "
            "e.g. 1h, 1d, 1w",
        ),
    ) -> None:
        """Run /autosanction add: sanction a member at a number of warns."""
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            texts = lang["AutoSanction"]
            seconds = None
            if action in ("timeout", "tempban"):
                seconds = parse_duration(duration)
                if not seconds:
                    await inter.response.send_message(
                        embed=mod_error(lang, "invalidDuration"),
                        ephemeral=True,
                    )
                    return
                if action == "timeout" and seconds > MAX_TIMEOUT:
                    await inter.response.send_message(
                        embed=mod_error(lang, "tooLong"), ephemeral=True
                    )
                    return

            exists = Saver.query(
                "SELECT 1 FROM auto_sanctions WHERE guildID = %s AND warns = "
                "%s",
                (inter.guild.id, warns),
            )
            count = Saver.query(
                "SELECT COUNT(*) FROM auto_sanctions WHERE guildID = %s",
                (inter.guild.id,),
            )[0][0]
            if not exists and count >= MAX_RULES:
                await inter.response.send_message(
                    texts["tooMany"].format(max=MAX_RULES), ephemeral=True
                )
                return

            Saver.execute(
                "REPLACE INTO auto_sanctions (guildID, warns, action, "
                "duration) VALUES (%s, %s, %s, %s)",
                (inter.guild.id, warns, action, seconds),
            )
            action_name = lang["Moderation"]["actions"][action]
            if seconds:
                action_name += f" ({format_duration(seconds)})"
            await inter.response.send_message(
                texts["added"].format(warns=warns, action=action_name),
                ephemeral=True,
            )
            Log.log(
                f"AUTOSANCTION on {inter.guild.id} rule {warns} warns -> "
                f"{action} {seconds} by {inter.author.id}"
            )
        except Exception as e:
            Log.error("Failed to execute /autosanction add")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @autosanction.sub_command(
        name="remove", description="Remove an auto-sanction rule"
    )
    async def remove(
        self,
        inter: GuildInter,
        warns: int = option(
            min_value=1,
            max_value=50,
            description="Number of warns of the rule to remove",
        ),
    ) -> None:
        """Run /autosanction remove: remove an auto-sanction rule."""
        try:
            texts = get_language_file(inter.guild.preferred_locale)[
                "AutoSanction"
            ]
            if not Saver.query(
                "SELECT 1 FROM auto_sanctions WHERE guildID = %s AND warns = "
                "%s",
                (inter.guild.id, warns),
            ):
                await inter.response.send_message(
                    texts["notFound"].format(warns=warns), ephemeral=True
                )
                return
            Saver.execute(
                "DELETE FROM auto_sanctions WHERE guildID = %s AND warns = %s",
                (inter.guild.id, warns),
            )
            await inter.response.send_message(
                texts["removed"].format(warns=warns), ephemeral=True
            )
        except Exception as e:
            Log.error("Failed to execute /autosanction remove")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)

    @autosanction.sub_command(
        name="list", description="Show the auto-sanction rules"
    )
    async def list_rules(self, inter: GuildInter) -> None:
        """Run /autosanction list: show the auto-sanction rules."""
        try:
            lang = get_language_file(inter.guild.preferred_locale)
            texts = lang["AutoSanction"]
            rows = (
                Saver.query(
                    "SELECT warns, action, duration FROM auto_sanctions "
                    "WHERE guildID = %s ORDER BY warns",
                    (inter.guild.id,),
                )
                or []
            )
            lines: list[str] = []
            for warns, action, seconds in rows:
                action_name = lang["Moderation"]["actions"].get(action, action)
                if seconds:
                    action_name += f" ({format_duration(seconds)})"
                lines.append(
                    texts["line"].format(warns=warns, action=action_name)
                )
            embed = disnake.Embed(
                title=texts["title"],
                description="\n".join(lines) if lines else texts["empty"],
                color=disnake.Color.orange(),
            )
            await inter.response.send_message(embed=embed, ephemeral=True)
        except Exception as e:
            Log.error("Failed to execute /autosanction list")
            Log.error(e)
            await inter.send(embed=error(e), ephemeral=True)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(AutoSanction(bot))
