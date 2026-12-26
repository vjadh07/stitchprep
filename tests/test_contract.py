"""The report and the analysis keep their JSON shape until their version goes up.

Callers (the API and the programs behind it) read these files by key, so a renamed key or
a number that turns into a string breaks them without any error here. The shape of real
runs is checked against the one saved in tests/contract/ for the current version:

- every key and type a run gives must be in the saved shape,
- every key in the saved shape must still be given by some run.

A type the saved shape allows but no run gave this time (a suggestion that is null in
every run) is fine, so a change in what the engine finds doesn't break the test.

To change the shape on purpose: raise REPORT_VERSION or ANALYSIS_VERSION, then write the
new shape with STITCHPREP_WRITE_CONTRACT=1 .venv/bin/python -m pytest tests/test_contract.py
"""

from __future__ import annotations

import io
import json
import os
from functools import reduce
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageDraw

from stitchprep.core import analyze as analysis
from stitchprep.core import report
from stitchprep.core.analyze import ANALYSIS_VERSION
from stitchprep.core.config import Config
from stitchprep.core.pipeline import prepare
from stitchprep.core.report import REPORT_VERSION

FIXTURES = Path(__file__).parent / "fixtures"
CONTRACT = Path(__file__).parent / "contract"
WRITE = "STITCHPREP_WRITE_CONTRACT"
ART = ("logo.png", "lineart.png", "text.png", "gradient.png", "photo.jpg")
MISSING = "missing"  # a key some objects at this place don't have
NO_ITEMS = "no items seen"  # every list at this place was empty

Shape = Any


def shape_of(value: Any) -> Shape:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return {"list of": reduce(merge, (shape_of(item) for item in value), NO_ITEMS)}
    return {"object": {key: shape_of(item) for key, item in sorted(value.items())}}


def alternatives(shape: Shape) -> list[Shape]:
    return shape["any of"] if isinstance(shape, dict) and "any of" in shape else [shape]


def merge(a: Shape, b: Shape) -> Shape:
    """One shape that allows both."""
    found = alternatives(a) + alternatives(b)
    scalars = sorted({s for s in found if isinstance(s, str)})
    objects = [s["object"] for s in found if isinstance(s, dict) and "object" in s]
    lists = [s["list of"] for s in found if isinstance(s, dict) and "list of" in s]
    merged: list[Shape] = list(scalars)
    if objects:
        merged.append({"object": reduce(_merge_objects, objects)})
    if lists:
        merged.append({"list of": reduce(merge, lists)})
    if len(merged) > 1 and NO_ITEMS in merged:
        merged.remove(NO_ITEMS)
    return merged[0] if len(merged) == 1 else {"any of": merged}


def _merge_objects(a: dict[str, Shape], b: dict[str, Shape]) -> dict[str, Shape]:
    return {key: merge(a.get(key, MISSING), b.get(key, MISSING)) for key in sorted(a | b)}


def problems(seen: Shape, allowed: Shape, where: str = "") -> list[str]:
    """How the shape of the runs breaks the saved one. Empty when it fits."""
    found: list[str] = []
    allowed_alternatives = alternatives(allowed)
    for shape in alternatives(seen):
        if isinstance(shape, str):
            if shape not in allowed_alternatives and shape != NO_ITEMS:
                found.append(f"{where or 'top'} is {shape}, the saved shape allows {allowed}")
            continue
        kind = "object" if "object" in shape else "list of"
        match = next((s for s in allowed_alternatives if isinstance(s, dict) and kind in s), None)
        if match is None:
            kind_name = kind.split()[0]
            found.append(f"{where or 'top'} is now a {kind_name}, which the saved shape lacks")
        elif kind == "list of":
            found += problems(shape[kind], match[kind], f"{where}[]")
        else:
            found += _object_problems(shape["object"], match["object"], where)
    return found


def _object_problems(seen: dict[str, Shape], allowed: dict[str, Shape], where: str) -> list[str]:
    found = [f"{where}.{key} is new" for key in seen if key not in allowed]
    found += [
        f"{where}.{key} is gone"
        for key, shape in allowed.items()
        if key not in seen and MISSING not in alternatives(shape)
    ]
    for key in seen.keys() & allowed.keys():
        found += problems(seen[key], allowed[key], f"{where}.{key}")
    return found


def check(name: str, version: int, seen: Shape) -> None:
    path = CONTRACT / f"{name}-v{version}.json"
    if os.environ.get(WRITE) == "1":
        if path.is_file() and problems(seen, json.loads(path.read_text())):
            pytest.fail(f"The {name} shape changed but is still version {version}: raise it first.")
        path.write_text(json.dumps(seen, indent=2) + "\n", encoding="utf-8")
    assert path.is_file(), f"No saved {name} shape for version {version}. Write it with {WRITE}=1."
    found = problems(seen, json.loads(path.read_text(encoding="utf-8")))
    assert not found, (
        f"The {name}'s JSON shape changed: " + "; ".join(found) + ". If that is on purpose, "
        f"raise its version, then write the new shape with {WRITE}=1 (see this file's top)."
    )


def tall_art() -> bytes:
    image = Image.new("RGB", (200, 800), "white")
    ImageDraw.Draw(image).rectangle((20, 20, 180, 780), fill="navy")
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


@pytest.fixture(scope="module")
def reports() -> list[dict[str, Any]]:
    results = [prepare(FIXTURES / name) for name in ART]
    # A lost detail with a width to try, a fabric with its stabilizer, and a color limit.
    sleeve = Config(target_width_mm=75)
    results.append(prepare(FIXTURES / "logo.png", sleeve, placement="sleeve", fabric="knit"))
    results.append(prepare(FIXTURES / "logo.png", Config(max_colors=2)))
    return [json.loads(report.to_json(result.report)) for result in results]


@pytest.fixture(scope="module")
def analyses() -> list[dict[str, Any]]:
    runs = [analysis.analyze(FIXTURES / name) for name in ART]
    runs.append(analysis.analyze(FIXTURES / "logo.png", placement="left_chest", fabric="fleece"))
    runs.append(analysis.analyze(FIXTURES / "logo.png", max_colors=2))  # suggests 4 colors
    runs.append(analysis.analyze(FIXTURES / "lineart.png", width_mm=150))  # doesn't fit
    runs.append(analysis.analyze(tall_art(), placement="cap_front"))  # too tall at any width
    return [json.loads(analysis.to_json(run)) for run in runs]


def test_the_report_keeps_its_shape(reports) -> None:
    assert {r["report_version"] for r in reports} == {REPORT_VERSION}
    check("report", REPORT_VERSION, reduce(merge, map(shape_of, reports)))


def test_the_analysis_keeps_its_shape(analyses) -> None:
    assert {a["analysis_version"] for a in analyses} == {ANALYSIS_VERSION}
    check("analysis", ANALYSIS_VERSION, reduce(merge, map(shape_of, analyses)))


# The check itself


SAVED = {"object": {"count": "integer", "note": {"any of": ["null", "string"]}}}


def test_a_run_that_fits_the_saved_shape_passes() -> None:
    assert problems(shape_of({"count": 3, "note": None}), SAVED) == []


def test_a_new_key_a_gone_key_and_a_changed_type_are_each_caught() -> None:
    assert problems(shape_of({"count": 3, "note": "x", "extra": 1}), SAVED) == [".extra is new"]
    assert problems(shape_of({"count": 3}), SAVED) == [".note is gone"]
    assert problems(shape_of({"count": 3.0, "note": None}), SAVED) == [
        ".count is number, the saved shape allows integer"
    ]


def test_lists_are_checked_item_by_item_and_may_be_empty() -> None:
    saved = shape_of({"items": [{"code": "a"}]})

    assert problems(shape_of({"items": []}), saved) == []
    assert problems(shape_of({"items": [{"code": 1}]}), saved) == [
        ".items[].code is integer, the saved shape allows string"
    ]


def test_merging_runs_allows_what_any_of_them_gave() -> None:
    merged = merge(shape_of({"note": None}), shape_of({"note": "x"}))

    assert merged == {"object": {"note": {"any of": ["null", "string"]}}}


def test_a_key_only_some_runs_give_may_be_left_out() -> None:
    saved = merge(shape_of({"count": 1}), shape_of({"count": 1, "extra": "x"}))

    assert saved == {"object": {"count": "integer", "extra": {"any of": [MISSING, "string"]}}}
    assert problems(shape_of({"count": 2}), saved) == []
