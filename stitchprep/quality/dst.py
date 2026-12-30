"""Read a Tajima DST file back into a stitch list, the way a machine reads it.

The format, from the KDE Liberty notes on Tajima ternary
(https://community.kde.org/Projects/Liberty/File_Formats/Tajima_Ternary):

- A 512-byte text header of fields like "ST:" and "CO:", each ended by a carriage
  return, then Ctrl-Z and padding.
- Then one 3-byte record per move. Each bit adds or takes away 1, 3, 9, 27 or 81 tenths
  of a mm on x or y, so one move goes at most 121 tenths (12.1 mm) each way. The third
  byte also says jump or color change, and its two lowest bits are always set.
- The pattern ends with the record 00 00 F3.

DST counts y up the design and the stitch list counts it down (as Ink/Stitch's CSV and
SVG do), so y is turned over here. Checked against Ink/Stitch's own CSV of the same
designs.

DST has no trim command. A machine cuts the thread when it meets a run of jumps, and how
many jumps make a cut is a setting on the machine. Ink/Stitch writes a trim as three
small jumps that come back to the same point, so by default a run of three or more jumps
straight after a stitch is read as a trim.
"""

from __future__ import annotations

from dataclasses import dataclass

from stitchprep.quality.stitch_list import (
    COLOR_CHANGE,
    END,
    JUMP,
    STITCH,
    TRIM,
    Move,
    StitchList,
    StitchListError,
)

HEADER_BYTES = 512
RECORD_BYTES = 3
UNITS_PER_MM = 10.0
END_RECORD = bytes((0x00, 0x00, 0xF3))
JUMPS_FOR_TRIM = 3

# Each record byte's bits, highest first: (bit, axis, tenths of a mm).
_BYTE_STEPS = (
    (
        (0x80, "y", 1), (0x40, "y", -1), (0x20, "y", 9), (0x10, "y", -9),
        (0x08, "x", -9), (0x04, "x", 9), (0x02, "x", -1), (0x01, "x", 1),
    ),
    (
        (0x80, "y", 3), (0x40, "y", -3), (0x20, "y", 27), (0x10, "y", -27),
        (0x08, "x", -27), (0x04, "x", 27), (0x02, "x", -3), (0x01, "x", 3),
    ),
    ((0x20, "y", 81), (0x10, "y", -81), (0x08, "x", -81), (0x04, "x", 81)),
)
SYNC_BITS = 0x03
JUMP_BIT = 0x80
STOP_BIT = 0x40

HEADER_FIELD_END = b"\r"
HEADER_END = 0x1A


@dataclass(frozen=True)
class DstHeader:
    """What the header says. Any field may be missing (None): the notes say the header is
    seldom accurate, so it is checked against the moves, never trusted over them."""

    label: str
    color_changes: int | None
    # Furthest the design goes each way, in mm, as the header writes them: +x, -x, +y, -y.
    # The -x and -y values are distances, so they are written without a minus sign.
    extents_mm: tuple[float, float, float, float] | None
    # Where the needle ends, in the file's own axes (y up).
    end_mm: tuple[float, float] | None


@dataclass(frozen=True)
class DstFile:
    stitch_list: StitchList
    header: DstHeader


def read_dst(data: bytes, jumps_for_trim: int = JUMPS_FOR_TRIM) -> DstFile:
    """Read a DST file's moves and header."""
    if jumps_for_trim < 1:
        raise ValueError("A trim needs at least one jump.")
    if len(data) < HEADER_BYTES:
        raise StitchListError("The file is too short to be a DST: its header is cut off.")
    if not data.startswith(b"LA:"):
        raise StitchListError('The file is not a DST: its header does not start with "LA:".')
    header = _read_header(data[:HEADER_BYTES])
    moves = _read_records(data[HEADER_BYTES:])
    stitch_list = StitchList(moves=tuple(_mark_trims(moves, jumps_for_trim)), threads=())
    return DstFile(stitch_list=stitch_list, header=header)


def _read_records(records: bytes) -> list[Move]:
    moves: list[Move] = []
    x = y = 0
    for start in range(0, len(records) - RECORD_BYTES + 1, RECORD_BYTES):
        record = records[start : start + RECORD_BYTES]
        index = start // RECORD_BYTES
        if record == END_RECORD:
            moves.append(_move(END, x, y))
            return moves
        flags = record[2]
        if flags & SYNC_BITS != SYNC_BITS:
            raise StitchListError(f"Record {index} is not a DST move: its sync bits are not set.")
        dx, dy = _steps(record)
        x, y = x + dx, y + dy
        moves.append(_move(_kind(flags, index), x, y))
    raise StitchListError("The DST has no end record. It may be cut off.")


def _steps(record: bytes) -> tuple[int, int]:
    step = {"x": 0, "y": 0}
    for byte, bits in zip(record, _BYTE_STEPS):
        for bit, axis, tenths in bits:
            if byte & bit:
                step[axis] += tenths
    return step["x"], step["y"]


def _kind(flags: int, index: int) -> str:
    jump, stop = bool(flags & JUMP_BIT), bool(flags & STOP_BIT)
    if jump and stop:
        return COLOR_CHANGE
    if stop:
        # Some writers use a stop with no jump for sequins. It is not a stitch, and we
        # never score a move we don't understand as one.
        raise StitchListError(f"Record {index} is a stop without a jump, which we don't read.")
    return JUMP if jump else STITCH


def _move(kind: str, x: int, y: int) -> Move:
    return Move(kind, x / UNITS_PER_MM, -y / UNITS_PER_MM)


def _mark_trims(moves: list[Move], jumps_for_trim: int) -> list[Move]:
    """Put a trim before every run of enough jumps straight after a stitch, where the
    thread is cut. The jumps themselves stay."""
    marked: list[Move] = []
    index = 0
    while index < len(moves):
        move = moves[index]
        if move.kind != JUMP:
            marked.append(move)
            index += 1
            continue
        run_end = index
        while run_end < len(moves) and moves[run_end].kind == JUMP:
            run_end += 1
        after_stitch = bool(marked) and marked[-1].kind == STITCH
        if after_stitch and run_end - index >= jumps_for_trim:
            last = marked[-1]
            marked.append(Move(TRIM, last.x_mm, last.y_mm))
        marked.extend(moves[index:run_end])
        index = run_end
    return marked


def _read_header(header: bytes) -> DstHeader:
    text = header.split(bytes((HEADER_END,)), 1)[0]
    fields: dict[str, str] = {}
    for field in text.split(HEADER_FIELD_END):
        name, colon, value = field.decode("latin-1").partition(":")
        if colon:
            fields[name.strip()] = value
    extents = [_tenths(fields.get(name)) for name in ("+X", "-X", "+Y", "-Y")]
    end = [_tenths(fields.get(name)) for name in ("AX", "AY")]
    color_changes = _whole(fields.get("CO"))
    return DstHeader(
        label=fields.get("LA", "").rstrip(" \x00"),
        color_changes=color_changes,
        extents_mm=None if None in extents else tuple(extents),  # type: ignore[arg-type]
        end_mm=None if None in end else tuple(end),  # type: ignore[arg-type]
    )


def _whole(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value.replace(" ", ""))
    except ValueError:
        return None


def _tenths(value: str | None) -> float | None:
    number = _whole(value)
    return None if number is None else number / UNITS_PER_MM
