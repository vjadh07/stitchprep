import numpy as np
import pytest
from PIL import Image, ImageDraw

from stitchprep.core.linewidth import MIN_RUN_PX, middles, narrowest_line, thin_share

UNSTITCHED = -1


def canvas(size: tuple[int, int] = (300, 300)) -> np.ndarray:
    return np.full((size[1], size[0]), UNSTITCHED, dtype=np.int16)


def bar(labels: np.ndarray, color: int, top: int, left: int, width: int, length: int) -> None:
    labels[top : top + width, left : left + length] = color


def triangle(size: int = 300) -> np.ndarray:
    image = Image.new("L", (size, size), 0)
    ImageDraw.Draw(image).polygon([(20, 280), (150, 20), (280, 280)], fill=1)
    return np.where(np.asarray(image) > 0, 0, UNSTITCHED).astype(np.int16)


@pytest.mark.parametrize("width", [1, 2, 3, 4, 9, 10, 15])
def test_a_bar_measures_within_half_a_pixel(width: int) -> None:
    labels = canvas()
    bar(labels, 0, top=100, left=20, width=width, length=250)

    assert narrowest_line(middles(labels, colors=1)) == pytest.approx(width, abs=0.5)


def test_the_narrowest_line_is_found_next_to_a_thick_shape() -> None:
    labels = canvas()
    bar(labels, 0, top=20, left=20, width=120, length=120)  # a big block
    bar(labels, 0, top=78, left=140, width=3, length=120)  # a 3 px line out of its side

    assert narrowest_line(middles(labels, colors=1)) == pytest.approx(3, abs=0.5)


def test_sharp_corners_are_not_lines() -> None:
    # Every corner of a triangle tapers to a point, but only over a short run.
    assert narrowest_line(middles(triangle(), colors=1)) is None


def test_solid_shapes_have_no_lines() -> None:
    labels = canvas()
    bar(labels, 0, top=20, left=20, width=120, length=120)
    image = Image.new("L", (300, 300), 0)
    ImageDraw.Draw(image).ellipse((160, 160, 280, 280), fill=1)
    labels[np.asarray(image) > 0] = 1

    assert narrowest_line(middles(labels, colors=2)) is None


def test_a_line_shorter_than_the_least_run_does_not_count() -> None:
    labels = canvas()
    bar(labels, 0, top=20, left=20, width=101, length=101)
    bar(labels, 0, top=70, left=121, width=1, length=MIN_RUN_PX - 3)

    assert narrowest_line(middles(labels, colors=1)) is None


def test_runs_of_two_colors_are_measured_apart() -> None:
    # End to end the two short lines are long enough, but each is its own shape.
    labels = canvas()
    bar(labels, 0, top=20, left=20, width=61, length=61)
    half = MIN_RUN_PX - 3
    bar(labels, 1, top=50, left=81, width=1, length=half)
    bar(labels, 2, top=50, left=81 + half, width=1, length=half)

    assert narrowest_line(middles(labels, colors=3)) is None


def test_no_shapes_means_no_narrowest_line() -> None:
    assert narrowest_line(middles(canvas(), colors=0)) is None


def test_thin_share_counts_the_lines_under_the_limit() -> None:
    labels = canvas()
    bar(labels, 0, top=20, left=20, width=3, length=250)
    bar(labels, 0, top=100, left=20, width=31, length=250)

    found = middles(labels, colors=1)

    assert thin_share(found, limit_px=5) == pytest.approx(0.5, abs=0.1)
    assert thin_share(found, limit_px=2) == 0
    assert thin_share(found, limit_px=40) == 1


def test_thin_share_ignores_sharp_corners() -> None:
    assert thin_share(middles(triangle(), colors=1), limit_px=8) == 0


def test_thin_share_of_nothing_is_zero() -> None:
    assert thin_share(middles(canvas(), colors=0), limit_px=5) == 0
