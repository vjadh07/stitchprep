import json

import pytest
from shapely.geometry import MultiLineString, Polygon, box

from stitchprep.core.cleanup import Removal
from stitchprep.core.config import Config
from stitchprep.core.estimate import StitchEstimate
from stitchprep.core.params import FillParams, RunningParams
from stitchprep.core.config import ConfigError
from stitchprep.core.garment import FABRICS
from stitchprep.core.report import build_report, summary, to_json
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
    placement=None,
    fabric=None,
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
        placement=placement,
        fabric=fabric,
    )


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
    strip = box(9, 12.4, 11, 12.6)
    change = Change("merged", "too thin", ORANGE, NAVY, 0.4, (10.0, 12.5), 0.2, 2.0, strip, True)

    report = report_for(changes=(change,))

    line = report.changes[0]
    assert (line.action, line.reason, line.color, line.merged_into) == (
        "merged",
        "too thin",
        "#e4572e",
        "#1d2b53",
    )
    assert line.center_mm == (10.0, 12.5)


def test_warnings_are_the_engines_advice_with_codes_and_severity():
    report = report_for(colors_found=5, config=Config(max_colors=2))

    codes = [(warning.code, warning.severity) for warning in report.warnings]
    assert codes[0] == ("too_many_colors", "warning")
    assert ("satin_candidates", "info") in codes


def test_a_clean_design_has_no_warnings():
    layers = (StitchLayer(NAVY, (fill(box(0, 0, 40, 40)),)),)
    estimate = StitchEstimate(total=3000, per_color=(3000,), trims=0, color_changes=0)

    assert report_for(layers=layers, estimate=estimate, colors_found=1).warnings == ()


def test_the_fabric_gives_its_stabilizer_and_the_placement_is_kept():
    report = report_for(placement="left_chest", fabric="fleece")

    assert (report.placement, report.fabric) == ("left_chest", "fleece")
    assert report.stabilizer == FABRICS["fleece"].stabilizer


def test_without_a_fabric_there_is_no_stabilizer():
    report = report_for()

    assert (report.placement, report.fabric, report.stabilizer) == (None, None, None)


@pytest.mark.parametrize("choice", [{"placement": "pocket"}, {"fabric": "silk"}])
def test_an_unknown_placement_or_fabric_is_refused(choice):
    with pytest.raises(ConfigError):
        report_for(**choice)


def test_json_has_everything_and_calls_the_stitch_count_an_estimate():
    data = json.loads(to_json(report_for()))

    assert data["estimated_stitches"] == 4321
    assert data["colors"][0]["thread"] == "Prussian Blue (PES 1)"
    assert {warning["code"] for warning in data["warnings"]} >= {"satin_candidates"}
    assert data["report_version"] == 2


def test_json_gives_each_warning_its_code_severity_and_suggestion():
    report = report_for(colors_found=5, config=Config(max_colors=2), fabric="knit")
    data = json.loads(to_json(report))

    colors = data["warnings"][0]
    assert colors["code"] == "too_many_colors" and colors["severity"] == "warning"
    assert colors["suggestion"] == {"setting": "max_colors", "value": 5}
    satin = next(item for item in data["warnings"] if item["code"] == "satin_candidates")
    assert satin["suggestion"] is None and satin["shapes"] == ["1.2"]
    assert data["stabilizer"]["backing"] == "cut-away"


def test_summary_reads_as_plain_lines():
    lines = summary(report_for())
    text = "\n".join(lines)

    assert "about 4,300 stitches (estimate)" in text
    assert "Prussian Blue (PES 1)" in text
    assert "1 trim" in text
    assert "warnings" in text
    assert "satin_candidates (info):" in text


def test_a_color_sewn_in_two_blocks_counts_as_one_color():
    # Lines drawn on a color sewn later get a second block of their color at the end.
    layers = (*LAYERS, StitchLayer(NAVY, (running(),)))
    estimate = StitchEstimate(total=4400, per_color=(4000, 321, 79), trims=1, color_changes=2)

    report = report_for(layers=layers, estimate=estimate, colors_found=9, is_flat_art=False)

    assert [line.number for line in report.colors] == [1, 2, 3]
    assert any("colors      2 of max 6" in line for line in summary(report))
    [reduced] = [warning for warning in report.warnings if warning.code == "photo_reduced"]
    assert "reduced to 2 thread colors" in reduced.message


def test_summary_tells_how_to_try_a_suggestion():
    text = "\n".join(summary(report_for(colors_found=5, config=Config(max_colors=2))))

    assert "too_many_colors (warning):" in text
    assert "Try --colors 5." in text


def test_summary_gives_the_stabilizer_when_the_fabric_is_known():
    text = "\n".join(summary(report_for(fabric="woven")))

    assert "fabric      woven (twill, denim, canvas)" in text
    assert f"stabilizer  {FABRICS['woven'].stabilizer.advice}" in text
    assert "stabilizer" not in "\n".join(summary(report_for()))


@pytest.mark.parametrize("total, shown", [(4321, "4,300"), (49, "50"), (0, "0")])
def test_summary_rounds_the_estimate(total, shown):
    estimate = StitchEstimate(total=total, per_color=(total, 0), trims=0, color_changes=1)

    assert f"about {shown} stitches (estimate)" in "\n".join(summary(report_for(estimate=estimate)))
