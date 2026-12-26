"""The /rank command."""

import asyncio
from io import BytesIO
from typing import Any

import disnake
from disnake.ext import commands
from PIL import Image, ImageDraw, ImageFont

from src.data.var import files, folders, get_rank_info_config
from src.utils.guildconfig import guild_lang
from src.utils.hints import GuildInter, Lang, Row
from src.utils.images import circle
from src.utils.logger import Log
from src.utils.saver import Saver

BAR_SIZE = 20
TEXT_COLOR = "#3d403e"
OVERLAY_COLOR = (87, 86, 84, 128)


def grade_progress(
    rank_grade: dict[str, Any], grade: str | None, xp: int
) -> float:
    """Progress (0 to 1) between the current grade and the next one."""
    names = list(rank_grade)
    current = grade if grade in rank_grade else names[0]
    index = names.index(current)
    if index + 1 >= len(names):
        return 1.0
    start, end = rank_grade[current], rank_grade[names[index + 1]]
    return min(max((xp - start) / (end - start), 0.0), 1.0)


def draw_centered(image: Image.Image, text: str, size: int, top: int) -> None:
    """Draw a text centered horizontally."""
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(files["police"], size)
    box = draw.textbbox((0, 0), text, font=font)
    left = (image.width - (box[2] - box[0])) // 2
    draw.text((left, top), text, font=font, fill=TEXT_COLOR)


def draw_grade(background: Image.Image, liaison_name: str, grade: str) -> None:
    """Draw the icon and the name of the grade."""
    icon = Image.open(f"{folders['img']}icon/{liaison_name}.png")
    # Pillow types resize with numpy arrays, unknown without numpy
    icon = icon.resize((250, 250)).convert("RGBA")  # pyright: ignore[reportUnknownMemberType]
    background.paste(icon, (300, 90), icon)
    draw_centered(background, grade, 24, 380)


def draw_stats(
    background: Image.Image, name: str, level: str, xp: str
) -> Image.Image:
    """Draw the name, the level and the XP on a transparent overlay."""
    overlay = Image.new("RGBA", background.size, (255, 255, 255, 0))
    draw = ImageDraw.Draw(overlay)
    big = ImageFont.truetype(files["police"], 28)
    small = ImageFont.truetype(files["police"], 24)
    draw.text((25, 25), name, font=big, fill=OVERLAY_COLOR)
    draw.text((30, 50), level, font=small, fill=OVERLAY_COLOR)
    draw.text((30, 75), xp, font=small, fill=OVERLAY_COLOR)
    return Image.alpha_composite(background.convert("RGBA"), overlay)


def draw_progress(background: Image.Image, progress: float) -> None:
    """Draw the progress bar towards the next grade."""
    filled = int(progress * BAR_SIZE)
    bar = "█" * filled + "░" * (BAR_SIZE - filled)
    draw = ImageDraw.Draw(background)
    font = ImageFont.truetype(files["police"], 20)
    box = draw.textbbox((0, 0), f"[{bar}]", font=font)
    left = (background.width - (box[2] - box[0])) // 2
    text = f"[{bar}] {int(progress * 100)}%"
    draw.text((left, 340), text, font=font, fill=TEXT_COLOR)


class Rank(commands.Cog):
    """Cog of the /rank command."""

    def __init__(self, bot: commands.Bot) -> None:
        """Store the bot instance."""
        self.bot = bot
        self.data_table = "ranking"
        self.table_liaison = get_rank_info_config("liaison")
        self.rank_grade = get_rank_info_config("grade")

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Log that the cog is loaded."""
        Log.info("🔩 /rank has been loaded")

    def draw_card(
        self, name: str, row: Row, avatar: bytes, texts: Lang
    ) -> BytesIO:
        """Draw the rank card (CPU bound: run it in a thread)."""
        xp, level, grade = row
        background = Image.open(files["wallpaper"])
        liaison_name = self.table_liaison.get(grade)
        if liaison_name:
            draw_grade(background, liaison_name, grade)
        elif grade is not None:
            # No grade yet (not enough XP) draws no icon, that is expected
            Log.warn(f"No icon for the grade {grade}")
        background = draw_stats(
            background,
            name,
            texts["level"].format(level=level),
            texts["xp"].format(xp=xp),
        )
        draw_progress(background, grade_progress(self.rank_grade, grade, xp))
        pfp = circle(Image.open(BytesIO(avatar)).convert("RGBA"), (125, 125))
        background.paste(pfp, (700, 30), pfp)
        buffer = BytesIO()
        background.save(buffer, "PNG")
        buffer.seek(0)
        return buffer

    async def build_card(
        self, user: disnake.Member, row: Row, texts: Lang
    ) -> BytesIO:
        """Download the avatar, then draw the card off the event loop."""
        # The avatar is drawn at 125 px: no need to download it bigger
        avatar = await user.display_avatar.with_size(256).read()
        return await asyncio.to_thread(
            self.draw_card, user.display_name, row, avatar, texts
        )

    @commands.slash_command(name="rank", description="Check your rank")
    async def rank(
        self,
        ctx: GuildInter,
        member: disnake.Member | None = None,
    ) -> None:
        """Run /rank: check your rank."""
        # Drawing the card can take more than the 3 seconds Discord gives
        await ctx.response.defer()
        texts = (await guild_lang(ctx.guild))["Ranking"]
        user = member or ctx.author
        rows = None
        if not user.bot:
            rows = await Saver.fetch(
                self.data_table,
                [f"userID = {user.id}", f"guildID = {ctx.guild.id}"],
                ["xp", "level", "grade"],
            )
        if not rows:
            key = "isBot" if user.bot else "notRank"
            embed = disnake.Embed(
                title=texts["rank"]["title"],
                description=texts["rank"]["errors"][key].format(
                    mention=user.mention
                ),
                color=disnake.Color.blurple(),
            )
            await ctx.send(embed=embed)
            return
        card = await self.build_card(user, rows[0], texts["card"])
        await ctx.send(file=disnake.File(card, filename="rank.png"))


def setup(bot: commands.Bot) -> None:
    """Add the cog to the bot."""
    bot.add_cog(Rank(bot))
