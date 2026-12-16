# The spinner's environments: four sets built by script from film frames

The world the spinner (`../spinner/`) lives in, rebuilt from four film frames (`ref_9.jpg` to `ref_12.jpg` under
`../spinner/refs/`). Everything is modelled by Blender Python in the manner of [AnyMachine's `PIPELINE.md`](https://github.com/apekshik/anymachine/blob/main/PIPELINE.md)
part 2: a kit, a build script per set, no generated meshes and no generated images. The spinner is linked from
`../spinner/spinner_baked.blend` at render time, never copied.

What each frame shows and how big it is was written down first, in [`FRAMES.md`](FRAMES.md). The shots in motion,
and the lift-off effects made in Houdini, are in [`ANIMATION.md`](ANIMATION.md).

The repository holds the scripts, these notes and the small JSON files the scripts read. The `.blend` files,
renders, frames, comparison pictures and logs named below are made by the scripts and are not in the repository.

| Set | Frame | State |
|---|---|---|
| `street` | `ref_9`: a street between tall buildings, two spinners on wet broken ground | the hero set, built for close views |
| `towers` | `ref_10`: the spinner flying towards scaffolded towers over a black wet flat | built for 1.4 km |
| `field` | `ref_11`: dusk, the spinner from behind over rings of panels round a tower | built for 1 to 3 km |
| `city` | `ref_12`: night, two spinners between slab towers over a lit fog | partial: the look, not the frame's layout |

## What is here

| File | What |
|---|---|
| `FRAMES.md` | the study of the four frames: what is in each, the measurements, what cannot be read |
| `envkit.py` | the kit: `Part` (boxes with chamfers, bars, pipes with bends, lathes, prisms, I-beams, flanges, ribbed insulators), instancing, numpy noise for height fields, procedural materials that read world position (walls, metal, glass with lit windows, road, water, haze) |
| `modules.py` | the street's reusable pieces, each built once and placed many times: wall bays (eleven kinds), piers, cornices, enclosed bays, canopies, balconies, fire escapes, pipe risers, ducts, signs, utility arms, fans, hoods, railings, walkways, ladders, switch boxes, stacks, dishes, lamps, pipe racks, roof gear, and the ground props |
| `megastructures.py` | the far sets' builders: scaffolded towers in sections (cage, clad block, drum, cap, mast), trusses, slab towers with fins and window rows, lamps as small balls |
| `build_street.py`, `build_towers.py`, `build_field.py`, `build_city.py` | one per set; each writes `<set>.blend` (geometry and materials only) and `<set>_info.json` |
| `render_set.py` | links the spinner, stands it where the frame has it, adds that frame's sun, sky, haze and camera, renders scene-linear to EXR, then flares |
| `flare.py` | the lamps' lens flare and the film grain, as a compositor node group (below) |
| `recomp.py` | flares and grades a finished render again from its EXRs, without rendering |
| `farm.sh` | runs renders on the cloud Blender farm; each run's cost is appended to `farm_spend.log` |
| `compare.sh`, `sheets.sh` | each render beside its reference frame |
| `anim.py`, `fx.py`, `anim/`, `liftoff/` | the shots in motion and the lift-off effects: see `ANIMATION.md` |
| `renders/final/` | the finals: `<set>_wide.png` (1920 x 1080), `<set>_tall.png` (1080 x 1920, the upright crop the frames are), the same without flare and without grain, the EXRs, and `cmp_<set>.jpg` |

## Running it

```
blender -b --factory-startup --python build_street.py            # street.blend, a few seconds; likewise towers, field, city
blender -b street.blend --python render_set.py -- street --clay --scale 60 --spp 16 --out renders/check    # grey check, local GPU
bash farm.sh test street towers city field                       # all views, 64 samples, about $0.11
bash farm.sh final street towers city field                      # 512 samples, into renders/final/
bash compare.sh                                                  # cmp_<set>.jpg
blender -b street.blend --python render_set.py -- street --save --norender      # street_shot.blend: set + linked spinner + light + camera
blender -b --factory-startup --python recomp.py -- renders/final street_wide out.png exposure=-.3 streak=3.5 threshold=.3    # flare and grade a finished render again from its EXRs, no rendering
```

Blender is 5.2. `farm.sh` writes a spec of headless Blender jobs and hands it to the cloud Blender farm through
`farm_run.sh` at the repository root. The farm client is not in this repository: `local.example.sh` at the root says
how to point `farm_run.sh` at one, and where the spinner's pack script comes from (`ANYSCENE`). `FARM_DRY=1` lists
the jobs and sends nothing. Without a farm, each job in the spec is one Blender command line. All renders here,
tests included, were made on the farm; the local GPU was only used for the grey checks and for compositing an EXR.

`render_set.py` takes `--spinner <path>` (default `../spinner/spinner_baked.blend`), `--gain <n>` for the spinner's
lamps, and any flare parameter as `key=value`.

## How the spinner gets in

`render_set.py` links every object of `spinner_baked.blend` as library data, puts them in one collection and
instances that collection once per spinner in the shot, so a rebuilt spinner arrives by itself and two spinners
cost one. `farm.sh` packs the spinner with its textures into `farm_bundle/` before every run (the baked file keeps
its textures outside itself), so what the farm renders is the spinner as it is at that moment. The bundle is
159 MB; it is uploaded once and reused until the spinner changes.

Several things about the spinner are set per shot without touching its file: library overrides of single objects
carrying a local copy of their material, and a few things added beside it in the linked collection. The tables
are at the top of `render_set.py`.

- **Lamp level** (`LAMP_GAIN`). Its lamps are one emissive mesh at strength 180; its own notes say to raise that
  for night shots. Street 0.2, towers 6, field 0.03, city 250.
- **Lamp colour** (`LAMP_TINT`). The lamp mesh's own colour multiplied. Street (1, 0.3, 0.08): its LEDs render
  white otherwise. Towers (1, 1.2, 0.8): the frame's tail lamps are orange-yellow at the core.
- **Lamp panes** (`LAMP_LIGHTS`). Glowing panes just in front of a lamp, at the positions `spinner_info.json`
  lists. The lamp mesh alone is LED dots on a dark ground and renders as specks; the panes make the lamp hold one
  colour, light the road and show in its wet patches. Colour, number of rows and the hot point can be set per kind
  of lamp (`pod`, `bay`, `tail`). Street: each lamp is a stack of lit blocks with dark gaps a third of a block high
  (five blocks on the outer lamps, six on the middle pair); the outer lamps are pale orange with a small white-hot
  patch at the top, which is what throws the blue-white streak; the middle pair is deep orange-red
  (1, 0.12, 0.007) with no white point. Field: deep red panes on the tail lamps, each with a small brighter red
  core that throws a thin red streak.
- **Paint** (`PAINT`). In the street the painted groups (`body`, `door_L`, `door_R`, `pod_L`, `pod_R`) are
  pulled towards grey and made matte, as the frame has them. In the field every part of the spinner but its lamps
  and glass is made near black and dull, with no sheen of the sky on it: in the frame the car is nearly a
  silhouette.
- **Dust on the glass** (`GLASS_DUST`). In the street three quarters of the glass (`body_glass`, `door_L_glass`,
  `door_R_glass`) scatters like a dull grey surface; clean, the windscreens mirrored the sky as white sheets.
- **Cabin light** (`CABIN`). In the field shot: two warm lamps inside the cabin, and two small glowing panes at
  the front of the roof. The frame shows two yellow patches there, either side of the pilot's head, as if the
  cabin were seen through a glass roof. The model's roof is solid, so the panes are a stand-in and a guess.

The overrides find the objects by name; if the spinner renames one, the shot renders with that part of the spinner
as it is and the log says which name was missing.

## The lens flare

`flare.py` is `../spinner/flare_houdini.py` rebuilt as a Blender compositor node group, with the same parameter
names and the same order of work: soften, take what is brighter than a threshold as the source, tint it by how
white it is (blue-white from a white point, red left red), smear it sideways over several lengths at once with a
taper, soften it vertically, add a round glow from a second threshold. It works on the scene-linear render before
the view transform. Lengths are in image units of the 16:9 frame, so the upright crop gets the same flare as the
frame it is cut from.

One thing is added. In the Houdini checks the lamps were lit against a dusk sky a thousand times dimmer. In the
street the sky is as bright as a lamp (measured in the renders: sky 5, a pod lamp 14 to 80 depending on how many
pixels it covers), so a threshold on the picture picks the sky, the windscreens and every puddle. So each view is
rendered twice: the picture, then the same view with the sun, the sky and every light switched off
(`<set>_<view>_lamps.exr`, 128 samples), which leaves only what glows, hidden correctly behind whatever stands in
front of it. The flare is taken from that second render and added to the first. The group has a `Source` input for
it; with nothing connected there it thresholds the picture, as the Houdini block does.

Other additions, all off by default: `streak_whiteness` (only the white part of a source streaks; the street uses
it, so its amber lamps glow and their white-hot points throw the blue-white streak), `veil` (a faint wide glow),
and `streak_local` / `glow_local` (source measured against its surroundings, the first attempt at the sky problem,
no longer used by any set).

The street's round glow is 2.8 at a radius of 0.02 (`dress_street` in `render_set.py`), which puts the lamps and
the set's own lights in a soft milky halo as in the frame; at 1.1 and 0.012 the halo was missing.

**Film grain** is the comp's last step (`grain=<amount>` in a set's flare settings; street 0.07, towers 0.05,
field 0.08, city none yet): noise in exposure, so the picture is multiplied by `1 + amount x noise`, plus a little
added flat so the blacks are not clean. After the view transform that is strongest in the middle tones and fades
into the highlights. The noise is mostly one value for all three channels with a third of it separate per channel,
softened to about a pixel and a half. Each view is written three times: `<set>_<view>.png` (flare and grain),
`_nograin.png` (flare only) and `_noflare.png` (neither).

What the lamps measure, for whoever tunes this next: the lamp atlas is mostly dark with LED dots, so a lamp seen
from across a street averages 5 to 20 at strength 180, far below the 30 and 180 of single LEDs, and the peak
depends on resolution. Half-size test renders hide the LEDs and cannot be used to judge the flare.

## Light and haze

Each set's light is a few lines in its `dress_<set>` function in `render_set.py`.

- **Street.** A white card is about 1. The sun stands beyond the far end of the street and a little to the left
  (left wall in shadow, right wall raked). The haze is a layer 80 m deep with an extinction of 0.0019 per metre,
  which leaves most of a wall's contrast at 100 m and little at 400 m, as the frame does. The sky is split in
  three: the camera sees a bright cream sky that pales towards the zenith (5), the wet road mirrors a dimmer one
  (1.0), and the air in the street is lit by the sun and a weak blue-green ambient (0.6), which keeps the shadows
  dark and cool against the sun. Without the split the haze in front of near walls came out as bright as the sky
  and washed them out. The sun's disc is kept out of mirror reflections: with it in, every ripple of every puddle
  threw a flare.
- **Towers.** Haze to 14 km (0.0008 per metre) whose floor is 34 m up, over the camera's 25 m, with a thinner slab
  (0.0004) under it down to 16 m: rays to the ground stay under the thick air, so the ground is dark, and the
  slab fades the orange into it near the horizon. An orange sky darker towards the zenith, a sun from the left.
  The flat mirrors the sky at a seventieth of what the camera sees. Mist lies on the flat in three boxes one
  inside the other, starting 450, 700 and 950 m out and 10, 24 and 52 m deep, dark and blue-green, so the near
  ground is clear and the towers' feet are gone.
- **Field.** A red band of sunset along the horizon (the top edge of the frame just reaches it), a dim grey-blue
  sky above that, which is what the panels mirror and what lights the ground, and a weak red sun 2.2 degrees up.
  The haze is thin (0.00006 per metre) and gives off a little red by itself: the land beyond the tower shows, and
  goes into red only near the horizon. The camera's far limit is 200 km; at the 20 km the other sets use, the
  land and the far tower were cut off, which showed as steps in the red band. The light at the tower's foot is
  three lamps on the ground aimed up the shaft and two bare ones beside it, none of them with a body, in a ball
  of haze that thins to nothing at 170 m. The frame shows no burning thing there, only its light.
- **City.** No sun. The fog is a deck below the camera, lit from inside by large lamps in `city.blend` (blue-green
  to the right, sodium to the left); above it the air is clear.

## Depth of field

The frames' backgrounds are a little out of focus, most of all the street and the towers. It is the camera's own
depth of field in the render (`camera(..., focus=, fstop=)` in `render_set.py`), not a blur in the comp, so far
lights become discs and what is in front of the focus blurs too. Each shot is focused on its spinner. The sensor
is 24 mm high in both views, so the disc something far off blurs to is the same part of the frame's height in both.

| Shot | Focus | f-stop | Disc at the far distance, upright view |
|---|---|---|---|
| Street | 24.5 m (the near spinner) | 1.0 | about 10 px |
| Towers | 76 m | 1.4 | about 6 px |
| Field | 38 m | 1.6 | about 6 px |

At f/2, f/1.8 and f/2.8 the blur hardly showed beside the frames. The towers at f/1.0 blurred the scaffolding more
than the frame does. The f-stops are far wider than a real lens of that length would give at these distances; they
were set by eye against the frames. The lamps-only render that feeds the flare uses the same camera, so far lights
are blurred in it too and give less glow than they would sharp. The field has a milder amount because its frame's
panels are soft specks. The city has none.

## What was built to match each frame

Each item is something the frame shows and how the set gets it.

**Street (ref_9)**

| The frame | In the set |
|---|---|
| A wet road | `envkit.road`: dark blue-grey asphalt, rough between slick streaks that run along the street, with drag marks, hairline cracks, slab joints and the drain grate where the frame has it. Water stands on most of the road as a mirror (roughness 0.012 to 0.045), in blotches drawn out along the street; what stands out of it is rough dark asphalt. The road carries mirror images of the spinners, the walls and the lamps. Glossy all over, without standing water, it gave a pale sheen with no image in it |
| Grime and small hardware everywhere | eleven kinds of small hardware (`vent_fan`, `vent_hood`, `rail`, `catwalk`, `ladder`, `box_cluster`, `stack`, `dish`, `floodlight`, `pipe_rack`, `heap`) scattered over every wall, 1.5 pieces per metre near the camera, fewer further off; railings on every setback |
| Orange lights up high and far down the street | `modules.practical`: four kinds of small lit fitting that stand off the wall (a wall seen along the street is edge-on, so a flat lamp would not show), about 0.7 per 100 m2 of front on every tier of every building, none within 34 m of the camera; wall lamps and floodlights are orange. They glow in the flare |
| Lines and streaks across the picture | two heavy cables near the camera, 16 more spans across the street at all heights, 15 long diagonal feeders down the fronts; lamp streaks thin and about as long as the frame's |
| The spinners' lamps: orange-red, in rows with separators, reflected in the road | the lamp panes, tint and level above |
| A grey, matte spinner with dull windscreens | the paint and glass overrides above |
| Strong shadows, a cream sky, cool shade | the light above; a cool grade with some contrast |
| Grain | film grain as the comp's last step, with a no-grain picture kept beside it |

**Towers (ref_10)**

| The frame | In the set |
|---|---|
| The spinner heading for the towers | rear square to the camera, level, 76 m out |
| The near tower slim and tall, a second one beside it | the near tower is 38 m wide and 189 m to the top of its dome at 1400 m, with an arm on its left side at 66 m; the second stands 103 m right of the axis |
| Dense scaffolding with many points of light | `megastructures.clutter`: hung scaffold cages, jutting decks, pipe runs, ladders, jibs and poles on every section; the clad body set well inside the frame; small warm lamps (1,140 of them) and small lit panels |
| Mist at the towers' feet | three nested boxes of mist on the flat, thickening with distance (above) |
| A black, greenish ground | near-black green ground that hardly mirrors the sky, seen through clear air under the haze's floor; a slight blue-green lift in the grade |
| Stark red on the ground | red smears and speckles in the ground's material in two places measured from the frame (380 to 620 m out and 15 to 35 m left of the axis; 340 to 440 m out and 0 to 20 m right). Only their placement and look are matched |
| Tail lamps orange-yellow with a thin red streak | lamp tint and level for this shot, a short thin streak |
| Grain | as the street |

**Field (ref_11)**

| The frame | In the set |
|---|---|
| Panels in concentric circles round the tower, as sparse glints | rings 13 m apart round the tower from 80 m to 1.9 km, a ring left out here and there, thinning to stragglers in the near third of the frame; 264,110 panels of 4 by 2.6 m, nearly flat, leaning towards the camera, one in three clean enough to show the sky. All of them bright made a white carpet |
| Panels and land going on beyond the tower | panel rings on to 10 km inside the camera's view; the land carried to 60 km; thin haze. Panels that leant away from the camera showed their dark side |
| Undulating, varied land | broad swells (120 m over 1.7 km), ridges with folds between them (75 m over 1.1 km) and smaller rises (60 m over 520 m, 20 m over 180 m); panels are left off steep ground and bare patches, so the land breaks the rings up. There are no straight tracks: the frame has no straight road |
| A slim tapered tower with light at its foot | 13.5 m across at mid height for 163 m, flared at the foot; five lamps with no body in a ball of haze (above), not emissive blocks, which showed as blocks |
| A second tower on the horizon | its foot is at the horizon in the frame, so it stands 25 km off and 400 m tall here |
| A very dark picture under a red sunset | near-black dull ground, low exposure, the red band, red sun and red haze above |
| Deep red tail lamps with a thin red streak | deep red panes with a small brighter core; the flare's threshold sits just over the roof panes, so only those cores streak: thin, red, short |
| Yellow from the cabin, a dark car | the cabin light and paint overrides above |
| Grain | as the street |

**City (ref_12)** has the look only: night, orange fog to the left and blue-green to the right, lit slab towers
with fins and window rows, two spinners with red streaks. It was not taken further than the first finals.

## Cost

34 farm runs on 2026-11-27 for the stills, about **$3.50** in all by the farm client's estimates (`farm_spend.log`).

| Part | Runs | About |
|---|---|---|
| Building and first finals | 15 (one failed at upload, no charge) | $1.27 |
| Second pass on street, towers and field | 13 | $1.18 |
| Third pass on the same three (two tests of all three, one set of finals) | 3 | $0.56 |
| Depth of field (one test of all three, one set of finals, the towers' finals again) | 3 | $0.49 |

One set at final quality (two views, 512 samples, each rendered twice for the flare) is $0.06 to $0.09; a 64-sample
test of one set is $0.05. Workers are RTX 5090 at $2.50 an hour. The figures are the client's estimates, not a bill.
The animation's costs are in `ANIMATION.md`.

## What matches, what does not

Judged by eye from `renders/final/cmp_<set>.jpg`, the render beside its frame.

**Street (ref_9): finished.** Matches: the camera and the canyon's proportions, both spinners where the frame has
them, a dark left wall and a hazy right one under a cream sky, cables at many heights, orange lights dotted up
both fronts into the haze, a dark wet road mirroring the spinners and their lamps, the drain grate lower right, a
far end of the street out of focus, lamps in rows of blocks (outer pair pale orange with a white-hot top and a
thin blue-white streak, middle pair deep orange-red), dull windscreens, grain. Does not match: the picture is
still nearer one sepia than the frame, whose right-hand buildings are green and whose road is blue-black; the
lamps' reflections on the road are short broken glints where the frame has two long orange smears; the water
lies in large flat sheets with sharp edges, the frame's wet is finer and more scuffed; the buildings are plainer
and repeat more than the frame's; the far end shows a viaduct where the frame is white haze; the frame's soft
milky glow round the lamps is weaker here.

**Towers (ref_10): finished.** Matches: the spinner rear-on, level, at the frame's size and place; the near
tower's width, height and position; open scaffolding with ragged edges and many bright points of light, a little
out of focus; thick orange air; a dark ground under a dark blue-green mist that takes the towers' feet; dim red on
the near ground; orange-red tail lamps with a thin red streak that dies out; grain. Does not match: the near
ground at the bottom of the frame is brown where the frame's is black-green, and its red is fainter and more
smeared than the frame's; the mist's top is a flatter band than the frame's; the frame's towers are still denser,
with drums and tanks; the towers are more veiled than the frame's near tower; the sky is a little duller.

**Field (ref_11): finished.** Matches: the composition, a dark picture under a red band, the slim tower with warm
light at its foot and on its lower shaft, rings of pale panels broken up by the land and going on to the horizon,
ridges beyond the tower, the far tower at the top left, bare near ground, a dark car, deep red tail bars with a
thin red streak, two yellow patches on the roof, grain. Does not match: the ground is redder than the frame's
brown-black and its rolling shows less; the panels are whiter, tidier and more evenly bright than the frame's dim
warm specks, and the far rings read as drawn circles; the sky band is redder and brighter than the frame's; the
roof patches are flat panes, not a lit cabin under glass.

**City (ref_12): partial.** Matches: night, orange fog to the left and blue-green to the right, lit slab towers,
two spinners with red streaks. Does not match: the towers' layout only loosely follows the frame, and the first
spinner's streak is fainter than the second's. Only the wide view was rendered.

## Not verified

- Every distance and size rests on an assumed field of view and camera height per frame (`FRAMES.md`); only the
  street has the spinner close enough to measure against.
- The renders were only compared with the frames by eye; nothing was measured between them.
- The farm client reported two different upload hashes for the spinner bundle on one day's runs while
  `spinner_baked.blend` kept the same timestamp. The pack step may not be byte-stable; not looked into.
- The stills were rendered on 2026-11-27. The spinner has been rebuilt since (its belly has the four lift openings
  of `ANIMATION.md`), and the stills were not rendered again. `bash farm.sh final street towers city field` packs
  it again and renders again.
- The street's finals are the farm's EXRs composited again locally with the stronger glow (`recomp.py`); the other
  sets' finals are as the farm wrote them.
- The yellow patches in the field frame: whether they are a lit cabin under a glass roof or lamps on the roof. If
  the former, the spinner model lacks a glass roof.
- The city shot got none of the later passes (no grain, no depth of field, no changes after the first finals).
- The far tower's distance and height in the field (25 km, 400 m): only its direction, its apparent height and
  its foot being at the horizon come from the frame.
