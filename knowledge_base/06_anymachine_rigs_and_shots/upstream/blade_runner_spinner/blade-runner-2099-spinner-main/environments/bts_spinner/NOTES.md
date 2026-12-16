# The making-of video of the spinner alone

A 89.75 s film (1920 x 1080, 24 fps, silent) that shows how the car in `spinner/` was built and how much is in it:
the model going together part by part in the order its build script runs, close passes over the dense places, the
cabin, what moves, the surfaces, the lamps. `build.sh` makes three files from the rendered frames: `spinner_bts.mp4`
(captions), `spinner_bts_clean.mp4` (the same cut without captions) and `spinner_bts_720p_small.mp4` (the captioned
one at 1280 x 720, about 23 MB). Videos and frames are not committed; everything here rebuilds them.

The look is that of `environments/bts/`: a black studio, a glossy blue-grey floor pool (roughness 0.16) that mirrors
the piece and fades to black, pieces assembling in build order, and an opening on a 1.75 m figure so the size can be
felt. Studio, floor, figure handling and caption style are copied from there.

## Files

| File | What |
|---|---|
| `prep_car.py` | gives every vertex of the baked car the number of the build-script part that made it; writes `farm_bundle/car.blend` and `parts.json` |
| `parts.json` | the 1,327 parts: mesh, part number, build function, line of `interior.py`, fitting, size (written by `prep_car.py`) |
| `shots.json` | the fifteen shots and their lengths in seconds |
| `studio.py` | builds one shot (car, timing of every part, studio, lights, camera) and renders its frames or saves it as a `.blend` |
| `farm.sh` | sends a shot to the cloud Blender farm through `../../farm_run.sh`: previews, full renders, single frame ranges |
| `check.sh` | a grey Workbench contact sheet of a shot on the local machine (framing and timing only) |
| `sheet.sh` | a contact sheet of a folder of frames |
| `build.sh` | the cut: one mp4 per segment with its captions, the join, the 720p copy (ffmpeg) |
| `render_frames.py`, `framecheck.py` | render, or measure the framing of, a saved `studio/<shot>.blend`; kept from `environments/bts/`, not used by the farm path |

## What is in the cut

| Segment | From | Seconds | Shot | What |
|---|---|---|---|---|
| BUILD | 0.0 | 18.0 | `build` | opens on the figure; the five stations of the rear hull appear and the skin grows through them; then hull, doors, windshield and cowl, engine bay, pods, roof equipment, tail, belly, cabin, in the order `build_spinner.py` runs. Grey |
| ENG | 18.0 | 4.5 | `eng` | the engine bay close, its 43 parts going in again |
| POD | 22.5 | 4.75 | `pod` | the left pod and its roller |
| ROOF | 27.25 | 4.5 | `roof` | the roof equipment |
| TAIL | 31.75 | 4.5 | `tail` | the tail: deck bay, lamps, fins, rear roller |
| CAB | 36.25 | 11.75 | `cab` | the scissor doors lift and the cabin goes in, in the order of `interior.py`: shell, seats, console, dash, monitor, sticks, pedals, overhead, door liners |
| SURF | 48.0 | 8.75 | `surf` | grey; the baked surfaces sweep over it from nose to tail while the camera comes round to the front; the lamps come on |
| LAMP | 56.75 | 3.5 | `lamp` | a pod lamp close, lighting: three blocks of 8 by 5 LEDs |
| DIRT | 60.25 | 7.0 | `dirt` | the cabin through the open door: grey, AnyWreck's six masks as colours, the finished surfaces |
| STICKS | 67.25 | 3.0 | `sticks` | the two control sticks through their range |
| PEDALS | 70.25 | 2.5 | `pedals` | the two pedals through their range |
| ROLLER | 72.75 | 2.5 | `roller` | the rear roller turning |
| DOORS | 75.25 | 4.5 | `doors` | the scissor doors opening, 0 to 78 degrees, from the front |
| B1 | 79.75 | 4.5 | `b1` | the finished car from the rear quarter |
| B2 | 84.25 | 5.5 | `b2` | the finished car from the front quarter, with its figures along the bottom |

Groups (BUILD; ENG to TAIL; CAB; SURF and LAMP; DIRT; STICKS to DOORS; B1 and B2) are joined by a 0.4 s dip to black;
inside a group the cuts are straight.

Not in the cut: the reference photographs and film frames in `spinner/refs/` (other people's pictures), the design
sheets in `spinner/refs/design/` (generated design aids; they could be added), the texture maps as pictures, the
bake, the Houdini export and its checks, the clash and inside tests, the lens flare, the front rollers turning. The
exterior's wear is not a step of its own: it exists only inside the baked maps. The belly is built in BUILD but lies
under the car, where the camera does not see it.

## How it is made

1. **`prep_car.py`** (local, about three minutes) runs a frozen copy of the car's build chain (`src/build_spinner.py`
   as it is, up to and including `K.finish`) with two hooks: `Kit._obj` notes, for every part, the function that
   made it (`hull`, `doors`, `windshield`, `engine`, `pods`, `roofgear`, `tail`, `belly`, `interior`), the line of
   `interior.py` and the `fittings.py` function it came through; `hs._join` writes that part number on the part's
   vertices before the parts are joined into their groups. Nothing is changed in what is built and nothing of that
   build is kept. It then appends the baked car (`work/spinner_baked.blend`) and gives every vertex the part number
   of the nearest vertex of the same group in the fresh build. The two were identical: the same vertex count in all
   20 meshes and a largest distance of 0. The result is `farm_bundle/car.blend` (the baked car with five more vertex
   attributes: `part`, `mir`, `isl`, `cabin`, `rest_p`, its images pointing at `//textures/`) and `parts.json`.
2. **`studio.py <shot>`** builds one shot from `farm_bundle/` and `parts.json`: it appends the car, gives every part a
   start time, and a geometry-nodes modifier (`assemble`) hides each vertex until then and slides it into place
   (attributes `t0`, `dvec`). A part made of several loose pieces (a row of teeth, a set of screws) arrives piece by
   piece. Then studio, lights, camera. Without `--render` it saves `studio/<shot>.blend` to look at; with it, it
   renders frames (Cycles, 64 samples, OptiX denoiser, AgX Medium High Contrast).
3. **`farm.sh`** sends a shot to the cloud Blender farm. A job does not open a saved scene: it runs `studio.py`, which
   builds the shot on the worker and renders its 24 frames. So the bundle (190 MB: `car.blend`, `textures/`,
   `worker.glb`) is uploaded once and only the scripts are sent again when a shot changes.
4. **`build.sh`** (ffmpeg) makes one mp4 per segment in `seg/` (or `seg_clean/`) and joins them. Captions are drawn
   by ffmpeg from the lines in `build.sh` (white, a half-dark box behind each line); `TE=0` leaves them out and
   changes nothing else.

The surfaces: in the grey shots every mesh has one grey material and the panes are clear glass. In `surf` and `dirt`
every baked material is given a grey twin and a front that sweeps through the car inside the shader (`reveal()`):
behind the front the grey, ahead of it the baked surface. In `dirt` there are two fronts with the masks between them.
The masks are looked up by `materials.wear_group()` itself (the frozen copy in `src/`), reading
`textures/cabin_wear_a.png` and `cabin_wear_b.png` at each vertex's rest position.

## What has to be put in place first

The public scripts read four local folders that are not committed (blends, textures, GLBs and frozen copies of other
folders' scripts are ignored). Build the car first (`spinner/NOTES.md`, "Running it", through `assemble.py`), then
from `environments/bts_spinner/`:

```
mkdir -p src work farm_bundle/textures
cp ../../spinner/{build_spinner,spk,interior,fittings,materials}.py src/           # frozen: the footage shows one state of the car
cp ../../spinner/hs.py src/                                                        # in AnyMachine: ../../hardsurface/dugout_blender/props_hand/_common/hs.py
cp ../../spinner/spinner_baked.blend work/
cp ../../spinner/export/textures/*.png ../../spinner/textures/cabin_wear* farm_bundle/textures/
# and a figure of a person as farm_bundle/worker.glb (any GLB; it is scaled to 1.75 m)
```

| Script | Needs |
|---|---|
| `prep_car.py` | `src/` (`build_spinner.py`, `spk.py`, `interior.py`, `fittings.py`, `hs.py`), `work/spinner_baked.blend`, `farm_bundle/textures/` |
| `studio.py`, `check.sh` | `farm_bundle/` (`car.blend`, `textures/`, `worker.glb`), `parts.json`, `shots.json`; shot `build` also `src/build_spinner.py`, shot `dirt` also `src/materials.py` |
| `farm.sh` | the same, a farm client set in `../../local.sh` (see `../../farm_run.sh`), `node` |
| `build.sh` | `frames/<shot>/` from `farm.sh full`, `ffmpeg`; it copies a system font to `font.ttf` |

The figure used was a generated model of a worker in overalls; it is the one thing in the shots not built by script.
The frozen copies are the reason `src/` exists: the car's folder kept changing while the footage was made, and a
making-of has to show one state of it.

## Rebuilding

```
blender -b --factory-startup --python prep_car.py > work/prep.log    # farm_bundle/car.blend and parts.json (Blender 5.2)
bash check.sh <shot> 24                 # grey Workbench contact sheet, local (framing and timing only) -> check/<shot>.jpg
blender -b --factory-startup --python studio.py -- <shot>            # studio/<shot>.blend, to open and look at
bash farm.sh preview <shot> 12          # every 12th frame, half size, on the farm -> preview/<shot>/
bash sheet.sh preview/<shot> check/pv_<shot>.jpg 4
bash farm.sh full <shot> 24             # every frame -> frames/<shot>/
bash build.sh                           # every segment and the join, with captions
TE=0 bash build.sh                      # the same without
bash build.sh SURF join                 # one segment again, then the join (then TE=0 the same, one after the other)
bash build.sh small                     # the 720p copy from spinner_bts.mp4 (two passes, 2000 kbit/s)
```

Shots and their lengths are in `shots.json`; the cut keeps a little less of some (the seconds in `build.sh`).
Without a farm client, each job in the spec `farm.sh` writes (`farm/spec_<mode>_<shot>.json`) is one Blender command
line and can be run by hand. Do not edit `farm.sh`, `studio.py` or `build.sh` while one of them is running: bash
reads a script as it runs it.

## Where the numbers in the captions come from

- Parts per build function (hull 18, doors 32, windshield and cowl 30, engine bay 43, pods 44, roof equipment 33,
  tail 28, belly 10): the differences of the build's own printout `built hull 18 ... built belly 238`. These are
  parts written by the script, counted after its cutters are removed and before the symmetric ones are mirrored.
  Cabin 855 = 1,093 - 238.
- 1,093 parts written, 1,327 after mirroring, 469,251 triangles, 20 meshes: `prep_car.py`'s printout of the same
  build and of the baked car (`BUILT`, `TABLE` lines).
- 341 fasteners, 207 of them on the cabin fittings: the build's `FASTENERS` printout (22 a door, 2 a pod, 24 a seat,
  177 + 2 x 15 on `cabin_fit`, 16 a stick, 3 a pedal). It counts what the fastener builder made (`Kit.screws`); the
  screws of the cowl, the pod plates and the tail bay are plain boxes and are not in it.
- Everything else (five stations of six points, sixteen fins, eight slats, twelve keys, seven toggles, fourteen
  thumbwheels, three gauges, three radios, 8 by 5 LEDs, the ranges of the sticks, pedals and doors, 79 texture maps,
  5.3 m, about 3,400 lines of Python): `spinner/PARTS.md`, `spinner/NOTES.md` and `spinner_info.json`. The 5.3 m is the
  model's length; `spinner/NOTES.md` says that scale is assumed.

## Where it departs from the build

- **Order inside a function** is the order the parts were written. A mirrored right-hand part arrives with its
  left-hand original (the script mirrors everything at the end). Holes are already in a part when it arrives: the
  cutters that made them are not shown.
- **The hull.** The five loops are drawn by `studio.py` from `ST_A` to `ST_E` of `build_spinner.py`; the build has no
  such objects. The skin then grows from the front station to the tail over 1.5 s; the build makes it in one call,
  and the skin shown is the finished one, with its bevel, panel joints and openings. The loft's first section, a
  point inside the car, is not drawn.
- **The body hangs in the air** until the pods arrive: the floor is at the car's lowest point, the rollers, and the
  belly is 0.2 m above it.
- **The cabin** is built by the script after everything else, with nothing opened. In BUILD it arrives the same way,
  seen only through the glass. In CAB the doors are lifted first so it can be seen going in; the door liners, which
  `interior.py` builds last, land on the open doors.
- **Close passes** take one function's parts out of the finished grey car and put them in again; the rest of the car
  is already there, which it was not when that function ran.
- **Glass.** In the grey shots the panes are clear glass made by `studio.py`, so the cabin can be seen; the car's own
  dirty glass comes with the surfaces.
- **The surfaces sweep** is a picture of the result, not of the work: the shaders were written procedurally and then
  baked to maps, all at once. The exterior's wear (dust, streaks, chips) is inside those maps and arrives with them.
  Only the cabin's dirt has masks of its own to show.
- **The dirt masks** are AnyWreck's, read from the car's own files. How they are shown is a design choice of this
  film: painted on the grey as colours and lit, one over the other in the order damp (at 45%), soil, run marks,
  staining, grime, edge wear, so a later one covers an earlier one. What `interior.py` did not build has no dirt
  field and stays grey. The legend's colours are approximate.
- **Lamps** are the car's emissive mesh at 12% of its strength in the close shot and 20% in the wide ones (it is made
  for daylight, 180). The red marker lamps on the rocker are part of the body's baked emission and are lit in every
  finished shot, before the lamps "come on".
- **Light that is not the car's**: a soft lamp under the roof spine in CAB, DIRT, STICKS and PEDALS (the cabin is a
  black hole in the studio otherwise; `spinner/render_spinner.py` does the same), and a small one in the footwell in
  PEDALS.
- **What moves** is turned about the pivots and local X axes stored in the car file (those of `spinner_info.json`).
  The sticks and the pedals move one a little after the other; that offset is a choice of timing, not something the
  car defines. Only the rear roller is shown turning.

## Lessons

- **Let the job build the scene.** A farm job that runs `studio.py` needs only scripts and one bundle. Sending a saved
  scene per shot would have uploaded the car and its 79 maps fifteen times, and again after every change.
- **Tag parts at the source.** The loose pieces of the finished meshes do not say which build step made them. Running
  the build once more with a hook on the part constructor, and carrying the numbers over by nearest vertex, gave an
  exact build order without touching the car.
- **Keep the light from behind off the mirror line.** A sun opposite the camera at the camera's own elevation is
  mirrored by the glossy floor straight into the lens as a white sheet (it happened in the roof and tail passes, which
  look down). The windshield does the same for a light about 45 degrees up behind the car. `studio()` takes the
  light's azimuth and elevation for this reason; the two passes that look down have it at 62 degrees.
- **Baked dirty glass does not belong on a grey model.** Under studio suns it reads as white marbled slabs. The grey
  shots use clear glass that lets shadow rays through, or the cabin behind it is unlit.
- **Masks shown as pure emission cannot be read.** With no shading the shapes under the colours vanish and the
  denoiser smears what is left. Painted as base colour on the lit grey they read as dirt on a cabin.
- **Check that what a caption names faces the camera.** The first surfaces shot went round to the car's side, so the
  pod lamps faced away when they lit; it was rendered again coming round to the front ($0.32 lost).
- **A dark studio wants a fraction of a daylight lamp.** The LED mesh at full strength burns out; 12% close and 20%
  wide keeps the single LEDs visible.

## Cost

Farm client estimates (Blender seconds plus bundle fetch, RTX 5090 workers at $2.50 an hour); the start-up of cold
workers is not counted. 45 runs, 161 jobs, **about $3.57** in all (2026-11-28).

| What | Runs | About |
|---|---|---|
| Half-size previews of every shot, 24 samples (nine shots a second time after changes) | 24 | $0.34 |
| Single frames at full quality, to look at and to time (build, cab, dirt, b2, eng) | 5 | $0.06 |
| The fifteen shots in full, 2,238 frames, and the surfaces shot a second time (228 frames) | 16 | $3.17 |

A grey shot costs about a tenth of a cent a frame, a shot with the baked surfaces about two tenths (the 79 maps are
loaded by every job). One whole shot (`eng`, 114 frames, $0.12) was rendered first to work out the cost of the rest.
The rendered frames are 4.2 GB of PNG.

## What was checked

- The fresh build and the baked car match vertex for vertex (see above), so the build order shown is the real one.
- Every shot as a half-size preview sheet and as three to twelve full-size frames.
- The finished files as a frame every 2.5 s, with and without captions (same pictures, no text in the second),
  sixteen frames round the joins (the dips to black and the straight cuts fall where the table says), the legend
  frame at full size, and one frame, the size and the length of the 720p copy.
- Eight captions read at full size (hull, cabin count, engine bay, lamps, pod lamp, pedals, cabin dirt with its
  legend, overhead at 720p).

## Not tested

- The videos playing: smoothness of the camera moves, any shimmer of the denoiser from frame to frame, how the parts
  read while they slide in, the pace of the cut.
- The other captions at reading size (on the contact sheets the long lines end inside the frame).
- The motion of the sticks, pedals, doors and roller between the ends of their ranges; the pivots are taken from
  the car file.
- The caption numbers against the renders: they are the build's printouts and the car's notes, not counted again.
- `bash build.sh` with no arguments from start to end after the last changes (the surfaces shot replaced, one caption
  reworded); only single segments and the join were run after them.
- `farm.sh` through `../../farm_run.sh`: the footage was rendered before the farm call was moved there.
- The steps under "What has to be put in place first" as written: the folders were filled by hand.

## Known limits

- **The dirt masks are pale.** Painted on the grey and lit, orange staining under violet damp reads as pink on the
  seats, and the legend's colours match only roughly. Edge wear (white) and run marks (blue) are hard to find.
- **The windshield shines** in the last second of SURF: the car's own dirty glass catches the light from behind. SURF
  is cut a quarter second short because of it.
- **The body floats** over the floor until the pods land.
- In BUILD the belly and most of the cabin cannot be seen arriving; the captions say what is happening.
- In ROOF the roof is bright and a little flat: the light from behind stands high there so that the floor does not
  mirror it into the lens.
- The pedals shot is lit by a lamp that is not in the car, and the far wall of the footwell is black.
- Close passes have a shallow depth of field (f/5.6, f/4): the near pod in ENG and the seat in STICKS are soft.
- The figure stands with its arms a little out.
- No music.
