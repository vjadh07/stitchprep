import io

import pytest
from PIL import Image

from stitchprep.core.config import ConfigError
from stitchprep.core.garment import (
    FABRICS,
    MIN_WIDTH_MM,
    PLACEMENTS,
    PlacementError,
    choose_size,
    find_fabric,
    find_placement,
    size_for_placement,
    widest_width,
)
from stitchprep.core.io_raster import ArtworkError, artwork_size

SQUARE = (800, 800)


def width(name: str, size: tuple[int, int]) -> float:
    return size_for_placement(name, size).width_mm


def test_every_placement_fits_its_hoop() -> None:
    for placement in PLACEMENTS.values():
        hoop_width, hoop_height = placement.hoop_mm
        assert placement.default_width_mm <= placement.max_width_mm <= hoop_width
        assert placement.max_height_mm <= hoop_height


def test_placements_are_the_five_agreed_ones() -> None:
    assert tuple(PLACEMENTS) == ("left_chest", "sleeve", "cap_front", "full_front", "full_back")


def test_placement_sizes_are_floats_like_every_other_length() -> None:
    # A report keeps the hoop as given: 100 and 100.0 would write different JSON.
    for placement in PLACEMENTS.values():
        sizes = (placement.default_width_mm, placement.max_width_mm, placement.max_height_mm)
        assert all(isinstance(size, float) for size in (*sizes, *placement.hoop_mm))


def test_placements_cannot_be_changed() -> None:
    with pytest.raises(TypeError):
        PLACEMENTS["left_chest"] = PLACEMENTS["sleeve"]  # type: ignore[index]


def test_square_art_gets_the_default_width() -> None:
    assert width("left_chest", SQUARE) == 90
    assert width("sleeve", SQUARE) == 75
    assert width("full_back", SQUARE) == 250


def test_tall_art_shrinks_until_its_height_fits() -> None:
    # Twice as tall as wide: a left chest is 100 mm tall at most, so 50 mm wide.
    assert width("left_chest", (400, 800)) == 50
    # A full back is 305 mm tall at most: 152.5 mm wide, rounded down to stay inside.
    assert width("full_back", (400, 800)) == 152


def test_a_cap_front_is_short() -> None:
    assert width("cap_front", (800, 200)) == 100  # 25 mm tall, fits as is
    assert width("cap_front", SQUARE) == 57  # 57 mm is the most a cap front takes


def test_width_never_passes_the_max_width() -> None:
    for name, placement in PLACEMENTS.items():
        assert width(name, (4000, 100)) <= placement.max_width_mm


def test_sizing_gives_the_hoop_height_and_reason() -> None:
    sizing = size_for_placement("full_front", SQUARE)

    assert sizing.placement is PLACEMENTS["full_front"]
    assert sizing.width_mm == 152
    assert sizing.height_mm == 152
    assert sizing.hoop_mm == (298, 380)
    assert sizing.shrunk is True
    assert sizing.reason == (
        "Width cut to 152 mm so the design is no taller than a full front's 152 mm."
    )


def test_sizing_at_the_default_width_says_so() -> None:
    sizing = size_for_placement("left_chest", (900, 450))

    assert (sizing.width_mm, sizing.height_mm, sizing.shrunk) == (90, 45, False)
    assert sizing.reason == "90 mm wide, the usual width for a left chest."


def test_height_is_rounded_to_a_tenth_of_a_millimetre() -> None:
    assert size_for_placement("left_chest", (300, 100)).height_mm == 30.0
    assert size_for_placement("left_chest", (700, 300)).height_mm == 38.6


def test_art_too_tall_for_a_placement_is_a_plain_error() -> None:
    with pytest.raises(PlacementError) as caught:
        width("cap_front", (100, 1000))
    message = str(caught.value)
    assert "cap front" in message
    assert f"{MIN_WIDTH_MM:g} mm" in message
    assert "57 mm" in message


def test_a_placement_error_is_a_config_error() -> None:
    assert issubclass(PlacementError, ConfigError)


def test_an_unknown_placement_names_the_choices() -> None:
    with pytest.raises(PlacementError) as caught:
        width("pocket", SQUARE)
    assert "left_chest" in str(caught.value)


@pytest.mark.parametrize("size", [(0, 100), (100, 0), (-5, 10)])
def test_art_with_no_size_is_refused(size: tuple[int, int]) -> None:
    with pytest.raises(PlacementError):
        size_for_placement("left_chest", size)


def test_fabrics_are_the_fixed_list() -> None:
    assert tuple(FABRICS) == ("knit", "fleece", "woven")
    for fabric in FABRICS.values():
        assert fabric.label and fabric.examples


def test_find_placement_gives_the_placement_by_name() -> None:
    assert find_placement("sleeve") is PLACEMENTS["sleeve"]


def test_find_fabric_gives_the_fabric_by_name() -> None:
    assert find_fabric("fleece") is FABRICS["fleece"]


def test_an_unknown_fabric_names_the_choices() -> None:
    with pytest.raises(ConfigError) as caught:
        find_fabric("silk")
    assert str(caught.value) == (
        "There is no fabric called 'silk'. Choose one of: knit, fleece, woven."
    )


def _png(width_px: int, height_px: int) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width_px, height_px), "white").save(buffer, "PNG")
    return buffer.getvalue()


def _jpg(width_px: int, height_px: int, orientation: int) -> bytes:
    exif = Image.Exif()
    exif[0x0112] = orientation
    buffer = io.BytesIO()
    Image.new("RGB", (width_px, height_px), "white").save(buffer, "JPEG", exif=exif)
    return buffer.getvalue()


def test_artwork_size_reads_the_pixel_size() -> None:
    assert artwork_size(_png(300, 120)) == (300, 120)


def test_artwork_size_follows_the_photo_rotation() -> None:
    # Orientation 6: a phone photo saved sideways. It shows 120 wide and 300 tall.
    assert artwork_size(_jpg(300, 120, orientation=6)) == (120, 300)
    assert artwork_size(_jpg(300, 120, orientation=1)) == (300, 120)


def test_artwork_size_reads_a_path(tmp_path) -> None:
    path = tmp_path / "art.png"
    path.write_bytes(_png(40, 30))
    assert artwork_size(path) == (40, 30)


def test_artwork_size_refuses_a_file_that_is_not_art() -> None:
    with pytest.raises(ArtworkError):
        artwork_size(b"not an image")


# choose_size: what was given, else the placement's, else the defaults


def test_with_nothing_given_the_defaults_are_used() -> None:
    chosen = choose_size(SQUARE)
    assert (chosen.width_mm, chosen.hoop_mm, chosen.placement, chosen.reason) == (
        90,
        (100, 100),
        None,
        None,
    )


def test_a_placement_picks_the_width_and_hoop_and_says_why() -> None:
    chosen = choose_size(SQUARE, placement="full_front")
    assert (chosen.width_mm, chosen.hoop_mm) == (152, (298, 380))
    assert chosen.placement is PLACEMENTS["full_front"]
    assert chosen.reason is not None and chosen.reason.startswith("Width cut to 152 mm")


def test_a_given_width_wins_and_the_placement_still_gives_the_hoop() -> None:
    chosen = choose_size(SQUARE, placement="full_front", width_mm=120)
    assert (chosen.width_mm, chosen.hoop_mm, chosen.reason) == (120, (298, 380), None)


def test_a_given_hoop_wins_and_the_placement_still_gives_the_width() -> None:
    chosen = choose_size(SQUARE, placement="left_chest", hoop_mm=(130, 180))
    assert (chosen.width_mm, chosen.hoop_mm) == (90, (130, 180))


def test_width_and_hoop_without_a_placement_are_used_as_given() -> None:
    chosen = choose_size(SQUARE, width_mm=60, hoop_mm=(130, 180))
    assert (chosen.width_mm, chosen.hoop_mm, chosen.placement) == (60, (130, 180), None)


def test_a_given_width_skips_the_placement_size_check() -> None:
    # Too tall for a cap front at any width it would pick, but the width was asked for.
    chosen = choose_size((100, 1000), placement="cap_front", width_mm=12)
    assert chosen.width_mm == 12


def test_an_unknown_placement_is_refused_even_with_a_width() -> None:
    with pytest.raises(PlacementError):
        choose_size(SQUARE, placement="pocket", width_mm=50)


def test_every_fabric_has_stabilizer_advice() -> None:
    for fabric in FABRICS.values():
        assert fabric.stabilizer.backing in ("cut-away", "tear-away")
        assert fabric.stabilizer.advice.endswith(".")


def test_knits_get_cut_away_and_pile_gets_a_topping_too() -> None:
    knit, fleece, woven = (FABRICS[name].stabilizer for name in ("knit", "fleece", "woven"))
    assert (knit.backing, knit.topping) == ("cut-away", None)
    assert (fleece.backing, fleece.topping) == ("cut-away", "water-soluble")
    assert (woven.backing, woven.topping) == ("tear-away", None)


def test_the_widest_width_is_the_hoop_width_for_wide_art() -> None:
    assert widest_width((800, 400), (100, 100)) == 100


def test_the_widest_width_keeps_tall_art_inside_the_hoop() -> None:
    # Twice as tall as wide: 100 mm of hoop height allows 50 mm of width.
    assert widest_width((400, 800), (100, 100)) == 50


def test_the_widest_width_stays_inside_the_placement_too() -> None:
    # A sleeve takes 95 x 95 mm at most, inside its 100 x 100 mm hoop.
    assert widest_width(SQUARE, (100, 100), "sleeve") == 95
    assert widest_width(SQUARE, (100, 100), "cap_front") == 57


def test_the_widest_width_is_rounded_down_to_a_whole_millimetre() -> None:
    # 3 wide by 4 tall in a 100 mm tall hoop: 75 mm; 3 by 3.9 would be 76.9 mm.
    assert widest_width((300, 400), (100, 100)) == 75
    assert widest_width((300, 390), (100, 100)) == 76
