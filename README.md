# StitchPrep

(Working name.) An open-source engine that turns artwork into an embroidery-ready design.

Most artwork stitches badly as is: gradients, tiny text, too many colors, hairlines.
You usually find out late, after paying digitizing fees or getting a bad sample back.
StitchPrep fixes the artwork automatically and tells you what it changed.

It hands the result to [Ink/Stitch](https://inkstitch.org), which makes the actual
stitches and machine files (DST, PES).

## Status

Early. It can turn a PNG or JPG into a clean, flat-color SVG at the real stitched size.
Stitch rules and Ink/Stitch settings come next.

- [x] M0: repo, config, CLI skeleton, test images
- [x] M1: image in, cleaned vector SVG out at the right physical size
- [ ] M2: rules (remove tiny details, fill vs running stitch)
- [ ] M3: SVG that Ink/Stitch can stitch with no manual edits
- [ ] M4: stitch order, stitch count estimate, full report

## How it works so far

1. Load the image and resize it to its real size (10 pixels per mm).
2. Find a plain background and leave it unstitched.
3. Reduce to a few thread colors (k-means in LAB color space).
4. Remove specks too small to stitch.
5. Trace each color into shapes and write an SVG in millimeters.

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
  input       tests/fixtures/logo.png
  size        90 x 90 mm (hoop 100 x 100 mm)
  colors      4 of max 6: #1d2b53 #fdfdfe #e4572e #f3c13a
  background  none removed
  shapes      9
  cleanup     2 specks removed
wrote out.svg
```

## Tests

```
pytest
```

The test images are in `tests/fixtures`. To rebuild them, run
`python tests/fixtures/make_fixtures.py`.

## Docs

- `docs/decisions.md`: every design decision and why
- `docs/vectorize-comparison.md`: how the tracing method was picked

## License

MIT
