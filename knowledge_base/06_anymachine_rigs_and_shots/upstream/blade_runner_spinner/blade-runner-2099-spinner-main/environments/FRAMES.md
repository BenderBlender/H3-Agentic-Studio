# The four frames: what is in them and how big

A study of the four reference frames, written before modelling. The frames are four film stills, referred to here
by their local file names, `../spinner/refs/ref_9.jpg` to `ref_12.jpg`. The ruler is the spinner: 5.3 m long,
about 2.3 m across the pods, lamps at the positions in `../spinner/spinner_info.json`. Pixel positions are in the
frame as saved (x from the left, y from the top). Every distance below rests on an assumed field of view; where
that matters it is noted. Some sizes were measured again while building; those are listed at the end, and the
build follows the later numbers.

## ref_9: the street (1080 x 1920, an upright crop of a wide shot)

**Camera.** The pod lamps of the near spinner are 375 px apart for 1.84 m, so 204 px per metre at its nose. The
street's vanishing point is at x = 440, y = 1140; the ground under the nose is at y = 1570. So the camera is
(1570 - 1140) / 204 = 2.1 m above the road. The tail of the car (5.1 m further away) meets the ground at about
y = 1475, which fits a nose distance of 20 to 25 m; 22 m is used, which makes the focal length 4400 px and the
vertical field of view 24.6 degrees. The camera is turned 1.3 degrees right of the street's axis and 2.3 degrees up.

**The spinners.** There are two. The near one shows its right flank (275 px of it against 405 px of front), so it
is turned about 15 degrees. A second one stands behind it to the right: its windscreen is at x 530 to 740,
y 1220 to 1300, its lamps at y 1335 to 1400, which puts its nose about 33 to 35 m away and 2.5 m right of the camera.

**The street.** The left kerb runs from (0, 1400) to (130, 1340): 3.3 m left of the camera. A bollard stands on it
at 38 m (x 20 to 50, y 1250 to 1380, about 1.1 m tall). The build uses a 9 m road, 2.2 m sidewalks, walls 13.4 m
apart and a camera 1.2 m left of the middle. The gap of sky at the horizon is 180 px wide, so the last buildings
that still show are about 330 m away. The left skyline at the top of the frame is 140 to 190 m away and 38 to 42 m
up; the right side leaves the top of the frame, so it is over 56 m. Left buildings are built 35 to 45 m tall, right
ones 55 to 70 m.

**What stands where.**

| In the frame | Where | Built as |
|---|---|---|
| Dark blue-green wall at the left edge, x 0 to 100 | left side, 55 to 75 m | building L1, dark panelled, few openings |
| Stepped canopy of dark slats, x 0 to 240, y 400 to 660 | on that wall at about 50 m, 8 to 11.5 m up, reaching 3.3 m | `tiered_awning`: seven slats, the lowest longest |
| Round turret with lit windows, x 110 to 310, y 200 to 600 | left, about 80 m, some 4 m across, body 14.5 to 19 m up | `turret` on building L2 |
| Arch with a lit rim, x 150 to 190, y 910 to 1110 | left, about 90 m, 2.7 to 6.8 m up; a heavy band above it at 7.6 m | arcade of arched bays under a cornice on L2 |
| Stepped skyline, x 265 to 310, y 0 to 200 | left, 140 to 190 m, about 40 m up | stepped crown on L2 and the blocks on L3 |
| Two heavy cables across the whole frame, y about 300 and 490 at the middle | 40 to 45 m away, 10.3 and 8.1 m up at mid span | two catenaries wall to wall |
| Poles with cross bars reaching into the gap from the right, at (490 to 600, 170), (520 to 560, 430) and lower | right side, 150 to 240 m, 20 to 50 m up, 3.6 to 5 m long | `crossarm` with insulators, and bundles of thin cable from them |
| Green wall filling the right, x 780 to 1080 | right side, 54 to 102 m | building R1, green concrete |
| Pale stepped block, x 780 to 860, y 330 to 480 | on that wall, about 14 to 19 m up | `stepped_block` |
| Lit slot of window at the right edge, y 215 to 300 | right side, near | lit windows by chance, not placed |
| Two ribbed columns, x 740 to 800, y 1130 to 1290 | 48 m away, 2.1 m right of the road's middle, each about 0.35 m across and 1.75 m tall | `insulator_stack` |
| Dark tank with a flanged pipe along its top, x 870 to 1080, y 1140 to 1330 | 48 m, 3.5 to 5.9 m right of the middle, top at camera height | `transformer`, `flanged_pipe` |
| Upright pipes with bends, x 820 to 850, y 1070 to 1140 | behind the tank, to about 3 m | pipes in the yard |
| Drain grate, (790, 1800) | 14 m ahead, 0.8 m right of the camera | `grate` |
| Level line across the far end at the horizon | far end | a low viaduct at 424 m |
| Road: bright wet sheets, dark rough patches, streaks along the street, a joint across at y 1600 | | first a height field with plates, joints, ruts and streaked wear under a water sheet; later rebuilt as wet asphalt with standing water (`NOTES.md`) |

The equipment on the right stands well into the road (2.1 m from its middle). It is built on a plinth that takes
the right lane, because that is where the frame has it.

**Light.** The sky gap is the brightest thing, cream at the top. The left wall is dark and blue-green, the right
wall is lit and green, the pale block on it is in full light. So the sun is beyond the far end of the street,
high enough to clear it, and a little to the left. The haze thickens to nothing visible by about 300 m.

**Not readable.** Everything on the walls between 100 and 300 m is haze with a few dark shapes; the ground-floor
fronts on the right; what the right wall does below 5 m behind the equipment. Those are continued in the same
manner (bays, piers, cornices, pipes, signs) from a seeded kit.

## ref_10: towers over water (1080 x 1920)

The spinner is 210 px wide (2.3 m): 91 px per metre. With the frame's height taken as 15 degrees (assumed; nothing
else in the frame fixes it) it is 80 m away. Its centre is 0.8 m above the camera's height and 1.75 m left.

The quay at the foot of the near tower is a row of lamps at y = 1470, about 35 px apart. The far group of spires
stands on the water line at about y = 1400. If the camera is 25 m above the water those two lines put the near
tower 1.4 km away and the far group 3 km away, and the horizon at y = 1340 (camera tilted 3 degrees up). The camera
height is a guess; a different one moves both distances in proportion.

At 1.4 km a pixel is 0.19 m. The near tower (A) is then 192 m to the top of its cap (y = 470), with masts to
about 207 m; its top cage is 35 m wide and it widens downwards; its middle is 61 m right of the camera's axis.
The column beside it (B) reaches 216 m at its beacon (y = 380). A truss joins them at about 105 m. Quay lamps are
6.7 m apart. The far spires are 100 to 150 m tall.

What the towers are made of, as far as it reads: an open steel frame round drums and tanks, platforms at several
levels sticking out past the frame, a faceted truncated-cone cap, thin masts with a lamp, small warm white lamps
at platform corners and in vertical strings, a few glowing red panels. What is to the right of the crop is not in
the reference.

## ref_11: the field of panels (1080 x 1920)

The spinner is 330 px wide: 143 px per metre; with the frame's height taken as 20 degrees it is 38 m away, seen
from behind and about 7 degrees above. The horizon is 120 px from the top, so the camera looks 8.8 degrees down.

The tower's foot is at y = 540, 4.4 degrees below the horizon; it is 340 px (3.6 degrees) tall and 50 px wide at
the foot. With the camera 200 m up (a guess) the tower is 2.6 km away, 163 m tall and 24 m across its foot; all
three scale with the camera's height. It is a slim tapered column in ringed lengths on a flared foot, with fire at
the foot and two small fires beside it. A second, thinner one stands on the horizon at the top left.

The panels are small light rectangles in curved rows about the tower, about 6 px wide near it (3 m) and 15 to 20 px
where they are nearest the camera (4 to 5 m at 1.1 to 1.6 km). They stop about 1.6 km short of the camera; below
that the frame is dark ground. Some panels are bright, most are grey, with dark lanes between groups.

## ref_12: towers at night (a screenshot, 1318 x 865; the picture is x 65 to 1165)

Two spinners as red points with level red streaks, at 42% and 60% of the picture's width, a little below the
middle. Each is about 30 px long. With the picture's width taken as 30 degrees they are about 360 and 330 m away.
The red is at the left end of each and a dark body runs to the right of it: they are seen from behind and to one
side, flying to the right and away.

Behind them: tall dark slabs, their faces divided into fields; some fields are banks of level stripes (fins),
some carry rows of small orange windows. The left third is a dark mass, a greyer slab stands top centre, a slab
right of centre is lit blue-green from below, a tower top right has the brightest rows. Low in the middle the
slabs open on a haze full of points of light, pale in the middle and blue-green to the right, with an orange
glow at the lower left. Nothing in the frame gives a size for the towers.

## Measured again while building

The build scripts and `render_set.py` use these, not the first numbers above.

| Frame | First study | Measured again |
|---|---|---|
| ref_10 | spinner 80 m away, 1.75 m left, 0.8 m above the camera | its rear is 2.2 m wide over 211 px: 76 m away, 1.66 m left, 0.6 m above the camera, rear square to the camera and level |
| ref_10 | near tower's top cage 35 m wide, widening downwards, 192 m to its cap | 38 m wide and 189 m to the top of its dome at 1400 m, nearly one width all the way up, with an arm out of its left side 66 m up |
| ref_10 | column B beside the near tower | its middle is 103 m right of the camera's axis |
| ref_11 | tower 24 m across its foot | 13.5 m across at mid height for 163 m of height, flared at the foot |
| ref_11 | panels 3 m to 4 or 5 m wide | built 4 by 2.6 m |
| ref_11 | the second tower "on the horizon" | its foot is at the horizon in the frame, so it is far off and tall: 25 km and 400 m in the build. Only its direction, its apparent height and its foot being at the horizon come from the frame |
