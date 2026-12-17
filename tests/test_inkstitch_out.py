import xml.etree.ElementTree as ET

from shapely.geometry import MultiLineString, Polygon

from stitchprep.core.inkstitch_out import PREVIEW_STROKE_MM, write_svg
from stitchprep.core.rules import Shape, StitchLayer, StitchType

SVG = "{http://www.w3.org/2000/svg}"

SQUARE = Polygon([(1, 1), (5, 1), (5, 5), (1, 5)])
SQUARE_WITH_HOLE = Polygon(
    [(10, 10), (30, 10), (30, 30), (10, 30)],
    [[(15, 15), (25, 15), (25, 25), (15, 25)]],
)
TRIANGLE = Polygon([(40, 1), (44, 1), (42, 4)])
HAIRLINE = Polygon([(50, 50), (60, 50), (60, 50.4), (50, 50.4)])


def fill(area: Polygon) -> Shape:
    return Shape(StitchType.FILL, area, None, 4.0, 4.0, False)


def running(area: Polygon, centerline: MultiLineString) -> Shape:
    return Shape(StitchType.RUNNING, area, centerline, 0.4, 10.0, False)


LAYERS = (
    StitchLayer(color=(29, 43, 83), shapes=(fill(SQUARE_WITH_HOLE),)),
    StitchLayer(color=(228, 87, 46), shapes=(fill(SQUARE), fill(TRIANGLE))),
)


def _parse(svg: str) -> ET.Element:
    return ET.fromstring(svg.encode())


def test_document_is_sized_in_millimeters():
    root = _parse(write_svg(LAYERS, 90.0, 45.5))

    assert root.tag == f"{SVG}svg"
    assert root.get("width") == "90mm"
    assert root.get("height") == "45.5mm"
    assert root.get("viewBox") == "0 0 90 45.5"


def test_one_group_per_thread_color_in_order():
    root = _parse(write_svg(LAYERS, 90.0, 90.0))

    groups = root.findall(f"{SVG}g")
    assert [g.get("id") for g in groups] == ["color-1", "color-2"]
    assert len(groups[0].findall(f"{SVG}path")) == 1
    assert len(groups[1].findall(f"{SVG}path")) == 2


def test_fills_carry_their_thread_color():
    root = _parse(write_svg(LAYERS, 90.0, 90.0))

    fills = [p.get("fill") for p in root.iter(f"{SVG}path")]
    assert fills == ["#1d2b53", "#e4572e", "#e4572e"]


def test_holes_are_subpaths_with_even_odd_fill():
    root = _parse(write_svg(LAYERS, 90.0, 90.0))

    path = root.find(f"{SVG}g/{SVG}path")
    assert path.get("d").count("M") == 2
    assert path.get("d").count("Z") == 2
    assert path.get("fill-rule") == "evenodd"


def test_running_stitch_is_a_stroked_centerline_with_no_fill():
    line = MultiLineString([[(50, 50.2), (60, 50.2)]])
    layers = (StitchLayer(color=(18, 18, 18), shapes=(running(HAIRLINE, line),)),)

    path = _parse(write_svg(layers, 90.0, 90.0)).find(f"{SVG}g/{SVG}path")

    assert path.get("d") == "M50,50.2 L60,50.2"
    assert path.get("fill") == "none"
    assert path.get("stroke") == "#121212"
    assert float(path.get("stroke-width")) == PREVIEW_STROKE_MM


def test_running_stitch_with_branches_has_one_subpath_per_branch():
    lines = MultiLineString([[(50, 50), (55, 50)], [(55, 50), (55, 55)], [(55, 50), (60, 50)]])
    layers = (StitchLayer(color=(0, 0, 0), shapes=(running(HAIRLINE, lines),)),)

    path = _parse(write_svg(layers, 90.0, 90.0)).find(f"{SVG}g/{SVG}path")

    assert path.get("d").count("M") == 3
    assert "Z" not in path.get("d")


def test_coordinates_are_rounded_to_hundredths_of_a_mm():
    shape = Polygon([(1.23456, 2.0), (3.0, 2.0), (3.0, 4.98765)])
    svg = write_svg((StitchLayer(color=(0, 0, 0), shapes=(fill(shape),)),), 10.0, 10.0)

    d = _parse(svg).find(f"{SVG}g/{SVG}path").get("d")
    assert "1.23,2" in d
    assert "3,4.99" in d
    assert "1.23456" not in d


def test_path_ids_are_unique():
    root = _parse(write_svg(LAYERS, 90.0, 90.0))

    ids = [p.get("id") for p in root.iter(f"{SVG}path")]
    assert len(ids) == len(set(ids)) == 3


def test_output_starts_with_an_xml_declaration():
    assert write_svg(LAYERS, 90.0, 90.0).startswith("<?xml")
