# StitchPrep

(Working name.) An open-source engine that turns artwork into an embroidery-ready design.

Most artwork stitches badly as is: gradients, tiny text, too many colors, hairlines.
You usually find out late, after paying digitizing fees or getting a bad sample back.
StitchPrep fixes the artwork automatically and tells you what it changed.

It hands the result to [Ink/Stitch](https://inkstitch.org), which makes the actual
stitches and machine files (DST, PES).

## Status

Early. Right now it has the settings and a command line skeleton. The pipeline is next.

- [x] M0: repo, config, CLI skeleton, test images
- [ ] M1: image in, cleaned vector SVG out at the right physical size
- [ ] M2: rules (remove tiny details, fill vs running stitch)
- [ ] M3: SVG that Ink/Stitch can stitch with no manual edits
- [ ] M4: stitch order, stitch count estimate, full report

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

Sizes are in mm. Defaults are 90 mm wide, 6 colors, and a 100x100 hoop.

## Tests

```
pytest
```

The test images are in `tests/fixtures`. To rebuild them, run
`python tests/fixtures/make_fixtures.py`.

## License

MIT
