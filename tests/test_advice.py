import math

from shapely.geometry import MultiLineString, Polygon, box

from stitchprep.core.advice import (
    DETAILS_LOST,
    DOES_NOT_FIT,
    KEEP_MARGIN,
    LOW_RESOLUTION,
    NEAR_MINIMUM_SIZE,
    PHOTO_REDUCED,
    SATIN_CANDIDATES,
    THIN_LINES,
    TOO_MANY_COLORS,
    TOO_MANY_TRIMS,
    TOO_TALL_FOR_PLACEMENT,
    TRIM_COST_STITCHES,
    DesignFacts,
    Suggestion,
    fit_advice,
    report_advice,
)
from stitchprep.core.config import Config, hoop_problem
from stitchprep.core.estimate import StitchEstimate
from stitchprep.core.params import FillParams, RunningParams
from stitchprep.core.rules import Change, Shape, StitchLayer, StitchType

NAVY, ORANGE, WHITE = (29, 43, 83), (228, 87, 46), (250, 246, 238)
FILL = FillParams(0, 0.4, 4.0, True, 90, 0.4)


def fill(area: Polygon, satin: bool = False, length: float = 20.0) -> Shape:
    return Shape(StitchType.FILL, area, None, 4.0, length, satin, params=FILL)


def running(length: float = 10.0) -> Shape:
    route = MultiLineString([[(0, 50), (length, 50)]])
    params = RunningParams(2.0, route, trim_after=False)
    return Shape(StitchType.RUNNING, route.buffer(0.2), route, 0.4, length, False, params)


LAYERS = (
    StitchLayer(NAVY, (fill(box(0, 0, 40, 40)), fill(box(50, 0, 70, 4), satin=True))),
    StitchLayer(ORANGE, (running(), running(length=1.5))),
)
CLEAN = (StitchLayer(NAVY, (fill(box(0, 0, 40, 40)),)),)
ESTIMATE = StitchEstimate(total=4321, per_color=(4000, 321), trims=1, color_changes=1)
QUIET = StitchEstimate(total=3000, per_color=(3000,), trims=0, color_changes=0)


def sliver(width: float, action: str = "merged", reason: str = "too thin") -> Change:
    """A thin strip between two colors, 20 mm long, like the logo's white ring."""
    strip = box(10, 20, 30, 20 + width)
    merged_into = NAVY if action == "merged" else None
    return Change(action, reason, WHITE, merged_into, strip.area, (20, 20), width, 20, strip, True)


def dot(size: float, action: str = "removed") -> Change:
    """A dot on fabric too small to stitch."""
    spot = box(40, 40, 40 + size, 40 + size)
    merged_into = NAVY if action == "merged" else None
    center = (40 + size / 2, 40 + size / 2)
    return Change(
        action, "too small", ORANGE, merged_into, spot.area, center, size, size, spot, False
    )


def advise(
    layers=LAYERS,
    estimate=ESTIMATE,
    changes=(),
    config=None,
    size_mm=(90.0, 60.0),
    placement=None,
    colors_found=2,
    is_flat_art=True,
):
    facts = DesignFacts(size_mm, placement, colors_found, is_flat_art)
    return report_advice(layers, estimate, changes, config or Config(), facts)


def find(advice, code):
    matches = [item for item in advice if item.code == code]
    assert len(matches) <= 1
    return matches[0] if matches else None


def test_a_clean_design_has_no_advice():
    assert advise(layers=CLEAN, estimate=QUIET, colors_found=1) == ()


def test_flat_art_with_too_many_colors_suggests_allowing_them_all():
    found = find(advise(colors_found=5, config=Config(max_colors=2)), TOO_MANY_COLORS)

    assert found.severity == "warning"
    assert "5 colors and the limit is 2" in found.message
    assert found.suggestion == Suggestion("max_colors", 5)


def test_a_photo_cut_to_fewer_colors_is_only_info():
    advice = advise(colors_found=12, is_flat_art=False, config=Config(max_colors=2))
    found = find(advice, PHOTO_REDUCED)

    assert found.severity == "info"
    assert "photo or gradient" in found.message
    assert found.suggestion is None
    assert find(advice, TOO_MANY_COLORS) is None


def test_no_color_advice_when_the_colors_fit():
    advice = advise(colors_found=2, config=Config(max_colors=2))

    assert find(advice, TOO_MANY_COLORS) is None and find(advice, PHOTO_REDUCED) is None


def test_details_near_the_minimum_size_are_info_with_their_shape_numbers():
    # The 1.5 mm line is under twice the 1 mm minimum feature size.
    found = find(advise(), NEAR_MINIMUM_SIZE)

    assert (found.severity, found.shapes, found.suggestion) == ("info", ("2.2",), None)


def test_satin_candidates_are_info_with_their_shape_numbers():
    found = find(advise(), SATIN_CANDIDATES)

    assert (found.severity, found.shapes) == ("info", ("1.2",))


def test_trims_over_a_quarter_of_the_sewing_time_are_info():
    many = StitchEstimate(total=1000, per_color=(500, 500), trims=3, color_changes=1)
    few = StitchEstimate(total=1000, per_color=(500, 500), trims=2, color_changes=1)

    assert 3 * TRIM_COST_STITCHES > 0.25 * 1000 >= 2 * TRIM_COST_STITCHES
    found = find(advise(estimate=many), TOO_MANY_TRIMS)
    assert found.severity == "info" and "3 trims" in found.message
    assert find(advise(estimate=few), TOO_MANY_TRIMS) is None


def test_warnings_come_before_info():
    config = Config(max_colors=2, target_width_mm=60)
    advice = advise(changes=(sliver(0.8),), size_mm=(60.0, 60.0), colors_found=5, config=config)
    severities = [item.severity for item in advice]

    assert severities == sorted(severities, key=lambda severity: severity != "warning")
    assert [item.code for item in advice][:2] == [TOO_MANY_COLORS, DETAILS_LOST]


def test_lost_details_suggest_the_smallest_width_that_keeps_them_with_margin():
    # 0.8 mm wide at 60 mm: it fills from 1 mm, at 75 mm wide, plus the margin.
    config = Config(target_width_mm=60)
    found = find(advise(changes=(sliver(0.8),), size_mm=(60.0, 60.0), config=config), DETAILS_LOST)

    assert found.severity == "warning"
    assert found.suggestion == Suggestion("width_mm", math.ceil(75 * KEEP_MARGIN))  # 79
    assert found.message == (
        "1 shape is too thin to stitch at 60 mm wide, so it was merged into the color next "
        f"to it. At {found.suggestion.value:g} mm wide it would be stitched."
    )


def test_the_width_that_keeps_details_never_passes_the_hoop():
    # Needs 75 mm, and 75 plus the margin passes the 78 mm hoop: the hoop wins.
    config = Config(target_width_mm=60, hoop_width_mm=78, hoop_height_mm=78)
    found = find(advise(changes=(sliver(0.8),), size_mm=(60.0, 60.0), config=config), DETAILS_LOST)

    assert found.suggestion == Suggestion("width_mm", 78)


def test_with_no_room_to_keep_them_there_is_no_suggestion_and_it_says_why():
    # 0.3 mm wide needs 3.3 times the size: 300 mm, far past a 100 mm hoop.
    found = find(advise(changes=(sliver(0.3), sliver(0.3))), DETAILS_LOST)

    assert found.suggestion is None
    assert found.message.endswith(
        "Even 100 mm wide, the most this hoop takes, is not enough to keep them."
    )


def test_a_placement_limits_the_width_that_keeps_details():
    # A cap front takes 57 mm of height at most, so square art can't grow to 75 mm.
    config = Config(target_width_mm=50, hoop_width_mm=130, hoop_height_mm=180)
    advice = advise(
        changes=(sliver(0.8),), size_mm=(50.0, 50.0), config=config, placement="cap_front"
    )
    found = find(advice, DETAILS_LOST)

    assert found.suggestion is None
    assert "Even 57 mm wide, the most a cap front takes, is not enough to keep it." in found.message


def test_lost_details_say_what_happened_to_them():
    removed = find(advise(changes=(dot(0.5), dot(0.6))), DETAILS_LOST)
    mixed = find(advise(changes=(dot(0.5), sliver(0.8))), DETAILS_LOST)

    assert removed.message.startswith(
        "2 shapes are too small to stitch at 90 mm wide, so they were left out."
    )
    assert mixed.message.startswith(
        "2 shapes are too small or thin to stitch at 90 mm wide, so they were merged into "
        "the color next to them or left out."
    )


def test_a_photo_gets_no_lost_details_advice():
    advice = advise(changes=(sliver(0.8),), colors_found=12, is_flat_art=False)

    assert find(advice, DETAILS_LOST) is None


# Fit, before a run


def test_a_design_that_fits_needs_no_fit_advice():
    assert fit_advice((800, 800), 90.0, (100.0, 100.0)) is None


def test_a_design_too_wide_for_the_hoop_suggests_the_widest_that_fits():
    advice = fit_advice((800, 400), 120.0, (100.0, 100.0))

    assert advice.code == DOES_NOT_FIT
    assert advice.severity == "problem"
    assert advice.message == f"{hoop_problem(120, 60, (100, 100))} At 100 mm wide it fits."
    assert advice.suggestion == Suggestion("width_mm", 100)


def test_a_design_too_tall_for_the_hoop_suggests_a_width_where_its_height_fits():
    advice = fit_advice((400, 800), 90.0, (100.0, 100.0))

    assert advice.suggestion == Suggestion("width_mm", 50)


def test_the_placement_limits_the_width_that_fits():
    advice = fit_advice((800, 800), 120.0, (100.0, 100.0), placement="sleeve")

    assert advice.suggestion == Suggestion("width_mm", 95)


def test_when_no_width_fits_there_is_no_suggestion():
    advice = fit_advice((100, 5000), 20.0, (100.0, 100.0))

    assert advice.code == DOES_NOT_FIT
    assert advice.suggestion is None
    assert advice.message == hoop_problem(20, 1000, (100, 100))


def test_every_code_is_snake_case_and_appears_once():
    codes = [
        TOO_MANY_COLORS,
        PHOTO_REDUCED,
        DETAILS_LOST,
        NEAR_MINIMUM_SIZE,
        SATIN_CANDIDATES,
        TOO_MANY_TRIMS,
        DOES_NOT_FIT,
        TOO_TALL_FOR_PLACEMENT,
        LOW_RESOLUTION,
        THIN_LINES,
    ]

    assert len(set(codes)) == len(codes)
    assert all(code.replace("_", "").isalpha() and code.islower() for code in codes)
