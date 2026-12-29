import pytest

from stitchprep.quality.scores import (
    DENSITY_RADIUS_MM,
    DST_MAX_STITCH_MM,
    SHORT_STITCH_MM,
    score,
)
from stitchprep.quality.stitch_list import (
    COLOR_CHANGE,
    END,
    JUMP,
    STITCH,
    TRIM,
    Move,
    StitchList,
)

HOOP = (100.0, 100.0)


def stitches(*points: tuple[float, float]) -> list[Move]:
    return [Move(STITCH, x, y) for x, y in points]


def plan(*moves: Move, threads: tuple[str, ...] = ("#000000",)) -> StitchList:
    return StitchList(moves=tuple(moves), threads=threads)


def test_counts_every_kind_of_move():
    design = plan(
        Move(JUMP, 0, 0),
        *stitches((0, 0), (2, 0), (4, 0)),
        Move(TRIM, 4, 0),
        Move(JUMP, 20, 0),
        *stitches((20, 0), (22, 0)),
        Move(COLOR_CHANGE, 22, 0),
        Move(JUMP, 30, 0),
        *stitches((30, 0), (32, 0)),
        Move(END, 32, 0),
    )

    scores = score(design, HOOP)

    assert scores.stitches == 7
    assert scores.jumps == 3
    assert scores.trims == 1
    assert scores.color_changes == 1
    assert scores.colors == 2


def test_a_color_change_with_nothing_stitched_after_it_adds_no_color():
    design = plan(*stitches((0, 0), (2, 0)), Move(COLOR_CHANGE, 2, 0), Move(END, 2, 0))

    assert score(design, HOOP).colors == 1


def test_stitch_lengths_only_join_stitches_that_follow_each_other():
    design = plan(
        *stitches((0, 0), (3, 4)),
        Move(TRIM, 3, 4),
        Move(JUMP, 50, 0),
        *stitches((50, 0), (50, 1)),
    )

    scores = score(design, HOOP)

    assert scores.longest_stitch_mm == 5.0
    assert scores.shortest_stitch_mm == 1.0


def test_counts_stitches_shorter_than_the_short_line():
    design = plan(*stitches((0, 0), (SHORT_STITCH_MM - 0.01, 0), (SHORT_STITCH_MM * 2, 0)))

    scores = score(design, HOOP)

    # The first stitch is just under the line, the second is just over it.
    assert scores.short_stitches == 1


def test_counts_stitches_too_long_for_one_dst_move():
    design = plan(*stitches((0, 0), (DST_MAX_STITCH_MM, 0), (DST_MAX_STITCH_MM * 2 + 0.1, 0)))

    assert score(design, HOOP).too_long_stitches == 1


def test_measures_the_stitched_size_and_the_room_left_in_the_hoop():
    design = plan(*stitches((-40, -30), (40, 30)))

    scores = score(design, HOOP)

    assert (scores.width_mm, scores.height_mm) == (80.0, 60.0)
    assert scores.hoop_margin_mm == 10.0


def test_a_design_wider_than_the_hoop_has_no_room_left():
    design = plan(*stitches((-55, 0), (55, 0)))

    assert score(design, HOOP).hoop_margin_mm == -5.0


def test_a_jump_straight_after_a_stitch_with_no_trim_is_counted():
    design = plan(
        *stitches((0, 0), (2, 0)),
        Move(JUMP, 6, 3),
        Move(JUMP, 14, 6),
        *stitches((14, 6), (16, 6)),
    )

    scores = score(design, HOOP)

    # Two jumps in a row are one untrimmed jump, from the last stitch to the next one.
    assert scores.untrimmed_jumps == 1
    assert scores.longest_untrimmed_jump_mm == 13.42


def test_a_jump_after_a_trim_or_color_change_is_not_counted():
    design = plan(
        Move(JUMP, 0, 0),
        *stitches((0, 0), (2, 0)),
        Move(TRIM, 2, 0),
        Move(JUMP, 30, 0),
        *stitches((30, 0), (32, 0)),
        Move(COLOR_CHANGE, 32, 0),
        Move(JUMP, 60, 0),
        *stitches((60, 0), (62, 0)),
    )

    scores = score(design, HOOP)

    assert scores.untrimmed_jumps == 0
    assert scores.longest_untrimmed_jump_mm == 0.0


def test_dense_points_follow_the_inkstitch_density_map_levels():
    step = DENSITY_RADIUS_MM / 10
    red_cluster = [(i * step, 0.0) for i in range(6)]
    yellow_cluster = [(40 + i * step, 0.0) for i in range(3)]
    spread = [(-40.0, 0.0), (-38.0, 0.0)]
    design = plan(*stitches(*red_cluster, *yellow_cluster, *spread))

    scores = score(design, HOOP)

    assert scores.dense_red == 6
    assert scores.dense_yellow == 3


def test_scores_turn_into_plain_json_values():
    scores = score(plan(*stitches((0, 0), (2, 0))), HOOP)

    as_dict = scores.to_dict()

    assert as_dict["stitches"] == 2
    assert all(isinstance(value, (int, float)) for value in as_dict.values())
