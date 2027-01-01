"""Stitch settings for every shape: the values Ink/Stitch needs to stitch it.

Fills get rows along their long axis (from the spec), a row spacing and stitch
length, and an underlay at right angles to the top stitches. Running stitches get a
stitch length and a route: one continuous line per connected piece of the
centerline (see route.py). A line sewn over a fill is a triple run, so it shows on the
fill. The numbers come from the config, so they live in one place.

Angles follow Ink/Stitch: degrees counter-clockwise from horizontal as seen on the
page, where y points down. A row and its reverse are the same line, so angles are
kept between -90 (not included) and 90."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from shapely.geometry import MultiLineString, Polygon

from stitchprep.core.config import Config
from stitchprep.core.route import route
from stitchprep.core.rules import Shape, StitchLayer, StitchType

HALF_TURN_DEG = 180
RIGHT_ANGLE_DEG = 90


@dataclass(frozen=True)
class FillParams:
    angle_deg: int  # direction of the stitch rows
    row_spacing_mm: float
    stitch_length_mm: float  # longest stitch in a row
    underlay: bool
    underlay_angle_deg: int  # underlay rows, at right angles to the top rows
    underlay_inset_mm: float
    trim_after: bool = False  # cut the thread after this shape (set by order.py)


@dataclass(frozen=True)
class RunningParams:
    stitch_length_mm: float
    route: MultiLineString  # the needle's path, one continuous line per connected piece
    trim_after: bool = False  # cut the thread after this shape (set by order.py)
    bean_repeats: int = 0  # each stitch sewn back and forth this many more times


StitchParams = FillParams | RunningParams


def assign_params(layers: tuple[StitchLayer, ...], config: Config) -> tuple[StitchLayer, ...]:
    """Return new layers whose shapes carry their stitch settings."""
    return tuple(
        replace(layer, shapes=tuple(_with_params(shape, config) for shape in layer.shapes))
        for layer in layers
    )


def fill_angle(area: Polygon) -> int:
    """Direction of the long side of the tightest rotated box around the shape."""
    rectangle = area.minimum_rotated_rectangle
    if not isinstance(rectangle, Polygon):
        return 0  # a degenerate shape has no long side; fills never get here
    corners = list(rectangle.exterior.coords)
    sides = [(b[0] - a[0], b[1] - a[1]) for a, b in zip(corners[:2], corners[1:3])]
    dx, dy = max(sides, key=lambda side: math.hypot(*side))
    # y points down on the page, so "up" is -dy.
    return _normalize(math.degrees(math.atan2(-dy, dx)))


def underlay_angle(fill_angle_deg: int) -> int:
    return _normalize(fill_angle_deg + RIGHT_ANGLE_DEG)


def _with_params(shape: Shape, config: Config) -> Shape:
    if shape.stitch is StitchType.RUNNING:
        repeats = config.drawn_line_repeats if shape.over is not None else 0
        params = RunningParams(
            config.running_stitch_length_mm, route(shape.centerline), bean_repeats=repeats
        )
        return replace(shape, params=params)
    angle = fill_angle(shape.area)
    params = FillParams(
        angle_deg=angle,
        row_spacing_mm=config.fill_row_spacing_mm,
        stitch_length_mm=config.fill_stitch_length_mm,
        underlay=config.fill_underlay,
        underlay_angle_deg=underlay_angle(angle),
        underlay_inset_mm=config.fill_underlay_inset_mm,
    )
    return replace(shape, params=params)


def _normalize(angle: float) -> int:
    # Whole degrees: a tenth of a degree is invisible in thread.
    folded = round(angle) % HALF_TURN_DEG  # 0 to 179
    return folded - HALF_TURN_DEG if folded > RIGHT_ANGLE_DEG else folded
