import struct
from pathlib import Path

import pytest

from stitchprep.quality.pes import pes_slot_colors, read_pes
from stitchprep.quality.stitch_list import (
    COLOR_CHANGE,
    END,
    JUMP,
    STITCH,
    TRIM,
    StitchListError,
    load_inkstitch_csv,
)

INKSTITCH = Path(__file__).parent / "fixtures" / "inkstitch"

TRIM_FLAG = 0x20
JUMP_FLAG = 0x10
COLOR_MARK = bytes((0xFE, 0xB0, 0x02))
END_MARK = bytes((0xFF,))
PEC_AT = 12


def short(value: int) -> bytes:
    assert -64 <= value < 64
    return bytes((value & 0x7F,))


def long(value: int, flag: int = 0) -> bytes:
    assert -2048 <= value < 2048
    return struct.pack(">H", 0x8000 | (flag << 8) | (value & 0x0FFF))


def pes(*moves: bytes, slots: tuple[int, ...] = (20,), size: tuple[int, int] = (100, 50)) -> bytes:
    """A small PES: the 12-byte PES header, then a PEC block holding the moves."""
    pec = (b"LA:" + b"test".ljust(16) + b"\r").ljust(48, b" ")
    pec = (pec + bytes((len(slots) - 1, *slots))).ljust(512, b" ")
    pec += b"\x00\x00" + b"\x00\x00\x00" + b"\x31\xff\xf0"
    pec += struct.pack("<HHHH", *size, 0x1E0, 0x1B0)
    return b"#PES0001" + struct.pack("<I", PEC_AT) + pec + b"".join(moves)


def moves_of(data: bytes):
    return read_pes(data).stitch_list.moves


def test_reads_short_moves_in_mm_with_y_down():
    moves = moves_of(pes(short(5) + short(-3), short(-64) + short(63), END_MARK))

    assert [move.kind for move in moves] == [STITCH, STITCH, END]
    assert (moves[0].x_mm, moves[0].y_mm) == pytest.approx((0.5, -0.3))
    assert (moves[1].x_mm, moves[1].y_mm) == pytest.approx((-5.9, 6.0))


def test_reads_long_moves():
    moves = moves_of(pes(long(300) + long(-1000), long(-2048) + short(1), END_MARK))

    assert (moves[0].x_mm, moves[0].y_mm) == pytest.approx((30.0, -100.0))
    assert (moves[1].x_mm, moves[1].y_mm) == pytest.approx((-174.8, -99.9))


def test_a_jump_flag_on_either_axis_is_a_jump():
    jump_on_x = long(40, JUMP_FLAG) + short(0)
    jump_on_y = short(0) + long(-20, JUMP_FLAG)

    moves = moves_of(pes(jump_on_x, jump_on_y, short(0) + short(0), END_MARK))

    assert [move.kind for move in moves] == [JUMP, JUMP, STITCH, END]


def test_a_trim_flag_cuts_where_the_needle_is_then_moves():
    moves = moves_of(pes(short(10) + short(10), long(50, TRIM_FLAG) + long(0, TRIM_FLAG), END_MARK))

    assert [move.kind for move in moves] == [STITCH, TRIM, JUMP, END]
    assert (moves[1].x_mm, moves[1].y_mm) == pytest.approx((1.0, 1.0))
    assert (moves[2].x_mm, moves[2].y_mm) == pytest.approx((6.0, 1.0))


def test_reads_color_changes_and_their_threads():
    data = pes(short(0) + short(0), COLOR_MARK, short(1) + short(1), END_MARK, slots=(20, 28))

    found = read_pes(data)

    assert [move.kind for move in found.stitch_list.moves] == [STITCH, COLOR_CHANGE, STITCH, END]
    assert found.thread_slots == (20, 28)
    assert found.stitch_list.threads == ("#000000", "#fe370f")


def test_reads_the_name_version_and_size():
    found = read_pes(pes(short(0) + short(0), END_MARK, size=(578, 500)))

    assert found.label == "test"
    assert found.version == "0001"
    assert found.size_mm == (57.8, 50.0)


def test_every_slot_in_the_bundled_chart_has_a_color():
    colors = pes_slot_colors()

    # Slot 64 marks applique fabric, not a thread, and is left out of the chart.
    assert sorted(colors) == list(range(1, 64))


def test_refuses_a_thread_slot_that_is_not_a_pes_color():
    with pytest.raises(StitchListError, match="slot 0"):
        read_pes(pes(short(0) + short(0), END_MARK, slots=(0,)))


def test_reads_what_inkstitch_really_writes():
    plan = load_inkstitch_csv(INKSTITCH / "text.csv")

    found = read_pes((INKSTITCH / "text.pes").read_bytes())

    kinds = [move.kind for move in found.stitch_list.moves]
    assert kinds.count(STITCH) == 1379
    assert kinds.count(COLOR_CHANGE) == 1
    # Every jump after the first one is written as a cut: 38 trims and the color change.
    assert kinds.count(TRIM) == 39
    assert found.stitch_list.threads == plan.threads
    assert found.size_mm == (57.8, 50.0)
    # Positions count from the design's top-left corner.
    assert found.stitch_list.needle_points().min(axis=0) == pytest.approx((0.0, 0.0))


def test_refuses_a_file_that_is_not_a_pes():
    with pytest.raises(StitchListError, match="not a PES"):
        read_pes(b"LA:test".ljust(600, b" "))


def test_refuses_a_pec_block_past_the_end_of_the_file():
    data = bytearray(pes(short(0) + short(0), END_MARK))
    data[8:12] = struct.pack("<I", len(data))

    with pytest.raises(StitchListError, match="past the end"):
        read_pes(bytes(data))


def test_refuses_a_pec_block_that_is_not_where_it_says():
    data = bytearray(pes(short(0) + short(0), END_MARK))
    data[8:12] = struct.pack("<I", PEC_AT + 1)

    with pytest.raises(StitchListError, match='no "LA:"'):
        read_pes(bytes(data))


def test_refuses_a_file_cut_off_before_its_end_mark():
    data = (INKSTITCH / "text.pes").read_bytes()
    pec = struct.unpack_from("<I", data, 8)[0]

    with pytest.raises(StitchListError, match="cut off"):
        read_pes(data[: pec + 1000])


def test_refuses_a_flag_it_does_not_know():
    with pytest.raises(StitchListError, match="flag we don't read"):
        read_pes(pes(bytes((0xC0, 0x05)) + short(0), END_MARK))
