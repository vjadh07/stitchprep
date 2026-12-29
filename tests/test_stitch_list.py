import pytest

from stitchprep.quality.stitch_list import (
    COLOR_CHANGE,
    END,
    JUMP,
    STITCH,
    TRIM,
    Move,
    StitchList,
    StitchListError,
    load_inkstitch_csv,
    read_inkstitch_csv,
)

# The start of a real Ink/Stitch 3.3.0 CSV export (the logo fixture), cut down to a few
# moves, so the parser is tested on the format Ink/Stitch really writes.
REAL_START = """\
"#","[VAR_NAME]","[VAR_VALUE]"
">","STITCH_COUNT:","{count}"
">","THREAD_COUNT:","1"
">","EXTENTS_LEFT:","-405.00004724999997"
">","COMMAND_JUMP","1"

"#","[METADATA_NAME]","[METADATA]"
"@","name",""

"#","[THREAD_NUMBER]","[HEX_COLOR]","[DESCRIPTION]","[BRAND]","[CATALOG_NUMBER]","[DETAILS]","[WEIGHT]"
"$","0","#0e1f7c","Prussian Blue","New Brothread 40 Colors","007","None","None"
"$","1","#f0f0f0","White","New Brothread 40 Colors","001","None","None"

"#","[STITCH_INDEX]","[STITCH_TYPE]","[X]","[Y]"
"""

REAL_MOVES = """\
"*","0","JUMP","-342.00005250000004","39.49975762984599"
"*","1","STITCH","-342.00005250000004","39.49975762984599"
"*","2","STITCH","-337.22419516265717","33.71692210621677"
"*","3","TRIM","-337.22419516265717","33.71692210621677"
"*","4","COLOR_CHANGE t1 n2","255.98018611666663","236.50664217499997"
"*","5","STITCH","255.98018611666663","236.50664217499997"
"*","6","END","255.98018611666663","236.50664217499997"
"""


def real_csv(moves: str = REAL_MOVES, count: int | None = None) -> str:
    rows = moves.strip().count("\n") + 1
    return REAL_START.format(count=rows if count is None else count) + moves


def test_reads_every_move_in_order_in_mm():
    stitch_list = read_inkstitch_csv(real_csv())

    assert [move.kind for move in stitch_list.moves] == [
        JUMP, STITCH, STITCH, TRIM, COLOR_CHANGE, STITCH, END,
    ]
    first = stitch_list.moves[1]
    assert first.x_mm == pytest.approx(-34.2000053)
    assert first.y_mm == pytest.approx(3.9499758)


def test_reads_the_thread_colors_in_order():
    stitch_list = read_inkstitch_csv(real_csv())

    assert stitch_list.threads == ("#0e1f7c", "#f0f0f0")


def test_needle_points_are_the_stitches_only():
    stitch_list = read_inkstitch_csv(real_csv())

    points = stitch_list.needle_points()

    assert points.shape == (3, 2)
    assert points[0] == pytest.approx([-34.2000053, 3.9499758])


def test_an_unknown_stitch_type_is_refused_by_name():
    moves = REAL_MOVES.replace('"5","STITCH"', '"5","SEQUIN_EJECT"')

    with pytest.raises(StitchListError, match="SEQUIN_EJECT.*move 5"):
        read_inkstitch_csv(real_csv(moves))


def test_a_position_that_is_not_a_number_is_refused():
    second_stitch = '"2","STITCH","-337.22419516265717"'
    moves = REAL_MOVES.replace(second_stitch, '"2","STITCH","left"')

    with pytest.raises(StitchListError, match="move 2"):
        read_inkstitch_csv(real_csv(moves))


def test_a_cut_off_file_is_refused():
    with pytest.raises(StitchListError, match="says 9 moves but has 7"):
        read_inkstitch_csv(real_csv(count=9))


def test_a_file_without_stitches_is_refused():
    moves = '"*","0","JUMP","0","0"\n"*","1","END","0","0"\n'

    with pytest.raises(StitchListError, match="no stitches"):
        read_inkstitch_csv(real_csv(moves))


def test_a_stitch_list_checks_its_own_kinds():
    with pytest.raises(StitchListError, match="sew"):
        StitchList(moves=(Move("sew", 0.0, 0.0),), threads=())


def test_loads_from_a_file(tmp_path):
    path = tmp_path / "design.csv"
    path.write_text(real_csv())

    assert len(load_inkstitch_csv(path).moves) == 7
