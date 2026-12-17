# StitchPrep

(Working name.) An open-source engine that turns artwork into an embroidery-ready design.

Most artwork stitches badly as is: gradients, tiny text, too many colors, hairlines.
You usually find out late, after paying digitizing fees or getting a bad sample back.
StitchPrep fixes the artwork automatically and tells you what it changed.

It hands the result to [Ink/Stitch](https://inkstitch.org), which makes the actual
stitches and machine files (DST, PES).

## Status

Early. It turns a PNG or JPG into an SVG at the real stitched size that Ink/Stitch can
stitch with no manual edits: every shape is a fill or a running stitch and carries its
Ink/Stitch settings. All five test images export to DST and PES (see
`docs/stitch-tests.md`). Stitch order and trims come next.

- [x] M0: repo, config, CLI skeleton, test images
- [x] M1: image in, cleaned vector SVG out at the right physical size
- [x] M2: rules (remove tiny details, fill vs running stitch)
- [x] M3: SVG that Ink/Stitch can stitch with no manual edits
- [ ] M4: stitch order, stitch count estimate, full report

## How it works so far

1. Load the image and resize it to its real size (10 pixels per mm).
2. Find a plain background and leave it unstitched.
3. Reduce to a few thread colors (k-means in LAB color space).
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
8. Write an SVG for Ink/Stitch in millimeters: one Inkscape layer per thread color, and
   every shape carrying its Ink/Stitch settings.

## Setup

Needs Python 3.11 or newer.

```
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Use

```
stitchprep input.png --width 90 --colors 6 --hoop 100x100 -o out.svg
```

Sizes are in mm. Defaults are 90 mm wide, 6 colors, and a 100x100 hoop. It prints a
short summary:

```
stitchprep 0.0.1
  input       tests/fixtures/text.png
  size        90 x 90 mm (hoop 100 x 100 mm)
  colors      2 of max 6: #151514 #e4552c
  background  #faf6ee, left unstitched
  shapes      53: 6 fill, 47 running stitch
  satin       6 long narrow fills (satin comes later)
  cleanup     25 specks removed
  rules       3 removed, 0 merged into a neighbor (too small or too thin)
wrote out.svg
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

## Docs

- `docs/decisions.md`: every design decision and why
- `docs/vectorize-comparison.md`: how the tracing method was picked
- `docs/inkstitch-attributes.md`: every Ink/Stitch attribute we write, linked to its source line
- `docs/stitch-tests.md`: Ink/Stitch export checks, and machine stitch-outs

## License

MIT
