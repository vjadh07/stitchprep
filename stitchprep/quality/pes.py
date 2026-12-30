"""Read a Brother PES file back into a stitch list, from its PEC block: the part a
Brother machine sews from.

The layout, checked byte by byte against Ink/Stitch's own CSV of the same designs:

- The file starts with "#PES" and a 4-digit version. Bytes 8 to 11 hold where the PEC
  block starts, as a little-endian number.
- The PEC block starts with "LA:" and the design's name. 48 bytes in is the number of
  colors less one, then one byte per color: its slot in the 64 PES thread colors.
- 512 bytes in, 16 bytes about the design (its width and height in tenths of a mm at 8
  and 10), then the moves.
- Each move is x then y, in tenths of a mm, with y counted down the design. A value is one
  byte (seven bits, 0x40 and up are negative) or, when the first byte's top bit is set,
  two bytes holding twelve bits. In the long form, 0x20 in the first byte means trim and
  0x10 means jump.
- FE B0 and one more byte is a color change. FF ends the moves.
- Positions count from the design's top-left corner: the first move is a jump from there
  to where the design's own origin is.

The bit meanings and offsets agree with pyembroidery's PecReader.py and PecWriter.py
(https://github.com/EmbroidePy/pyembroidery), the library Ink/Stitch writes PES with.
No code is taken from it. pyembroidery writes every jump after the first with the trim
bit, so in a PES every jump is a cut.

The PES part before the PEC block holds the same stitches again for Brother's software.
It isn't read here: the machine sews the PEC block.
"""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass
from functools import cache

from stitchprep.core.colors import to_hex
from stitchprep.core.threads import load_chart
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

MAGIC = b"#PES"
PEC_OFFSET_AT = 8
PEC_LABEL = b"LA:"
COLOR_COUNT_AT = 48
SIZE_AT = 512 + 8
MOVES_AT = 512 + 16
UNITS_PER_MM = 10.0

LONG_FORM = 0x80
TRIM_FLAG = 0x20
JUMP_FLAG = 0x10
# The other bit in a long form's first byte. Nothing we know of sets it on a move.
UNKNOWN_FLAG = 0x40
LONG_HIGH_BITS = 0x0F
LONG_SIGN = 0x800
LONG_RANGE = 0x1000
SHORT_SIGN = 0x40
SHORT_RANGE = 0x80
COLOR_CHANGE_MARK = (0xFE, 0xB0)
END_MARK = 0xFF

_SLOT_NAME = re.compile(r"\(PES (\d+)\)$")


@dataclass(frozen=True)
class PesFile:
    # The moves, and as threads the hex color of each color's PES slot.
    stitch_list: StitchList
    version: str
    label: str
    # Each color's slot in the 64 PES thread colors, in sewing order.
    thread_slots: tuple[int, ...]
    # The width and height the PEC block says the design is.
    size_mm: tuple[float, float]


def read_pes(data: bytes) -> PesFile:
    """Read a PES file's PEC block: the moves, the thread slots and the stated size."""
    if not data.startswith(MAGIC) or len(data) < PEC_OFFSET_AT + 4:
        raise StitchListError('The file is not a PES: it does not start with "#PES".')
    version = data[len(MAGIC) : PEC_OFFSET_AT].decode("latin-1")
    pec = struct.unpack_from("<I", data, PEC_OFFSET_AT)[0]
    if pec + MOVES_AT > len(data):
        raise StitchListError("The PES says its PEC block starts past the end of the file.")
    if data[pec : pec + len(PEC_LABEL)] != PEC_LABEL:
        raise StitchListError('The PES has no PEC block where it says: no "LA:" there.')
    label = data[pec + len(PEC_LABEL) : pec + 19].decode("latin-1").rstrip()
    slots = _thread_slots(data, pec)
    width, height = struct.unpack_from("<HH", data, pec + SIZE_AT)
    moves = _read_moves(data, pec + MOVES_AT)
    stitch_list = StitchList(moves=tuple(moves), threads=tuple(_slot_color(s) for s in slots))
    return PesFile(
        stitch_list=stitch_list,
        version=version,
        label=label,
        thread_slots=slots,
        size_mm=(width / UNITS_PER_MM, height / UNITS_PER_MM),
    )


def _thread_slots(data: bytes, pec: int) -> tuple[int, ...]:
    count = data[pec + COLOR_COUNT_AT] + 1
    start = pec + COLOR_COUNT_AT + 1
    return tuple(data[start : start + count])


@cache
def pes_slot_colors() -> dict[int, str]:
    """The hex color of each PES thread slot, from the bundled Brother PES chart."""
    colors: dict[int, str] = {}
    for thread in load_chart().threads:
        match = _SLOT_NAME.search(thread.name)
        if match:
            colors[int(match.group(1))] = to_hex(thread.color)
    return colors


def _slot_color(slot: int) -> str:
    color = pes_slot_colors().get(slot)
    if color is None:
        raise StitchListError(f"The PES uses thread slot {slot}, which is not a PES thread color.")
    return color


def _read_moves(data: bytes, at: int) -> list[Move]:
    moves: list[Move] = []
    x = y = 0
    while True:
        if at >= len(data):
            raise StitchListError("The PES moves have no end mark. The file may be cut off.")
        if data[at] == END_MARK:
            moves.append(_move(END, x, y))
            return moves
        pair = tuple(data[at : at + 2])
        if pair == COLOR_CHANGE_MARK:
            if at + 2 >= len(data):
                raise StitchListError("The PES ends inside a color change. It may be cut off.")
            moves.append(_move(COLOR_CHANGE, x, y))
            at += 3
            continue
        dx, x_flags, at = _value(data, at, len(moves))
        dy, y_flags, at = _value(data, at, len(moves))
        x, y = x + dx, y + dy
        flags = x_flags | y_flags
        if flags & TRIM_FLAG:
            # The thread is cut where the needle is, then the frame moves.
            moves.append(_move(TRIM, x - dx, y - dy))
            moves.append(_move(JUMP, x, y))
        elif flags & JUMP_FLAG:
            moves.append(_move(JUMP, x, y))
        else:
            moves.append(_move(STITCH, x, y))


def _value(data: bytes, at: int, index: int) -> tuple[int, int, int]:
    """One x or y step: (tenths of a mm, flags, where the next value starts)."""
    if at >= len(data):
        raise StitchListError("The PES ends in the middle of a move. It may be cut off.")
    first = data[at]
    if not first & LONG_FORM:
        return (first - SHORT_RANGE if first & SHORT_SIGN else first), 0, at + 1
    if first & UNKNOWN_FLAG:
        raise StitchListError(f"Move {index} in the PES has a flag we don't read ({first:#04x}).")
    if at + 1 >= len(data):
        raise StitchListError("The PES ends in the middle of a move. It may be cut off.")
    value = ((first & LONG_HIGH_BITS) << 8) | data[at + 1]
    if value & LONG_SIGN:
        value -= LONG_RANGE
    return value, first & (TRIM_FLAG | JUMP_FLAG), at + 2


def _move(kind: str, x: int, y: int) -> Move:
    return Move(kind, x / UNITS_PER_MM, y / UNITS_PER_MM)
