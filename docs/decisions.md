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
- **Outline points are spaced a quarter of the stroke width apart, at least 0.05 mm.** Wider spacing broke the zigzag into pieces; closer than half a pixel only costs time. (Changed in M3: always 0.05 mm, see below.)
- **Dead-end forks shorter than 0.8 times the typical stroke width are cut.** A square stroke end grows forks about 0.71 times the width; the crossbar of a small "t" is longer and stays. (Changed in M3: the width of the stroke the fork hangs off, see below.)
- **The typical stroke width is the median along the middle line, not the widest point.** A wide joint made the "t" crossbar look like a fork.
- **Voronoi corners are snapped to a 0.000001 mm grid.** Without it, edges that should meet miss by a hair and the line falls apart.

Output and speed

- **Running stitches are written as stroked paths with no fill, 0.3 mm wide.** About one thread, so the preview reads at true size. M3 replaces this with Ink/Stitch's own settings.
- **The palette only lists colors that still have shapes.** A color whose shapes all merged away is not a thread anymore.
- **The CLI summary shows fill and running counts, satin candidates, and rule changes.** A quick check without opening the SVG.
- **Every shape is grown for border checks once, with sharp corners.** Growing it again for every neighbor, with round corners, made the photo take 16 s; the rules now take about 2 s on it.
- **Tiny tracing gaps from M1 (under one pixel each) are left alone for now.** Stitching covers gaps that small, and the fix belongs in vectorize, not in the rules.

## M3

The Ink/Stitch file

- **Every attribute name comes from the Ink/Stitch v3.3.0 source, linked line by line in `docs/inkstitch-attributes.md`.** The plan says no guessing, and a test fails if the writer uses a name that is not listed there.
- **Ink/Stitch's code is read, never copied.** It is GPL-3.0 and this repo is MIT. We only use its attribute names and file format, which any file made for it has to use.
- **The file says it is Ink/Stitch file version 4.** Without it, Ink/Stitch sees our attributes, decides the file is old, asks to update it, and rewrites settings (for example the fill stitch length to 3 mm).
- **Each thread color is an Inkscape layer named with its number, its thread and the thread's hex.** Anyone opening the file sees the color blocks and which thread to load. (Until the M7 fix below the name was the art's hex.)
- **Each path is labeled, like "Fill 1.2 (satin candidate)" or "Running stitch 2.3".** Ink/Stitch puts labels in its warnings, so a warning points at a shape you can find.
- **Paint goes in the `style` attribute, the way Inkscape saves it.** Inkscape's own style tools then work on our shapes like on anything drawn in Inkscape.
- **Fills are snapped to the 0.01 mm grid as whole shapes, not point by point.** Rounding each point on its own made 2 of 107 fill outlines (the test images at 90, 60 and 50 mm) cross themselves where two edges pass within 0.01 mm, which Ink/Stitch flags as broken.
- **If snapping cuts a fill at a hair-thin neck, each piece becomes its own path with the same settings.** Ink/Stitch reads one polygon per path. It never happened on the test images, but the file must stay valid if it does.

Stitch settings

- **Fill rows run along the shape's long axis (from the plan), in whole degrees.** A tenth of a degree is invisible in thread, and whole numbers are easy to read in the file.
- **Angles are counter-clockwise on the page and kept between -90 and 90.** That is how Ink/Stitch reads them (checked in its fill code), and a row and its reverse are the same line.
- **Tatami fill, Ink/Stitch's default.** It is the standard fill for flat areas and needs no extra guide lines.
- **Fill rows 0.4 mm apart, not Ink/Stitch's 0.25 mm.** 0.4 mm is the usual density for 40 wt thread. 0.25 mm puts in 60% more stitches, which stiffens the fabric and puckers it. To be confirmed on a real stitch-out.
- **Fill stitches up to 4 mm, same as Ink/Stitch.** Long enough to keep the count down, short enough not to snag.
- **Underlay under every fill, at right angles to the top rows (Ink/Stitch's own default angle).** It holds the fabric flat so the top stitches lie smooth. The angle is written out so the file says what it does.
- **Underlay stays 0.4 mm in from the edge (Ink/Stitch's default is 0).** So it never peeks out past the top stitches. It is under the 0.5 mm fill test, so every fill keeps some underlay, and Config refuses a bigger inset.
- **Running stitch length 2 mm, not Ink/Stitch's 2.5 mm.** Our running lines are mostly small lettering and fine detail, and shorter stitches follow small curves better.
- **No pull compensation yet.** How much the stitches pull in depends on the fabric and stabilizer, so it waits for real stitch-outs.
- **Everything else is left to Ink/Stitch's defaults** (stagger, underlay row spacing, lock stitches). We only write what we chose and can defend.
- **Stitch settings are stored on each shape (`Shape.params`), set in one step after the rules.** The rules decide what a shape is, `params.py` decides how it is sewn, and the writer only writes. M4 needs the same settings for the stitch count estimate.

Running stitch paths

- **Each connected running line is written as one unbroken path.** Ink/Stitch sews every subpath on its own and joins pieces less than 3 mm apart with a plain stitch, not a jump (checked in its stitch plan code). On branching letters like "m" that drew diagonal threads across the letter.
- **Branches are joined by sewing the shortest stretches twice, down and back.** Dead ends are paired up by the shortest distance along the line, those stretches are doubled, and then the whole line is traced in one go. It costs 2 to 18 mm of extra thread per test image, and a doubled running stitch looks like the same line.
- **Each path starts at its leftmost dead end.** The same artwork always gives the same file. M4 ordering can pick better starts.
- **Outline points are spaced 0.05 mm apart on every shape (replaces the M2 quarter-width rule).** Spacing set by the widest part broke a hairline joined to the thick ring in the line art at 50 mm into 37 pieces, and parts of it disappeared. It costs about 1 s more on the line art.
- **A dead-end fork is judged against the stroke it hangs off, not the whole shape (replaces the M2 rule).** One shape can be a 0.8 mm ring with 0.1 mm hairlines through it. Judged against the hairlines, every pixel-step fork on the ring survived and the route sewed 80 mm of burrs; now it is 2 mm. The small "t" crossbar still stays.
- **Widths are only measured for lines that meet a dead end, and kept between passes.** Measuring is the slow part; this brought the line art back from 4.7 s to 3.6 s.

Checking it

- **M3 is checked by exporting every test image through Ink/Stitch from the command line.** DST, PES and Ink/Stitch's realistic render (the same stitch plan the simulator plays). The results are logged in `docs/stitch-tests.md`.
- **Travel threads between nearby letters are left for M4.** Ink/Stitch joins running paths less than 3 mm apart with a plain stitch instead of a trim. Fixing that means choosing the order and where to trim, which is M4's job. (Done in M4: trims.)

## M4

Colors

- **k-means first looks for 12 colors, and the cap merges real colors instead of averaging them.** With k-means set to max_colors, the logo at 3 colors got a cream (#fee6bb) that is not in the logo, and at 1 color a mauve. Now it keeps navy, orange and white.
- **When two colors merge, the smaller one takes the bigger one's thread.** The color that covers more of the design is the one people recognize.
- **Photos and gradients still let k-means average.** They have no real colors to keep, and averaging fits them better (mean color error 14.2 vs 15.3 delta E on the photo at 3 colors).
- **Artwork counts as flat when its typical pixel is within 2.3 delta E of its color.** 2.3 is about the smallest difference people can see. The flat test images are at 0 to 1.6, the gradient and photo at 3.2 and 5.3.
- **The engine remembers how many colors the artwork had before the cap.** So the "too many colors" warning can say what happened.

Stitch order

- **Colors with the biggest fills go first, and colors with only running stitches last.** The spec's "background first": big areas go down first, fine lines sit on top.
- **Inside a color, the largest shape goes first, then always the nearest shape next (spec).** Simple, and it keeps jumps short.
- **Each color starts from its largest shape, not from where the last color ended.** The spec says background first, and a color change stops the machine anyway.
- **"Nearest" is measured where Ink/Stitch really moves the needle.** A fill starts nearest the previous stitch and ends nearest the next shape, and a running stitch ends at the end of its path (checked in its source).
- **Each running stitch is turned to start at its end nearest the needle, and a closed loop starts at its nearest point.** Ink/Stitch starts a running stitch at the first point of its path, whatever is nearby.
- **A running stitch with an empty route is refused with a clear error.** The pipeline never makes one, but the API will call the ordering step directly, and an empty path would be written into the SVG.

Trims

- **Trim when a jump inside a color is longer than 1 mm (`trim_jump_mm`).** Shorter jumps are sewn as one plain stitch on top of the fabric. Wilcom says connectors under 3 mm are usually invisible, but a smaller limit is needed when the thread contrasts with the background, which is the case for running stitches on bare fabric. At 1 mm the travel threads between letters are gone.
- **No trim when the jump is 3 mm or less and a fill of a later color covers it.** Ink/Stitch sews jumps up to 3 mm as a stitch, and the later fill hides it. On the logo this saves 3 of 5 trims (navy circle to navy ring, under the white ring).
- **No trim after the last shape of a color.** The color change comes next, and machines cut there.
- **A trim is Ink/Stitch's `trim_after` on the shape's last path.** Ink/Stitch adds the lock stitches and the cut. Its CSV export shows exactly the trims the report counts, on all five test images.

Stitch estimate

- **Pushback on the spec's estimate formula: the rows are laid out and counted piece by piece.** Area / (row spacing x stitch length) came to 38% of the logo's real count, because edges and holes cut rows into short pieces with short end stitches (real stitches average 2.4 mm, not 4). Shops price per 1000 stitches, so that would misquote every job.
- **2.5 extra stitches per row piece.** Measured on the three fill-only test images: 2.48, 2.56 and 2.69.
- **Underlay is counted at 3 times the row spacing on the inset shape.** That is Ink/Stitch's default underlay spacing.
- **8 tie stitches each time the thread starts (each color, and after each trim).** Ink/Stitch's default tie is about 4 stitches in and 4 out. It matters on small lettering with many trims.
- **The estimate is within 10% of Ink/Stitch on all five test images, and a test keeps it there.** Close enough to quote from. It is called an estimate everywhere.
- **The summary rounds it (to 100 above 1000, to 10 below).** So it does not look more exact than it is.

Threads

- **The default chart is the 64 colors PES files use, with Brother's names, from pyembroidery (MIT).** Your call (2026-12-17): there is no Madeira or Isacord chart we can ship, and Ink/Stitch's charts are GPL-3.0.
- **Any GIMP .gpl chart can be passed in (`--threads`, `thread_chart`).** Ink/Stitch's 75 brand charts use that format (all 75 read fine), so you can match to Madeira or Isacord from your own install without this repo shipping them.
- **"Applique" (PES 64) is left out of the chart.** It marks applique fabric, not a thread.
- **Thread names say "PES 1" and so on, not a catalog number.** The numbers are color slots in the file format, and calling them catalog numbers would be wrong.
- **The nearest thread is found with CIEDE2000.** It is the standard color difference for matching to a physical sample, and it is already in scikit-image. Clustering stays on CIE76.
- **pyembroidery's MIT notice is inside the chart file.** MIT asks for the notice to travel with the data.
- **A bad chart is a settings error, and it is read before any image work.** It fails fast with a clear message.
- **Only a plain file up to 1 MB is read as a chart, with or without a byte order mark.** The API will take uploaded charts: a pipe or a device could be read forever, and Windows editors often save with a byte order mark.
- **Control characters are taken out of thread names.** The names are printed in the summary, and a control character there could restyle the terminal.

Report

- **The report is one frozen dataclass, and the JSON is its fields.** The API can send it as is, and the CLI summary reads the same object.
- **The JSON carries `report_version`.** The web app can tell when the format changes.
- **Specks are summed per color; rule changes are listed one by one.** The photo has 2922 specks, and noise blobs one by one help nobody. Rule changes are shapes someone drew.
- **Shapes are named "color.shape" in stitch order, the same as the SVG labels.** A warning points at a shape you can find in Inkscape.
- **"Near minimum size" means shorter than 2 times min_feature_mm (2 mm).** Under 1 mm is already removed; 1 to 2 mm is stitched but may not read.
- **"Too many trims" means trims add more than 25% to the sewing time, counting a trim as 120 stitches.** Sources put a trim at 3 to 12 seconds, and 120 stitches is a common rule of thumb. Time is what trims cost a shop.
- **"Too many colors" says whether colors were merged (flat art) or reduced (photo).** The next step differs: pick which colors matter, or check the photo still reads.

## Fixes found in M7

- **The SVG draws every shape in the color of its matched thread, not the art's color.** Ink/Stitch takes a shape's thread from its color: a PES file got the PES thread nearest to the art color by Ink/Stitch's own matching (Dark Gray where the report said Prussian Blue, Clay Brown instead of Vermilion on the logo), and its preview turned the art's #fefeff white into a bright blue, because it caps lightness to keep white visible and that color is fully saturated blue at full lightness (visible_on_white in its lib/threads/color.py). With the thread's own color, the PES slot, the preview and the report all agree.

## Placements and fabrics

- Placement presets (default width, max width x height, hoop): left chest 90 mm, 100 x 100 mm, 100 x 100 hoop; sleeve 75 mm, 95 x 95 mm, 100 x 100; cap front 100 mm, 127 x 57 mm, 130 x 180; full front 250 mm, 254 x 152 mm, 298 x 380; full back 250 mm, 254 x 305 mm, 298 x 380. Why: these sit inside what the sources below give, rounded to whole millimetres and kept inside the hoop's sewing field.
  - Left chest: Printful gives a 4 x 4 in maximum (https://printful.com/blog/t-shirt-design-placement-guide); Threadlogic gives 2 to 3.5 in wide (https://threadlogic.com/blogs/logo-embroidery/your-custom-logo-embroidery-size-guide). 90 mm is 3.5 in.
  - Sleeve: Threadlogic gives 3 x 3 in, up to 3.75 in at the widest point (same page). 75 mm is about 3 in; 95 mm is 3.75 in.
  - Cap front, structured: Printful gives 4 to 5 in wide and up to 2.25 in tall (https://www.printful.com/blog/custom-embroidered-hats); Threadlogic gives 1.75 in tall by 4 to 5 in wide. 127 x 57 mm is 5 x 2.25 in.
  - Full front: Printful's large center embroidery area is 10 x 6 in (t-shirt placement guide above). 254 x 152 mm.
  - Full back: Maggieframe's size chart gives up to 10 x 12 in for a full back (https://maggieframestore.com/blogs/maggieframe-news/ultimate-embroidery-size-chart-guide-placements-needles-hoops-more). 254 x 305 mm.
- When art would pass a placement's max height at its default width, the width shrinks to fit. Why: a tall logo at 90 mm wide would run past a left chest's 100 mm, and the engine sizes by width.
- Placements and fabrics live in the engine, in `stitchprep/core/garment.py`, and the CLI takes `--placement`. Why: a placement's size is embroidery knowledge, so it belongs with the rest of it, and every program that calls the engine gets the same width for the same art.
- A width or hoop given by hand wins over the placement's. Why: the placement is a starting point, and someone who asks for 120 mm means 120 mm.
- A placement never shrinks a design below 10 mm wide; art too tall for that is a plain error that says which placement and why. Why: past that point the art needs another placement or a crop, not a smaller size.
- Fabric is one of a fixed list: knit (tees, polos, jersey), fleece or pile (fleece, terry, velvet), woven (twill, denim, canvas). Why: Viraj chose it; a list can drive stabilizer advice now and per-fabric stitch settings later, and free text can't be read reliably by rules.
- `artwork_size()` reads the art's size from the file header and follows the EXIF rotation. Why: a phone photo is often saved sideways with a rotation tag, and `load_raster` turns it upright, so a size worked out from the raw header would swap width and height.
- `choose_size()` decides the width and hoop for every caller: what was given, else the placement's, else the defaults. Why: the CLI and the API need the same rule, and one copy means the same art and choices always give the same size.

## Analysis

- `analyze()` looks at the art without Ink/Stitch and without making stitches, in 0.3 to 1.2 s on the fixtures. Why: a caller (the CLI, the API, any other program) can ask the right questions before spending the 8 to 80 s a version takes.
- It works on one working copy of the art, at most 1 million pixels, made smaller but never bigger, and works out every size from it. Why: line widths scale with the design's width, so one look answers all five placements; scaling up adds no detail; and a pixel is still 0.25 mm on a 250 mm full back.
- A JPEG is decoded straight at 1/2, 1/4 or 1/8 scale when the copy is smaller (Pillow's draft mode). Why: a 12 to 48 megapixel phone photo then takes a fraction of the time and memory.
- Colors, background and flat-or-photo come from the same `quantize()` the design uses, with room for 12 colors. Why: the analysis and the design must agree on what the art is.
- Flat art lists its own colors even past the limit; a photo lists the thread colors it would be cut to. Why: with flat art the question is which colors matter, and a photo's 12 k-means averages mean nothing to anyone.
- A line's width is measured along its middle (the medial axis) as twice the distance to the edge, less half a pixel. Why: that is never more than half a pixel out and doesn't lean either way; "less one pixel" read the logo's 1.125 mm ring as 1.0 mm, right at the 1 mm limit.
- A thin run only counts as a line if it is at least 3 times longer than it is wide and at least 10 px long. Why: sharp corners taper to a point too; on the fixtures their thin runs are at most 13 px long, while real lines run 20 to 800 px. Only spikes sharper than about 19 degrees pass, and those look like lines.
- Solid shapes like a square or a dot have no narrowest line. Why: the number means one thing, the narrowest line, and a blob's widest point isn't a line.
- Line widths are measured per thread color. Why: two colors' lines that touch end to end are separate shapes when stitched.
- Line widths are only measured on flat art. Why: on a photo the color areas are k-means noise, and every one came out 1 pixel wide.
- "Thin" means narrower than 1 mm, twice the fill test's inset. Why: a line narrower than that fails the fill test, so it is sewn as one running stitch or merged into a neighbor.
- The thin share is by length along the middle lines, not by area. Why: a long hairline is a big part of how the art reads even though it covers little area.
- The missing inputs are the placement (when no width was given either) and the fabric. Why: they are what a digitizer asks first; without them the size is a guess and the stabilizer is unknown.
- A design that doesn't fit its hoop or placement is reported in the analysis, not raised; an unknown name or a bad number still raises. Why: saying what's wrong before running is the point of the analysis, but a typo is the caller's mistake.
- `hoop_problem()` words every "doesn't fit the hoop" message, for the config, the image loader and the analysis. Why: the same design always gets the same sentence.
- The CLI takes `--analyze` on the same command, and `--report` then writes the analysis JSON; `-o` with it is an error. Why: every choice flag then means the same in both modes, and an SVG flag that writes nothing would mislead.
- The CLI takes `--fabric`, and shows it with the design. Why: the analysis uses it now, and the next build turns it into stabilizer advice in the report.

## Advice

- Every report warning has a code that never changes, a severity and at most one suggested setting (report version 2). Why: a program like the web app's "Try this" button can act on a code and a setting, but not on a sentence.
- Three severities: problem (can't be made as asked), warning (differs from the art), info (nothing lost). Why: a caller needs to know what to raise with the person and what can wait; problem is for the checks before running.
- A suggestion is one setting and one value, named as `analyze()` and the API name them (`width_mm`, `max_colors`). Why: one change at a time is easy to explain and try, and a caller applies it without translating.
- `details_lost` is new: shapes the rules merged or left out, with the smallest width that keeps them. Why: they were only in the change list before, so the logo's ring vanishing on a sleeve looked like a clean design.
- The width that keeps a detail comes from growing the dropped shape until it passes the same tests that dropped it. Why: it then agrees with what the rules really do; on the logo at 75 mm it gives 79.1 mm, and real runs keep the ring from 80 mm (79 mm still loses it).
- The suggested width is 5% over that, rounded up to a whole mm, and never past the hoop or the placement. Why: at the new size the art is traced again; measured from 60 mm the ring needs 2% more than predicted, and a detail right at the limit is fragile anyway.
- No width is suggested when even the widest size that fits isn't enough, and the message says so. Why: a suggestion that doesn't fit is worse than none.
- `details_lost` is only given for flat art. Why: a photo has hundreds of slivers between its k-means colors (495 on the photo fixture), and none of them were drawn by anyone.
- The placement and fabric go to `prepare()` and into the report, but change no stitches. Why: the report then keeps a suggested width inside the placement and gives the stabilizer, and it says what the design was made for.
- Stabilizer advice is limited to the basics the guides agree on: cut-away for knits, cut-away plus a water-soluble topping for fleece and pile, tear-away for stable wovens (cut-away under a dense design). Why: OESD (https://support.oesd.com/article/30-machine-embroidery-stabilizer-basics), the University of Illinois guide (https://art.illinois.edu/tutorial-choosing-an-embroidery-stabilizer/) and Madeira's backing guide (https://www.madeirausa.com/_resources/common/userfiles/file/Backing/2021%20EZBT%20Guide.pdf) agree on these, and anything finer needs a test stitch-out.
- The stabilizer is structured (backing, topping) as well as written out. Why: a program can show or filter by it, and people read the sentence.
- The analysis gives the stabilizer too (analysis version 2). Why: a caller that asks for the fabric gets the advice before the design is made.
- Placement sizes are floats, like every other length. Why: with whole numbers a report written with a placement's hoop said 100 where the API's said 100.0, so the same design gave two different report files.
- The analysis gives advice before a run, in the same form as the report's (analysis version 3). Why: a caller checks a design with the codes and suggestions it already knows, and only problems stop a run.
- Before-run color advice uses the report's codes and suggestions, and a test checks the two agree on the fixtures. Why: what the person is told before the run must match what the run then says.
- `does_not_fit` suggests the widest width that fits the hoop and the placement. Why: it is the one change that makes the design fit, and `widest_width()` already gives it for lost details.
- Art under 4 pixels per mm at its size gets `low_resolution`, with no setting suggested. Why: measured on the fixtures made smaller, small text lost 24 shapes at 2 px per mm and was fine from 3 up, so 4 leaves a margin; the fix is a bigger file, and shrinking the design changes what the person asked for.
- `thin_lines` is info with no suggestion. Why: thin lines are often meant (line art is all running stitch), and only the run can say which ones merge, so the report's `details_lost` gives the width then.
- `fit_advice()` is public, and the API refuses a design that doesn't fit with its message. Why: a caller hears the same words before a run and when a run is refused.
- Before the edge-blend test, two colors are joined into one when each is almost all edge, they are each other's nearest, they are solid together, and their average is not a mix of two solid colors. Why: thin lettering made bigger from small art has no flat inside, so k-means split text.png's orange at 5 px per mm into a core and its edge, 9.3 apart (just over the 8.0 merge), and the test dropped both halves, losing the color. Real blends are mixes of the colors on either side, so they still go.
- Mixes for that check are made in sRGB at 21 steps, and "the same as a mix" means under the 8.0 merge distance. Why: resizing blends edge pixels in sRGB, and 8.0 is already what counts as one color. Checked on the five fixtures at nine art sizes and 2 and 6 colors: only the two broken runs changed, and the time is the same.
- The report's and the analysis's JSON shapes are saved in `tests/contract/`, one file per version, and a test checks real runs against them. Why: callers read these files by key, so a renamed key or a number that turns into a string would break them with no error here; the shape can only change with a new version.
- The test checks that every key and type a run gives is allowed, and that no saved key is gone, but not that every allowed type shows up. Why: which warnings a run gives changes whenever the engine gets better, and that must not look like a broken contract.
- The runs cover every optional part on purpose: a lost detail with a width to try, a color limit, a fabric, art that doesn't fit and art too tall for its placement. Why: a part no run gives is missing from the saved shape, and the first real run with it would fail the test.
- A shape is only written with STITCHPREP_WRITE_CONTRACT=1, and writing refuses to change the saved shape of a version that already has one. Why: changing the shape means raising the version, so callers can tell old files from new.
- A CLI test takes five samples through the steps a caller would: a run, or a look with `--analyze`, prints a suggestion, and running again with that flag must help. Why: the advice promises that its setting fixes the problem, and only following it shows that it does.
- After a width suggested for lost details, it is enough that fewer shapes are lost, not none. Why: a bigger size can bring a speck up past the 0.25 mm² speck size, and the rules then drop it as a lost detail. text.png at 50 mm loses 3 shapes and suggests 81 mm; at 81 mm those 3 are stitched, and one orange sliver that was a speck at 50 mm now counts as lost. Showing that band of shapes better is for the M9 quality bench.

## M9 quality bench

- M9 has no stitch-outs: there is no machine to stitch on yet (Viraj, 2026-12-28). Why: the bench still measures what Ink/Stitch makes, and the first logged stitch-out waits until there is a machine.
- The bench scores Ink/Stitch's stitch list (its CSV export), not our estimate, read into one list that doesn't care where it came from. Why: the machine files are made from that list, and DST and PES read back into the same list can be scored the same way.
- A move name the scorer doesn't know is refused, and so is a CSV whose move total doesn't match its rows. Why: an unknown move must never be scored as a stitch, and a cut-off file would score as a smaller design.
- Stitches under 0.3 mm are counted, not called faults. Why: Ink/Stitch's preferences page says W6 machines can drop stitches under 0.3 mm (https://inkstitch.org/docs/preferences/), but 201 of the logo's 202 are fill rows turning at the shape's edge, which is how a fill works. Ink/Stitch already drops stitches under 0.1 mm by default (`min_stitch_len_mm` in lib/utils/settings.py).
- A stitch over 12.1 mm counts as too long. Why: it is the longest stitch a Tajima DST holds in one move, and 12.7 mm for Barudan (Wilcom's machine format values, https://docs.wilcom.com/embroiderystudio/28/en/OnlineHelp/Setup/machines/machines-3.htm); a longer one is split on the way into the file, so what stitches is not what we planned.
- Dense spots use Ink/Stitch's density map defaults: a needle point is red with 6 points within 0.5 mm, itself included, and yellow with 3 (templates/density_map.xml). Why: it is what an Ink/Stitch user sees on the density map. Its docs give no line for too dense, so the counts are for comparing versions, not a pass or fail. Only the numbers are taken; the counting is ours, with scipy.
- An untrimmed jump is a jump straight after a stitch with no trim or color change before it, measured from that stitch to where the jumps end. Why: that is thread lying across the design until someone cuts it; after a trim or a color change the thread is already cut. It is not called a float, which in embroidery means a long loose stitch.
- The hoop margin is the smallest gap to the hoop's edge with the design centered. Why: one number shows how close a design comes to the edge, and under 0 it doesn't fit.
- DST and PES are read back by our own readers, not by pyembroidery. Why: Ink/Stitch writes both files with pyembroidery, so reading them with it would only check the library against itself. Ours come from format notes, are checked against Ink/Stitch's own CSV of the same design, and add no dependency (Viraj took this recommendation, 2026-12-29).
- DST records are read with the bit table in the KDE Liberty notes (https://community.kde.org/Projects/Liberty/File_Formats/Tajima_Ternary), and y is turned over. Why: the notes are the only public byte-level description we found, and DST counts y up the design while the CSV and SVG count it down (checked point by point against the CSV).
- In a DST, a run of 3 or more jumps straight after a stitch is read as a trim. Why: DST has no trim command. A machine cuts when it meets a run of jumps, how many is a machine setting, and Ink/Stitch writes a trim as three small jumps that come back to the same point.
- The DST header is checked against the moves, never trusted over them: its color changes, extents and end point. Its stitch total is not checked. Why: the KDE notes say the header is seldom accurate, and Ink/Stitch's total counts each trim as one move while it writes three jumps (text.png: 1464 in the header, 1540 records).
- A DST stop with no jump is refused. Why: some writers use it for sequins, and a move we don't understand must never be read as a stitch.
- A PES is read from its PEC block only. Why: the PEC block is what a Brother machine sews. The PES part before it holds the same stitches again for Brother's software.
- The PEC bit meanings and offsets come from pyembroidery's PecReader.py and PecWriter.py, read but not copied, and were checked byte by byte on Ink/Stitch's files. Why: no PES format page would load (KDE's is gone, edutechwiki timed out twice), and the library that wrote the files is the most direct source left.
- A PES is compared with the plan after moving its top-left corner onto the plan's, by a whole number of tenths of a mm. Why: PEC counts positions from the design's corner, not from the plan's origin. Moving by the exact gap would add up to another 0.05 mm of error on top of the file's own rounding.
- A needle point matches when it is within 0.07 mm of the plan. Why: both formats store tenths of a mm, so each axis can be off by up to 0.05 mm, which is 0.07 mm across.
- File stitches lying on the line of one longer planned stitch count as split stitches, not as wrong. A stitch where the plan jumps is wrong. Why: DST splits stitches over 12.1 mm on the way into the file, which sews the same line, while a stitch across a planned jump puts thread where none was planned.
- PES thread colors are checked against the plan's, color block by color block, through the slot numbers in the bundled Brother PES chart. Why: a version 1 PES stores only slot numbers, and the engine matches threads to that chart, so every slot should be the planned color.
- The check names each difference with its needle point numbers, the first three and a count of the rest. Why: a bench table needs one plain line per kind of difference, and the numbers let you find them in Ink/Stitch's simulator.
- Found by reading the files back (2026-12-29): the photo's 16 untrimmed underlay jumps sew differently by format. The PES cuts all 16, because pyembroidery writes every jump after the first with the trim bit; the DST cuts only the 6 that need 3 or more jump records (one record moves at most 12.1 mm across and 12.1 mm down), on a machine set to cut after 3. Why it matters: one design sews two ways on two machines. The underlay fix (M9 build 6) removes these jumps; the other four test images sew their plan exactly in both formats.
- A thin shape between colors is a line drawn on a color, not a sliver, when at least 75% of its outline borders that one color and it stands out from it by at least 25 delta E. It is sewn as a running stitch over that color's fill, and the fill runs on under it. Why: the sliver rule merged every thin shape between colors into a neighbor, which erased the drawcords, zips and seams of Viraj's skier (2026-12-30) and the logo's thin white ring on a sleeve. A sliver where two colors meet borders each about half, a drawn line sits on one.
- The 25 delta E contrast limit comes from the photo. Why: its thin bands of shading inside a color are mostly 15 to 25 from it (151 of 219), and keeping them gave 219 scratchy lines and 126 more trims; the skier's drawn lines are mostly further. Closer lines barely show in thread.
- A color whose lines are drawn on another color is sewn after it. When two colors have lines on each other, the one others wait for with the least line on them goes first, and its buried lines go into a second block of its color at the end. Why: a line sewn before the fill under it ends up under that fill. The extra block costs a color change (the photo gets 3) but no line is lost or hidden.
- A color sewn in two blocks counts once in the report's color total and the photo warning. Why: it is the same thread, and the limit is on threads, not blocks.
- Found 2026-12-31 while testing the line fix: the width suggested to keep a lost detail often leaves it right at the 1 mm limit once the art is traced again, so it is still lost (a white stripe between two colors, 15 of 19 cases). The 5% margin does not cover tracing to the pixel at small sizes. To fix in M9, marked as an expected failure in test_pipeline.py until then.
- A mostly thin shape with parts at least 1.5 mm wide (the running stitch limit) is split into those wide parts and the lines hanging off them, and each piece goes through the rules on its own. Why: the skier's beanie, face outline and zip were one connected black shape, under half of it survived the fill test, so the whole thing, beanie included, merged into the blue. The 1.5 mm limit leaves letters right at the fill limit alone: their joints are only about 1 to 1.2 mm wide, so they stay one line.
- A line's outline next to a thinner sliver counts as the color the sliver merges into. Why: art blurs at its edges, so a black drawcord on blue has a thin band of dark gray along each side, and the cord looked half blue and half gray. The sliver has to be thinner than the line, or the blurred band itself would look like a line drawn on blue.
- A hole in a shape is filled back in when only details that would not fill on their own sit in it, and the shape then fills. The details become lines drawn on it. Why: art is traced one color at a time, so a black beanie with gray letters drawn on it comes out as thin strips of black around the letters. On Viraj's skier at 58 mm no strip was wider than 1.3 mm, so the whole beanie merged into the blue. With the letters added back it is 6.5 mm wide and fills, the way a digitizer would sew it: the beanie first, the letters on top.
- A hole stays open if a gap of fabric 1 mm wide or wider is left around the details in it. Why: that fabric would show in thread. Narrower gaps close up between stitches anyway, the same 1 mm minimum detail size as everywhere else.
- An empty hole stays open, however small. Why: filling the inside of a small letter o would turn the ring into a dot.
- A shape in a hole is judged with its own holes filled. Why: otherwise the black band with letters, thin on its own, counts as a detail in the jacket's hole, and the jacket fills over the band.
- Borders are measured on the shapes as traced, without the filled holes. Only the fabric check and what gets sewn use the filled shape. Why: a filled shape covers everything in its hole, so a blurred edge along a drawcord would border only the jacket and count as a line drawn on it.
- A thin shape between colors is part of the drawing, not a sliver, when other colors border at least 75% of its outline and it is at least 25 delta E from each of them and from every mix of two of them. It is sewn as a running stitch over the fill it merges into. Why: where two colors blur into each other, the band between them is a mix of the two, but a face outline between a jacket and skin, or a tan band of skin between a black beanie and a gray mask, is not. On Viraj's skier at 58 mm this kept the face, the fingers, ski edges and shoe stripes: 24 lines, 98 mm, for 17 more trims.
- The mix limit is the same 25 delta E as for a line drawn on one color. Why: it is the same question (would this line show in thread against what is around it), and the photo's shading bands are mostly within it.
- A thin shape that other colors border for under 75% of its outline is not judged this way. Why: the rest of its outline is the canvas edge or its own color, so what is around it is not known. A white strip along the edge of a photo is still a sliver.
- The unit tests' sliver between navy and orange is now a mix of the two, not white. Why: white could never be the blur between navy and orange, and under this rule a white band there is drawn on purpose.
- A line sewn over a fill is a triple run (Ink/Stitch's bean stitch with 1 repeat: each stitch forward, back and forward again). Why: a single run on top of a fill sinks between its stitches and barely shows, which is what Viraj saw on the skier's jacket. Digitizers sew detail on a fill as a triple run or a satin, and satin comes in M10.
- Lines on bare fabric stay single runs. Why: a single run shows fine on fabric, and line art and small lettering are drawn that way. Tripling them would triple their stitches and fatten fine letters.
- How many times is one config setting, drawn_line_repeats, default 1. 0 goes back to single runs. Why: one place for the number, and an easy way back if a fabric or machine needs it.
- The estimate counts each stitch of a triple run three times. Why: Ink/Stitch sews it three times. On the photo its 62 lines over a fill added 340 stitches in Ink/Stitch and 189 in the estimate, which stays 5.5% under.
