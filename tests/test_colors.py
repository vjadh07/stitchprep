import dataclasses
import io
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from skimage.color import rgb2lab

from stitchprep.core.colors import quantize
from stitchprep.core.config import Config
from stitchprep.core.io_raster import ArtworkError, Raster, load_raster

RED = (220, 40, 40)
GREEN = (40, 160, 60)
BLUE = (30, 60, 200)
WHITE = (255, 255, 255)
BLACK = (15, 15, 15)

KEEP_BG = Config(remove_background=False)
FIXTURES = Path(__file__).parent / "fixtures"


def _raster(rgb: np.ndarray, opaque: np.ndarray | None = None) -> Raster:
    if opaque is None:
        opaque = np.ones(rgb.shape[:2], dtype=bool)
    return Raster(rgb=rgb.astype(np.uint8), opaque=opaque, px_per_mm=10.0)


def _delta_e(a, b) -> float:
    lab = rgb2lab(np.array([[a, b]], dtype=np.uint8))
    return float(np.linalg.norm(lab[0, 0] - lab[0, 1]))


def _stripes_with_soft_edges() -> np.ndarray:
    """Red | green | blue, with 3 px blended columns between them like real exported art."""
    rgb = np.zeros((200, 300, 3), dtype=float)
    rgb[:, :100] = RED
    rgb[:, 100:200] = GREEN
    rgb[:, 200:] = BLUE
    for start, left, right in [(98, RED, GREEN), (198, GREEN, BLUE)]:
        for i, t in enumerate((0.25, 0.5, 0.75)):
            rgb[:, start + i] = np.array(left) * (1 - t) + np.array(right) * t
    return rgb


def _ring_on_white() -> np.ndarray:
    rgb = np.full((200, 200, 3), WHITE, dtype=float)
    yy, xx = np.mgrid[0:200, 0:200]
    distance = np.hypot(xx - 100, yy - 100)
    rgb[(distance > 40) & (distance < 70)] = BLACK
    return rgb


def test_flat_colors_are_found_without_edge_blends():
    result = quantize(_raster(_stripes_with_soft_edges()), KEEP_BG)

    assert len(result.palette) == 3
    for expected in (RED, GREEN, BLUE):
        assert min(_delta_e(expected, color) for color in result.palette) < 3


def test_edge_blend_pixels_go_to_a_real_color():
    result = quantize(_raster(_stripes_with_soft_edges()), KEEP_BG)

    assert (result.labels >= 0).all()
    assert len(np.unique(result.labels)) == 3


# Two shades of one orange, 9.3 apart: just over the 8.0 that merges near-duplicates.
ORANGE_CORE = (226, 71, 27)
ORANGE_EDGE = (228, 89, 48)


def _strokes_split_in_two() -> np.ndarray:
    """6 px orange strokes on white, each a 2 px core between 2 px edges, like thin
    lettering made bigger. Neither shade has a solid inside, but the stroke does."""
    rgb = np.full((200, 200, 3), WHITE, dtype=float)
    for x in range(20, 180, 16):
        rgb[20:180, x : x + 2] = ORANGE_EDGE
        rgb[20:180, x + 2 : x + 4] = ORANGE_CORE
        rgb[20:180, x + 4 : x + 6] = ORANGE_EDGE
    return rgb


# The gray steps k-means finds on the edges of text.png's black letters. The middle two
# are each other's nearest color, like the two halves of a split color.
EDGE_GRAYS = (60, 103, 145, 204)


def _black_ring_with_stepped_edges() -> np.ndarray:
    """A black ring on white whose edges fade in 2 px gray steps, like blurry art.
    The middle two steps are solid together, but they are still blends."""
    rgb = np.full((200, 200, 3), WHITE, dtype=float)
    yy, xx = np.mgrid[0:200, 0:200]
    distance = np.hypot(xx - 100, yy - 100)
    rgb[(distance > 40) & (distance < 70)] = BLACK
    for i, gray in enumerate(EDGE_GRAYS):
        rgb[(distance >= 70 + 2 * i) & (distance < 72 + 2 * i)] = gray
        rgb[(distance <= 40 - 2 * i) & (distance > 38 - 2 * i)] = gray
    return rgb


def test_a_thin_color_split_in_two_by_k_means_is_kept():
    result = quantize(_raster(_strokes_split_in_two()), KEEP_BG)

    assert len(result.palette) == 2
    orange = min(result.palette, key=lambda color: _delta_e(color, ORANGE_CORE))
    assert _delta_e(orange, ORANGE_CORE) < 8 and _delta_e(orange, ORANGE_EDGE) < 8
    white = result.palette.index(min(result.palette, key=lambda c: _delta_e(c, WHITE)))
    assert not (result.labels[20:180, 20:26] == white).any()


def test_stepped_gray_edges_between_two_colors_stay_blends():
    result = quantize(_raster(_black_ring_with_stepped_edges()), KEEP_BG)

    assert len(result.palette) == 2
    for expected in (BLACK, WHITE):
        assert min(_delta_e(expected, color) for color in result.palette) < 3


def test_thin_lettering_from_small_art_keeps_its_color():
    """text.png made smaller (5 px per mm at 90 mm) and sized back up used to lose its
    orange: k-means split it in two, and each half looked like an edge blend."""
    source = Image.open(FIXTURES / "text.png").convert("RGB")
    small = source.resize((450, 450), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    small.save(out, "PNG")

    config = Config(target_width_mm=90)
    result = quantize(load_raster(out.getvalue(), config), config)

    assert len(result.palette) == 2
    assert min(_delta_e(color, (228, 85, 44)) for color in result.palette) < 8


def _ramp() -> np.ndarray:
    """A smooth color ramp, like a gradient or a photo: no flat colors at all."""
    hue = np.linspace(0, 1, 300)
    rgb = np.stack([hue * 255, (1 - hue) * 255, np.full(300, 128)], axis=-1)
    return np.broadcast_to(rgb, (200, 300, 3))


def test_never_more_than_max_colors():
    result = quantize(_raster(_ramp()), dataclasses.replace(KEEP_BG, max_colors=4))

    assert 2 <= len(result.palette) <= 4
    assert result.labels.max() == len(result.palette) - 1


def _three_stripes() -> np.ndarray:
    """Red, green and blue, from widest to narrowest."""
    rgb = np.zeros((100, 300, 3), dtype=float)
    rgb[:, :150] = RED
    rgb[:, 150:250] = GREEN
    rgb[:, 250:] = BLUE
    return rgb


def test_capping_keeps_colors_from_the_artwork_instead_of_blending_them():
    result = quantize(_raster(_three_stripes()), dataclasses.replace(KEEP_BG, max_colors=2))

    assert len(result.palette) == 2
    for color in result.palette:
        assert min(_delta_e(color, original) for original in (RED, GREEN, BLUE)) < 3


def test_capping_gives_the_smaller_color_the_bigger_ones_thread():
    result = quantize(_raster(_three_stripes()), dataclasses.replace(KEEP_BG, max_colors=1))

    assert len(result.palette) == 1
    assert _delta_e(result.palette[0], RED) < 3


def test_remembers_how_many_colors_the_artwork_had_before_the_cap():
    capped = quantize(_raster(_three_stripes()), dataclasses.replace(KEEP_BG, max_colors=2))
    uncapped = quantize(_raster(_three_stripes()), KEEP_BG)

    assert capped.colors_found == 3
    assert uncapped.colors_found == 3


def test_flat_artwork_is_told_apart_from_a_photo_or_gradient():
    flat = quantize(_raster(_three_stripes()), KEEP_BG)
    smooth = quantize(_raster(_ramp()), KEEP_BG)

    assert flat.is_flat_art
    assert not smooth.is_flat_art


def test_plain_background_is_removed_everywhere_even_inside_shapes():
    result = quantize(_raster(_ring_on_white()), Config())

    assert len(result.palette) == 1
    assert _delta_e(result.palette[0], BLACK) < 3
    assert _delta_e(result.background, WHITE) < 3
    assert result.labels[0, 0] == -1
    assert result.labels[100, 100] == -1  # the hole in the middle of the ring
    assert result.labels[100, 45] == 0  # on the ring


def test_background_is_kept_when_disabled():
    result = quantize(_raster(_ring_on_white()), KEEP_BG)

    assert len(result.palette) == 2
    assert result.background is None
    assert (result.labels >= 0).all()


def test_transparent_pixels_are_never_stitched():
    rgb = np.full((100, 100, 3), RED, dtype=float)
    opaque = np.zeros((100, 100), dtype=bool)
    opaque[20:80, 20:80] = True

    result = quantize(_raster(rgb, opaque), Config())

    assert result.background is None
    assert (result.labels[~opaque] == -1).all()
    assert (result.labels[opaque] == 0).all()


def test_busy_border_means_no_background():
    rng = np.random.default_rng(0)
    rgb = rng.integers(0, 256, size=(120, 120, 3))

    result = quantize(_raster(rgb), Config())

    assert result.background is None


def test_nearly_identical_colors_become_one_thread():
    rgb = np.zeros((100, 200, 3), dtype=float)
    rgb[:, :100] = (200, 30, 30)
    rgb[:, 100:] = (205, 33, 30)

    result = quantize(_raster(rgb), KEEP_BG)

    assert len(result.palette) == 1


def test_palette_is_sorted_by_area_largest_first():
    rgb = np.full((100, 100, 3), BLUE, dtype=float)
    rgb[:20, :20] = RED

    result = quantize(_raster(rgb), KEEP_BG)

    assert _delta_e(result.palette[0], BLUE) < 3
    assert _delta_e(result.palette[1], RED) < 3


def test_same_input_gives_same_output():
    raster = _raster(_stripes_with_soft_edges())

    first = quantize(raster, KEEP_BG)
    second = quantize(raster, KEEP_BG)

    assert first.palette == second.palette
    assert np.array_equal(first.labels, second.labels)


def test_only_background_is_an_error():
    with pytest.raises(ArtworkError, match="background"):
        quantize(_raster(np.full((50, 50, 3), WHITE, dtype=float)), Config())


def test_fully_transparent_is_an_error():
    rgb = np.zeros((50, 50, 3))

    with pytest.raises(ArtworkError, match="transparent"):
        quantize(_raster(rgb, np.zeros((50, 50), dtype=bool)), Config())


def test_labels_are_read_only_ints():
    result = quantize(_raster(_ring_on_white()), Config())

    assert not result.labels.flags.writeable
    assert np.issubdtype(result.labels.dtype, np.integer)
