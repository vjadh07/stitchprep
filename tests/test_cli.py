import argparse
from pathlib import Path

import pytest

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


def test_valid_run_prints_the_settings_and_exits_zero(capsys):
    code = main([str(LOGO), "--width", "80", "--colors", "4", "--hoop", "100x100"])

    out = capsys.readouterr().out
    assert code == 0
    assert "80" in out
    assert "4" in out
    assert "100 x 100" in out


def test_defaults_come_from_config(capsys):
    code = main([str(LOGO)])

    out = capsys.readouterr().out
    assert code == 0
    assert "90" in out
    assert "6" in out


def test_output_defaults_to_input_name_with_svg_extension(capsys):
    main([str(LOGO)])

    assert "logo.svg" in capsys.readouterr().out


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
