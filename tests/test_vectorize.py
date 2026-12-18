from pathlib import Path

import numpy as np
import pytest
import shapely
from shapely.geometry import Polygon

from stitchprep.core.cleanup import remove_specks
from stitchprep.core.colors import Quantized, quantize
from stitchprep.core.config import Config
from stitchprep.core.io_raster import load_raster
from stitchprep.core.vectorize import vectorize

FIXTURES = Path(__file__).parent / "fixtures"
BLUE, RED = (30, 60, 200), (220, 40, 40)
CONFIG = Config()


def _quantized(labels: np.ndarray, palette=(BLUE, RED)) -> Quantized:
    return Quantized(
        labels=labels.astype(np.int16),
        palette=palette,
        background=None,
        px_per_mm=10.0,
        colors_found=len(palette),
        is_flat_art=True,
    )


def _all_shapes(layers):
    return [shape for layer in layers for shape in layer.shapes]


def test_square_comes_out_in_millimeters():
    labels = np.full((100, 100), -1)
    labels[10:40, 20:40] = 0  # 30 x 20 px = 3 x 2 mm

    (layer,) = vectorize(_quantized(labels, (BLUE,)), CONFIG)

    assert layer.color == BLUE
    assert len(layer.shapes) == 1
    assert layer.shapes[0].area == pytest.approx(6.0, rel=0.03)
    assert layer.shapes[0].bounds == pytest.approx((2.0, 1.0, 4.0, 4.0), abs=0.1)


def test_hole_becomes_an_interior_ring():
    labels = np.full((100, 100), -1)
    labels[10:90, 10:90] = 0
    labels[40:60, 40:60] = -1

    (layer,) = vectorize(_quantized(labels, (BLUE,)), CONFIG)

    assert len(layer.shapes) == 1
    assert len(layer.shapes[0].interiors) == 1
    assert layer.shapes[0].area == pytest.approx(64.0 - 4.0, rel=0.03)


def test_island_inside_a_hole_is_its_own_shape():
    labels = np.full((120, 120), -1)
    labels[10:110, 10:110] = 0
    labels[30:90, 30:90] = -1
    labels[50:70, 50:70] = 0

    (layer,) = vectorize(_quantized(labels, (BLUE,)), CONFIG)

    assert len(layer.shapes) == 2
    assert sorted(len(s.interiors) for s in layer.shapes) == [0, 1]


def test_neighbor_colors_share_edges_with_no_gap_or_overlap():
    labels = np.zeros((100, 100))
    yy, xx = np.mgrid[0:100, 0:100]
    labels[np.hypot(xx - 50, yy - 50) < 30] = 1  # red disk on blue

    layers = vectorize(_quantized(labels), CONFIG)
    blue, red = (shapely.union_all(layer.shapes) for layer in layers)

    assert blue.intersection(red).area < 1e-6
    assert blue.union(red).area == pytest.approx(100.0, rel=0.002)


def test_checkerboard_corners_do_not_overlap():
    labels = np.zeros((60, 60))
    labels[20:30, 20:30] = 1
    labels[30:40, 30:40] = 1  # touches the first red block only at a corner

    layers = vectorize(_quantized(labels), CONFIG)
    blue, red = (shapely.union_all(layer.shapes) for layer in layers)

    assert blue.intersection(red).area < 1e-6


def test_one_pixel_diagonal_line_stays_one_shape():
    labels = np.full((120, 120), -1)
    for i in range(10, 110):
        labels[i, i] = 0

    (layer,) = vectorize(_quantized(labels, (BLUE,)), CONFIG)

    assert len(layer.shapes) == 1


def test_layers_follow_palette_order_and_skip_unstitched():
    labels = np.full((50, 50), -1)
    labels[5:20, 5:20] = 1
    labels[25:45, 25:45] = 0

    layers = vectorize(_quantized(labels), CONFIG)

    assert [layer.color for layer in layers] == [BLUE, RED]
    assert all(len(layer.shapes) == 1 for layer in layers)


@pytest.mark.parametrize("name", ["logo.png", "gradient.png", "photo.jpg"])
def test_fixture_shapes_are_valid_and_never_overlap(name):
    quantized, _ = remove_specks(quantize(load_raster(FIXTURES / name, CONFIG), CONFIG), CONFIG)

    layers = vectorize(quantized, CONFIG)
    unions = [shapely.union_all(layer.shapes) for layer in layers]

    assert all(shape.is_valid for shape in _all_shapes(layers))
    for i in range(len(unions)):
        for j in range(i + 1, len(unions)):
            assert unions[i].intersection(unions[j]).area < 0.01
    assert max(shape.bounds[2] for shape in _all_shapes(layers)) <= 90.0 + 1e-6


def test_repaired_outline_that_splits_into_pieces_is_kept():
    from shapely.geometry import GeometryCollection, LineString

    from stitchprep.core.vectorize import polygons_in

    bowtie = Polygon([(0, 0), (2, 2), (2, 0), (0, 2)])  # crosses itself
    mixed = GeometryCollection([shapely.make_valid(bowtie), LineString([(5, 5), (6, 6)])])

    pieces = polygons_in(mixed)

    assert len(pieces) == 2
    assert all(isinstance(p, Polygon) for p in pieces)
