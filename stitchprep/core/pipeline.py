"""One function that runs the whole engine: prepare(artwork, config) -> result.

The CLI and the API both call it. The placement and fabric change no stitches: the
report records them, gives the fabric's stabilizer, and keeps any suggested width inside
the placement."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from stitchprep.core.cleanup import Removal, remove_specks
from stitchprep.core.colors import RGB, quantize
from stitchprep.core.config import Config
from stitchprep.core.estimate import StitchEstimate, estimate
from stitchprep.core.garment import find_fabric, find_placement
from stitchprep.core.inkstitch_out import write_svg
from stitchprep.core.io_raster import load_raster
from stitchprep.core.order import order_shapes
from stitchprep.core.params import assign_params
from stitchprep.core.report import Report, build_report
from stitchprep.core.rules import Change, StitchLayer, apply_rules
from stitchprep.core.threads import load_chart, nearest_thread
from stitchprep.core.vectorize import vectorize


@dataclass(frozen=True)
class PrepareResult:
    svg: str
    width_mm: float
    height_mm: float
    palette: tuple[RGB, ...]  # thread colors still in the design, in stitch order
    background: RGB | None  # plain background left unstitched, if one was found
    layers: tuple[StitchLayer, ...]  # shapes per thread color in stitch order, with settings
    removals: tuple[Removal, ...]  # specks cleanup took out of the image
    changes: tuple[Change, ...]  # shapes the rules removed or merged, and why
    estimate: StitchEstimate  # estimated stitches, trims and color changes
    report: Report  # everything above in report form, plus warnings


def prepare(
    source: Path | str | bytes,
    config: Config | None = None,
    *,
    placement: str | None = None,
    fabric: str | None = None,
) -> PrepareResult:
    config = config or Config()
    # Names and the chart first, so a bad choice fails before the heavy work.
    if placement is not None:
        find_placement(placement)
    if fabric is not None:
        find_fabric(fabric)
    chart = load_chart(config.thread_chart)
    raster = load_raster(source, config)
    quantized = quantize(raster, config)
    cleaned, removals = remove_specks(quantized, config)
    canvas = (raster.width_mm, raster.height_mm)
    classified, changes = apply_rules(vectorize(cleaned, config), canvas, config)
    layers = order_shapes(assign_params(classified, config), config)
    stitches = estimate(layers)
    threads = tuple(nearest_thread(layer.color, chart).thread for layer in layers)
    report = build_report(
        layers,
        stitches,
        chart,
        config,
        size_mm=canvas,
        background=cleaned.background,
        speck_palette=quantized.palette,
        removals=removals,
        changes=changes,
        colors_found=quantized.colors_found,
        is_flat_art=quantized.is_flat_art,
        placement=placement,
        fabric=fabric,
    )
    return PrepareResult(
        svg=write_svg(layers, raster.width_mm, raster.height_mm, threads=threads),
        width_mm=raster.width_mm,
        height_mm=raster.height_mm,
        palette=tuple(layer.color for layer in layers),
        background=cleaned.background,
        layers=layers,
        removals=removals,
        changes=changes,
        estimate=stitches,
        report=report,
    )
