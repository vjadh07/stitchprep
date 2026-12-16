import xml.etree.ElementTree as ET

from shapely.geometry import Polygon

from stitchprep.core.inkstitch_out import write_svg
from stitchprep.core.vectorize import ColorLayer

SVG = "{http://www.w3.org/2000/svg}"

SQUARE = Polygon([(1, 1), (5, 1), (5, 5), (1, 5)])
SQUARE_WITH_HOLE = Polygon(
    [(10, 10), (30, 10), (30, 30), (10, 30)],
    [[(15, 15), (25, 15), (25, 25), (15, 25)]],
)
LAYERS = (
    ColorLayer(color=(29, 43, 83), shapes=(SQUARE_WITH_HOLE,)),
    ColorLayer(color=(228, 87, 46), shapes=(SQUARE, Polygon([(40, 1), (44, 1), (42, 4)]))),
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


def test_paths_carry_their_thread_color():
    root = _parse(write_svg(LAYERS, 90.0, 90.0))

    fills = [p.get("fill") for p in root.iter(f"{SVG}path")]
    assert fills == ["#1d2b53", "#e4572e", "#e4572e"]


def test_holes_are_subpaths_with_even_odd_fill():
    root = _parse(write_svg(LAYERS, 90.0, 90.0))

    path = root.find(f"{SVG}g/{SVG}path")
    assert path.get("d").count("M") == 2
    assert path.get("d").count("Z") == 2
    assert path.get("fill-rule") == "evenodd"


def test_coordinates_are_rounded_to_hundredths_of_a_mm():
    shape = Polygon([(1.23456, 2.0), (3.0, 2.0), (3.0, 4.98765)])
    svg = write_svg((ColorLayer(color=(0, 0, 0), shapes=(shape,)),), 10.0, 10.0)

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
