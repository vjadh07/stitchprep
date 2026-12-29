"""Scores for a stitch list: counts, stitch lengths, untrimmed jumps, size against the hoop, and
dense spots. Every line a score is measured against comes from a source named in
docs/decisions.md, not from a guess.

Short stitches and dense spots are counted, not judged: a fill turning at the end of
each row makes short stitches and dense edges on purpose, so these numbers are for
comparing one engine version with the next.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np
from scipy.spatial import cKDTree

from stitchprep.quality.stitch_list import COLOR_CHANGE, JUMP, STITCH, TRIM, StitchList

# Ink/Stitch's preferences page: W6 machines can drop stitches shorter than 0.3 mm.
SHORT_STITCH_MM = 0.3
# The longest stitch a Tajima DST file holds in one move (ternary code, Wilcom's format
# values). pyembroidery splits a longer one when it writes the file.
DST_MAX_STITCH_MM = 12.1
# Ink/Stitch's density map defaults: a needle point is red with 6 points, itself
# included, within 0.5 mm, and yellow with 3.
DENSITY_RADIUS_MM = 0.5
DENSITY_RED_POINTS = 6
DENSITY_YELLOW_POINTS = 3

MM_DECIMALS = 2
# A trim or a color change cuts the thread, so the jump after one leaves nothing behind.
CUTS = frozenset({TRIM, COLOR_CHANGE})


@dataclass(frozen=True)
class StitchScores:
    stitches: int
    jumps: int
    trims: int
    color_changes: int
    # Thread blocks with at least one stitch in them.
    colors: int
    width_mm: float
    height_mm: float
    # The smallest gap to the hoop's edge with the design centered. Under 0, it doesn't fit.
    hoop_margin_mm: float
    shortest_stitch_mm: float
    longest_stitch_mm: float
    short_stitches: int
    too_long_stitches: int
    # Jumps straight after a stitch, with no trim: thread left lying on top.
    untrimmed_jumps: int
    longest_untrimmed_jump_mm: float
    dense_red: int
    dense_yellow: int

    def to_dict(self) -> dict[str, int | float]:
        return asdict(self)


def score(stitch_list: StitchList, hoop_mm: tuple[float, float]) -> StitchScores:
    """Score a stitch list for a design meant for a hoop of (width, height) mm."""
    lengths = stitch_lengths(stitch_list)
    points = stitch_list.needle_points()
    width, height = np.ptp(points, axis=0)
    untrimmed = untrimmed_jump_lengths(stitch_list)
    red, yellow = dense_points(points)
    kinds = [move.kind for move in stitch_list.moves]
    return StitchScores(
        stitches=kinds.count(STITCH),
        jumps=kinds.count(JUMP),
        trims=kinds.count(TRIM),
        color_changes=kinds.count(COLOR_CHANGE),
        colors=stitched_colors(stitch_list),
        width_mm=_mm(width),
        height_mm=_mm(height),
        hoop_margin_mm=_mm(min(hoop_mm[0] - width, hoop_mm[1] - height) / 2),
        shortest_stitch_mm=_mm(min(lengths, default=0.0)),
        longest_stitch_mm=_mm(max(lengths, default=0.0)),
        short_stitches=sum(1 for length in lengths if length < SHORT_STITCH_MM),
        too_long_stitches=sum(1 for length in lengths if length > DST_MAX_STITCH_MM),
        untrimmed_jumps=len(untrimmed),
        longest_untrimmed_jump_mm=_mm(max(untrimmed, default=0.0)),
        dense_red=red,
        dense_yellow=yellow,
    )


def stitch_lengths(stitch_list: StitchList) -> list[float]:
    """The length of every stitch: from one needle point to the next, with nothing between."""
    moves = stitch_list.moves
    return [
        math.dist((a.x_mm, a.y_mm), (b.x_mm, b.y_mm))
        for a, b in zip(moves, moves[1:])
        if a.kind == STITCH and b.kind == STITCH
    ]


def untrimmed_jump_lengths(stitch_list: StitchList) -> list[float]:
    """Every untrimmed jump: a run of jumps straight after a stitch, from that stitch to
    where the jumps end, which is where the thread lies."""
    lengths: list[float] = []
    last_stitch: tuple[float, float] | None = None
    jumped_to: tuple[float, float] | None = None
    for move in stitch_list.moves:
        here = (move.x_mm, move.y_mm)
        if move.kind == JUMP:
            if last_stitch is not None:
                jumped_to = here
            continue
        if jumped_to is not None and last_stitch is not None:
            lengths.append(math.dist(last_stitch, jumped_to))
        jumped_to = None
        if move.kind == STITCH:
            last_stitch = here
        elif move.kind in CUTS:
            last_stitch = None
    return lengths


def stitched_colors(stitch_list: StitchList) -> int:
    """How many thread blocks have at least one stitch."""
    blocks = 0
    stitched = False
    for move in stitch_list.moves:
        if move.kind == COLOR_CHANGE:
            blocks += stitched
            stitched = False
        elif move.kind == STITCH:
            stitched = True
    return blocks + stitched


def dense_points(points: np.ndarray) -> tuple[int, int]:
    """How many needle points are red and how many yellow on Ink/Stitch's density map."""
    near = cKDTree(points).query_ball_point(points, r=DENSITY_RADIUS_MM, return_length=True)
    red = int(np.count_nonzero(near >= DENSITY_RED_POINTS))
    yellow = int(np.count_nonzero((near >= DENSITY_YELLOW_POINTS) & (near < DENSITY_RED_POINTS)))
    return red, yellow


def _mm(value: float) -> float:
    return round(float(value), MM_DECIMALS)
