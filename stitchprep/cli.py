"""Command line entry point. It is only for running the engine by hand while we
build it. The web app will call the engine directly, not this file."""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

from stitchprep import __version__
from stitchprep.core.colors import to_hex
from stitchprep.core.config import Config, ConfigError
from stitchprep.core.io_raster import ArtworkError
from stitchprep.core.pipeline import PrepareResult, prepare
from stitchprep.core.rules import StitchType

SUPPORTED_INPUTS = (".png", ".jpg", ".jpeg")
EXIT_OK = 0
EXIT_BAD_INPUT = 2

_HOOP_PATTERN = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*[xX]\s*(\d+(?:\.\d+)?)\s*$")


def parse_hoop(text: str) -> tuple[float, float]:
    """Read a hoop size like '100x100' (width x height in mm)."""
    match = _HOOP_PATTERN.match(text)
    if not match:
        raise argparse.ArgumentTypeError(
            f"hoop must look like 100x100 (width x height in mm), got {text!r}"
        )
    width, height = float(match[1]), float(match[2])
    if width <= 0 or height <= 0:
        raise argparse.ArgumentTypeError(f"hoop sides must be above 0 mm, got {text!r}")
    return width, height


def build_parser() -> argparse.ArgumentParser:
    defaults = Config()
    parser = argparse.ArgumentParser(
        prog="stitchprep",
        description="Turn artwork into an embroidery-ready design.",
    )
    parser.add_argument("input", type=Path, help="artwork file (PNG or JPG)")
    parser.add_argument(
        "--width",
        type=float,
        default=defaults.target_width_mm,
        help="finished design width in mm (default: %(default)g)",
    )
    parser.add_argument(
        "--colors",
        type=int,
        default=defaults.max_colors,
        help="most thread colors to use (default: %(default)d)",
    )
    parser.add_argument(
        "--hoop",
        type=parse_hoop,
        default=(defaults.hoop_width_mm, defaults.hoop_height_mm),
        help="hoop size in mm as WIDTHxHEIGHT (default: 100x100)",
    )
    parser.add_argument(
        "-o", "--output", type=Path, help="SVG to write (default: input name with .svg)"
    )
    parser.add_argument("--report", type=Path, help="JSON report to write (coming in M4)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    problem = _input_problem(args.input)
    if problem:
        return _fail(problem)

    try:
        config = Config(
            target_width_mm=args.width,
            max_colors=args.colors,
            hoop_width_mm=args.hoop[0],
            hoop_height_mm=args.hoop[1],
        )
        result = prepare(args.input, config)
    except (ConfigError, ArtworkError) as error:
        return _fail(str(error))

    output = args.output or args.input.with_suffix(".svg")
    try:
        output.write_text(result.svg, encoding="utf-8")
    except OSError as error:
        return _fail(f"could not write {output}: {error.strerror}")

    _print_summary(args.input, config, result)
    print(f"wrote {output}")
    if args.report:
        print("note: --report is not built yet (coming in M4), so no report was written.")
    return EXIT_OK


def _input_problem(path: Path) -> str | None:
    if not path.is_file():
        return f"input file not found: {path}"
    if path.suffix.lower() not in SUPPORTED_INPUTS:
        return f"{path.suffix or 'files with no extension'} is not supported yet. Use PNG or JPG."
    return None


def _print_summary(source: Path, config: Config, result: PrepareResult) -> None:
    colors = " ".join(to_hex(color) for color in result.palette)
    background = (
        f"{to_hex(result.background)}, left unstitched" if result.background else "none removed"
    )
    shapes = [shape for layer in result.layers for shape in layer.shapes]
    stitches = Counter(shape.stitch for shape in shapes)
    satin = sum(shape.satin_candidate for shape in shapes)
    specks = sum(1 for removal in result.removals if removal.reason == "speck")
    actions = Counter(change.action for change in result.changes)
    print(f"stitchprep {__version__}")
    print(f"  input       {source}")
    print(
        f"  size        {result.width_mm:g} x {result.height_mm:g} mm "
        f"(hoop {config.hoop_width_mm:g} x {config.hoop_height_mm:g} mm)"
    )
    print(f"  colors      {len(result.palette)} of max {config.max_colors}: {colors}")
    print(f"  background  {background}")
    print(
        f"  shapes      {len(shapes)}: {stitches[StitchType.FILL]} fill, "
        f"{stitches[StitchType.RUNNING]} running stitch"
    )
    fills = "fill" if satin == 1 else "fills"
    print(f"  satin       {satin} long narrow {fills} (satin comes later)")
    print(f"  cleanup     {specks} specks removed")
    print(
        f"  rules       {actions['removed']} removed, {actions['merged']} merged into a "
        "neighbor (too small or too thin)"
    )


def _fail(message: str) -> int:
    print(f"error: {message}", file=sys.stderr)
    return EXIT_BAD_INPUT


if __name__ == "__main__":
    sys.exit(main())
