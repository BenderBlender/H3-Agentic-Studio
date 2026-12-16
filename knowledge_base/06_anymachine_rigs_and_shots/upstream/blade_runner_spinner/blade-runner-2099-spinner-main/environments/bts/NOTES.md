# Making-of videos of the environment shots

Scripts that build behind-the-scenes cuts of the shots in `environments/`: how the street, the towers and the panel
field are built by script, how a frame becomes the finished picture, and how the animated street shot (two cars
starting up, lifting off and flying past the camera) was made.

The cuts share one look: a black studio, a glossy blue-grey floor pool that mirrors the piece and fades to black,
things assembling part by part in the order the build scripts make them, and each studio shot opening tight on a
1.75 m human figure and pulling back, so the size of the piece can be felt.

Videos, frames, stills, sound and frozen copies are not in the repository; the scripts here make them again.
Everything is written inside `environments/bts/`.

| Cut | Length | Built by |
|---|---|---|
| `environments_bts.mp4` (+ `_clean`): the long cut of three sets | 135.0 s, silent | `build.sh` |
| `environments_bts_4shots.mp4` (+ `_clean`): the same with the unfinished city set | 160.0 s, silent | `build_4shots.sh` |
| `environments_bts_short.mp4`, `bts_street_short.mp4`, `bts_towers_short.mp4`, `bts_field_short.mp4` (+ `_clean`, + `_720p_small`) | 48.0 s; 16.0 s each | `build_short.sh` |
| `liftoff_bts.mp4` (+ `_clean`): the animated street shot | 80.46 s, with sound | `liftoff_build.sh` |

All are 1920 x 1080 at 24 fps. `_clean` is the same cut without captions (`TE=0`).

## Files

| File | What |
|---|---|
| `studio.py` | builds one animated studio scene per shot of the long cut (`studio/<shot>.blend`): a set taken apart into its build order, the figure, the floor pool, one planned camera move |
| `render_frames.py` | renders frames of a studio `.blend` (Cycles, or Workbench for a quick grey check) |
| `framecheck.py` | prints where the piece falls in the frame at three frames of a studio `.blend` |
| `shot_stage.py` | a copy of `../render_set.py` (as it was when the stills were made) with switches that leave single steps of a shot out: no haze, no mist, no depth of field, grey with the car arriving, own materials under a plain light |
| `farm.sh` | sends the long and short cuts' renders to the cloud Blender farm |
| `check.sh`, `sheet.sh` | a grey Workbench contact sheet of a studio shot; a contact sheet of any folder of PNGs |
| `build.sh`, `build_4shots.sh`, `build_short.sh` | the edits (ffmpeg): one mp4 per segment, then a join |
| `liftoff_stage.py` | the lift-off cut's studio views: runs `../render_set.py --norender` to set the shot up as the shot itself does, takes the street's walls away and renders the cars, their paths, the simulation's layers |
| `liftoff_pic.py` | the six steps of the lift-off shot's picture through the shot's own camera |
| `liftoff_farm.sh`, `liftoff_farm_pic.sh` | send those to the farm |
| `liftoff_build.sh` | the lift-off cut's edit, with sound |

The farm client is not in this repository: the farm scripts start it through `../../farm_run.sh` (see
`../../local.example.sh`). `FARM_DRY=1` in front of a farm script lists the jobs and sends nothing. A farm job is
one headless Blender command line, so the specs the scripts write (`farm/spec_*.json`, `liftoff/farm/spec_*.json`)
can also be run by hand.

## What has to be in place first (none of it is in the repository)

| Needed | By | Made by |
|---|---|---|
| `bts/src/`: frozen copies of `../envkit.py`, `../modules.py`, `../megastructures.py`, `../flare.py`, `../recomp.py`, `../build_*.py`, the four set `.blend` files and their `*_info.json`, and `../../spinner/spinner_info.json` | `studio.py`, `shot_stage.py`, `farm.sh` | copying those files; the set `.blend` files come from `../build_<set>.py` |
| `bts/src/worker.glb`: a human figure as glTF, any size (it is scaled to 1.75 m and stood on its feet) | `studio.py`, `liftoff_stage.py`, `liftoff_farm.sh` | not provided: the cuts used a generated figure from another project. Any figure will do |
| `bts/farm_bundle/spinner_baked.blend`: the car, packed with its textures | `studio.py` (the `car` shot), `farm.sh` | `../farm.sh` packs `../farm_bundle/spinner_baked.blend`; copy it |
| `bts/finals/`: `<set>_wide.png`, `_noflare.png`, `_nograin.png`, `_lamps.exr` | `build.sh`, `build_short.sh` | `../farm.sh final`; copy from `../renders/final/` (or set `FINALS=../renders/final`) |
| `../farm_bundle/spinner_baked.blend`, `../liftoff/vdb/smoke_lean/`, `../anim/frames/street_final/`, `../anim/street_tiers_final_wide.mp4` | the lift-off scripts | the shot's own pipeline, see `../ANIMATION.md` |
| `../sound/layers_v5/*.wav`, `../sound/street_liftoff_mix_v5.wav` | `liftoff_build.sh` | `../sound/` |
| `bts/liftoff/src/` | the lift-off farm scripts | `liftoff_farm.sh` copies the shot's scripts there itself (`SNAP=0` keeps the copies it has) |

The footage of the long and short cuts was made from frozen copies because the shot scripts were still changing
(they were being extended for the animated shots). To make it from the sets as they are now: copy the files into
`src/` again, copy a freshly packed car into `farm_bundle/`, rebuild the studio files and render again.
`shot_stage.py` would have to be derived again from the current `render_set.py` (its changes are marked
"making-of").

## The long cut

| Segment | Seconds | What |
|---|---|---|
| A | 7.2 | the finished street frame wiped to the same view in grey |
| K1 | 11.0 | the kit: a piece of street front put together from `modules.py`, every module arriving part by part |
| K2 | 11.5 | the kit at tower size: one tower of the towers set (206 m, 3,020 parts, every kind of section in `megastructures.py`), its lamps coming on as the steel reaches them |
| CAR | 7.5 | the car set down group by group beside the figure |
| S | 14.0 | the street going together: road, sidewalks, the left side building by building, the right side, the far end, cables, dressing |
| S2 | 18.0 | the street shot step by step: grey with the two cars arriving, light, haze, depth of field, the lamps-only render, the flare taken from it, grain |
| T | 12.0 | the towers set in the order of `build_towers.py` |
| T2 | 13.2 | the towers shot: grey with the car arriving, light, haze, mist, the finished frame |
| F | 10.5 | the panel field: the land, then the panels, out to 2 km |
| FT | 7.5 | the field's tower going up among the rings, the lamps at its foot coming on |
| F2 | 11.2 | the field shot: grey with the car arriving, the dusk sky, haze, the finished frame |
| Z1 to Z3 | 3.8 each | the three finished frames |

Every segment fades in from black and out to black over 0.4 s. The film frames the sets were rebuilt from are not in
any cut: they are stills from a film.

### How each kind of footage is made

**Studio shots** (K1, K2, CAR, S, T, F, FT): `studio.py <shot>` writes `studio/<shot>.blend`; the farm renders its
frames to `frames/<shot>/f_####.png` (Cycles, 64 samples, denoised).

- *Taking a set apart.* Every set mesh is written by `envkit.Part`, which appends each box, bar, pipe and lathe as
  its own block of vertices in the order the build script made them. So the loose parts of a mesh, sorted by their
  first vertex, are the build order. A geometry-nodes modifier (`assemble`) hides each part until its start frame
  and lets it fall into place; the start frames are two attributes on the mesh (`t0`, `drop`).
- *The street* is 5,411 placed objects sharing 596 meshes, so there the build script itself is run (from the copy in
  `src/`, with `envkit.obj` recording what it places and in which step) and each placed object gets two keys.
  One-off meshes (road, sidewalks, building bodies, cables) use the modifier.
- *The camera* is one planned move per shot (`camera()`): it frames what will have landed a little later, the
  framing radius only grows, and radius and aim are smoothed. The street is looked into rather than at: its camera
  pulls back and rises inside the street (`plan=`).
- `framecheck.py` shows where the piece sits in the frame. Use it after changing a camera: a tall piece needs `pad`
  near 1 or it is cut at both ends.

**Grey shots of the car arriving** and **single steps of a shot** (S2, T2, F2): `shot_stage.py`. What makes a set's
look (the `dress_<set>` functions and the tables above them) is unchanged in it.

**The lamps-only picture** in S2 is the finals' own `street_wide_lamps.exr` put through the street's view transform
(`src/recomp.py`, no flare). The steps after it are the finals' own `_noflare`, `_nograin` and finished pictures.

**The edit**: `build.sh`. Captions are drawn by ffmpeg from the lines in the script (white, a half-dark box behind
each line); `TE=0` leaves them out and changes nothing else.

### Where the footage departs from the build scripts

- **The figure** is the one thing in the studio shots not built by script.
- **Street**: within a building the body goes up first, then the bays and the rest in script order (in the script
  the body comes after the bays). Road and sidewalks arrive along the street, not in mesh order.
- **Field**: the script builds the panels ring by ring out from the tower. In F they spread outwards from the figure
  instead, with the land laid just ahead of them, so the frame opens at one steady speed from a person beside a 4 m
  panel. Only the nearest 2 km are shown (68,412 of the 264,110 panels). The land is cut to a disc with a wall down
  to the studio floor.
- **Field panels are mirrors**, and a black studio gives a mirror nothing to show, so in F and FT they have a pale
  dull face (metallic 0.25, roughness 0.45).
- **Towers**: the flat is not shown (the studio floor stands in for it).
- **City** (four-shot version only): in the grey shot the cars are a darker grey than the set and the picture
  starts magnified 1.9 times on them: they are 30 px long at 350 m and could not be seen arriving otherwise.
- **Lamps** are timed to come on with the piece they hang on (nearest footprint, by height); the build scripts make
  them while building, interleaved.
- **CAR** shows the car's 21 objects set down in eight groups: an order chosen for the shot, not the order
  `../../spinner/build_spinner.py` builds it in. Its lamps are turned down to 12% for the dark studio.

### Rebuilding

Run from `environments/`, with Blender 5.2 as `blender`:

```
blender -b --factory-startup --python bts/studio.py -- <shot>     # kit_street kit_tower car street towers field field_tower city
blender -b bts/studio/<shot>.blend --python bts/framecheck.py   # where the piece sits in the frame
bash bts/check.sh <shot> 20                                     # grey Workbench contact sheet (framing and timing only)
bash bts/farm.sh preview <shot> 12                              # every 12th frame, half size -> bts/preview/<shot>/
bash bts/sheet.sh preview/<shot> check/pv_<shot>.jpg 4          # a contact sheet of it
bash bts/farm.sh full <shot> 12                                 # every frame -> bts/frames/<shot>/
bash bts/farm.sh clay <set> 32 [--darkcar]                      # the grey shot of the car arriving -> bts/frames/clay_<set>/
bash bts/farm.sh stills <set>                                   # the single steps -> bts/stills/
bash bts/farm.sh flat <set> 256 100 <ev>                        # own materials, plain light (short cuts) -> bts/stills/
bash bts/build.sh                                               # the cut with captions
TE=0 bash bts/build.sh                                          # the cut without
bash bts/build.sh S2 join                                       # one segment again, then the join
```

### Putting moving shots in place of the finished stills

1. **The closing section** (Z1 to Z3). Put a clip at `bts/end/<set>.mp4` (`street`, `towers`, `field`) and run
   `bash bts/build.sh Z1 Z2 Z3 join`, then the same with `TE=0`, one after the other. The clip is used whole,
   scaled to 1920 x 1080 at 24 fps, with a fade at each end; without it the still `$FINALS/<set>_wide.png` is shown
   for 3.8 s.
2. **The last step of S2, T2 and F2** and the first seconds of A are stills too. To take them from new renders,
   point `FINALS` at the folder that holds them (`FINALS=../renders/final bash bts/build.sh A S2 T2 F2 join`). If
   the camera or the car's place in a shot has changed, the earlier steps of the same segment no longer line up
   with the final and have to be rendered again.

`MUSIC=<file> bash bts/build.sh join` lays a track under the picture.

### The four-shot version

`build_4shots.sh` is the same edit with the city set in it (its build, its shot step by step, a fourth closing
frame). The city is unfinished, so the long cut leaves it out. The script keeps its own segment folders
(`seg_4shots/`) and output names.

## The short cuts

The finished frame is the point of each; the breakdown is quick and nothing is assembled part by part. One scene is
16.0 s; the joined cut is the three scenes one after another.

| Seconds | Street | Towers | Panel field |
|---|---|---|---|
| 0.0 to 5.2 | the finished frame, slow push in | the same | the same |
| 5.2 to 7.0 | the whole set from above, inside the street | the whole plant from outside | the 2 km disc from above |
| 7.0 to 8.6 | the shot's camera in grey, the two cars flying in | grey, the car flying in | grey, the car flying in |
| 8.6 to 10.0 | "Materials": own materials, plain light | the same | the same |
| 10.0 to 10.85 | Light | Light | Dusk light |
| 10.85 to 11.7 | Haze | Haze | Haze |
| 11.7 to 12.55 | Lamps only | Mist | Lamps only |
| 12.55 to 13.4 | Depth of field, flare | Lamps only | Flare |
| 13.4 to 16.0 | Grain: the finished frame, held | Flare and grain | Grain |

- **The "Materials" stills** (`stills/<set>_flat.png`): `shot_stage.py --flat`. Exposure is raised by hand so the
  pictures can be read (street +1.7 EV, towers +0.4, field +1.8); that is a choice for the video, not part of the
  shots. Lamps and lit windows glow in them, because their materials do.
- **Lamps-only stills** for the towers and the field: the finals' own `<set>_wide_lamps.exr` through the set's view
  transform (`src/recomp.py`, compositing only). The field's shows its red sky band as well as the car's lamps.
- **The layout pictures** are single frames (the last of each studio shot) with a slow push.

```
bash bts/build_short.sh                    # the three scenes, the join, the 1280 x 720 copies
TE=0 bash bts/build_short.sh               # the same without captions
bash bts/build_short.sh towers join small  # one scene again, then the join and the copies
```

A clip at `bts/end/<set>.mp4` replaces the opening still of that scene (the scene becomes the clip's length plus
10.8 s). The breakdown steps and the closing hold stay stills of the shot's reference frame.

The `_720p_small` copies are two-pass encodes at a fixed bit rate (3500 kbit/s here, 1400 kbit/s for the long cut),
sized to stay under 28 MB.

## The lift-off cut

The animated street shot is described in `../ANIMATION.md`: two cars start up, their lift jets come on, steam rolls
over the road, they rise, hang at 4.5 m, climb to 9.5 m and fly past a handheld camera; 18 s.

| Starts at | Segment | From |
|---|---|---|
| 0.0 s | A: three seconds of the finished shot, with its sound | the shot's frames and mix |
| 3.0 s | B: **the move** from outside. Opens tight on the figure standing where the shot's camera is held (the camera drawn as a box with its field of view, turning as the shot's camera turns), pulls back to the two cars, then the whole 18 s move in 6.5 s with each car's path as a glowing line | `liftoff_stage.py move` |
| 13.5 s | C: **under the car**. The near car hanging at 4.5 m, the figure under it, the view going down to the road and looking up at the four lift openings, outlined | `liftoff_stage.py belly` |
| 19.5 s | D1: **what the simulation is fed**: the solver's source points (under the openings, the exhaust below them, the road under each car), recomputed from `../anim.py` with the numbers of `../liftoff/build_liftoff.py` | `liftoff_stage.py sim --layer points` |
| 22.5 s | D2: **the jets alone**: the volume files' flame and heat, with the shot's own material | `sim --layer gas` |
| 25.5 s | D3: **the smoke alone**, in the studio's light | `sim --layer smoke` |
| 28.5 s | D4: **the loose bits** alone, close to the road, shown paler than in the shot | `liftoff_stage.py litter` |
| 31.0 s | D5: **all of it together**, from the start-up to the climb | `sim --layer all` |
| 36.5 s | E: **into the picture**: the same two seconds of the shot (frames 172 to 219) six times, a step every 2 s: grey; light and haze; the jets; the smoke and loose bits; the heat shimmer; flare and grain | `liftoff_pic.py` |
| 48.5 s | F1 to F7: **the sound**, each of the seven layers alone over the stretch of the shot it belongs to, its waveform along the bottom | `../sound/layers_v5/` |
| 62.4 s | G: the finished shot with the finished mix | |

B to E are silent. D1, D2, D3 and D5 share one camera move and one stretch of the shot (from the jets coming on,
1.85 times as fast), so the layers can be compared.

### How it is made

- `liftoff_stage.py` runs the shot's own `render_set.py` with `--norender` (the street, the linked cars, the motion
  of `anim.py`, the handheld camera), excludes the street's walls, and puts the road, the cars and the simulation
  (through the shot's own `fx.py`, look `tiers`) in the studio. Its camera is placed frame by frame by the script,
  not keyed, so a farm job can render any stretch.
- `liftoff_pic.py` runs `render_set.py` with parts of the look switched off. Grey, lit and jets are rendered; smoke,
  shimmer and final render nothing: they are made from the shot's kept EXRs (`--recomp --keep-exr`) on a copy in
  `liftoff/pic/`.
- In E each step is wiped in as the two seconds start again, so both sides of a wipe show the same moment.
- `liftoff_build.sh` has the paths to the shot, the sound layers and the mix in one block at its top. Where a
  rendered part is missing it puts a stand-in (a solid-view layout from `liftoff_stage.py --solid`, or the finished
  frames), marks the segment "ROUGH CUT" and writes `liftoff/liftoff_bts_rough.mp4` instead.

### Design decisions

- **Each sound layer is heard alone**, not added to the ones before: the quiet ones would not be heard under the
  jets. "Together" is G, the finished mix.
- **The quiet layers are raised when heard alone**: street +5 dB, lamps +4, electrics +10, litter +12, hum +7; jets
  and fly-overs as they are (the `sound` lines of `liftoff_build.sh`). In the mix every layer sits at the level it
  has in its file.
- **The layers come in the order the shot brings them in**, so the jets come before the hum.
- **There is no steam sound**: no recording of steam was good enough, so the steam is silent.
- **The orange disc on the road in "the jets alone"** is warm steam off the road glowing (its heat passes the look's
  glow threshold), not a jet. It is left in: the same switch carries the orange lower half of the jets, and the
  caption says what it is.
- **The waveform strip** stays in the caption-free cut: it is a drawing, not text.

### Rebuilding

Run from `environments/`:

```
blender -b street.blend --python bts/liftoff_stage.py -- move --solid --scale 50     # a solid-view layout on this machine
bash bts/liftoff_farm.sh move 42 1:252 100 64 -- move                                # tags and modes: see the script
bash bts/liftoff_farm.sh smoke 12 1:72 100 64 -- sim --layer smoke --fx
bash bts/liftoff_farm_pic.sh lit 16 172:219 384                                       # grey (64 samples), lit, jets
blender -b street.blend --python bts/liftoff_pic.py -- smoke --frames 172:219 --fx liftoff/vdb/smoke_lean --out bts/liftoff/pic
bash bts/liftoff_build.sh && TE=0 bash bts/liftoff_build.sh
```

For the last three picture steps copy the frames' EXRs (`<name>.exr`, `_lamps.exr`, `_z.exr`) from
`anim/frames/street_final/` into `bts/liftoff/pic/` first; `liftoff_pic.py` refuses to write into the shot's own
frames folder. If the mix changes, change `LAYERS` and `MIX` at the top of `liftoff_build.sh` and run
`bash bts/liftoff_build.sh A F1 F2 F3 F4 F5 F6 F7 G join`.

## Cost

Farm cost by the client's estimate (render seconds plus bundle fetch at $2.50 an hour of GPU; the start-up of cold
workers is not counted).

| What | Frames | Cost |
|---|---|---|
| Long cut: half-size previews of the studio shots | | $0.33 |
| Long cut: timing and check frames | | $0.10 |
| Long cut: the studio shots in full (the field twice) | 2,268 | $2.74 |
| Long cut: the grey shots of the car arriving, 4 x 61 frames (the city twice) | 305 | $2.04 |
| Long cut: the single steps as stills, 512 samples | 6 | $0.14 |
| Short cuts: the "Materials" stills and their previews | 9 | $0.10 |
| Lift-off: test frames | 32 | $0.60 |
| Lift-off: the studio views, 64 samples, 132 jobs | 804 | $8.68 |
| Lift-off: the rendered picture steps (grey at 64 samples, lit and jets at 384), 40 jobs | 144 | $4.40 |
| **Together** | | **$19.13** |

A studio frame without volumes takes about 1.5 s (long cut) to 9 s (lift-off, where every job first sets the whole
shot up); with the smoke 13 to 16 s. Setting a job up costs about 20 s, so about six frames a job keeps that
overhead under a fifth.

## Checked

- Every rendered frame present and not empty; contact sheets of every shot looked at before and after full renders.
- Frames pulled from every finished cut, captioned and caption-free: same pictures, no text in the second.
- The lift-off cut: the sound's level in every part of both files (silence under B to E); one frame of the shot
  rendered whole with the frozen scripts matches the shot's own frame (59 dB), so the picture steps line up with it.

## Known limits

- No cut has been judged playing: smoothness of the camera moves, flicker of the denoiser or of the smoke from
  frame to frame, and the pace of the edits are unjudged. The lift-off cut's sound was measured, not listened to.
- The field has no reflective floor for its first six seconds. The land rolls by 100 m and more, so it cannot sit on
  one flat floor: over a lit floor the spreading land hung in the air, and walled down to it cell by cell it became
  a cliff. So the floor pool stays dark until the land is laid (`pool_on=` in the field's `camera()` call).
- While the land spreads its edge is a staircase of 25 m grid cells.
- In T and FT the top of a tower is out of the frame for a second or two while it goes up.
- In S the floor under the figure is over-bright for the first second.
- In CAR the three wheels lie on the floor apart from the body while the car is put together.
- The numbers in the captions are the build scripts' own counts and the shot script's own distances; they were not
  measured again in the renders.
- In the lift-off cut's loose-bits view the near car leaves the top of the frame before the excerpt ends.
- The figure is a stand-in from another project.

## Not tested

- `build_4shots.sh` since it was given its own folder and output names.
- A real moving shot in `bts/end/` (a three-second stand-in clip was tried in the short street cut: the scene came
  out 13.8 s, opening on the clip).
- The farm scripts through `farm_run.sh` beyond a dry run (they were run with the farm client called directly).

## Lessons

- **Do not edit a bash script while it runs.** Bash reads a script as it executes it; four farm runs died with a
  syntax error after their jobs had finished because `farm.sh` was edited meanwhile. The frames were intact.
- **A fixed set-up time per job decides how wide to fan out.** At 20 s of set-up, one frame a job on 100 workers
  costs several times the rendering itself.
- **Uploads are cached by content.** A bundle listing the same files under the same names in the same order as an
  earlier run is not uploaded again; the lift-off views reuse the shot's own 1.9 GB of volume files this way.
- **Grey (one-material) Cycles frames were slow**: 8 to 11 s a frame at 32 samples against 1.5 s for a studio frame
  at 64. The cause was not found.
- **A mirror needs something to show.** Mirror panels in a black studio are black.
- **`render_set.py --recomp` deletes the EXRs it reads unless `--keep-exr` is given.** Work on a copy.
- **ffmpeg's image-sequence reader assumes one pixel format.** A sequence that mixes RGBA or 16-bit PNGs with 8-bit
  RGB ones silently drops or garbles frames; give each kind its own input.
- **`join` after segment names** only joined when it was the first argument, until the test was changed to look
  for it anywhere.
