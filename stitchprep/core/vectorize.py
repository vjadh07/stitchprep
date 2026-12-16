"""Turn the cleaned color map into polygons in millimeters.

Each color is traced with marching squares (scikit-image find_contours), which puts
every edge exactly halfway between two pixels. Two neighboring colors therefore get
the very same edge. shapely's coverage_simplify then smooths each shared edge once,
for both sides, so there are no gaps where fabric would show and no overlaps that
would stitch twice. See docs/vectorize-comparison.md for why this beat vtracer and
potrace on our fixtures."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import shapely
from shapely.geometry import MultiPolygon, Polygon
from skimage.measure import find_contours

from stitchprep.core.colors import RGB, Quantized
from stitchprep.core.config import Config

# Pieces smaller than this after tracing are leftovers from corner cases, not design.
SLIVER_AREA_MM2 = 0.01


@dataclass(frozen=True)
class ColorLayer:
    color: RGB
    shapes: tuple[Polygon, ...]  # in mm, origin at the top left, y pointing down


def vectorize(quantized: Quantized, config: Config) -> tuple[ColorLayer, ...]:
    scale = 1.0 / quantized.px_per_mm
    traced = [_trace(quantized.labels == i, scale) for i in range(len(quantized.palette))]
    separated = _remove_overlaps(traced)
    simplified = shapely.coverage_simplify(np.array(separated, dtype=object), config.simplify_mm)
    return tuple(
        ColorLayer(color=color, shapes=_pieces(geometry))
        for color, geometry in zip(quantized.palette, simplified)
    )


def _trace(mask: np.ndarray, scale: float) -> MultiPolygon:
    # Pad so shapes touching the image edge still get closed outlines.
    padded = np.pad(mask, 1).astype(np.float32)
    # "high" keeps pixels that touch only at a corner connected, so diagonal lines stay whole.
    contours = find_contours(padded, 0.5, fully_connected="high")
    # find_contours gives (row, col) of pixel centers in the padded image. Convert to
    # (x, y) where pixel (r, c) covers x from c to c + 1, then to mm.
    rings = [(contour[:, ::-1] - 0.5) * scale for contour in contours if len(contour) >= 4]
    return _assemble(rings)


def _assemble(rings: list[np.ndarray]) -> MultiPolygon:
    """Marching squares rings never cross, so nesting depth decides what a ring is:
    even depth is an outline, odd depth is a hole in the ring just outside it."""
    if not rings:
        return MultiPolygon()
    filled = [Polygon(ring) for ring in rings]
    tree = shapely.STRtree(filled)
    inner, outer = tree.query(filled, predicate="within")
    keep = inner != outer
    inner, outer = inner[keep], outer[keep]
    depth = np.bincount(inner, minlength=len(rings))

    holes: dict[int, list[np.ndarray]] = {}
    for i, j in zip(inner, outer):
        if depth[i] % 2 == 1 and depth[j] == depth[i] - 1:
            holes.setdefault(int(j), []).append(rings[i])

    polygons: list[Polygon] = []
    for i in range(len(rings)):
        if depth[i] % 2 == 0:
            shell = Polygon(rings[i], holes.get(i, []))
            polygons.extend(_polygons_in(shell if shell.is_valid else shapely.make_valid(shell)))
    return MultiPolygon(polygons)


def _remove_overlaps(geometries: list) -> list:
    """Where two colors both claim a corner pixel pair, the earlier (bigger) color keeps it."""
    result = []
    taken = Polygon()
    for geometry in geometries:
        result.append(geometry.difference(taken) if not taken.is_empty else geometry)
        taken = taken.union(geometry)
    return result


def _pieces(geometry) -> tuple[Polygon, ...]:
    return tuple(p for p in _polygons_in(geometry) if p.area >= SLIVER_AREA_MM2)


def _polygons_in(geometry) -> list[Polygon]:
    """All polygons inside any geometry, dropping stray lines and points."""
    polygons: list[Polygon] = []
    for part in shapely.get_parts(geometry):
        if isinstance(part, Polygon):
            polygons.append(part)
        elif hasattr(part, "geoms"):
            polygons.extend(_polygons_in(part))
    return polygons
