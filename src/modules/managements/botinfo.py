"""The /botinfo command."""

from datetime import UTC, datetime

import disnake
from disnake.ext import commands

from src.data.var import Version
from src.utils.guildconfig import guild_lang
from src.utils.hints import Inter
from src.utils.logger import Log


class BotInfo(commands.Cog):
    """Cog of the /botinfo command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /botinfo has been loaded")
        pass

    @commands.slash_command(
        name="botinfo", description="Get information about the bot"
    )
    async def botinfo(self, ctx: Inter) -> None:
        """Run /botinfo: get information about the bot."""
        lang = await guild_lang(ctx.guild, ctx.locale)
        texts = lang["BotInfo"]
        bot = self.bot
        embed = disnake.Embed(
            title=texts["title"].format(name=bot.user.name),
            color=disnake.Color.blue(),
            timestamp=datetime.now(UTC),
        )

        owner_id = bot.owner_id or (await bot.application_info()).owner.id
        owner = bot.get_user(owner_id) or await bot.fetch_user(owner_id)
        version = Version.get_local()

        embed.set_thumbnail(url=bot.user.display_avatar.url)
        embed.add_field(
            name=texts["id"], value=f"```{bot.user.id}```", inline=True
        )
        embed.add_field(
            name=texts["version"], value=f"```{version}```", inline=True
        )
        embed.add_field(
            name=texts["owner"], value=f"```{owner.name}```", inline=False
        )
        embed.add_field(
            name=texts["servers"],
            value=f"```{len(bot.guilds)}```",
            inline=True,
        )
        embed.add_field(
            name=texts["users"], value=f"```{len(bot.users)}```", inline=True
        )
        embed.add_field(
            name=texts["commands"],
            value=f"```{len(bot.slash_commands)}```",
            inline=True,
        )
        embed.add_field(
            name=texts["createdAt"],
            value=f"```{bot.user.created_at:%Y-%m-%d %H:%M:%S}```",
            inline=False,
        )
        embed.set_footer(
            text=lang["Info"]["requestedBy"].format(
                user=ctx.author.display_name
            ),
            icon_url=ctx.author.display_avatar.url,
        )

        await ctx.send(embed=embed, ephemeral=True)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(BotInfo(bot))
