"""Stitch count estimate. It is always an estimate: Ink/Stitch makes the real stitches.

Pushback on the spec's formula (fill area / (row spacing x stitch length) + running
length / stitch length): it came to 38% of the logo's real stitch count. Edges and
holes cut fill rows into many short pieces, and every piece starts and ends with a
short stitch, so the real stitches average 2.4 mm, not 4. Shops price per 1000
stitches, so an estimate that far off would misquote every job.

So this lays the rows out the way Ink/Stitch does (parallel lines at the fill angle,
row spacing apart, cut by the shape) and counts per piece:

- fill rows, top and underlay: length / stitch length + ROW_PIECE_STITCHES per piece.
  Underlay rows are 3 times the row spacing apart on the inset shape, Ink/Stitch's
  default (fill_stitch.py L722 and L732 in v3.3.0).
- running stitches: length / stitch length + 1 per piece. A bean stitch sews each
  stitch forward, then back and forward again once per repeat, so a triple run (1
  repeat) counts 3 times (running_stitch.py L490 in v3.3.0).
- ties: TIE_STITCHES every time the thread starts, which is once per color and again
  after every trim.

Checked against Ink/Stitch 3.3.0 on the five test images: within 10% (see
docs/stitch-tests.md)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry.base import BaseGeometry

from stitchprep.core.params import FillParams, RunningParams
from stitchprep.core.rules import Shape, StitchLayer, StitchType

# Extra stitches per fill row piece: the short stitches at both ends and Ink/Stitch's
# travel along the edge to the next row. Measured on the logo, gradient and photo
# (2.48, 2.56 and 2.69).
ROW_PIECE_STITCHES = 2.5

# Ink/Stitch's default tie is "half_stitch" (path "0 0.5 1 0.5 0"): about 4 stitches
# to tie in and 4 to tie off.
TIE_STITCHES = 8

# Ink/Stitch's default underlay row spacing is 3 times the top row spacing.
UNDERLAY_SPACING_FACTOR = 3


@dataclass(frozen=True)
class StitchEstimate:
    total: int  # estimated stitches in the whole design
    per_color: tuple[int, ...]  # estimated stitches per thread color, in stitch order
    trims: int  # thread cuts inside color blocks
    color_changes: int


def estimate(layers: tuple[StitchLayer, ...]) -> StitchEstimate:
    per_color = [_color_stitches(layer) for layer in layers]
    trims = sum(shape.params.trim_after for layer in layers for shape in layer.shapes)
    return StitchEstimate(
        total=round(sum(per_color)),
        per_color=tuple(round(count) for count in per_color),
        trims=trims,
        color_changes=max(len(layers) - 1, 0),
    )


def fill_stitches(shape: Shape) -> float:
    params = shape.params
    if not isinstance(params, FillParams):
        raise ValueError("Shapes have no stitch settings yet. Run params.assign_params first.")
    count = _row_stitches(
        shape.area, params.angle_deg, params.row_spacing_mm, params.stitch_length_mm
    )
    if params.underlay:
        inset = shape.area.buffer(-params.underlay_inset_mm)
        spacing = params.row_spacing_mm * UNDERLAY_SPACING_FACTOR
        count += _row_stitches(inset, params.underlay_angle_deg, spacing, params.stitch_length_mm)
    return count


def running_stitches(shape: Shape) -> float:
    params = shape.params
    if not isinstance(params, RunningParams):
        raise ValueError("Shapes have no stitch settings yet. Run params.assign_params first.")
    pieces = params.route.geoms
    sewn = 1 + 2 * params.bean_repeats
    return sum(piece.length / params.stitch_length_mm * sewn + 1 for piece in pieces)


def _color_stitches(layer: StitchLayer) -> float:
    sewn = sum(
        fill_stitches(shape) if shape.stitch is StitchType.FILL else running_stitches(shape)
        for shape in layer.shapes
    )
    starts = 1 + sum(shape.params.trim_after for shape in layer.shapes)
    return sewn + starts * TIE_STITCHES


def _row_stitches(area: BaseGeometry, angle_deg: float, spacing: float, length: float) -> float:
    pieces = _row_pieces(area, angle_deg, spacing)
    return float(np.sum(pieces / length + ROW_PIECE_STITCHES))


def _row_pieces(area: BaseGeometry, angle_deg: float, spacing: float) -> np.ndarray:
    """Lengths of the row pieces: lines `spacing` apart at the fill angle, cut by the area.
    Ink/Stitch's angle is counter-clockwise on a y-down page, so turning the shape by
    the same angle in shapely's terms lays the rows flat."""
    if area.is_empty:
        return np.zeros(0)
    flat = affinity.rotate(area, angle_deg, origin=(0, 0))
    min_x, min_y, max_x, max_y = flat.bounds
    heights = np.arange(min_y + spacing / 2, max_y, spacing)
    if len(heights) == 0:
        return np.zeros(0)  # thinner than half a row: no row crosses it
    rows = shapely.linestrings([[(min_x - 1, y), (max_x + 1, y)] for y in heights])
    lengths = shapely.length(shapely.get_parts(shapely.intersection(rows, flat)))
    return lengths[lengths > 0]
