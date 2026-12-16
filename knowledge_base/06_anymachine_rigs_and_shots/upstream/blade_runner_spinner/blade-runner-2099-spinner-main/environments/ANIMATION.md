# The shots in motion

How each shot moves, how the street shot's lift jets, steam and loose litter are simulated in Houdini, how that
gets into the picture, and how it is rendered on the cloud Blender farm. The sets themselves are in
[`NOTES.md`](NOTES.md). The stills are unchanged by any of this: nothing here runs unless `render_set.py` is given
`--frames`.

The repository holds the scripts and these notes. Renders, frames, videos, volume files, farm specs and logs are
not in it; the clip and frame names below are the names the scripts give them locally. Houdini scene files
(`.hiplc`) are not in it either: `liftoff/build_liftoff.py ... nosim` writes one.

The film frames show the spinner parked and flying, never lifting off, and show no jets. The lift-off, its timing,
heights and speeds, the openings under the car and the look of the jets are design choices of this project, not a
match to a reference.

## Files

| File | What |
|---|---|
| `anim.py` | each shot's motion (car, camera, focus, the street cars' lamps), baked one key per frame |
| `render_set.py --frames a:b[:step]` | renders frames: picture, lamps-only picture, flare and grain per frame, motion blur on (`all` is the whole shot) |
| `render_set.py --clay --solid --frames all` | a solid-view playblast of a move (Blender's Workbench engine, about a second a frame at half size): look at this, and at the path, before simulating or rendering |
| `fx.py` | puts the Houdini volumes and the litter into the street shot and makes the heat shimmer |
| `flare.py` | lens flare and grain, per frame (`NOTES.md`) |
| `liftoff/build_liftoff.py` | the simulation, run with Houdini's `hython`; writes `liftoff/vdb/<name>/liftoff.####.vdb`, the litter's `debris.####.bin` and `debris.json`, and `liftoff/liftoff_<name>.hiplc` |
| `liftoff/lean.py` | resamples a simulation's volume files so they are small enough to send to the farm |
| `liftoff/look_vdb.py` | a look at the volume files without rendering (sizes, peaks, side and top views) |
| `liftoff/motion.json` | where each street car is at every frame and how hard its jets blow, written by `render_set.py -- street --dump-motion` |
| `anim/farm_anim.sh` | sends a shot to the farm, the frames split over many workers; its spec, logs and spend log stay in `anim/` |
| `anim/clip.sh` | frames to an mp4 |
| `anim/opener.sh` | a 3.5 s opener that wipes from the solid view to the finished frames |

## How to render

```
# towers and field
bash anim/farm_anim.sh preview towers            # 144 frames, 1280 x 720, 64 samples, wide view
bash anim/farm_anim.sh preview field
bash anim/clip.sh towers preview                 # anim/towers_preview_wide.mp4
bash anim/farm_anim.sh final towers              # both views, full size, 384 samples, EXRs kept

# street: look at the move first, then the car's motion, the simulation, and the shot with the effects
blender -b street.blend --python render_set.py -- street wide --clay --solid --frames all --scale 50 --out anim/frames/street_grey
blender -b street.blend --python render_set.py -- street --dump-motion liftoff/motion.json
hython liftoff/build_liftoff.py name=smoke                              # 0.06 m voxels, frames 52 to 432
(cd liftoff && hython lean.py vdb/smoke vdb/smoke_lean 52 432)          # small enough for the farm
bash anim/farm_anim.sh preview street -- --fx smoke_lean --looks tiers
bash anim/clip.sh street preview wide tiers                             # anim/street_tiers_preview_wide.mp4
bash anim/farm_anim.sh final street -- --views wide --fx smoke_lean --looks tiers
bash anim/clip.sh street final wide tiers                               # anim/street_tiers_final_wide.mp4
```

If `anim.py`'s street motion changes, `motion.json` and the simulation must be made again, in that order.

`farm_anim.sh <preview|final|test> <set> [workers] [-- extra arguments]` writes a spec of headless Blender jobs and
hands it to the cloud Blender farm through `farm_run.sh` at the repository root. The farm client is not in this
repository; `local.example.sh` at the root says how to point `farm_run.sh` at one. The frames are split evenly over
the workers (100 unless a number is given).

| Mode | What | Into |
|---|---|---|
| `preview` | the wide view at 1280 x 720, 64 samples, PNG frames only | `anim/frames/<set>_preview/` |
| `final` | wide and tall at full size, 384 samples, PNG frames and each frame's EXRs (picture, lamps, depth) | `anim/frames/<set>_final/` |
| `test` | like `preview` for a few frames: `--frames a:b:step` after the `--` | `anim/frames/<set>_test/` |

After the `--`: `--views wide` renders that view alone; `--fx <name>` sends `liftoff/vdb/<name>` along as a second
bundle entry beside the spinner (street only); `--looks a,b` renders once per look of the effect and tags the files
with the look's name; `--jet-views shot,side,below` renders once per camera (below); `--frames a:b` renders part of
the shot, which is how a failed job's frames are rendered again. Without `--looks` or `--fx-look`, `fx.py` uses the
old look `jets`: the current one has to be named (`tiers`).

The spinner bundle is the one `farm.sh` packs (`farm_bundle/`). Run `farm.sh` once after the spinner is rebuilt,
or the shot renders with the spinner of the last pack.

## The rule for every shot

The finished still is one frame of the shot: at that frame the car and the camera stand exactly where the still has
them, and every sway is zero. Towers and field: frame 73 of 144. Street: frame 49 of 432 (two seconds in, lamps on,
both cars still on the road).

## Towers and field: a chase

24 fps, 6 seconds. The camera flies behind the car along the car's heading and the car draws away slowly.

| Shot | Camera | Car | Car's distance, first to last frame |
|---|---|---|---|
| Towers | 12 m/s | 14.5 m/s | 68.5 m to 83.5 m |
| Field | 22 m/s | 24.5 m/s | 30 m to 45 m |

The car sways a few tenths of a metre and rolls a degree and a half, slowly; the camera only travels (no shake).
The focus follows the car. Nothing in the frames gives a speed; these are chosen slow for a flying car, so that it
drifts into the scene.

## Street: start-up, lift-off and fly-past

24 fps, 18 seconds (432 frames). Constants are at the top of `anim.py` (`T_*` in seconds, `H_*` in metres).

| Time | Near car | Far car (1 s behind in everything but its lamps) |
|---|---|---|
| 0 s | dark | dark |
| 0.5 to 1.65 s | lamps come on with a flash and a dip: the middle pair, then (from 1.0 s) the outer pair and the LED panels | the same, 0.3 s later |
| 2.0 s | the still (frame 49): both cars lit, on the road | |
| 2.3 to 3.8 s | lift jets come up to full | from 3.3 s |
| 3.8 to 4.8 s | jets at full, the car still on the road, trembling by a few millimetres | |
| 4.8 to 8.4 s | rises straight up to 4.5 m, keeping the heading it stood at | from 5.8 s |
| 8.4 to 9.5 s | hangs there | 9.4 to 10.5 s |
| 9.5 to 13.3 s | climbs to 9.5 m; from 9.7 s it puts its nose down 5 degrees and flies, 3 m/s2 up to 10 m/s, along its own heading (15 degrees right of the street), coming round to the line of the street over its first 18 m | from 10.5 s |
| 13.8 s | passes the camera, 2.4 m to its right and about 7.5 m above it | 16.1 s, on the same line |

Why it is timed this way:
- The jets blow for 2.5 s before the car leaves the road. That is the anticipation, and it gives the gas and the
  steam time to spread.
- A car keeps the heading it stands at while it lifts and hangs; it does not turn to face the camera. It leaves
  along that heading, which carries it to the right, and comes round to the street's line because the right-hand
  wall is 8 m away.
- It hangs at 4.5 m and flies at about 9.5 m. A hover at 2.8 m and a flight at 5.8 m were too low.
- The far car does what the near one does, a second later. Its lamps come on only 0.3 s later, so that both cars
  are lit at the still.
- The shot runs on until both cars have left the frame.

**The camera** stays where the still has it and is held in the hand. Its aim follows the near car (so that the car
keeps its place in the frame) through a spring that is a little under-damped (4.2 rad/s, 0.62 of critical): it
starts late, catches up and runs a touch past. On top of that the aim wanders by a fraction of a degree
(`CAM_WANDER`, 0.22) and the camera rolls a third of a degree or so; the wander is zero at the still. Before the
jets come on the hand is nearly still (0.12 of the wander and roll); both come up to full over the jets' 1.5 s
ramp, and with them a rumble: 0.035 degrees of fast tremble (8 to 11 Hz) with both cars' jets at full where the
cars stand, more as a car comes near (at most 2.5 times), less as it flies on. Six metres before a car reaches it
the camera lets that car go (13.25 s) and the car leaves the frame, up and to the right. It then comes down to the
second car, lets that one go the same way (15.6 s), and comes back down to the street. It never tilts more than
72 degrees up. The focus stays on the car it is following and the lens closes as the car comes near (f/1 at 24.5 m
to f/8 at 3 m), so the far end of the street stays as soft as in the still and no softer.

**Clearances.** With each car taken as a box 2.5 by 5.5 by 1.95 m, the nearest any vertex of the set comes along
the whole flight is 1.45 m (a cable, above the far car at frame 331) and 2.16 m (a sign, near car).

The model has no wheels down and no moving lift parts, so nothing on the car itself moves. From below the camera
sees the belly, which is in no reference and is plain but for the four lift openings.

## The lift jets, the smoke and the litter

Everything in this section is `liftoff/build_liftoff.py`; the arguments named are its `key=value` arguments, and
their defaults are the values given here.

**Four openings.** `PADS` in `anim.py`, in the spinner's axes (front is -Y), 0.164 m above the road when the car
stands. The belly in `../spinner/build_spinner.py` (`lift_pad`, `lift_slats`) has the same four rectangles.

| Pair | Centres (across, along) | Size across by along |
|---|---|---|
| Front | (+/-0.62, -0.83) | 0.09 by 0.26 m: thin slots |
| Rear | (+/-0.50, +0.62) | 0.28 by 0.32 m: bigger and squarer |

They sit towards the sides, clear of the keel and the belly ribs and inside the belly's edge.

**What is simulated**, for both cars (sparse pyro, SOP solver):

| Part | How | Rests on |
|---|---|---|
| The jets | each opening blows hot gas straight down out of the car at 38 m/s (`speed`) times the jets' power; the speed is added whole every step, so the openings force the gas out. The source points are 1.1 point spacings in radius (`psize`); at 1.5 a 0.09 m slot comes out a quarter of a metre wide | 38 m/s is a number that behaves in the solver. A jet that really carried a two-tonne car on these openings (0.23 m2 together) would leave at about 270 m/s (thrust = air density x area x speed squared) |
| Flame | a field the gas loses within 0.07 s of leaving an opening (`flame`), so it marks only the gas that has just left: the visible jet, under a metre long | by eye |
| Heat | the gas cools at 0.75 a second (`cooling`); this field is what bends the light | by eye |
| Steam off the road under each opening | where an opening's axis meets the wet road, the road gives off steam over a patch 0.3 m in radius, wider as the car climbs: much density, little heat (`steam=3`). Less as the car climbs, none above 10 m (`steam_h`) | the road is wet in the frame |
| The wash | under each car the road gives off steam over a disc 1.4 m in radius, wider with height, none above 10 m, and the air there is pushed outwards along the road at 5 m/s (`wash`; `swirl` turns it round the car's axis) | the steam must roll out along the street whatever the visible jets do (below) |
| The cars' own exhaust | under each opening, from 0.9 to 1.5 m below it, the gas turns to steam (`exhaust=1.6` of density a second) and is blown on down at 7 m/s, for as long as the jets blow, at any height | steam should keep coming out of the cars at building height. It starts under the flame: at the opening it would wrap the jets in white |
| The smoke's life | it thins at 0.05 a second (`fade`); turbulence 0.7 (`turb`) works wherever there is smoke, not only where the gas is warm | by eye |
| The road | a closed floor: the gas turns and runs out along it | |
| The hulls | a box 2.1 by 5.2 by 1.2 m per car, moving with it, as a distance volume, so the gas goes round the car | the box stands in for the hull; it has no pods or belly shape |
| The litter | 1,400 loose bits lie on the road (`bits`): four in ten are paper scraps of 8 to 20 cm, the rest grit of 2 to 5 cm. A Solver SOP carries each by the gas's velocity at its place, with drag, weight, the road, the kerbs and the walls | added dressing: the frame's road has none that can be seen. What speed lifts a scrap and how it tumbles are by eye |

Not in the simulation: the walls and kerbs (for the gas), wind. `keel=1` adds slow, hotter gas with no flame
along the keel; it is off, and so is `swirl`.

**Solver settings that matter.**
- The sparse solver on the CPU (`solver=sparse opencl=0`). See "What went wrong" for the GPU.
- The velocity source's rank is vector, and it is not normalised. As a scalar source the gas rose like a fire.
- The hulls go in as a distance volume (`vdbfrompolygons`, named `collision`, collision type "SDF + Volume
  Velocity"). As polygons in the solver's second input they wiped out everything.
- The box the gas may fill is 8 m round the cars' whole paths and 14 m high (19.7 by 14 by 94.7 m for this move).
- 2 to 6 substeps, CFL 1.5.
- Before writing, what is too faint to show or to bend light is dropped (density under 0.006, heat under 0.03,
  flame under 0.01), the velocity is left out and the grids are saved as half floats.

**Run times and sizes** (on the one workstation all of this was made on):

| Run | Voxels | Frames | Time | Size |
|---|---|---|---|---|
| `smoke`: the current shot | 0.06 m | 52 to 432 | 98 minutes; 25 s a frame and more once the smoke has spread | 7.3 GB: 29 MB a frame in flight, 10 million smoke voxels |
| `smoke_lean`: the same after `lean.py` | smoke 0.11 m, heat 0.09 m, flame 0.06 m | | one minute | 1.7 GB, 6 MB a frame |
| `thin`: the same four openings without the wash and the exhaust | 0.06 m | 52 to 432 | 26 minutes | 427 MB |
| `base`: six equal pads, an earlier look | 0.08 m | 52 to 432 | 14 minutes | 613 MB |

Almost all of the time and size is the smoke.

## How the effects get into the picture

`render_set.py ... --fx <folder of liftoff.####.vdb> --fx-look tiers` (through `farm_anim.sh`: `--fx <name>
--looks tiers`).

1. **The volume.** `fx.setup` loads the files as a volume object (turned from Houdini's Y up to Blender's Z up).
   Its material scatters light by the `density` grid (steam) and glows by the `flame` grid. So the steam takes the
   scene's light and the car's shadow, the jets show in the wet road, and, because the lamps-only pass sees the
   glow, the jets bloom with the lamps.
2. **Colour tiers** (look `tiers` in `fx.py`). The flame grid is 1 where the gas leaves an opening and falls to 0
   as it ages and where it thins at the jet's edge, so a colour ramp over it gives tiers: blue for the freshest gas
   (above 0.93, a short core at the opening), purple for the body (0.5 to 0.8), orange at the tip and the outer
   fringe (under 0.3). The grid is raised to the power 1.3 so the jet tapers and has no hard end. Hot gas that is no
   longer flame glows orange (strength 3.4, where the heat is over 0.4): below the purple and where it gathers on
   the road. From the side the lower half of a jet is orange; from the shot's camera it shows much less, because
   the jets stand against the bright, warm end of the street, where orange light adds little.
3. **Steam strength** is 1.5 in this look. At 3.0 the near car was swallowed just after lift-off.
4. **The litter.** If the folder holds `debris.json`, `fx.litter` builds one mesh of small quads and puts every bit
   where its `debris.####.bin` has it at each frame. It shows the grit and one paper scrap in four, smaller and
   darker: with every scrap shown, pale, the road looked strewn with confetti.
5. **Heat shimmer** is made after the render, before the flare and the grade (`fx.distort`). Hot air bends light by
   the gradient, across the line of sight, of the heat summed along it. So for every frame the `temperature` grid is
   read with Blender's `openvdb` module and summed along each pixel's line of sight, but only in front of the
   nearest surface (a quick extra render gives that distance at every pixel, `fx.passes`, kept as `_z.exr`). The
   picture is then shifted by the gradient of that sum, soft-limited to 2.4 px at 1080 lines (`SHIMMER_PX`), plus a
   ripple where there is much heat: noise 5 px coarse (`RIPPLE_SIZE`) that rises 5 px a frame, 1.6 px in standard
   deviation (`RIPPLE_PX`). Both are multiplied by the look's shimmer factor, 1.6 in `tiers`. The log prints each
   frame's largest shift: about 12 px at the hover at 1080p. The amounts are by eye; the size of the gradient term
   agrees with a rough sum for air at several hundred degrees seen against a background 10 m behind it.
6. **Flare and grain** as in the stills, per frame: the flare from that frame's own lamps-only render, a new grain
   every frame.

Three more switches of `render_set.py`:

- `--recomp` renders nothing: the EXRs a `final` run kept (picture, lamps, depth) get the shimmer, flare and grain
  again, locally, two frames in under ten seconds. For changing the shimmer or the flare without another farm run.
  It keeps the EXRs it works from:
  ```
  blender -b street.blend --python render_set.py -- street wide --frames 1:432 --fx liftoff/vdb/smoke_lean --fx-look tiers --tag tiers --out anim/frames/street_final --recomp
  ```
- `--jet-view side|below` replaces the shot's camera with one that stays with the near car: level with its side,
  or 2.3 m under it and off to one side, looking up at the belly. For judging the jets only; the files get the
  view's name. `farm_anim.sh ... -- --jet-views shot,side,below` renders all three.
- `--solid-fx`, with `--clay --solid --fx <folder>`, shows the simulation's smoke in the solid view (it is hidden
  there otherwise); `--solid-smoke <n>` sets how thick it is drawn (8 by default). The jets do not show there: a
  volume sequence goes back to its first grid at every frame, so a second object set to the flame grid drew the
  smoke again.

## Sending heavy volumes to the farm

The current simulation is 29 MB a frame in flight, 7.3 GB in all, which is too much to upload as a bundle. Hardly
any of that smoke is thin (leaving out density under 0.03 removes a tenth), so cutting faint smoke does not help.
`liftoff/lean.py <in> <out> <first> <last> [smoke voxel] [heat voxel]` resamples the smoke to 0.11 m voxels and the
heat to 0.09 and leaves the flame alone: 29 MB a frame becomes 6, the whole run 1.7 GB, in a minute. It skips
frames already written, and copies the litter's `debris.json` and `debris.####.bin` files across as they are.

Checked: three in-flight frames (255, 275, 295) rendered from the lean files could not be told from the full ones
by eye at 1280 x 720, and three frames at final quality (145, 263, 381) show no blockiness at 1920 x 1080.

## The opener

`anim/opener.sh` builds a clip that goes before the shot and shows what is underneath it:
`anim/street_opener_wipe.mp4` and, with no text, `anim/street_opener_wipe_clean.mp4`. 84 frames, 3.5 s,
1920 x 1080, no sound: the shot's frames 160 to 243 (the rise into the hover) from the shot's own camera. Its
frames 0 to 19 are the solid view with the simulation's smoke, from 20 to 60 a white line wipes across from the
left and leaves the finished 1080p frames, 60 to 83 are those alone. The label "Blender + Houdini / the scene in
solid view, with the simulation" sits bottom right for the first two seconds. It is a separate clip because the
shot's own first two seconds have no simulation on screen.

It needs the finished frames in `anim/frames/street_final/`, the solid-view frames (a minute to make locally), and
a font file at `bts/font.ttf`:

```
blender -b street.blend --python render_set.py -- street wide --clay --solid --solid-fx --fx liftoff/vdb/smoke_lean --frames 160:243 --out anim/frames/street_opener_solid
bash anim/opener.sh
```

## What exists

Made locally under these names, in `anim/`. Previews are 1280 x 720 at 64 samples, wide view.

| Clip or picture | What |
|---|---|
| `street_tiers_final_wide.mp4` | **the street shot as it is now**, 1920 x 1080, 384 samples, 18 s, 132 MB: four short jets in blue, purple and orange, steam from the cars and off the road, the calm camera with the rumble. No sound in it. Frames and EXRs in `anim/frames/street_final/` (2.2 GB) |
| `street_smoke_preview_wide.mp4` | the preview of the same; frames in `anim/frames/street_preview/` |
| `street_opener_wipe.mp4`, `street_opener_wipe_clean.mp4`, `street_opener_sheet.jpg` | the opener, and six frames of it |
| `towers_preview_wide.mp4`, `field_preview_wide.mp4` | the towers and field flights, 6 s each |
| `street_smoke_test1.jpg`, `street_smoke_test2_half.jpg`, `street_smoke_test3_flight.jpg` | test frames of the smoke at steam strength 3.0 and 1.5, and in flight |
| `street_tiers_test_sheet.jpg`, `street_jets_before_after.jpg`, `street_tiers_orange_test.jpg` | test frames of the four jets in tiers (frames 180 and 215 from the `--jet-view` cameras), the hover before and after, and the orange |
| `street_grey_preview.mp4`, `street_grey_v5_camera.mp4`, `street_grey_sheet.jpg`, `street_grey_end_sheet.jpg`, `street_paths.svg` | solid-view playblasts of the move (the first is a 16 s cut, before the ending was added; the second is the first nine seconds with the calm camera), sheets of their frames, and a drawing of the paths |
| `street_tiers_preview_wide.mp4` | earlier: the thin four jets before the wash and the exhaust were added, with hardly any steam; frames in `anim/frames/street_preview_v6/` |
| `street_mix_final_wide.mp4`, `street_mix_preview_wide.mp4` | earlier: the same move with six slab jets in blue and orange (look `mix`) and the camera wandering from the first frame, at 1080p and as a preview; frames in `anim/frames/street_final_v4/` (2.3 GB) and `street_preview_v4/` |
| `street_jets_preview_wide.mp4`, `street_heat_test_wide.mp4`, `street_steam_test_wide.mp4` | earliest: one car rising only, 9 s, look `jets`; and frames 50 to 150 in the looks `heat` and `steam` |

Volume files, in `liftoff/vdb/`: `smoke` and `smoke_lean` (current), `thin`, `tiers`, `base` (earlier), and part
runs used for tests.

The towers and field have no final-quality sequence. The city shot is not animated.

## Cost

Farm spend for the animation, from `anim/farm_spend.log`: **about $106.48**. The figures are the farm client's
estimates (but for one run, noted below), not a bill. They leave out each worker's start-up, about 8 cents for a
cold worker.

| Run | Frames | Cost | Per frame |
|---|---|---|---|
| towers preview | 144 | $1.90 | 19 s |
| field preview | 144 | $1.54 | 15 s |
| street tests (two runs) | 15 | $0.32 | |
| street preview, one car, look `jets` | 216 | $3.30 | 22 s |
| street, looks `heat` and `steam`, frames 50 to 150 | 202 | $3.22 | 23 s |
| four tests of the look `mix` | 12 | $0.25 | |
| street preview, `mix`, both cars, 14.4 s | 346 | $6.10 | 25 s |
| street preview, `mix`, 18 s, 8 workers | 432 | about $7.6 | not known |
| three frames of that at final quality | 3 | $0.19 | 83 s |
| `mix` at 1080p, 384 samples, 100 workers | 432 | $24.06 | about 80 s with the scene's loading |
| two tests of the four jets (three cameras) | 12 | $0.31 | |
| two tests of the orange | 10 | $0.34 | |
| preview, thin four jets, 100 workers, and its four failed frames again | 432 | $10.33 | 26 s |
| four tests of the smoke | 18 | $0.52 | |
| preview with the smoke, 100 workers | 432 | $15.45 | 36 s |
| three frames of that at final quality | 3 | $0.25 | 100 s |
| the current shot at 1080p, 384 samples, 100 workers | 432 | $30.80 | about 100 s |

The $7.6 is an estimate from the run before it, not the client's: that run's cost line was lost (see "What went
wrong").

Wall time: 432 frames over 8 workers took half an hour; over 100 workers the 1080p runs came back in 9.7 and 11.3
minutes and the previews in 4.2 and 6.5. The smoke makes every frame slower to render ($15.45 against $10.24 for
the same preview without it).

The towers and field have not been run at final quality. From the stills (a 512-sample still with its lamps pass
takes 79 s a view), about $6 each for the wide view, $12 for both views.

## How it got here

What was tried, in order, and why each was changed.

The move:
1. One car rose 5.8 m in place and the camera tilted 4 degrees. It showed a lift and nothing after it; the shot
   needed the car to hang, climb and fly over the camera, the camera to follow it, and the second car to do the
   same.
2. The car turned to face the camera while rising to 1.8 m, then flew straight over it. The turn was dropped (a car
   lifts as it stands), the hover was raised, and the cars leave to the right of the camera, not over it.
3. Hover at 2.8 m, flight at 5.8 m, lift at 3.3 s, second car 1.7 s behind. The lift came too soon and too fast:
   now the jets blow for 2.5 s first and the rise takes 3.6 s; the heights became 4.5 and 9.5 m; the second car
   follows 1 s behind; the camera became handheld on a spring.
4. The same move with the camera wandering from the first frame. The wander before the jets read as shake with no
   cause: now the hand is nearly still until the jets come on, and the rumble comes with them.

The jets and the smoke:
1. Six equal pads (0.32 by 0.40 m, three each side) in three looks of one simulation: `heat` (shimmer and a trace
   of steam), `jets` (short blue-white jets as well), `steam` (four times the steam, dim orange flames).
2. The look `mix`: much more steam, deep blue jets at the pads, orange from slow hot gas along the keel, stronger
   shimmer, and the litter. Seen from below and from the front, each row of three jets was one flat slab about
   2.7 m long with a ragged end, and the orange a thin stripe between the rows.
3. Four openings (front 0.11 by 0.52 m, rear 0.36 by 0.40 m), the keel gas off, and the look `tiers` in blue,
   purple and red. From the side a front jet was as wide as a rear one, its opening being long along the car. The
   first test had too much red (over a third of a jet's length) and burnt-out cores seen from the front.
4. Thinner openings (the sizes above), and orange in place of the red, with more of it. The jets came out a third
   as long and the steam was nearly gone.
5. The wash and the cars' own exhaust, which make the steam independent of the jets. At full strength the steam
   swallowed the near car; it is shown at half.

## What went wrong, and why

- **The GPU solver was slower than the sparse CPU solver.** Timed on frames 52 to 190 at 0.1 m voxels: 195 s on the
  GPU against 102 s on the CPU. The GPU mode solves the whole box; the sparse solver only where there is gas, and
  this box is mostly empty.
- **Sparse solving cannot be combined with OpenCL.** The solver reports it and fails.
- **A velocity source needs its rank set to vector.** As a scalar the jets rose like a fire.
- **Collision geometry goes in as a distance volume**, not as polygons in the solver's second input.
- **A thin opening weakens the jet, and the steam with it.** With the openings narrowed to 0.09 m the jets came out
  a third as long and no longer reached the road. The road had only given off steam in small patches under each
  opening, and it was the old jets' force that spread it, so the steam went too. Sources that do not depend on the
  jets' force (the wash, the exhaust, a slower fade, turbulence wherever there is smoke) brought it back.
- **A flame field that holds its value and then stops draws a slab with a ragged end.** Tapering it in the shader
  changes little. It has to fall with the gas's age in the simulation.
- **Jets side by side meet in sheets.** Three equal pads in a row read as one slab from below and from the front.
- **Fine shimmer noise draws a saw-tooth.** The ripple was 1.1 px of noise 2.2 px fine. At full size that drew a
  saw-tooth along every hard edge seen through the heat, worst as a car passes overhead, and at 5 px of rise a
  frame such fine noise does not rise, it flickers. At 1.6 px of noise 5 px coarse it wobbles the edges. This
  showed only at final size: render a few frames at final quality before a full run.
- **Volume files can be too heavy for the farm.** See `lean.py` above: resample, do not threshold.
- **Never edit a shell script while it runs.** `anim/farm_anim.sh` was edited during a run; bash went on reading
  the changed file and the run's cost line was lost. The frames all came back.
- **Fan a sequence out wide.** Eight workers took half an hour for what 100 do in ten minutes; the extra start-up
  cost is small beside the render.
- **A farm job can fail part-way.** One job of four frames failed after writing two of its EXRs; its range was
  rendered again by itself (`--frames 143:146`, $0.09).
- **Repack the spinner before a final.** A preview had rendered with the spinner of an older pack.
- **Flames start far too strong.** The first render had them ten times too bright: a white blaze under the car.
  Blue at 3.5 burnt out to white, and orange at 4.0 to pink-white between the jets.

## Checked, known limits, not tested

**Checked.**
- Solid-view playblasts of the move before anything was simulated or sent to the farm, and the cars' clearance
  from the set.
- Grey frames of all three shots before rendering; first, middle and last frames of every clip by eye.
- The brightness of every frame of the towers, field and first street clips: the largest step from one frame to
  the next is 0.07 of 255 in the towers, 0.04 in the field, and in the street 0.9 where the lamps flash on;
  nothing at the joins between the farm's chunks.
- The simulation's fields at six frames (`look_vdb.py`).
- The current shot at 1080p: three frames at final quality before the run, then all 432 frames present, twelve of
  them by eye, and every frame's brightness. The large steps are runs of several frames in the two fly-pasts and
  the camera's return; none falls at a join between chunks by itself. No job failed.
- What those frames show: steam spreads over the road before the lift, the cars rise out of it trailing steam, the
  second car passes the camera inside its own plume, by 12 s the steam under the flying cars is faint, and the
  street is left under a thin haze at the end. All 1,400 loose bits get blown about.

**Known limits.**
- Seen from straight ahead the thin front jets stand in front of the rear ones and the four read as two.
- From the shot's camera the orange in the jets shows little.
- The volumes and the litter have no motion blur (the litter's mesh is rebuilt at every frame).
- The shimmer shifts the picture wherever heat lies in the line of sight, the car's own lower edge included; when
  the car is high its belly line wobbles more than seems right.
- The water on the road does not move: no ripples, no spray. Only the steam shows the jets reaching it.
- The walls and the kerbs do not turn the gas; each hull is a box.
- In the field the red streak through the tail lamps changes length from frame to frame: the flare takes it from
  what is over a threshold, and the lamps' cores sit near it.
- The clips have no sound.

**Not tested.**
- The checks above are of frames. None of them is a check of a clip playing; shimmer, sway, rumble and the timing
  of the lift can only be judged in motion.
- Previews are 64 samples with the denoiser: fine flicker in haze, in the panels' glints and in the steam cannot
  be told from preview noise until a stretch is rendered at final samples. Only the street has been.
- The towers and field at final quality, and the upright view of any shot in motion.
- The lean volumes against the full ones at 1080p, beyond the three frames named above.
- The solver's GPU mode at the current settings: it was timed once, at 0.1 m voxels with the six pads.
