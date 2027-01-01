import dataclasses
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from shapely.geometry import MultiLineString, Polygon

from stitchprep.core.inkstitch_out import PREVIEW_STROKE_MM, write_svg
from stitchprep.core.params import FillParams, RunningParams
from stitchprep.core.colors import to_hex
from stitchprep.core.rules import Shape, StitchLayer, StitchType
from stitchprep.core.threads import Thread

SVG = "{http://www.w3.org/2000/svg}"
INKSTITCH = "{http://inkstitch.org/namespace}"
INKSCAPE = "{http://www.inkscape.org/namespaces/inkscape}"
SODIPODI = "{http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd}"
ATTRIBUTES_DOC = Path(__file__).parent.parent / "docs" / "inkstitch-attributes.md"

SQUARE = Polygon([(1, 1), (5, 1), (5, 5), (1, 5)])
SQUARE_WITH_HOLE = Polygon(
    [(10, 10), (30, 10), (30, 30), (10, 30)],
    [[(15, 15), (25, 15), (25, 25), (15, 25)]],
)
TRIANGLE = Polygon([(40, 1), (44, 1), (42, 4)])
HAIRLINE = Polygon([(50, 50), (60, 50), (60, 50.4), (50, 50.4)])

FILL_PARAMS = FillParams(
    angle_deg=30,
    row_spacing_mm=0.4,
    stitch_length_mm=4.0,
    underlay=True,
    underlay_angle_deg=-60,
    underlay_inset_mm=0.4,
)


def fill(area: Polygon, satin: bool = False) -> Shape:
    return Shape(StitchType.FILL, area, None, 4.0, 4.0, satin, FILL_PARAMS)


def running(area: Polygon, route: MultiLineString) -> Shape:
    params = RunningParams(stitch_length_mm=2.0, route=route)
    return Shape(StitchType.RUNNING, area, route, 0.4, 10.0, False, params)


LAYERS = (
    StitchLayer(color=(29, 43, 83), shapes=(fill(SQUARE_WITH_HOLE, satin=True),)),
    StitchLayer(color=(228, 87, 46), shapes=(fill(SQUARE), fill(TRIANGLE))),
)
LINE = MultiLineString([[(50, 50.2), (60, 50.2)]])
RUNNING_LAYERS = (StitchLayer(color=(18, 18, 18), shapes=(running(HAIRLINE, LINE),)),)


def trimmed(shape: Shape) -> Shape:
    return dataclasses.replace(shape, params=dataclasses.replace(shape.params, trim_after=True))


def tripled(shape: Shape) -> Shape:
    return dataclasses.replace(shape, params=dataclasses.replace(shape.params, bean_repeats=1))


def _parse(svg: str) -> ET.Element:
    return ET.fromstring(svg.encode())


def _style(path: ET.Element) -> dict[str, str]:
    pairs = (item.split(":", 1) for item in path.get("style").split(";") if item)
    return {key.strip(): value.strip() for key, value in pairs}


def _first_path(svg: str) -> ET.Element:
    return _parse(svg).find(f"{SVG}g/{SVG}path")


def _write(layers: tuple[StitchLayer, ...], width_mm: float, height_mm: float) -> str:
    """write_svg with each layer stitched in a thread of exactly its own color."""
    threads = tuple(Thread(f"Thread {to_hex(layer.color)}", layer.color) for layer in layers)
    return write_svg(layers, width_mm, height_mm, threads=threads)


# The threads the chart matched to LAYERS: close to the art colors, but not the same.
THREADS = (
    Thread("Prussian Blue (PES 1)", (14, 31, 124)),
    Thread("Vermilion (PES 28)", (254, 55, 15)),
)


def test_document_is_sized_in_millimeters():
    root = _parse(_write(LAYERS, 90.0, 45.5))

    assert root.tag == f"{SVG}svg"
    assert root.get("width") == "90mm"
    assert root.get("height") == "45.5mm"
    assert root.get("viewBox") == "0 0 90 45.5"


def test_inkscape_shows_the_document_in_millimeters():
    view = _parse(_write(LAYERS, 90.0, 90.0)).find(f"{SODIPODI}namedview")

    assert view.get(f"{INKSCAPE}document-units") == "mm"


def test_ink_stitch_file_version_is_set_so_it_skips_its_update_prompt():
    version = _parse(_write(LAYERS, 90.0, 90.0)).find(
        f"{SVG}metadata/{INKSTITCH}inkstitch_svg_version"
    )

    assert version.text == "4"


def test_each_thread_color_is_an_inkscape_layer_in_order_named_after_its_thread():
    groups = _parse(write_svg(LAYERS, 90.0, 90.0, threads=THREADS)).findall(f"{SVG}g")

    assert [g.get("id") for g in groups] == ["color-1", "color-2"]
    assert [g.get(f"{INKSCAPE}groupmode") for g in groups] == ["layer", "layer"]
    assert [g.get(f"{INKSCAPE}label") for g in groups] == [
        "Thread 1 Prussian Blue (PES 1) #0e1f7c",
        "Thread 2 Vermilion (PES 28) #fe370f",
    ]
    assert len(groups[0].findall(f"{SVG}path")) == 1
    assert len(groups[1].findall(f"{SVG}path")) == 2


def test_fills_carry_their_matched_thread_color_not_the_art_color_and_no_stroke():
    # Ink/Stitch takes a shape's thread from its color: PES files get the nearest PES
    # thread to it, and the preview draws it. So the color has to be the matched thread.
    paths = list(_parse(write_svg(LAYERS, 90.0, 90.0, threads=THREADS)).iter(f"{SVG}path"))

    assert [_style(p)["fill"] for p in paths] == ["#0e1f7c", "#fe370f", "#fe370f"]
    assert all(_style(p)["stroke"] == "none" for p in paths)


def test_running_stitch_is_stroked_in_its_matched_thread_color():
    black = (Thread("Black (PES 20)", (0, 0, 0)),)
    path = _first_path(write_svg(RUNNING_LAYERS, 90.0, 90.0, threads=black))

    assert _style(path)["stroke"] == "#000000"


def test_there_must_be_one_thread_per_layer():
    with pytest.raises(ValueError, match="one thread per layer"):
        write_svg(LAYERS, 90.0, 90.0, threads=THREADS[:1])


def test_fills_carry_ink_stitch_fill_settings():
    path = _first_path(_write(LAYERS, 90.0, 90.0))

    assert path.get(f"{INKSTITCH}fill_method") == "tatami_fill"
    assert path.get(f"{INKSTITCH}angle") == "30"
    assert path.get(f"{INKSTITCH}row_spacing_mm") == "0.4"
    assert path.get(f"{INKSTITCH}max_stitch_length_mm") == "4"
    assert path.get(f"{INKSTITCH}fill_underlay") == "true"
    assert path.get(f"{INKSTITCH}fill_underlay_angle") == "-60"
    assert path.get(f"{INKSTITCH}fill_underlay_inset_mm") == "0.4"


def test_switched_off_underlay_is_written_as_false():
    params = FillParams(0, 0.4, 4.0, False, 90, 0.4)
    shape = Shape(StitchType.FILL, SQUARE, None, 4.0, 4.0, False, params)
    svg = _write((StitchLayer((0, 0, 0), (shape,)),), 10.0, 10.0)

    assert _first_path(svg).get(f"{INKSTITCH}fill_underlay") == "false"


def test_each_fill_is_one_path_with_its_holes_as_extra_subpaths():
    # Ink/Stitch reads the biggest subpath as the outline and every other one as a hole.
    path = _first_path(_write(LAYERS, 90.0, 90.0))

    assert path.get("d").count("M") == 2
    assert path.get("d").count("Z") == 2
    assert _style(path)["fill-rule"] == "evenodd"


def test_running_stitch_is_a_stroked_centerline_with_no_fill():
    path = _first_path(_write(RUNNING_LAYERS, 90.0, 90.0))
    style = _style(path)

    assert path.get("d") == "M50,50.2 L60,50.2"
    assert style["fill"] == "none"
    assert style["stroke"] == "#121212"
    assert float(style["stroke-width"]) == PREVIEW_STROKE_MM


def test_running_stitch_carries_ink_stitch_stroke_settings():
    path = _first_path(_write(RUNNING_LAYERS, 90.0, 90.0))

    assert path.get(f"{INKSTITCH}stroke_method") == "running_stitch"
    assert path.get(f"{INKSTITCH}running_stitch_length_mm") == "2"
    assert path.get(f"{INKSTITCH}fill_method") is None


def test_a_triple_run_tells_ink_stitch_to_sew_each_stitch_back_and_forth():
    layers = (StitchLayer((18, 18, 18), (tripled(running(HAIRLINE, LINE)),)),)

    path = _first_path(_write(layers, 90.0, 90.0))

    assert path.get(f"{INKSTITCH}bean_stitch_repeats") == "1"


def test_a_plain_running_stitch_leaves_bean_stitch_out():
    path = _first_path(_write(RUNNING_LAYERS, 90.0, 90.0))

    assert path.get(f"{INKSTITCH}bean_stitch_repeats") is None


def test_running_stitch_writes_its_route_with_one_subpath_per_line():
    lines = MultiLineString([[(50, 50), (55, 50)], [(55, 50), (55, 55)], [(55, 50), (60, 50)]])
    layers = (StitchLayer(color=(0, 0, 0), shapes=(running(HAIRLINE, lines),)),)

    d = _first_path(_write(layers, 90.0, 90.0)).get("d")

    assert d.count("M") == 3
    assert "Z" not in d


def test_paths_are_labeled_for_the_inkscape_objects_panel():
    paths = list(_parse(_write(LAYERS + RUNNING_LAYERS, 90.0, 90.0)).iter(f"{SVG}path"))

    assert [p.get(f"{INKSCAPE}label") for p in paths] == [
        "Fill 1.1 (satin candidate)",
        "Fill 2.1",
        "Fill 2.2",
        "Running stitch 3.1",
    ]


def test_coordinates_are_rounded_to_hundredths_of_a_mm():
    shape = fill(Polygon([(1.23456, 2.0), (3.0, 2.0), (3.0, 4.98765)]))
    svg = _write((StitchLayer(color=(0, 0, 0), shapes=(shape,)),), 10.0, 10.0)

    d = _first_path(svg).get("d")

    assert "1.23,2" in d
    assert "3,4.99" in d
    assert "1.23456" not in d


def _read_back(d: str) -> Polygon:
    # The way Ink/Stitch reads a fill: biggest subpath is the outline, the rest are holes.
    rings = [
        [tuple(float(v) for v in point.split(",")) for point in part.replace("Z", "").split(" L")]
        for part in d.replace("M", "|").split("|")[1:]
    ]
    rings.sort(key=lambda ring: Polygon(ring).area, reverse=True)
    return Polygon(rings[0], rings[1:])


def test_fill_outline_stays_valid_when_two_edges_pass_within_rounding_distance():
    # A slit 0.008 mm wide: rounding each point on its own would fold it onto itself.
    slit = Polygon(
        [(0, 0), (10, 0), (10, 4.996), (2, 4.996), (2, 5.004), (10, 5.004), (10, 10), (0, 10)]
    )
    svg = _write((StitchLayer((0, 0, 0), (fill(slit),)),), 10.0, 10.0)

    outline = _read_back(_first_path(svg).get("d"))

    assert outline.is_valid
    assert outline.area == pytest.approx(slit.area, abs=0.1)


def test_fill_cut_in_two_by_snapping_becomes_two_paths_with_the_same_settings():
    # Two squares joined by a neck 0.008 mm thick, thinner than the 0.01 mm grid.
    dumbbell = Polygon(
        [(0, 0), (4, 0), (4, 1.996), (6, 1.996), (6, 0), (10, 0), (10, 4),
         (6, 4), (6, 2.004), (4, 2.004), (4, 4), (0, 4)]
    )
    svg = _write((StitchLayer((0, 0, 0), (fill(dumbbell),)),), 10.0, 10.0)

    paths = _parse(svg).findall(f"{SVG}g/{SVG}path")

    assert [p.get("id") for p in paths] == ["shape-1-1-1", "shape-1-1-2"]
    assert [p.get(f"{INKSCAPE}label") for p in paths] == ["Fill 1.1 part 1", "Fill 1.1 part 2"]
    assert all(_read_back(p.get("d")).is_valid for p in paths)
    assert {p.get(f"{INKSTITCH}angle") for p in paths} == {"30"}


def test_a_trim_is_written_only_where_order_asked_for_one():
    layers = (
        StitchLayer((0, 0, 0), (trimmed(fill(SQUARE)), fill(TRIANGLE))),
        StitchLayer((9, 9, 9), (trimmed(running(HAIRLINE, LINE)),)),
    )

    paths = _parse(_write(layers, 90.0, 90.0)).findall(f"{SVG}g/{SVG}path")

    assert [p.get(f"{INKSTITCH}trim_after") for p in paths] == ["true", None, "true"]


def test_a_fill_split_into_parts_trims_only_after_its_last_part():
    dumbbell = Polygon(
        [(0, 0), (4, 0), (4, 1.996), (6, 1.996), (6, 0), (10, 0), (10, 4),
         (6, 4), (6, 2.004), (4, 2.004), (4, 4), (0, 4)]
    )
    svg = _write((StitchLayer((0, 0, 0), (trimmed(fill(dumbbell)),)),), 10.0, 10.0)

    paths = _parse(svg).findall(f"{SVG}g/{SVG}path")

    assert [p.get(f"{INKSTITCH}trim_after") for p in paths] == [None, "true"]


def test_path_ids_are_unique():
    ids = [p.get("id") for p in _parse(_write(LAYERS, 90.0, 90.0)).iter(f"{SVG}path")]

    assert len(ids) == len(set(ids)) == 3


def test_shapes_without_stitch_settings_are_refused():
    shape = Shape(StitchType.FILL, SQUARE, None, 4.0, 4.0, False)

    with pytest.raises(ValueError, match="assign_params"):
        _write((StitchLayer((0, 0, 0), (shape,)),), 10.0, 10.0)


def test_every_ink_stitch_attribute_written_is_recorded_in_the_docs():
    with_trims = tuple(
        StitchLayer(layer.color, tuple(trimmed(shape) for shape in layer.shapes))
        for layer in LAYERS + RUNNING_LAYERS
    )
    triple = (StitchLayer((18, 18, 18), (tripled(running(HAIRLINE, LINE)),)),)
    root = _parse(_write(LAYERS + with_trims + triple, 90.0, 90.0))
    written = {
        name.removeprefix(INKSTITCH)
        for element in root.iter()
        for name in [element.tag, *element.attrib]
        if name.startswith(INKSTITCH)
    }
    documented = set(re.findall(r"`inkstitch:([a-z_]+)`", ATTRIBUTES_DOC.read_text()))

    assert written
    assert written <= documented


def test_output_starts_with_an_xml_declaration():
    assert _write(LAYERS, 90.0, 90.0).startswith("<?xml")
