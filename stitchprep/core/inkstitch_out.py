"""Write the design as an SVG at its real size.

The document is in millimeters (viewBox units are mm), with one group per thread
color. For now this is a plain SVG. The Ink/Stitch stitch attributes get added in
M3, after their exact names are checked against the Ink/Stitch source."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from shapely.geometry import Polygon

from stitchprep.core.colors import to_hex
from stitchprep.core.vectorize import ColorLayer

SVG_NS = "http://www.w3.org/2000/svg"
DECIMALS = 2  # 0.01 mm, ten times finer than a machine stitch step

ET.register_namespace("", SVG_NS)


def write_svg(layers: tuple[ColorLayer, ...], width_mm: float, height_mm: float) -> str:
    root = ET.Element(
        f"{{{SVG_NS}}}svg",
        {
            "width": f"{_num(width_mm)}mm",
            "height": f"{_num(height_mm)}mm",
            "viewBox": f"0 0 {_num(width_mm)} {_num(height_mm)}",
        },
    )
    for color_number, layer in enumerate(layers, start=1):
        group = ET.SubElement(root, f"{{{SVG_NS}}}g", {"id": f"color-{color_number}"})
        for shape_number, shape in enumerate(layer.shapes, start=1):
            ET.SubElement(
                group,
                f"{{{SVG_NS}}}path",
                {
                    "id": f"shape-{color_number}-{shape_number}",
                    "d": _path_data(shape),
                    "fill": to_hex(layer.color),
                    "fill-rule": "evenodd",
                },
            )
    ET.indent(root)
    return ET.tostring(root, encoding="unicode", xml_declaration=True) + "\n"


def _path_data(shape: Polygon) -> str:
    rings = [shape.exterior, *shape.interiors]
    return " ".join(_ring_data(ring.coords) for ring in rings)


def _ring_data(coords) -> str:
    # Shapely repeats the first point at the end. "Z" closes the ring instead.
    points = [f"{_num(x)},{_num(y)}" for x, y in list(coords)[:-1]]
    return "M" + " L".join(points) + " Z"


def _num(value: float) -> str:
    text = f"{round(value, DECIMALS):.{DECIMALS}f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text
