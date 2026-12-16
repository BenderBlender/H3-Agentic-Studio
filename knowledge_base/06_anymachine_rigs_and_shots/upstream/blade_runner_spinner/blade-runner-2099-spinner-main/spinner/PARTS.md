# Spinner: parts breakdown

Written from the eight references in `refs/` (five views of a grey maquette, three photographs of the full-size
vehicle). Measurements were taken off `ref_5.jpg`, the side view, and checked against the other four maquette views.
Seven later references (`ref_9` to `ref_15`: film frames and the full-size prop) set the lamps and the pod fronts.
The cabin and every fitting a hand touches were redone on 2026-11-27 from `ref_7` and `ref_15` with the design sheets in
`refs/design/` (generated design aids, listed at the end).

## Scale and axes

- Overall length 5.30 m (tail to pod nose), width 2.16 m over the pods, roof at 1.57 m, roof equipment to 1.86 m.
  The references carry no dimension. 5.3 m is my choice: it makes the seat, the door opening and the person-sized
  cabin in `ref_6` and `ref_7` come out right. Scale the root if you know the real figure.
- In `ref_5` the car spans 2042 px, so 2.6 mm per pixel; every station below was read off it at that scale.
- Build axes: +X forward, +Y left, +Z up, ground at z = 0. The saved file faces -Y (so +Z forward in Houdini).
- The car sits on its belly and pod undersides as in `ref_6` and `ref_8`; the three rollers are small and tucked up.

## Body section

The cabin is a prism. Half section, from the centre out: roof spine (0.09 m wide, z 1.57), roof facet falling to the
door top edge (y 0.82, z 1.37), side glass leaning out to the beltline crease (y 1.04, z 0.92 at the rear falling to
0.80 at the front), upright lower door, rocker (z 0.38 to 0.28), tooth strip recess, belly edge (y 0.80, z 0.20).

The rear hull is a loft through five stations of six points each (spine edge, deck edge, shoulder, chine, sill, belly
edge) at x = -0.84 (the door's rear edge, not a flat station), -1.40, -1.80, -2.30 and -2.62. The belly is flat to
x = -1.76 and then rakes up to z 0.90 at the tail.

## Groups and what moves

| Group | What | Moves |
|---|---|---|
| `body` | rear hull, rocker and belly, roof spine with hinge barrels, windshield frame, header, A pillars, cowl, engine bay, roof equipment, tail | no |
| `door_L`, `door_R` | door skin with three openings (roof, upper, lower), gaskets and frit bands, hinge knuckle and arm, latch tongues, a recessed release (framed pan, hinged paddle, lock), inner liner with embossed leather trim, cast pull on a plate, latch release, speaker grille, sill light | scissor door: hinge at the foot of the A pillar, axis across the car leaning 15 degrees, 0 to 78 degrees |
| `door_*_glass` | three panes per door, child of the door | with the door |
| `body_glass` | windshield, and the lenses of the tail and pod lamps | no |
| `screens` | the lit faces in the cabin, on the display atlas: monitor panes, tablet, switch bank, twelve key legends, two readouts, three radio windows | no |
| `lights` | the LED panels: two tail and two pod behind lenses, two upright strips in the engine bay; on the lamp atlas `textures/lights.png` | no |
| `pod_L`, `pod_R` | pod shell, outer plate with two pockets and two slots, pocket steps, nose collar and rim, lamp (raised surround, hood panel, back plate, lens), inner box with a grab handle (knurled bar, welded bosses, bolted feet) on a backing plate, pegs, top blocks, neck and root | no |
| `wheel_FL`, `wheel_FR`, `wheel_R` | tyre with tread bars, hub, bolts | spin about the axle |
| `interior` | the cabin shell: floor, sills with conduits, bulkhead, console body with embossed leather flanks, dash with knee bolsters and vents, monitor and tablet housings, overhead housing, visor | no |
| `seats` | two bucket seats: moulded shell and wings, cushion pleated across and rolled over its edges, headrest with five-sided plates, rails, adjusting bar, recline lever, belt buckle and anchor | no |
| `cabin_fit` | every fitting fixed in the cabin: the console's side panel, throttle quadrant and toggle strip, the dash switch panel, gauges, grab bar and glove door hardware, the monitor's bezel and thumbwheel bar, three overhead radios, hand microphone on a coiled lead, stick brackets, clips, and 207 fasteners (341 modelled fasteners in the whole pass, counting seats, sticks, pedals, doors and pods; the build prints the count) | no |
| `lever_L`, `lever_R` | pilot's two control sticks: knuckle, twin struts, slotted frame, spring, link plate, twin ringed grips on a column with a red button | turn on the bracket pin at the dash, 18 degrees forward to 8 back |
| `pedal_L`, `pedal_R` | cast lattice pedals with a fluted roller and a clamp hub | pivot on the cross shaft, 0 to 20 degrees |

`spinner_info.json` has each group's pivot, axis and limits for whoever imports it.

## Exterior parts, front to back

- **Pods** (x 1.24 to 2.65, y 0.76 to 1.08, z 0.06 to 0.82): tall narrow slabs, 0.32 m wide, with an upright face
  (`ref_13`); a notch at the rear lower corner for the root; outer plate 12 mm proud; two trapezoid pockets, each
  in a raised step; two round-ended slots; three tick slots on the top edge; a collar round the nose with a rim
  line behind it; on the face a raised steel surround 0.25 by 0.54 m, in it a smoked lens 0.18 by 0.38 m over
  three blocks of LEDs, and a sloping hood panel in a pocket above the lens; raised box on the inner face with a
  grab handle 0.21 m long (17 mm bar, knurled sleeve, hex-bolted feet; `sheet_06`); two pairs of pegs; two blocks on the inner top edge. The roller inside is 0.20 m wide.
- **Engine bay** (between the pods, under the cowl lip): floor plate, back wall, roof block; finned drum (core, sixteen
  plate fins, cross axle); loop bracket with crossbar and wedge cap on the car's right; framed canister with rails,
  bands, clamps and lid on the car's left; two feed pipes, a drain with a cock, two posts; an upright strip of 14 amber LEDs in the bracket's loop and on
  the canister's front (`ref_9`). The bay is 1.52 m wide between the pods.
- **Cowl**: red plate with three groups of three louvres and a perforated panel (5 x 16 holes), under-box, front lip
  with a slot, step, two raised trim lines; a wing each side down to the pod; a flap over each pod root with three
  slats and a rib.
- **Windshield**: frame in one plane with a six-sided, round-cornered opening, 5.5 mm glass in a gasket with a frit
  band, two wiper arms, header following the roof and raked back under the doors' roof edge, two A pillar slabs
  set 8 cm inboard of the door edges, a door hinge (base, two cheeks, pin, four bolts) on each cowl wing.
- **Doors**: see the table. Outline and openings were traced from `ref_5`.
- **Rocker**: tooth strip (70 teeth a side), two marker lamp pods with red lenses, a bracket.
- **Rear hull**: panel joints cut 4 mm wide (B panel, quarter panel front edge, a vertical joint ahead of the tail);
  a raised chevron step on the lower quarter; five tick slots and a recess a side; the cable loom down the right-hand
  B panel into a gland box (`ref_6`).
- **Roof equipment** (on the falling roof behind the cabin): plinth; wedge fin with a flanged, louvred red front
  (eight slats) and a slot in its tail; antenna on the car's right (pyramid base, ball stack, stub); scanner on the
  car's left (post, body, rear funnel, lens head with ring and lens, two tube hoops, two rails, strap); two deck
  hatches.
- **Tail**: bay cut into the deck with a raised six-sided frame, gate, floor, two shelves, two hatch plates with a V
  between them, latch, stops; fascia ledge; a lamp each side in a hooded recess (two rows of 26 red LEDs behind a lens, as on the full-size prop); three slots in the raked underside;
  five fins each side of the rear roller; roller fork and axle.
- **Belly**: keel, three ribs, six pads with slats. No reference shows the underside, so this is kept plain.

## Interior parts

Listed in the header of `interior.py`; the hardware itself is in `fittings.py`. The pilot sits on the car's left
(`ref_7`, `ref_15`):

- **Monitor** (centre x 0.63, y 0.53, z 0.88, leaning back 12 degrees): cast housing, black mask, one aluminium bezel
  with a wide and a narrow window held by twelve screws, sheet hood with leather pads, and under it a bar of fourteen
  knurled thumbwheels on a shaft between two cast ears. Two knurled adjusters on the right side of the case.
- **Control sticks** (pivots at x 0.74, z 0.80, y 0.82 and 0.235): each hangs from a two-cheek bracket (the left on
  the knee bolster, the right on the dash face) and runs down and back 0.44 m: knuckle on a pin, two polished struts
  with clamp bands joined by a loop of pipe over their heads, a slotted steel frame with a return spring and a loom,
  a link plate with lightening holes. At its foot a fork carries the grip: a square black column with a lit red
  button on top and a ringed rubber grip each side, 119 mm long, splayed 7 degrees, with a knurled cap.
- **Pedals** (shaft at x 1.00, z 0.30; y 0.64 and 0.40): cast plate 132 by 200 mm with clipped top corners, a raised
  rim, eight square openings and four between spokes, a fluted rubber roller between two lugs, a split clamp hub.
- **Console**: on its top beside the seats a panel 420 by 140 mm that reads from the pilot's seat (front to rear:
  selector lever on a three-cornered plate, twelve keys with lit legends, two amber readouts over three rockers and
  two toggles, a knob, a push button, a red mushroom button in a pocket); ahead of it two T-handle levers in notched
  gates; then a strip of seven toggles between guard rails; then the lit switch bank in a screwed bezel; then the
  tablet on its stalk with a clamp knob. Embossed leather on both flanks.
- **Dash**: three gauges over the console, a switch panel on the passenger side (ten toggles, one under a red guard,
  two buttons), a grab bar in a ringed rubber sleeve between two cast stanchions, a glove door on a hinge with a
  quarter-turn latch.
- **Seats**: see the table. Pleats run across the seat at 30 mm pitch, as in both photographs.
- **Overhead**: a stepped housing under the roof spine, no wider than the spine so the door roofs close beside it;
  three radio units facing down (toggles, knob, lit window, multi-pin connector, four thumbscrews each), a loom
  along each side in clips, and a hand microphone on a hook with a coiled lead.
- **Door liners**: cast pull handle with finger scallops on a plate, a latch release with a red-tipped lever in a
  cast housing, leather trim with channel ribs, a perforated speaker grille.

Everything in the cabin sits under the windshield: the monitor hangs between the two levers over the pilot's knees,
its hood 10 cm or more below the glass, and the tablet's top is 6 cm below it. `check_inside.py` tests this and
must print INSIDE. (An earlier build had the tablet 18 cm through the glass and the monitor hood through it too; it
did not show in Blender because the glass was clear, and showed at once in Houdini.)

## Where the references disagree, and what won

- The maquette has no glass, wheels up, and a plain cylinder where the photographs show the hooded monitor. The
  photographs win for the cabin; the maquette wins for the outside shape.
- The maquette's rear roller is larger than anything visible in the photographs. It is built small and tucked.
- The maquette's pod noses are rounded and carry no lamp; the prop's (`ref_13`) are square-shouldered with a lens
  in a raised surround. The prop wins for the pod front and width, the maquette for the pod's outer side.
- The doors in `ref_6` and `ref_8` stand on end from the front of the cabin: scissor doors. The hinge is an exposed
  knuckle on the cowl wing at the foot of each A pillar, ahead of and above the door's front corner, so that every
  part of the door moves up and back out of the opening. It leans 15 degrees so the open doors splay as in `ref_8`.

## Cabin dirt

The cabin's dirt is not modelled and not painted by eye: [AnyWreck](https://github.com/apekshik/anywreck) is run on the cabin at
severity 0 with the profile in `wear_cabin.json`, which says what the cabin is made of and how it gets dirty, and its
masks (staining, grime, edge wear, run marks, soil, damp) drive a layer in `materials.py` that is baked into the
maps of `interior`, `seats`, `cabin_fit`, `lever_L/R`, `pedal_L/R` and the liner side of `door_L/R`. No geometry,
triangle count, UV or pivot changes. What each mask looks like on each kind of surface follows the photographs of
the prop (`ref_7`, `ref_15`): grease-black in hollows, brown tarnish on the alloy, bright rubbed edges, pale dust,
darkened and rubbed leather. `NOTES.md` has how to turn it up, down or off.

## Fittings and the design sheets

The references show the cabin from two angles and from a distance, so a fitting is a few dozen pixels in them. Each
was first drawn as a clean sheet by an image model working from crops of `ref_7` and `ref_15` (`refs/design/crops/`),
then modelled by script in `fittings.py`. The sheets are generated design aids, not references: where a sheet and a
photograph disagree the photograph wins, and where the photographs show nothing the sheet is my own design in the
same language.

| Sheet | What it settled | Basis |
|---|---|---|
| `sheet_01_control_stick`, `sheet_02_twin_grip` | arm of two struts, frame, spring and link plate; the twin ringed grips on a column | both photographs show it clearly; the sheet only cleans it up |
| `sheet_03_pedal` | lattice pattern, roller, lugs | `ref_15` shows the plate and roller; the sheet's top-hung arm was not used (the prop's pedals stand on a cross shaft) |
| `sheet_04_side_console_panel` | layout and parts of the panel beside the seats | `ref_15`, `ref_7`; legends are mine |
| `sheet_05_switchgear` | toggle, guarded toggle, rocker, push button, knob, key, T lever and gate, quarter-turn latch | period hardware, not readable in the photographs |
| `sheet_06_door_and_grab_handles` | door release, door pull, latch release, pod grab handle, passenger grab bar | not in any reference: designed |
| `sheet_07_overhead_console` | radio units, loom, microphone | `ref_15` shows units and a coiled lead there; their faces are designed |
| `sheet_08_seat_fittings` | shell, pleats across the cushion, headrest plate, recline lever, buckle, rails | cushion, shell and headrest plate from `ref_7`; lever, buckle and rails designed |
| `sheet_09_monitor` | bezel with two windows, thumbwheel bar, adjusters | both photographs |
| `sheet_10_cabin_layout` | where things sit | both photographs; used as a check only |

`blender -b --factory-startup --python fit_bench.py` builds every fitting on a bench and renders it in clay
(`renders/bench/`).
