"""The /botinfo command."""

from datetime import UTC, datetime
from pathlib import Path

import disnake
from disnake.ext import commands

from src.data.var import files
from src.utils.error import error_embed as error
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
        try:
            bot = self.bot
            embed = disnake.Embed(
                title=f"Bot Info - {bot.user.name}",
                color=disnake.Color.blue(),
                timestamp=datetime.now(UTC),
            )

            owner_id = bot.owner_id or (await bot.application_info()).owner.id
            owner = bot.get_user(owner_id) or await bot.fetch_user(owner_id)
            version = (
                Path(files["version"]).read_text(encoding="utf-8").strip()
            )

            embed.set_thumbnail(url=bot.user.display_avatar.url)
            embed.add_field(
                name="Bot ID", value=f"```{bot.user.id}```", inline=True
            )
            embed.add_field(
                name="Bot Version", value=f"```{version}```", inline=True
            )
            embed.add_field(
                name="Owner", value=f"```{owner.name}```", inline=False
            )
            embed.add_field(
                name="Servers", value=f"```{len(bot.guilds)}```", inline=True
            )
            embed.add_field(
                name="Users", value=f"```{len(bot.users)}```", inline=True
            )
            embed.add_field(
                name="Slash Commands",
                value=f"```{len(bot.slash_commands)}```",
                inline=True,
            )
            embed.add_field(
                name="Created At",
                value=f"```{bot.user.created_at:%Y-%m-%d %H:%M:%S}```",
                inline=False,
            )
            embed.set_footer(
                text=f"Requested by {ctx.author.display_name}",
                icon_url=ctx.author.display_avatar.url,
            )

            await ctx.send(embed=embed, ephemeral=True)
        except Exception as e:
            Log.error("Failed to get server information")
            Log.error(e)
            await ctx.send(embed=error(e))
            return


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(BotInfo(bot))
