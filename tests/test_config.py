import dataclasses
import math

import pytest

from stitchprep.core.config import Config, ConfigError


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


def test_config_cannot_be_changed_after_creation():
    config = Config()

    with pytest.raises(dataclasses.FrozenInstanceError):
        config.max_colors = 3


def test_replace_makes_a_new_config_and_keeps_the_old_one():
    original = Config()

    changed = dataclasses.replace(original, max_colors=3)

    assert changed.max_colors == 3
    assert original.max_colors == 6


@pytest.mark.parametrize(
    "field",
    [
        "target_width_mm",
        "hoop_width_mm",
        "hoop_height_mm",
        "min_feature_mm",
        "fill_inset_mm",
        "running_max_width_mm",
        "satin_max_width_mm",
    ],
)
@pytest.mark.parametrize("bad_value", [0.0, -5.0, math.nan, math.inf])
def test_lengths_must_be_positive_and_finite(field, bad_value):
    with pytest.raises(ConfigError, match=field):
        Config(**{field: bad_value})


@pytest.mark.parametrize("bad_colors", [0, -1, 2.5, True])
def test_max_colors_must_be_a_whole_number_of_at_least_one(bad_colors):
    with pytest.raises(ConfigError, match="max_colors"):
        Config(max_colors=bad_colors)


def test_one_color_is_allowed():
    assert Config(max_colors=1).max_colors == 1


def test_design_wider_than_the_hoop_is_an_error():
    with pytest.raises(ConfigError, match="hoop"):
        Config(target_width_mm=120.0, hoop_width_mm=100.0)


def test_design_exactly_as_wide_as_the_hoop_is_allowed():
    assert Config(target_width_mm=100.0, hoop_width_mm=100.0).target_width_mm == 100.0


def test_running_stitch_limit_must_be_below_satin_limit():
    with pytest.raises(ConfigError, match="running_max_width_mm"):
        Config(running_max_width_mm=7.0, satin_max_width_mm=7.0)


def test_min_feature_cannot_exceed_running_stitch_limit():
    with pytest.raises(ConfigError, match="min_feature_mm"):
        Config(min_feature_mm=2.0, running_max_width_mm=1.5)


def test_config_error_is_a_value_error():
    assert issubclass(ConfigError, ValueError)
