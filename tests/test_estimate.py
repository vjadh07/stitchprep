import dataclasses

import pytest
from shapely import affinity
from shapely.geometry import MultiLineString, Polygon, box

from stitchprep.core.estimate import (
    ROW_PIECE_STITCHES,
    TIE_STITCHES,
    estimate,
    fill_stitches,
    running_stitches,
)
from stitchprep.core.params import FillParams, RunningParams
from stitchprep.core.rules import Shape, StitchLayer, StitchType

NO_UNDERLAY = FillParams(0, 0.4, 4.0, False, 90, 0.4)
WITH_UNDERLAY = FillParams(0, 0.4, 4.0, True, 90, 0.4)


def fill(area: Polygon, params: FillParams = NO_UNDERLAY) -> Shape:
    return Shape(StitchType.FILL, area, None, 4.0, 10.0, False, params=params)


def running(*lines, trim: bool = False) -> Shape:
    route = MultiLineString([list(line) for line in lines])
    params = RunningParams(2.0, route, trim_after=trim)
    return Shape(StitchType.RUNNING, route.buffer(0.2), route, 0.4, route.length, False, params)


def test_a_fill_row_counts_its_length_in_stitches_plus_its_short_end_stitches():
    # 10 x 10 mm, rows 0.4 mm apart: 25 rows of 10 mm, each 10 / 4 stitches long.
    count = fill_stitches(fill(box(0, 0, 10, 10)))

    assert count == pytest.approx(25 * (10 / 4 + ROW_PIECE_STITCHES))


def test_underlay_adds_sparser_rows_on_the_inset_shape():
    # Underlay rows are 3 x 0.4 = 1.2 mm apart on the square shrunk by 0.4 mm (9.2 mm).
    without = fill_stitches(fill(box(0, 0, 10, 10)))
    with_underlay = fill_stitches(fill(box(0, 0, 10, 10), WITH_UNDERLAY))

    assert with_underlay - without == pytest.approx(8 * (9.2 / 4 + ROW_PIECE_STITCHES))


def test_a_hole_that_cuts_rows_in_two_costs_more_than_its_area_saves():
    # Every row through the 1 mm wide slot becomes two pieces, each with its own ends.
    solid = box(0, 0, 20, 10)
    slotted = Polygon(solid.exterior.coords, [[(9.5, 1), (10.5, 1), (10.5, 9), (9.5, 9)]])

    assert fill_stitches(fill(slotted)) > fill_stitches(fill(solid))


def test_the_count_does_not_depend_on_the_angle_much():
    square = box(0, 0, 20, 20)
    tilted = dataclasses.replace(NO_UNDERLAY, angle_deg=45)

    straight = fill_stitches(fill(square))
    turned = fill_stitches(fill(affinity.rotate(square, 45, origin="center"), tilted))

    assert turned == pytest.approx(straight, rel=0.05)


def test_a_running_stitch_counts_its_length_plus_one_per_piece():
    assert running_stitches(running([(0, 0), (10, 0)])) == pytest.approx(10 / 2 + 1)
    assert running_stitches(running([(0, 0), (4, 0)], [(10, 0), (14, 0)])) == pytest.approx(6)


def test_a_triple_run_sews_every_stitch_three_times():
    line = running([(0, 0), (10, 0)])
    triple = dataclasses.replace(line, params=dataclasses.replace(line.params, bean_repeats=1))

    assert running_stitches(triple) == pytest.approx(3 * 10 / 2 + 1)


def test_every_start_of_the_thread_adds_tie_stitches():
    first, second = running([(0, 0), (10, 0)], trim=True), running([(20, 0), (30, 0)])
    layers = (
        StitchLayer((0, 0, 0), (first, second)),
        StitchLayer((9, 9, 9), (running([(0, 5), (10, 5)]),)),
    )

    result = estimate(layers)

    # Two colors plus one trim: the thread starts three times.
    assert result.trims == 1
    assert result.color_changes == 1
    assert result.total == round(3 * 6 + 3 * TIE_STITCHES)
    assert result.per_color == (round(2 * 6 + 2 * TIE_STITCHES), round(6 + TIE_STITCHES))


def test_the_total_is_the_sum_of_the_colors():
    layers = (
        StitchLayer((0, 0, 0), (fill(box(0, 0, 10, 10)),)),
        StitchLayer((9, 9, 9), (fill(box(20, 0, 25, 5)), running([(0, 20), (9, 20)]))),
    )

    result = estimate(layers)

    assert sum(result.per_color) == pytest.approx(result.total, abs=len(layers))


def test_a_sliver_thinner_than_half_a_row_has_no_rows():
    assert fill_stitches(fill(box(0, 0, 10, 0.1))) == 0


def test_shapes_need_their_stitch_settings_first():
    bare = Shape(StitchType.FILL, box(0, 0, 5, 5), None, 5.0, 5.0, False)

    with pytest.raises(ValueError, match="assign_params"):
        estimate((StitchLayer((0, 0, 0), (bare,)),))
