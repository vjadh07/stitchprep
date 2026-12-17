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
"$EXT/inkstitch.app/Contents/MacOS/inkstitch" --extension=png_realistic --dpi=300 out.svg > out.png
```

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
