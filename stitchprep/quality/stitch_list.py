"""A design's stitch list: every needle and frame move in order, in mm.

The scores only ever see this list, never the file it came from. Ink/Stitch's CSV export
is read here, and the DST and PES files can be read back into the same list, so all three
are scored the same way.

Ink/Stitch writes the CSV with pyembroidery's CSV format: rows marked "$" are threads,
rows marked "*" are moves (index, type, x, y), and ">" rows are totals. Positions are in
tenths of a mm.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

import numpy as np

STITCH = "stitch"
JUMP = "jump"
TRIM = "trim"
COLOR_CHANGE = "color_change"
STOP = "stop"
END = "end"
KINDS = frozenset({STITCH, JUMP, TRIM, COLOR_CHANGE, STOP, END})

# The CSV's names for the moves we know. Any other name is refused, so a move we don't
# understand is never scored as if it were a stitch.
CSV_KINDS = {
    "STITCH": STITCH,
    "JUMP": JUMP,
    "TRIM": TRIM,
    "COLOR_CHANGE": COLOR_CHANGE,
    "STOP": STOP,
    "END": END,
}

CSV_UNITS_PER_MM = 10.0
MOVE_MARK = "*"
THREAD_MARK = "$"
TOTAL_MARK = ">"
MOVE_COUNT_NAME = "STITCH_COUNT:"


class StitchListError(ValueError):
    """The stitch list can't be read or makes no sense."""


@dataclass(frozen=True)
class Move:
    kind: str
    x_mm: float
    y_mm: float


@dataclass(frozen=True)
class StitchList:
    moves: tuple[Move, ...]
    # Thread colors as hex, in the order the file lists them.
    threads: tuple[str, ...]

    def __post_init__(self) -> None:
        for index, move in enumerate(self.moves):
            if move.kind not in KINDS:
                raise StitchListError(f"Move {index} is a {move.kind!r}, not a known kind of move.")
        if not any(move.kind == STITCH for move in self.moves):
            raise StitchListError("The stitch list has no stitches.")

    def needle_points(self) -> np.ndarray:
        """Where the needle goes into the fabric, as an (n, 2) array in mm."""
        return np.array([(m.x_mm, m.y_mm) for m in self.moves if m.kind == STITCH], dtype=float)


def read_inkstitch_csv(text: str) -> StitchList:
    """The stitch list in an Ink/Stitch CSV export."""
    moves: list[Move] = []
    threads: list[str] = []
    said_count: int | None = None
    for row in csv.reader(text.splitlines()):
        if not row:
            continue
        mark = row[0]
        if mark == MOVE_MARK:
            moves.append(_csv_move(row, len(moves)))
        elif mark == THREAD_MARK and len(row) > 2:
            threads.append(row[2].lower())
        elif mark == TOTAL_MARK and len(row) > 2 and row[1] == MOVE_COUNT_NAME:
            said_count = _csv_number(row[2], "the move count")
    if said_count is not None and int(said_count) != len(moves):
        raise StitchListError(
            f"The CSV says {int(said_count)} moves but has {len(moves)}. It may be cut off."
        )
    return StitchList(moves=tuple(moves), threads=tuple(threads))


def load_inkstitch_csv(path: Path) -> StitchList:
    return read_inkstitch_csv(Path(path).read_text(encoding="utf-8"))


def _csv_move(row: list[str], index: int) -> Move:
    if len(row) < 5:
        raise StitchListError(f"Move {index} in the CSV is missing its position.")
    # A color change carries its thread and needle after the name ("COLOR_CHANGE t1 n2").
    name = row[2].split()[0] if row[2].split() else ""
    kind = CSV_KINDS.get(name)
    if kind is None:
        raise StitchListError(f"Unknown stitch type {name!r} at move {index} in the CSV.")
    where = f"move {index}"
    x = _csv_number(row[3], where) / CSV_UNITS_PER_MM
    y = _csv_number(row[4], where) / CSV_UNITS_PER_MM
    return Move(kind, x, y)


def _csv_number(value: str, where: str) -> float:
    try:
        number = float(value)
    except ValueError as error:
        raise StitchListError(f"{value!r} at {where} in the CSV is not a number.") from error
    if not np.isfinite(number):
        raise StitchListError(f"{value!r} at {where} in the CSV is not a finite number.")
    return number
