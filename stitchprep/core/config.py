"""Every engine default lives here, so the CLI, the tests, and the future API all
read the same numbers. All lengths are in millimeters."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path


class ConfigError(ValueError):
    """A setting is invalid. The message says which one and how to fix it."""


@dataclass(frozen=True)
class Config:
    # Size of the finished design and the hoop it has to fit in.
    target_width_mm: float = 90.0
    hoop_width_mm: float = 100.0
    hoop_height_mm: float = 100.0

    # Most thread colors the design may use.
    max_colors: int = 6

    # Details smaller than this in every direction are removed or merged into a neighbor.
    min_feature_mm: float = 1.0

    # A shape that mostly still exists after shrinking by this much is a fill. Thin
    # slivers that fail this test between other colors merge into a neighbor.
    fill_inset_mm: float = 0.5

    # Thin shapes (ones that fail the fill test) narrower than this become a running
    # stitch along their centerline. The fill test comes first, as in the spec.
    running_max_width_mm: float = 1.5

    # Long fills up to this width are flagged as satin candidates (satin comes later).
    satin_max_width_mm: float = 7.0

    # Working resolution. 10 px per mm matches the 0.1 mm steps machine files use.
    px_per_mm: float = 10.0

    # Leave the plain background unstitched (transparent pixels always are).
    remove_background: bool = True

    # Blobs smaller than this are noise and get absorbed by their neighbor.
    speck_area_mm2: float = 0.25

    # Two colors closer than this (CIE76 delta E in LAB) count as one thread.
    color_merge_delta_e: float = 8.0

    # How far outlines may be smoothed. 0.1 mm is one pixel, well under a thread width.
    simplify_mm: float = 0.1

    # Fill stitching (Ink/Stitch tatami fill). Rows 0.4 mm apart is the usual
    # density for 40 wt thread.
    fill_row_spacing_mm: float = 0.4

    # Longest stitch in a fill row. Longer stitches are loose and snag.
    fill_stitch_length_mm: float = 4.0

    # A sparse layer of stitches under every fill, at right angles to it, that holds
    # the fabric flat before the top stitches go in.
    fill_underlay: bool = True

    # How far the underlay stays in from the edge, so it never peeks out. Must be
    # smaller than fill_inset_mm, so every fill keeps some underlay.
    fill_underlay_inset_mm: float = 0.4

    # Stitch length along running stitch lines. Shorter than Ink/Stitch's 2.5 mm
    # default, because our lines are mostly small lettering and fine detail.
    running_stitch_length_mm: float = 2.0

    # Lines sewn over a fill, like a drawcord on a jacket, go back and forth this many
    # times per stitch (Ink/Stitch's bean stitch): 1 sews every stitch three times, so
    # the line stands out instead of sinking into the fill under it. 0 sews it once.
    # Lines on bare fabric are always sewn once.
    drawn_line_repeats: int = 1

    # Cut the thread after a shape when the jump to the next shape of the same color is
    # longer than this. Shorter jumps are sewn as one plain stitch, which shows as a
    # thread on bare fabric, so this is kept short.
    trim_jump_mm: float = 1.0

    # Thread chart (a GIMP .gpl file, like the brand charts Ink/Stitch ships) used to
    # name the nearest real thread for each color. None uses the bundled Brother PES chart.
    thread_chart: Path | str | None = None

    def __post_init__(self) -> None:
        _check_positive_numbers(self)
        _check_max_colors(self.max_colors)
        _check_repeats(self.drawn_line_repeats)
        _check_bool("remove_background", self.remove_background)
        _check_bool("fill_underlay", self.fill_underlay)
        _check_fits_hoop(self)
        _check_width_thresholds(self)
        _check_underlay_inset(self)
        _check_thread_chart(self.thread_chart)


_POSITIVE_FIELDS = (
    "target_width_mm",
    "hoop_width_mm",
    "hoop_height_mm",
    "min_feature_mm",
    "fill_inset_mm",
    "running_max_width_mm",
    "satin_max_width_mm",
    "px_per_mm",
    "speck_area_mm2",
    "color_merge_delta_e",
    "simplify_mm",
    "fill_row_spacing_mm",
    "fill_stitch_length_mm",
    "fill_underlay_inset_mm",
    "running_stitch_length_mm",
    "trim_jump_mm",
)


def _check_positive_numbers(config: Config) -> None:
    for name in _POSITIVE_FIELDS:
        value = getattr(config, name)
        is_number = isinstance(value, (int, float)) and not isinstance(value, bool)
        if not is_number or not math.isfinite(value) or value <= 0:
            raise ConfigError(f"{name} must be a positive number, got {value!r}.")


def _check_max_colors(value: object) -> None:
    # bool is a subclass of int in Python, so rule it out explicitly.
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ConfigError(f"max_colors must be a whole number of at least 1, got {value!r}.")


def _check_repeats(value: object) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ConfigError(
            f"drawn_line_repeats must be a whole number of at least 0, got {value!r}."
        )


def _check_bool(name: str, value: object) -> None:
    if not isinstance(value, bool):
        raise ConfigError(f"{name} must be true or false, got {value!r}.")


def hoop_problem(
    width_mm: float, height_mm: float | None, hoop_mm: tuple[float, float]
) -> str | None:
    """Why a design this size can't go in this hoop, in plain words, or None if it fits.

    Without a height only the width is checked. The config, the image loader and the
    analysis all use this, so a design that doesn't fit is always explained the same way.
    """
    hoop_width, hoop_height = hoop_mm
    fix = "Lower the width or use a bigger hoop."
    if width_mm > hoop_width:
        return f"Design width {width_mm:g} mm is wider than the {hoop_width:g} mm hoop. {fix}"
    if height_mm is not None and height_mm > hoop_height:
        return (
            f"At {width_mm:g} mm wide this design is {height_mm:.1f} mm tall, "
            f"taller than the {hoop_height:g} mm hoop. {fix}"
        )
    return None


def _check_fits_hoop(config: Config) -> None:
    # Height depends on the artwork's aspect ratio, so it is checked once the image is loaded.
    hoop = (config.hoop_width_mm, config.hoop_height_mm)
    problem = hoop_problem(config.target_width_mm, None, hoop)
    if problem:
        raise ConfigError(problem)


def _check_width_thresholds(config: Config) -> None:
    if config.running_max_width_mm >= config.satin_max_width_mm:
        raise ConfigError(
            "running_max_width_mm must be smaller than satin_max_width_mm "
            f"({config.running_max_width_mm:g} >= {config.satin_max_width_mm:g})."
        )
    if config.min_feature_mm > config.running_max_width_mm:
        raise ConfigError(
            "min_feature_mm cannot be larger than running_max_width_mm "
            f"({config.min_feature_mm:g} > {config.running_max_width_mm:g})."
        )


def _check_underlay_inset(config: Config) -> None:
    if config.fill_underlay_inset_mm >= config.fill_inset_mm:
        raise ConfigError(
            "fill_underlay_inset_mm must be smaller than fill_inset_mm "
            f"({config.fill_underlay_inset_mm:g} >= {config.fill_inset_mm:g}), "
            "or the underlay could vanish from the thinnest fills."
        )


def _check_thread_chart(value: object) -> None:
    # The file itself is read when the design is prepared (threads.load_chart).
    if value is not None and not isinstance(value, (str, Path)):
        raise ConfigError(f"thread_chart must be a file path or None, got {value!r}.")
