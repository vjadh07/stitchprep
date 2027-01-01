import argparse
import json
import re
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from PIL import Image

from stitchprep.cli import main, parse_hoop

FIXTURES = Path(__file__).parent / "fixtures"
LOGO = FIXTURES / "logo.png"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("100x100", (100.0, 100.0)),
        ("130X180", (130.0, 180.0)),
        ("100 x 150", (100.0, 150.0)),
        ("127.5x177.8", (127.5, 177.8)),
    ],
)
def test_parse_hoop_reads_width_by_height(text, expected):
    assert parse_hoop(text) == expected


@pytest.mark.parametrize("text", ["100", "x100", "100x", "axb", "-10x10", "0x100", "100x100x100"])
def test_parse_hoop_rejects_bad_input(text):
    with pytest.raises(argparse.ArgumentTypeError):
        parse_hoop(text)


def test_writes_the_svg_and_prints_a_summary(capsys, tmp_path):
    out = tmp_path / "out.svg"

    code = main([str(LOGO), "--width", "80", "--colors", "4", "--hoop", "100x100", "-o", str(out)])

    printed = capsys.readouterr().out
    assert code == 0
    assert ET.parse(out).getroot().get("width") == "80mm"
    assert "80 x 80 mm" in printed
    assert "4 of max 4" in printed
    assert "fill, 0 running stitch" in printed
    assert "satin candidate" in printed
    assert "rules " in printed
    assert "stitches (estimate)" in printed
    assert "Brother PES 64" in printed
    assert "warnings " in printed
    assert f"wrote {out}" in printed


def test_output_defaults_to_input_name_with_svg_extension(tmp_path):
    art = tmp_path / "art.png"
    shutil.copy(LOGO, art)

    assert main([str(art)]) == 0
    assert (tmp_path / "art.svg").is_file()


def test_report_flag_writes_the_json_report(capsys, tmp_path):
    report = tmp_path / "r.json"

    code = main([str(LOGO), "-o", str(tmp_path / "out.svg"), "--report", str(report)])

    data = json.loads(report.read_text(encoding="utf-8"))
    assert code == 0
    assert data["estimated_stitches"] > 0
    assert len(data["colors"]) == 4
    assert f"wrote {report}" in capsys.readouterr().out


def test_threads_flag_matches_against_your_own_chart(tmp_path):
    chart = tmp_path / "mine.gpl"
    chart.write_text("GIMP Palette\nName: My threads\n0 0 128 Navy 1\n255 255 255 White 2\n")
    report = tmp_path / "r.json"

    code = main([str(LOGO), "-o", str(tmp_path / "out.svg"), "--threads", str(chart),
                 "--report", str(report)])

    data = json.loads(report.read_text(encoding="utf-8"))
    assert code == 0
    assert data["thread_chart"] == "My threads"
    assert {line["thread"] for line in data["colors"]} <= {"Navy 1", "White 2"}


def test_a_bad_thread_chart_is_reported_cleanly(capsys, tmp_path):
    chart = tmp_path / "threads.csv"
    chart.write_text("R,G,B,Name\n")

    code = main([str(LOGO), "-o", str(tmp_path / "out.svg"), "--threads", str(chart)])

    assert code == 2
    assert "GIMP Palette" in capsys.readouterr().err
    assert not (tmp_path / "out.svg").exists()


def test_unwritable_report_is_reported_cleanly(capsys, tmp_path):
    report = tmp_path / "no_such_folder" / "r.json"

    code = main([str(LOGO), "-o", str(tmp_path / "out.svg"), "--report", str(report)])

    assert code == 2
    assert "could not write" in capsys.readouterr().err


def test_missing_input_file_is_an_error(capsys, tmp_path):
    code = main([str(tmp_path / "nope.png")])

    assert code == 2
    assert "not found" in capsys.readouterr().err


def test_unsupported_file_type_is_an_error(capsys, tmp_path):
    art = tmp_path / "art.gif"
    art.write_bytes(b"GIF89a")

    code = main([str(art)])

    assert code == 2
    assert ".gif" in capsys.readouterr().err


def test_design_wider_than_hoop_is_reported_cleanly(capsys):
    code = main([str(LOGO), "--width", "150", "--hoop", "100x100"])

    assert code == 2
    assert "hoop" in capsys.readouterr().err


def test_design_taller_than_hoop_is_reported_cleanly(capsys, tmp_path):
    tall = tmp_path / "tall.png"
    Image.new("RGB", (100, 300), "black").save(tall)

    code = main([str(tall), "-o", str(tmp_path / "out.svg")])

    assert code == 2
    assert "taller" in capsys.readouterr().err


def test_unwritable_output_is_reported_cleanly(capsys, tmp_path):
    code = main([str(LOGO), "-o", str(tmp_path / "no_such_folder" / "out.svg")])

    assert code == 2
    assert "could not write" in capsys.readouterr().err


def test_a_placement_sets_the_width_and_hoop(capsys, tmp_path):
    out = tmp_path / "out.svg"

    code = main([str(LOGO), "--placement", "full_front", "-o", str(out)])

    printed = capsys.readouterr().out
    assert code == 0
    # The logo is square, so a full front holds it to 152 mm tall and wide.
    assert ET.parse(out).getroot().get("width") == "152mm"
    assert "placement   full front" in printed
    assert "Width cut to 152 mm" in printed


def test_a_given_width_wins_over_the_placement(tmp_path):
    out = tmp_path / "out.svg"
    report = tmp_path / "out.json"

    args = ["--placement", "full_front", "--width", "120", "-o", str(out), "--report", str(report)]
    code = main([str(LOGO), *args])

    assert code == 0
    data = json.loads(report.read_text())
    assert data["width_mm"] == 120
    assert data["hoop_mm"] == [298, 380]


def test_art_too_tall_for_the_placement_is_a_plain_error(capsys, tmp_path):
    tall = tmp_path / "tall.png"
    Image.new("RGB", (100, 1000), "black").save(tall)

    code = main([str(tall), "--placement", "cap_front", "-o", str(tmp_path / "out.svg")])

    assert code == 2
    assert "too tall for a cap front" in capsys.readouterr().err


def test_an_unknown_placement_is_refused(capsys):
    with pytest.raises(SystemExit):
        main([str(LOGO), "--placement", "pocket"])
    assert "left_chest" in capsys.readouterr().err


# Fabric and --analyze


def test_the_fabric_is_shown_with_the_design_and_its_stabilizer(capsys, tmp_path):
    out = tmp_path / "out.json"
    svg = tmp_path / "out.svg"
    code = main([str(LOGO), "--fabric", "fleece", "-o", str(svg), "--report", str(out)])

    printed = capsys.readouterr().out
    assert code == 0
    assert "fabric      fleece or pile (fleece, terry, velvet)" in printed
    assert "stabilizer  Use a cut-away backing, and a water-soluble topping" in printed
    report = json.loads(out.read_text(encoding="utf-8"))
    assert (report["fabric"], report["stabilizer"]["topping"]) == ("fleece", "water-soluble")


def test_a_lost_detail_comes_with_the_width_to_try(capsys, tmp_path):
    # At 50 mm three crumbs of the text are too small to stitch.
    text = FIXTURES / "text.png"
    code = main([str(text), "--width", "50", "-o", str(tmp_path / "out.svg")])

    printed = capsys.readouterr().out
    assert code == 0
    assert "details_lost (warning):" in printed
    assert "Try --width 81." in printed


def test_on_a_sleeve_the_logos_thin_white_ring_is_kept_as_a_line(capsys, tmp_path):
    # Under 1 mm wide, with navy on both sides: a line drawn on the navy, not lost.
    code = main([str(LOGO), "--placement", "sleeve", "-o", str(tmp_path / "out.svg")])

    printed = capsys.readouterr().out
    assert code == 0
    assert "details_lost" not in printed


def test_an_unknown_fabric_is_refused(capsys):
    with pytest.raises(SystemExit):
        main([str(LOGO), "--fabric", "silk"])
    assert "knit" in capsys.readouterr().err


def test_analyze_prints_what_it_found_and_makes_no_design(capsys, tmp_path):
    art = tmp_path / "art.png"
    shutil.copy(LOGO, art)

    code = main([str(art), "--analyze"])

    printed = capsys.readouterr().out
    assert code == 0
    assert "flat art, 4 colors found (max 6)" in printed
    assert "placements" in printed
    assert "left chest" in printed
    assert "missing     2:" in printed
    assert not (tmp_path / "art.svg").exists()


def test_analyze_uses_the_choices(capsys):
    code = main([str(LOGO), "--analyze", "--placement", "left_chest", "--fabric", "knit"])

    printed = capsys.readouterr().out
    assert code == 0
    assert "90 mm wide, the usual width for a left chest." in printed
    assert "missing     nothing" in printed


def test_analyze_with_report_writes_the_analysis_json(capsys, tmp_path):
    out = tmp_path / "analysis.json"

    code = main([str(LOGO), "--analyze", "--report", str(out)])

    data = json.loads(out.read_text(encoding="utf-8"))
    assert code == 0
    assert data["analysis_version"] == 3
    assert len(data["placements"]) == 5
    assert data["advice"] == []
    assert f"wrote {out}" in capsys.readouterr().out


def test_analyze_reports_a_design_that_does_not_fit_without_failing(capsys):
    code = main([str(LOGO), "--analyze", "--width", "150"])

    printed = capsys.readouterr().out
    assert code == 0
    assert "does not fit" in printed
    assert "wider than the 100 mm hoop" in printed
    assert "does_not_fit (problem):" in printed
    assert "Try --width 100." in printed


def test_analyze_cannot_write_an_svg(capsys, tmp_path):
    code = main([str(LOGO), "--analyze", "-o", str(tmp_path / "out.svg")])

    assert code == 2
    assert "--analyze" in capsys.readouterr().err


def test_analyze_of_a_broken_file_is_a_plain_error(capsys, tmp_path):
    broken = tmp_path / "broken.png"
    broken.write_bytes(b"not an image")

    code = main([str(broken), "--analyze"])

    assert code == 2
    assert "Could not read the artwork" in capsys.readouterr().err


TRY = re.compile(r"Try (--width|--colors) (\d+(?:\.\d+)?)\.")
SETTINGS = {"--width": "width_mm", "--colors": "max_colors"}
# The app's success samples, the same steps through the CLI: a run, or a look with
# --analyze, prints a suggestion, and running again with it helps. (art, flags, look first,
# the advice that suggests the change)
FOLLOWED = [
    pytest.param(
        "logo.png",
        ["--placement", "left_chest", "--fabric", "fleece", "--colors", "2"],
        False,
        "too_many_colors",
        id="logo-colors",
    ),
    pytest.param(
        "text.png", ["--width", "50", "--fabric", "woven"], False, "details_lost", id="text-width"
    ),
    pytest.param(
        "lineart.png",
        ["--placement", "left_chest", "--fabric", "knit", "--width", "120"],
        True,
        "does_not_fit",
        id="lineart-fit",
    ),
    pytest.param(
        "gradient.png",
        ["--placement", "sleeve", "--fabric", "knit", "--width", "120"],
        True,
        "does_not_fit",
        id="gradient-fit",
    ),
    pytest.param(
        "photo.jpg",
        ["--width", "120", "--colors", "4", "--fabric", "woven"],
        True,
        "does_not_fit",
        id="photo-fit",
    ),
]


@pytest.mark.parametrize(("art", "flags", "look_first", "code"), FOLLOWED)
def test_running_again_with_the_printed_suggestion_helps(
    capsys, tmp_path, art, flags, look_first, code
):
    first_out = tmp_path / "first.json"
    first = [str(FIXTURES / art), *flags, "--report", str(first_out)]
    first += ["--analyze"] if look_first else ["-o", str(tmp_path / "first.svg")]
    assert main(first) == 0
    line = next(line for line in capsys.readouterr().out.splitlines() if f"{code} (" in line)
    flag, value = TRY.search(line).groups()

    second_out = tmp_path / "second.json"
    again = [str(FIXTURES / art), *flags, flag, value, "-o", str(tmp_path / "second.svg")]
    assert main([*again, "--report", str(second_out)]) == 0
    second = json.loads(second_out.read_text(encoding="utf-8"))
    assert second[SETTINGS[flag]] == float(value)
    codes = [advice["code"] for advice in second["warnings"]]
    if code == "details_lost" and code in codes:
        # A bigger size can bring a speck up to a shape the rules drop: it was lost at the
        # first size too, as a speck, so fewer shapes lost is what the suggestion promises.
        first_report = json.loads(first_out.read_text(encoding="utf-8"))
        assert len(second["changes"]) < len(first_report["changes"])
    else:
        assert code not in codes
