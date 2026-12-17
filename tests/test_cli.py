import argparse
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
    assert "satin " in printed
    assert "rules " in printed
    assert f"wrote {out}" in printed


def test_output_defaults_to_input_name_with_svg_extension(tmp_path):
    art = tmp_path / "art.png"
    shutil.copy(LOGO, art)

    assert main([str(art)]) == 0
    assert (tmp_path / "art.svg").is_file()


def test_report_flag_says_it_is_not_built_yet(capsys, tmp_path):
    code = main([str(LOGO), "-o", str(tmp_path / "out.svg"), "--report", str(tmp_path / "r.json")])

    assert code == 0
    assert "M4" in capsys.readouterr().out
    assert not (tmp_path / "r.json").exists()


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
