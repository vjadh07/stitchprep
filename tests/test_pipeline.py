import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from skimage.color import rgb2lab

from stitchprep.core.config import Config
from stitchprep.core.io_raster import ArtworkError
from stitchprep.core.pipeline import prepare
from stitchprep.core.rules import StitchType

FIXTURES = Path(__file__).parent / "fixtures"

# Golden numbers at the default 90 mm. If one of these changes, a stage changed
# behavior: check it on purpose.
GOLDEN_COLORS = {
    "logo.png": 4,
    "lineart.png": 1,
    "text.png": 2,
    "gradient.png": 6,
    "photo.jpg": 6,
}
GOLDEN_STITCH_TYPES = {  # (fill, running stitch)
    "logo.png": (9, 0),
    "lineart.png": (1, 5),
    "text.png": (6, 47),
    "gradient.png": (6, 0),
    "photo.jpg": (21, 0),
}
LOGO_SHAPES_PER_COLOR = [3, 3, 1, 2]
WHITE = (255, 255, 255)
NAVY = (29, 43, 83)


def _delta_e(a, b) -> float:
    lab = rgb2lab(np.array([[a, b]], dtype=np.uint8))
    return float(np.linalg.norm(lab[0, 0] - lab[0, 1]))


def _stitch_counts(result) -> tuple[int, int]:
    counts = Counter(shape.stitch for layer in result.layers for shape in layer.shapes)
    return counts[StitchType.FILL], counts[StitchType.RUNNING]


@pytest.fixture(scope="module")
def results():
    return {name: prepare(FIXTURES / name) for name in GOLDEN_COLORS}


@pytest.mark.parametrize("name, colors", GOLDEN_COLORS.items())
def test_golden_color_counts(results, name, colors):
    assert len(results[name].palette) == colors
    assert len(results[name].layers) == colors


@pytest.mark.parametrize("name, counts", GOLDEN_STITCH_TYPES.items())
def test_golden_stitch_type_counts(results, name, counts):
    assert _stitch_counts(results[name]) == counts


def test_palette_matches_the_layers(results):
    for result in results.values():
        assert result.palette == tuple(layer.color for layer in result.layers)


def test_logo_keeps_its_drawn_colors(results):
    drawn = [NAVY, WHITE, (228, 87, 46), (243, 193, 58)]

    for expected in drawn:
        assert min(_delta_e(expected, c) for c in results["logo.png"].palette) < 3


def test_logo_shape_counts(results):
    assert [len(layer.shapes) for layer in results["logo.png"].layers] == LOGO_SHAPES_PER_COLOR


def test_logo_at_90_mm_needs_no_rule_changes_and_has_satin_candidates(results):
    logo = results["logo.png"]

    assert logo.changes == ()
    assert sum(shape.satin_candidate for layer in logo.layers for shape in layer.shapes) == 4


def test_lineart_hairlines_become_running_stitches_and_the_ring_stays_a_fill(results):
    [layer] = results["lineart.png"].layers
    fills = [shape for shape in layer.shapes if shape.stitch is StitchType.FILL]

    [ring] = fills
    assert ring.satin_candidate
    assert results["lineart.png"].changes == ()


def test_text_big_letters_fill_and_small_letters_run(results):
    black, red = results["text.png"].layers

    black_fills = [shape for shape in black.shapes if shape.stitch is StitchType.FILL]
    assert len(black_fills) == 6  # S T I T C H
    assert all(shape.stitch is StitchType.RUNNING for shape in red.shapes)


def test_text_crumbs_too_small_to_stitch_are_removed_and_reported(results):
    changes = results["text.png"].changes

    assert len(changes) == 3
    assert all(c.action == "removed" and c.reason == "too small" for c in changes)


def test_gradient_slivers_merge_into_neighboring_bands(results):
    changes = results["gradient.png"].changes

    assert len(changes) == 12
    assert all(change.action == "merged" for change in changes)


def test_logo_white_ring_merges_into_navy_when_too_thin():
    result = prepare(FIXTURES / "logo.png", Config(target_width_mm=60.0))

    assert len(result.changes) == 2
    for change in result.changes:
        assert change.reason == "too thin"
        assert _delta_e(change.color, WHITE) < 3
        assert _delta_e(change.merged_into, NAVY) < 3


def test_text_shrunk_to_50_mm_is_all_running_stitch():
    result = prepare(FIXTURES / "text.png", Config(target_width_mm=50.0))

    assert _stitch_counts(result)[0] == 0


@pytest.mark.parametrize(
    "name, background",
    [("logo.png", None), ("lineart.png", WHITE), ("text.png", (250, 246, 238))],
)
def test_background_detection(results, name, background):
    found = results[name].background
    if background is None:
        assert found is None
    else:
        assert _delta_e(found, background) < 3


def test_lineart_specks_are_removed_and_reported(results):
    specks = [r for r in results["lineart.png"].removals if r.reason == "speck"]

    assert len(specks) == 12


@pytest.mark.parametrize("name, height", [("logo.png", 90.0), ("photo.jpg", 60.0)])
def test_svg_is_at_physical_size(results, name, height):
    root = ET.fromstring(results[name].svg.encode())

    assert root.get("width") == "90mm"
    assert root.get("height") == f"{height:g}mm"
    assert results[name].width_mm == pytest.approx(90.0)
    assert results[name].height_mm == pytest.approx(height)


def test_bytes_and_path_give_the_same_result():
    from_path = prepare(FIXTURES / "logo.png")
    from_bytes = prepare((FIXTURES / "logo.png").read_bytes())

    assert from_path.svg == from_bytes.svg


def test_settings_are_respected():
    result = prepare(FIXTURES / "logo.png", Config(target_width_mm=50.0, max_colors=2))

    assert result.width_mm == pytest.approx(50.0)
    assert len(result.palette) <= 2


def test_design_too_tall_for_the_hoop_is_an_error(tmp_path):
    tall = tmp_path / "tall.png"
    Image.new("RGB", (100, 300), "black").save(tall)

    with pytest.raises(ArtworkError, match="hoop"):
        prepare(tall)
