import math

import pytest
from shapely.geometry import MultiLineString, Point, box
from shapely.ops import unary_union

from stitchprep.core.centerline import centerline


def test_straight_bar_gives_one_line_down_the_middle():
    line = centerline(box(0, 0, 10, 0.5), width_mm=0.5, tolerance_mm=0.05)

    assert isinstance(line, MultiLineString)
    assert len(line.geoms) == 1
    assert 9.0 < line.length <= 10.0
    _, min_y, _, max_y = line.bounds
    assert min_y == pytest.approx(0.25, abs=0.05)
    assert max_y == pytest.approx(0.25, abs=0.05)


def test_corner_stays_one_connected_line():
    shape = unary_union([box(0, 0, 10, 0.5), box(9.5, 0, 10, 10)])

    line = centerline(shape, width_mm=0.5, tolerance_mm=0.05)

    assert len(line.geoms) == 1
    assert line.length == pytest.approx(19.5, abs=1.0)


def test_ring_gives_a_closed_loop():
    ring = Point(0, 0).buffer(5).difference(Point(0, 0).buffer(4.6))

    line = centerline(ring, width_mm=0.4, tolerance_mm=0.05)

    assert len(line.geoms) == 1
    assert line.geoms[0].is_closed
    assert line.length == pytest.approx(2 * math.pi * 4.8, abs=0.5)


def test_real_branches_are_kept_and_end_spurs_are_pruned():
    tee = unary_union([box(0, 0, 20, 0.5), box(9.75, 0, 10.25, 8)])

    line = centerline(tee, width_mm=0.5, tolerance_mm=0.05)

    # 20 mm bar plus a branch of about 7.75 mm. No little forks at the ends.
    assert line.length == pytest.approx(27.5, abs=1.0)
    assert len(line.geoms) == 3


def test_line_stays_inside_the_shape():
    shape = unary_union([box(0, 0, 10, 0.5), box(9.5, 0, 10, 10)])

    line = centerline(shape, width_mm=0.5, tolerance_mm=0.05)

    assert shape.buffer(1e-6).contains(line)
