import json

import pytest
from shapely.geometry import MultiLineString, Polygon, box

from stitchprep.core.cleanup import Removal
from stitchprep.core.config import Config
from stitchprep.core.estimate import StitchEstimate
from stitchprep.core.params import FillParams, RunningParams
from stitchprep.core.report import (
    TRIM_COST_STITCHES,
    build_report,
    summary,
    to_json,
)
from stitchprep.core.rules import Change, Shape, StitchLayer, StitchType
from stitchprep.core.threads import load_chart

NAVY, ORANGE, WHITE = (29, 43, 83), (228, 87, 46), (250, 246, 238)
CONFIG = Config()
FILL = FillParams(0, 0.4, 4.0, True, 90, 0.4)


def fill(area: Polygon, satin: bool = False, length: float = 20.0) -> Shape:
    return Shape(StitchType.FILL, area, None, 4.0, length, satin, params=FILL)


def running(length: float = 10.0, trim: bool = False) -> Shape:
    route = MultiLineString([[(0, 50), (length, 50)]])
    params = RunningParams(2.0, route, trim_after=trim)
    return Shape(StitchType.RUNNING, route.buffer(0.2), route, 0.4, length, False, params)


LAYERS = (
    StitchLayer(NAVY, (fill(box(0, 0, 40, 40)), fill(box(50, 0, 70, 4), satin=True))),
    StitchLayer(ORANGE, (running(), running(length=1.5))),
)
ESTIMATE = StitchEstimate(total=4321, per_color=(4000, 321), trims=1, color_changes=1)


def report_for(
    layers=LAYERS,
    estimate=ESTIMATE,
    removals=(),
    changes=(),
    colors_found=2,
    is_flat_art=True,
    config=CONFIG,
):
    return build_report(
        layers,
        estimate,
        load_chart(),
        config,
        size_mm=(90.0, 60.0),
        background=WHITE,
        speck_palette=(NAVY, ORANGE),
        removals=removals,
        changes=changes,
        colors_found=colors_found,
        is_flat_art=is_flat_art,
    )


def _warning(report, kind):
    matches = [warning for warning in report.warnings if warning.kind == kind]
    return matches[0] if matches else None


def test_colors_are_listed_in_stitch_order_with_their_nearest_thread():
    report = report_for()

    assert [line.color for line in report.colors] == ["#1d2b53", "#e4572e"]
    assert [line.number for line in report.colors] == [1, 2]
    assert report.colors[0].thread == "Prussian Blue (PES 1)"
    assert report.colors[0].thread_color == "#0e1f7c"
    assert report.colors[0].delta_e > 0
    assert report.thread_chart == "Brother PES 64"


def test_each_color_has_its_shape_counts_and_stitch_estimate():
    report = report_for()

    assert (report.colors[0].fills, report.colors[0].running) == (2, 0)
    assert (report.colors[1].fills, report.colors[1].running) == (0, 2)
    assert [line.estimated_stitches for line in report.colors] == [4000, 321]


def test_totals_for_the_whole_design():
    report = report_for()

    assert (report.fills, report.running, report.satin_candidates) == (2, 2, 1)
    assert report.estimated_stitches == 4321
    assert (report.trims, report.color_changes) == (1, 1)
    assert report.width_mm == 90.0 and report.height_mm == 60.0
    assert report.background == "#faf6ee"


def test_specks_are_summed_per_color_and_filled_gaps_have_no_color():
    removals = (
        Removal(0, 0.1, (1.0, 1.0), "speck"),
        Removal(0, 0.05, (2.0, 2.0), "speck"),
        Removal(-1, 0.2, (3.0, 3.0), "speck"),
    )

    report = report_for(removals=removals)

    assert [(s.color, s.count, s.area_mm2) for s in report.specks] == [
        ("#1d2b53", 2, 0.15),
        (None, 1, 0.2),
    ]


def test_every_rule_change_is_listed_with_its_reason():
    change = Change("merged", "too thin", ORANGE, NAVY, 0.4, (10.0, 12.5), 0.2, 2.0)

    report = report_for(changes=(change,))

    line = report.changes[0]
    assert (line.action, line.reason, line.color, line.merged_into) == (
        "merged",
        "too thin",
        "#e4572e",
        "#1d2b53",
    )
    assert line.center_mm == (10.0, 12.5)


def test_warns_when_the_artwork_has_more_colors_than_the_limit():
    flat = report_for(colors_found=5, config=Config(max_colors=2))
    photo = report_for(colors_found=12, is_flat_art=False, config=Config(max_colors=2))

    assert "5 colors" in _warning(flat, "too many colors").message
    assert "photo or gradient" in _warning(photo, "too many colors").message
    assert _warning(report_for(), "too many colors") is None


def test_warns_about_details_near_the_minimum_size_with_their_shape_numbers():
    # The 1.5 mm line is under twice the 1 mm minimum feature size.
    warning = _warning(report_for(), "near minimum size")

    assert warning.shapes == ("2.2",)


def test_lists_satin_candidates_by_shape_number():
    warning = _warning(report_for(), "satin candidates")

    assert warning.shapes == ("1.2",)


def test_warns_when_trims_add_more_than_a_quarter_to_the_sewing_time():
    many = StitchEstimate(total=1000, per_color=(500, 500), trims=3, color_changes=1)
    few = StitchEstimate(total=1000, per_color=(500, 500), trims=2, color_changes=1)

    assert 3 * TRIM_COST_STITCHES > 0.25 * 1000 >= 2 * TRIM_COST_STITCHES
    assert "3 trims" in _warning(report_for(estimate=many), "too many trims").message
    assert _warning(report_for(estimate=few), "too many trims") is None


def test_a_clean_design_has_no_warnings():
    layers = (StitchLayer(NAVY, (fill(box(0, 0, 40, 40)),)),)
    estimate = StitchEstimate(total=3000, per_color=(3000,), trims=0, color_changes=0)

    assert report_for(layers=layers, estimate=estimate, colors_found=1).warnings == ()


def test_json_has_everything_and_calls_the_stitch_count_an_estimate():
    data = json.loads(to_json(report_for()))

    assert data["estimated_stitches"] == 4321
    assert data["colors"][0]["thread"] == "Prussian Blue (PES 1)"
    assert {warning["kind"] for warning in data["warnings"]} >= {"satin candidates"}
    assert data["report_version"] == 1


def test_summary_reads_as_plain_lines():
    lines = summary(report_for())
    text = "\n".join(lines)

    assert "about 4,300 stitches (estimate)" in text
    assert "Prussian Blue (PES 1)" in text
    assert "1 trim" in text
    assert "warnings" in text


@pytest.mark.parametrize("total, shown", [(4321, "4,300"), (49, "50"), (0, "0")])
def test_summary_rounds_the_estimate(total, shown):
    estimate = StitchEstimate(total=total, per_color=(total, 0), trims=0, color_changes=1)

    assert f"about {shown} stitches (estimate)" in "\n".join(summary(report_for(estimate=estimate)))
