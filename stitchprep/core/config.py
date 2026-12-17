"""Every engine default lives here, so the CLI, the tests, and the future API all
read the same numbers. All lengths are in millimeters."""

from __future__ import annotations

import math
from dataclasses import dataclass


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

    def __post_init__(self) -> None:
        _check_positive_numbers(self)
        _check_max_colors(self.max_colors)
        _check_bool("remove_background", self.remove_background)
        _check_fits_hoop(self)
        _check_width_thresholds(self)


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


def _check_bool(name: str, value: object) -> None:
    if not isinstance(value, bool):
        raise ConfigError(f"{name} must be true or false, got {value!r}.")


def _check_fits_hoop(config: Config) -> None:
    # Height depends on the artwork's aspect ratio, so it is checked once the image is loaded.
    if config.target_width_mm > config.hoop_width_mm:
        raise ConfigError(
            f"Design width {config.target_width_mm:g} mm is wider than the "
            f"{config.hoop_width_mm:g} mm hoop. Lower the width or use a bigger hoop."
        )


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
