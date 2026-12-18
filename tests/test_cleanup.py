import numpy as np
import pytest

from stitchprep.core.cleanup import remove_specks
from stitchprep.core.colors import Quantized
from stitchprep.core.config import Config
from stitchprep.core.io_raster import ArtworkError

BLUE, RED, GREEN = (30, 60, 200), (220, 40, 40), (40, 160, 60)

# At 10 px per mm the default speck limit (0.25 mm2) is 25 pixels.
CONFIG = Config()


def _quantized(labels: np.ndarray, palette=(BLUE, RED)) -> Quantized:
    return Quantized(
        labels=labels,
        palette=palette,
        background=None,
        px_per_mm=10.0,
        colors_found=len(palette),
        is_flat_art=True,
    )


def test_small_speck_is_absorbed_by_the_color_around_it():
    labels = np.zeros((100, 100), dtype=np.int16)
    labels[50:53, 50:53] = 1  # 9 px red speck inside blue
    labels[10:30, 10:30] = 1  # 400 px red block that should stay

    cleaned, removals = remove_specks(_quantized(labels), CONFIG)

    assert cleaned.labels[51, 51] == 0
    assert (cleaned.labels[10:30, 10:30] == 1).all()
    assert len(removals) == 1
    assert removals[0].label == 1
    assert removals[0].area_mm2 == pytest.approx(0.09)
    assert removals[0].center_mm == pytest.approx((5.15, 5.15))
    assert removals[0].reason == "speck"


def test_pinhole_in_a_shape_is_filled():
    labels = np.full((100, 100), -1, dtype=np.int16)
    labels[20:80, 20:80] = 0
    labels[50, 50] = -1  # one unstitched pixel inside the shape

    cleaned, removals = remove_specks(_quantized(labels, (BLUE,)), CONFIG)

    assert cleaned.labels[50, 50] == 0
    assert cleaned.labels[0, 0] == -1
    assert [r.label for r in removals] == [-1]


def test_long_thin_diagonal_line_is_not_a_speck():
    labels = np.zeros((120, 120), dtype=np.int16)
    for i in range(10, 110):
        labels[i, i] = 1  # 1 px wide, only touching corner to corner

    cleaned, removals = remove_specks(_quantized(labels), CONFIG)

    assert removals == ()
    assert (np.diag(cleaned.labels)[10:110] == 1).all()


def test_color_that_was_only_specks_leaves_the_palette():
    labels = np.zeros((100, 100), dtype=np.int16)
    labels[5:7, 5:7] = 1  # the only red
    labels[60:90, 60:90] = 2  # green block

    cleaned, _ = remove_specks(_quantized(labels, (BLUE, RED, GREEN)), CONFIG)

    assert cleaned.palette == (BLUE, GREEN)
    assert (cleaned.labels[60:90, 60:90] == 1).all()
    assert set(np.unique(cleaned.labels)) == {0, 1}


def test_input_is_not_changed_and_output_is_read_only():
    labels = np.zeros((100, 100), dtype=np.int16)
    labels[50:52, 50:52] = 1
    original = labels.copy()

    cleaned, _ = remove_specks(_quantized(labels), CONFIG)

    assert np.array_equal(labels, original)
    assert not cleaned.labels.flags.writeable


def test_nothing_left_after_cleanup_is_an_error():
    labels = np.full((100, 100), -1, dtype=np.int16)
    labels[50:52, 50:52] = 0

    with pytest.raises(ArtworkError, match="Nothing"):
        remove_specks(_quantized(labels, (BLUE,)), CONFIG)
