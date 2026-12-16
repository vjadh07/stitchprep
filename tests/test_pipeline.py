import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from skimage.color import rgb2lab

from stitchprep.core.config import Config
from stitchprep.core.io_raster import ArtworkError
from stitchprep.core.pipeline import prepare

FIXTURES = Path(__file__).parent / "fixtures"

# Golden numbers. If one of these changes, a stage changed behavior: check it on purpose.
GOLDEN_COLORS = {
    "logo.png": 4,
    "lineart.png": 1,
    "text.png": 2,
    "gradient.png": 6,
    "photo.jpg": 6,
}
LOGO_SHAPES_PER_COLOR = [3, 3, 1, 2]


def _delta_e(a, b) -> float:
    lab = rgb2lab(np.array([[a, b]], dtype=np.uint8))
    return float(np.linalg.norm(lab[0, 0] - lab[0, 1]))


@pytest.fixture(scope="module")
def results():
    return {name: prepare(FIXTURES / name) for name in GOLDEN_COLORS}


@pytest.mark.parametrize("name, colors", GOLDEN_COLORS.items())
def test_golden_color_counts(results, name, colors):
    assert len(results[name].palette) == colors
    assert len(results[name].layers) == colors


def test_logo_keeps_its_drawn_colors(results):
    drawn = [(29, 43, 83), (255, 255, 255), (228, 87, 46), (243, 193, 58)]

    for expected in drawn:
        assert min(_delta_e(expected, c) for c in results["logo.png"].palette) < 3


def test_logo_shape_counts(results):
    assert [len(layer.shapes) for layer in results["logo.png"].layers] == LOGO_SHAPES_PER_COLOR


@pytest.mark.parametrize(
    "name, background",
    [("logo.png", None), ("lineart.png", (255, 255, 255)), ("text.png", (250, 246, 238))],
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
