"""Stitch order, from the spec: one color block at a time, colors with the biggest
fills first, and inside a color the largest shape first, then always the nearest
shape next. Running stitches are turned so they start at the end nearest the needle,
and a trim is added wherever the jump to the next shape is longer than trim_jump_mm.

A color with lines drawn on another color is sewn after that color, so the lines end
up on top of its fill. When two colors have lines drawn on each other, the one with
more line on the other goes last, and the other one's lines on it are sewn in a last
block of their color, so no line is ever sewn under a fill.

A jump needs no trim when a fill of a later color will be sewn over it, as long as it
is short enough for Ink/Stitch to sew it as one stitch (SEWN_JUMP_MM). In a logo, the
jump between a navy circle and a navy ring is hidden by the white ring between them.

Where Ink/Stitch puts the needle (checked in its source, linked in
docs/inkstitch-attributes.md): a fill starts at its point nearest the previous stitch
and ends at its point nearest the next shape, so the jump after a fill is the gap
between the two shapes. A running stitch starts at the first point of its path and
ends at its last, which is why this step picks the direction."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import shapely
from shapely.geometry import GeometryCollection, LineString, MultiLineString, Point
from shapely.geometry.base import BaseGeometry
from shapely.ops import nearest_points, substring

from stitchprep.core.config import Config
from stitchprep.core.params import FillParams, RunningParams
from stitchprep.core.rules import Shape, StitchLayer, StitchType

# Ink/Stitch sews a jump up to this long as one plain stitch (its collapse_len default,
# see docs/inkstitch-attributes.md). Longer jumps are loose threads and always need a trim.
SEWN_JUMP_MM = 3.0

# How much of a covered jump may stick out, in mm: one pixel, for rounding at the edges.
HIDDEN_SLACK_MM = 0.1


def order_shapes(layers: tuple[StitchLayer, ...], config: Config) -> tuple[StitchLayer, ...]:
    """Return new layers in stitch order, with routes turned and trims marked."""
    for layer in layers:
        for shape in layer.shapes:
            _check_params(shape)
    in_order = _colors_in_order(layers)
    needle: BaseGeometry | None = None
    ordered = []
    for number, layer in enumerate(in_order):
        cover = _fills_in(in_order[number + 1 :])
        shapes, needle = _order_color(layer.shapes, needle, config.trim_jump_mm, cover)
        ordered.append(replace(layer, shapes=shapes))
    return tuple(ordered)


def _colors_in_order(layers: tuple[StitchLayer, ...]) -> list[StitchLayer]:
    """Color blocks in stitch order, with lines that would end up under a fill moved to
    a last block of their color."""
    return _buried_lines_last(_colors_waiting_for_hosts(layers))


def _colors_waiting_for_hosts(layers: tuple[StitchLayer, ...]) -> list[StitchLayer]:
    """Background first, except that a color waits for every color its lines are drawn
    on. If every color left waits on another (lines drawn both ways), the color with
    the least line on the others goes next, picked from the ones others wait for."""
    remaining = sorted(layers, key=_color_order)
    ordered: list[StitchLayer] = []
    while remaining:
        left = {layer.color for layer in remaining}
        waits = [_line_on(layer, left) for layer in remaining]
        ready = [k for k, length in enumerate(waits) if length == 0]
        if ready:
            ordered.append(remaining.pop(ready[0]))
            continue
        hosts = {shape.over for layer in remaining for shape in _lines_on(layer, left)}
        choices = [k for k, layer in enumerate(remaining) if layer.color in hosts]
        ordered.append(remaining.pop(min(choices, key=waits.__getitem__)))
    return ordered


def _buried_lines_last(ordered: list[StitchLayer]) -> list[StitchLayer]:
    """Lines drawn on a color that is sewn later go in a second block of their color
    at the end, so the fill under them is sewn first. It costs a color change."""
    in_design = {layer.color for layer in ordered}
    sewn: set = set()
    blocks, last = [], []
    for layer in ordered:
        later = in_design - sewn - {layer.color}
        buried = [shape for shape in layer.shapes if shape.over in later]
        kept = tuple(shape for shape in layer.shapes if shape.over not in later)
        if kept:
            blocks.append(replace(layer, shapes=kept))
        if buried:
            last.append(replace(layer, shapes=tuple(buried)))
        sewn.add(layer.color)
    return blocks + last


def _lines_on(layer: StitchLayer, colors: set) -> list[Shape]:
    """The layer's lines drawn on any of the colors."""
    return [
        shape
        for shape in layer.shapes
        if shape.over is not None and shape.over != layer.color and shape.over in colors
    ]


def _line_on(layer: StitchLayer, colors: set) -> float:
    """Length of the layer's lines drawn on any of the colors (mm)."""
    return sum(shape.centerline.length for shape in _lines_on(layer, colors))


def _color_order(layer: StitchLayer) -> tuple[float, float]:
    """Biggest fills first ("background first"). Colors with only lines come last,
    biggest first. sorted() keeps the original order for ties."""
    fill_area = sum(shape.area.area for shape in layer.shapes if shape.stitch is StitchType.FILL)
    return (-fill_area, -sum(shape.area.area for shape in layer.shapes))


def _fills_in(layers: list[StitchLayer]) -> BaseGeometry:
    fills = [s.area for layer in layers for s in layer.shapes if s.stitch is StitchType.FILL]
    return shapely.union_all(fills)


def _order_color(
    shapes: tuple[Shape, ...],
    needle: BaseGeometry | None,
    trim_jump_mm: float,
    cover: BaseGeometry,
) -> tuple[tuple[Shape, ...], BaseGeometry | None]:
    remaining = list(range(len(shapes)))
    entries = [_entry(shape) for shape in shapes]
    areas = np.array([shape.area.area for shape in shapes])
    sewn: list[Shape] = []
    while remaining:
        if sewn:
            gaps = shapely.distance(needle, [entries[i] for i in remaining])
            # Nearest first; between equally near shapes, the bigger one.
            pick = min(range(len(remaining)), key=lambda k: (gaps[k], -areas[remaining[k]]))
            entry = entries[remaining[pick]]
            if gaps[pick] > trim_jump_mm and not _is_hidden(needle, entry, cover, gaps[pick]):
                sewn[-1] = _with_trim(sewn[-1])
        else:
            pick = int(np.argmax(areas[remaining]))
        shape = _start_near(shapes[remaining.pop(pick)], needle)
        sewn.append(shape)
        needle = _exit(shape)
    return tuple(sewn), needle


def _is_hidden(
    start: BaseGeometry, end: BaseGeometry, cover: BaseGeometry, gap: float
) -> bool:
    """True when the jump is sewn as one stitch and a fill sewn later covers all of it."""
    if gap > SEWN_JUMP_MM or cover.is_empty:
        return False
    jump = LineString(nearest_points(start, end))
    return jump.difference(cover).length <= HIDDEN_SLACK_MM


def _check_params(shape: Shape) -> None:
    expected = RunningParams if shape.stitch is StitchType.RUNNING else FillParams
    if not isinstance(shape.params, expected):
        raise ValueError("Shapes have no stitch settings yet. Run params.assign_params first.")
    if shape.stitch is StitchType.RUNNING and shape.params.route.is_empty:
        raise ValueError("A running stitch has an empty route, so there is nothing to sew.")


def _entry(shape: Shape) -> BaseGeometry:
    """Everywhere the needle could start this shape."""
    if shape.stitch is StitchType.FILL:
        return shape.area
    return GeometryCollection([_piece_entry(piece) for piece in shape.params.route.geoms])


def _piece_entry(piece: LineString) -> BaseGeometry:
    # A closed loop can start anywhere on it; an open line only at one of its ends.
    if piece.is_closed:
        return piece
    return GeometryCollection([Point(piece.coords[0]), Point(piece.coords[-1])])


def _exit(shape: Shape) -> BaseGeometry:
    """Where the needle is when the shape is done, as far as the next jump goes."""
    if shape.stitch is StitchType.FILL:
        return shape.area
    return Point(shape.params.route.geoms[-1].coords[-1])


def _start_near(shape: Shape, needle: BaseGeometry | None) -> Shape:
    if shape.stitch is StitchType.FILL or needle is None:
        return shape
    pieces = list(shape.params.route.geoms)
    at = needle
    turned = []
    while pieces:
        nearest = int(np.argmin(shapely.distance(at, [_piece_entry(p) for p in pieces])))
        piece = _start_nearest(pieces.pop(nearest), at)
        turned.append(piece)
        at = Point(piece.coords[-1])
    return replace(shape, params=replace(shape.params, route=MultiLineString(turned)))


def _start_nearest(piece: LineString, at: BaseGeometry) -> LineString:
    if not piece.is_closed:
        start, end = Point(piece.coords[0]), Point(piece.coords[-1])
        return piece.reverse() if at.distance(end) < at.distance(start) else piece
    # Go round the loop from the point on it nearest the needle.
    split = piece.project(nearest_points(at, piece)[1])
    if split <= 0 or split >= piece.length:
        return piece
    first = list(substring(piece, split, piece.length).coords)
    second = list(substring(piece, 0, split).coords)
    return LineString(first + second[1:])


def _with_trim(shape: Shape) -> Shape:
    return replace(shape, params=replace(shape.params, trim_after=True))
