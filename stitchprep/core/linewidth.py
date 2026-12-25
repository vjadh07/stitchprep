"""How wide the lines in the art are, measured along the middle of every shape.

For each thread color, the medial axis (the middle line of every shape) is found with
the distance from each of its points to the nearest edge. The line's width at a point
is twice that distance less half a pixel. On the pixel grid that is half a pixel over
for lines an odd number of pixels wide and half a pixel under for even ones, so it is
never more than half a pixel out and does not lean either way.

Sharp corners taper to a point, so the middle line near a corner is thin too. A thin
run only counts as a line when it is at least RUN_FACTOR times longer than it is wide
and at least MIN_RUN_PX long. A corner narrows over a short run (at most 13 px on the
fixtures, at a limit of 8 px), while a real line runs on. Only spikes sharper than about
19 degrees pass, and those look like lines anyway. Solid shapes like a square or a dot
are never long enough for their width, so they have no line.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.ndimage import find_objects, label, maximum
from skimage.morphology import medial_axis

# A run of thin points is a line when it is this many times longer than it is wide...
RUN_FACTOR = 3.0

# ...and at least this many pixels long. Pixel steps at sharp corners make runs of up
# to 7 px at small widths on the fixtures.
MIN_RUN_PX = 10

# Taken off twice the distance to the edge, which counts from pixel centers.
EDGE_PX = 0.5

EIGHT_NEIGHBORS = np.ones((3, 3), dtype=bool)


@dataclass(frozen=True)
class Middle:
    """One thread color's middle lines, cropped to where that color is. Read-only."""

    on: np.ndarray  # (height, width) bool: points on the middle line
    widths: np.ndarray  # (height, width) float: line width in pixels there, 0 elsewhere


def middles(labels: np.ndarray, colors: int) -> tuple[Middle, ...]:
    """The middle lines of every color in a label image (-1 where nothing is stitched)."""
    boxes = find_objects(labels.astype(np.int32) + 1, max_label=colors) if colors else []
    found = []
    for color, box in enumerate(boxes):
        if box is None:
            continue
        # One pixel of padding, so a shape cut off by the edge of the art ends there.
        mask = np.pad(labels[box] == color, 1)
        on, distance = medial_axis(mask, return_distance=True)
        widths = np.where(on, 2 * distance - EDGE_PX, 0.0)
        on.flags.writeable = False
        widths.flags.writeable = False
        found.append(Middle(on=on, widths=widths))
    return tuple(found)


def narrowest_line(found: tuple[Middle, ...]) -> float | None:
    """Width in pixels of the narrowest line, or None if no shape is long enough for
    its width to be a line."""
    widths = [width for middle in found if (width := _narrowest(middle)) is not None]
    return min(widths) if widths else None


def thin_share(found: tuple[Middle, ...], limit_px: float) -> float:
    """Share of the middle lines, by length, on lines narrower than limit_px."""
    total = sum(int(middle.on.sum()) for middle in found)
    if total == 0:
        return 0.0
    thin = sum(_points_on_lines(middle, middle.on & (middle.widths < limit_px)) for middle in found)
    return thin / total


def _is_line(length: float, width: float) -> bool:
    return length >= max(RUN_FACTOR * width, MIN_RUN_PX)


def _points_on_lines(middle: Middle, points: np.ndarray) -> int:
    runs, count = label(points, structure=EIGHT_NEIGHBORS)
    if count == 0:
        return 0
    lengths = np.bincount(runs.ravel(), minlength=count + 1)[1:]
    widest = np.asarray(maximum(middle.widths, runs, np.arange(1, count + 1)))
    lines = lengths >= np.maximum(RUN_FACTOR * widest, MIN_RUN_PX)
    return int(lengths[lines].sum())


def _narrowest(middle: Middle) -> float | None:
    """Add the middle-line points narrowest first, joining touching ones into runs, and
    stop at the first width where some run is long enough to be a line."""
    rows, cols = np.nonzero(middle.on)
    values = middle.widths[rows, cols]
    order = np.argsort(values, kind="stable")
    slot = np.full(middle.on.shape, -1, dtype=np.int64)
    runs = _Runs(len(order))
    start = 0
    while start < len(order):
        width = float(values[order[start]])
        end = start
        while end < len(order) and values[order[end]] == width:
            point = int(order[end])
            row, col = rows[point], cols[point]
            slot[row, col] = point
            for neighbor in slot[row - 1 : row + 2, col - 1 : col + 2].ravel():
                if neighbor >= 0:
                    runs.join(point, int(neighbor))
            end += 1
        if _is_line(runs.longest, width):
            return width
        start = end
    return None


class _Runs:
    """Which points form one run (union-find), and how long the longest run is."""

    def __init__(self, count: int) -> None:
        self._parent = list(range(count))
        self._size = [1] * count
        self.longest = 1 if count else 0

    def join(self, a: int, b: int) -> None:
        root_a, root_b = self._root(a), self._root(b)
        if root_a == root_b:
            return
        if self._size[root_a] < self._size[root_b]:
            root_a, root_b = root_b, root_a
        self._parent[root_b] = root_a
        self._size[root_a] += self._size[root_b]
        self.longest = max(self.longest, self._size[root_a])

    def _root(self, point: int) -> int:
        while self._parent[point] != point:
            self._parent[point] = self._parent[self._parent[point]]
            point = self._parent[point]
        return point
