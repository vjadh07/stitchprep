# Vectorizer comparison (M1)

The plan said to compare vtracer and potrace on the fixtures and pick one. I also
added a third option that needs no new library: marching squares (scikit-image
`find_contours`) followed by shapely's `coverage_simplify`. It won, so that's what
the engine uses.

## Setup

Every method got the exact same input: each fixture after our own loading, color
reduction, and speck cleanup, traced one color mask at a time.

- vtracer 1.0.0, `clustering="binary"`, `filter_speckle=0`, other settings default. Tried both `spline` and `polygon` mode.
- potrace through `potracer` 0.0.4 (pure Python port), `turdsize=0`, other settings default. Curves flattened to 8 points each.
- marching squares: `find_contours(mask, 0.5, fully_connected="high")`, outlines simplified one color at a time.
- marching squares + coverage: same tracing, then `shapely.coverage_simplify` on all colors together with a 1 px (0.1 mm) tolerance.

What was measured:

- **wrong %**: pixels whose center lands in the wrong color (or in no color), out of all design pixels. Lower is more faithful.
- **gaps mm²**: design area covered by no shape at all. Between two colors, that's fabric showing through.
- **overlap mm²**: area covered by two colors at once. That gets stitched twice.
- **segments**: path pieces in the output. Smaller files, but it hardly matters for stitching.
- **seconds**: time to trace all 5 fixtures.

## Results (all 5 fixtures)

| Method | wrong % (avg) | gaps mm² | overlap mm² | segments | seconds | License |
| ------ | ------------- | -------- | ----------- | -------- | ------- | ------- |
| vtracer spline | 3.96 | 38.7 | 220.9 | 19,589 | 153.2 | MIT / Apache |
| vtracer polygon | 3.43 | 24.7 | 185.7 | 18,071 | 6.9 | MIT / Apache |
| potrace | 2.86 | 38.9 | 12.0 | 13,335 | 13.4 | GPL-2.0 |
| marching squares | 0.60 | 6.2 | 4.6 | 35,776 | 17.5 | (already have it) |
| **marching squares + coverage** | **0.52** | **1.6** | **0.0** | 37,540 | **2.2** | (already have it) |

The 1.6 mm² of gaps for the winner are all on outer edges, where smoothing trims a
corner against the fabric. Between two colors it's zero by construction. Its time is
after fixing a slow step in how outlines and holes get put together (the first run
took 16 s on the photo).

Per fixture, vtracer was weakest on thin lines (5 to 7% wrong on line art and text)
and grew every shape into its neighbors (30 mm² of overlap on the logo alone). Spline
mode took 150 s on the photo.

## Why marching squares + coverage

- **No gaps or overlaps between colors.** Marching squares puts every edge exactly halfway between two pixels, so neighboring colors get the identical edge. `coverage_simplify` then smooths that shared edge once, for both sides. vtracer and potrace trace each color on its own, so neighbors drift apart (gaps show fabric) or into each other (double stitching).
- **Most accurate.** About 0.5% of pixels off, versus 2.9 to 4.0% for the others.
- **No new dependency, and no license problem.** It uses scikit-image and shapely, which the engine needs anyway. potrace is GPL, so it can't ship inside an MIT library without a separate decision.
- **Fast.** About 2 s for all five fixtures, versus 7 to 153 s.

## Trade-offs

- Outlines are straight segments, not curves, so files have about 2x the points. Fine for stitching, and the SVG stays small (logo 53 KB, photo 350 KB).
- Diagonal edges keep a slight wobble of about 0.1 mm. That's well under a thread's width and below the 0.1 mm step machines use. To be rechecked in the Ink/Stitch simulator at M3.
- Satin columns (later) may want smoother rails than this. Revisit then.

## Tolerance sweep (marching squares + coverage)

| tolerance | wrong % (avg) | segments |
| --------- | ------------- | -------- |
| 0.5 px | 0.01 | 62,638 |
| **1.0 px (0.1 mm)** | **0.52** | **37,540** |
| 1.5 px | 1.33 | 27,485 |
| 2.0 px | 1.99 | 21,715 |
| 3.0 px | 3.01 | 16,746 |

1 px roughly halves the points of 0.5 px while staying near 0.5% error. Above that,
thin strokes and small text start losing shape.
