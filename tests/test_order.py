from dataclasses import replace

import pytest
from shapely.geometry import LineString, MultiLineString, Polygon, box

from stitchprep.core.config import Config
from stitchprep.core.order import order_shapes
from stitchprep.core.params import FillParams, RunningParams
from stitchprep.core.rules import Shape, StitchLayer, StitchType

CONFIG = Config(trim_jump_mm=1.0)
NAVY, GOLD, BLACK = (29, 43, 83), (243, 193, 58), (19, 19, 19)


def fill(area: Polygon) -> Shape:
    params = FillParams(0, 0.4, 4.0, True, 90, 0.4)
    return Shape(StitchType.FILL, area, None, 4.0, 10.0, False, params=params)


def running(*lines) -> Shape:
    route = MultiLineString([list(line) for line in lines])
    params = RunningParams(2.0, route)
    return Shape(
        StitchType.RUNNING, route.buffer(0.2), route, 0.4, route.length, False, params=params
    )


def _first_points(shapes) -> list[tuple[float, float]]:
    return [shape.area.bounds[:2] for shape in shapes]


def test_colors_with_the_biggest_fills_go_first_and_lines_only_colors_last():
    lines = StitchLayer(BLACK, (running([(0, 40), (30, 40)]),))
    small = StitchLayer(GOLD, (fill(box(0, 0, 5, 5)),))
    big = StitchLayer(NAVY, (fill(box(0, 0, 30, 30)),))

    ordered = order_shapes((lines, small, big), CONFIG)

    assert [layer.color for layer in ordered] == [NAVY, GOLD, BLACK]


def over(shape: Shape, color) -> Shape:
    return replace(shape, over=color)


def test_a_color_with_lines_drawn_over_another_color_is_sewn_after_it():
    # Black has the bigger fill, but its cord is drawn over the navy jacket.
    black = StitchLayer(
        BLACK, (fill(box(0, 40, 30, 80)), over(running([(5, 10), (25, 10)]), NAVY))
    )
    navy = StitchLayer(NAVY, (fill(box(0, 0, 30, 30)),))

    ordered = order_shapes((black, navy), CONFIG)

    assert [layer.color for layer in ordered] == [NAVY, BLACK]


def test_lines_drawn_both_ways_sew_the_buried_ones_again_at_the_end():
    # Black goes first (bigger fill), so its cord on navy moves to a last black block.
    cord = over(running([(5, 10), (25, 10)]), NAVY)
    black = StitchLayer(BLACK, (fill(box(0, 40, 30, 80)), cord))
    navy = StitchLayer(
        NAVY, (fill(box(0, 0, 30, 30)), over(running([(5, 50), (25, 50)]), BLACK))
    )

    ordered = order_shapes((black, navy), CONFIG)

    assert [layer.color for layer in ordered] == [BLACK, NAVY, BLACK]
    assert [shape.stitch for shape in ordered[0].shapes] == [StitchType.FILL]
    assert [shape.over for shape in ordered[2].shapes] == [NAVY]


def test_a_color_no_one_waits_for_is_not_moved_ahead_to_break_a_loop():
    # Black and navy have lines on each other. Red only has a short line on navy, so
    # sewing red first would bury its line and still leave the loop.
    black = StitchLayer(
        BLACK, (fill(box(0, 40, 30, 80)), over(running([(5, 10), (25, 10)]), NAVY))
    )
    navy = StitchLayer(
        NAVY, (fill(box(0, 0, 30, 30)), over(running([(5, 50), (25, 50)]), BLACK))
    )
    red = StitchLayer((200, 30, 30), (over(running([(5, 20), (8, 20)]), NAVY),))

    ordered = order_shapes((black, navy, red), CONFIG)

    assert [layer.color for layer in ordered] == [BLACK, NAVY, (200, 30, 30), BLACK]


def test_a_line_over_a_color_not_in_the_design_changes_nothing():
    lines = StitchLayer(BLACK, (over(running([(0, 40), (30, 40)]), GOLD),))
    big = StitchLayer(NAVY, (fill(box(0, 0, 30, 30)),))

    ordered = order_shapes((lines, big), CONFIG)

    assert [layer.color for layer in ordered] == [NAVY, BLACK]


def test_the_largest_shape_in_a_color_goes_first():
    layer = StitchLayer(NAVY, (fill(box(50, 0, 55, 5)), fill(box(0, 0, 30, 30))))

    ordered = order_shapes((layer,), CONFIG)

    assert ordered[0].shapes[0].area.area == 900


def test_then_the_nearest_shape_goes_next():
    big, far, near = fill(box(0, 0, 20, 20)), fill(box(60, 0, 65, 5)), fill(box(25, 0, 30, 5))

    ordered = order_shapes((StitchLayer(NAVY, (far, big, near)),), CONFIG)

    assert _first_points(ordered[0].shapes) == [(0, 0), (25, 0), (60, 0)]


def test_a_running_stitch_starts_at_its_end_nearest_the_needle():
    line = running([(40, 5), (25, 5)])  # drawn from the far end

    ordered = order_shapes((StitchLayer(NAVY, (fill(box(0, 0, 20, 20)), line)),), CONFIG)

    route = ordered[0].shapes[1].params.route
    assert route.geoms[0].coords[0] == (25, 5)
    assert route.geoms[0].coords[-1] == (40, 5)


def test_a_closed_loop_starts_at_its_point_nearest_the_needle():
    loop = running([(40, 40), (30, 40), (30, 30), (40, 30), (40, 40)])

    ordered = order_shapes((StitchLayer(NAVY, (fill(box(0, 0, 20, 20)), loop)),), CONFIG)

    route = ordered[0].shapes[1].params.route.geoms[0]
    assert route.coords[0] == (30, 30)
    assert route.is_closed
    assert route.length == pytest.approx(40)


def test_the_pieces_of_a_running_stitch_go_nearest_first_each_from_its_near_end():
    line = running([(60, 5), (50, 5)], [(40, 5), (30, 5)])

    ordered = order_shapes((StitchLayer(NAVY, (fill(box(0, 0, 20, 20)), line)),), CONFIG)

    pieces = [list(piece.coords) for piece in ordered[0].shapes[1].params.route.geoms]
    assert pieces == [[(30, 5), (40, 5)], [(50, 5), (60, 5)]]


def test_a_trim_follows_every_jump_longer_than_the_limit():
    big, near, far = fill(box(0, 0, 20, 20)), fill(box(20.5, 0, 25, 5)), fill(box(40, 0, 45, 5))

    ordered = order_shapes((StitchLayer(NAVY, (big, near, far)),), CONFIG)

    # big to near is 0.5 mm, near to far is 15 mm, and the last shape of a color
    # never needs one (the color change comes next).
    assert [shape.params.trim_after for shape in ordered[0].shapes] == [False, True, False]


def test_the_jump_after_a_running_stitch_is_measured_from_where_it_ends():
    line = running([(25, 5), (40, 5)])
    after = fill(box(40.5, 0, 45, 10))  # 0.5 mm past the end of the line

    ordered = order_shapes((StitchLayer(NAVY, (fill(box(0, 0, 20, 20)), line, after)),), CONFIG)

    assert [shape.params.trim_after for shape in ordered[0].shapes] == [True, False, False]


def _two_navy_squares_and_gold(gap_mm: float, gold_area: Polygon) -> tuple[StitchLayer, ...]:
    navy = StitchLayer(NAVY, (fill(box(0, 0, 20, 20)), fill(box(20 + gap_mm, 0, 30 + gap_mm, 10))))
    return (navy, StitchLayer(GOLD, (fill(gold_area),)))


def test_no_trim_when_a_fill_sewn_later_covers_the_jump():
    # Gold fills the 1.5 mm gap and is sewn after navy, so it hides the travel stitch.
    layers = _two_navy_squares_and_gold(1.5, box(20, 0, 21.5, 10))

    ordered = order_shapes(layers, CONFIG)

    assert [layer.color for layer in ordered] == [NAVY, GOLD]
    assert not ordered[0].shapes[0].params.trim_after


def test_trim_when_the_fill_in_the_gap_is_sewn_first():
    # A gold fill bigger than all the navy is sewn first, so the jump would sit on top.
    layers = _two_navy_squares_and_gold(1.5, box(20, -40, 21.5, 40).union(box(-40, 30, 40, 50)))

    ordered = order_shapes(layers, CONFIG)

    assert [layer.color for layer in ordered] == [GOLD, NAVY]
    assert ordered[1].shapes[0].params.trim_after


def test_trim_when_a_covered_jump_is_too_long_to_be_sewn_as_one_stitch():
    # Over 3 mm Ink/Stitch makes a loose jump, not a stitch, so it still needs a trim.
    layers = _two_navy_squares_and_gold(4.0, box(20, 0, 24, 10))

    ordered = order_shapes(layers, CONFIG)

    assert ordered[0].shapes[0].params.trim_after


def test_ordering_keeps_every_shape_and_leaves_the_input_alone():
    line = running([(40, 5), (25, 5)])
    layers = (StitchLayer(NAVY, (fill(box(0, 0, 20, 20)), line, fill(box(50, 0, 55, 5)))),)

    ordered = order_shapes(layers, CONFIG)

    assert len(ordered[0].shapes) == 3
    assert {shape.stitch for shape in ordered[0].shapes} == {StitchType.FILL, StitchType.RUNNING}
    assert layers[0].shapes[1].params.route.geoms[0].coords[0] == (40, 5)
    assert not any(shape.params.trim_after for shape in layers[0].shapes)


def test_running_stitch_route_is_unchanged_when_nothing_was_sewn_before_it():
    line = running([(40, 5), (25, 5)])

    ordered = order_shapes((StitchLayer(NAVY, (line,)),), CONFIG)

    assert ordered[0].shapes[0].params.route.equals(LineString([(40, 5), (25, 5)]))


def test_shapes_need_their_stitch_settings_first():
    bare = Shape(StitchType.FILL, box(0, 0, 5, 5), None, 5.0, 5.0, False)

    with pytest.raises(ValueError, match="assign_params"):
        order_shapes((StitchLayer(NAVY, (bare,)),), CONFIG)


def test_a_running_stitch_with_an_empty_route_is_refused_clearly():
    nothing = MultiLineString()
    empty = Shape(
        StitchType.RUNNING, box(30, 0, 31, 1), nothing, 0.4, 0.0, False,
        params=RunningParams(2.0, nothing),
    )

    with pytest.raises(ValueError, match="empty route"):
        order_shapes((StitchLayer(NAVY, (fill(box(0, 0, 20, 20)), empty)),), CONFIG)
