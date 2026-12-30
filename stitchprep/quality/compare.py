"""Does a machine file sew what Ink/Stitch planned?

Ink/Stitch's CSV is the plan. The DST or PES read back is what a machine would sew. Both
become needle points in order, each with how the thread got there: sewn from the point
before, moved without sewing, cut on the way, or a new color. The two lists are walked
side by side.

- Every planned needle point must be in the file at the same place, give or take the
  rounding to tenths of a mm both formats use.
- A file may break one long planned stitch into shorter ones on the same line (DST does
  over 12.1 mm). Those pieces are counted, not called wrong.
- The thread must get to each point the same way: a planned stitch must not become a
  jump, a planned cut must be in the file, and the file must not cut where the plan
  doesn't.

A PES counts positions from the design's top-left corner, not from the plan's origin, so
it is moved onto the plan by that corner first. A DST keeps the plan's origin, which is
where the machine starts, so it is compared where it is.

The header and, for PES, the thread colors are checked against the moves too.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

import numpy as np

from stitchprep.quality.dst import DstFile, read_dst
from stitchprep.quality.pes import PesFile, read_pes
from stitchprep.quality.stitch_list import COLOR_CHANGE, STITCH, TRIM, StitchList

# Both formats store positions in tenths of a mm, so each axis can be off by half of that.
ROUNDING_MM = 0.05
SAME_PLACE_MM = math.hypot(ROUNDING_MM, ROUNDING_MM) + 1e-6
# Sizes in a header are whole tenths of a mm too.
HEADER_MM = 0.1 + 1e-6
MM_DECIMALS = 2
# How many differences of one kind to name before only counting the rest.
NAMED = 3

DST = "dst"
PES = "pes"


@dataclass(frozen=True)
class NeedlePoint:
    x_mm: float
    y_mm: float
    # How the thread got here from the needle point before.
    sewn: bool
    cut: bool
    new_color: bool


@dataclass(frozen=True)
class FileCheck:
    file_format: str
    planned_stitches: int
    file_stitches: int
    # File stitches on the line of a longer planned stitch, from breaking it up.
    split_stitches: int
    # The furthest a matched needle point is from where it was planned.
    largest_offset_mm: float
    planned_cuts: int
    file_cuts: int
    planned_color_changes: int
    file_color_changes: int
    # Plain sentences, one per difference. No problems means the file sews the plan.
    problems: tuple[str, ...]

    @property
    def sews_the_plan(self) -> bool:
        return not self.problems

    def to_dict(self) -> dict[str, object]:
        return {
            "file_format": self.file_format,
            "sews_the_plan": self.sews_the_plan,
            "planned_stitches": self.planned_stitches,
            "file_stitches": self.file_stitches,
            "split_stitches": self.split_stitches,
            "largest_offset_mm": self.largest_offset_mm,
            "planned_cuts": self.planned_cuts,
            "file_cuts": self.file_cuts,
            "planned_color_changes": self.planned_color_changes,
            "file_color_changes": self.file_color_changes,
            "problems": list(self.problems),
        }


def check_dst(plan: StitchList, data: bytes) -> FileCheck:
    """Check a DST file against the plan it was made from."""
    dst = read_dst(data)
    return compare(plan, dst.stitch_list, DST, extra_problems=dst_header_problems(dst))


def check_pes(plan: StitchList, data: bytes) -> FileCheck:
    """Check a PES file against the plan it was made from."""
    pes = read_pes(data)
    extra = pes_header_problems(pes) + thread_problems(plan, pes)
    return compare(plan, pes.stitch_list, PES, extra_problems=extra, by_corner=True)


def compare(
    plan: StitchList,
    made: StitchList,
    file_format: str,
    extra_problems: tuple[str, ...] = (),
    by_corner: bool = False,
) -> FileCheck:
    """Walk the planned needle points and the file's side by side. With by_corner, the
    file is first moved so its top-left corner sits on the plan's."""
    planned, found = needle_points(plan), needle_points(made)
    if by_corner:
        found = _moved_onto(found, planned)
    walk = _walk(planned, found, file_format)
    return FileCheck(
        file_format=file_format,
        planned_stitches=len(planned),
        file_stitches=len(found),
        split_stitches=walk.splits,
        largest_offset_mm=round(walk.largest_offset, MM_DECIMALS),
        planned_cuts=sum(point.cut for point in planned),
        file_cuts=sum(point.cut for point in found),
        planned_color_changes=_color_changes(plan),
        file_color_changes=_color_changes(made),
        problems=walk.problems + extra_problems,
    )


def needle_points(stitch_list: StitchList) -> list[NeedlePoint]:
    """Every needle point, with how the thread got there from the one before."""
    points: list[NeedlePoint] = []
    sewn = cut = new_color = False
    for move in stitch_list.moves:
        if move.kind == STITCH:
            points.append(NeedlePoint(move.x_mm, move.y_mm, sewn and not cut, cut, new_color))
            sewn, cut, new_color = True, False, False
        elif move.kind == TRIM:
            cut = True
        elif move.kind == COLOR_CHANGE:
            cut = new_color = True
        else:
            # A jump or a stop: the frame moves, nothing is sewn on the way.
            sewn = False
    if not points:
        return points
    # Nothing comes before the first point, so nothing about the way there counts.
    return [replace(points[0], sewn=False, cut=False, new_color=False), *points[1:]]


def _moved_onto(points: list[NeedlePoint], target: list[NeedlePoint]) -> list[NeedlePoint]:
    """The points moved so their top-left corner is the target's. The file's positions
    are whole tenths of a mm, so the move is too: the plan's corner is unrounded, and
    moving by the exact gap would add up to another 0.05 mm to every point."""
    if not points or not target:
        return points
    dx = _tenths(min(p.x_mm for p in target) - min(p.x_mm for p in points))
    dy = _tenths(min(p.y_mm for p in target) - min(p.y_mm for p in points))
    return [replace(p, x_mm=p.x_mm + dx, y_mm=p.y_mm + dy) for p in points]


@dataclass(frozen=True)
class _Walk:
    splits: int
    largest_offset: float
    problems: tuple[str, ...]


def _walk(planned: list[NeedlePoint], found: list[NeedlePoint], file_format: str) -> _Walk:
    splits = 0
    largest = 0.0
    differences: dict[str, list[int]] = {}
    at = 0
    for index, point in enumerate(planned):
        while at < len(found) and _is_split(found[at], planned, index):
            splits += 1
            at += 1
        if at == len(found):
            problem = f"The {file_format.upper()} stops after {at} of {len(planned)} needle points."
            return _Walk(splits, largest, (problem,))
        here = found[at]
        offset = math.dist((point.x_mm, point.y_mm), (here.x_mm, here.y_mm))
        if offset > SAME_PLACE_MM:
            problem = (
                f"Needle point {index + 1} is at ({here.x_mm:.1f}, {here.y_mm:.1f}) mm in the "
                f"{file_format.upper()}, planned at ({point.x_mm:.2f}, {point.y_mm:.2f}) mm. "
                "From there the stitches don't match."
            )
            return _Walk(splits, largest, (problem,))
        largest = max(largest, offset)
        for kind in _ways_differ(point, here):
            differences.setdefault(kind, []).append(index + 1)
        at += 1
    problems = tuple(_describe(kind, points, file_format) for kind, points in differences.items())
    if at < len(found):
        extra = _count(len(found) - at, "more needle point")
        problems += (f"The {file_format.upper()} has {extra} after the plan ends.",)
    return _Walk(splits, largest, problems)


def _is_split(candidate: NeedlePoint, planned: list[NeedlePoint], index: int) -> bool:
    """Is this file point a piece of the planned stitch that ends at planned[index]?"""
    target = planned[index]
    if index == 0 or not target.sewn or not candidate.sewn:
        return False
    start = planned[index - 1]
    here = (candidate.x_mm, candidate.y_mm)
    ends = ((start.x_mm, start.y_mm), (target.x_mm, target.y_mm))
    if any(math.dist(here, end) <= SAME_PLACE_MM for end in ends):
        return False
    return _distance_to_segment(here, *ends) <= SAME_PLACE_MM


def _distance_to_segment(
    point: tuple[float, float], start: tuple[float, float], end: tuple[float, float]
) -> float:
    along = (end[0] - start[0], end[1] - start[1])
    length_squared = along[0] ** 2 + along[1] ** 2
    if length_squared == 0:
        return math.dist(point, start)
    share = ((point[0] - start[0]) * along[0] + (point[1] - start[1]) * along[1]) / length_squared
    share = min(1.0, max(0.0, share))
    return math.dist(point, (start[0] + share * along[0], start[1] + share * along[1]))


# How each difference reads for one needle point and for several.
_WAYS = {
    "stitch_became_jump": (
        "is sewn to in the plan but jumped to in the file",
        "are sewn to in the plan but jumped to in the file",
    ),
    "jump_became_stitch": (
        "is jumped to in the plan but sewn to in the file",
        "are jumped to in the plan but sewn to in the file",
    ),
    "cut_missing": (
        "has a cut before it in the plan that the file leaves out",
        "have a cut before them in the plan that the file leaves out",
    ),
    "cut_added": (
        "has a cut before it in the file that the plan doesn't",
        "have a cut before them in the file that the plan doesn't",
    ),
    "color_change_moved": (
        "starts a new color in one and not the other",
        "start a new color in one and not the other",
    ),
}


def _ways_differ(planned: NeedlePoint, found: NeedlePoint) -> list[str]:
    kinds = []
    if planned.sewn and not found.sewn:
        kinds.append("stitch_became_jump")
    if found.sewn and not planned.sewn:
        kinds.append("jump_became_stitch")
    if planned.cut and not found.cut:
        kinds.append("cut_missing")
    if found.cut and not planned.cut:
        kinds.append("cut_added")
    if planned.new_color != found.new_color:
        kinds.append("color_change_moved")
    return kinds


def _describe(kind: str, points: list[int], file_format: str) -> str:
    named = ", ".join(str(point) for point in points[:NAMED])
    more = f" and {len(points) - NAMED} more" if len(points) > NAMED else ""
    one, several = _WAYS[kind]
    which, way = ("Needle point", one) if len(points) == 1 else ("Needle points", several)
    way = way.replace("the file", f"the {file_format.upper()}")
    return f"{which} {named}{more} {way}."


def _color_changes(stitch_list: StitchList) -> int:
    return sum(1 for move in stitch_list.moves if move.kind == COLOR_CHANGE)


def dst_header_problems(dst: DstFile) -> tuple[str, ...]:
    """Where the DST header disagrees with the file's own moves."""
    header, moves = dst.header, dst.stitch_list.moves
    problems: list[str] = []
    changes = _color_changes(dst.stitch_list)
    if header.color_changes is not None and header.color_changes != changes:
        problems.append(
            f"The DST header says {_count(header.color_changes, 'color change')}, "
            f"the moves have {changes}."
        )
    if header.extents_mm is not None:
        points = dst.stitch_list.needle_points()
        low, high = points.min(axis=0), points.max(axis=0)
        # The header counts y up, so the design's top (+Y) is the lowest y here.
        actual = (high[0], -low[0], -low[1], high[1])
        if not np.allclose(header.extents_mm, actual, atol=HEADER_MM):
            problems.append(
                f"The DST header's extents {_mm_list(header.extents_mm)} don't match the "
                f"stitches' {_mm_list(actual)} (+x, -x, +y, -y)."
            )
    if header.end_mm is not None:
        end = (moves[-1].x_mm, -moves[-1].y_mm)
        if not np.allclose(header.end_mm, end, atol=HEADER_MM):
            problems.append(
                f"The DST header says the needle ends at {_mm_list(header.end_mm)}, "
                f"the moves end at {_mm_list(end)}."
            )
    return tuple(problems)


def pes_header_problems(pes: PesFile) -> tuple[str, ...]:
    """Where the PEC block's header disagrees with its own moves."""
    problems: list[str] = []
    blocks = _color_changes(pes.stitch_list) + 1
    if len(pes.thread_slots) != blocks:
        problems.append(
            f"The PES lists {_count(len(pes.thread_slots), 'thread color')} "
            f"for {_count(blocks, 'color block')}."
        )
    size = tuple(np.ptp(pes.stitch_list.needle_points(), axis=0))
    if not np.allclose(pes.size_mm, size, atol=HEADER_MM):
        problems.append(
            f"The PES says the design is {_mm_list(pes.size_mm)} mm, "
            f"its stitches cover {_mm_list(size)} mm."
        )
    return tuple(problems)


def thread_problems(plan: StitchList, pes: PesFile) -> tuple[str, ...]:
    """Where the PES's thread colors aren't the planned ones, color block by color block.
    A design matched to another thread chart gets the nearest PES color, so this only
    holds for designs matched to the bundled Brother PES chart."""
    if len(plan.threads) != len(pes.stitch_list.threads):
        return (
            f"The plan has {_count(len(plan.threads), 'thread')} "
            f"and the PES {len(pes.stitch_list.threads)}.",
        )
    return tuple(
        f"Color {block} is {found} in the PES, planned {planned}."
        for block, (planned, found) in enumerate(zip(plan.threads, pes.stitch_list.threads), 1)
        if planned.lower() != found.lower()
    )


def _count(number: int, thing: str) -> str:
    return f"{number} {thing}" if number == 1 else f"{number} {thing}s"


def _tenths(value: float) -> float:
    return round(value * 10) / 10


def _mm_list(values: tuple[float, ...]) -> str:
    return "(" + ", ".join(f"{value:.1f}" for value in values) + ")"
