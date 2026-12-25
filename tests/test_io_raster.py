import io

import numpy as np
import pytest
from PIL import Image

from stitchprep.core.config import Config
from stitchprep.core.io_raster import ArtworkError, load_raster, load_working_copy


def _encode(image: Image.Image, fmt: str = "PNG", **options) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format=fmt, **options)
    return buffer.getvalue()


def test_resizes_to_target_width_at_working_resolution():
    art = _encode(Image.new("RGB", (200, 100), "red"))

    raster = load_raster(art, Config(target_width_mm=90.0))

    assert raster.rgb.shape == (450, 900, 3)
    assert raster.width_mm == pytest.approx(90.0)
    assert raster.height_mm == pytest.approx(45.0)


def test_small_artwork_is_scaled_up():
    art = _encode(Image.new("RGB", (30, 30), "blue"))

    raster = load_raster(art, Config(target_width_mm=50.0))

    assert raster.rgb.shape == (500, 500, 3)


def test_accepts_a_file_path(tmp_path):
    path = tmp_path / "art.png"
    Image.new("RGB", (100, 100), "green").save(path)

    raster = load_raster(path, Config())

    assert raster.rgb.shape == (900, 900, 3)


def test_transparent_pixels_are_not_opaque():
    image = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
    image.paste((255, 0, 0, 255), (50, 0, 100, 100))

    raster = load_raster(_encode(image), Config())

    assert not raster.opaque[:, :400].any()
    assert raster.opaque[:, 500:].all()


def test_jpg_is_fully_opaque():
    art = _encode(Image.new("RGB", (100, 100), "white"), "JPEG")

    raster = load_raster(art, Config())

    assert raster.opaque.all()


def test_resizing_does_not_darken_edges_next_to_transparency():
    image = Image.new("RGBA", (40, 40), (0, 0, 0, 0))
    image.paste((255, 0, 0, 255), (10, 10, 30, 30))

    raster = load_raster(_encode(image), Config())

    edge_colors = raster.rgb[raster.opaque]
    assert edge_colors[:, 0].min() > 200
    assert edge_colors[:, 1].max() < 60


def test_design_taller_than_the_hoop_is_an_error():
    art = _encode(Image.new("RGB", (100, 300), "white"))

    with pytest.raises(ArtworkError, match="hoop"):
        load_raster(art, Config(target_width_mm=90.0, hoop_height_mm=100.0))


def test_phone_photo_rotation_is_applied():
    image = Image.new("RGB", (200, 100), "white")
    exif = image.getexif()
    exif[0x0112] = 6  # stored sideways, display rotated 90 degrees
    art = _encode(image, "JPEG", exif=exif)

    raster = load_raster(art, Config(target_width_mm=40.0))

    assert raster.rgb.shape == (800, 400, 3)


@pytest.mark.parametrize("fmt, name", [("GIF", "GIF"), ("BMP", "BMP")])
def test_unsupported_format_is_an_error(fmt, name):
    art = _encode(Image.new("RGB", (50, 50), "white"), fmt)

    with pytest.raises(ArtworkError, match=name):
        load_raster(art, Config())


def test_garbage_bytes_are_an_error():
    with pytest.raises(ArtworkError, match="PNG or JPG"):
        load_raster(b"definitely not an image", Config())


def test_missing_file_is_an_error(tmp_path):
    with pytest.raises(ArtworkError, match="not found"):
        load_raster(tmp_path / "nope.png", Config())


def test_huge_working_size_is_an_error():
    art = _encode(Image.new("RGB", (50, 50), "white"))

    with pytest.raises(ArtworkError, match="px_per_mm"):
        load_raster(art, Config(px_per_mm=1000.0))


def test_arrays_are_read_only():
    raster = load_raster(_encode(Image.new("RGB", (50, 50), "white")), Config())

    assert not raster.rgb.flags.writeable
    assert not raster.opaque.flags.writeable
    assert raster.rgb.dtype == np.uint8
    assert raster.opaque.dtype == bool


def test_artwork_error_is_a_value_error():
    assert issubclass(ArtworkError, ValueError)


# The working copy, for a quick look at the art


def _sideways_jpg(width_px: int, height_px: int) -> bytes:
    image = Image.new("RGB", (width_px, height_px), "white")
    image.paste((200, 0, 0), (0, 0, width_px // 2, height_px))  # left half red
    exif = image.getexif()
    exif[0x0112] = 6  # stored sideways, shown turned 90 degrees clockwise
    return _encode(image, "JPEG", exif=exif)


def test_working_copy_of_big_art_is_made_smaller_and_keeps_its_shape():
    art = _encode(Image.new("RGB", (2000, 1000), "red"))

    copy, art_size = load_working_copy(art, max_pixels=200_000)

    height, width = copy.opaque.shape
    assert width * height <= 200_000
    assert width / height == pytest.approx(2.0, abs=0.01)
    assert art_size == (2000, 1000)


def test_working_copy_of_small_art_is_never_made_bigger():
    art = _encode(Image.new("RGB", (120, 80), "red"))

    copy, art_size = load_working_copy(art, max_pixels=1_000_000)

    assert copy.rgb.shape == (80, 120, 3)
    assert art_size == (120, 80)


def test_working_copy_of_a_sideways_photo_is_upright():
    art = _sideways_jpg(1600, 800)  # stored wide, shown tall

    copy, art_size = load_working_copy(art, max_pixels=100_000)

    assert art_size == (800, 1600)
    height, width = copy.opaque.shape
    assert height > width
    # Turned clockwise, the stored left half (red) is now the top half.
    assert copy.rgb[height // 4, width // 2, 0] > 150
    assert copy.rgb[height // 4, width // 2, 1] < 80
    assert copy.rgb[3 * height // 4, width // 2, 1] > 200


def test_working_copy_keeps_transparency():
    image = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
    image.paste((0, 0, 255, 255), (0, 0, 50, 100))

    copy, _ = load_working_copy(_encode(image), max_pixels=1_000_000)

    assert copy.opaque[:, :45].all()
    assert not copy.opaque[:, 55:].any()


def test_working_copy_arrays_are_read_only():
    copy, _ = load_working_copy(_encode(Image.new("RGB", (50, 50), "red")), max_pixels=10_000)

    assert not copy.rgb.flags.writeable
    assert not copy.opaque.flags.writeable


def test_working_copy_of_a_broken_file_is_an_artwork_error():
    whole = _encode(Image.effect_noise((400, 400), 60).convert("RGB"))

    with pytest.raises(ArtworkError, match="Could not read"):
        load_working_copy(whole[: len(whole) // 2], max_pixels=10_000)
