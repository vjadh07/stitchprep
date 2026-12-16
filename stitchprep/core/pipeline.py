"""One function that runs the whole engine: prepare(artwork, config) -> result.

This is what the CLI calls today and what the API will call later."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from stitchprep.core.cleanup import Removal, remove_specks
from stitchprep.core.colors import RGB, quantize
from stitchprep.core.config import Config
from stitchprep.core.inkstitch_out import write_svg
from stitchprep.core.io_raster import load_raster
from stitchprep.core.vectorize import ColorLayer, vectorize


@dataclass(frozen=True)
class PrepareResult:
    svg: str
    width_mm: float
    height_mm: float
    palette: tuple[RGB, ...]  # thread colors, largest area first
    background: RGB | None  # plain background left unstitched, if one was found
    layers: tuple[ColorLayer, ...]  # shapes per thread color, in mm
    removals: tuple[Removal, ...]  # what cleanup took out, and why


def prepare(source: Path | str | bytes, config: Config | None = None) -> PrepareResult:
    config = config or Config()
    raster = load_raster(source, config)
    cleaned, removals = remove_specks(quantize(raster, config), config)
    layers = vectorize(cleaned, config)
    return PrepareResult(
        svg=write_svg(layers, raster.width_mm, raster.height_mm),
        width_mm=raster.width_mm,
        height_mm=raster.height_mm,
        palette=cleaned.palette,
        background=cleaned.background,
        layers=layers,
        removals=removals,
    )
