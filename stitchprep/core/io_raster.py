"""Load artwork and resize it to its real stitched size.

After this step one pixel is 1 / px_per_mm millimeters, so every later step can
turn pixels into millimeters with a single division."""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from stitchprep.core.config import Config

SUPPORTED_FORMATS = ("PNG", "JPEG")

# Pixels at least this opaque (out of 255) are part of the design.
ALPHA_OPAQUE = 128

# Upper limit on the working image, to keep memory use sane (5000 x 5000).
MAX_WORK_PIXELS = 25_000_000


class ArtworkError(ValueError):
    """The artwork can't be used as is. The message says why."""


@dataclass(frozen=True)
class Raster:
    """Artwork at working resolution. Arrays are read-only."""

    rgb: np.ndarray  # (height, width, 3) uint8
    opaque: np.ndarray  # (height, width) bool, False where the fabric shows
    px_per_mm: float

    @property
    def width_mm(self) -> float:
        return self.rgb.shape[1] / self.px_per_mm

    @property
    def height_mm(self) -> float:
        return self.rgb.shape[0] / self.px_per_mm


def load_raster(source: Path | str | bytes, config: Config) -> Raster:
    image = ImageOps.exif_transpose(_open(source)).convert("RGBA")

    height_mm = config.target_width_mm * image.height / image.width
    _check_fits(height_mm, config)

    width_px = round(config.target_width_mm * config.px_per_mm)
    height_px = max(1, round(height_mm * config.px_per_mm))
    _check_work_size(width_px, height_px)

    # Pillow premultiplies alpha when resizing RGBA, so edges don't pick up dark fringes.
    pixels = np.asarray(image.resize((width_px, height_px), Image.Resampling.LANCZOS))
    rgb = pixels[..., :3].copy()
    opaque = pixels[..., 3] >= ALPHA_OPAQUE
    rgb.flags.writeable = False
    opaque.flags.writeable = False
    return Raster(rgb=rgb, opaque=opaque, px_per_mm=config.px_per_mm)


def _open(source: Path | str | bytes) -> Image.Image:
    try:
        if isinstance(source, bytes):
            image = Image.open(io.BytesIO(source))
        else:
            image = Image.open(Path(source))
        if image.format not in SUPPORTED_FORMATS:
            raise ArtworkError(f"{image.format} files are not supported yet. Use PNG or JPG.")
        image.load()
        return image
    except FileNotFoundError as error:
        raise ArtworkError(f"Artwork file not found: {source}") from error
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as error:
        raise ArtworkError("Could not read the artwork. Is it a valid PNG or JPG?") from error


def _check_fits(height_mm: float, config: Config) -> None:
    if height_mm > config.hoop_height_mm:
        raise ArtworkError(
            f"At {config.target_width_mm:g} mm wide this design is {height_mm:.1f} mm tall, "
            f"taller than the {config.hoop_height_mm:g} mm hoop. "
            "Lower the width or use a bigger hoop."
        )


def _check_work_size(width_px: int, height_px: int) -> None:
    if width_px * height_px > MAX_WORK_PIXELS:
        raise ArtworkError(
            f"Working image would be {width_px} x {height_px} pixels, which is too big. "
            "Lower px_per_mm."
        )
