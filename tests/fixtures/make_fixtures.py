"""Builds the test artwork in this folder. Each image covers one kind of art that
tends to stitch badly. Run it from the repo root:

    python tests/fixtures/make_fixtures.py

Everything is drawn from code, so the files can be rebuilt any time. The photo is
scikit-image's "coffee" sample, which is CC0 (public domain).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from skimage import data

HERE = Path(__file__).parent
SIZE = 800
SUPERSAMPLE = 4  # draw big, then shrink, so edges are smooth like real exported art

NAVY = (29, 43, 83)
RED = (228, 87, 46)
YELLOW = (243, 193, 58)
WHITE = (255, 255, 255)
BLACK = (20, 20, 20)
CREAM = (250, 246, 238)


def _shrink(big: Image.Image) -> Image.Image:
    return big.resize((SIZE, SIZE), Image.Resampling.LANCZOS)


def make_logo() -> Image.Image:
    """Flat colors, smooth edges, transparent background, one thin ring near min size."""
    s = SIZE * SUPERSAMPLE
    image = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    k = SUPERSAMPLE

    draw.ellipse((40 * k, 40 * k, 760 * k, 760 * k), fill=NAVY)
    draw.ellipse((80 * k, 80 * k, 720 * k, 720 * k), outline=WHITE, width=10 * k)
    draw.ellipse((470 * k, 190 * k, 590 * k, 310 * k), fill=YELLOW)
    draw.polygon([(150 * k, 560 * k), (330 * k, 260 * k), (510 * k, 560 * k)], fill=RED)
    draw.polygon([(360 * k, 560 * k), (500 * k, 340 * k), (650 * k, 560 * k)], fill=WHITE)
    draw.rectangle((150 * k, 580 * k, 650 * k, 610 * k), fill=YELLOW)
    return _shrink(image)


def make_lineart() -> Image.Image:
    """Black strokes from hairline to thick, closed and open paths, tiny specks."""
    s = SIZE * SUPERSAMPLE
    image = Image.new("RGB", (s, s), WHITE)
    draw = ImageDraw.Draw(image)
    k = SUPERSAMPLE

    draw.rounded_rectangle((60 * k, 60 * k, 740 * k, 740 * k), radius=60 * k, outline=BLACK, width=6 * k)
    draw.ellipse((220 * k, 220 * k, 580 * k, 580 * k), outline=BLACK, width=14 * k)
    draw.arc((120 * k, 120 * k, 400 * k, 400 * k), start=200, end=340, fill=BLACK, width=3 * k)
    draw.line((100 * k, 700 * k, 700 * k, 100 * k), fill=BLACK, width=1 * k)
    zigzag = [(120 * k + i * 70 * k, (640 if i % 2 else 680) * k) for i in range(9)]
    draw.line(zigzag, fill=BLACK, width=2 * k, joint="curve")
    for i in range(12):
        x, y = (480 + (i % 4) * 40) * k, (620 + (i // 4) * 30) * k
        draw.ellipse((x, y, x + 3 * k, y + 3 * k), fill=BLACK)
    return _shrink(image)


def make_text() -> Image.Image:
    """Lettering at sizes from easy to unstitchable."""
    image = Image.new("RGB", (SIZE, SIZE), CREAM)
    draw = ImageDraw.Draw(image)

    lines = [
        ("STITCH", 150, BLACK, 120),
        ("made in small batches", 52, RED, 330),
        ("small print that will not survive", 22, BLACK, 450),
        ("tiny legal text, size 11", 11, BLACK, 520),
    ]
    for text, size, color, y in lines:
        font = ImageFont.load_default(size=size)
        width = draw.textlength(text, font=font)
        draw.text(((SIZE - width) / 2, y), text, font=font, fill=color)

    draw.rectangle((150, 600, 650, 606), fill=RED)
    return image


def make_gradient() -> Image.Image:
    """Linear background gradient, radial gradient circle, and a soft blurred shadow."""
    rows = np.linspace(0.0, 1.0, SIZE)[:, None, None]
    top, bottom = np.array([40, 30, 110]), np.array([240, 120, 160])
    background = (top * (1 - rows) + bottom * rows) * np.ones((1, SIZE, 1))
    image = Image.fromarray(background.astype(np.uint8), "RGB")

    shadow = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(shadow).ellipse((230, 260, 610, 640), fill=150)
    shadow = shadow.filter(ImageFilter.GaussianBlur(30))
    image.paste((10, 5, 30), mask=shadow)

    yy, xx = np.mgrid[0:SIZE, 0:SIZE]
    distance = np.hypot(xx - 400, yy - 400) / 180.0
    inner, outer = np.array([255, 230, 90]), np.array([230, 90, 30])
    t = np.clip(distance, 0, 1)[..., None]
    sun = (inner * (1 - t) + outer * t).astype(np.uint8)
    mask = Image.fromarray(((distance <= 1.0) * 255).astype(np.uint8), "L")
    image.paste(Image.fromarray(sun, "RGB"), mask=mask)
    return image


def make_photo() -> Image.Image:
    return Image.fromarray(data.coffee(), "RGB")


def main() -> None:
    make_logo().save(HERE / "logo.png", optimize=True)
    make_lineart().save(HERE / "lineart.png", optimize=True)
    make_text().save(HERE / "text.png", optimize=True)
    make_gradient().save(HERE / "gradient.png", optimize=True)
    make_photo().save(HERE / "photo.jpg", quality=85)
    for path in sorted(HERE.glob("*.*")):
        if path.suffix in {".png", ".jpg"}:
            print(f"{path.name:14} {path.stat().st_size / 1024:6.1f} KB")


if __name__ == "__main__":
    main()
