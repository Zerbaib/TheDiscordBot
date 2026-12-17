"""Welcome and leave messages."""

import asyncio
from io import BytesIO

import disnake
from disnake.ext import commands
from PIL import Image, ImageDraw, ImageFont

from src.data.var import files
from src.utils.guildconfig import get_config, text_channel
from src.utils.images import circle
from src.utils.logger import Log


def draw_banner(
    avatar: bytes, name: str, guild_name: str, count: int
) -> BytesIO:
    """Draw the welcome banner (CPU bound: run it in a thread)."""
    banner = Image.open(files["join_banner"])
    pfp = circle(Image.open(BytesIO(avatar)), (250, 250))
    banner.paste(pfp, (175, 50), pfp)
    draw = ImageDraw.Draw(banner)
    font = ImageFont.truetype(files["police"], 60)
    draw.text((475, 95), name, font=font, fill="#4f5053")
    font = ImageFont.truetype(files["police"], 40)
    text = f"Welcome on {guild_name}"
    text2 = f"You are the {count}th member"
    draw.text((475, 180), text, font=font, fill="#4f5053")
    draw.text((475, 220), text2, font=font, fill="#4f5053")
    buffer = BytesIO()
    banner.save(buffer, "JPEG")
    buffer.seek(0)
    return buffer


class Members(commands.Cog):
    """Cog announcing the arrivals and departures."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot

    async def gen_banner(self, member: disnake.Member) -> BytesIO | None:
        """Generate the welcome banner of a member."""
        try:
            # The avatar is drawn at 250 px: no need to download it bigger
            avatar = await member.display_avatar.with_size(256).read()
            return await asyncio.to_thread(
                draw_banner,
                avatar,
                member.display_name,
                member.guild.name,
                len(member.guild.members),
            )
        except Exception as e:
            Log.error(e)
            return None

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🧰 Members log has been loaded")
        pass

    @commands.Cog.listener()
    async def on_member_join(self, member: disnake.Member) -> None:
        """Log the member join event."""
        Log.log(
            f"MEMBER [+] {member.name} (ID: {member.id}) | Now: "
            f"{len(member.guild.members)} members on {member.guild.name} "
            f"(ID: {member.guild.id})"
        )
        config = await get_config(member.guild.id)
        join_channel = text_channel(member.guild, config["welcome_channel"])
        if not join_channel:
            return
        banner = await self.gen_banner(member)
        if banner:
            await join_channel.send(
                member.mention,
                file=disnake.File(banner, filename="welcome.jpg"),
            )
            return
        embed = disnake.Embed(
            title="Member Joined",
            description=f"{member.mention} has joined the server!",
            color=disnake.Color.green(),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        await join_channel.send(embed=embed)

    @commands.Cog.listener()
    async def on_member_remove(self, member: disnake.Member) -> None:
        """Log the member remove event."""
        Log.log(
            f"MEMBER [-] {member.name} (ID: {member.id}) | Now: "
            f"{len(member.guild.members)} members on {member.guild.name} "
            f"(ID: {member.guild.id})"
        )
        config = await get_config(member.guild.id)
        leave_channel = text_channel(member.guild, config["leave_channel"])
        if not leave_channel:
            return
        embed = disnake.Embed(
            title="Member Left",
            description=f"{member.mention} has left the server!",
            color=disnake.Color.red(),
        )
        # display_avatar: avatar is None without a custom avatar
        embed.set_thumbnail(url=member.display_avatar.url)
        await leave_channel.send(embed=embed)


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Members(bot))
