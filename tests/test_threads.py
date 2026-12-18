import os

import pytest

from stitchprep.core.config import ConfigError
from stitchprep.core.threads import (
    MAX_CHART_BYTES,
    ThreadChartError,
    load_chart,
    nearest_thread,
    parse_chart,
)

HEADER = "GIMP Palette\nName: Test threads\nColumns: 4\n# RGB Value\t\tColor Name Number\n"


def test_the_bundled_chart_is_brothers_pes_colors():
    chart = load_chart()

    assert chart.name == "Brother PES 64"
    assert len(chart.threads) == 63
    assert chart.threads[0].name == "Prussian Blue (PES 1)"
    assert chart.threads[0].color == (14, 31, 124)


def test_reads_ink_stitch_charts_with_tabs_and_padded_names():
    text = HEADER + (
        "183\t195\t197\t                Celestial Blue   1610\n"
        "233 232 222\t       \t          Ghost White\t  0003\n"
    )

    chart = parse_chart(text, "test.gpl")

    assert chart.name == "Test threads"
    assert [thread.name for thread in chart.threads] == ["Celestial Blue 1610", "Ghost White 0003"]
    assert chart.threads[1].color == (233, 232, 222)


def test_blank_lines_and_comments_are_skipped_and_a_nameless_thread_gets_its_hex():
    chart = parse_chart(HEADER + "\n# a comment\n10 20 30\n", "test.gpl")

    assert [thread.name for thread in chart.threads] == ["#0a141e"]


def test_a_file_that_is_not_a_gimp_palette_is_refused():
    with pytest.raises(ThreadChartError, match="GIMP Palette"):
        parse_chart("R,G,B,Name\n0,0,0,Black\n", "threads.csv")


@pytest.mark.parametrize("line", ["0 0 black", "0 0 256 Too bright", "-1 0 0 Negative", "12"])
def test_a_bad_color_line_is_refused_with_its_line_number(line):
    with pytest.raises(ThreadChartError, match="line 6"):
        parse_chart(HEADER + "0 0 0 Black\n" + line + "\n", "test.gpl")


def test_a_chart_with_no_colors_is_refused():
    with pytest.raises(ThreadChartError, match="no thread colors"):
        parse_chart(HEADER, "test.gpl")


def test_a_missing_file_is_refused_with_its_path(tmp_path):
    missing = tmp_path / "nope.gpl"

    with pytest.raises(ThreadChartError, match="nope.gpl"):
        load_chart(missing)


def test_a_chart_problem_is_a_settings_problem():
    assert issubclass(ThreadChartError, ConfigError)


def test_loads_a_chart_from_a_file(tmp_path):
    path = tmp_path / "mine.gpl"
    path.write_text(HEADER + "255 255 255 White 0010\n", encoding="utf-8")

    chart = load_chart(path)

    assert chart.threads[0].name == "White 0010"


def test_a_chart_saved_on_windows_with_a_byte_order_mark_loads(tmp_path):
    path = tmp_path / "windows.gpl"
    path.write_bytes(b"\xef\xbb\xbfGIMP Palette\r\nName: Mine\r\n1 2 3 Dark\r\n")

    chart = load_chart(path)

    assert chart.name == "Mine"
    assert chart.threads[0].color == (1, 2, 3)


def test_control_characters_are_taken_out_of_names():
    text = "GIMP Palette\nName: Bad\x1b[31m chart\n0 0 0 Black\x07 0020\n"

    chart = parse_chart(text, "test.gpl")

    assert chart.name == "Bad[31m chart"
    assert chart.threads[0].name == "Black 0020"


def test_a_folder_is_refused_as_not_a_file(tmp_path):
    with pytest.raises(ThreadChartError, match="not a file"):
        load_chart(tmp_path)


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs named pipes")
def test_a_named_pipe_is_refused_without_reading_it(tmp_path):
    pipe = tmp_path / "pipe.gpl"
    os.mkfifo(pipe)

    with pytest.raises(ThreadChartError, match="not a file"):
        load_chart(pipe)


def test_a_file_over_the_size_limit_is_refused(tmp_path):
    path = tmp_path / "huge.gpl"
    path.write_bytes(b"GIMP Palette\n" + b"#" * MAX_CHART_BYTES)

    with pytest.raises(ThreadChartError, match="too big"):
        load_chart(path)


def test_an_exact_color_matches_with_no_difference():
    match = nearest_thread((0, 0, 0), load_chart())

    assert match.thread.name == "Black (PES 20)"
    assert match.delta_e == pytest.approx(0)


def test_the_nearest_thread_is_the_closest_looking_one():
    chart = parse_chart(HEADER + "0 0 255 Blue\n255 0 0 Red\n0 128 0 Green\n", "test.gpl")

    match = nearest_thread((200, 40, 40), chart)

    assert match.thread.name == "Red"
    assert match.delta_e > 0
