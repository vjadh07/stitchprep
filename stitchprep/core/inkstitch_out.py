"""Write the design as an SVG at its real size.

The document is in millimeters (viewBox units are mm), with one group per thread
color. Fills are filled paths. Running stitches are stroked paths along their
centerline. For now this is a plain SVG. The Ink/Stitch stitch attributes get added
in M3, after their exact names are checked against the Ink/Stitch source."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from shapely.geometry import MultiLineString, Polygon

from stitchprep.core.colors import to_hex
from stitchprep.core.rules import Shape, StitchLayer, StitchType

SVG_NS = "http://www.w3.org/2000/svg"
DECIMALS = 2  # 0.01 mm, ten times finer than a machine stitch step

# Running stitches are drawn about one thread wide, only so the preview reads at
# true size. M3 replaces this with Ink/Stitch's own stroke settings.
PREVIEW_STROKE_MM = 0.3

ET.register_namespace("", SVG_NS)


def write_svg(layers: tuple[StitchLayer, ...], width_mm: float, height_mm: float) -> str:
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
        color = to_hex(layer.color)
        for shape_number, shape in enumerate(layer.shapes, start=1):
            attributes = {"id": f"shape-{color_number}-{shape_number}", **_paint(shape, color)}
            ET.SubElement(group, f"{{{SVG_NS}}}path", attributes)
    ET.indent(root)
    return ET.tostring(root, encoding="unicode", xml_declaration=True) + "\n"


def _paint(shape: Shape, color: str) -> dict[str, str]:
    if shape.stitch is StitchType.RUNNING:
        return {
            "d": _line_data(shape.centerline),
            "fill": "none",
            "stroke": color,
            "stroke-width": _num(PREVIEW_STROKE_MM),
            "stroke-linecap": "round",
            "stroke-linejoin": "round",
        }
    return {"d": _area_data(shape.area), "fill": color, "fill-rule": "evenodd"}


def _area_data(shape: Polygon) -> str:
    rings = [shape.exterior, *shape.interiors]
    # Shapely repeats the first point at the end of a ring. "Z" closes it instead.
    return " ".join(_points(list(ring.coords)[:-1]) + " Z" for ring in rings)


def _line_data(lines: MultiLineString) -> str:
    return " ".join(_points(list(line.coords)) for line in lines.geoms)


def _points(coords) -> str:
    return "M" + " L".join(f"{_num(x)},{_num(y)}" for x, y in coords)


def _num(value: float) -> str:
    text = f"{round(value, DECIMALS):.{DECIMALS}f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text
