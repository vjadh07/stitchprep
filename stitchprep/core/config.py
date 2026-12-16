"""Every engine default lives here, so the CLI, the tests, and the future API all
read the same numbers. All lengths are in millimeters."""

from __future__ import annotations

import math
from dataclasses import dataclass, fields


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

    # Anything narrower than this is removed or merged into a neighbor.
    min_feature_mm: float = 1.0

    # A shape that still exists after shrinking by this much is a fill.
    fill_inset_mm: float = 0.5

    # Shapes narrower than this become a running stitch along their centerline.
    running_max_width_mm: float = 1.5

    # Long shapes between the running limit and this width are satin candidates.
    satin_max_width_mm: float = 7.0

    def __post_init__(self) -> None:
        _check_lengths(self)
        _check_max_colors(self.max_colors)
        _check_fits_hoop(self)
        _check_width_thresholds(self)


_LENGTH_FIELDS = tuple(f.name for f in fields(Config) if f.name.endswith("_mm"))


def _check_lengths(config: Config) -> None:
    for name in _LENGTH_FIELDS:
        value = getattr(config, name)
        is_number = isinstance(value, (int, float)) and not isinstance(value, bool)
        if not is_number or not math.isfinite(value) or value <= 0:
            raise ConfigError(f"{name} must be a positive number of mm, got {value}.")


def _check_max_colors(value: object) -> None:
    # bool is a subclass of int in Python, so rule it out explicitly.
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ConfigError(f"max_colors must be a whole number of at least 1, got {value}.")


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
