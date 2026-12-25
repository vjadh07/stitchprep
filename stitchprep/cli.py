"""Command line entry point. It is only for running the engine by hand while we
build it. The web app will call the engine directly, not this file."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from stitchprep import __version__
from stitchprep.core import analyze as analysis
from stitchprep.core.config import Config, ConfigError
from stitchprep.core.garment import FABRICS, PLACEMENTS, choose_size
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
        "--fabric",
        choices=tuple(FABRICS),
        help="what the garment is made of: "
        + ", ".join(f"{fabric.key} ({fabric.examples})" for fabric in FABRICS.values()),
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
    parser.add_argument(
        "--analyze",
        action="store_true",
        help="only look at the art: print what is in it, which placements it fits and "
        "what is missing, without making the design (--report then writes the analysis)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    problem = _input_problem(args.input) or _flag_problem(args)
    if problem:
        return _fail(problem)
    if args.analyze:
        return _analyze(args)
    return _prepare(args)


def _prepare(args: argparse.Namespace) -> int:
    try:
        size = choose_size(
            artwork_size(args.input),
            placement=args.placement,
            width_mm=args.width,
            hoop_mm=args.hoop,
        )
        config = Config(
            target_width_mm=size.width_mm,
            max_colors=args.colors,
            hoop_width_mm=size.hoop_mm[0],
            hoop_height_mm=size.hoop_mm[1],
            thread_chart=args.threads,
        )
        result = prepare(args.input, config)
    except (ConfigError, ArtworkError) as error:
        return _fail(str(error))

    output = args.output or args.input.with_suffix(".svg")
    written = [(output, result.svg)]
    if args.report:
        written.append((args.report, to_json(result.report)))
    problem = _write_all(written)
    if problem:
        return _fail(problem)

    _print_header(args)
    if size.placement:
        print(f"  placement   {size.placement.label}")
    if size.reason:
        print(f"              {size.reason}")
    if args.fabric:
        fabric = FABRICS[args.fabric]
        print(f"  fabric      {fabric.label} ({fabric.examples})")
    _print_rest(summary(result.report), written)
    return EXIT_OK


def _analyze(args: argparse.Namespace) -> int:
    try:
        found = analysis.analyze(
            args.input,
            placement=args.placement,
            width_mm=args.width,
            hoop_mm=args.hoop,
            max_colors=args.colors,
            fabric=args.fabric,
            thread_chart=args.threads,
        )
    except (ConfigError, ArtworkError) as error:
        return _fail(str(error))

    written = [(args.report, analysis.to_json(found))] if args.report else []
    problem = _write_all(written)
    if problem:
        return _fail(problem)

    _print_header(args)
    _print_rest(analysis.summary(found), written)
    return EXIT_OK


def _print_header(args: argparse.Namespace) -> None:
    print(f"stitchprep {__version__}")
    print(f"  input       {args.input}")


def _print_rest(lines: list[str], written: list[tuple[Path, str]]) -> None:
    for line in lines:
        print(line)
    for path, _ in written:
        print(f"wrote {path}")


def _flag_problem(args: argparse.Namespace) -> str | None:
    if args.analyze and args.output:
        return "--analyze only looks at the art and makes no SVG, so leave out -o."
    return None


def _write_all(written: list[tuple[Path, str]]) -> str | None:
    for path, text in written:
        problem = _write(path, text)
        if problem:
            return problem
    return None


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
