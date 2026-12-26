"""A quick look at the art before it is prepared: what is in it, which sizes and
placements it fits, how thin its lines get, which choices are still missing, and the
advice to give before the run (advice.py lists its codes).

It never runs Ink/Stitch and never makes stitches, so it takes about a second. It is
for whoever calls the engine (the CLI, the API, any other program) to ask the
right questions before the design is made. The report from prepare() is still the final
word on what gets stitched.

The art is looked at once, as a working copy of at most WORKING_PIXELS, and every size is
worked out from that: line widths scale with the design's width.
"""

from __future__ import annotations

import dataclasses
import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from stitchprep.core.advice import (
    DOES_NOT_FIT,
    LOW_RESOLUTION,
    THIN_LINES,
    TOO_TALL_FOR_PLACEMENT,
    Advice,
    Suggestion,
    colors_before_run,
    summary_line,
)
from stitchprep.core.colors import FIND_COLORS, Quantized, quantize, to_hex
from stitchprep.core.config import Config, ConfigError, hoop_problem
from stitchprep.core.garment import (
    MIN_WIDTH_MM,
    PLACEMENTS,
    PlacementError,
    Stabilizer,
    choose_size,
    find_fabric,
    find_placement,
    size_for_placement,
    widest_width,
)
from stitchprep.core.io_raster import load_working_copy
from stitchprep.core.linewidth import Middle, middles, narrowest_line, thin_share
from stitchprep.core.threads import ThreadChart, load_chart, nearest_thread

# Version 2 added the stabilizer, version 3 the advice.
ANALYSIS_VERSION = 3

# The working copy has at most this many pixels: about a second on the fixtures, and a
# pixel is still 0.25 mm on a 250 mm full back.
WORKING_PIXELS = 1_000_000

HEIGHT_DECIMALS = 1
LINE_DECIMALS = 2
SHARE_DECIMALS = 2
PX_PER_MM_DECIMALS = 1

DEFAULTS = Config()

# Lines narrower than this can't be a fill: they pass the fill test only if they survive
# being shrunk by fill_inset_mm from both sides.
THIN_LINE_MM = 2 * DEFAULTS.fill_inset_mm

# Art with fewer pixels than this per mm of design gets a warning. Measured on the test
# art made smaller: at 2 per mm small text lost 24 shapes and outlines moved 0.2 mm; from
# 3 per mm up they moved under 0.04 mm. 4 leaves room for real art, which is noisier.
LOW_RES_PX_PER_MM = 4.0

# Float noise is far below this many decimals.
FLOAT_DECIMALS = 6

PLACEMENT_WORDS = "left chest, sleeve, cap front, full front or full back"
PLACEMENT_MISSING = (
    f"No placement or width was given, so the design is {DEFAULTS.target_width_mm:g} mm "
    f"wide, the default. Say where it goes ({PLACEMENT_WORDS}) or give a width."
)
FABRIC_MISSING = "No fabric was given. The fabric decides which stabilizer to use."


@dataclass(frozen=True)
class FoundColor:
    color: str  # hex
    share: float  # share of the stitched area, 0 to 1
    thread: str  # nearest thread in the chart


@dataclass(frozen=True)
class SizeCheck:
    """The design at one size: whether it fits, and how its lines come out."""

    placement: str | None  # placement key, or None for a size given by hand or the default
    fits: bool
    width_mm: float | None  # None when no width works for this placement
    height_mm: float | None
    hoop_mm: tuple[float, float]
    reason: str | None  # why it has this width, when a placement picked it
    problem: str | None  # why it does not fit, in plain words
    art_px_per_mm: float | None  # art pixels per mm; few means blocky edges
    narrowest_line_mm: float | None  # None for photos, and for art with no lines
    thin_line_share: float | None  # share of the lines narrower than THIN_LINE_MM


@dataclass(frozen=True)
class MissingInput:
    name: str  # "placement" or "fabric"
    message: str


@dataclass(frozen=True)
class Analysis:
    analysis_version: int
    art_px: tuple[int, int]  # width and height of the art, upright
    flat_art: bool  # a few flat colors (a logo), not a photo or gradient
    colors_found: int  # thread colors in the art before any limit
    max_colors: int
    # Largest first. Flat art lists its own colors, up to max(max_colors, FIND_COLORS); a
    # photo lists the max_colors thread colors it would be cut to.
    colors: tuple[FoundColor, ...]
    background: str | None  # hex of a plain background that is left unstitched
    transparent: bool  # some of the art is see-through, so the fabric shows there
    thread_chart: str
    size: SizeCheck  # at the size the choices give
    placements: tuple[SizeCheck, ...]  # at every placement's size, in PLACEMENTS order
    missing: tuple[MissingInput, ...]
    stabilizer: Stabilizer | None  # what to stitch the fabric with, when it is known
    advice: tuple[Advice, ...]  # what to tell the person before the run, problems first


@dataclass(frozen=True)
class _Art:
    """What the look found, in working-copy pixels, before any size is chosen."""

    art_px: tuple[int, int]
    working_width_px: int
    flat: bool
    lines: tuple[Middle, ...]
    narrowest_px: float | None


def analyze(
    source: Path | str | bytes,
    *,
    placement: str | None = None,
    width_mm: float | None = None,
    hoop_mm: tuple[float, float] | None = None,
    max_colors: int | None = None,
    fabric: str | None = None,
    thread_chart: Path | str | None = None,
) -> Analysis:
    """Look at the art with these choices. Bad choices raise ConfigError and art that
    can't be used raises ArtworkError; a design that doesn't fit is reported, not raised."""
    config = Config(max_colors=max_colors or DEFAULTS.max_colors, thread_chart=thread_chart)
    _check_choices(placement, width_mm, hoop_mm, fabric, max_colors)
    chart = load_chart(config.thread_chart)  # first, so a bad chart fails before image work
    copy, art_px = load_working_copy(source, WORKING_PIXELS)
    found = quantize(copy, _every_color(config))
    lines = middles(found.labels, len(found.palette)) if found.is_flat_art else ()
    art = _Art(
        art_px=art_px,
        working_width_px=copy.rgb.shape[1],
        flat=found.is_flat_art,
        lines=lines,
        narrowest_px=narrowest_line(lines) if found.is_flat_art else None,
    )
    colors = _colors(found if found.is_flat_art else quantize(copy, config), chart)
    size = _chosen_size(art, placement, width_mm, hoop_mm)
    colors_kept = min(len(colors), config.max_colors)
    return Analysis(
        analysis_version=ANALYSIS_VERSION,
        art_px=art_px,
        flat_art=found.is_flat_art,
        colors_found=found.colors_found,
        max_colors=config.max_colors,
        colors=colors,
        background=to_hex(found.background) if found.background else None,
        transparent=not bool(copy.opaque.all()),
        thread_chart=chart.name,
        size=size,
        placements=tuple(_placement_check(art, key) for key in PLACEMENTS),
        missing=_missing(placement, width_mm, fabric),
        stabilizer=find_fabric(fabric).stabilizer if fabric is not None else None,
        advice=_advice(art, size, found.colors_found, colors_kept, config.max_colors),
    )


def to_json(analysis: Analysis) -> str:
    return json.dumps(dataclasses.asdict(analysis), indent=2) + "\n"


def summary(analysis: Analysis) -> list[str]:
    """The analysis as short lines, for the CLI."""
    width, height = analysis.art_px
    notes = (analysis.size.reason, analysis.size.problem)
    lines = [
        f"  art         {width} x {height} px, {_colors_text(analysis)}:",
        *(_color_line(color) for color in analysis.colors),
        f"  background  {_background_text(analysis)}",
        f"  size        {_size_text(analysis.size)}",
        *(f"              {note}" for note in notes if note),
        "  placements",
        *(_placement_line(check) for check in analysis.placements),
    ]
    if analysis.stabilizer:
        lines.append(f"  stabilizer  {analysis.stabilizer.advice}")
    lines.extend(_advice_lines(analysis.advice))
    if not analysis.missing:
        return [*lines, "  missing     nothing"]
    return [
        *lines,
        f"  missing     {len(analysis.missing)}:",
        *(f"              {missing.name}: {missing.message}" for missing in analysis.missing),
    ]


def _every_color(config: Config) -> Config:
    """The config with room for every color the art has, so none are merged yet."""
    return dataclasses.replace(config, max_colors=max(config.max_colors, FIND_COLORS))


def _check_choices(
    placement: str | None,
    width_mm: float | None,
    hoop_mm: tuple[float, float] | None,
    fabric: str | None,
    max_colors: int | None,
) -> None:
    if placement is not None:
        find_placement(placement)
    if fabric is not None:
        find_fabric(fabric)
    if width_mm is not None:
        _check_positive("width_mm", width_mm)
    if hoop_mm is not None:
        for side in hoop_mm:
            _check_positive("hoop_mm", side)
    if max_colors is not None:
        Config(max_colors=max_colors)  # raises the config's own message


def _check_positive(name: str, value: object) -> None:
    is_number = isinstance(value, (int, float)) and not isinstance(value, bool)
    if not is_number or not math.isfinite(value) or value <= 0:
        raise ConfigError(f"{name} must be a positive number, got {value!r}.")


def _colors(found: Quantized, chart: ThreadChart) -> tuple[FoundColor, ...]:
    counts = np.bincount(found.labels[found.labels >= 0], minlength=len(found.palette))
    total = max(int(counts.sum()), 1)
    return tuple(
        FoundColor(
            color=to_hex(color),
            share=round(int(count) / total, SHARE_DECIMALS),
            thread=nearest_thread(color, chart).thread.name,
        )
        for color, count in zip(found.palette, counts)
    )


def _chosen_size(
    art: _Art,
    placement: str | None,
    width_mm: float | None,
    hoop_mm: tuple[float, float] | None,
) -> SizeCheck:
    try:
        chosen = choose_size(art.art_px, placement=placement, width_mm=width_mm, hoop_mm=hoop_mm)
    except PlacementError as error:  # names are checked first, so the art is too tall
        hoop = hoop_mm or PLACEMENTS[placement].hoop_mm
        return _no_fit(placement, hoop, str(error))
    key = chosen.placement.key if chosen.placement else None
    return _size_check(art, key, chosen.width_mm, chosen.hoop_mm, chosen.reason)


def _placement_check(art: _Art, key: str) -> SizeCheck:
    try:
        sizing = size_for_placement(key, art.art_px)
    except PlacementError as error:
        return _no_fit(key, PLACEMENTS[key].hoop_mm, str(error))
    return _size_check(art, key, sizing.width_mm, sizing.hoop_mm, sizing.reason)


def _size_check(
    art: _Art,
    placement: str | None,
    width_mm: float,
    hoop_mm: tuple[float, float],
    reason: str | None,
) -> SizeCheck:
    height_mm = width_mm * art.art_px[1] / art.art_px[0]
    problem = hoop_problem(width_mm, height_mm, hoop_mm)
    working_px_per_mm = art.working_width_px / width_mm
    narrowest = None
    if art.narrowest_px is not None:
        narrowest = round(art.narrowest_px / working_px_per_mm, LINE_DECIMALS)
    share = None
    if art.flat:
        share = round(thin_share(art.lines, THIN_LINE_MM * working_px_per_mm), SHARE_DECIMALS)
    return SizeCheck(
        placement=placement,
        fits=problem is None,
        width_mm=width_mm,
        height_mm=round(height_mm, HEIGHT_DECIMALS),
        hoop_mm=hoop_mm,
        reason=reason,
        problem=problem,
        art_px_per_mm=round(art.art_px[0] / width_mm, PX_PER_MM_DECIMALS),
        narrowest_line_mm=narrowest,
        thin_line_share=share,
    )


def _no_fit(placement: str | None, hoop_mm: tuple[float, float], problem: str) -> SizeCheck:
    return SizeCheck(
        placement=placement,
        fits=False,
        width_mm=None,
        height_mm=None,
        hoop_mm=hoop_mm,
        reason=None,
        problem=problem,
        art_px_per_mm=None,
        narrowest_line_mm=None,
        thin_line_share=None,
    )


def _advice(
    art: _Art, size: SizeCheck, colors_found: int, colors_kept: int, max_colors: int
) -> tuple[Advice, ...]:
    """What to tell the person before the run: problems, then warnings, then info."""
    found = [
        _fit_advice(art, size),
        _resolution_advice(art, size),
        colors_before_run(colors_found, colors_kept, max_colors, art.flat),
        _thin_lines_advice(size),
    ]
    return tuple(advice for advice in found if advice)


def _fit_advice(art: _Art, size: SizeCheck) -> Advice | None:
    if size.fits or size.problem is None:
        return None
    if size.width_mm is None:
        return Advice(TOO_TALL_FOR_PLACEMENT, "problem", size.problem)
    widest = widest_width(art.art_px, size.hoop_mm, size.placement)
    if widest < MIN_WIDTH_MM:
        return Advice(DOES_NOT_FIT, "problem", size.problem)
    message = f"{size.problem} At {widest:g} mm wide it fits."
    return Advice(DOES_NOT_FIT, "problem", message, suggestion=Suggestion("width_mm", widest))


def _resolution_advice(art: _Art, size: SizeCheck) -> Advice | None:
    if size.width_mm is None:
        return None
    art_width_px = art.art_px[0]
    per_mm = art_width_px / size.width_mm
    if per_mm >= LOW_RES_PX_PER_MM:
        return None
    needed = math.ceil(round(size.width_mm * LOW_RES_PX_PER_MM, FLOAT_DECIMALS))
    message = (
        f"The art is {art_width_px} pixels wide, about {per_mm:.1f} per mm at "
        f"{size.width_mm:g} mm wide. Under {LOW_RES_PX_PER_MM:g} per mm, small details can "
        f"break up and edges come out rough. A copy at least {needed} pixels wide fixes it."
    )
    return Advice(LOW_RESOLUTION, "warning", message)


def _thin_lines_advice(size: SizeCheck) -> Advice | None:
    if not size.thin_line_share:  # None for a photo, 0 when no line is that thin
        return None
    share = round(size.thin_line_share * 100)
    message = (
        f"{share}% of the lines are under {THIN_LINE_MM:g} mm wide at {size.width_mm:g} mm "
        "wide, too narrow to fill. Lines that thin are sewn as a single running stitch, or "
        "merged into the color next to them when they sit between two colors. The report "
        "says which."
    )
    return Advice(THIN_LINES, "info", message)


def _advice_lines(advice: tuple[Advice, ...]) -> list[str]:
    if not advice:
        return ["  advice      none"]
    return [
        f"  advice      {len(advice)}:",
        *(f"              {summary_line(item)}" for item in advice),
    ]


def _missing(
    placement: str | None, width_mm: float | None, fabric: str | None
) -> tuple[MissingInput, ...]:
    found = []
    if placement is None and width_mm is None:
        found.append(MissingInput("placement", PLACEMENT_MISSING))
    if fabric is None:
        found.append(MissingInput("fabric", FABRIC_MISSING))
    return tuple(found)


def _colors_text(analysis: Analysis) -> str:
    if analysis.flat_art:
        found = _count(analysis.colors_found, "color")
        return f"flat art, {found} found (max {analysis.max_colors})"
    return f"a photo or gradient, cut to {_count(len(analysis.colors), 'thread color')}"


def _color_line(color: FoundColor) -> str:
    return f"              {color.color}  {round(color.share * 100):3d}%  {color.thread}"


def _background_text(analysis: Analysis) -> str:
    if analysis.background:
        return f"{analysis.background}, left unstitched"
    if analysis.transparent:
        return "see-through, the fabric shows there"
    return "none, every pixel is stitched"


def _size_text(check: SizeCheck) -> str:
    hoop = f"hoop {check.hoop_mm[0]:g} x {check.hoop_mm[1]:g} mm"
    if check.width_mm is None:
        return f"does not fit ({hoop})"
    fits = "fits" if check.fits else "does not fit"
    size = f"{check.width_mm:g} x {check.height_mm:g} mm ({hoop}), {fits}"
    return f"{size}, {_lines_text(check)}"


def _placement_line(check: SizeCheck) -> str:
    label = PLACEMENTS[check.placement].label
    if check.width_mm is None:
        return f"              {label:<11} does not fit: {check.problem}"
    size = f"{check.width_mm:g} x {check.height_mm:g} mm"
    return f"              {label:<11} {size:<16} {_lines_text(check)}"


def _lines_text(check: SizeCheck) -> str:
    if check.thin_line_share is None:
        return "line widths are not measured on a photo or gradient"
    if check.narrowest_line_mm is None:
        return "no lines, only solid shapes"
    share = round(check.thin_line_share * 100)
    return (
        f"narrowest line {check.narrowest_line_mm:.1f} mm, {share}% of lines under "
        f"{THIN_LINE_MM:g} mm"
    )


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" + ("" if number == 1 else "s")
