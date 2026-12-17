"""The middle line of a thin shape, which is where its running stitch goes.

It uses the medial axis: put points close together along the outline, build their
Voronoi diagram with shapely, and keep the edges that lie inside the shape. Those
edges run down the middle. Each end of a stroke also grows short forks toward its
corners, so dead-end branches shorter than SPUR_SHARE of the stroke width are cut
off. The stroke width is the typical one along the middle line, not the widest
point, so a wide joint does not make real short branches look like forks. Only
shapely is used, so there is no new dependency."""

from __future__ import annotations

from collections import Counter

import numpy as np
import shapely
from shapely.geometry import LineString, MultiLineString, Polygon

# Outline points are spaced at a quarter of the stroke width, inside these limits.
# Closer points trace the middle more exactly but take longer. 0.05 mm is half a pixel;
# traced outlines hold no detail finer than that.
MIN_STEP_MM = 0.05
MAX_STEP_MM = 0.25

# Forks at a square stroke end are about 0.71 x the stroke width long (half the width
# times the square root of 2). Real short branches, like the crossbar of a small "t",
# are longer than this share of the width and are kept.
SPUR_SHARE = 0.8

# Voronoi corners are snapped to this grid (mm) so edges that meet really share an end.
SNAP_GRID_MM = 1e-6
SNAP_DECIMALS = 6


def centerline(shape: Polygon, width_mm: float, tolerance_mm: float) -> MultiLineString:
    """Middle line of `shape`. width_mm is the width of its strokes, which sets how
    closely the outline is sampled; tolerance_mm is how far the result may be smoothed."""
    edges = _medial_edges(shape, width_mm)
    if not edges:
        return MultiLineString([_long_axis(shape)])
    lines = _prune_spurs(_merge(edges), SPUR_SHARE * _stroke_width(shape, edges))
    smoothed = shapely.get_parts(shapely.simplify(MultiLineString(lines), tolerance_mm))
    return MultiLineString([line for line in smoothed if line.length > 0])


def _medial_edges(shape: Polygon, width_mm: float) -> list[LineString]:
    step = min(max(width_mm / 4, MIN_STEP_MM), MAX_STEP_MM)
    points = np.unique(shapely.get_coordinates(shapely.segmentize(shape, step)), axis=0)
    if len(points) < 3:
        return []
    voronoi = shapely.voronoi_polygons(shapely.multipoints(points), only_edges=True)
    edges = shapely.get_parts(shapely.set_precision(voronoi, SNAP_GRID_MM))
    edges = edges[shapely.length(edges) > 0]
    return list(edges[shapely.within(edges, shape)])


def _stroke_width(shape: Polygon, edges: list[LineString]) -> float:
    """Typical stroke width: twice the median distance from the middle line to the edge."""
    middles = shapely.line_interpolate_point(np.array(edges, dtype=object), 0.5, normalized=True)
    return 2.0 * float(np.median(shapely.distance(middles, shape.boundary)))


def _merge(lines: list[LineString]) -> list[LineString]:
    """Join edges that meet end to end into longer lines (they stay split at forks)."""
    return list(shapely.get_parts(shapely.line_merge(MultiLineString(lines))))


def _prune_spurs(lines: list[LineString], max_spur_mm: float) -> list[LineString]:
    """Cut short branches that run from a fork to a dead end, until none are left."""
    while True:
        ends = Counter(key for line in lines for key in _end_keys(line))
        keep = [line for line in lines if not _is_spur(line, ends, max_spur_mm)]
        if len(keep) == len(lines) or not keep:
            return lines
        lines = _merge(keep)


def _is_spur(line: LineString, ends: Counter, max_spur_mm: float) -> bool:
    if line.length >= max_spur_mm:
        return False
    start, end = (ends[key] for key in _end_keys(line))
    return (start == 1 and end >= 3) or (end == 1 and start >= 3)


def _end_keys(line: LineString) -> tuple[tuple[float, float], tuple[float, float]]:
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
