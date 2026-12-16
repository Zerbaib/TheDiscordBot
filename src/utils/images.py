"""Image helpers shared by the rank card and the welcome banner."""

from PIL import Image, ImageChops, ImageDraw


def circle(pfp: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Crop an avatar into a circle."""
    # Pillow types resize with numpy arrays, unknown without numpy
    pfp = pfp.resize(size, Image.Resampling.LANCZOS).convert("RGBA")  # pyright: ignore[reportUnknownMemberType]
    bigsize = (pfp.size[0] * 3, pfp.size[1] * 3)
    mask = Image.new("L", bigsize, 0)
    draw = ImageDraw.Draw(mask)
    draw.ellipse((0, 0, *bigsize), fill=255)
    mask = mask.resize(pfp.size, Image.Resampling.LANCZOS)  # pyright: ignore[reportUnknownMemberType]
    mask = ImageChops.darker(mask, pfp.split()[-1])
    pfp.putalpha(mask)
    return pfp
