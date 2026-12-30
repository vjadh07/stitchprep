# Ink/Stitch exports of text.png

Real machine files, so the DST and PES readers are tested on what Ink/Stitch really
writes, and the CSV of the same design is the plan they are checked against.

Made on 2026-12-29 with the engine at commit f1eefc5, Inkscape 1.4.4 and Ink/Stitch 3.3.0
on macOS:

```
stitchprep tests/fixtures/text.png --width 90 --colors 6 --hoop 100x100 -o text.svg
inkscape text.svg --export-extension=org.inkstitch.output.csv --export-filename=text.csv
inkscape text.svg --export-extension=org.inkstitch.output.dst --export-filename=text.dst
inkscape text.svg --export-extension=org.inkstitch.output.pes --export-filename=text.pes
```

The design has 1379 stitches, 38 trims and one color change. These files are output, not
Ink/Stitch code. Remake them only when a test needs a newer Ink/Stitch.
