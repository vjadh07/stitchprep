import dataclasses
import math

import pytest
from shapely import affinity
from shapely.geometry import MultiLineString, Polygon, box

from stitchprep.core.config import Config
from stitchprep.core.params import (
    FillParams,
    RunningParams,
    assign_params,
    fill_angle,
    underlay_angle,
)
from stitchprep.core.rules import Shape, StitchLayer, StitchType

# Page coordinates: y points down, like SVG. A bar drawn up and to the right has a
# positive angle, the way Ink/Stitch reads angles (counter-clockwise on the page).
WIDE_BAR = box(10, 10, 40, 14)
TALL_BAR = box(10, 10, 14, 40)


def _tilted(degrees_on_page: float) -> Polygon:
    # Shapely rotates counter-clockwise in y-up math, which is clockwise on a y-down
    # page, so flip the sign to tilt the bar counter-clockwise as seen on the page.
    return affinity.rotate(WIDE_BAR, -degrees_on_page, origin="center")


def _fill(area: Polygon) -> Shape:
    return Shape(StitchType.FILL, area, None, 4.0, 30.0, False)


def _running() -> Shape:
    line = MultiLineString([[(10, 50), (40, 50)]])
    return Shape(StitchType.RUNNING, box(10, 49.8, 40, 50.2), line, 0.4, 30.0, False)


def test_wide_bar_rows_run_horizontally():
    assert fill_angle(WIDE_BAR) == 0


def test_tall_bar_rows_run_vertically():
    assert fill_angle(TALL_BAR) == 90


@pytest.mark.parametrize("tilt", [30, -30, 60, -60, 15])
def test_rows_follow_the_long_axis_on_the_page(tilt):
    assert fill_angle(_tilted(tilt)) == tilt


@pytest.mark.parametrize("tilt", [0, 37, 89, 90, -45, 120, 179])
def test_angles_stay_between_minus_90_and_90(tilt):
    angle = fill_angle(_tilted(tilt))

    assert -90 < angle <= 90


def test_angles_are_whole_degrees():
    angle = fill_angle(_tilted(12.4))

    assert angle == 12
    assert isinstance(angle, int)


def test_square_gets_a_valid_angle():
    assert -90 < fill_angle(box(0, 0, 10, 10)) <= 90


@pytest.mark.parametrize("fill, expected", [(0, 90), (30, -60), (-30, 60), (90, 0), (-60, 30)])
def test_underlay_runs_at_right_angles_to_the_fill(fill, expected):
    assert underlay_angle(fill) == expected


def test_fills_get_fill_settings_from_the_config():
    config = Config()
    [layer] = assign_params((StitchLayer((0, 0, 0), (_fill(_tilted(30)),)),), config)

    params = layer.shapes[0].params
    assert params == FillParams(
        angle_deg=30,
        row_spacing_mm=config.fill_row_spacing_mm,
        stitch_length_mm=config.fill_stitch_length_mm,
        underlay=config.fill_underlay,
        underlay_angle_deg=-60,
        underlay_inset_mm=config.fill_underlay_inset_mm,
    )


def test_running_stitches_get_a_stitch_length_and_a_route():
    config = Config(running_stitch_length_mm=1.8)
    [layer] = assign_params((StitchLayer((0, 0, 0), (_running(),)),), config)

    params = layer.shapes[0].params
    assert isinstance(params, RunningParams)
    assert params.stitch_length_mm == 1.8
    assert params.route.equals(layer.shapes[0].centerline)


def test_a_line_sewn_over_a_fill_is_a_triple_run():
    over_navy = dataclasses.replace(_running(), over=(29, 43, 83))
    [layer] = assign_params((StitchLayer((0, 0, 0), (over_navy, _running())),), Config())

    assert [shape.params.bean_repeats for shape in layer.shapes] == [1, 0]


def test_lines_over_a_fill_can_be_sewn_once():
    over_navy = dataclasses.replace(_running(), over=(29, 43, 83))
    config = Config(drawn_line_repeats=0)

    [layer] = assign_params((StitchLayer((0, 0, 0), (over_navy,)),), config)

    assert layer.shapes[0].params.bean_repeats == 0


def test_branching_running_stitch_gets_one_continuous_route():
    lines = MultiLineString([[(0, 0), (5, 0)], [(5, 0), (10, 0)], [(5, 0), (5, 3)]])
    shape = Shape(StitchType.RUNNING, box(0, -0.2, 10, 3), lines, 0.4, 10.0, False)

    [layer] = assign_params((StitchLayer((0, 0, 0), (shape,)),), Config())

    assert len(layer.shapes[0].params.route.geoms) == 1


def test_underlay_can_be_switched_off():
    layers = (StitchLayer((0, 0, 0), (_fill(WIDE_BAR),)),)

    [layer] = assign_params(layers, Config(fill_underlay=False))

    assert layer.shapes[0].params.underlay is False


def test_assigning_params_keeps_the_original_layers_unchanged():
    original = (StitchLayer((1, 2, 3), (_fill(WIDE_BAR), _running())),)

    planned = assign_params(original, Config())

    assert all(shape.params is None for shape in original[0].shapes)
    assert planned[0].color == (1, 2, 3)
    assert [s.stitch for s in planned[0].shapes] == [StitchType.FILL, StitchType.RUNNING]
    assert [s.area for s in planned[0].shapes] == [s.area for s in original[0].shapes]


def test_params_cannot_be_changed_after_creation():
    params = RunningParams(stitch_length_mm=2.0, route=MultiLineString([[(0, 0), (1, 0)]]))

    with pytest.raises(dataclasses.FrozenInstanceError):
        params.stitch_length_mm = 3.0


def test_angle_math_matches_ink_stitch_direction():
    # Ink/Stitch lays rows along (cos a, -sin a) in page coordinates. A bar tilted
    # by our angle must point the same way.
    bar = _tilted(25)
    angle = math.radians(fill_angle(bar))
    direction = (math.cos(angle), -math.sin(angle))
    long_side = affinity.rotate(
        MultiLineString([[(0, 0), (1, 0)]]), -25, origin=(0, 0)
    ).geoms[0].coords[1]

    assert direction == pytest.approx(long_side, abs=0.02)
