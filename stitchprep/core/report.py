"""The report: what the engine changed in the artwork, and what to expect when it is
stitched. build_report collects it, to_json writes it for the API and the web app
later, and summary turns it into the plain lines the CLI prints.

Warnings (from the spec):
- too many colors: the artwork had more colors than max_colors.
- near minimum size: shapes shorter than NEAR_MIN_FACTOR times min_feature_mm. They are
  stitched, but may not read clearly.
- satin candidates: long narrow fills that will look better as satin, once it exists.
- too many trims: trims add more than TRIM_TIME_SHARE to the sewing time.

Shapes are named by number, like "2.14": thread color 2, shape 14 in stitch order.
That is the same number as in the SVG's labels, so a warning points at a shape you can
find in Inkscape."""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import asdict, dataclass

from stitchprep.core.cleanup import Removal
from stitchprep.core.colors import RGB, to_hex
from stitchprep.core.config import Config
from stitchprep.core.estimate import StitchEstimate
from stitchprep.core.rules import Change, StitchLayer, StitchType
from stitchprep.core.threads import ThreadChart, nearest_thread

REPORT_VERSION = 1

# Shapes shorter than this many times min_feature_mm are close to the limit.
NEAR_MIN_FACTOR = 2.0

# A trim (lock stitches, cut, move, tie in) takes about as long as sewing this many
# stitches. Sources give 3 to 12 seconds per trim; 120 stitches is a common rule of thumb.
TRIM_COST_STITCHES = 120

# Warn when trims add more than this share to the sewing time.
TRIM_TIME_SHARE = 0.25

# The summary lists at most this many shape numbers per warning.
SHOWN_SHAPES = 10


@dataclass(frozen=True)
class ColorLine:
    number: int  # thread number in stitch order, as in the SVG layer names
    color: str  # hex
    thread: str  # nearest thread in the chart
    thread_color: str  # hex
    delta_e: float  # CIEDE2000 from the color to that thread (under 2 is hard to see)
    fills: int
    running: int
    estimated_stitches: int


@dataclass(frozen=True)
class SpeckLine:
    color: str | None  # hex, or None for tiny unstitched gaps that were filled in
    count: int
    area_mm2: float


@dataclass(frozen=True)
class ChangeLine:
    action: str  # "removed" or "merged"
    reason: str  # "too small" or "too thin"
    color: str
    merged_into: str | None
    area_mm2: float
    center_mm: tuple[float, float]


@dataclass(frozen=True)
class ReportWarning:
    kind: str
    message: str
    shapes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Report:
    report_version: int
    width_mm: float
    height_mm: float
    hoop_mm: tuple[float, float]
    max_colors: int
    thread_chart: str
    background: str | None
    colors: tuple[ColorLine, ...]
    fills: int
    running: int
    satin_candidates: int
    estimated_stitches: int  # an estimate; Ink/Stitch makes the real stitches
    trims: int
    color_changes: int
    specks: tuple[SpeckLine, ...]
    changes: tuple[ChangeLine, ...]
    warnings: tuple[ReportWarning, ...]


def build_report(
    layers: tuple[StitchLayer, ...],
    estimate: StitchEstimate,
    chart: ThreadChart,
    config: Config,
    *,
    size_mm: tuple[float, float],
    background: RGB | None,
    speck_palette: tuple[RGB, ...],
    removals: tuple[Removal, ...],
    changes: tuple[Change, ...],
    colors_found: int,
    is_flat_art: bool,
) -> Report:
    shapes = [shape for layer in layers for shape in layer.shapes]
    return Report(
        report_version=REPORT_VERSION,
        width_mm=size_mm[0],
        height_mm=size_mm[1],
        hoop_mm=(config.hoop_width_mm, config.hoop_height_mm),
        max_colors=config.max_colors,
        thread_chart=chart.name,
        background=to_hex(background) if background else None,
        colors=_color_lines(layers, estimate, chart),
        fills=sum(shape.stitch is StitchType.FILL for shape in shapes),
        running=sum(shape.stitch is StitchType.RUNNING for shape in shapes),
        satin_candidates=sum(shape.satin_candidate for shape in shapes),
        estimated_stitches=estimate.total,
        trims=estimate.trims,
        color_changes=estimate.color_changes,
        specks=_speck_lines(removals, speck_palette),
        changes=tuple(_change_line(change) for change in changes),
        warnings=_warnings(layers, estimate, config, colors_found, is_flat_art),
    )


def to_json(report: Report) -> str:
    return json.dumps(asdict(report), indent=2) + "\n"


def summary(report: Report) -> list[str]:
    """The report as short lines, for the CLI."""
    actions = defaultdict(int)
    for change in report.changes:
        actions[change.action] += 1
    background = (
        f"{report.background}, left unstitched" if report.background else "none removed"
    )
    lines = [
        f"  size        {report.width_mm:g} x {report.height_mm:g} mm "
        f"(hoop {report.hoop_mm[0]:g} x {report.hoop_mm[1]:g} mm)",
        f"  colors      {len(report.colors)} of max {report.max_colors}, "
        f"nearest threads from {report.thread_chart}:",
        *(_color_summary(line) for line in report.colors),
        f"  background  {background}",
        f"  shapes      {report.fills + report.running}: {report.fills} fill, "
        f"{report.running} running stitch, "
        f"{_count(report.satin_candidates, 'satin candidate')}",
        f"  stitches    about {_about(report.estimated_stitches)} stitches (estimate), "
        f"{_count(report.trims, 'trim')}, {_count(report.color_changes, 'color change')}",
        f"  cleanup     {sum(speck.count for speck in report.specks)} specks removed",
        f"  rules       {actions['removed']} removed, {actions['merged']} merged into a "
        "neighbor (too small or too thin)",
    ]
    if not report.warnings:
        return [*lines, "  warnings    none"]
    lines.append(f"  warnings    {len(report.warnings)}:")
    lines.extend(_warning_summary(warning) for warning in report.warnings)
    return lines


def _color_lines(
    layers: tuple[StitchLayer, ...], estimate: StitchEstimate, chart: ThreadChart
) -> tuple[ColorLine, ...]:
    lines = []
    for number, (layer, stitches) in enumerate(zip(layers, estimate.per_color), start=1):
        match = nearest_thread(layer.color, chart)
        lines.append(
            ColorLine(
                number=number,
                color=to_hex(layer.color),
                thread=match.thread.name,
                thread_color=to_hex(match.thread.color),
                delta_e=round(match.delta_e, 1),
                fills=sum(shape.stitch is StitchType.FILL for shape in layer.shapes),
                running=sum(shape.stitch is StitchType.RUNNING for shape in layer.shapes),
                estimated_stitches=stitches,
            )
        )
    return tuple(lines)


def _speck_lines(removals: tuple[Removal, ...], palette: tuple[RGB, ...]) -> tuple[SpeckLine, ...]:
    """Specks summed per color: thousands of noise blobs one by one help nobody."""
    counts: dict[int, int] = defaultdict(int)
    areas: dict[int, float] = defaultdict(float)
    for removal in removals:
        counts[removal.label] += 1
        areas[removal.label] += removal.area_mm2
    order = sorted(counts, key=lambda label: (label < 0, label))  # colors first, gaps last
    return tuple(
        SpeckLine(
            color=to_hex(palette[label]) if label >= 0 else None,
            count=counts[label],
            area_mm2=round(areas[label], 2),
        )
        for label in order
    )


def _change_line(change: Change) -> ChangeLine:
    return ChangeLine(
        action=change.action,
        reason=change.reason,
        color=to_hex(change.color),
        merged_into=to_hex(change.merged_into) if change.merged_into else None,
        area_mm2=change.area_mm2,
        center_mm=change.center_mm,
    )


def _warnings(
    layers: tuple[StitchLayer, ...],
    estimate: StitchEstimate,
    config: Config,
    colors_found: int,
    is_flat_art: bool,
) -> tuple[ReportWarning, ...]:
    found = [
        _color_warning(len(layers), config.max_colors, colors_found, is_flat_art),
        _near_minimum_warning(layers, config.min_feature_mm),
        _satin_warning(layers),
        _trim_warning(estimate),
    ]
    return tuple(warning for warning in found if warning)


def _color_warning(
    colors: int, max_colors: int, colors_found: int, is_flat_art: bool
) -> ReportWarning | None:
    if colors_found <= max_colors:
        return None
    if is_flat_art:
        message = (
            f"The artwork has {colors_found} colors and the limit is {max_colors}. The "
            "closest colors were merged, each into the bigger one."
        )
    else:
        message = (
            f"The artwork is a photo or gradient, so it was reduced to {colors} thread "
            "colors. Check that it still reads well."
        )
    return ReportWarning("too many colors", message)


def _near_minimum_warning(
    layers: tuple[StitchLayer, ...], min_feature_mm: float
) -> ReportWarning | None:
    limit = NEAR_MIN_FACTOR * min_feature_mm
    small = _numbers(layers, lambda shape: shape.length_mm < limit)
    if not small:
        return None
    message = f"{_count(len(small), 'shape')} under {limit:g} mm may not show clearly."
    return ReportWarning("near minimum size", message, small)


def _satin_warning(layers: tuple[StitchLayer, ...]) -> ReportWarning | None:
    candidates = _numbers(layers, lambda shape: shape.satin_candidate)
    if not candidates:
        return None
    fills = _count(len(candidates), "long narrow fill")
    message = f"{fills} would look better as satin, which comes later."
    return ReportWarning("satin candidates", message, candidates)


def _trim_warning(estimate: StitchEstimate) -> ReportWarning | None:
    trim_time = estimate.trims * TRIM_COST_STITCHES
    if estimate.total <= 0 or trim_time <= TRIM_TIME_SHARE * estimate.total:
        return None
    share = round(100 * trim_time / estimate.total)
    message = (
        f"{_count(estimate.trims, 'trim')} add about {share}% to the sewing time (a trim "
        f"takes about as long as {TRIM_COST_STITCHES} stitches)."
    )
    return ReportWarning("too many trims", message)


def _numbers(layers: tuple[StitchLayer, ...], test) -> tuple[str, ...]:
    return tuple(
        f"{color}.{number}"
        for color, layer in enumerate(layers, start=1)
        for number, shape in enumerate(layer.shapes, start=1)
        if test(shape)
    )


def _color_summary(line: ColorLine) -> str:
    return (
        f"              {line.number} {line.color}  {line.thread}  dE {line.delta_e:.1f}  "
        f"about {_about(line.estimated_stitches)} stitches"
    )


def _warning_summary(warning: ReportWarning) -> str:
    text = f"              {warning.kind}: {warning.message}"
    if not warning.shapes:
        return text
    shown = ", ".join(warning.shapes[:SHOWN_SHAPES])
    more = len(warning.shapes) - SHOWN_SHAPES
    return f"{text} Shapes {shown}" + (f" and {more} more." if more > 0 else ".")


def _about(count: int) -> str:
    """Round an estimate so it does not look more exact than it is."""
    step = 100 if count >= 1000 else 10
    return f"{round(count / step) * step:,}"


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" + ("" if number == 1 else "s")
