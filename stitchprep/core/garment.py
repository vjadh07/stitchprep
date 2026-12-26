"""Where a design goes on a garment, and what the garment is made of.

Placement sizes come from industry guides; the sources are in docs/decisions.md. A
placement gives the width to sew at for a piece of art, so sizes always come from this
table and never from guesswork.

A fabric gives stabilizer advice only. Stitch settings are the same on every fabric
until fabric-aware digitizing exists, which needs real stitch-outs to get right.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from stitchprep.core.config import Config, ConfigError

PlacementName = Literal["left_chest", "sleeve", "cap_front", "full_front", "full_back"]
FabricName = Literal["knit", "fleece", "woven"]
Backing = Literal["cut-away", "tear-away"]
Topping = Literal["water-soluble"]

# The narrowest a placement may shrink a design to.
MIN_WIDTH_MM = 10.0

# Heights are given to a tenth of a millimetre, the step machine files use.
HEIGHT_DECIMALS = 1

# Float noise is far below this many decimals of a millimetre.
FLOAT_DECIMALS = 6


class PlacementError(ConfigError):
    """The placement is unknown, or the art can't fit it. The message says why."""


@dataclass(frozen=True)
class Placement:
    key: PlacementName
    label: str
    default_width_mm: float
    max_width_mm: float
    max_height_mm: float
    hoop_mm: tuple[float, float]


@dataclass(frozen=True)
class Stabilizer:
    """What goes under (and on top of) the fabric while it is stitched."""

    backing: Backing
    topping: Topping | None
    advice: str  # the same advice in plain words


@dataclass(frozen=True)
class Fabric:
    key: FabricName
    label: str
    examples: str
    stabilizer: Stabilizer


@dataclass(frozen=True)
class Sizing:
    """The size a placement gives one piece of art, and why."""

    placement: Placement
    width_mm: float
    height_mm: float
    hoop_mm: tuple[float, float]
    shrunk: bool
    reason: str


@dataclass(frozen=True)
class ChosenSize:
    """The width and hoop to sew with, and why, when a placement picked the width."""

    width_mm: float
    hoop_mm: tuple[float, float]
    placement: Placement | None
    reason: str | None


# Sizes are floats like every other length, so a report written with a placement's hoop
# reads the same as one written with a hoop given by hand (100.0, not 100).
PLACEMENTS = MappingProxyType(
    {
        placement.key: placement
        for placement in (
            Placement("left_chest", "left chest", 90.0, 100.0, 100.0, (100.0, 100.0)),
            Placement("sleeve", "sleeve", 75.0, 95.0, 95.0, (100.0, 100.0)),
            Placement("cap_front", "cap front", 100.0, 127.0, 57.0, (130.0, 180.0)),
            Placement("full_front", "full front", 250.0, 254.0, 152.0, (298.0, 380.0)),
            Placement("full_back", "full back", 250.0, 254.0, 305.0, (298.0, 380.0)),
        )
    }
)

# Stabilizer basics that the guides in docs/decisions.md agree on. Anything finer depends
# on the exact fabric and needs a test stitch-out.
CUT_AWAY = Stabilizer(
    "cut-away",
    None,
    "Use a cut-away backing. Knits stretch, and cut-away stays in after stitching to hold "
    "the design in shape.",
)
CUT_AWAY_AND_TOPPING = Stabilizer(
    "cut-away",
    "water-soluble",
    "Use a cut-away backing, and a water-soluble topping on top so the stitches don't sink "
    "into the pile. The topping washes away after.",
)
TEAR_AWAY = Stabilizer(
    "tear-away",
    None,
    "A tear-away backing is enough on a stable woven. Use cut-away instead under a dense "
    "design.",
)

FABRICS = MappingProxyType(
    {
        fabric.key: fabric
        for fabric in (
            Fabric("knit", "knit", "tees, polos, jersey", CUT_AWAY),
            Fabric("fleece", "fleece or pile", "fleece, terry, velvet", CUT_AWAY_AND_TOPPING),
            Fabric("woven", "woven", "twill, denim, canvas", TEAR_AWAY),
        )
    }
)


def size_for_placement(name: str, art_size_px: tuple[int, int]) -> Sizing:
    """The width to sew at: the placement's usual width, made smaller until the height fits.

    The width is rounded down to a whole millimetre, so the height never passes the
    placement's limit.
    """
    placement = find_placement(name)
    art_width_px, art_height_px = art_size_px
    if art_width_px <= 0 or art_height_px <= 0:
        raise PlacementError(f"The art has no size ({art_width_px} x {art_height_px} pixels).")

    height_per_mm_wide = art_height_px / art_width_px
    widest = min(
        placement.default_width_mm,
        placement.max_width_mm,
        placement.max_height_mm / height_per_mm_wide,
    )
    width = float(math.floor(widest))
    if width < MIN_WIDTH_MM:
        raise PlacementError(_too_tall(placement, height_per_mm_wide))

    shrunk = width < placement.default_width_mm
    return Sizing(
        placement=placement,
        width_mm=width,
        height_mm=round(width * height_per_mm_wide, HEIGHT_DECIMALS),
        hoop_mm=placement.hoop_mm,
        shrunk=shrunk,
        reason=_reason(placement, width, shrunk),
    )


def choose_size(
    art_size_px: tuple[int, int],
    *,
    placement: str | None = None,
    width_mm: float | None = None,
    hoop_mm: tuple[float, float] | None = None,
) -> ChosenSize:
    """The width and hoop to sew with: as given, else the placement's, else the defaults.

    Every caller (the CLI, the API, any program) sizes art through here, so the same art
    and the same choices always give the same size.
    """
    defaults = Config()
    found = find_placement(placement) if placement else None
    reason = None
    if found and width_mm is None:
        sizing = size_for_placement(found.key, art_size_px)
        width_mm, reason = sizing.width_mm, sizing.reason
    if found and hoop_mm is None:
        hoop_mm = found.hoop_mm
    return ChosenSize(
        width_mm=defaults.target_width_mm if width_mm is None else width_mm,
        hoop_mm=hoop_mm or (defaults.hoop_width_mm, defaults.hoop_height_mm),
        placement=found,
        reason=reason,
    )


def widest_width(
    art_size: tuple[float, float],
    hoop_mm: tuple[float, float],
    placement: str | None = None,
) -> float:
    """The widest a design can be, in whole mm: inside the hoop, and inside the
    placement's area when there is one. Only the art's proportions matter, so art_size
    may be in pixels or mm."""
    art_width, art_height = art_size
    height_per_mm_wide = art_height / art_width
    hoop_width, hoop_height = hoop_mm
    limits = [hoop_width, hoop_height / height_per_mm_wide]
    if placement is not None:
        found = find_placement(placement)
        limits += [found.max_width_mm, found.max_height_mm / height_per_mm_wide]
    # Rounded first, so 74.99999999 from float division still counts as 75.
    return float(math.floor(round(min(limits), FLOAT_DECIMALS)))


def find_placement(name: str) -> Placement:
    """The placement by its name, or a PlacementError that lists the names."""
    placement = PLACEMENTS.get(name)
    if placement is None:
        choices = ", ".join(PLACEMENTS)
        raise PlacementError(f"There is no placement called {name!r}. Choose one of: {choices}.")
    return placement


def find_fabric(name: str) -> Fabric:
    """The fabric by its name, or a ConfigError that lists the names."""
    fabric = FABRICS.get(name)
    if fabric is None:
        choices = ", ".join(FABRICS)
        raise ConfigError(f"There is no fabric called {name!r}. Choose one of: {choices}.")
    return fabric


def _reason(placement: Placement, width: float, shrunk: bool) -> str:
    if shrunk:
        return (
            f"Width cut to {width:g} mm so the design is no taller than a "
            f"{placement.label}'s {placement.max_height_mm:g} mm."
        )
    return f"{width:g} mm wide, the usual width for a {placement.label}."


def _too_tall(placement: Placement, height_per_mm_wide: float) -> str:
    tallest = MIN_WIDTH_MM * height_per_mm_wide
    return (
        f"This art is too tall for a {placement.label}. Even at {MIN_WIDTH_MM:g} mm wide it "
        f"would be {tallest:.0f} mm tall, and a {placement.label} takes "
        f"{placement.max_height_mm:g} mm at most. Pick another placement or crop the art."
    )
