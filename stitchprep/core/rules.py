"""Rules engine: decide how every traced shape gets stitched.

0. Details drawn on a shape sit in holes in it, since the art is traced one color at
   a time. A hole is filled back in when only details that would not fill on their own
   sit in it, with no gap of fabric min_feature_mm wide or wider left around them, and
   the shape is then a fill (see 1 and 2): a black beanie with gray letters drawn on it
   is black left in thin strips around the letters. The details are then lines drawn
   on it (see 3). Holes with fabric showing stay open, and so do empty ones, like the
   inside of a small letter o.
1. A mostly thin shape (see 3) with parts at least running_max_width_mm wide is split
   into those wide parts and the lines hanging off them, and each piece goes through
   the rules on its own: a beanie with a face outline and a zip joined to it. Narrower
   wide spots, like the joints of letters right at the limit, stay with their line.
2. Fill test (from the spec): shrink each shape by fill_inset_mm and grow it back.
   If at least half of the shape survives, it is a fill. Hairlines that hang off it
   onto fabric (under half the fill limit, so 0.5 mm wide by default) are split off
   as running stitches. Everything else stays in the fill: corner tips, pixel steps,
   and strokes that just get a little narrower, like the curves and crossbars of
   letters right at the limit.
3. Any other shape is mostly thin (a few wider spots, like letter joints, do not
   change that) and is classified as one piece by the width of its thin part:
   - smaller than min_feature_mm in every direction: too small to stitch.
   - at least running_max_width_mm wide: a fill anyway (only with a large inset).
   - mostly bordered by one other color it stands out from: a line drawn on that
     color, like a drawcord on a jacket. It is a running stitch sewn over that color's
     fill. A sliver thinner than the line along its edge, where the art blurs, counts
     as the color the sliver merges into.
   - mostly bordered by other colors (75%, not the canvas edge), and unlike each of
     them and every mix of two of them: part of the drawing, like a face outline
     between a jacket and skin. It is a running stitch sewn over the fill it merges
     into (see 4).
   - mostly bordered by other stitched shapes, with a color close to one of theirs or
     to a mix of two of them, where they blur into each other: a sliver between
     colors, too thin.
   - otherwise it is a line on fabric: a running stitch along its centerline.
4. Shapes that are too small or too thin merge into the fill they share the most
   border with, so no fabric shows through. With no fill next to them, they are removed.
   A line drawn on a color merges its area into that color's fill the same way, so the
   fill runs on under the line.
5. Long fills up to satin_max_width_mm wide are flagged as satin candidates.

scale_to_keep says how much bigger the design must be for a dropped shape to be
stitched, by the same tests, so the report can suggest a width that keeps it.

"Fabric" means the unstitched area inside the canvas. Outside the canvas is not
fabric (a sliver cut off by the edge of a photo is not a line someone drew), and
neither are gaps too small to see (under min_feature_mm in every direction)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from enum import Enum, StrEnum
from typing import TYPE_CHECKING, Literal

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import MultiLineString, MultiPolygon, Polygon, box
from skimage.color import rgb2lab

from stitchprep.core.centerline import centerline
from stitchprep.core.colors import RGB
from stitchprep.core.config import Config
from stitchprep.core.io_raster import ArtworkError
from stitchprep.core.vectorize import ColorLayer, polygons_in

if TYPE_CHECKING:
    from stitchprep.core.params import StitchParams

# A shape is a fill when at least this share of its area survives the fill test.
# Below it, the shape is a thin stroke with a few wider spots, like the joints of
# letters whose strokes are right at the limit, and it is stitched as one line.
CORE_MIN_SHARE = 0.5

# A thin part only splits off a fill as a hairline when it also fails a gentler fill
# test, with the inset times this. Wider thin parts are the same stroke getting a
# little narrower (or a pixel step on an edge) and stay in the fill.
HAIRLINE_INSET_SHARE = 0.5

# A thin shape with at least this share of its outline away from fabric sits between
# colors. Slivers in the fixtures are at 74% to 100%; a line on fabric
# is at 0%, and an outline drawn around a shape touches it on one side, about 50%.
WEDGED_SHARE = 0.75

# A thin shape between colors with at least this share of its outline on one color is
# a line drawn on that color. A sliver along the edge where two colors meet borders
# each about half.
ONE_COLOR_SHARE = 0.75

# A line drawn on a color is kept only if it stands out from it by at least this much
# (CIE76 delta E). In photo.jpg the thin bands of shading inside a color are mostly 15
# to 25 from it; the cords, zips and seams of a drawing (Viraj's skier) are further.
# Closer lines would barely show in thread and cost trims.
DRAWN_LINE_MIN_DELTA_E = 25.0

# A thin shape between several colors is the blurred edge where they meet when its
# color is within this of one of them or of a mix of two of them. Any further and it
# is part of the drawing, like a face outline between a jacket and skin. The same
# limit as for a line drawn on one color.
BLEND_MAX_DELTA_E = DRAWN_LINE_MIN_DELTA_E

# Fills at least this many times longer than they are wide count as "long" for satin.
SATIN_MIN_ASPECT = 3.0

# How exactly the widest point is measured, in mm.
WIDTH_TOLERANCE_MM = 0.01

# Leftover pieces smaller than this (mm2) are rounding noise from shrinking and growing.
NOISE_AREA_MM2 = 0.001

# Two shapes closer than this (mm) count as touching, to absorb rounding.
TOUCH_MM = 0.001

# Shared borders shorter than this (mm) are corner contacts, not real borders.
MIN_SHARED_MM = 0.05

# Segments per quarter circle when shrinking and growing shapes. Rounding error at a
# 0.5 mm inset stays near 0.002 mm.
BUFFER_QUAD_SEGS = 8

# scale_to_keep finds the scale to within this: 0.2 mm on a 100 mm design.
KEEP_SCALE_TOLERANCE = 0.002


class StitchType(StrEnum):
    FILL = "fill"
    RUNNING = "running"


@dataclass(frozen=True)
class Shape:
    stitch: StitchType
    area: Polygon  # the region in mm, origin at the top left, y pointing down
    centerline: MultiLineString | None  # running stitch path; None for a fill
    width_mm: float  # widest point (diameter of the largest circle that fits)
    length_mm: float  # long side of the tightest rotated box around it
    satin_candidate: bool  # long fill narrow enough for satin, once satin exists
    params: StitchParams | None = None  # stitch settings, filled in by params.assign_params
    over: RGB | None = None  # a line drawn on another color: that color, sewn before it


@dataclass(frozen=True)
class StitchLayer:
    color: RGB
    shapes: tuple[Shape, ...]


@dataclass(frozen=True)
class Change:
    action: Literal["removed", "merged"]
    reason: Literal["too small", "too thin"]
    color: RGB  # thread color the shape had
    merged_into: RGB | None  # thread color that took its area, if merged
    area_mm2: float
    center_mm: tuple[float, float]  # (x, y) from the top left corner
    width_mm: float
    length_mm: float
    area: Polygon  # the shape that was dropped, in mm
    between_colors: bool  # mostly bordered by other colors, not by fabric


class _Kind(Enum):
    FILL = "fill"
    RUNNING = "running"
    DRAWN_ON = "drawn on"  # a line drawn on another color, sewn over its fill
    TOO_SMALL = "too small"
    TOO_THIN = "too thin"


_DROPPED = (_Kind.TOO_SMALL, _Kind.TOO_THIN)

# Shapes whose area goes into a neighboring fill.
_MERGED = (*_DROPPED, _Kind.DRAWN_ON)


@dataclass(frozen=True)
class _Piece:
    polygon: Polygon
    width: float
    length: float


@dataclass(frozen=True)
class _Plan:
    kind: _Kind
    fill: Polygon | None  # area to fill (a fill shape minus its running lines)
    lines: tuple[_Piece, ...]  # parts stitched as running stitches
    between_colors: bool = False  # for a thin shape: mostly bordered by other colors
    thin: _Piece | None = None  # for a thin shape: it, measured by its thin part


class _Neighbors:
    """Every traced shape plus the fabric around them, indexed for finding what
    touches what. Everything is grown by TOUCH_MM once up front, so borders can be
    measured without rounding gaps. lab holds each thread color in LAB, by layer.

    Borders are measured on the outlines as traced, so a detail in a filled hole still
    borders what it really touches. Fabric is what the stitched shapes (covered, with
    their filled holes) leave open."""

    def __init__(
        self,
        outlines: list[Polygon],
        covered: list[Polygon],
        colors: list[RGB],
        canvas_mm: tuple[float, float],
        config: Config,
    ) -> None:
        self.polygons = np.array(outlines, dtype=object)
        self.lab = rgb2lab(np.array([colors], dtype=np.uint8))[0] if colors else np.empty((0, 3))
        self.grown = shapely.buffer(self.polygons, TOUCH_MM, join_style="mitre")
        self.tree = shapely.STRtree(self.polygons)
        fabric = _fabric(np.array(covered, dtype=object), canvas_mm, config)
        self.fabric = shapely.buffer(fabric, TOUCH_MM, join_style="mitre")
        self.fabric_tree = shapely.STRtree(self.fabric)

    def touching(self, shape: Polygon, skip: int) -> list[int]:
        found = self.tree.query(shape, predicate="dwithin", distance=TOUCH_MM)
        return [int(j) for j in found if j != skip]

    def shared_borders(self, index: int) -> dict[int, float]:
        """Length of shape `index`'s outline that each touching shape borders (mm)."""
        shape = self.polygons[index]
        others = self.touching(shape, skip=index)
        lengths = _covered(shape.boundary, self.grown[others])
        return {j: length for j, length in zip(others, lengths) if length >= MIN_SHARED_MM}

    def away_from_fabric(self, shape: Polygon) -> float:
        """Share of the shape's outline that does not face fabric (0 to 1)."""
        outline = shape.boundary
        hits = self.fabric_tree.query(outline, predicate="intersects")
        exposed = sum(_covered(outline, self.fabric[hits]))
        return max(0.0, 1.0 - exposed / outline.length)


def _fabric(polygons: np.ndarray, canvas_mm: tuple[float, float], config: Config) -> np.ndarray:
    """Unstitched areas inside the canvas that are big enough to see."""
    open_areas = box(0.0, 0.0, *canvas_mm).difference(shapely.union_all(polygons))
    visible = [p for p in polygons_in(open_areas) if measure_length(p) >= config.min_feature_mm]
    return np.array(visible, dtype=object)


def apply_rules(
    layers: tuple[ColorLayer, ...], canvas_mm: tuple[float, float], config: Config
) -> tuple[tuple[StitchLayer, ...], tuple[Change, ...]]:
    """Classify every shape. canvas_mm is the design's (width, height)."""
    split = _traced_pieces(layers, config)
    owners = [index for index, _, _ in split]
    pieces = [piece for _, piece, _ in split]
    outlines = [outline for _, _, outline in split]
    colors = [layer.color for layer in layers]
    covered = [piece.polygon for piece in pieces]
    neighbors = _Neighbors(outlines, covered, colors, canvas_mm, config)
    borders = [neighbors.shared_borders(i) for i in range(len(pieces))]
    plans = [_plan(piece, neighbors, config) for piece in pieces]
    # Slivers first, then lines drawn on a color: a blurred edge along a line is a
    # sliver thinner than the line, and counts as the color it merges into.
    first = _merge_targets(plans, borders)
    drawn = _Drawn(pieces, outlines, owners, plans, borders, first, neighbors.lab)
    plans = [drawn.replan(i, plan) for i, plan in enumerate(plans)]
    targets = _merge_targets(plans, borders)

    stitch_layers = _build_layers(layers, owners, pieces, plans, targets, config)
    if not stitch_layers:
        raise ArtworkError(
            f"Nothing left to stitch: every shape is under the {config.min_feature_mm:g} mm "
            "minimum detail size. Try a bigger width."
        )
    return stitch_layers, _changes(layers, owners, pieces, plans, targets)


def scale_to_keep(change: Change, config: Config, max_scale: float) -> float | None:
    """How many times bigger the design must be for this dropped shape to be stitched,
    or None if even max_scale is not enough.

    The shape is grown as it is. At a new size the art is traced again, a little
    differently, so a caller suggesting a size should leave some margin.
    """
    if max_scale <= 1 or not _kept_at(change, max_scale, config):
        return None
    low, high = 1.0, max_scale
    while high - low > KEEP_SCALE_TOLERANCE:
        middle = (low + high) / 2
        if _kept_at(change, middle, config):
            high = middle
        else:
            low = middle
    return high


def _kept_at(change: Change, scale: float, config: Config) -> bool:
    """Whether the dropped shape, grown `scale` times, passes the tests that dropped it.

    Its width and length grow with it, which saves measuring them again: only the
    fill test needs the grown outline.
    """
    grown = affinity.scale(change.area, scale, scale, origin=(0, 0))
    piece = _Piece(grown, change.width_mm * scale, change.length_mm * scale)
    cores = _cores(piece, config)
    if cores and sum(core.area for core in cores) >= CORE_MIN_SHARE * grown.area:
        return True
    return _classify_thin(piece, change.between_colors, config) in (_Kind.FILL, _Kind.RUNNING)


def measure_width(shape: Polygon) -> float:
    """Widest point: diameter of the largest circle that fits inside."""
    return 2 * shapely.maximum_inscribed_circle(shape, WIDTH_TOLERANCE_MM).length


def measure_length(shape: Polygon) -> float:
    """Long side of the tightest rotated box around the shape."""
    corners = shapely.get_coordinates(shapely.minimum_rotated_rectangle(shape))
    if len(corners) < 2:
        return 0.0
    return float(np.linalg.norm(np.diff(corners, axis=0), axis=1).max())


def _measure(shape: Polygon) -> _Piece:
    return _Piece(shape, measure_width(shape), measure_length(shape))


def _covered(line, grown_others: np.ndarray) -> list[float]:
    """How much of `line` each of the (already grown) other shapes covers, in mm."""
    if len(grown_others) == 0:
        return []
    return [float(length) for length in shapely.length(shapely.intersection(line, grown_others))]


def _traced_pieces(
    layers: tuple[ColorLayer, ...], config: Config
) -> list[tuple[int, _Piece, Polygon]]:
    """Every piece the rules judge, as (layer index, piece, outline): each traced shape
    with its holes of details filled in (rule 0), split into its wide parts and their
    lines (rule 1). The outline is the piece as traced, without the filled holes."""
    traced = [(index, shape) for index, layer in enumerate(layers) for shape in layer.shapes]
    details = _Details([shape for _, shape in traced], config)
    split = []
    for k, (index, shape) in enumerate(traced):
        filled = details.filled(k)
        for piece in _split_wide_parts(_measure(filled), config):
            outline = piece.polygon if filled is shape else _as_traced(piece.polygon, shape)
            split.append((index, piece, outline))
    return split


def _as_traced(piece: Polygon, shape: Polygon) -> MultiPolygon:
    """The part of a piece of a filled shape that was traced, without stray lines or
    points where the two only touch, so it always has an outline to measure."""
    return MultiPolygon(polygons_in(piece.intersection(shape)))


class _Details:
    """Finds the holes in traced shapes that only hold details drawn on the shape
    (rule 0). A shape in a hole is judged with its own holes filled, so a band with
    letters in it is a fill, not a detail, in the hole of the jacket around it."""

    def __init__(self, shapes: list[Polygon], config: Config) -> None:
        self.shapes = shapes
        self.config = config
        self.tree = shapely.STRtree(shapes)
        self._filled: dict[int, Polygon] = {}
        self._is_detail: dict[int, bool] = {}

    def filled(self, index: int) -> Polygon:
        """Shape `index` with its holes of details filled in, if that makes it a fill."""
        if index not in self._filled:
            self._filled[index] = self._fill_holes(self.shapes[index])
        return self._filled[index]

    def _fill_holes(self, shape: Polygon) -> Polygon:
        open_rings = [ring for ring in shape.interiors if not self._only_details(Polygon(ring))]
        if len(open_rings) == len(shape.interiors):
            return shape
        filled = Polygon(shape.exterior, open_rings)
        return filled if _is_fill(_measure(filled), self.config) else shape

    def _only_details(self, hole: Polygon) -> bool:
        inside = [int(j) for j in self.tree.query(hole, predicate="covers")]
        if not inside or not all(self._detail(j) for j in inside):
            return False
        gaps = hole.difference(shapely.union_all([self.shapes[j] for j in inside]))
        return all(
            measure_width(gap) < self.config.min_feature_mm
            for gap in polygons_in(gaps)
            if gap.area >= NOISE_AREA_MM2
        )

    def _detail(self, index: int) -> bool:
        if index not in self._is_detail:
            self._is_detail[index] = not _is_fill(_measure(self.filled(index)), self.config)
        return self._is_detail[index]


def _is_fill(piece: _Piece, config: Config) -> bool:
    """Passes the fill test, or has parts wide enough to fill on their own (rule 1)."""
    cores = _cores(piece, config)
    if cores and sum(core.area for core in cores) >= CORE_MIN_SHARE * piece.polygon.area:
        return True
    wide = config.running_max_width_mm
    return piece.width >= wide and any(measure_width(core) >= wide for core in cores)


def _split_wide_parts(piece: _Piece, config: Config) -> list[_Piece]:
    """A mostly thin shape with parts wide enough to fill, as those parts and the lines
    hanging off them. Any other shape comes back whole. Bits of the rest too short to
    be a line (corners the fill test rounds off) stay with the wide parts."""
    if piece.width < config.running_max_width_mm:
        return [piece]
    cores = _cores(piece, config)
    if not cores or sum(core.area for core in cores) >= CORE_MIN_SHARE * piece.polygon.area:
        return [piece]
    wide = [core for core in cores if measure_width(core) >= config.running_max_width_mm]
    if not wide:
        return [piece]
    lines, bits = [], []
    for part in polygons_in(piece.polygon.difference(shapely.union_all(wide))):
        is_line = part.area >= NOISE_AREA_MM2 and measure_length(part) >= config.min_feature_mm
        (lines if is_line else bits).append(part)
    body = polygons_in(shapely.union_all([*wide, *bits]))
    return [_measure(part) for part in (*body, *lines) if part.area >= NOISE_AREA_MM2]


def _plan(piece: _Piece, neighbors: _Neighbors, config: Config) -> _Plan:
    cores = _cores(piece, config)
    core_area = sum(core.area for core in cores)
    if cores and core_area >= CORE_MIN_SHARE * piece.polygon.area:
        lines = tuple(_hairlines(piece, neighbors, config))
        fill = piece.polygon
        if lines:
            fill = fill.difference(shapely.union_all([line.polygon for line in lines]))
        return _Plan(_Kind.FILL, fill, lines)

    thin = _Piece(piece.polygon, _thin_width(piece, cores), piece.length)
    between_colors = neighbors.away_from_fabric(piece.polygon) >= WEDGED_SHARE
    kind = _classify_thin(thin, between_colors, config)
    if kind is _Kind.RUNNING:
        return _Plan(kind, None, (thin,))
    fill = piece.polygon if kind is _Kind.FILL else None
    return _Plan(kind, fill, (), between_colors, thin)


@dataclass(frozen=True)
class _Drawn:
    """Finds the thin shapes between colors that are lines drawn on one color, or parts
    of the drawing unlike every color around them, once the slivers know where they go
    (first). Shares of border are of the traced outline."""

    pieces: list[_Piece]
    outlines: list[Polygon]
    owners: list[int]
    plans: list[_Plan]
    borders: list[dict[int, float]]
    first: dict[int, int]
    lab: np.ndarray

    def replan(self, index: int, plan: _Plan) -> _Plan:
        if plan.kind is not _Kind.TOO_THIN:
            return plan
        around = self._around(index)
        if self._under(index, around) is None and not self._unlike_all(index, around):
            return plan
        return _Plan(_Kind.DRAWN_ON, None, (plan.thin,), plan.between_colors, plan.thin)

    def _around(self, index: int) -> dict[int, float]:
        """Border length by the color of each neighbor, other than its own color."""
        by_color: dict[int, float] = defaultdict(float)
        for j, length in self.borders[index].items():
            by_color[self._seen_as(j, index)] += length
        by_color.pop(self.owners[index], None)
        return by_color

    def _under(self, index: int, around: dict[int, float]) -> int | None:
        """The color the shape is drawn on, if one other color it stands out from
        borders most of its outline."""
        if not around:
            return None
        under = max(sorted(around), key=around.__getitem__)
        if around[under] < ONE_COLOR_SHARE * self.outlines[index].boundary.length:
            return None
        contrast = float(np.linalg.norm(self.lab[self.owners[index]] - self.lab[under]))
        return under if contrast >= DRAWN_LINE_MIN_DELTA_E else None

    def _unlike_all(self, index: int, around: dict[int, float]) -> bool:
        """Whether other colors border most of the shape's outline and it is unlike each
        of them and every mix of two of them: part of the drawing, not the band where
        two colors blur into each other. A strip along the canvas edge is not judged."""
        if sum(around.values()) < WEDGED_SHARE * self.outlines[index].boundary.length:
            return False
        own = self.lab[self.owners[index]]
        colors = [self.lab[j] for j in sorted(around)]
        return all(_to_mix(own, a, b) >= BLEND_MAX_DELTA_E for a in colors for b in colors)

    def _seen_as(self, neighbor: int, index: int) -> int:
        """A neighbor's color, or for a sliver thinner than the shape, the color the
        sliver merges into."""
        is_sliver = self.plans[neighbor].kind in _DROPPED and neighbor in self.first
        if is_sliver and self.pieces[neighbor].width < self.pieces[index].width:
            return self.owners[self.first[neighbor]]
        return self.owners[neighbor]


def _to_mix(color: np.ndarray, a: np.ndarray, b: np.ndarray) -> float:
    """Delta E from a LAB color to the nearest mix of LAB colors a and b."""
    step = b - a
    length = float(np.dot(step, step))
    share = 0.0 if length == 0 else float(np.clip(np.dot(color - a, step) / length, 0, 1))
    return float(np.linalg.norm(color - (a + share * step)))


def _cores(piece: _Piece, config: Config) -> list[Polygon]:
    """Parts that survive shrinking by fill_inset_mm and growing back."""
    if piece.width <= 2 * config.fill_inset_mm:
        return []
    opened = _opening(piece.polygon, config.fill_inset_mm)
    return [p for p in polygons_in(opened) if measure_length(p) >= config.min_feature_mm]


def _opening(shape: Polygon, inset: float):
    """The shape shrunk by `inset` and grown back: every part at least 2 x inset wide."""
    shrunk = shape.buffer(-inset, quad_segs=BUFFER_QUAD_SEGS)
    return shrunk.buffer(inset, quad_segs=BUFFER_QUAD_SEGS).intersection(shape)


def _thin_width(piece: _Piece, cores: list[Polygon]) -> float:
    """Widest point of the part of a mostly thin shape that failed the fill test."""
    if not cores:
        return piece.width
    rest = polygons_in(piece.polygon.difference(shapely.union_all(cores)))
    widths = [measure_width(part) for part in rest if part.area >= NOISE_AREA_MM2]
    return max(widths, default=piece.width)


def _hairlines(piece: _Piece, neighbors: _Neighbors, config: Config) -> list[_Piece]:
    """Hairlines hanging off a fill shape onto fabric, as running stitch pieces."""
    kept = _opening(piece.polygon, config.fill_inset_mm * HAIRLINE_INSET_SHARE)
    lines = []
    for part in polygons_in(piece.polygon.difference(kept)):
        if part.area < NOISE_AREA_MM2 or measure_length(part) < config.min_feature_mm:
            continue  # corner tip or rounding leftover: it stays in the fill
        thin = _measure(part)
        between_colors = neighbors.away_from_fabric(part) >= WEDGED_SHARE
        if _classify_thin(thin, between_colors, config) is _Kind.RUNNING:
            lines.append(thin)
    return lines


def _classify_thin(piece: _Piece, between_colors: bool, config: Config) -> _Kind:
    if piece.length < config.min_feature_mm:
        return _Kind.TOO_SMALL
    if piece.width >= config.running_max_width_mm:
        return _Kind.FILL
    if between_colors:
        return _Kind.TOO_THIN
    return _Kind.RUNNING


def _merge_targets(plans: list[_Plan], borders: list[dict[int, float]]) -> dict[int, int]:
    """Fill shape each dropped shape, or line drawn on a color, merges into. A shape
    next to a fill merges into the fill it shares the most border with. A shape that
    only touches other dropped shapes follows them into their fill. Shapes missing here
    are removed.

    Each pass only looks at targets settled in earlier passes, so the result does not
    depend on the order of the shapes."""
    fills = {i for i, plan in enumerate(plans) if plan.kind is _Kind.FILL}
    pending = [i for i, plan in enumerate(plans) if plan.kind in _MERGED]
    targets: dict[int, int] = {}
    while pending:
        settled = dict(targets)
        waiting = []
        for i in pending:
            options = {j: length for j, length in borders[i].items() if j in fills or j in settled}
            if options:
                best = max(sorted(options), key=options.__getitem__)
                targets[i] = best if best in fills else settled[best]
            else:
                waiting.append(i)
        if len(waiting) == len(pending):
            break
        pending = waiting
    return targets


def _build_layers(
    layers: tuple[ColorLayer, ...],
    owners: list[int],
    pieces: list[_Piece],
    plans: list[_Plan],
    targets: dict[int, int],
    config: Config,
) -> tuple[StitchLayer, ...]:
    incoming: dict[int, list[Polygon]] = defaultdict(list)
    for i, j in targets.items():
        incoming[j].append(pieces[i].polygon)

    shapes: dict[int, list[Shape]] = defaultdict(list)
    for i, plan in enumerate(plans):
        if plan.fill is not None:
            merged = shapely.union_all([plan.fill, *incoming[i]]) if incoming[i] else plan.fill
            fills = [p for p in polygons_in(merged) if p.area >= NOISE_AREA_MM2]
            shapes[owners[i]].extend(_fill(p, config) for p in fills)
        over = None
        if plan.kind is _Kind.DRAWN_ON and i in targets:
            if owners[targets[i]] == owners[i]:
                continue  # the color under it merged into its own color: it is that fill
            over = layers[owners[targets[i]]].color
        shapes[owners[i]].extend(_running(line, config, over) for line in plan.lines)
    return tuple(
        StitchLayer(color=layer.color, shapes=tuple(shapes[index]))
        for index, layer in enumerate(layers)
        if shapes[index]
    )


def _fill(polygon: Polygon, config: Config) -> Shape:
    width, length = measure_width(polygon), measure_length(polygon)
    is_long = polygon.area >= SATIN_MIN_ASPECT * width * width
    return Shape(
        stitch=StitchType.FILL,
        area=polygon,
        centerline=None,
        width_mm=width,
        length_mm=length,
        satin_candidate=width <= config.satin_max_width_mm and is_long,
    )


def _running(piece: _Piece, config: Config, over: RGB | None = None) -> Shape:
    return Shape(
        stitch=StitchType.RUNNING,
        area=piece.polygon,
        centerline=centerline(piece.polygon, config.simplify_mm),
        width_mm=piece.width,
        length_mm=piece.length,
        satin_candidate=False,
        over=over,
    )


def _changes(
    layers: tuple[ColorLayer, ...],
    owners: list[int],
    pieces: list[_Piece],
    plans: list[_Plan],
    targets: dict[int, int],
) -> tuple[Change, ...]:
    changes = []
    for i, (piece, plan) in enumerate(zip(pieces, plans)):
        if plan.kind not in _DROPPED:
            continue
        target = targets.get(i)
        center = piece.polygon.centroid
        changes.append(
            Change(
                action="merged" if target is not None else "removed",
                reason=plan.kind.value,
                color=layers[owners[i]].color,
                merged_into=layers[owners[target]].color if target is not None else None,
                area_mm2=round(piece.polygon.area, 4),
                center_mm=(round(center.x, 2), round(center.y, 2)),
                width_mm=round(piece.width, 2),
                length_mm=round(piece.length, 2),
                area=piece.polygon,
                between_colors=plan.between_colors,
            )
        )
    return tuple(changes)
