"""Write the design as an SVG that Ink/Stitch can stitch with no manual edits.

The document is in millimeters (viewBox units are mm). Each thread color is an
Inkscape layer, drawn in the color of the thread matched to it, not the art's
color: Ink/Stitch takes a shape's thread from its color, so PES files and the
preview get exactly the threads the report names.

Fills are filled paths, one path per shape with its holes as extra subpaths,
because Ink/Stitch reads the biggest subpath as the outline and every other
one as a hole. Running stitches are stroked paths along their route: one continuous
line per connected piece, because Ink/Stitch joins separate subpaths with a straight
stitch. Shapes come in stitch order (order.py), and a trim it asked for is written on
the shape's last path.

Every Ink/Stitch attribute and the namespace were checked against the Ink/Stitch
source. Names, values, and links to the source lines are in docs/inkstitch-attributes.md."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import shapely
from shapely.geometry import MultiLineString, Polygon

from stitchprep.core.colors import to_hex
from stitchprep.core.params import FillParams, RunningParams
from stitchprep.core.rules import Shape, StitchLayer, StitchType
from stitchprep.core.threads import Thread
from stitchprep.core.vectorize import polygons_in

SVG_NS = "http://www.w3.org/2000/svg"
INKSTITCH_NS = "http://inkstitch.org/namespace"
INKSCAPE_NS = "http://www.inkscape.org/namespaces/inkscape"
SODIPODI_NS = "http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd"

# Ink/Stitch's file format version (INKSTITCH_SVG_VERSION in its lib/update.py).
# Without it, Ink/Stitch treats a file that has its attributes as an old file, asks
# to update it, and rewrites settings.
INKSTITCH_SVG_VERSION = 4

DECIMALS = 2  # 0.01 mm, ten times finer than a machine stitch step
GRID_MM = 10**-DECIMALS

# Running stitches are drawn about one thread wide, only so the line is visible on
# screen. Ink/Stitch ignores the width for running stitches.
PREVIEW_STROKE_MM = 0.3

ET.register_namespace("", SVG_NS)
ET.register_namespace("inkstitch", INKSTITCH_NS)
ET.register_namespace("inkscape", INKSCAPE_NS)
ET.register_namespace("sodipodi", SODIPODI_NS)


def write_svg(
    layers: tuple[StitchLayer, ...],
    width_mm: float,
    height_mm: float,
    *,
    threads: tuple[Thread, ...],
) -> str:
    """The design as Ink/Stitch SVG. threads holds the thread matched to each layer."""
    if len(threads) != len(layers):
        raise ValueError(
            f"Need one thread per layer: {len(layers)} layers, {len(threads)} threads."
        )
    root = ET.Element(
        _svg("svg"),
        {
            "width": f"{_num(width_mm)}mm",
            "height": f"{_num(height_mm)}mm",
            "viewBox": f"0 0 {_num(width_mm)} {_num(height_mm)}",
        },
    )
    ET.SubElement(
        root, _ns(SODIPODI_NS, "namedview"), {"id": "namedview", _inkscape("document-units"): "mm"}
    )
    metadata = ET.SubElement(root, _svg("metadata"), {"id": "metadata"})
    ET.SubElement(metadata, _inkstitch("inkstitch_svg_version")).text = str(INKSTITCH_SVG_VERSION)
    for color_number, (layer, thread) in enumerate(zip(layers, threads, strict=True), start=1):
        _write_layer(root, color_number, layer, thread)
    ET.indent(root)
    return ET.tostring(root, encoding="unicode", xml_declaration=True) + "\n"


def _write_layer(root: ET.Element, color_number: int, layer: StitchLayer, thread: Thread) -> None:
    color = to_hex(thread.color)
    group = ET.SubElement(
        root,
        _svg("g"),
        {
            "id": f"color-{color_number}",
            _inkscape("groupmode"): "layer",
            _inkscape("label"): f"Thread {color_number} {thread.name} {color}",
        },
    )
    for shape_number, shape in enumerate(layer.shapes, start=1):
        number = f"{color_number}.{shape_number}"
        settings = _stitch_settings(shape, number)
        drawings = _path_data(shape, number)
        is_split = len(drawings) > 1
        for part_number, d in enumerate(drawings, start=1):
            id_suffix = f"-{part_number}" if is_split else ""
            label_suffix = f" part {part_number}" if is_split else ""
            attributes = {
                "id": f"shape-{color_number}-{shape_number}{id_suffix}",
                _inkscape("label"): _label(shape, number + label_suffix),
                "d": d,
                "style": _style(shape, color),
                **settings,
            }
            if shape.params.trim_after and part_number == len(drawings):
                attributes[_inkstitch("trim_after")] = "true"
            ET.SubElement(group, _svg("path"), attributes)


def _label(shape: Shape, number: str) -> str:
    if shape.stitch is StitchType.RUNNING:
        return f"Running stitch {number}"
    return f"Fill {number} (satin candidate)" if shape.satin_candidate else f"Fill {number}"


def _style(shape: Shape, color: str) -> str:
    if shape.stitch is StitchType.RUNNING:
        return (
            f"fill:none;stroke:{color};stroke-width:{_num(PREVIEW_STROKE_MM)};"
            "stroke-linecap:round;stroke-linejoin:round"
        )
    return f"fill:{color};fill-rule:evenodd;stroke:none"


def _path_data(shape: Shape, number: str) -> list[str]:
    if shape.stitch is StitchType.RUNNING:
        if not isinstance(shape.params, RunningParams):
            raise ValueError(
                f"Running stitch {number} has no route. Run params.assign_params first."
            )
        return [_line_data(shape.params.route)]
    # Rounding each point on its own can make an outline cross itself where two
    # edges pass within 0.01 mm. Snapping the whole shape to the grid keeps it valid.
    # In the rare case snapping cuts a hair-thin neck, each piece gets its own path.
    parts = polygons_in(shapely.set_precision(shape.area, GRID_MM))
    if not parts:
        raise ValueError(f"Fill {number} vanished when snapped to {GRID_MM:g} mm.")
    return [_area_data(part) for part in parts]


def _stitch_settings(shape: Shape, number: str) -> dict[str, str]:
    params = shape.params
    if isinstance(params, FillParams) and shape.stitch is StitchType.FILL:
        return {
            _inkstitch("fill_method"): "tatami_fill",
            _inkstitch("angle"): _num(params.angle_deg),
            _inkstitch("row_spacing_mm"): _num(params.row_spacing_mm),
            _inkstitch("max_stitch_length_mm"): _num(params.stitch_length_mm),
            _inkstitch("fill_underlay"): "true" if params.underlay else "false",
            _inkstitch("fill_underlay_angle"): _num(params.underlay_angle_deg),
            _inkstitch("fill_underlay_inset_mm"): _num(params.underlay_inset_mm),
        }
    if isinstance(params, RunningParams) and shape.stitch is StitchType.RUNNING:
        repeats = params.bean_repeats
        bean = {_inkstitch("bean_stitch_repeats"): str(repeats)} if repeats else {}
        return {
            _inkstitch("stroke_method"): "running_stitch",
            _inkstitch("running_stitch_length_mm"): _num(params.stitch_length_mm),
            **bean,
        }
    raise ValueError(
        f"Shape {number} has no matching stitch settings. Run params.assign_params first."
    )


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


def _ns(namespace: str, name: str) -> str:
    return f"{{{namespace}}}{name}"


def _svg(name: str) -> str:
    return _ns(SVG_NS, name)


def _inkstitch(name: str) -> str:
    return _ns(INKSTITCH_NS, name)


def _inkscape(name: str) -> str:
    return _ns(INKSCAPE_NS, name)
