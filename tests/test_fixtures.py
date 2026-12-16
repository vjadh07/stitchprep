from pathlib import Path

import pytest
from PIL import Image

FIXTURES = Path(__file__).parent / "fixtures"

EXPECTED = ["logo.png", "lineart.png", "text.png", "gradient.png", "photo.jpg"]


@pytest.mark.parametrize("name", EXPECTED)
def test_fixture_exists_and_loads(name):
    path = FIXTURES / name

    with Image.open(path) as image:
        image.load()
        assert image.mode in {"RGB", "RGBA"}
        assert min(image.size) >= 300


def test_logo_has_a_transparent_background():
    with Image.open(FIXTURES / "logo.png") as image:
        assert image.mode == "RGBA"
        assert image.getpixel((0, 0))[3] == 0
