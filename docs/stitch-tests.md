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

### M9: machine files read back

2026-12-29, same setup, engine f1eefc5. Each DST and PES is read back with the engine's
own readers (`stitchprep/quality/dst.py` and `pes.py`) and checked against Ink/Stitch's
CSV of the same design with `stitchprep/quality/compare.py`. Cuts are trims plus color
changes. Every needle point in every file was within 0.07 mm of the plan, the rounding to
tenths of a mm, and no file split a stitch.

| Design | Stitches (plan, DST, PES) | Cuts (plan, DST, PES) | Color changes | Sews the plan |
| ------ | ------------------------- | --------------------- | ------------- | ------------- |
| logo | 8490, 8490, 8490 | 5, 5, 5 | 3, 3, 3 | DST yes, PES yes |
| lineart | 1001, 1001, 1001 | 4, 4, 4 | 0, 0, 0 | DST yes, PES yes |
| text | 1379, 1379, 1379 | 39, 39, 39 | 1, 1, 1 | DST yes, PES yes |
| gradient | 9666, 9666, 9666 | 5, 5, 5 | 5, 5, 5 | DST yes, PES yes |
| photo | 11838, 11838, 11838 | 17, 23, 33 | 5, 5, 5 | DST no, PES no |

The photo's extra cuts are its 16 untrimmed jumps from the fill underlay. The PES cuts
all 16 (every jump after the first is written with the trim bit). The DST cuts the 6 that
need 3 or more jump records, on a machine that cuts after 3 jumps. The PES thread colors
were the planned ones on all five.

### M9: lines drawn on a color kept

2026-12-31, same setup. Thin shapes drawn on one color are now sewn as running stitches
on top of it instead of merging into it. Counts from Ink/Stitch's CSV export at 90 mm.

| Design | Ink/Stitch stitches | Report estimate | Off by | Ink/Stitch trims | Report trims | Color changes |
| ------ | ------------------- | --------------- | ------ | ---------------- | ------------ | ------------- |
| logo | 8490 | 8575 | +1.0% | 2 | 2 | 3 |
| lineart | 1001 | 1097 | +9.6% | 4 | 4 | 0 |
| text | 1379 | 1254 | -9.1% | 38 | 38 | 1 |
| gradient | 9666 | 9645 | -0.2% | 0 | 0 | 5 |
| photo | 12383 | 11844 | -4.4% | 46 | 46 | 8 |

Only the photo changed at 90 mm. It keeps 47 highlight lines (reflections on the pot, the
saucer's rim, streaks on the table), for 34 more trims, and three of its colors get a
second block at the end so their lines are sewn over colors that come later. Its DST and
PES still have the untrimmed underlay jumps found on 2026-12-29 (DST 6, PES 14 extra
cuts). The logo keeps its thin white ring as a line on the navy below 80 mm wide, where it
used to merge away.

### M9: wide parts of thin shapes, and blurred edges

2027-01-01, same setup. A mostly thin shape now keeps its wide parts as fills (the
skier's beanie), and a blurred band along a drawn line counts as the color under the line
(the skier's drawcords). Counts from Ink/Stitch's CSV export at 90 mm.

| Design | Ink/Stitch stitches | Report estimate | Off by | Ink/Stitch trims | Report trims | Color changes |
| ------ | ------------------- | --------------- | ------ | ---------------- | ------------ | ------------- |
| logo | 8490 | 8575 | +1.0% | 2 | 2 | 3 |
| lineart | 1001 | 1097 | +9.6% | 4 | 4 | 0 |
| text | 1379 | 1254 | -9.1% | 38 | 38 | 1 |
| gradient | 9666 | 9645 | -0.2% | 0 | 0 | 5 |
| photo | 12820 | 12207 | -4.8% | 59 | 59 | 9 |

Again only the photo changed: 61 lines drawn on a color (was 47), 24 fills (was 21), and
four of its six colors get a second block at the end.

### M9: holes of details filled

2027-01-01, same setup. A shape's holes are filled back in when only details too thin to
fill sit in them and the shape then fills (the skier's beanie with its letters). Counts
from Ink/Stitch's CSV export at 90 mm.

| Design | Ink/Stitch stitches | Report estimate | Off by | Ink/Stitch trims | Report trims | Color changes |
| ------ | ------------------- | --------------- | ------ | ---------------- | ------------ | ------------- |
| logo | 8490 | 8575 | +1.0% | 2 | 2 | 3 |
| lineart | 1001 | 1097 | +9.6% | 4 | 4 | 0 |
| text | 1379 | 1254 | -9.1% | 38 | 38 | 1 |
| gradient | 9666 | 9645 | -0.2% | 0 | 0 | 5 |
| photo | 12582 | 12025 | -4.4% | 56 | 56 | 9 |

Only the photo changed (the other four SVGs are the same as the last build, byte for
byte): 25 fills (was 24) and 57 lines (was 61), 3 fewer trims. Its DST and PES read back
with the same 12582 needle points and 9 color changes as the plan. The extra cuts before
its untrimmed underlay jumps are the known difference from M9 build 2 (DST 5, PES 15).

### M9: thin shapes unlike the colors around them kept

2027-01-01, same setup. A thin shape between colors that is no mix of them is kept as a
line over the fill it merges into (the skier's face band, fingers and shoe stripes).
Counts from Ink/Stitch's CSV export at 90 mm.

| Design | Ink/Stitch stitches | Report estimate | Off by | Ink/Stitch trims | Report trims | Color changes |
| ------ | ------------------- | --------------- | ------ | ---------------- | ------------ | ------------- |
| logo | 8490 | 8575 | +1.0% | 2 | 2 | 3 |
| lineart | 1001 | 1097 | +9.6% | 4 | 4 | 0 |
| text | 1379 | 1254 | -9.1% | 38 | 38 | 1 |
| gradient | 9666 | 9645 | -0.2% | 0 | 0 | 5 |
| photo | 12646 | 12078 | -4.5% | 61 | 61 | 9 |

Again only the photo changed: 62 lines (was 57), 5 more trims. Its DST and PES read back
with the same 12646 needle points and 9 color changes as the plan, and the same known
extra cuts before untrimmed underlay jumps (DST 5, PES 15).

### M9: lines over a fill sewn as triple runs

2027-01-01, same setup. Lines sewn over a fill carry `inkstitch:bean_stitch_repeats`
"1", so Ink/Stitch sews each of their stitches three times. Counts from Ink/Stitch's
CSV export at 90 mm.

| Design | Ink/Stitch stitches | Report estimate | Off by | Ink/Stitch trims | Report trims | Color changes |
| ------ | ------------------- | --------------- | ------ | ---------------- | ------------ | ------------- |
| logo | 8490 | 8575 | +1.0% | 2 | 2 | 3 |
| lineart | 1001 | 1097 | +9.6% | 4 | 4 | 0 |
| text | 1379 | 1254 | -9.1% | 38 | 38 | 1 |
| gradient | 9666 | 9645 | -0.2% | 0 | 0 | 5 |
| photo | 12986 | 12267 | -5.5% | 61 | 61 | 9 |

Only the photo has lines over a fill (62), so only it changed: 340 more stitches.
Its DST and PES read back with the same 12986 needle points and 9 color changes as the
plan, and the same known extra cuts (DST 5, PES 15). In its stitch scores the needle
points on red spots of the density map went from 4344 to 4757, as expected with three
needle points on each spot of a triple run.
