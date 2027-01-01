import pytest
from shapely.geometry import Point, box
from shapely.ops import unary_union

from stitchprep.core.config import Config
from stitchprep.core.io_raster import ArtworkError
from stitchprep.core.rules import (
    StitchType,
    apply_rules,
    measure_length,
    measure_width,
    scale_to_keep,
)
from stitchprep.core.vectorize import ColorLayer

NAVY = (29, 43, 83)
WHITE = (253, 253, 254)
ORANGE = (228, 87, 46)
MIX = (128, 65, 64)  # halfway between navy and orange, like the blur where they meet
CANVAS = (100.0, 100.0)


def run(*layers, config=None, canvas=CANVAS):
    color_layers = tuple(ColorLayer(color, tuple(shapes)) for color, shapes in layers)
    return apply_rules(color_layers, canvas, config or Config())


def all_shapes(stitch_layers):
    return [shape for layer in stitch_layers for shape in layer.shapes]


def only_shape(stitch_layers):
    [shape] = all_shapes(stitch_layers)
    return shape


def test_measurements_are_widest_point_and_long_side():
    assert measure_width(box(10, 10, 30, 14)) == pytest.approx(4.0, abs=0.02)
    assert measure_length(box(10, 10, 30, 14)) == pytest.approx(20.0, abs=1e-9)


def test_big_square_is_one_fill_with_its_corners_kept():
    layers, changes = run((NAVY, [box(10, 10, 30, 30)]))

    shape = only_shape(layers)
    assert shape.stitch is StitchType.FILL
    assert shape.centerline is None
    assert shape.area.area == pytest.approx(400.0, abs=1e-6)
    assert changes == ()


def test_shapes_carry_their_measurements():
    shape = only_shape(run((NAVY, [box(10, 10, 30, 14)]))[0])

    assert shape.width_mm == pytest.approx(4.0, abs=0.05)
    assert shape.length_mm == pytest.approx(20.0, abs=0.05)


def test_hairline_on_fabric_becomes_a_running_stitch_along_its_middle():
    layers, changes = run((NAVY, [box(10, 10, 40, 10.4)]))

    shape = only_shape(layers)
    assert shape.stitch is StitchType.RUNNING
    assert 29.0 < shape.centerline.length <= 30.0
    _, min_y, _, max_y = shape.centerline.bounds
    assert min_y > 10.1 and max_y < 10.3
    assert changes == ()


def test_fill_test_comes_before_the_running_stitch_limit():
    # 1.4 mm is under the 1.5 mm running limit, but it survives the 0.5 mm inset, so it fills.
    shape = only_shape(run((NAVY, [box(10, 10, 30, 11.4)]))[0])

    assert shape.stitch is StitchType.FILL


def test_thin_shape_wider_than_the_running_limit_is_a_fill():
    config = Config(fill_inset_mm=1.0, running_max_width_mm=1.5)

    shape = only_shape(run((NAVY, [box(10, 10, 30, 11.8)]), config=config)[0])

    assert shape.stitch is StitchType.FILL


def test_hairline_hanging_off_a_fill_is_split_off_as_a_running_stitch():
    flag = unary_union([box(10, 10, 20, 20), box(20, 14.8, 40, 15.2)])

    layers, changes = run((NAVY, [flag]))

    shapes = all_shapes(layers)
    by_type = {shape.stitch: shape for shape in shapes}
    assert len(shapes) == 2
    assert by_type[StitchType.FILL].area.area == pytest.approx(100.0, abs=0.5)
    assert 18.0 < by_type[StitchType.RUNNING].centerline.length <= 20.5
    assert changes == ()


def test_slightly_narrower_part_of_a_fill_stays_in_the_fill():
    # A 0.8 mm neck between two blocks: too narrow for the fill test, but not a hairline.
    dumbbell = unary_union([box(10, 10, 20, 20), box(20, 14.6, 30, 15.4), box(30, 10, 40, 20)])

    shape = only_shape(run((NAVY, [dumbbell]))[0])

    assert shape.stitch is StitchType.FILL
    assert shape.area.area == pytest.approx(208.0, abs=0.01)


def test_mostly_thin_shape_with_a_wider_joint_is_one_running_stitch():
    # Like a letter T whose strokes are just under the limit but whose joint is wider.
    bar, joint, stem = box(10, 10, 30, 10.9), box(19.4, 10, 20.6, 11.6), box(19.55, 10, 20.45, 30)
    tee = unary_union([bar, joint, stem])

    shape = only_shape(run((NAVY, [tee]))[0])

    assert shape.stitch is StitchType.RUNNING
    assert shape.width_mm < 1.0


def _beanie_with_a_zip():
    # A 2.5 mm tall band with a 0.8 mm line 40 mm long hanging off it: mostly thin, so
    # the fill test fails for the whole shape, but the band alone is wide enough to fill.
    band, zip_line = box(12, 10, 20, 12.5), box(15.6, 12.5, 16.4, 52.5)
    return band, unary_union([band, zip_line])


def test_wide_part_of_a_mostly_thin_shape_fills_and_its_line_runs_over_the_color_under_it():
    band, beanie = _beanie_with_a_zip()
    jacket = box(0, 0, 40, 60).difference(beanie)

    layers, changes = run((NAVY, [jacket]), (BLACK, [beanie]))

    black = next(layer for layer in layers if layer.color == BLACK)
    fills = [s for s in black.shapes if s.stitch is StitchType.FILL]
    lines = [s for s in black.shapes if s.stitch is StitchType.RUNNING]
    assert len(fills) == 1 and fills[0].area.area == pytest.approx(band.area, rel=0.05)
    assert len(lines) == 1 and 38.0 < lines[0].centerline.length <= 41.0
    assert lines[0].over == NAVY
    assert changes == ()


def test_wide_part_of_a_mostly_thin_shape_on_fabric_fills_and_its_line_runs():
    band, beanie = _beanie_with_a_zip()

    layers, changes = run((BLACK, [beanie]))

    shapes = all_shapes(layers)
    assert sorted(shape.stitch.value for shape in shapes) == ["fill", "running"]
    assert all(shape.over is None for shape in shapes)
    assert changes == ()


LETTERS = (93, 98, 101)  # the gray of the letters on Viraj's skier's beanie


def _band_with_letters():
    # A 2.6 mm tall black band with a 0.8 mm gray line of letters drawn inside it. The
    # black left around the letters is 0.9 mm wide, too thin to fill on its own.
    band, letters = box(12, 10, 21, 12.6), box(12.9, 10.9, 20.1, 11.7)
    return band, letters, band.difference(letters)


def test_a_thin_shape_is_a_fill_once_the_details_drawn_inside_it_are_added_back():
    band, letters, black = _band_with_letters()
    jacket = box(0, 0, 40, 40).difference(band)

    layers, changes = run((NAVY, [jacket]), (BLACK, [black]), (LETTERS, [letters]))

    by_color = {layer.color: layer.shapes for layer in layers}
    [beanie] = by_color[BLACK]
    assert beanie.stitch is StitchType.FILL
    assert beanie.area.area == pytest.approx(band.area, abs=0.01)
    [line] = by_color[LETTERS]
    assert line.stitch is StitchType.RUNNING
    assert line.over == BLACK
    assert changes == ()


def test_a_hole_that_shows_fabric_stays_open():
    # A 0.8 mm frame around a 5 mm window of fabric with a short line in it.
    frame = box(10, 10, 16.6, 16.6).difference(box(10.8, 10.8, 15.8, 15.8))
    line = box(12, 13, 14.6, 13.6)

    layers, _ = run((BLACK, [frame]), (LETTERS, [line]))

    black = next(layer for layer in layers if layer.color == BLACK)
    assert [shape.stitch for shape in black.shapes] == [StitchType.RUNNING]


def test_an_empty_hole_stays_open():
    # Like a small letter o: filling it would turn the ring into a dot.
    ring = Point(20, 20).buffer(1.2).difference(Point(20, 20).buffer(0.4))

    shape = only_shape(run((BLACK, [ring]))[0])

    assert shape.stitch is StitchType.RUNNING


def test_tiny_dot_on_fabric_is_removed_and_reported():
    layers, changes = run((NAVY, [box(10, 10, 30, 30)]), (ORANGE, [box(40, 40, 40.8, 40.8)]))

    assert [layer.color for layer in layers] == [NAVY]
    [change] = changes
    assert change.action == "removed"
    assert change.reason == "too small"
    assert change.color == ORANGE
    assert change.merged_into is None
    assert change.area_mm2 == pytest.approx(0.64, abs=0.01)
    assert change.center_mm == pytest.approx((40.4, 40.4), abs=0.01)


def test_tiny_dot_touching_a_fill_merges_into_it():
    layers, changes = run((NAVY, [box(10, 10, 30, 30)]), (ORANGE, [box(30, 15, 30.8, 15.8)]))

    shape = only_shape(layers)
    assert shape.area.area == pytest.approx(400.64, abs=0.01)
    [change] = changes
    assert change.action == "merged"
    assert change.reason == "too small"
    assert change.merged_into == NAVY


def test_sliver_between_two_colors_merges_into_the_one_it_borders_most():
    navy = box(10, 10, 30, 20)
    sliver = box(10, 20, 30, 20.3)
    orange = box(10, 20.3, 25, 30)

    layers, changes = run((NAVY, [navy]), (MIX, [sliver]), (ORANGE, [orange]))

    assert [layer.color for layer in layers] == [NAVY, ORANGE]
    assert layers[0].shapes[0].area.area == pytest.approx(206.0, abs=0.01)
    [change] = changes
    assert change.action == "merged"
    assert change.reason == "too thin"
    assert change.color == MIX
    assert change.merged_into == NAVY


BLACK = (22, 23, 25)


def _cord_on_a_jacket():
    # A 0.8 mm black line drawn across a blue area, like a drawcord on a jacket.
    cord = box(15, 24.6, 35, 25.4)
    jacket = box(10, 10, 40, 40).difference(cord)
    return run((NAVY, [jacket]), (BLACK, [cord]))


def test_line_drawn_on_one_color_is_a_running_stitch_sewn_over_it():
    layers, changes = _cord_on_a_jacket()

    black = next(layer for layer in layers if layer.color == BLACK)
    [cord] = black.shapes
    assert cord.stitch is StitchType.RUNNING
    assert 19.0 < cord.centerline.length <= 20.5
    assert cord.over == NAVY
    assert changes == ()


def test_the_color_under_a_drawn_line_fills_the_gap_under_it():
    layers, _ = _cord_on_a_jacket()

    navy = next(layer for layer in layers if layer.color == NAVY)
    [jacket] = navy.shapes
    assert jacket.area.area == pytest.approx(900.0, abs=0.01)
    assert len(jacket.area.interiors) == 0


def test_a_drawn_line_with_a_blurred_edge_still_counts_as_drawn_on_one_color():
    # Art edges blur: a 0.25 mm band of a third color runs along both sides of the cord.
    gray = (41, 42, 44)
    cord = box(15, 24.6, 35, 25.4)
    edges = [box(15, 24.35, 35, 24.6), box(15, 25.4, 35, 25.65)]
    jacket = box(10, 10, 40, 40).difference(unary_union([cord, *edges]))

    layers, changes = run((NAVY, [jacket]), (BLACK, [cord]), (gray, edges))

    black = next(layer for layer in layers if layer.color == BLACK)
    assert [shape.over for shape in black.shapes] == [NAVY]
    assert [(change.color, change.merged_into) for change in changes] == [(gray, NAVY)] * 2


def test_a_line_close_in_color_to_the_one_under_it_is_shading_and_merges():
    shade = (40, 55, 95)  # a little lighter than navy, like a band of shading
    band = box(15, 24.6, 35, 25.4)
    jacket = box(10, 10, 40, 40).difference(band)

    layers, changes = run((NAVY, [jacket]), (shade, [band]))

    assert [layer.color for layer in layers] == [NAVY]
    [change] = changes
    assert change.reason == "too thin"
    assert change.merged_into == NAVY


JACKET = (61, 86, 134)  # the blue and skin of Viraj's skier
SKIN = (164, 140, 110)


def _band_between_jacket_and_skin(color):
    # A 0.8 mm band between the jacket (20 mm of border) and skin (15 mm), like the
    # outline of a face.
    jacket, band, skin = box(10, 10, 30, 20), box(10, 20, 30, 20.8), box(10, 20.8, 25, 30)
    return run((JACKET, [jacket]), (color, [band]), (SKIN, [skin]))


def test_a_band_between_colors_that_is_no_mix_of_them_is_a_line_drawn_on_one():
    layers, changes = _band_between_jacket_and_skin(BLACK)

    black = next(layer for layer in layers if layer.color == BLACK)
    [outline] = black.shapes
    assert outline.stitch is StitchType.RUNNING
    assert outline.over == JACKET
    assert changes == ()


def test_a_band_between_colors_that_is_a_mix_of_them_is_a_blurred_edge_and_merges():
    mix = (112, 113, 122)  # halfway between the jacket and skin

    layers, changes = _band_between_jacket_and_skin(mix)

    assert [layer.color for layer in layers] == [JACKET, SKIN]
    [change] = changes
    assert (change.reason, change.merged_into) == ("too thin", JACKET)


def test_a_line_on_fabric_is_sewn_over_nothing():
    shape = only_shape(run((NAVY, [box(10, 10, 40, 10.4)]))[0])

    assert shape.over is None


def test_sliver_only_touching_other_slivers_follows_them_into_a_fill():
    navy = box(10, 10, 30, 20)
    first = box(10, 20, 30, 20.3)
    second = box(10, 20.3, 30, 20.6)
    orange = box(10, 20.6, 30, 30)

    layers, changes = run((NAVY, [navy]), (WHITE, [first, second]), (ORANGE, [orange]))

    assert [change.action for change in changes] == ["merged", "merged"]
    total = sum(shape.area.area for shape in all_shapes(layers))
    assert total == pytest.approx(400.0, abs=0.01)


def test_merge_target_does_not_depend_on_shape_order():
    # Sliver A runs along the canvas top, barely touches navy on its right end, and
    # lies on sliver B, which lies on orange. A touches a fill, so it merges into it.
    gray = (120, 120, 120)
    navy, a = box(20, 0, 40, 10), box(0, 0, 20, 0.3)
    b, orange = box(0, 0.3, 20, 0.6), box(0, 0.6, 20, 10)
    layers = [(NAVY, [navy]), (WHITE, [a]), (gray, [b]), (ORANGE, [orange])]

    _, forward = run(*layers)
    _, backward = run(*reversed(layers))

    merged_into = {change.color: change.merged_into for change in forward}
    assert merged_into == {change.color: change.merged_into for change in backward}
    assert merged_into == {WHITE: NAVY, gray: ORANGE}


def test_outline_drawn_around_a_fill_stays_a_line():
    inside = box(15, 15, 25, 25)
    outline = box(14.6, 14.6, 25.4, 25.4).difference(inside)

    layers, changes = run((ORANGE, [inside]), (NAVY, [outline]))

    navy = next(layer for layer in layers if layer.color == NAVY)
    [shape] = navy.shapes
    assert shape.stitch is StitchType.RUNNING
    assert shape.centerline.length == pytest.approx(4 * 10.4, abs=1.5)
    assert changes == ()


def test_sliver_cut_off_by_the_canvas_edge_merges_into_its_neighbor():
    # A thin strip along the right edge of a full-bleed image, like the edge of a photo.
    fill = box(0, 0, 99.7, 100)
    strip = box(99.7, 40, 100, 60)

    layers, changes = run((NAVY, [fill]), (WHITE, [strip]))

    assert [layer.color for layer in layers] == [NAVY]
    [change] = changes
    assert change.action == "merged"


def test_frame_drawn_at_the_canvas_edge_stays_a_line():
    frame = box(0, 0, 100, 100).difference(box(0.4, 0.4, 99.6, 99.6))

    shape = only_shape(run((NAVY, [frame]))[0])

    assert shape.stitch is StitchType.RUNNING


@pytest.mark.parametrize(
    "shape, expected",
    [
        (box(10, 10, 30, 14), True),  # long and narrow
        (box(10, 10, 30, 30), False),  # wider than 7 mm
        (box(10, 10, 15, 14), False),  # narrow but not long
        (Point(50, 50).buffer(10).difference(Point(50, 50).buffer(8.8)), True),  # 1.2 mm ring
    ],
)
def test_satin_candidates_are_long_fills_up_to_7_mm_wide(shape, expected):
    result = only_shape(run((NAVY, [shape]))[0])

    assert result.stitch is StitchType.FILL
    assert result.satin_candidate is expected


def test_running_stitches_are_never_satin_candidates():
    shape = only_shape(run((NAVY, [box(10, 10, 40, 10.4)]))[0])

    assert shape.satin_candidate is False


def test_nothing_left_to_stitch_is_an_error():
    with pytest.raises(ArtworkError, match="Nothing left"):
        run((NAVY, [box(10, 10, 10.5, 10.5)]))


def test_layer_order_and_colors_are_kept():
    layers, _ = run((NAVY, [box(10, 10, 30, 30)]), (ORANGE, [box(40, 10, 60, 30)]))

    assert [layer.color for layer in layers] == [NAVY, ORANGE]


def _sliver_change():
    navy = box(10, 10, 30, 20)
    sliver = box(10, 20, 30, 20.3)
    orange = box(10, 20.3, 25, 30)
    [change] = run((NAVY, [navy]), (MIX, [sliver]), (ORANGE, [orange]))[1]
    return change


def _dot_change():
    [change] = run((NAVY, [box(10, 10, 30, 30)]), (ORANGE, [box(40, 40, 40.8, 40.8)]))[1]
    return change


def test_a_dropped_shape_keeps_its_outline_and_where_it_sat():
    sliver, dot = _sliver_change(), _dot_change()

    assert sliver.area.area == pytest.approx(6.0, abs=0.01)
    assert sliver.between_colors is True
    assert dot.area.area == pytest.approx(0.64, abs=0.01)
    assert dot.between_colors is False


def test_a_sliver_is_kept_once_it_is_wide_enough_to_fill():
    # 0.3 mm wide between two colors: it fills once it is over 1 mm, 2 x the 0.5 mm inset.
    scale = scale_to_keep(_sliver_change(), Config(), max_scale=5.0)

    assert scale == pytest.approx(1.0 / 0.3, abs=0.01)


def test_a_dot_on_fabric_is_kept_once_it_reaches_the_minimum_size():
    # 0.8 mm across, on fabric: at 1 mm it is big enough, and sews as a short line.
    scale = scale_to_keep(_dot_change(), Config(), max_scale=5.0)

    assert scale == pytest.approx(1.25, abs=0.01)


def test_no_scale_keeps_a_shape_that_needs_more_than_the_most_allowed():
    assert scale_to_keep(_sliver_change(), Config(), max_scale=3.0) is None
    assert scale_to_keep(_dot_change(), Config(), max_scale=1.0) is None
