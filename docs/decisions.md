# Decisions

One line per decision, and why.

## M0

- **The engine is a plain Python library and the CLI sits on top.** The API and web app can wrap it later without changing engine code.
- **Config is a frozen dataclass.** Standard library, can't be changed by accident halfway through the pipeline, and it checks itself when created.
- **Bad settings raise `ConfigError` (a `ValueError`).** The CLI and later the API can turn it into a clear message instead of a crash.
- **Only the numbers from the plan go in Config for now.** Stitch settings (row spacing, stitch length) wait for M3 so they match Ink/Stitch's real defaults instead of guesses.
- **Width vs hoop is checked in Config, height in M1.** Height depends on the artwork's aspect ratio, which isn't known until the image is loaded.
- **argparse instead of typer.** It's in the standard library, and the CLI is only for testing, so no extra dependency.
- **scikit-image instead of opencv.** numpy-native API and plain pip wheels, and it brings scipy, whose `kmeans2` covers k-means without adding scikit-learn.
- **Test images are drawn by a checked-in script.** They can be rebuilt any time and there are no license questions. The photo is scikit-image's CC0 "coffee" sample.
- **Test images have smooth (anti-aliased) edges and the logo has a transparent background.** That's what real exported artwork looks like, so the engine has to handle it from day one.

## M1

Loading

- **Working resolution is 10 px per mm.** Machine files store stitches in 0.1 mm steps, so finer pixels add nothing a machine can use.
- **The engine takes a file path or raw bytes.** The API will receive uploads as bytes, so it shouldn't need temp files.
- **Phone photo rotation (EXIF) is applied on load.** Otherwise photos taken sideways come out sideways.
- **Height vs hoop is checked right after loading.** That's the first moment the aspect ratio is known, so a bad size fails before any heavy work.
- **Pixels at least 50% opaque are part of the design, the rest is fabric.** Transparent areas are never stitched.
- **Working images are capped at 25 million pixels.** Keeps memory sane if someone sets a huge px_per_mm.

Colors

- **k-means runs in LAB color space.** Distance in LAB matches how different two colors look, so clusters split where people see a difference.
- **k-means runs on a 20,000 pixel sample with a fixed seed.** Fast, and the same artwork always gives the same result.
- **A plain background is found from the image border.** If 80% of the border is within delta E 10 of one color, that color is the background.
- **The background color is removed everywhere, not just at the edges.** That's how holes in letters like "a" and "e" stay open. Embroidery software calls this knocking out the background. It can be turned off with `remove_background`.
- **k-means gets one extra cluster when there is a background.** So the background doesn't use up one of the thread colors.
- **Colors that only exist on blended edges are dropped.** A cluster with under 10% interior pixels is a blend, not a thread. That's why the logo comes out with exactly its 4 drawn colors.
- **Colors within delta E 8 merge into one thread.** Near-identical threads would only add a color change.
- **max_colors is a ceiling, not a target.** A 4-color logo shouldn't be forced into 6 threads.
- **Delta E is plain CIE76 (straight distance in LAB).** It's what k-means minimizes anyway, and fine at these thresholds.

Cleanup

- **Blobs under 0.25 mm² take the color of their nearest neighbor.** They come from noise, JPEG artifacts, or blended edges, and can't be stitched. Every removal is recorded for the report.
- **Width-based removal (the 1 mm rule) waits for M2.** Cleanup only removes noise by area; deciding what is too thin needs the shape geometry.
- **Pixels touching only at a corner count as connected.** A 1 px diagonal line stays one shape instead of breaking into specks.

Vectorizing

- **Marching squares + shapely coverage_simplify instead of vtracer or potrace.** No gaps or overlaps between colors, most accurate, fastest, no new dependency, MIT-safe. Full numbers in `vectorize-comparison.md`.
- **Simplify tolerance is 0.1 mm.** About half the points of 0.05 mm at around 0.5% pixel error. The wobble it leaves on diagonals is well under a thread's width.
- **Where two colors meet only at a corner, the bigger color keeps the sliver.** Needed so shapes never overlap.
- **Outlines and holes are sorted out by nesting depth.** Even depth is an outline, odd depth is a hole. It's fast (photo went from 16 s to under 2 s) and handles islands inside holes.

Output

- **The SVG is in millimeters (viewBox in mm, width and height with "mm").** It opens at true size in Inkscape.
- **One group per thread color.** Ink/Stitch works color by color, and it matches how the design gets stitched.
- **Holes are subpaths with fill-rule evenodd.** Standard SVG, and it works no matter which way each outline runs.
- **Coordinates are rounded to 0.01 mm.** Ten times finer than a stitch step, and it keeps files small.
- **The SVG is written with the standard library's ElementTree.** lxml waits until M3 actually needs it.
- **No Ink/Stitch attributes yet.** They come in M3, after the names are checked against the Ink/Stitch source.
- **`prepare()` returns everything as typed, read-only data.** The CLI and the future API both read the same result, and nothing can be changed by accident.

## M2

How shapes are measured

- **Width is the diameter of the largest circle that fits inside the shape.** It is the spec's negative buffer test in one number: a shape survives buffer(-r) exactly when that circle is wider than 2r.
- **Length is the long side of the tightest rotated box around the shape.** Cheap, and enough to tell a dot from a line.
- **The rules run on the traced vector shapes, not on pixels.** Width, length and shared borders need real geometry.

Fill or running stitch

- **The fill test (shrink by 0.5 mm, grow back) comes first, in the spec's order.** So a 1.4 mm stroke fills even though it is under the 1.5 mm running limit. The I in the STITCH fixture is 1.4 mm; as a running stitch it would sew as a hairline next to filled letters.
- **A shape is a fill when at least half of its area survives the fill test.** Otherwise letters right at the limit came out as fill blobs at the joints, joined by lines.
- **Hairlines hanging off a fill are split off as running stitches.** One traced shape can mix both (in the lineart fixture the hairlines cross the thick ring), and a 0.1 mm hairline cannot be filled.
- **Only parts under 0.5 mm wide split off as hairlines.** Parts between 0.5 and 1 mm are the same stroke getting a little narrower (letter crossbars, pixel steps) and stay in the fill, so letters do not break apart.
- **Corner tips left over from the fill test stay in the fill.** Shrinking and growing rounds off corners; keeping the tips keeps square corners square.
- **Long fills up to 7 mm wide are flagged as satin candidates (area at least 3 times width squared).** Satin is the right stitch for long narrow shapes like letters, so they are marked now and satin can use them later.

Removing and merging

- **Pushback on the spec: hairlines on fabric become running stitches, they are not removed.** Read literally, "regions narrower than ~1 mm are removed" deletes all line art (the lineart fixture would have nothing left), and the running stitch rule exists for exactly these lines.
- **The 1 mm minimum applies to size in every direction.** A shape under 1 mm long and wide cannot hold a stitch, so it is removed or merged.
- **Thin shapes with 75% or more of their outline away from fabric are slivers and merge into a neighbor.** Stitched as a line, a sliver between two colors would leave a strip of bare fabric. Slivers in the fixtures are at 74 to 100%, an outline drawn around a shape is about 50%, and a line on fabric is 0%.
- **A merged shape goes into the fill it shares the most border with.** That neighbor is most of what surrounds it, so the look changes least.
- **A sliver that only touches other slivers follows them into their fill.** Gradients leave stacks of slivers, and removing them would punch holes.
- **With no fill next to it, a shape is removed and its area stays fabric.** There is nothing to merge it into.
- **Merges are worked out in passes that only use targets settled in earlier passes.** The result does not depend on the order of the shapes.
- **"Fabric" is the unstitched area inside the canvas, ignoring gaps under 1 mm.** Outside the canvas is not fabric (a sliver cut off by the edge of a photo is not a drawn line), and neither are tiny tracing gaps.
- **The spec's area threshold for fills is already covered.** M1 removes specks under 0.25 mm2 and the 1 mm size rule removes the rest, so there is no extra number.
- **Every removal and merge is recorded: color, position, size, reason, and the color it merged into.** The M4 report needs all of it.
- **A corner tip going back into its own fill is not recorded as a change.** Same color, same place.

Centerlines

- **The running stitch path is the medial axis, built from shapely's Voronoi diagram of points along the outline.** No new dependency.
- **Outline points are spaced a quarter of the stroke width apart, at least 0.05 mm.** Wider spacing broke the zigzag into pieces; closer than half a pixel only costs time.
- **Dead-end forks shorter than 0.8 times the typical stroke width are cut.** A square stroke end grows forks about 0.71 times the width; the crossbar of a small "t" is longer and stays.
- **The typical stroke width is the median along the middle line, not the widest point.** A wide joint made the "t" crossbar look like a fork.
- **Voronoi corners are snapped to a 0.000001 mm grid.** Without it, edges that should meet miss by a hair and the line falls apart.

Output and speed

- **Running stitches are written as stroked paths with no fill, 0.3 mm wide.** About one thread, so the preview reads at true size. M3 replaces this with Ink/Stitch's own settings.
- **The palette only lists colors that still have shapes.** A color whose shapes all merged away is not a thread anymore.
- **The CLI summary shows fill and running counts, satin candidates, and rule changes.** A quick check without opening the SVG.
- **Every shape is grown for border checks once, with sharp corners.** Growing it again for every neighbor, with round corners, made the photo take 16 s; the rules now take about 2 s on it.
- **Tiny tracing gaps from M1 (under one pixel each) are left alone for now.** Stitching covers gaps that small, and the fix belongs in vectorize, not in the rules.
