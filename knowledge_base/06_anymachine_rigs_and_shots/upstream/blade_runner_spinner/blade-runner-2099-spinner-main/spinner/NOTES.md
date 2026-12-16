# AnyMachine experiment 7: a spinner, hard-surface modelled from photographs

A flying police car built part by part in Blender Python from eight reference pictures: five views of a grey
maquette and three photographs of the full-size vehicle (one of the cabin). Seven more came later (`ref_9` to
`ref_15`: film frames and photographs of the full-size prop) and drove the lamps and the pod fronts. No generated mesh was
used. The cabin fittings were first drawn as design sheets by an image model working from the cabin photographs
(`refs/design/`, generated design aids, not references) and then modelled by script. Built by an agent (Claude
Fable 5.2 in Claude Code) following [AnyMachine's `PIPELINE.md`](https://github.com/apekshik/anymachine/blob/main/PIPELINE.md) part 2, with four additions: moving groups
with real pivots and a clash test, a cabin with lit consoles, texture sets baked for Houdini, and a pass against
published hard-surface practice (below).

## What is here

| File | What |
|---|---|
| `refs/` | the fifteen references (`ref_1` to `ref_8` first; `ref_9` to `ref_15` later, saved from the chat), and the crops the first eight were measured from |
| `PARTS.md` | scale, axes, sections, the part list, where the references disagree |
| `spk.py` | part builders on top of `hardsurface/.../hs.py`: lofts, panels with openings, slabs, tubes, pleated cushions, boolean cuts, bevel and join per group; and for fittings, lathes about any axis, sections swept along a path, fluted and knurled cylinders, and fasteners (hex, socket cap, cross-recess, rivet) |
| `build_spinner.py` | the exterior, the groups, pivots, UVs, `spinner_info.json` |
| `refs/design/` | ten generated design sheets for the cabin fittings (`sheet_01` to `sheet_10`) and the crops of `ref_7` and `ref_15` they were drawn from: design aids, not references |
| `interior.py` | the cabin: shell, seats, and where every fitting goes |
| `fittings.py` | the hardware a hand touches, modelled once and placed many times: switches, knobs, keys, handles, stick grips, struts, pedals, radios, microphone |
| `fit_bench.py` | every fitting on a bench, rendered in clay into `renders/bench/` (local GPU) |
| `wear.sh`, `wear_cabin.py`, `wear_cabin.json` | the cabin's dirt, worked out by [AnyWreck](https://github.com/apekshik/anywreck): the run, the two ends of it (the cabin meshes split fine for AnyWreck, and its masks stored as `textures/cabin_wear_a.png`, `cabin_wear_b.png`, `cabin_wear.json`), and AnyWreck's profile of the cabin |
| `wear_view.py`, `rematerial.py` | the dirt masks as flat colour into `renders/wear/` (local, seconds); and rebuilding the shaders in `spinner.blend` from `materials.py` without rebuilding the model |
| `materials.py` | the surface pass: procedural shaders in object space, and the cabin's dirt laid over them |
| `tex_screens.py` | draws the display atlas and the stencil decals in `textures/` |
| `tex_lights.py` | draws the lamp atlas (`textures/lights.png`): the LEDs behind each lens |
| `flare_houdini.py` | the lamps' lens flare (streak and glow) as a Copernicus slap comp block for Karma; `hython flare_houdini.py in.exr out.png` flares a rendered picture |
| `render_spinner.py`, `compare.sh`, `go.sh` | check renders from each reference's camera, set beside the reference |
| `bake.py`, `farm.sh` | texture bakes, one job per group, and final stills on the cloud Blender farm |
| `assemble.py` | baked materials on the model, then USD, FBX and GLB into `export/` |
| `check_clash.py` | sweeps every moving group through its range and reports anything it cuts into (`clash.json`) |
| `check_inside.py` | tests that nothing in the cabin cuts through or lies outside any glass pane (`inside.json`) |
| `belly_view.py` | the underside from straight below, as a solid view (the other check views stand the car on a floor): `renders/belly_check.png`, or with the baked colour maps from `spinner_baked.blend -- tex`. The belly has four lift openings (our own design of 2026-11-28, after no reference: a thin slot each side at the front, a bigger, squarer one each side at the back); the lift-off simulation in `../environments/liftoff` blows from the same rectangles, so change both together |
| `web_glb.py` | the finished model at repository size, `export/spinner_web.glb` (43 MB, the one model file that is tracked): the same 20 meshes, pivots and materials as `export/spinner.glb`, with the maps as JPEG at their full size and the geometry Draco-compressed (465,692 triangles; Draco drops 111 degenerate ones). `-- check` imports it again, counts it and writes `renders/web_glb_check.png`. Run after `assemble.py`. |
| `verify_export.py` | re-imports the three exports and counts them (`export/verify.json`) |
| `houdini_check.py` | run with Houdini's `hython`: references the USD into a Solaris stage and checks axes, units, meshes, UVs, normals, materials, texture files and pivots (`export/houdini_check.json`) |
| `houdini_render.py` | run with `hython`: Karma test stills of the export into `renders/houdini/`; `--save` writes `houdini/spinner_check.hiplc`, the same network to open in Houdini |

## Running it

```
blender -b --factory-startup --python tex_screens.py          # display atlas and decals
blender -b --factory-startup --python tex_lights.py           # lamp atlas
blender -b --factory-startup --python build_spinner.py        # spinner.blend, about two minutes (-- --dry: build and count, save nothing)
bash wear.sh                                                  # the cabin's dirt from AnyWreck, about three minutes; after every build, before farm.sh
blender -b spinner.blend --python wear_view.py -- pilot seat  # where that dirt lands, as flat colour, into renders/wear/
blender -b --factory-startup --python fit_bench.py            # the fittings alone, in clay, into renders/bench/
./go.sh -- clay ref1 ref5                                     # rebuild, render, compare with the references
./go.sh -- color ref6 ref8 dash --open 1                      # shaded, doors open
bash farm.sh all                                              # bakes and stills on the farm
blender -b spinner.blend --python check_clash.py              # must print CLEAR
blender -b spinner.blend --python check_inside.py             # must print INSIDE
blender -b spinner.blend --python assemble.py                 # spinner_baked.blend and export/
hython houdini_check.py                                       # must print PROBLEMS: 0
hython houdini_render.py ext cabin tailc podc prop --save     # Karma stills, and the .hiplc
hython houdini_render.py far rear film --ev -9 --tag dusk     # the lamps at dusk, close and from 50 m
hython houdini_render.py film tailc --ev -9 --sky .05,.028,.016 --flare --tag flare                        # with the lens flare
hython houdini_render.py far farfront --ev -9 --sky .05,.028,.016 --flare threshold=2 streak=1.5 --tag flare   # and from 50 m
```

`hython` is `C:\Program Files\Side Effects Software\Houdini 22.0.508\bin\hython.exe`. Cabin check views in Blender:
`./go.sh -- color pilot ref7 console monitor passenger aft through --open 1`. Close views of the fittings:
`stickL stickR sidecon quadrant switches wheels overhead doorin pedals dashp seat seatfit` inside, `doorh podh` outside;
in Karma `hython houdini_render.py cabin stickLc stickRc panel quadrant switches wheels seatc pedalc doorpull overhead podhc doorhc --ev -1`
(the cabin has no lamp of its own in that stage, so the sky dome is turned up).

## In Houdini

Opened and rendered in Houdini 22.0.508 (Indie) with Karma XPU; stills are in `renders/houdini/`. Open
`houdini/spinner_check.hiplc` for a ready stage (reference, ground, sky dome, cameras, Karma settings, and the
lens flare block `/stage/lamp_flare`, built but not switched on for the daylight stills), or bring
`export/spinner.usdc` in yourself with a Reference or Sublayer LOP (SOPs: a USD Import).

- **Axes and units.** Metres, Y up, nose towards +Z, the car's left towards +X, lowest point on the ground at Y 0.
  `spinner_info.json` is written in Blender's axes (Z up, nose towards -Y): a point (x, y, z) there is (x, z, -y)
  in Houdini. Rotation axes are local to each part and need no conversion.
- **Materials.** One material per mesh. Every opaque one is a preview surface wired to five maps in
  `export/textures/` (`*_basecolor`, `*_roughness`, `*_metallic`, `*_normal`, `*_emission`); Karma renders it as
  is, and the same files plug into a MaterialX standard surface if you want to layer on it.
- **Cabin meshes.** The cabin is three static meshes so close-ups hold up: `interior` (the shell, 4096 maps),
  `seats` (2048) and `cabin_fit` (every fitting and fastener, 4096), plus the two sticks (2048 each) and two pedals.
- **How clean the cabin is.** The wear a hand leaves is in the roughness maps: grease smears, fingerprints, a dull
  film and hairline scratches on the metal, palms' polish on rubber and plastic. The inside face of every pane has
  its own film, cloth arcs and prints, with a roughness from about 0.1 up to 0.6 where it is greasiest, so the cabin's reflection in the
  windshield is smeared, not a mirror image. To clean a pane, lower its `*_glass_roughness` (and `*_glass_dirt` for
  how much it blocks the view); to dirty it further, raise them. Both faces of a pane are in the one map. The
  outer face keeps a fine haze (roughness about 0.05 to 0.10) even where the wipers sweep: seen from the cabin that
  face mirrors the dash from inside the glass, and in Karma it was the sharper of the two reflections.
- **Cabin dirt.** On top of that the cabin is dirty the way a used one is, and where the dirt goes was worked out by
  [AnyWreck](https://github.com/apekshik/anywreck), not painted by eye. `wear.sh` runs its `wreck.py` on a copy of the cabin at
  severity 0 (no dents: nothing in a cabin is thin sheet) with the profile in `wear_cabin.json`, then its `decay.py`.
  That gives six masks: staining (AnyWreck's rust; indoors it is brown tarnish), grime, edge wear, run marks down
  upright faces, soil tracked onto the floor, and how long a place stays damp (used for where dust lies). They are
  stored as a grid of 1 cm cells over the cabin (`textures/cabin_wear_*.png`) and `materials.py` lays them over each
  cabin surface by kind: black-brown grime packed into hollows, tarnish blotches with darker middles on the alloy,
  edges rubbed bright, pale dust on upward faces and in recesses, leather stained dark and rubbed pale, dry run
  marks. The colours and where each sits were read off the photographs of the prop (`ref_7`, `ref_15`). It is all in
  the baked maps of `interior`, `seats`, `cabin_fit`, the sticks, the pedals and the door liners; the exterior, the
  pods and the outside of the doors do not have it (only parts built by `interior.py` are tagged to receive it).
  To turn it down or up: `WEAR_AMOUNT` in `materials.py` (0 is the cabin as it was before, pictures in
  `renders/before_dirt/`), then `rematerial.py` and a rebake of those groups. To move it: the weights in
  `wear_cabin.json`, or `WEAR=0.8 AGE=0.8 bash wear.sh`.
- **Glass.** Each glass material also carries a MaterialX standard surface, which Karma picks up: clear refracting
  glass where `*_glass_dirt` is 0, and the dirt's own colour and roughness where it is 1. To clean or dirty a pane,
  scale the dirt map before it reaches `transmission` (it goes through a subtract node, `mx_clear`).
- **Lamps.** The six lamps (two tail, two pod, two upright strips in the engine bay) are one mesh, `lights`, with
  one emissive material fed by `textures/lights.png`:
  rows of separate LEDs, so they are dots close up and a bar or a point of light from far away. The texture's
  `scale` input is the brightness (180: the atlas is stored at one sixth so its hot LEDs fit in 8 bits); raise it
  for night shots, or put real lights on the positions listed under `lamps` in `spinner_info.json`. The lenses in
  front of them are in `body_glass`.
- **Lens flare.** `flare_houdini.py` builds the streak and glow the lamps throw in the film frames, as a Copernicus
  slap comp block (`lamp_flare/OUT`). It works on the picture, not on the lamps' positions: whatever is brighter
  than a threshold is smeared sideways into a thin tapered streak (blue-white from a white point, red from a red
  one) and blurred into a round glow, so any bright light in a scene flares the same way. In the Solaris viewport
  pick the block from the slap comp button; for renders turn on Slap Comp on the USD Render ROP, Source "COP
  Network", and render to EXR (husk clips a PNG to 0..1 before the slap comp, and then nothing flares).
  `houdini_render.py --flare` does both steps. The numbers at the top of the file are per shot, like exposure: a
  lamp 50 m away covers a pixel or two and wants `threshold=2 streak=1.5`.
- **Screens.** The cabin displays are one mesh, `screens`, textured from `textures/screens.png` (scale 3.5), so
  they stay sharp and can be swapped or animated. It carries the monitor panes, the tablet, the switch bank, the
  twelve key legends of the side panel, its two readouts and the three radio windows. The smears, prints and dust
  on the display faces are baked to `screens_basecolor.png` and `screens_roughness.png` on the same layout. The red
  buttons on the stick grips, the lit toggle tips and the gauge needles are in the `*_emission` maps of their own
  groups.
- **Moving parts.** Each is its own transform with its pivot at the hinge or axle: scissor doors 0 to 78 degrees,
  three rollers free about their axles, the two control sticks 18 degrees forward to 8 back about the pin of their
  bracket at the dash, pedals 0 to 20 about the cross shaft (`spinner_info.json`).

Three things were wrong until the export was opened in Houdini, and are fixed in `assemble.py`: the file was Z up,
so the car came in tipped onto its tail; the glass was an opaque grey sheet in Karma (a preview surface has no
transmission), so the cabin was black; and Blender's exporter drops emission strength, so screens and lamps were
dim. Karma writes `.rat` copies of the textures beside them on first render; those are caches and can be deleted.

**Opening a door.** Each door prim (`/spinner/spinner/door_L`, `door_R`) has `xformOp:rotateXYZ` at rest equal to
(0, 15, 0) or (0, -15, 0). The Y value is the lean of the hinge, which makes the open door stand outwards as in
`ref_8`. Leave it, and add to X (0 closed, 78 open). The door's glass is its child and follows. `houdini_render.py
--open 1` does exactly this in a Python LOP.

**What Houdini is for here.** The car's own wear is in the maps. Houdini is where it meets a scene: layering
shot-specific dirt, dust or rain wetness over the maps in the material; damaged or variant copies; flying it along
paths with the door and roller pivots; thruster dust, spray and fog; the city around it; lighting and the render.

## What differs from the references

Comparisons are in `renders/final/cmp_ref*.jpg` (reference above, model below). Looked at side by side:

- **Scale is assumed.** 5.3 m long is my figure; nothing in the references gives a dimension.
- **Cleaner than the real one.** The photographs show hand-painted staining, heavy brown dirt and distinct square
  patch plates. The shader has the same ingredients but spreads them more evenly, and the patch plates are faint.
- **Doors.** They are scissor doors, hinged at the foot of the A pillar and swinging up and forward, as `ref_6` and
  `ref_8` show (an earlier build had them as gullwings off the roof, which was wrong). The exact hinge point and its
  15 degree lean are inferred from those two photographs. To let the door lift, its roof edge stops 5 cm short of
  the header and the A pillar stands 8 cm inboard of the door edge; the maquette's joints are tighter than that.
  Door frames are also heavier than the maquette's.
- **Rear hull facets are close, not exact.** Five stations of straight facets; the real quarter panel has a softer
  crown and a sharper chevron step. The tail bay has fewer parts inside it.
- **Roof scanner follows the maquette** (a boxed body in a tube cage). `ref_6` shows a longer round tube there.
- **Pods.** The outer side follows the maquette. The width (0.32 m, it was 0.62) and the front follow the
  full-size prop in `ref_13`: an upright face, a collar round the nose, and the lens recessed in a raised surround
  with a sloping hood panel above it (`renders/final/cmp_ref13.jpg`). The prop's pods look slimmer still, about a
  third as wide as they are tall where these are just under half; they cannot be made taller without changing how
  the car sits. The prop's surround is one casting with the face, mine is a separate steel frame, and the small
  black foot under each prop nose is not built. The pockets are simplified. The engine bay was widened to fill the
  space the pods gave up, so its drum has more fins and its side units stand further apart than on the maquette.
- **Cabin.** Redone on 2026-11-27 from `ref_7` and `ref_15` (`renders/final/cmp_ref7.jpg`; before and after in
  `renders/before/` and `renders/houdini/`). What follows the photographs: the hooded monitor with its two-window
  bezel and the bar of thumbwheels under it; the two control sticks (twin struts, frame, spring, twin ringed grips
  with a red button) hanging from the dash; the cast lattice pedals with rollers; the panel beside the seats (lever,
  keys, readouts, switches, knob, red button); the seats with pleats across the cushion rolling over its edges and
  the five-sided headrest plate; the lit switch bank; the tablet; radio units and a coiled lead overhead; embossed
  leather on the console flanks and doors. What is designed, because no reference shows it: every switch, knob and
  key close up, the door release, door pull and latch release, the pod grab handle, the passenger grab bar, the
  glove door and its latch, the dash switch panel, the gauges, the faces of the radios, the microphone, the recline
  lever, belt buckle and seat rails, the throttle quadrant, the bulkhead. All of that is in `fittings.py` and follows
  the generated sheets `sheet_05` to `sheet_08`.
- **Cabin, still not right.** The prop's sticks are denser than mine: more linkage, wiring in colours, a finned
  cylinder at the head of the right one, and its two sticks differ where mine are the same part twice. The prop's
  monitor is larger with a deeper, round-shouldered hood. The prop's overhead units sit at the header over the
  windshield in a stepped housing; mine are under the roof spine. The embossed trim on the prop is a pattern of
  nested rounded channels; mine is upright ribs. The seats in `ref_15` are cream and in `ref_7` oxblood; mine are
  oxblood. The dash, bulkhead, tablet body, vent grilles and floor are still the plain shapes of the first cabin.
  The pedals lean forward 20 degrees, which is my choice. Legends and placards are blank bars, not lettering.
- **Cabin dirt, limits.** AnyWreck's masks are a centimetre coarse and smooth: they say which regions are dirty, not
  which screw. The fine placement (round a key, in a pleat) comes from the shader's own hollow and edge masks, so
  dirt does not yet build up against individual fittings the way it does on the prop, where every key and pedal
  bar has its own black rim. There is no loose debris on the floor (the prop has gravel in `ref_15`) and no torn or
  cracked leather: AnyWreck does not tear, and the shape was left alone on purpose. The displays' faces and the
  glass keep the dirt they had; AnyWreck's masks are not applied to them. Three things in AnyWreck had to be worked
  round, none changed in its repo: its edge splitter blows up on large flat panels (the meshes are split in
  `wear_cabin.py` first and passed with `--detail 0`), its shell-builder fills a sealed cabin solid (the doors are
  aged in a second run), and its masks live on vertices (they are resampled into the grid so the export keeps its
  triangles and UVs).
- **Later references.** Seven more pictures were pasted into the chat on 2026-11-27 and saved from it as `ref_9`
  to `ref_15`: film frames (`ref_9` from the front, `ref_10` and `ref_11` from the rear, `ref_12` far off), the
  full-size prop from the front (`ref_13`) and the rear (`ref_14`), and a wide view of the cabin (`ref_15`). The
  lamps and the pod fronts were rebuilt from them. They also show things the model does not have: a toothed wheel
  beside the right pod, a different set of roof equipment, cream seats.
- **Belly** is not in any reference and is plain.
- **Markings and displays are mine.** The stencils ("07", "NO STEP", "LIFT HERE", "CAUTION HOT VENT") and everything
  on the screens were drawn for this model, not copied from the references. Edit `tex_screens.py`, or the decal list
  in `materials.py`, to change or remove them.
- **Normal maps carry fine relief only** (paint texture, plate joints, chips, dents, leather grain). Every part down
  to the tooth strip and the louvres is real geometry; there is no high-poly bake.
- **Houdini.** Checked there with `houdini_check.py` (20 meshes, 469,251 triangles, 20 materials, 79 texture files
  all found, pivots exact, no problems) and rendered with Karma. The FBX and GLB were only re-imported into Blender
  (`export/verify.json`); they do not carry the MaterialX glass, the FBX links 76 of the 79 maps and the GLB 64.
- **Clash test.** `check_clash.py` sweeps the doors, sticks and pedals through their ranges in 16 steps against
  every other mesh and reports CLEAR, with no contact at rest either (an earlier overhead housing was wider than
  the roof spine and sat in the door liners; the test showed it as contact at rest). The sticks stop 8 degrees back
  because beyond that the grips reach the front of the seat. It ignores contact within 10 cm of a pivot (the knuckle on its pin), and it
  does not test the two doors, or a door and a lever, moving at the same time.
- **Inside test.** `check_inside.py` reports INSIDE for all eight cabin meshes: no cabin part cuts or lies beyond any pane. An earlier build
  had the tablet 18 cm and the monitor hood a few cm through the windshield.
- **Lamps.** Tail: two rows of 26 red LEDs behind a lens in the hooded recess (`ref_14`). Pods: three blocks of
  8 by 5 amber LEDs, one above the other, behind a lens (`ref_13`), all lit as in the film frame `ref_9`. Engine
  bay: an upright strip of 14 amber LEDs in each side unit. In `ref_9` the car shows four upright amber bars from
  the front, two wide and two thin between them; I have read the wide ones as the pod lenses and the thin ones as
  lamps in the bay, and that reading and the amber colour rest on that one blurred frame. Each lamp has a level in
  `tex_lights.py` (`LEVEL["bay"] = 0` switches the strips off). The strips were reviewed on 2026-11-27 and kept. There are no reflectors.
- **Hot LEDs and the flare.** In `ref_9` the long thin streaks do not come from the amber bars but from a white-hot
  point on top of each one. The model has no separate white lamps there, so the top row of LEDs in each pod lamp
  and the top LED of each bay strip burn white, six times an ordinary LED (`LEVEL["hot"] = 0` in `tex_lights.py`
  gives plain amber back). The tail LEDs are four times an ordinary one, so they streak red as in `ref_10` and
  `ref_12`. The flare itself is a comp effect (`flare_houdini.py`), checked in Karma at dusk against those frames
  (`renders/final/cmp_ref9_flare.jpg`, `cmp_ref10_flare.jpg`). Its streak is level and straight; the film's lens
  also gives each hot point a small soft star and a faint veil over the whole frame, and the frames have haze for
  the light to hang in, none of which is in the block. The Blender stills from the farm have no flare.

## Hard-surface practice, looked up and applied

The owner asked for a research pass on what makes hard-surface vehicle and sci-fi models read as well built. A
subagent searched and read the sources below; rules it could only find in a search excerpt, or knew without a
source, are marked. What was changed in the model because of each:

| Rule | Source | In the model |
|---|---|---|
| No zero-radius edges, but not one bevel everywhere: large radii only where the real part is rounded, small ones elsewhere; oversized bevels are the first listed mistake | [outpost-vfx](https://outpost-vfx.com/en/news/10-pro-tips-and-tricks-for-hard-surface-modelling), [3dskillup](https://3dskillup.art/mastering-bevels-in-blender/) | Three classes: 20 mm, three segments, on the hull facets and 40 mm on the pod shells (soft on the maquette); 8 mm on the windshield frame, header and pillars; 3 to 4 mm on panels and small parts. Face-weighted normals on everything |
| Panel edges are hemmed sheet, about 1 mm radius, and a bigger edge radius makes the gap look wider | [hem patent US7241073](https://patents.google.com/patent/US7241073) | Door and panel edges kept at 4 mm, not enlarged with the rest |
| Gaps of roughly 3 to 5 mm, and uniform (search excerpt only for the width) | [assemblymag](https://www.assemblymag.com/articles/97199-gap-and-flush-inspection-brings-door-and-fender-perfection) | Every door and panel joint is 4 mm, cut from the surface |
| Big, medium and small shapes; about 70% of the area at rest, detail in clusters, not spread evenly | [design primer](https://mayabeginner.readthedocs.io/en/latest/Design/L3_DesignPrinicplesPrimer.html), [ILM greebles](https://www.denofgeek.com/movies/greebles-how-tiny-details-make-a-huge-star-wars-universe/) | Detail is concentrated in the engine bay, roof equipment, tail bay and cabin; the hull facets and door skins stay bare apart from joints |
| Detail must imply function: connected pipes, fasteners where panels meet, hinges sized to the part, moving parts that fit and are tested | [ILM greebles](https://www.denofgeek.com/movies/greebles-how-tiny-details-make-a-huge-star-wars-universe/), [80.lv](https://80.lv/articles/hard-surface-modeling-tips-and-tricks), [80.lv industrial design](https://80.lv/articles/secrets-of-industrial-design-in-games) | Screws round the pod plates, cowl and tail bay frame; an exposed door hinge (base, cheeks, pin, knuckle, arm) with latch tongues and receivers; the clash test |
| Windshield is 2.1 + 0.8 + 2.1 mm laminate; side glass about 3 mm (side glass from a search excerpt) | [ceramics.org](https://bulletin.ceramics.org/article/lighter-tougher-and-optically-advantaged-how-an-innovative-combination-of-materials-can-enable-better-car-windows-today/) | Screen 5.5 mm, door panes 4 mm, each in a rubber gasket that laps over its edge |
| Black ceramic frit band round the glass edge (its width is the agent's own figure, no source) | [glassonweb](https://www.glassonweb.com/article/automotive-glass-glass-preparation-luc-moeyersons), [Wikipedia](https://en.wikipedia.org/wiki/Windshield) | A 35 to 45 mm black band behind every pane. It is a solid band, without the dot fade |
| Dirt never spreads evenly; dust gathers at the ends of the wiper sweep; wiper marks are arcs about the pivot and smear rather than clean | [80.lv Land Cruiser](https://80.lv/articles/process-of-making-realistic-3d-toyota-land-cruiser-fj60-in-unreal-engine-5), [finescale forum](https://forum.finescale.com/t/help-weathering-glass-ideas/221933) | Two wiper arms on the screen; the glass shader leaves two swept arcs with fine concentric smears and a line of dirt at the end of each stroke |
| Inside glass carries an oily haze; outside carries road film, spots, and dirt along the seals | [invisibleglass](https://invisibleglass.com/blogs/news/interior-vs-exterior-car-glass-cleaning-why-technique-matters-for-each) | The glass shader treats the two faces differently: film, wipe smears and fingerprint patches inside; dust, water spots and run marks outside, thickest at the frame |
| Every mark needs a cause; keep paint visible between damage; too much wear makes all materials look alike | [3dskillup weathering](https://3dskillup.art/weathering-in-blender-lazy-realism-fx/) | Cabin dirt is tracked in from the floor and fades by knee height, dust lies on upward faces and in the pleats, worn-bright patches sit above. Paint chips stay on edges |

Not applied: lamp reflectors, a dot-fade frit, tyre lettering, seat stitching (the headrest has raised seams, the cushion has none).

## Cost

Six runs on the cloud Blender farm (RTX 5090 workers): four full passes of bakes and stills (about $1.52, $1.52,
$1.71 and $1.88 by the client's estimate), one interior re-bake at about $0.10, and one pass for the rebuilt pods
(six bakes and three sets of stills) at about $0.93. Each full pass took four to five minutes of wall time. Clay
and test renders ran on the local GPU; the Karma checks ran in the local Houdini.

The fittings and cabin pass on 2026-11-27 added three farm runs: three sets of cabin stills to judge the materials
(about $0.56), one full pass of twenty bakes and seven sets of stills (about $2.58), five minutes each, and a
rebake of the three glass sets after the Karma check (about $0.27): about $3.41 in all. The stills in
`renders/final/` are from the full pass, so their glass is from before that last change; the export and the Karma
stills have it. The cabin dirt pass the same evening added four more runs: two looks at two sets of cabin stills
while the dirt was tuned (about $0.39 each), and twice a run of nine bakes (cabin shell, seats, fittings, sticks,
pedals, doors) and four sets of stills (about $1.53 and $1.41; the first came out too polite in Karma and the dirt
was pushed harder): about $3.72, so about $7.13 for the day's two cabin passes. AnyWreck
itself runs on the CPU and costs nothing. The fittings pass's
design sheets were ten images from `openai/gpt-image-2.6/sunburst/edit` on fal at high quality (three more
requests, for the two stick sheets, were refused by the content checker and went through reworded); fal does not report the charge to the client and it
was not measured.

The model is 469,251 triangles in 20 meshes (it was 262,991 in 18 before the fittings pass), built and checked by
about 3,400 lines of Python, with 79 texture maps (4096 for the body, the cabin shell and the cabin fittings, 2048
for seats, sticks, doors, pods and the display dirt, 1024 for the small parts). `export/` is 457 MB.
