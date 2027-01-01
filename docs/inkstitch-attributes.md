# Ink/Stitch attributes

Every attribute name, value, and namespace URI below was checked against the Ink/Stitch
source. Links point at the v3.3.0 release (the version people install), commit
[`b0edd96`](https://github.com/inkstitch/inkstitch/tree/b0edd96311ece82ee48816dc93466274b12c2a9c).
The same names were also checked on `main` at commit `c9a1a05` (December 2026), and
none had changed. `bean_stitch_repeats`, added on 2027-01-01, was checked on `main` at
commit `5a3988c` the same day.

`stitchprep/core/inkstitch_out.py` writes these. A test fails if it writes an
`inkstitch:` attribute that is not listed here.

## Namespaces

| Prefix | URI | Source line |
| ------ | --- | ----------- |
| `inkstitch` | `http://inkstitch.org/namespace` | [lib/svg/tags.py#L9][src-ns] |
| `inkscape` | `http://www.inkscape.org/namespaces/inkscape` | [tests/lettering/fonts/testfont/ltr.svg#L12][src-ns-inkscape] |
| `sodipodi` | `http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd` | [tests/lettering/fonts/testfont/ltr.svg#L13][src-ns-sodipodi] |

[src-ns]: https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/svg/tags.py#L9
[src-ns-inkscape]: https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/tests/lettering/fonts/testfont/ltr.svg#L12
[src-ns-sodipodi]: https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/tests/lettering/fonts/testfont/ltr.svg#L13

## Fill attributes (on every fill path)

All `inkstitch:` names are in the attribute list in
[lib/svg/tags.py#L58](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/svg/tags.py#L58).
The second link is where the setting is defined, with its default.

| Attribute | What it does | Our value | Ink/Stitch default | Source lines |
| --------- | ------------ | --------- | ------------------ | ------------ |
| `inkstitch:fill_method` | Fill type | `tatami_fill` | `tatami_fill` | [tags.py#L79](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/svg/tags.py#L79), [fill_stitch.py#L166](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/fill_stitch.py#L166) |
| `inkstitch:angle` | Direction of the stitch rows, in degrees, counter-clockwise, 0 is horizontal | long axis of the shape, whole degrees | 0 | [tags.py#L80](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/svg/tags.py#L80), [fill_stitch.py#L300](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/fill_stitch.py#L300) |
| `inkstitch:row_spacing_mm` | Distance between rows | 0.4 | 0.25 | [tags.py#L100](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/svg/tags.py#L100), [fill_stitch.py#L364](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/fill_stitch.py#L364) |
| `inkstitch:max_stitch_length_mm` | Longest stitch in a row | 4 | 4.0 | [tags.py#L99](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/svg/tags.py#L99), [fill_stitch.py#L346](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/fill_stitch.py#L346) |
| `inkstitch:fill_underlay` | Underlay on or off | `true` | on | [tags.py#L93](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/svg/tags.py#L93), [fill_stitch.py#L682](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/fill_stitch.py#L682) |
| `inkstitch:fill_underlay_angle` | Direction of the underlay rows, degrees | fill angle + 90 | fill angle + 90 | [tags.py#L94](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/svg/tags.py#L94), [fill_stitch.py#L687](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/fill_stitch.py#L687) |
| `inkstitch:fill_underlay_inset_mm` | How far the underlay stays in from the edge | 0.4 | 0 | [tags.py#L95](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/svg/tags.py#L95), [fill_stitch.py#L735](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/fill_stitch.py#L735) |

## Running stitch attributes (on every running stitch path)

| Attribute | What it does | Our value | Ink/Stitch default | Source lines |
| --------- | ------------ | --------- | ------------------ | ------------ |
| `inkstitch:stroke_method` | Stroke type | `running_stitch` | `running_stitch` | [tags.py#L126](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/svg/tags.py#L126), [stroke.py#L77](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/stroke.py#L77), [stroke.py#L85](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/stroke.py#L85) |
| `inkstitch:running_stitch_length_mm` | Stitch length along the line | 2 | 2.5 | [tags.py#L129](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/svg/tags.py#L129), [stroke.py#L155](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/stroke.py#L155) |
| `inkstitch:bean_stitch_repeats` | Bean stitch: sews each stitch back and forth this many more times. A string of whole numbers with spaces; one number repeats for every stitch. 1 sews each stitch three times. | `1` on lines sewn over a fill; left out on lines on fabric | 0 | [tags.py#L127](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/svg/tags.py#L127), [stroke.py#L116](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/stroke.py#L116), [stroke.py#L963](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/stroke.py#L963), [element.py#L165](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/element.py#L165), [running_stitch.py#L490](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/stitches/running_stitch.py#L490) |

## Trim attribute (on any path that needs a trim after it)

| Attribute | What it does | Our value | Ink/Stitch default | Source lines |
| --------- | ------------ | --------- | ------------------ | ------------ |
| `inkstitch:trim_after` | Lock stitches and a thread cut after this shape | `true` when the jump to the next shape of the same color is over `trim_jump_mm`; left out otherwise | off | [tags.py#L195](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/svg/tags.py#L195), [element.py#L455](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/element.py#L455), [stitch_plan.py#L91](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/stitch_plan/stitch_plan.py#L91), [stitch_plan.py#L97](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/stitch_plan/stitch_plan.py#L97) |

## Document attributes

| Attribute or element | Where | What it does | Our value | Source line |
| -------------------- | ----- | ------------ | --------- | ----------- |
| `inkstitch:inkstitch_svg_version` | element inside `<metadata>` | Ink/Stitch file format version. Without it, a file with Ink/Stitch attributes counts as old: Ink/Stitch asks to update it and rewrites settings. | `4` | [update.py#L18](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/update.py#L18), [update.py#L24](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/update.py#L24), [update.py#L68](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/update.py#L68), [metadata.py#L51](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/metadata.py#L51) |
| `inkscape:groupmode` | each color group | Makes the group an Inkscape layer | `layer` | [tags.py#L32](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/svg/tags.py#L32) |
| `inkscape:label` | layers and paths | Name shown in Inkscape and in Ink/Stitch warnings | `Thread 1 Prussian Blue (PES 1) #0e1f7c`, `Fill 1.2` | [tags.py#L31](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/svg/tags.py#L31) |
| `sodipodi:namedview` with `inkscape:document-units` | first child of `<svg>` | Inkscape shows the document in mm | `mm` | [tags.py#L36](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/svg/tags.py#L36), [tags.py#L42](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/svg/tags.py#L42) |

## How Ink/Stitch reads the file (checked, so the output matches)

- A path with a fill color becomes a fill, and a path with a stroke color becomes a
  stroke. Fills get `stroke:none`, and running stitches get `fill:none`.
  [nodes.py#L50](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/utils/nodes.py#L50),
  [nodes.py#L52](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/utils/nodes.py#L52)
- A fill path is one polygon. The biggest subpath is the outline and every other
  subpath is a hole, whatever the fill-rule. So each shape gets its own path.
  [fill_stitch.py#L934](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/fill_stitch.py#L934)
- Rows run along the direction `(cos a, -sin a)` in page coordinates, where y points
  down, so a positive angle tilts up and to the right on screen.
  [fill.py#L123](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/stitches/fill.py#L123)
- `*_mm` values are real millimeters, converted to pixels at 96 per inch.
  [element.py#L120](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/element.py#L120),
  [units.py#L12](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/svg/units.py#L12)
- Path coordinates go through the document's `viewBox` scale, so a document with
  `width="90mm"` and `viewBox="0 0 90 90"` comes out 90 mm wide.
  [units.py#L132](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/svg/units.py#L132)
- Booleans accept `true`, `yes`, `t`, `y`, or `1`, in any case.
  [element.py#L108](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/element.py#L108)
- Fills under 20 square pixels (about 1.4 mm²) get a "Small Fill" warning, and very
  small ones are stitched as a running stitch around the outline.
  [fill_stitch.py#L1415](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/fill_stitch.py#L1415)
- A stroke path is sewn one subpath at a time.
  [stroke.py#L921](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/stroke.py#L921)
- Two stitch groups less than 3 mm apart (the default `collapse_len`) are joined by a
  plain stitch, with no jump or lock stitches. That is why each connected running line
  is written as one unbroken path.
  [stitch_plan.py#L32](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/stitch_plan/stitch_plan.py#L32),
  [stitch_plan.py#L71](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/stitch_plan/stitch_plan.py#L71),
  [settings.py#L11](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/utils/settings.py#L11)
- A fill starts at its point nearest the last stitch of the shape before it, and ends
  at its point nearest the next shape. So the jump after a fill is the gap between the
  two shapes, and stitch order decides it.
  [fill_stitch.py#L1021](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/fill_stitch.py#L1021),
  [fill_stitch.py#L1032](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/fill_stitch.py#L1032),
  [element.py#L784](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/element.py#L784)
- A running stitch starts at the first point of its path and ignores where the needle
  is, so we turn each path to start at its end nearest the needle.
  [stroke.py#L735](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/stroke.py#L735),
  [element.py#L657](https://github.com/inkstitch/inkstitch/blob/b0edd96311ece82ee48816dc93466274b12c2a9c/lib/elements/element.py#L657)
