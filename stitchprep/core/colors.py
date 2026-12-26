"""Reduce artwork to a few thread colors.

Steps: find a plain background, run k-means in LAB (where distance matches how
different colors look), merge near-duplicates, drop "fringe" colors that only exist
on blended edges, remove the background, and cap the count at max_colors.

Thin lines made bigger from small art have no flat inside, and k-means can split one
into a core and its edge. Each half alone looks like a blend, so before the fringe test
two halves are joined when they are each other's nearest color, solid together, and not
a mix of two solid colors (which is what a real blend is).

k-means first looks for up to FIND_COLORS colors. If the artwork is flat (almost
every pixel is one of a few colors, like a logo), those are its real colors, and the
cap merges the closest pairs by giving the smaller color the bigger one's thread.
Asking k-means for fewer colors than a logo has would average two of them into a new
color that is not in the artwork. A photo or gradient has no real colors to keep, so
there k-means picks the max_colors averages that stay closest to the artwork."""

from __future__ import annotations

import warnings
from dataclasses import dataclass
from itertools import combinations

import numpy as np
from scipy.cluster.vq import kmeans2
from scipy.ndimage import binary_erosion
from skimage.color import lab2rgb, rgb2lab

from stitchprep.core.config import Config
from stitchprep.core.io_raster import ArtworkError, Raster

RGB = tuple[int, int, int]

UNSTITCHED = -1
SEED = 7  # fixed so the same artwork always gives the same result
SAMPLE_SIZE = 20_000  # k-means runs on a sample, then every pixel is assigned

# Background: at least this share of the border must be within this delta E of one color.
BG_BORDER_SHARE = 0.8
BG_MATCH_DELTA_E = 10.0

# A color whose pixels are almost all on an edge (under 10% interior) is a blend, not a thread.
FRINGE_INTERIOR_SHARE = 0.1

# Blends between two solid colors are tried at these mixes, made in sRGB like a resize does.
MIXES = np.linspace(0.0, 1.0, 21)

# k-means looks for at least this many colors before the max_colors cap, so the cap
# picks from colors that are really in the artwork.
FIND_COLORS = 12

# Artwork is flat when the typical pixel is closer than this to its color. A CIE76
# delta E of 2.3 is about the smallest color difference people can see.
FLAT_MEDIAN_DELTA_E = 2.3


@dataclass(frozen=True)
class Quantized:
    labels: np.ndarray  # (height, width) int16: thread index, or -1 where nothing is stitched
    palette: tuple[RGB, ...]  # thread colors, largest area first
    background: RGB | None  # plain background that was left unstitched, if any
    px_per_mm: float
    colors_found: int  # thread colors in the artwork before the max_colors cap
    is_flat_art: bool  # a few flat colors (a logo), not a photo or gradient


def quantize(raster: Raster, config: Config) -> Quantized:
    if not raster.opaque.any():
        raise ArtworkError("The artwork is fully transparent, so there is nothing to stitch.")

    lab = rgb2lab(raster.rgb)
    found_background = (
        _find_background(lab, raster.opaque) if config.remove_background else None
    )
    extra_for_background = 1 if found_background is not None else 0

    k = max(config.max_colors, FIND_COLORS) + extra_for_background
    centers, labels, background = _reduce(lab, raster.opaque, found_background, k, config)
    colors_found = len(centers)
    is_flat_art = _is_flat(lab, labels, centers)
    if colors_found > config.max_colors and not is_flat_art:
        k = config.max_colors + extra_for_background
        centers, labels, background = _reduce(lab, raster.opaque, found_background, k, config)
    centers, labels = _cap_colors(centers, labels, config.max_colors)

    if len(centers) == 0:
        raise ArtworkError("Nothing to stitch: the artwork is only background.")

    centers, labels = _sort_by_area(centers, labels)
    labels = labels.astype(np.int16)
    labels.flags.writeable = False
    return Quantized(
        labels=labels,
        palette=tuple(_to_rgb(center) for center in centers),
        background=_to_rgb(background) if background is not None else None,
        px_per_mm=raster.px_per_mm,
        colors_found=colors_found,
        is_flat_art=is_flat_art,
    )


def _reduce(
    lab: np.ndarray, opaque: np.ndarray, background: np.ndarray | None, k: int, config: Config
) -> tuple[np.ndarray, np.ndarray, np.ndarray | None]:
    """k-means into k colors, then merge near-duplicates, drop edge blends, and take
    out the background. Returns the colors, the label image, and the background."""
    centers = _kmeans(lab[opaque], k)
    labels = _assign(lab, opaque, centers)
    centers, labels = _merge_similar(centers, labels, config.color_merge_delta_e)
    centers, labels = _drop_fringe(centers, labels, lab, config.color_merge_delta_e)
    return _remove_background(centers, labels, background)


def _is_flat(lab: np.ndarray, labels: np.ndarray, centers: np.ndarray) -> bool:
    stitched = labels >= 0
    if not stitched.any():
        return True
    error = np.linalg.norm(lab[stitched] - centers[labels[stitched]], axis=1)
    return float(np.median(error)) < FLAT_MEDIAN_DELTA_E


def _find_background(lab: np.ndarray, opaque: np.ndarray) -> np.ndarray | None:
    """Return the background color in LAB if the border is mostly one plain color."""
    border = np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])
    border_opaque = np.concatenate([opaque[0], opaque[-1], opaque[:, 0], opaque[:, -1]])
    if border_opaque.mean() < 0.5:
        return None  # transparent background: the fabric already shows there
    pixels = border[border_opaque]
    median = np.median(pixels, axis=0)
    close = np.linalg.norm(pixels - median, axis=1) < BG_MATCH_DELTA_E
    return median if close.mean() >= BG_BORDER_SHARE else None


def _kmeans(pixels: np.ndarray, k: int) -> np.ndarray:
    rng = np.random.default_rng(SEED)
    if len(pixels) > SAMPLE_SIZE:
        pixels = pixels[rng.choice(len(pixels), SAMPLE_SIZE, replace=False)]
    k = min(k, len(np.unique(pixels, axis=0)))
    with warnings.catch_warnings():
        # kmeans2 warns about empty clusters. Those get dropped later anyway.
        warnings.simplefilter("ignore", UserWarning)
        centers, _ = kmeans2(pixels, k, minit="++", seed=rng)
    return centers


def _nearest(pixels: np.ndarray, centers: np.ndarray) -> np.ndarray:
    """Index of the closest center for each pixel. Loops over centers to keep memory flat."""
    best = np.full(len(pixels), np.inf)
    index = np.zeros(len(pixels), dtype=np.int64)
    for i, center in enumerate(centers):
        distance = ((pixels - center) ** 2).sum(axis=1)
        closer = distance < best
        best = np.where(closer, distance, best)
        index = np.where(closer, i, index)
    return index


def _assign(lab: np.ndarray, opaque: np.ndarray, centers: np.ndarray) -> np.ndarray:
    labels = np.full(opaque.shape, UNSTITCHED, dtype=np.int64)
    labels[opaque] = _nearest(lab[opaque], centers)
    return labels


def _counts(labels: np.ndarray, n: int) -> np.ndarray:
    return np.bincount(labels[labels >= 0], minlength=n)


def _compact(
    centers: np.ndarray, labels: np.ndarray, keep: list[int]
) -> tuple[np.ndarray, np.ndarray]:
    """Keep only these clusters, renumbered in the given order. Others become unstitched."""
    lookup = np.full(len(centers), UNSTITCHED, dtype=np.int64)
    lookup[keep] = np.arange(len(keep))
    new_labels = np.where(labels >= 0, lookup[np.clip(labels, 0, None)], UNSTITCHED)
    return centers[keep], new_labels


def _closest_pair(centers: np.ndarray) -> tuple[int, int, float]:
    distance = np.linalg.norm(centers[:, None] - centers[None, :], axis=-1)
    np.fill_diagonal(distance, np.inf)
    i, j = np.unravel_index(np.argmin(distance), distance.shape)
    return int(min(i, j)), int(max(i, j)), float(distance[i, j])


def _joined_color(centers: np.ndarray, counts: np.ndarray, i: int, j: int) -> np.ndarray:
    """The two colors averaged by how many pixels each has."""
    weight = max(counts[i] + counts[j], 1)
    return (centers[i] * counts[i] + centers[j] * counts[j]) / weight


def _merge_pair(
    centers: np.ndarray, labels: np.ndarray, i: int, j: int
) -> tuple[np.ndarray, np.ndarray]:
    merged = centers.copy()
    merged[i] = _joined_color(centers, _counts(labels, len(centers)), i, j)
    relabeled = np.where(labels == j, i, labels)
    return _compact(merged, relabeled, [c for c in range(len(centers)) if c != j])


def _merge_similar(
    centers: np.ndarray, labels: np.ndarray, threshold: float
) -> tuple[np.ndarray, np.ndarray]:
    while len(centers) > 1:
        i, j, distance = _closest_pair(centers)
        if distance >= threshold:
            break
        centers, labels = _merge_pair(centers, labels, i, j)
    return centers, labels


def _solid_share(mask: np.ndarray) -> float:
    """The share of the mask's pixels whose 8 neighbors are in the mask too."""
    count = mask.sum()
    if not count:
        return 0.0
    interior = binary_erosion(mask, structure=np.ones((3, 3)), border_value=1)
    return float(interior.sum() / count)


def _interior_share(labels: np.ndarray, n: int) -> np.ndarray:
    """For each cluster, the share of its pixels whose 8 neighbors are the same cluster."""
    return np.array([_solid_share(labels == i) for i in range(n)])


def _is_blend(color: np.ndarray, solid: np.ndarray, same_delta_e: float) -> bool:
    """True if the color is what two solid colors give where their edges blend."""
    rgb = lab2rgb(solid.reshape(-1, 1, 3)).reshape(-1, 3)
    for a, b in combinations(range(len(rgb)), 2):
        mixes = rgb[a] * (1 - MIXES[:, None]) + rgb[b] * MIXES[:, None]
        mixes_lab = rgb2lab(mixes.reshape(-1, 1, 3)).reshape(-1, 3)
        if np.linalg.norm(mixes_lab - color, axis=1).min() < same_delta_e:
            return True
    return False


def _split_pair(
    centers: np.ndarray, labels: np.ndarray, shares: np.ndarray, same_delta_e: float
) -> tuple[int, int] | None:
    """Two edge-only colors that are each other's nearest, solid together, and not a
    blend of two solid colors: one thin color that k-means split into a core and its edge."""
    distance = np.linalg.norm(centers[:, None] - centers[None, :], axis=-1)
    np.fill_diagonal(distance, np.inf)
    nearest = np.argmin(distance, axis=1)
    edge_only = shares < FRINGE_INTERIOR_SHARE
    solid = centers[~edge_only]
    counts = _counts(labels, len(centers))
    for i in np.argsort(-counts, kind="stable"):
        i, j = int(i), int(nearest[i])
        if not (edge_only[i] and edge_only[j] and nearest[j] == i):
            continue
        if _solid_share((labels == i) | (labels == j)) < FRINGE_INTERIOR_SHARE:
            continue
        if not _is_blend(_joined_color(centers, counts, i, j), solid, same_delta_e):
            return min(i, j), max(i, j)
    return None


def _join_split_colors(
    centers: np.ndarray, labels: np.ndarray, same_delta_e: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Join colors k-means split in two before the fringe test, which would drop both
    halves. Returns the colors, the label image and each color's interior share."""
    while True:
        shares = _interior_share(labels, len(centers))
        pair = _split_pair(centers, labels, shares, same_delta_e)
        if pair is None:
            return centers, labels, shares
        centers, labels = _merge_pair(centers, labels, *pair)


def _drop_fringe(
    centers: np.ndarray, labels: np.ndarray, lab: np.ndarray, same_delta_e: float
) -> tuple[np.ndarray, np.ndarray]:
    centers, labels, shares = _join_split_colors(centers, labels, same_delta_e)
    keep = [i for i in range(len(centers)) if shares[i] >= FRINGE_INTERIOR_SHARE]
    if not keep:
        keep = [int(np.argmax(shares * _counts(labels, len(centers))))]
    fringe = np.isin(labels, [i for i in range(len(centers)) if i not in keep])
    nearest_kept = np.array(keep)[_nearest(lab[fringe], centers[keep])]
    relabeled = labels.copy()
    relabeled[fringe] = nearest_kept
    return _compact(centers, relabeled, keep)


def _remove_background(
    centers: np.ndarray, labels: np.ndarray, background: np.ndarray | None
) -> tuple[np.ndarray, np.ndarray, np.ndarray | None]:
    if background is None:
        return centers, labels, None
    distance = np.linalg.norm(centers - background, axis=1)
    index = int(np.argmin(distance))
    if distance[index] >= BG_MATCH_DELTA_E:
        return centers, labels, None  # no cluster looks like the background
    keep = [c for c in range(len(centers)) if c != index]
    new_centers, new_labels = _compact(centers, labels, keep)
    return new_centers, new_labels, centers[index]


def _cap_colors(
    centers: np.ndarray, labels: np.ndarray, max_colors: int
) -> tuple[np.ndarray, np.ndarray]:
    """Merge the two closest colors until max_colors are left. The smaller one takes
    the bigger one's thread, so no new color is made up."""
    while len(centers) > max_colors:
        i, j, _ = _closest_pair(centers)
        counts = _counts(labels, len(centers))
        keep, drop = (i, j) if counts[i] >= counts[j] else (j, i)
        relabeled = np.where(labels == drop, keep, labels)
        kept = [c for c in range(len(centers)) if c != drop]
        centers, labels = _compact(centers, relabeled, kept)
    return centers, labels


def _sort_by_area(centers: np.ndarray, labels: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    order = np.argsort(-_counts(labels, len(centers)), kind="stable")
    return _compact(centers, labels, [int(i) for i in order])


def to_hex(color: RGB) -> str:
    return "#{:02x}{:02x}{:02x}".format(*color)


def _to_rgb(lab_color: np.ndarray) -> RGB:
    rgb = lab2rgb(np.asarray(lab_color, dtype=float).reshape(1, 1, 3))[0, 0]
    return tuple(int(round(v)) for v in np.clip(rgb * 255, 0, 255))
