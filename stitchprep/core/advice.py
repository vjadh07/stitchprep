"""What to tell the person about a design, as advice a program can act on.

Every piece of advice has a code that never changes, a severity, a message in plain
words, the shapes it is about, and at most one setting to change that would help. Codes
are for programs (the web app, an assistant) and messages are for people.

Severity:
- problem: the design can't be made as asked.
- warning: the design differs from the art, and the person should decide if that is ok.
- info: worth knowing, but nothing was lost.

Advice in the report (report_advice):
- too_many_colors (warning): flat art had more colors than max_colors, so the closest
  were merged. Suggests max_colors high enough to keep them all.
- photo_reduced (info): a photo or gradient was cut to max_colors thread colors.
- details_lost (warning): shapes too small or too thin to stitch were merged into a
  neighbor or left out. Suggests the smallest width that keeps them, if one fits. Only
  for flat art: a photo has hundreds of slivers between colors and none were drawn.
- near_minimum_size (info): shapes under NEAR_MIN_FACTOR times min_feature_mm. They are
  stitched, but may not read clearly.
- satin_candidates (info): long narrow fills that will look better as satin, later.
- too_many_trims (info): trims add more than TRIM_TIME_SHARE to the sewing time.

Advice before a run (the analysis, analyze.py), about the art at the size chosen:
- does_not_fit (problem): the design is bigger than the hoop. Suggests the widest width
  that fits the hoop and the placement, if any width does.
- too_tall_for_placement (problem): the art is too tall for the placement at any width.
- low_resolution (warning): the art has too few pixels for its size.
- too_many_colors (warning) and photo_reduced (info): as in the report, said before.
- thin_lines (info): some lines are too narrow to fill, so they become running
  stitches or merge. Only the report can say which.

Shapes are named by number, like "2.14": thread color 2, shape 14 in stitch order, the
same as in the SVG's labels.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

from stitchprep.core.config import Config, hoop_problem
from stitchprep.core.estimate import StitchEstimate
from stitchprep.core.garment import MIN_WIDTH_MM, PLACEMENTS, widest_width
from stitchprep.core.rules import Change, Shape, StitchLayer, scale_to_keep

Severity = Literal["problem", "warning", "info"]
Setting = Literal["width_mm", "max_colors"]

TOO_MANY_COLORS = "too_many_colors"
PHOTO_REDUCED = "photo_reduced"
DETAILS_LOST = "details_lost"
NEAR_MINIMUM_SIZE = "near_minimum_size"
SATIN_CANDIDATES = "satin_candidates"
TOO_MANY_TRIMS = "too_many_trims"
DOES_NOT_FIT = "does_not_fit"
TOO_TALL_FOR_PLACEMENT = "too_tall_for_placement"
LOW_RESOLUTION = "low_resolution"
THIN_LINES = "thin_lines"

# Shapes shorter than this many times min_feature_mm are close to the limit.
NEAR_MIN_FACTOR = 2.0

# A trim (lock stitches, cut, move, tie in) takes about as long as sewing this many
# stitches. Sources give 3 to 12 seconds per trim; 120 stitches is a common rule of thumb.
TRIM_COST_STITCHES = 120

# Warn when trims add more than this share to the sewing time.
TRIM_TIME_SHARE = 0.25

# A suggested width is this much more than the least that keeps every lost detail. At a
# new size the art is traced again, a little coarser or finer, and a detail right at the
# limit can still be lost: the logo's ring measured from 60 mm needs 2% more.
KEEP_MARGIN = 1.05

# How the CLI tells someone to try a suggestion, and how many shape numbers it lists.
SUGGESTION_FLAGS = {"width_mm": "--width", "max_colors": "--colors"}
SHOWN_SHAPES = 10


@dataclass(frozen=True)
class Suggestion:
    setting: Setting  # named the way analyze() and the API name it
    value: float | int


@dataclass(frozen=True)
class Advice:
    code: str
    severity: Severity
    message: str
    shapes: tuple[str, ...] = ()
    suggestion: Suggestion | None = None


@dataclass(frozen=True)
class DesignFacts:
    """What report_advice needs to know about the design besides its shapes."""

    size_mm: tuple[float, float]
    placement: str | None
    colors_found: int
    is_flat_art: bool


def report_advice(
    layers: tuple[StitchLayer, ...],
    estimate: StitchEstimate,
    changes: tuple[Change, ...],
    config: Config,
    facts: DesignFacts,
) -> tuple[Advice, ...]:
    """The report's advice, warnings first, each code at most once."""
    found = [
        _color_advice(len({layer.color for layer in layers}), config.max_colors, facts),
        _details_lost(changes, config, facts) if facts.is_flat_art else None,
        _near_minimum(layers, config.min_feature_mm),
        _satin(layers),
        _trims(estimate),
    ]
    return tuple(advice for advice in found if advice)


def _color_advice(colors: int, max_colors: int, facts: DesignFacts) -> Advice | None:
    if facts.colors_found <= max_colors:
        return None
    if not facts.is_flat_art:
        message = (
            f"The artwork is a photo or gradient, so it was reduced to {colors} thread "
            "colors. Check that it still reads well."
        )
        return Advice(PHOTO_REDUCED, "info", message)
    found = facts.colors_found
    message = (
        f"The artwork has {found} colors and the limit is {max_colors}. The closest colors "
        f"were merged, each into the bigger one. With {found} colors allowed, all of them stay."
    )
    return Advice(TOO_MANY_COLORS, "warning", message, suggestion=Suggestion("max_colors", found))


def _details_lost(changes: tuple[Change, ...], config: Config, facts: DesignFacts) -> Advice | None:
    if not changes:
        return None
    width = facts.size_mm[0]
    hoop = (config.hoop_width_mm, config.hoop_height_mm)
    limit = widest_width(facts.size_mm, hoop, facts.placement)
    keep_width = _width_to_keep(changes, config, width, limit)
    message = _lost_text(changes, width)
    if keep_width is None:
        return Advice(DETAILS_LOST, "warning", f"{message} {_no_room_text(changes, facts, limit)}")
    them = "it" if len(changes) == 1 else "they"
    message = f"{message} At {keep_width:g} mm wide {them} would be stitched."
    return Advice(DETAILS_LOST, "warning", message, suggestion=Suggestion("width_mm", keep_width))


def _width_to_keep(
    changes: Sequence[Change], config: Config, width: float, limit: float
) -> float | None:
    """The smallest whole-mm width, up to limit, that keeps every lost detail, with margin."""
    needed = 1.0
    # Thinnest first: it needs the most, so a detail no width can keep is found early.
    for change in sorted(changes, key=lambda change: change.width_mm):
        scale = scale_to_keep(change, config, limit / width)
        if scale is None:
            return None
        needed = max(needed, scale)
    return min(float(math.ceil(width * needed * KEEP_MARGIN)), limit)


def _lost_text(changes: tuple[Change, ...], width: float) -> str:
    one = len(changes) == 1
    them = "it" if one else "them"
    reasons = {change.reason for change in changes}
    too = reasons.pop() if len(reasons) == 1 else "too small or thin"
    actions = {change.action for change in changes}
    if actions == {"removed"}:
        done = "left out"
    elif actions == {"merged"}:
        done = f"merged into the color next to {them}"
    else:
        done = f"merged into the color next to {them} or left out"
    shapes = "1 shape is" if one else f"{len(changes)} shapes are"
    were = "it was" if one else "they were"
    return f"{shapes} {too} to stitch at {width:g} mm wide, so {were} {done}."


def _no_room_text(changes: tuple[Change, ...], facts: DesignFacts, limit: float) -> str:
    them = "it" if len(changes) == 1 else "them"
    where = f"a {PLACEMENTS[facts.placement].label}" if facts.placement else "this hoop"
    return f"Even {limit:g} mm wide, the most {where} takes, is not enough to keep {them}."


def _near_minimum(layers: tuple[StitchLayer, ...], min_feature_mm: float) -> Advice | None:
    limit = NEAR_MIN_FACTOR * min_feature_mm
    small = _numbers(layers, lambda shape: shape.length_mm < limit)
    if not small:
        return None
    message = f"{_count(len(small), 'shape')} under {limit:g} mm may not show clearly."
    return Advice(NEAR_MINIMUM_SIZE, "info", message, small)


def _satin(layers: tuple[StitchLayer, ...]) -> Advice | None:
    candidates = _numbers(layers, lambda shape: shape.satin_candidate)
    if not candidates:
        return None
    fills = _count(len(candidates), "long narrow fill")
    message = f"{fills} would look better as satin, which comes later."
    return Advice(SATIN_CANDIDATES, "info", message, candidates)


def _trims(estimate: StitchEstimate) -> Advice | None:
    trim_time = estimate.trims * TRIM_COST_STITCHES
    if estimate.total <= 0 or trim_time <= TRIM_TIME_SHARE * estimate.total:
        return None
    share = round(100 * trim_time / estimate.total)
    message = (
        f"{_count(estimate.trims, 'trim')} add about {share}% to the sewing time (a trim "
        f"takes about as long as {TRIM_COST_STITCHES} stitches)."
    )
    return Advice(TOO_MANY_TRIMS, "info", message)


def fit_advice(
    art_size: tuple[float, float],
    width_mm: float,
    hoop_mm: tuple[float, float],
    placement: str | None = None,
) -> Advice | None:
    """does_not_fit when the design at this width is bigger than the hoop, else None.

    The analysis and the API both use this, so a caller hears the same words before a
    run and when a run is refused. art_size may be in pixels or mm: only its
    proportions matter.
    """
    art_width, art_height = art_size
    problem = hoop_problem(width_mm, width_mm * art_height / art_width, hoop_mm)
    if problem is None:
        return None
    widest = widest_width(art_size, hoop_mm, placement)
    if widest < MIN_WIDTH_MM:
        return Advice(DOES_NOT_FIT, "problem", problem)
    message = f"{problem} At {widest:g} mm wide it fits."
    return Advice(DOES_NOT_FIT, "problem", message, suggestion=Suggestion("width_mm", widest))


def colors_before_run(
    colors_found: int, colors_kept: int, max_colors: int, is_flat_art: bool
) -> Advice | None:
    """The color advice the report will give, said before the run. Same code, same
    suggestion; only the tense differs."""
    if colors_found <= max_colors:
        return None
    if not is_flat_art:
        message = (
            f"The artwork is a photo or gradient, so it will be cut to {colors_kept} thread "
            "colors. Check the preview to see that it still reads well."
        )
        return Advice(PHOTO_REDUCED, "info", message)
    message = (
        f"The artwork has {colors_found} colors and the limit is {max_colors}. The closest "
        f"colors will be merged, each into the bigger one. With {colors_found} colors "
        "allowed, all of them stay."
    )
    suggestion = Suggestion("max_colors", colors_found)
    return Advice(TOO_MANY_COLORS, "warning", message, suggestion=suggestion)


def summary_line(advice: Advice) -> str:
    """One piece of advice as a line for the CLI, with the flag that tries its suggestion."""
    text = f"{advice.code} ({advice.severity}): {advice.message}"
    if advice.shapes:
        shown = ", ".join(advice.shapes[:SHOWN_SHAPES])
        more = len(advice.shapes) - SHOWN_SHAPES
        text += f" Shapes {shown}" + (f" and {more} more." if more > 0 else ".")
    if advice.suggestion:
        flag = SUGGESTION_FLAGS[advice.suggestion.setting]
        text += f" Try {flag} {advice.suggestion.value:g}."
    return text


def _numbers(layers: tuple[StitchLayer, ...], test: Callable[[Shape], bool]) -> tuple[str, ...]:
    return tuple(
        f"{color}.{number}"
        for color, layer in enumerate(layers, start=1)
        for number, shape in enumerate(layer.shapes, start=1)
        if test(shape)
    )


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" + ("" if number == 1 else "s")
