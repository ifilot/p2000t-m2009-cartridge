# M2009 cartridge enclosure

Print-ready STLs for a two-part, multicolour case for this board. They are generated from the
OpenSCAD source in
[ifilot/p2000t-cartridges-openscad](https://github.com/ifilot/p2000t-cartridges-openscad)
(`cartridges/m2009/`). Change the case there and copy the new STLs here; don't edit these files.

![Case overview](cartridge_views.png)

## Parts

All files share one coordinate frame, so a slicer lines up the colour parts of each shell
automatically. Load each shell's files together as one multi-part object.

| File | Shell | Colour |
|---|---|---|
| `p2000t-m2009-top_main.stl` | top | black |
| `p2000t-m2009-top_label_m2009.stl` | top | orange |
| `p2000t-m2009-top_label_cartridge.stl` | top | white |
| `p2000t-m2009-top_namelabel.stl` | top | white |
| `p2000t-m2009-bottom_main.stl` | bottom | black |
| `p2000t-m2009-bottom_namelabel.stl` | bottom | white |

Both shells are already laid out for printing: outer face down on the bed, with 0.3 mm "mouse
ears" at the corners for bed adhesion.

`p2000t-m2009-test_top.stl` and `p2000t-m2009-test_bottom.stl` are an optional single-colour
fit-test section. It covers the +X side near the label end: the micro-USB opening, the BOOTSEL
hole and a corner pin.

## Hardware

- 4 × M3 heat-set inserts, 6.0 mm long (Ø4.6 hole), pressed into the top shell's bosses
- 4 × M3 × 8 screws, through the bottom shell

## Features

- Two windows in the top for the green (D1) and red (D2) LEDs
- An opening in the side wall for a micro-USB cable to the Pico W, and a hole in the bottom over
  the BOOTSEL button (press it with a pen), so the firmware can be updated with the case closed

## Variant: LEDs on bent leads (`bent-leds/`)

The same case for LEDs mounted with their leads bent 90° towards the label end, so the LEDs
point up out of the cartridge when it sits in the P2000T. Seen from above, they sit centred in
the 20 mm thickness, level with the "M2009" end label. Generated with `-D 'led_mount="bent"'`
from the same `case.scad`.

- **Fitting the LEDs:** insert D1 and D2 from the B side (the Pico side) into their usual holes,
  with the same polarity as the F-side silkscreen, and solder them on the F side. Bend both leads
  90° towards the label end about 1 mm below the board. The flange should sit about 0.3 mm past
  the board edge, leaving about 3.7 mm of straight lead after the bend. The domes then come out of
  the label-end panel, about 2.4 mm proud of it.
- **Case:** the two windows in the top face are gone. Instead, two Ø5.5 holes go through the
  label-end wall. They straddle the seam, so each shell has a half-round notch, which prints
  without overhangs. The pin post and socket block in the −X label-end corner are 0.8 mm narrower,
  so D2 clears them.
- **End label:** the "M2009" end label is left-aligned, as read from outside, with the same
  margin from the left edge as the LEDs have from the right. Its two halves
  (`*_namelabel.stl`) therefore differ from the standard set.
- **Unchanged:** the front inlay STLs are identical to the ones above.
