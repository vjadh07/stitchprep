"""Command line entry point. It is only for running the engine by hand while we
build it. The web app will call the engine directly, not this file."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from stitchprep import __version__
from stitchprep.core.config import Config, ConfigError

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
    parser.add_argument("--report", type=Path, help="JSON report to write (optional)")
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
    except ConfigError as error:
        return _fail(str(error))

    output = args.output or args.input.with_suffix(".svg")
    _print_settings(args.input, output, args.report, config)
    print("The pipeline is not built yet (coming in M1). Nothing was written.")
    return EXIT_OK


def _input_problem(path: Path) -> str | None:
    if not path.is_file():
        return f"input file not found: {path}"
    if path.suffix.lower() not in SUPPORTED_INPUTS:
        return f"{path.suffix or 'files with no extension'} is not supported yet. Use PNG or JPG."
    return None


def _print_settings(source: Path, output: Path, report: Path | None, config: Config) -> None:
    print(f"stitchprep {__version__}")
    print(f"  input   {source}")
    print(f"  output  {output}")
    print(f"  report  {report or '(none)'}")
    print(f"  width   {config.target_width_mm:g} mm")
    print(f"  hoop    {config.hoop_width_mm:g} x {config.hoop_height_mm:g} mm")
    print(f"  colors  up to {config.max_colors}")


def _fail(message: str) -> int:
    print(f"error: {message}", file=sys.stderr)
    return EXIT_BAD_INPUT


if __name__ == "__main__":
    sys.exit(main())
