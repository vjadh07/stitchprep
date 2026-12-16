"""Raster cleanup after color reduction.

Removes specks: tiny blobs of color (or tiny holes) that come from noise, JPEG
artifacts, or blended edges. Each speck takes the color of its nearest neighbor.
Narrow features like hairlines are not touched here; the rules engine (M2) decides
what to do with those, by width."""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass

import numpy as np
from scipy.ndimage import center_of_mass, distance_transform_edt
from skimage.measure import label as find_components

from stitchprep.core.colors import UNSTITCHED, Quantized
from stitchprep.core.config import Config
from stitchprep.core.io_raster import ArtworkError


@dataclass(frozen=True)
class Removal:
    label: int  # thread index the blob had, or -1 for a filled hole
    area_mm2: float
    center_mm: tuple[float, float]  # (x, y) from the top left corner
    reason: str


def remove_specks(
    quantized: Quantized, config: Config
) -> tuple[Quantized, tuple[Removal, ...]]:
    labels = quantized.labels
    min_area_px = config.speck_area_mm2 * quantized.px_per_mm**2

    speck_mask = np.zeros(labels.shape, dtype=bool)
    removals: list[Removal] = []
    for value in np.unique(labels):
        mask, found = _small_components(labels == value, min_area_px, quantized.px_per_mm)
        speck_mask |= mask
        removals.extend(dataclasses.replace(r, label=int(value)) for r in found)

    filled = _fill_from_nearest(labels, speck_mask)
    palette, filled = _drop_unused_colors(quantized.palette, filled)
    if not palette:
        raise ArtworkError("Nothing left to stitch: every shape was too small.")

    filled = filled.astype(np.int16)
    filled.flags.writeable = False
    cleaned = dataclasses.replace(quantized, labels=filled, palette=palette)
    return cleaned, tuple(removals)


def _small_components(
    mask: np.ndarray, min_area_px: float, px_per_mm: float
) -> tuple[np.ndarray, list[Removal]]:
    # connectivity=2 counts corner-touching pixels as connected, so diagonal lines stay whole.
    components = find_components(mask, connectivity=2)
    sizes = np.bincount(components.ravel())
    small_ids = [i for i in range(1, len(sizes)) if sizes[i] < min_area_px]
    if not small_ids:
        return np.zeros(mask.shape, dtype=bool), []

    centers = center_of_mass(mask, components, small_ids)
    removals = [
        Removal(
            label=0,  # filled in by the caller
            area_mm2=round(float(sizes[i]) / px_per_mm**2, 4),
            center_mm=(round((x + 0.5) / px_per_mm, 2), round((y + 0.5) / px_per_mm, 2)),
            reason="speck",
        )
        for i, (y, x) in zip(small_ids, centers)
    ]
    return np.isin(components, small_ids), removals


def _fill_from_nearest(labels: np.ndarray, speck_mask: np.ndarray) -> np.ndarray:
    if not speck_mask.any() or speck_mask.all():
        return labels.copy()
    _, (rows, cols) = distance_transform_edt(speck_mask, return_indices=True)
    return labels[rows, cols]


def _drop_unused_colors(
    palette: tuple, labels: np.ndarray
) -> tuple[tuple, np.ndarray]:
    used = [i for i in range(len(palette)) if (labels == i).any()]
    lookup = np.full(len(palette), UNSTITCHED, dtype=np.int64)
    lookup[used] = np.arange(len(used))
    relabeled = np.where(labels >= 0, lookup[np.clip(labels, 0, None)], UNSTITCHED)
    return tuple(palette[i] for i in used), relabeled
