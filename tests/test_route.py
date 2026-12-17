import pytest
from shapely.geometry import LineString, MultiLineString

from stitchprep.core.route import route

# An "m" drawn as one line per branch: three stems hanging from two arches.
M_SHAPE = MultiLineString(
    [
        [(0, 10), (0, 0)],  # left stem
        [(0, 0), (5, 0)],  # left arch
        [(5, 0), (5, 10)],  # middle stem
        [(5, 0), (10, 0)],  # right arch
        [(10, 0), (10, 10)],  # right stem
    ]
)
T_SHAPE = MultiLineString([[(0, 0), (5, 0)], [(5, 0), (10, 0)], [(5, 0), (5, 3)]])


def _covers(result: MultiLineString, original: MultiLineString) -> bool:
    return result.buffer(1e-6).covers(original)


def test_a_single_line_stays_as_it_is():
    line = MultiLineString([[(0, 0), (3, 1), (6, 0)]])

    result = route(line)

    assert len(result.geoms) == 1
    assert result.length == pytest.approx(line.length)
    assert _covers(result, line)


def test_branching_letter_becomes_one_continuous_line():
    result = route(M_SHAPE)

    assert len(result.geoms) == 1
    assert _covers(result, M_SHAPE)


def test_only_the_shortest_branch_needed_is_sewn_twice():
    # The middle stem (10 mm) is sewn down and back up; everything else once.
    result = route(M_SHAPE)

    assert result.length == pytest.approx(M_SHAPE.length + 10)


def test_route_starts_and_ends_at_free_ends_and_starts_on_the_left():
    [line] = route(M_SHAPE).geoms

    assert line.coords[0] == (0, 10)
    assert line.coords[-1] == (10, 10)


def test_t_junction_sews_the_short_crossbar_twice():
    result = route(T_SHAPE)

    assert len(result.geoms) == 1
    assert result.length == pytest.approx(T_SHAPE.length + 3)
    assert _covers(result, T_SHAPE)


def test_closed_loop_stays_one_closed_line():
    ring = MultiLineString([[(0, 0), (4, 0), (4, 4), (0, 4), (0, 0)]])

    [line] = route(ring).geoms

    assert line.coords[0] == line.coords[-1]
    assert line.length == pytest.approx(16)


def test_loop_with_a_tail_needs_no_retracing():
    # Like a "b": a bowl plus a stem. Both ends of the tail are the route's ends.
    shape = MultiLineString([[(0, 0), (0, 10)], [(0, 10), (4, 10), (4, 14), (0, 14), (0, 10)]])

    result = route(shape)

    assert len(result.geoms) == 1
    assert result.length == pytest.approx(shape.length)


def test_separate_pieces_stay_separate_lines():
    shape = MultiLineString([[(0, 0), (5, 0)], [(20, 0), (25, 0)]])

    result = route(shape)

    assert len(result.geoms) == 2
    assert result.length == pytest.approx(shape.length)


def test_every_step_of_the_route_follows_the_drawing():
    # No straight shortcuts: each segment of the route lies on the original lines.
    [line] = route(M_SHAPE).geoms
    coords = list(line.coords)

    for a, b in zip(coords, coords[1:]):
        assert M_SHAPE.buffer(1e-6).covers(LineString([a, b]))


def test_ends_that_meet_within_a_millionth_of_a_mm_count_as_joined():
    shape = MultiLineString([[(0, 0), (5, 0)], [(5.0000001, 0), (5, 5)], [(5, 0), (10, 0)]])

    assert len(route(shape).geoms) == 1


def test_zero_length_lines_are_ignored():
    shape = MultiLineString([[(0, 0), (5, 0)], [(5, 0), (5, 0)]])

    result = route(shape)

    assert len(result.geoms) == 1
    assert result.length == pytest.approx(5)
