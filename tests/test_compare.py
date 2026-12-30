from pathlib import Path

import pytest

from stitchprep.quality.compare import (
    DST,
    PES,
    check_dst,
    check_pes,
    compare,
    dst_header_problems,
    needle_points,
    pes_header_problems,
    thread_problems,
)
from stitchprep.quality.dst import DstFile, DstHeader
from stitchprep.quality.pes import PesFile
from stitchprep.quality.stitch_list import (
    COLOR_CHANGE,
    END,
    JUMP,
    STITCH,
    TRIM,
    Move,
    StitchList,
    load_inkstitch_csv,
)

INKSTITCH = Path(__file__).parent / "fixtures" / "inkstitch"


def stitches(*points: tuple[float, float]) -> list[Move]:
    return [Move(STITCH, x, y) for x, y in points]


def plan(*moves: Move, threads: tuple[str, ...] = ("#000000",)) -> StitchList:
    return StitchList(moves=tuple(moves), threads=threads)


# Two runs of stitches with a trim between them, then a color change.
PLAN = plan(
    Move(JUMP, 0.0, 0.0),
    *stitches((0.0, 0.0), (2.03, 0.0), (4.06, 1.01)),
    Move(TRIM, 4.06, 1.01),
    Move(JUMP, 20.0, 5.0),
    *stitches((20.0, 5.0), (22.0, 5.0)),
    Move(COLOR_CHANGE, 22.0, 5.0),
    Move(JUMP, 30.0, 0.0),
    *stitches((30.0, 0.0), (32.0, 0.0)),
    Move(END, 32.0, 0.0),
    threads=("#000000", "#fe370f"),
)


def rounded(stitch_list: StitchList) -> StitchList:
    """The plan as a file stores it: every position in whole tenths of a mm."""
    moves = tuple(Move(m.kind, round(m.x_mm, 1), round(m.y_mm, 1)) for m in stitch_list.moves)
    return StitchList(moves=moves, threads=stitch_list.threads)


def changed(stitch_list: StitchList, index: int, *replacement: Move) -> StitchList:
    moves = stitch_list.moves[:index] + replacement + stitch_list.moves[index + 1 :]
    return StitchList(moves=moves, threads=stitch_list.threads)


def test_a_file_rounded_to_tenths_sews_the_plan():
    check = compare(PLAN, rounded(PLAN), DST)

    assert check.sews_the_plan
    assert check.problems == ()
    assert check.planned_stitches == check.file_stitches == 7
    assert check.planned_cuts == check.file_cuts == 2
    assert check.planned_color_changes == check.file_color_changes == 1
    assert 0 < check.largest_offset_mm <= 0.07


def test_a_needle_point_in_the_wrong_place_is_named_and_the_walk_stops():
    moved = changed(rounded(PLAN), 2, Move(STITCH, 2.3, 0.0))

    check = compare(PLAN, moved, DST)

    assert not check.sews_the_plan
    assert len(check.problems) == 1
    assert "Needle point 2 is at (2.3, 0.0) mm in the DST" in check.problems[0]


def test_a_long_stitch_broken_on_its_own_line_is_counted_not_called_wrong():
    long_stitch = plan(Move(JUMP, 0, 0), *stitches((0, 0), (20, 10), (22, 10)), Move(END, 22, 10))
    broken = plan(
        Move(JUMP, 0, 0), *stitches((0, 0), (10, 5), (20, 10), (22, 10)), Move(END, 22, 10)
    )

    check = compare(long_stitch, broken, DST)

    assert check.sews_the_plan
    assert check.split_stitches == 1
    assert check.file_stitches == 4


def test_a_piece_off_the_stitch_line_is_not_a_split():
    long_stitch = plan(*stitches((0, 0), (20, 10)), Move(END, 20, 10))
    bent = plan(*stitches((0, 0), (10, 7), (20, 10)), Move(END, 20, 10))

    check = compare(long_stitch, bent, DST)

    assert not check.sews_the_plan
    assert check.split_stitches == 0


def test_a_stitch_where_the_plan_jumps_is_not_a_split():
    jumped = plan(*stitches((0, 0)), Move(JUMP, 20, 0), *stitches((20, 0)), Move(END, 20, 0))
    sewn_across = plan(*stitches((0, 0), (10, 0), (20, 0)), Move(END, 20, 0))

    check = compare(jumped, sewn_across, DST)

    assert check.split_stitches == 0
    assert "Needle point 2 is at (10.0, 0.0) mm" in check.problems[0]


def test_a_missing_cut_is_named():
    uncut = changed(rounded(PLAN), 4)

    check = compare(PLAN, uncut, PES)

    assert check.problems == (
        "Needle point 4 has a cut before it in the plan that the PES leaves out.",
    )


def test_an_added_cut_is_named():
    check = compare(changed(PLAN, 4), rounded(PLAN), DST)

    assert check.problems == (
        "Needle point 4 has a cut before it in the DST that the plan doesn't.",
    )


def test_a_color_change_in_another_place_is_named():
    no_change = changed(PLAN, 8, Move(TRIM, 22.0, 5.0))

    check = compare(no_change, rounded(PLAN), DST)

    assert check.problems == ("Needle point 6 starts a new color in one and not the other.",)


def test_several_needle_points_read_in_the_plural():
    runs = [stitches((x, 0)) + [Move(JUMP, x + 10, 0)] for x in range(0, 50, 10)]
    planned = plan(*[move for run in runs for move in run][:-1], Move(END, 40, 0))
    cut_runs = [
        stitches((x, 0)) + [Move(TRIM, x, 0), Move(JUMP, x + 10, 0)] for x in range(0, 50, 10)
    ]
    cut = plan(*[move for run in cut_runs for move in run][:-2], Move(END, 40, 0))

    check = compare(planned, cut, DST)

    assert check.problems == (
        "Needle points 2, 3, 4 and 1 more have a cut before them in the DST that the plan doesn't.",
    )


def test_a_planned_stitch_that_became_a_jump_is_named():
    jumped = changed(rounded(PLAN), 2, Move(JUMP, 2.0, 0.0), Move(STITCH, 2.0, 0.0))

    check = compare(PLAN, jumped, DST)

    assert check.problems == ("Needle point 2 is sewn to in the plan but jumped to in the DST.",)


def test_a_planned_jump_that_became_a_stitch_is_named():
    planned = plan(*stitches((0, 0)), Move(JUMP, 3, 0), *stitches((3, 0)), Move(END, 3, 0))
    sewn = plan(*stitches((0, 0), (3, 0)), Move(END, 3, 0))

    check = compare(planned, sewn, DST)

    assert check.problems == ("Needle point 2 is jumped to in the plan but sewn to in the DST.",)


def test_a_file_that_stops_early_or_runs_on_is_named():
    short = plan(*stitches((0, 0), (2, 0)), Move(END, 2, 0))
    longer = plan(*stitches((0, 0), (2, 0), (4, 0)), Move(END, 4, 0))

    assert compare(longer, short, DST).problems == ("The DST stops after 2 of 3 needle points.",)
    assert compare(short, longer, DST).problems == (
        "The DST has 1 more needle point after the plan ends.",
    )


def test_a_file_counted_from_its_corner_is_moved_onto_the_plan_first():
    shifted = StitchList(
        moves=tuple(
            Move(m.kind, round(m.x_mm + 1.0, 1), round(m.y_mm + 2.5, 1)) for m in PLAN.moves
        ),
        threads=PLAN.threads,
    )

    assert not compare(PLAN, shifted, PES).sews_the_plan
    assert compare(PLAN, shifted, PES, by_corner=True).sews_the_plan


def test_the_first_needle_point_has_no_way_there():
    points = needle_points(PLAN)

    assert (points[0].sewn, points[0].cut, points[0].new_color) == (False, False, False)
    assert (points[3].sewn, points[3].cut, points[3].new_color) == (False, True, False)
    assert (points[5].sewn, points[5].cut, points[5].new_color) == (False, True, True)


def dst_file(**header: object) -> DstFile:
    stitch_list = rounded(PLAN)
    fields = {
        "label": "test",
        "color_changes": 1,
        "extents_mm": (32.0, 0.0, 0.0, 5.0),
        "end_mm": (32.0, 0.0),
    } | header
    return DstFile(stitch_list=stitch_list, header=DstHeader(**fields))


def test_a_dst_header_that_agrees_with_its_moves_has_no_problems():
    assert dst_header_problems(dst_file()) == ()


def test_a_dst_header_is_checked_field_by_field():
    problems = dst_header_problems(
        dst_file(color_changes=2, extents_mm=(30.0, 0.0, 0.0, 5.0), end_mm=(0.0, 0.0))
    )

    assert len(problems) == 3
    assert "says 2 color changes, the moves have 1" in problems[0]
    assert "extents" in problems[1]
    assert "ends at" in problems[2]


def test_a_dst_header_field_it_could_not_read_is_skipped():
    assert dst_header_problems(dst_file(color_changes=None, extents_mm=None, end_mm=None)) == ()


def pes_file(slots: tuple[int, ...] = (20, 28), size: tuple[float, float] = (32.0, 5.0)) -> PesFile:
    return PesFile(
        stitch_list=rounded(PLAN), version="0001", label="test", thread_slots=slots, size_mm=size
    )


def test_a_pes_header_is_checked_against_its_moves():
    assert pes_header_problems(pes_file()) == ()
    assert pes_header_problems(pes_file(slots=(20,), size=(40.0, 5.0))) == (
        "The PES lists 1 thread color for 2 color blocks.",
        "The PES says the design is (40.0, 5.0) mm, its stitches cover (32.0, 5.0) mm.",
    )


def test_pes_threads_are_checked_color_block_by_color_block():
    other = StitchList(moves=PLAN.moves, threads=("#000000", "#00ff00"))
    fewer = StitchList(moves=PLAN.moves, threads=("#000000",))

    assert thread_problems(PLAN, pes_file()) == ()
    assert thread_problems(other, pes_file()) == (
        "Color 2 is #fe370f in the PES, planned #00ff00.",
    )
    assert thread_problems(fewer, pes_file()) == ("The plan has 1 thread and the PES 2.",)


def test_inkstitchs_own_dst_and_pes_sew_its_plan():
    planned = load_inkstitch_csv(INKSTITCH / "text.csv")

    for check in (
        check_dst(planned, (INKSTITCH / "text.dst").read_bytes()),
        check_pes(planned, (INKSTITCH / "text.pes").read_bytes()),
    ):
        assert check.problems == ()
        assert check.file_stitches == 1379
        assert check.split_stitches == 0
        assert check.file_cuts == 39
        assert check.file_color_changes == 1
        assert check.largest_offset_mm <= 0.07


def test_a_check_saves_as_plain_values():
    check = compare(PLAN, rounded(PLAN), DST)

    saved = check.to_dict()

    assert saved["sews_the_plan"] is True
    assert saved["problems"] == []
    assert set(saved) == {
        "file_format", "sews_the_plan", "planned_stitches", "file_stitches", "split_stitches",
        "largest_offset_mm", "planned_cuts", "file_cuts", "planned_color_changes",
        "file_color_changes", "problems",
    }


@pytest.mark.parametrize("file_format", [DST, PES])
def test_problems_name_the_file_format(file_format):
    uncut = changed(rounded(PLAN), 4)

    (problem,) = compare(PLAN, uncut, file_format).problems

    assert f"the {file_format.upper()} leaves out" in problem
