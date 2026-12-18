# Stitch tests

## Machine stitch-outs

Log of real stitch-outs on a machine. One row per run.

| Date | Machine | Fabric + stabilizer | Design | Settings | Result | Notes |
| ---- | ------- | ------------------- | ------ | -------- | ------ | ----- |

## Ink/Stitch checks

Each test image at the default settings (90 mm wide, 6 colors), exported with Ink/Stitch
from the command line. Stitches, color changes and size are read from the DST header.
"Render" is Ink/Stitch's realistic render of the stitch plan, the same plan its simulator
plays.

Commands, with `EXT` set to Inkscape's extensions folder:

```
inkscape out.svg --export-extension=org.inkstitch.output.dst --export-filename=out.dst
inkscape out.svg --export-extension=org.inkstitch.output.pes --export-filename=out.pes
inkscape out.svg --export-extension=org.inkstitch.output.csv --export-filename=out.csv
"$EXT/inkstitch.app/Contents/MacOS/inkstitch" --extension=png_realistic --dpi=300 out.svg > out.png
```

The CSV export lists every stitch and command, with totals at the top
(`COMMAND_STITCH`, `COMMAND_TRIM`, and so on).

### M3: the first Ink/Stitch file

2026-12-17, Inkscape 1.4.4, Ink/Stitch 3.3.0, macOS:

| Design | Stitches | Color changes | Stitched size (mm) | DST | PES | Render |
| ------ | -------- | ------------- | ------------------ | --- | --- | ------ |
| logo | 8557 | 3 | 81.0 x 81.0 | ok | ok | ok |
| lineart | 1022 | 0 | 75.8 x 75.8 | ok | ok | ok |
| text | 1427 | 1 | 57.8 x 50.0 | ok | ok | ok, travel threads between some letters |
| gradient | 9684 | 5 | 90.0 x 90.0 | ok | ok | ok |
| photo | 11899 | 5 | 90.0 x 60.0 | ok | ok | ok |

No file needed a manual edit and no export reported an error. In the text image,
Ink/Stitch joins running stitches less than 3 mm apart with a plain stitch, so a few
letters are linked by a thread (m to a, e to i, n to s). Trims come in M4.

### M4: stitch order, trims and the estimate

2026-12-17, same setup. Ink/Stitch's numbers come from its CSV export; the report's
from `--report`.

| Design | Ink/Stitch stitches | Report estimate | Off by | Ink/Stitch trims | Report trims | DST | PES | Render |
| ------ | ------------------- | --------------- | ------ | ---------------- | ------------ | --- | --- | ------ |
| logo | 8490 | 8575 | +1.0% | 2 | 2 | ok | ok | ok |
| lineart | 1001 | 1097 | +9.6% | 4 | 4 | ok | ok | ok |
| text | 1379 | 1254 | -9.1% | 38 | 38 | ok | ok | ok, no travel threads between letters |
| gradient | 9666 | 9645 | -0.2% | 0 | 0 | ok | ok | ok |
| photo | 11838 | 11444 | -3.3% | 12 | 12 | ok | ok | ok |

Color changes matched on all five too. The spec's formula (fill area / (row spacing x
stitch length) + running length / stitch length) gave 3223 for the logo, 62% under.
