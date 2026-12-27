# StitchPrep

(Working name.) An open-source engine that turns artwork into an embroidery-ready design.

Most artwork stitches badly as is: gradients, tiny text, too many colors, hairlines.
You usually find out late, after paying digitizing fees or getting a bad sample back.
StitchPrep fixes the artwork automatically and tells you what it changed.

It hands the result to [Ink/Stitch](https://inkstitch.org), which makes the actual
stitches and machine files (DST, PES).

## Status

The engine phase is done. It turns a PNG or JPG into an SVG at the real stitched size
that Ink/Stitch stitches with no manual edits, in a sensible stitch order with trims,
plus a report: thread colors with the nearest real thread, what was removed or merged
and why, a stitch count estimate, and warnings. All five test images export to DST and
PES, and the estimate is within 10% of Ink/Stitch's real count (see
`docs/stitch-tests.md`). Nothing has been stitched on a machine yet.

- [x] M0: repo, config, CLI skeleton, test images
- [x] M1: image in, cleaned vector SVG out at the right physical size
- [x] M2: rules (remove tiny details, fill vs running stitch)
- [x] M3: SVG that Ink/Stitch can stitch with no manual edits
- [x] M4: stitch order, stitch count estimate, full report

## How it works

1. Load the image and resize it to its real size (10 pixels per mm).
2. Find a plain background and leave it unstitched.
3. Reduce to a few thread colors (k-means in LAB color space). If a logo has more
   colors than allowed, the closest ones merge into real colors from the logo, never
   into a new blend.
4. Remove specks too small to stitch.
5. Trace each color into shapes in millimeters.
6. Decide how each shape is stitched:
   - areas that survive shrinking by 0.5 mm are fills
   - thin lines on fabric become a running stitch along their middle
   - details under 1 mm, and slivers squeezed between colors, merge into a neighbor
     or are removed
   - long narrow fills are flagged as satin candidates for later
7. Pick stitch settings: fill rows along each shape's long axis, 0.4 mm apart, with an
   underlay at right angles; running stitches 2 mm long, each connected line sewn as
   one unbroken path.
8. Order the stitching: biggest fills first, one color at a time, nearest shape next.
   Cut the thread after jumps over 1 mm, unless a later color covers the jump.
9. Write an SVG for Ink/Stitch in millimeters: one Inkscape layer per thread color,
   drawn in the color of the nearest real thread, and every shape carrying its
   Ink/Stitch settings.
10. Estimate the stitch count and write the report.

## Setup

Needs Python 3.11 or newer.

```
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Use

```
stitchprep input.png --width 90 --colors 6 --hoop 100x100 -o out.svg --report out.json
```

Or give a placement and let it pick the width and hoop from industry sizes:
`left_chest`, `sleeve`, `cap_front`, `full_front` or `full_back`. A `--width` or `--hoop`
you give still wins.

```
stitchprep input.png --placement left_chest
```

Sizes are in mm. Defaults are 90 mm wide, 6 colors, and a 100x100 hoop. It prints a
short summary:

```
stitchprep 0.0.1
  input       text.png
  size        90 x 90 mm (hoop 100 x 100 mm)
  colors      2 of max 6, nearest threads from Brother PES 64:
              1 #131313  Black (PES 20)  dE 3.5  about 990 stitches
              2 #e4552c  Vermilion (PES 28)  dE 4.9  about 260 stitches
  background  #faf6ee, left unstitched
  shapes      53: 6 fill, 47 running stitch, 6 satin candidates
  stitches    about 1,300 stitches (estimate), 38 trims, 1 color change
  cleanup     25 specks removed
  rules       3 removed, 0 merged into a neighbor (too small or too thin)
  warnings    4:
              details_lost (warning): 3 shapes are too small to stitch at 90 mm wide, so ...
              near_minimum_size (info): 28 shapes under 2 mm may not show clearly. ...
              satin_candidates (info): 6 long narrow fills would look better as satin, ...
              too_many_trims (info): 38 trims add about 364% to the sewing time ...
wrote out.svg
wrote out.json
```

`--report` writes the same report as JSON, with every removed or merged shape listed.
Shape numbers like 1.7 (color 1, shape 7 in stitch order) match the path labels in the
SVG, so you can find each one in Inkscape. Add `--fabric knit`, `fleece` or `woven` and
the report also says which stabilizer to use.

Each warning has a code that never changes, a severity (`warning` when the design
differs from the art, `info` when nothing was lost) and at most one suggested setting,
so a program can offer the fix. The CLI prints the suggestion as a flag to try:

| Code | Severity | When | Suggests |
|---|---|---|---|
| `too_many_colors` | warning | flat art had more colors than the limit, so the closest merged | `max_colors` that keeps them all |
| `photo_reduced` | info | a photo or gradient was cut to the color limit | nothing |
| `details_lost` | warning | shapes too small or too thin to stitch were merged or left out (flat art only) | the smallest `width_mm` that keeps them, if it fits the hoop and placement |
| `near_minimum_size` | info | shapes under 2 mm are stitched but may not show clearly | nothing |
| `satin_candidates` | info | long narrow fills would look better as satin, which comes later | nothing |
| `too_many_trims` | info | trims add more than a quarter to the sewing time | nothing |

On a sleeve (75 mm) the logo's white ring is under 1 mm wide and merges into its
neighbor, so the report says: "2 shapes are too thin to stitch at 75 mm wide, so they
were merged into the color next to them. At 84 mm wide they would be stitched. Try
--width 84."

To only look at the art first, add `--analyze`. It makes no design and no SVG, and takes
about a second because it never runs Ink/Stitch. It says whether the art is flat or a
photo, which colors and background it has, how narrow its lines get at every placement's
size, what to know before the run (advice, in the same form as the report's warnings),
and which choices are still missing: a placement (or a width), and the fabric
(`--fabric knit`, `fleece` or `woven`). With `--report` it writes this as JSON.

```
stitchprep text.png --analyze --placement left_chest
```

```
stitchprep 0.0.1
  input       text.png
  art         800 x 800 px, flat art, 2 colors found (max 6):
              #141414   65%  Black (PES 20)
              #e4572e   35%  Vermilion (PES 28)
  background  #faf6ee, left unstitched
  size        90 x 90 mm (hoop 100 x 100 mm), fits, narrowest line 0.2 mm, 66% of lines under 1 mm
              90 mm wide, the usual width for a left chest.
  placements
              left chest  90 x 90 mm       narrowest line 0.2 mm, 66% of lines under 1 mm
              sleeve      75 x 75 mm       narrowest line 0.1 mm, 74% of lines under 1 mm
              cap front   57 x 57 mm       narrowest line 0.1 mm, 98% of lines under 1 mm
              full front  152 x 152 mm     narrowest line 0.3 mm, 38% of lines under 1 mm
              full back   250 x 250 mm     narrowest line 0.5 mm, 19% of lines under 1 mm
  advice      1:
              thin_lines (info): 66% of the lines are under 1 mm wide at 90 mm wide, too narrow to fill. Lines that thin are sewn as a single running stitch, or merged into the color next to them when they sit between two colors. The report says which.
  missing     1:
              fabric: No fabric was given. The fabric decides which stabilizer to use.
```

With `--fabric knit` the stabilizer shows up and nothing is missing:

```
  stabilizer  Use a cut-away backing. Knits stretch, and cut-away stays in after stitching to hold the design in shape.
  advice      1:
              ...
  missing     nothing
```

The advice before a run:

| Code | Severity | When | Suggests |
|---|---|---|---|
| `does_not_fit` | problem | the design is bigger than the hoop | the widest `width_mm` that fits the hoop and placement |
| `too_tall_for_placement` | problem | the art is too tall for the placement at any width | nothing |
| `low_resolution` | warning | the art has under 4 pixels per mm at its size | nothing (a bigger copy of the art fixes it) |
| `too_many_colors` | warning | flat art has more colors than the limit | `max_colors` that keeps them all |
| `photo_reduced` | info | a photo or gradient will be cut to the color limit | nothing |
| `thin_lines` | info | some lines are under 1 mm, too narrow to fill | nothing (the report says what happened to them) |

A `problem` means the design can't be made as asked. The analysis is a quick look; the
report from the real run is still the final word on what gets stitched.

Thread names come from a thread chart. The default is the 64 colors PES files use, with
Brother's names. To match against another brand, pass any GIMP palette (`.gpl`) file,
for example one of the brand charts that come with Ink/Stitch (Madeira, Isacord, and
many more, in its `palettes` folder):

```
stitchprep input.png --threads "InkStitch Madeira Polyneon.gpl"
```

To see the stitches, open the SVG in [Inkscape](https://inkscape.org) with
[Ink/Stitch](https://inkstitch.org/docs/install/) installed, select everything, and run
Extensions > Ink/Stitch > Visualize and Export > Simulator. Save as DST or PES from
File > Save a Copy.

## Tests

```
pytest
```

The test images are in `tests/fixtures`. To rebuild them, run
`python tests/fixtures/make_fixtures.py`.

The JSON shapes of the report and the analysis are saved in `tests/contract/`, one file
per `report_version` and `analysis_version`, and `tests/test_contract.py` fails if a run
gives a key or type that isn't saved, or drops one that is. To change a shape on purpose,
raise the version, then run `STITCHPREP_WRITE_CONTRACT=1 pytest tests/test_contract.py`.

`tests/test_cli.py` also follows the advice: for five samples a run or a look prints a
suggestion like `Try --width 81.`, and running again with that flag must help.

## Docs

- `docs/decisions.md`: every design decision and why
- `docs/vectorize-comparison.md`: how the tracing method was picked
- `docs/inkstitch-attributes.md`: every Ink/Stitch attribute we write, linked to its source line
- `docs/stitch-tests.md`: Ink/Stitch export checks, and machine stitch-outs

## License

MIT. The bundled thread chart (`stitchprep/data/brother-pes-64.gpl`) comes from
[pyembroidery](https://github.com/EmbroidePy/pyembroidery) under the MIT license; its
notice is in the file.
