import io
import json
import math
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from stitchprep.core.analyze import ANALYSIS_VERSION, Analysis, analyze, summary, to_json
from stitchprep.core.config import ConfigError, hoop_problem
from stitchprep.core.garment import FABRICS, PLACEMENTS, PlacementError
from stitchprep.core.io_raster import ArtworkError

FIXTURES = Path(__file__).parent / "fixtures"


def png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def tall_art() -> bytes:
    """Ten times taller than wide: too tall for a cap front at any width."""
    image = Image.new("RGB", (100, 1000), "white")
    ImageDraw.Draw(image).rectangle((20, 20, 80, 980), fill="navy")
    return png(image)


@pytest.fixture(scope="module")
def logo() -> Analysis:
    return analyze(FIXTURES / "logo.png")


@pytest.fixture(scope="module")
def lineart() -> Analysis:
    return analyze(FIXTURES / "lineart.png")


@pytest.fixture(scope="module")
def photo() -> Analysis:
    return analyze(FIXTURES / "photo.jpg")


def check(analysis: Analysis, placement: str):
    return next(check for check in analysis.placements if check.placement == placement)


# What is in the art


def test_the_logo_is_flat_art_with_its_four_colors(logo: Analysis) -> None:
    assert logo.analysis_version == ANALYSIS_VERSION == 2
    assert logo.art_px == (800, 800)
    assert logo.flat_art is True
    assert logo.colors_found == 4
    assert len(logo.colors) == 4
    assert sum(color.share for color in logo.colors) == pytest.approx(1.0, abs=0.02)
    shares = [color.share for color in logo.colors]
    assert shares == sorted(shares, reverse=True)
    assert all(color.color.startswith("#") and color.thread for color in logo.colors)


def test_a_see_through_background_is_not_a_color(logo: Analysis) -> None:
    assert logo.background is None
    assert logo.transparent is True


def test_a_plain_background_is_found(lineart: Analysis) -> None:
    assert lineart.background == "#ffffff"
    assert lineart.transparent is False
    assert lineart.colors_found == 1


def test_a_photo_is_not_flat_and_has_no_line_widths(photo: Analysis) -> None:
    assert photo.flat_art is False
    assert photo.colors_found > photo.max_colors
    assert photo.size.narrowest_line_mm is None
    assert photo.size.thin_line_share is None


def test_the_logos_white_ring_is_its_narrowest_line(logo: Analysis) -> None:
    # The ring is 10 of 800 pixels wide: 1.125 mm at 90 mm wide.
    assert check(logo, "left_chest").narrowest_line_mm == pytest.approx(1.1, abs=0.15)
    assert check(logo, "left_chest").thin_line_share == 0
    # On a 75 mm sleeve it is under 1 mm, so it is a thin line there.
    assert check(logo, "sleeve").thin_line_share > 0


def test_line_art_has_hairlines(lineart: Analysis) -> None:
    # The finest line is 1 of 800 pixels: 0.11 mm at 90 mm wide, measured to within half
    # a pixel (0.06 mm) and rounded to 0.01 mm.
    assert lineart.size.narrowest_line_mm == pytest.approx(0.11, abs=0.07)
    assert lineart.size.thin_line_share > 0.5


def test_line_widths_are_measured_on_the_art_when_it_is_made_smaller() -> None:
    image = Image.new("RGB", (3000, 1500), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((100, 100, 1400, 1400), fill="navy")
    draw.rectangle((1500, 700, 2899, 729), fill="red")  # 30 of 3000 px: 1.5 mm at 150 mm

    analysis = analyze(png(image), width_mm=150, hoop_mm=(200, 200))

    assert analysis.size.narrowest_line_mm == pytest.approx(1.5, abs=0.15)


def test_a_sideways_phone_photo_is_measured_upright() -> None:
    image = Image.new("RGB", (400, 200), "white")
    ImageDraw.Draw(image).rectangle((50, 50, 350, 150), fill="red")
    exif = image.getexif()
    exif[0x0112] = 6
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", exif=exif)

    assert analyze(buffer.getvalue()).art_px == (200, 400)


# Sizes and placements


def test_every_placement_is_checked_in_order(logo: Analysis) -> None:
    assert tuple(check.placement for check in logo.placements) == tuple(PLACEMENTS)
    widths = [check.width_mm for check in logo.placements]
    assert widths == [90, 75, 57, 152, 250]
    assert all(check.fits for check in logo.placements)
    assert check(logo, "cap_front").reason.startswith("Width cut to 57 mm")
    assert check(logo, "full_back").hoop_mm == (298, 380)
    assert check(logo, "left_chest").art_px_per_mm == pytest.approx(8.9)


def test_a_placement_the_art_is_too_tall_for_does_not_fit() -> None:
    cap = check(analyze(tall_art()), "cap_front")

    assert cap.fits is False
    assert cap.width_mm is None and cap.height_mm is None
    assert "too tall for a cap front" in cap.problem
    assert cap.narrowest_line_mm is None


def test_with_no_choices_the_size_is_the_default(logo: Analysis) -> None:
    assert logo.size.placement is None
    assert (logo.size.width_mm, logo.size.height_mm) == (90, 90)
    assert logo.size.hoop_mm == (100, 100)
    assert logo.size.fits is True
    assert logo.size.reason is None and logo.size.problem is None
    assert logo.max_colors == 6


def test_a_placement_picks_the_size_and_says_why() -> None:
    analysis = analyze(FIXTURES / "logo.png", placement="full_front")

    assert analysis.size.placement == "full_front"
    assert analysis.size.width_mm == 152
    assert analysis.size.hoop_mm == (298, 380)
    assert analysis.size.reason == (
        "Width cut to 152 mm so the design is no taller than a full front's 152 mm."
    )


def test_a_design_wider_than_the_hoop_does_not_fit() -> None:
    size = analyze(FIXTURES / "logo.png", width_mm=120).size

    assert size.fits is False
    assert size.problem == hoop_problem(120, 120, (100, 100))
    assert size.narrowest_line_mm is not None  # the art is still measured at that size


def test_a_design_taller_than_the_hoop_does_not_fit() -> None:
    size = analyze(tall_art()).size

    assert size.fits is False
    assert "taller than the 100 mm hoop" in size.problem


def test_art_too_tall_for_the_chosen_placement_does_not_fit() -> None:
    size = analyze(tall_art(), placement="cap_front").size

    assert size.fits is False
    assert size.placement == "cap_front"
    assert size.hoop_mm == PLACEMENTS["cap_front"].hoop_mm
    assert "too tall for a cap front" in size.problem


# What is missing


def test_with_no_choices_the_placement_and_fabric_are_missing(logo: Analysis) -> None:
    assert [missing.name for missing in logo.missing] == ["placement", "fabric"]
    assert "90 mm wide, the default" in logo.missing[0].message
    assert "stabilizer" in logo.missing[1].message


def test_a_width_given_by_hand_means_no_placement_is_needed() -> None:
    analysis = analyze(FIXTURES / "logo.png", width_mm=80)

    assert [missing.name for missing in analysis.missing] == ["fabric"]


def test_nothing_is_missing_with_a_placement_and_a_fabric() -> None:
    analysis = analyze(FIXTURES / "logo.png", placement="left_chest", fabric="knit")

    assert analysis.missing == ()


def test_the_fabric_gives_its_stabilizer(logo: Analysis) -> None:
    analysis = analyze(FIXTURES / "logo.png", fabric="fleece")

    assert analysis.stabilizer == FABRICS["fleece"].stabilizer
    assert f"  stabilizer  {FABRICS['fleece'].stabilizer.advice}" in summary(analysis)
    assert logo.stabilizer is None


# Bad choices and bad art


def test_an_unknown_placement_is_refused() -> None:
    with pytest.raises(PlacementError, match="no placement called"):
        analyze(FIXTURES / "logo.png", placement="pocket")


def test_an_unknown_fabric_is_refused() -> None:
    with pytest.raises(ConfigError, match="no fabric called"):
        analyze(FIXTURES / "logo.png", fabric="silk")


@pytest.mark.parametrize("width", [0, -5, math.nan, math.inf, True])
def test_a_bad_width_is_refused(width) -> None:
    with pytest.raises(ConfigError, match="width_mm"):
        analyze(FIXTURES / "logo.png", width_mm=width)


@pytest.mark.parametrize("hoop", [(0, 100), (100, -1), (100, math.nan)])
def test_a_bad_hoop_is_refused(hoop) -> None:
    with pytest.raises(ConfigError, match="hoop_mm"):
        analyze(FIXTURES / "logo.png", hoop_mm=hoop)


def test_a_bad_color_limit_is_refused() -> None:
    with pytest.raises(ConfigError, match="max_colors"):
        analyze(FIXTURES / "logo.png", max_colors=0)


def test_a_missing_thread_chart_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        analyze(FIXTURES / "logo.png", thread_chart=tmp_path / "none.gpl")


def test_fully_transparent_art_has_nothing_to_stitch() -> None:
    with pytest.raises(ArtworkError, match="transparent"):
        analyze(png(Image.new("RGBA", (50, 50), (0, 0, 0, 0))))


def test_a_broken_file_is_refused() -> None:
    with pytest.raises(ArtworkError):
        analyze(b"not an image")


# Output


def test_to_json_writes_every_field(logo: Analysis) -> None:
    data = json.loads(to_json(logo))

    assert data["analysis_version"] == 2
    assert data["stabilizer"] is None
    assert data["size"]["width_mm"] == 90
    assert len(data["placements"]) == 5
    assert data["missing"][0]["name"] == "placement"


def test_summary_says_what_was_found(logo: Analysis) -> None:
    text = "\n".join(summary(logo))

    assert "flat art" in text
    assert "4 colors" in text
    assert "left chest" in text
    assert "narrowest line" in text
    assert "missing" in text


def test_a_photo_lists_the_thread_colors_it_would_be_cut_to(photo: Analysis) -> None:
    assert len(photo.colors) == photo.max_colors == 6
    assert analyze(FIXTURES / "photo.jpg", max_colors=3).colors[2].thread


def test_flat_art_lists_its_own_colors_past_the_limit() -> None:
    analysis = analyze(FIXTURES / "logo.png", max_colors=2)

    assert analysis.colors_found == 4
    assert len(analysis.colors) == 4


def test_summary_of_a_photo_says_so(photo: Analysis) -> None:
    text = "\n".join(summary(photo))

    assert "photo or gradient, cut to 6 thread colors" in text
