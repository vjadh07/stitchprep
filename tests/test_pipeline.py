import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw
from shapely.geometry import Polygon
from skimage.color import rgb2lab

from stitchprep.core.config import Config
from stitchprep.core.io_raster import ArtworkError
from stitchprep.core.params import FillParams, RunningParams
from stitchprep.core.pipeline import prepare
from stitchprep.core.rules import StitchType

FIXTURES = Path(__file__).parent / "fixtures"
SVG = "{http://www.w3.org/2000/svg}"
INKSTITCH = "{http://inkstitch.org/namespace}"
INKSCAPE = "{http://www.inkscape.org/namespaces/inkscape}"

# Golden numbers at the default 90 mm. If one of these changes, a stage changed
# behavior: check it on purpose.
GOLDEN_COLORS = {
    "logo.png": 4,
    "lineart.png": 1,
    "text.png": 2,
    "gradient.png": 6,
    "photo.jpg": 6,
}
# Color blocks in stitch order. The photo's highlights are lines drawn on colors sewn
# after them, so four colors get a second block at the end.
GOLDEN_BLOCKS = {
    "logo.png": 4,
    "lineart.png": 1,
    "text.png": 2,
    "gradient.png": 6,
    "photo.jpg": 10,
}
GOLDEN_STITCH_TYPES = {  # (fill, running stitch)
    "logo.png": (9, 0),
    "lineart.png": (1, 5),
    "text.png": (6, 47),
    "gradient.png": (6, 0),
    "photo.jpg": (25, 62),
}
LOGO_SHAPES_PER_COLOR = [3, 3, 1, 2]

# What Ink/Stitch 3.3.0 made of each output (stitches, trims), read from its CSV export
# on 2026-12-17, the photo again on 2027-01-01 once lines drawn on a color were kept,
# holes holding only details were filled, and thin shapes unlike the colors around
# them were kept (docs/stitch-tests.md). The estimate must stay within 10% of these.
INKSTITCH_COUNTS = {
    "logo.png": (8490, 2),
    "lineart.png": (1001, 4),
    "text.png": (1379, 38),
    "gradient.png": (9666, 0),
    "photo.jpg": (12646, 61),
}
WHITE = (255, 255, 255)
NAVY = (29, 43, 83)


def _delta_e(a, b) -> float:
    lab = rgb2lab(np.array([[a, b]], dtype=np.uint8))
    return float(np.linalg.norm(lab[0, 0] - lab[0, 1]))


def _stitch_counts(result) -> tuple[int, int]:
    counts = Counter(shape.stitch for layer in result.layers for shape in layer.shapes)
    return counts[StitchType.FILL], counts[StitchType.RUNNING]


def _rings(d: str) -> list[list[tuple[float, float]]]:
    rings = []
    for part in d.split("M")[1:]:
        points = part.replace("Z", "").split("L")
        rings.append([tuple(float(v) for v in point.strip().split(",")) for point in points])
    return rings


@pytest.fixture(scope="module")
def results():
    return {name: prepare(FIXTURES / name) for name in GOLDEN_COLORS}


@pytest.mark.parametrize("name, colors", GOLDEN_COLORS.items())
def test_golden_color_counts(results, name, colors):
    assert len(set(results[name].palette)) == colors


@pytest.mark.parametrize("name, blocks", GOLDEN_BLOCKS.items())
def test_golden_color_block_counts(results, name, blocks):
    assert len(results[name].layers) == blocks


@pytest.mark.parametrize("name, counts", GOLDEN_STITCH_TYPES.items())
def test_golden_stitch_type_counts(results, name, counts):
    assert _stitch_counts(results[name]) == counts


def test_every_line_drawn_on_a_color_is_sewn_after_that_color(results):
    for result in results.values():
        sewn = set()
        for layer in result.layers:
            for shape in layer.shapes:
                if shape.over is not None:
                    assert shape.over != layer.color
                    assert shape.over in sewn
            sewn.add(layer.color)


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


def test_logo_white_ring_too_thin_to_fill_is_sewn_as_a_line_on_the_navy():
    # Under 1 mm wide at 60 mm, with navy on both sides: a line drawn on the navy.
    result = prepare(FIXTURES / "logo.png", Config(target_width_mm=60.0))

    assert result.changes == ()
    rings = [s for layer in result.layers for s in layer.shapes if s.over is not None]
    assert len(rings) == 2
    for layer in result.layers:
        for shape in layer.shapes:
            if shape.over is not None:
                assert _delta_e(layer.color, WHITE) < 3
                assert _delta_e(shape.over, NAVY) < 3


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


def test_every_shape_gets_stitch_settings(results):
    for result in results.values():
        for layer in result.layers:
            for shape in layer.shapes:
                expected = FillParams if shape.stitch is StitchType.FILL else RunningParams
                assert isinstance(shape.params, expected)


def test_logo_base_bar_rows_run_along_the_bar(results):
    yellow = results["logo.png"].layers[3]

    bar = max(yellow.shapes, key=lambda shape: shape.length_mm / shape.width_mm)

    assert bar.params.angle_deg == 0
    assert bar.params.underlay_angle_deg == 90


@pytest.mark.parametrize("name", GOLDEN_COLORS)
def test_svg_colors_are_the_report_threads_so_pes_files_get_the_same_threads(results, name):
    # A near-white like #fefeff made Ink/Stitch pick and preview a blue: its preview
    # caps lightness, and that color is fully saturated blue at full lightness.
    result = results[name]
    root = ET.fromstring(result.svg.encode())
    groups = root.findall(f"{SVG}g")

    assert len(groups) == len(result.report.colors)
    for group, color in zip(groups, result.report.colors, strict=True):
        fills = {_fill_or_stroke(path) for path in group.iter(f"{SVG}path")}
        assert fills == {color.thread_color}, group.get("id")
        label = f"Thread {color.number} {color.thread} {color.thread_color}"
        assert group.get(f"{INKSCAPE}label") == label


@pytest.mark.parametrize("name", GOLDEN_COLORS)
def test_every_svg_path_carries_its_ink_stitch_method(results, name):
    root = ET.fromstring(results[name].svg.encode())
    fills, runs = _stitch_counts(results[name])

    # A fill that snapping to the 0.01 mm grid cuts at a hair-thin neck is written as
    # parts (shape-1-2-1, shape-1-2-2), so count shapes, not paths.
    methods = {}
    for path in root.iter(f"{SVG}path"):
        shape_id = "-".join(path.get("id").split("-")[:3])
        methods[shape_id] = path.get(f"{INKSTITCH}fill_method") or path.get(
            f"{INKSTITCH}stroke_method"
        )

    assert Counter(methods.values()) == Counter({"tatami_fill": fills, "running_stitch": runs})


@pytest.mark.parametrize("name", GOLDEN_COLORS)
def test_fill_paths_read_back_as_valid_polygons_the_way_ink_stitch_reads_them(results, name):
    # Ink/Stitch takes the biggest subpath as the outline and the rest as holes.
    root = ET.fromstring(results[name].svg.encode())

    for path in root.iter(f"{SVG}path"):
        if path.get(f"{INKSTITCH}fill_method") is None:
            continue
        rings = sorted(_rings(path.get("d")), key=lambda ring: Polygon(ring).area, reverse=True)
        assert Polygon(rings[0], rings[1:]).is_valid, path.get("id")


def test_lineart_at_50_mm_traces_every_running_line_in_one_piece():
    # At 50 mm the ring, the diagonal hairline and the zigzag are one thin shape.
    # Sampling its outline for the ring's width broke the hairline parts into 37 pieces.
    result = prepare(FIXTURES / "lineart.png", Config(target_width_mm=50.0))

    runs = [s for layer in result.layers for s in layer.shapes if s.stitch is StitchType.RUNNING]

    assert runs
    assert all(len(shape.params.route.geoms) == 1 for shape in runs)


@pytest.mark.parametrize("name, counts", INKSTITCH_COUNTS.items())
def test_estimate_and_trims_match_what_ink_stitch_made(results, name, counts):
    stitches, trims = counts
    estimate = results[name].estimate

    assert estimate.trims == trims
    assert estimate.total == pytest.approx(stitches, rel=0.10)


def test_logo_is_stitched_background_first(results):
    layers = results["logo.png"].layers

    assert _delta_e(layers[0].color, NAVY) < 3
    assert layers[0].shapes[0].area.area == max(s.area.area for s in layers[0].shapes)


def test_logo_capped_to_fewer_colors_keeps_colors_from_the_logo(results):
    capped = prepare(FIXTURES / "logo.png", Config(max_colors=3))
    drawn = results["logo.png"].palette

    assert len(capped.palette) == 3
    for color in capped.palette:
        assert min(_delta_e(color, original) for original in drawn) < 3


@pytest.mark.parametrize(
    "name, codes",
    [
        ("logo.png", {"satin_candidates"}),
        ("lineart.png", {"satin_candidates", "too_many_trims"}),
        ("text.png", {"details_lost", "near_minimum_size", "satin_candidates", "too_many_trims"}),
        ("gradient.png", {"photo_reduced"}),
        ("photo.jpg", {"photo_reduced", "near_minimum_size", "satin_candidates", "too_many_trims"}),
    ],
)
def test_report_warnings(results, name, codes):
    assert {warning.code for warning in results[name].report.warnings} == codes


def _lost(result):
    return next((w for w in result.report.warnings if w.code == "details_lost"), None)


def _stripe_between_two_colors(path: Path) -> Path:
    # A white stripe 12 px wide between a navy and an orange block: a sliver between
    # two colors once it is under 1 mm wide.
    image = Image.new("RGB", (600, 300), (228, 87, 46))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 293, 299), fill=NAVY)
    draw.rectangle((294, 0, 305, 299), fill=WHITE)
    image.save(path)
    return path


@pytest.mark.xfail(
    strict=True,
    reason="Found 2026-12-31: the suggested width often leaves the stripe right at the "
    "1 mm limit once the art is traced again, so it is still lost. To fix in M9.",
)
@pytest.mark.parametrize("width", [30, 45])
def test_the_width_suggested_for_lost_details_keeps_them(tmp_path, width):
    art = _stripe_between_two_colors(tmp_path / "stripe.png")
    small = prepare(art, Config(target_width_mm=width), placement="sleeve")
    lost = _lost(small)
    assert lost is not None and lost.suggestion.setting == "width_mm"

    wider = Config(target_width_mm=lost.suggestion.value)
    kept = prepare(art, wider, placement="sleeve")

    assert kept.changes == ()
    assert _lost(kept) is None


def test_prepare_records_the_placement_and_fabric():
    result = prepare(FIXTURES / "logo.png", placement="left_chest", fabric="woven")

    assert (result.report.placement, result.report.fabric) == ("left_chest", "woven")
    assert result.report.stabilizer.backing == "tear-away"


@pytest.mark.parametrize("choice", [{"placement": "pocket"}, {"fabric": "silk"}])
def test_prepare_refuses_an_unknown_placement_or_fabric(choice):
    from stitchprep.core.config import ConfigError

    with pytest.raises(ConfigError):
        prepare(b"not read: the name is checked first", **choice)


def test_report_names_a_thread_for_every_color(results):
    for result in results.values():
        assert [line.color for line in result.report.colors] == [
            "#{:02x}{:02x}{:02x}".format(*color) for color in result.palette
        ]
        assert all(line.thread for line in result.report.colors)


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


def _fill_or_stroke(path: ET.Element) -> str:
    style = dict(item.split(":", 1) for item in path.get("style").split(";") if item)
    return style["stroke"] if style["fill"] == "none" else style["fill"]
