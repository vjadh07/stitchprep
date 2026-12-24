"""Command line entry point. It is only for running the engine by hand while we
build it. The web app will call the engine directly, not this file."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from stitchprep import __version__
from stitchprep.core.config import Config, ConfigError
from stitchprep.core.garment import PLACEMENTS, Sizing, size_for_placement
from stitchprep.core.io_raster import ArtworkError, artwork_size
from stitchprep.core.pipeline import prepare
from stitchprep.core.report import summary, to_json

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
        "--placement",
        choices=tuple(PLACEMENTS),
        help="where the design goes on the garment; sets the width and hoop from "
        "industry sizes, unless --width or --hoop is given",
    )
    parser.add_argument(
        "--width",
        type=float,
        help=f"finished design width in mm (default: {defaults.target_width_mm:g}, "
        "or the placement's width)",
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
        help=f"hoop size in mm as WIDTHxHEIGHT (default: {defaults.hoop_width_mm:g}x"
        f"{defaults.hoop_height_mm:g}, or the placement's hoop)",
    )
    parser.add_argument(
        "--threads",
        type=Path,
        help="thread chart to match colors against, as a GIMP .gpl file "
        "(default: the bundled Brother PES chart)",
    )
    parser.add_argument(
        "-o", "--output", type=Path, help="SVG to write (default: input name with .svg)"
    )
    parser.add_argument("--report", type=Path, help="JSON report to write")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    problem = _input_problem(args.input)
    if problem:
        return _fail(problem)

    try:
        width, hoop, sizing = _size(args)
        config = Config(
            target_width_mm=width,
            max_colors=args.colors,
            hoop_width_mm=hoop[0],
            hoop_height_mm=hoop[1],
            thread_chart=args.threads,
        )
        result = prepare(args.input, config)
    except (ConfigError, ArtworkError) as error:
        return _fail(str(error))

    output = args.output or args.input.with_suffix(".svg")
    written = [(output, result.svg)]
    if args.report:
        written.append((args.report, to_json(result.report)))
    for path, text in written:
        problem = _write(path, text)
        if problem:
            return _fail(problem)

    print(f"stitchprep {__version__}")
    print(f"  input       {args.input}")
    if sizing:
        print(f"  placement   {sizing.placement.label}")
        if args.width is None:
            print(f"              {sizing.reason}")
    for line in summary(result.report):
        print(line)
    for path, _ in written:
        print(f"wrote {path}")
    return EXIT_OK


def _size(args: argparse.Namespace) -> tuple[float, tuple[float, float], Sizing | None]:
    """The width and hoop to use: as given, else the placement's, else the defaults."""
    defaults = Config()
    width = defaults.target_width_mm
    hoop = (defaults.hoop_width_mm, defaults.hoop_height_mm)
    sizing = None
    if args.placement:
        sizing = size_for_placement(args.placement, artwork_size(args.input))
        width, hoop = sizing.width_mm, sizing.hoop_mm
    if args.width is not None:
        width = args.width
    if args.hoop is not None:
        hoop = args.hoop
    return width, hoop, sizing


def _input_problem(path: Path) -> str | None:
    if not path.is_file():
        return f"input file not found: {path}"
    if path.suffix.lower() not in SUPPORTED_INPUTS:
        return f"{path.suffix or 'files with no extension'} is not supported yet. Use PNG or JPG."
    return None


def _write(path: Path, text: str) -> str | None:
    try:
        path.write_text(text, encoding="utf-8")
    except OSError as error:
        return f"could not write {path}: {error.strerror}"
    return None


def _fail(message: str) -> int:
    print(f"error: {message}", file=sys.stderr)
    return EXIT_BAD_INPUT


if __name__ == "__main__":
    sys.exit(main())
