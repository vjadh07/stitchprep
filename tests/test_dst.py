from pathlib import Path

import pytest

from stitchprep.quality.dst import HEADER_BYTES, read_dst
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

# The KDE Liberty notes' bit table: (axis, tenths) -> (record byte, bit).
BITS = {
    ("y", 1): (0, 0x80), ("y", -1): (0, 0x40), ("y", 9): (0, 0x20), ("y", -9): (0, 0x10),
    ("x", -9): (0, 0x08), ("x", 9): (0, 0x04), ("x", -1): (0, 0x02), ("x", 1): (0, 0x01),
    ("y", 3): (1, 0x80), ("y", -3): (1, 0x40), ("y", 27): (1, 0x20), ("y", -27): (1, 0x10),
    ("x", -27): (1, 0x08), ("x", 27): (1, 0x04), ("x", -3): (1, 0x02), ("x", 3): (1, 0x01),
    ("y", 81): (2, 0x20), ("y", -81): (2, 0x10), ("x", -81): (2, 0x08), ("x", 81): (2, 0x04),
}
POWERS = (1, 3, 9, 27, 81)
STITCH_FLAGS = 0x03
JUMP_FLAGS = 0x83
COLOR_FLAGS = 0xC3
END_RECORD = bytes((0x00, 0x00, 0xF3))


def ternary(value: int) -> list[int]:
    """Balanced ternary digits (-1, 0 or 1) for 1, 3, 9, 27 and 81."""
    digits = []
    for _ in POWERS:
        digit = value % 3
        digit = -1 if digit == 2 else digit
        digits.append(digit)
        value = (value - digit) // 3
    assert value == 0, "a DST move goes at most 121 tenths each way"
    return digits


def record(dx: int, dy: int, flags: int = STITCH_FLAGS) -> bytes:
    """One DST record moving (dx, dy) tenths of a mm, y up as the file counts it."""
    out = [0, 0, flags]
    for axis, value in (("x", dx), ("y", dy)):
        for power, digit in zip(POWERS, ternary(value)):
            if digit:
                byte, bit = BITS[(axis, digit * power)]
                out[byte] |= bit
    return bytes(out)


def header(**fields: str) -> bytes:
    values = {"LA": "test            ", "ST": "      1", "CO": "  0"} | fields
    text = "".join(f"{name}:{value}\r" for name, value in values.items())
    return (text.encode("latin-1") + b"\x1a").ljust(HEADER_BYTES, b" ")


def dst(*records: bytes, head: bytes | None = None) -> bytes:
    return (head or header()) + b"".join(records) + END_RECORD


def test_reads_every_move_in_mm_with_y_turned_over():
    data = dst(record(10, 20, JUMP_FLAGS), record(0, 0), record(-5, 7))

    moves = read_dst(data).stitch_list.moves

    assert [move.kind for move in moves] == [JUMP, STITCH, STITCH, END]
    assert (moves[1].x_mm, moves[1].y_mm) == (1.0, -2.0)
    assert (moves[2].x_mm, moves[2].y_mm) == pytest.approx((0.5, -2.7))
    assert (moves[3].x_mm, moves[3].y_mm) == pytest.approx((0.5, -2.7))


@pytest.mark.parametrize(("axis", "tenths"), sorted(BITS))
def test_every_bit_moves_its_own_axis_by_its_own_amount(axis, tenths):
    byte, bit = BITS[(axis, tenths)]
    raw = [0, 0, STITCH_FLAGS]
    raw[byte] |= bit

    move = read_dst(dst(bytes(raw))).stitch_list.moves[0]

    expected = (tenths / 10, 0.0) if axis == "x" else (0.0, -tenths / 10)
    assert (move.x_mm, move.y_mm) == pytest.approx(expected)


def test_one_move_goes_up_to_121_tenths_each_way():
    moves = read_dst(dst(record(121, -121), record(-121, 121))).stitch_list.moves

    assert (moves[0].x_mm, moves[0].y_mm) == pytest.approx((12.1, 12.1))
    assert (moves[1].x_mm, moves[1].y_mm) == pytest.approx((0.0, 0.0))


def test_reads_color_changes():
    data = dst(record(0, 0), record(0, 0, COLOR_FLAGS), record(3, 0))

    kinds = [move.kind for move in read_dst(data).stitch_list.moves]

    assert kinds == [STITCH, COLOR_CHANGE, STITCH, END]


def test_three_jumps_straight_after_a_stitch_are_a_trim_where_the_stitch_is():
    # The way Ink/Stitch writes a trim: three small jumps back to the same point.
    data = dst(
        record(5, 5),
        record(2, -2, JUMP_FLAGS),
        record(-4, 4, JUMP_FLAGS),
        record(2, -2, JUMP_FLAGS),
        record(40, 0, JUMP_FLAGS),
        record(0, 0),
    )

    moves = read_dst(data).stitch_list.moves

    assert [move.kind for move in moves] == [STITCH, TRIM, JUMP, JUMP, JUMP, JUMP, STITCH, END]
    assert (moves[1].x_mm, moves[1].y_mm) == (0.5, -0.5)
    assert (moves[-2].x_mm, moves[-2].y_mm) == pytest.approx((4.5, -0.5))


def test_fewer_jumps_than_a_trim_needs_leave_the_thread_uncut():
    data = dst(record(0, 0), record(100, 0, JUMP_FLAGS), record(100, 0, JUMP_FLAGS), record(0, 0))

    kinds = [move.kind for move in read_dst(data).stitch_list.moves]

    assert TRIM not in kinds


def test_the_jumps_that_make_a_trim_are_a_machine_setting():
    data = dst(record(0, 0), record(100, 0, JUMP_FLAGS), record(100, 0, JUMP_FLAGS), record(0, 0))

    kinds = [move.kind for move in read_dst(data, jumps_for_trim=2).stitch_list.moves]

    assert kinds.count(TRIM) == 1
    with pytest.raises(ValueError):
        read_dst(data, jumps_for_trim=0)


def test_jumps_before_any_stitch_or_after_a_color_change_are_not_a_trim():
    jumps = [record(50, 0, JUMP_FLAGS)] * 4
    data = dst(*jumps, record(0, 0), record(0, 0, COLOR_FLAGS), *jumps, record(0, 0))

    kinds = [move.kind for move in read_dst(data).stitch_list.moves]

    assert TRIM not in kinds


def test_reads_the_header():
    head = header(
        LA="logo            ",
        CO="  3",
        **{"+X": "  405", "-X": "  401", "+Y": "  390", "-Y": "  380"},
        AX="+  137",
        AY="-  102",
    )

    found = read_dst(dst(record(0, 0), head=head)).header

    assert found.label == "logo"
    assert found.color_changes == 3
    assert found.extents_mm == (40.5, 40.1, 39.0, 38.0)
    assert found.end_mm == (13.7, -10.2)


def test_a_header_field_missing_or_unreadable_reads_as_unknown():
    head = header(CO="lots")

    found = read_dst(dst(record(0, 0), head=head)).header

    assert found.color_changes is None
    assert found.extents_mm is None
    assert found.end_mm is None


def test_reads_what_inkstitch_really_writes():
    plan = load_inkstitch_csv(INKSTITCH / "text.csv")

    found = read_dst((INKSTITCH / "text.dst").read_bytes())

    kinds = [move.kind for move in found.stitch_list.moves]
    assert kinds.count(STITCH) == 1379
    assert kinds.count(TRIM) == 38
    assert kinds.count(COLOR_CHANGE) == 1
    assert found.header.label == "text"
    assert found.header.color_changes == 1
    assert found.stitch_list.needle_points() == pytest.approx(plan.needle_points(), abs=0.05)


def test_refuses_a_file_too_short_for_its_header():
    with pytest.raises(StitchListError, match="too short"):
        read_dst(b"LA:test\r")


def test_refuses_a_file_that_is_not_a_dst():
    with pytest.raises(StitchListError, match="not a DST"):
        read_dst(b"#PES0001".ljust(HEADER_BYTES + 3, b"\x00"))


def test_refuses_a_file_cut_off_before_its_end_record():
    data = (INKSTITCH / "text.dst").read_bytes()

    with pytest.raises(StitchListError, match="cut off"):
        read_dst(data[: len(data) - 30])


def test_refuses_a_record_without_its_sync_bits():
    with pytest.raises(StitchListError, match="Record 1"):
        read_dst(dst(record(0, 0), bytes((0x01, 0x00, 0x00))))


def test_refuses_a_stop_without_a_jump():
    with pytest.raises(StitchListError, match="stop without a jump"):
        read_dst(dst(record(0, 0), record(0, 0, 0x43)))
