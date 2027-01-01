import dataclasses
import math

import pytest

from stitchprep.core.config import Config, ConfigError, hoop_problem

POSITIVE_FIELDS = [
    "target_width_mm",
    "hoop_width_mm",
    "hoop_height_mm",
    "min_feature_mm",
    "fill_inset_mm",
    "running_max_width_mm",
    "satin_max_width_mm",
    "px_per_mm",
    "speck_area_mm2",
    "color_merge_delta_e",
    "simplify_mm",
    "fill_row_spacing_mm",
    "fill_stitch_length_mm",
    "fill_underlay_inset_mm",
    "running_stitch_length_mm",
    "trim_jump_mm",
]


def test_defaults_match_the_spec():
    config = Config()

    assert config.target_width_mm == 90.0
    assert config.hoop_width_mm == 100.0
    assert config.hoop_height_mm == 100.0
    assert config.max_colors == 6
    assert config.min_feature_mm == 1.0
    assert config.fill_inset_mm == 0.5
    assert config.running_max_width_mm == 1.5
    assert config.satin_max_width_mm == 7.0


def test_m1_defaults():
    config = Config()

    assert config.px_per_mm == 10.0
    assert config.remove_background is True
    assert config.speck_area_mm2 == 0.25
    assert config.color_merge_delta_e == 8.0
    assert config.simplify_mm == 0.1


def test_m3_stitch_defaults():
    config = Config()

    assert config.fill_row_spacing_mm == 0.4
    assert config.fill_stitch_length_mm == 4.0
    assert config.fill_underlay is True
    assert config.fill_underlay_inset_mm == 0.4
    assert config.running_stitch_length_mm == 2.0


def test_lines_over_a_fill_are_a_triple_run_by_default():
    assert Config().drawn_line_repeats == 1


@pytest.mark.parametrize("bad_repeats", [-1, 1.5, True, "1", None])
def test_drawn_line_repeats_must_be_a_whole_number_of_at_least_zero(bad_repeats):
    with pytest.raises(ConfigError, match="drawn_line_repeats"):
        Config(drawn_line_repeats=bad_repeats)


def test_drawn_lines_can_be_sewn_once():
    assert Config(drawn_line_repeats=0).drawn_line_repeats == 0


def test_m4_defaults():
    config = Config()

    assert config.trim_jump_mm == 1.0
    assert config.thread_chart is None


def test_thread_chart_must_be_a_path():
    assert Config(thread_chart="threads.gpl").thread_chart == "threads.gpl"

    with pytest.raises(ConfigError, match="thread_chart"):
        Config(thread_chart=42)


def test_config_cannot_be_changed_after_creation():
    config = Config()

    with pytest.raises(dataclasses.FrozenInstanceError):
        config.max_colors = 3


def test_replace_makes_a_new_config_and_keeps_the_old_one():
    original = Config()

    changed = dataclasses.replace(original, max_colors=3)

    assert changed.max_colors == 3
    assert original.max_colors == 6


@pytest.mark.parametrize("field", POSITIVE_FIELDS)
@pytest.mark.parametrize("bad_value", [0.0, -5.0, math.nan, math.inf, "10", None, True])
def test_numbers_must_be_positive_and_finite(field, bad_value):
    with pytest.raises(ConfigError, match=field):
        Config(**{field: bad_value})


@pytest.mark.parametrize("bad_colors", [0, -1, 2.5, True])
def test_max_colors_must_be_a_whole_number_of_at_least_one(bad_colors):
    with pytest.raises(ConfigError, match="max_colors"):
        Config(max_colors=bad_colors)


def test_one_color_is_allowed():
    assert Config(max_colors=1).max_colors == 1


@pytest.mark.parametrize("field", ["remove_background", "fill_underlay"])
@pytest.mark.parametrize("bad_flag", [1, "yes", None])
def test_switches_must_be_real_bools(field, bad_flag):
    with pytest.raises(ConfigError, match=field):
        Config(**{field: bad_flag})


def test_design_wider_than_the_hoop_is_an_error():
    with pytest.raises(ConfigError, match="hoop"):
        Config(target_width_mm=120.0, hoop_width_mm=100.0)


def test_design_exactly_as_wide_as_the_hoop_is_allowed():
    assert Config(target_width_mm=100.0, hoop_width_mm=100.0).target_width_mm == 100.0


def test_a_design_inside_the_hoop_has_no_hoop_problem():
    assert hoop_problem(100.0, 100.0, (100.0, 100.0)) is None


def test_hoop_problem_says_when_a_design_is_too_wide():
    assert hoop_problem(120.0, 50.0, (100.0, 100.0)) == (
        "Design width 120 mm is wider than the 100 mm hoop. "
        "Lower the width or use a bigger hoop."
    )


def test_hoop_problem_says_when_a_design_is_too_tall():
    assert hoop_problem(90.0, 130.04, (100.0, 100.0)) == (
        "At 90 mm wide this design is 130.0 mm tall, taller than the 100 mm hoop. "
        "Lower the width or use a bigger hoop."
    )


def test_hoop_problem_checks_only_the_width_when_the_height_is_not_known():
    assert hoop_problem(90.0, None, (100.0, 50.0)) is None


def test_the_config_error_for_a_wide_design_is_the_hoop_problem():
    with pytest.raises(ConfigError) as error:
        Config(target_width_mm=120.0, hoop_width_mm=100.0)

    assert str(error.value) == hoop_problem(120.0, None, (100.0, 100.0))


def test_running_stitch_limit_must_be_below_satin_limit():
    with pytest.raises(ConfigError, match="running_max_width_mm"):
        Config(running_max_width_mm=7.0, satin_max_width_mm=7.0)


def test_min_feature_cannot_exceed_running_stitch_limit():
    with pytest.raises(ConfigError, match="min_feature_mm"):
        Config(min_feature_mm=2.0, running_max_width_mm=1.5)


def test_underlay_inset_must_be_smaller_than_the_fill_test_inset():
    # Every fill survives the fill_inset_mm test, so a smaller underlay inset always
    # leaves some underlay. An equal or bigger one could wipe it out.
    with pytest.raises(ConfigError, match="fill_underlay_inset_mm"):
        Config(fill_underlay_inset_mm=0.5, fill_inset_mm=0.5)


def test_config_error_is_a_value_error():
    assert issubclass(ConfigError, ValueError)
