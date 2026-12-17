"""The middle line of a thin shape, which is where its running stitch goes.

It uses the medial axis: put points close together along the outline, build their
Voronoi diagram with shapely, and keep the edges that lie inside the shape. Those
edges run down the middle. Each end of a stroke, and each pixel step on a jagged
outline, also grows short forks toward its corners, so dead-end branches shorter
than SPUR_SHARE of the stroke they hang off are cut off.

"The stroke they hang off" is measured locally: the widest of the other lines that
meet at the fork, each measured as its typical width (median along it), not its
widest point. Typical, so a wide joint does not make the real crossbar of a small
"t" look like a fork. Local, so a hairline joined to a wider stroke does not make
the wider stroke's forks look like real branches. Only shapely is used, so there is
no new dependency."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable

import numpy as np
import shapely
from shapely.geometry import LineString, MultiLineString, Polygon
from shapely.geometry.base import BaseGeometry

# Spacing of the points along the outline. It has to suit the thinnest part of the
# shape: spacing set by the widest part broke hairlines joined to wider strokes into
# pieces. 0.05 mm is half a pixel; traced outlines hold no detail finer than that.
STEP_MM = 0.05

# Forks at a square stroke end are about 0.71 x the stroke width long (half the width
# times the square root of 2). Real short branches, like the crossbar of a small "t",
# are longer than this share of the width and are kept.
SPUR_SHARE = 0.8

# Voronoi corners are snapped to this grid (mm) so edges that meet really share an end.
SNAP_GRID_MM = 1e-6
SNAP_DECIMALS = 6

Key = tuple[float, float]


def centerline(shape: Polygon, tolerance_mm: float) -> MultiLineString:
    """Middle line of `shape`. tolerance_mm is how far the result may be smoothed."""
    edges = _medial_edges(shape)
    if not edges:
        return MultiLineString([_long_axis(shape)])
    lines = _prune_spurs(_merge(edges), shape.boundary)
    smoothed = shapely.get_parts(shapely.simplify(MultiLineString(lines), tolerance_mm))
    return MultiLineString([line for line in smoothed if line.length > 0])


def _medial_edges(shape: Polygon) -> list[LineString]:
    points = np.unique(shapely.get_coordinates(shapely.segmentize(shape, STEP_MM)), axis=0)
    if len(points) < 3:
        return []
    voronoi = shapely.voronoi_polygons(shapely.multipoints(points), only_edges=True)
    edges = shapely.get_parts(shapely.set_precision(voronoi, SNAP_GRID_MM))
    edges = edges[shapely.length(edges) > 0]
    return list(edges[shapely.within(edges, shape)])


def _merge(lines: list[LineString]) -> list[LineString]:
    """Join edges that meet end to end into longer lines (they stay split at forks)."""
    return list(shapely.get_parts(shapely.line_merge(MultiLineString(lines))))


def _prune_spurs(lines: list[LineString], boundary: BaseGeometry) -> list[LineString]:
    """Cut short branches that run from a fork to a dead end, until none are left."""
    # Most lines come through a pass unchanged, so their widths are kept for the next.
    widths: dict[bytes, float] = {}

    def width(line: LineString) -> float:
        if line.wkb not in widths:
            widths[line.wkb] = _typical_width(line, boundary)
        return widths[line.wkb]

    while True:
        cut = _spurs(lines, width)
        if not cut or len(cut) == len(lines):
            return lines
        lines = _merge([line for number, line in enumerate(lines) if number not in cut])


def _spurs(lines: list[LineString], width: Callable[[LineString], float]) -> set[int]:
    """Numbers of the dead-end lines shorter than SPUR_SHARE of the widest line at their
    fork. Only lines that meet a dead end get measured, since measuring is the slow part."""
    keys = [_end_keys(line) for line in lines]
    ends = Counter(key for pair in keys for key in pair)
    at_fork: dict[Key, list[int]] = defaultdict(list)
    for number, pair in enumerate(keys):
        for key in set(pair):
            at_fork[key].append(number)
    cut = set()
    for number, line in enumerate(lines):
        fork = _fork_end(keys[number], ends)
        if fork is None:
            continue
        host = max((width(lines[other]) for other in at_fork[fork] if other != number), default=0.0)
        if line.length < SPUR_SHARE * host:
            cut.add(number)
    return cut


def _typical_width(line: LineString, boundary: BaseGeometry) -> float:
    """Twice the median distance to the edge, at points spaced evenly along the line."""
    points = shapely.line_interpolate_point(line, np.arange(0.0, line.length, STEP_MM))
    return 2.0 * float(np.median(shapely.distance(points, boundary)))


def _fork_end(keys: tuple[Key, Key], ends: Counter[Key]) -> Key | None:
    """The fork a dead-end line hangs off, or None if the line is not a dead end."""
    start, end = keys
    if ends[start] == 1 and ends[end] >= 3:
        return end
    if ends[end] == 1 and ends[start] >= 3:
        return start
    return None


def _end_keys(line: LineString) -> tuple[Key, Key]:
    first, last = line.coords[0], line.coords[-1]
    return (
        (round(first[0], SNAP_DECIMALS), round(first[1], SNAP_DECIMALS)),
        (round(last[0], SNAP_DECIMALS), round(last[1], SNAP_DECIMALS)),
    )


def _long_axis(shape: Polygon) -> LineString:
    """Fallback: the line through the middle of the shape's tightest rotated box."""
    corners = shapely.get_coordinates(shapely.minimum_rotated_rectangle(shape))[:4]
    if len(corners) < 4:
        return LineString(corners if len(corners) >= 2 else [corners[0], corners[0]])
    a, b, c, d = corners
    if np.linalg.norm(b - a) < np.linalg.norm(c - b):
        return LineString([(a + b) / 2, (c + d) / 2])
    return LineString([(b + c) / 2, (d + a) / 2])
