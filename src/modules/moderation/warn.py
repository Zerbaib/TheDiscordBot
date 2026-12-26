"""The /warn, /warnings, /delwarn and /clearwarns commands."""

# B008: disnake reads the slash options from commands.Param defaults
# ruff: noqa: B008

import disnake
from disnake.ext import commands

from src.utils.hints import GuildInter, option
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.modlog import (
    Sanction,
    apply_auto_sanction,
    check_target,
    dm_sanction,
    finish_sanction,
    mod_error,
    send_log,
)
from src.utils.saver import Saver

GUILD_ONLY = disnake.InteractionContextTypes(guild=True)


async def log_removal(inter: GuildInter, key: str, **kwargs: object) -> None:
    """Send a removal from the history in the log channel.

    Args:
        inter (GuildInter): the interaction of the command
        key (str): the key in lang["Logs"], "delwarn" or "clearwarns"
        **kwargs: the values of the description
    """
    lang = get_language_file(inter.guild.preferred_locale)
    texts = lang["Logs"][key]
    embed = disnake.Embed(
        title=texts["title"].format(**kwargs),
        description=texts["description"].format(
            moderator=inter.author.mention, **kwargs
        ),
        color=disnake.Color.green(),
    )
    await send_log(inter.guild, embed)


class Warn(commands.Cog):
    """Cog of the /warn, /warnings, /delwarn and /clearwarns commands."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /warn /warnings /delwarn /clearwarns have been loaded")

    @commands.slash_command(
        name="warn",
        description="Warn a member",
        default_member_permissions=disnake.Permissions(moderate_members=True),
        contexts=GUILD_ONLY,
    )
    async def warn(
        self,
        inter: GuildInter,
        member: disnake.Member = option(description="Member to warn"),
        reason: str = option(
            default=None, max_length=512, description="Reason of the warn"
        ),
    ) -> None:
        """Run /warn: warn a member."""
        lang = get_language_file(inter.guild.preferred_locale)
        reason = reason or lang["Moderation"]["noReason"]
        error_key = check_target(inter, member)
        if error_key:
            await inter.response.send_message(
                embed=mod_error(lang, error_key), ephemeral=True
            )
            return
        await inter.response.defer()

        sanction = Sanction(inter.guild, member, inter.author, "warn", reason)
        await finish_sanction(inter, lang, sanction)
        await dm_sanction(sanction)

        auto = await apply_auto_sanction(inter.guild, member)
        if auto:
            action_name = lang["Moderation"]["actions"][auto.action] + (
                f" ({auto.duration})" if auto.duration else ""
            )
            await inter.followup.send(
                lang["AutoSanction"]["applied"].format(
                    user=member.mention,
                    action=action_name,
                    id=auto.case_id,
                )
            )

    @commands.slash_command(
        name="warnings",
        description="Show the sanctions of a member",
        default_member_permissions=disnake.Permissions(moderate_members=True),
        contexts=GUILD_ONLY,
    )
    async def warnings(
        self,
        inter: GuildInter,
        user: disnake.User = option(description="Member to check"),
    ) -> None:
        """Run /warnings: show the sanctions of a member."""
        lang = get_language_file(inter.guild.preferred_locale)
        texts = lang["Moderation"]["warnings"]
        rows = (
            await Saver.query(
                "SELECT id, type, reason, moderatorID, createdAt FROM "
                "sanctions WHERE guildID = %s AND userID = %s ORDER BY "
                "id DESC",
                (inter.guild.id, user.id),
            )
            or []
        )

        if not rows:
            embed = disnake.Embed(
                title=texts["title"].format(user=user.display_name),
                description=texts["empty"].format(user=user.mention),
                color=disnake.Color.green(),
            )
            await inter.response.send_message(embed=embed, ephemeral=True)
            return

        lines = [
            texts["line"].format(
                id=case_id,
                action=lang["Moderation"]["actions"].get(sanction, sanction),
                date=created_at,
                moderator=moderatorID,
                reason=reason,
            )
            for case_id, sanction, reason, moderatorID, created_at in rows[:10]
        ]
        counts: dict[str, int] = {}
        for row in rows:
            counts[row[1]] = counts.get(row[1], 0) + 1
        summary = " • ".join(
            f"{lang['Moderation']['actions'].get(k, k)}: `{v}`"
            for k, v in counts.items()
        )

        embed = disnake.Embed(
            title=texts["title"].format(user=user.display_name),
            description=summary + "\n\n" + "\n".join(lines),
            color=disnake.Color.orange(),
        )
        embed.set_thumbnail(url=user.display_avatar.url)
        embed.set_footer(text=texts["footer"].format(count=len(rows)))
        await inter.response.send_message(embed=embed, ephemeral=True)

    @commands.slash_command(
        name="delwarn",
        description="Remove a sanction from the history",
        default_member_permissions=disnake.Permissions(moderate_members=True),
        contexts=GUILD_ONLY,
    )
    async def delwarn(
        self,
        inter: GuildInter,
        case: int = option(
            min_value=1, description="Case number (see /warnings)"
        ),
    ) -> None:
        """Run /delwarn: remove a sanction from the history."""
        lang = get_language_file(inter.guild.preferred_locale)
        rows = await Saver.query(
            "SELECT userID, type, active FROM sanctions "
            "WHERE id = %s AND guildID = %s",
            (case, inter.guild.id),
        )
        if not rows:
            await inter.response.send_message(
                embed=mod_error(lang, "notFound", id=case), ephemeral=True
            )
            return

        user_id, action, active = rows[0]
        if action == "tempban" and active:
            # Its row holds the end of the ban: without it, the user would
            # never be unbanned
            await inter.response.send_message(
                embed=mod_error(lang, "activeTempban", id=case),
                ephemeral=True,
            )
            return

        await Saver.execute(
            "DELETE FROM sanctions WHERE id = %s AND guildID = %s",
            (case, inter.guild.id),
        )
        embed = disnake.Embed(
            title=lang["Moderation"]["delwarn"]["title"],
            description=lang["Moderation"]["delwarn"]["description"].format(
                id=case
            ),
            color=disnake.Color.green(),
        )
        await inter.response.send_message(embed=embed, ephemeral=True)
        await log_removal(
            inter,
            "delwarn",
            id=case,
            action=lang["Moderation"]["actions"].get(action, action),
            user=f"<@{user_id}>",
        )
        Log.log(
            f"DELWARN on {inter.guild.id} case {case} by {inter.author.id}"
        )

    @commands.slash_command(
        name="clearwarns",
        description="Remove all the warns of a member",
        default_member_permissions=disnake.Permissions(moderate_members=True),
        contexts=GUILD_ONLY,
    )
    async def clearwarns(
        self,
        inter: GuildInter,
        user: disnake.User = option(description="Member to clear"),
    ) -> None:
        """Run /clearwarns: remove all the warns of a member."""
        lang = get_language_file(inter.guild.preferred_locale)
        count = (
            await Saver.query(
                "SELECT COUNT(*) FROM sanctions WHERE guildID = %s AND "
                "userID = %s AND type = 'warn'",
                (inter.guild.id, user.id),
            )
        )[0][0]
        await Saver.execute(
            "DELETE FROM sanctions WHERE guildID = %s AND userID = %s "
            "AND type = 'warn'",
            (inter.guild.id, user.id),
        )
        embed = disnake.Embed(
            title=lang["Moderation"]["clearwarns"]["title"],
            description=lang["Moderation"]["clearwarns"]["description"].format(
                count=count, user=user.mention
            ),
            color=disnake.Color.green(),
        )
        await inter.response.send_message(embed=embed, ephemeral=True)
        if count:
            await log_removal(
                inter, "clearwarns", count=count, user=user.mention
            )
        Log.log(
            f"CLEARWARNS on {inter.guild.id} user {user.id} ({count}) by "
            f"{inter.author.id}"
        )


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Warn(bot))
