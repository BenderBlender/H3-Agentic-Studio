# Blade Runner 2099 spinner: the lift-off

Two police spinners start up on a wet street, lift off on four jets and fly out over the camera: one 18-second shot,
built from nothing. This repository is everything that made it. The car and the street are modelled by Blender
Python, the jets, smoke and litter are a Houdini simulation, the picture is rendered in Cycles, and the sound is
mixed from public-domain recordings.

![The first car in the hover, jets down, smoke over the road](docs/liftoff.jpg)

It was made with an AI-assisted process, in about eight hours of hands-on work: the scripts here were written with
Claude (Fable, in Claude Code) and shaped pass by pass, from the flight paths and the look of the jets to the
balance of the sound.

## What is in here

| Folder | What |
|---|---|
| [`spinner/`](spinner/) | The car: 20 meshes, about 466,000 triangles, a full cabin, doors and pods on real pivots. Built by `build_spinner.py`; baked to texture sets and exported for Houdini. [`NOTES.md`](spinner/NOTES.md) has every command, [`PARTS.md`](spinner/PARTS.md) names the parts. |
| [`spinner/export/spinner_web.glb`](spinner/export/spinner_web.glb) | The finished model, ready to open (43 MB, JPEG maps, Draco geometry). |
| [`environments/`](environments/) | Four sets built by script (street, towers, field, city) and the shots in motion. [`NOTES.md`](environments/NOTES.md) covers the sets, [`ANIMATION.md`](environments/ANIMATION.md) the lift-off shot from the cars' paths to the final frames. |
| [`environments/liftoff/`](environments/liftoff/) | The Houdini side: `build_liftoff.py` builds the network with `hython` (sparse pyro for the jets and the smoke with the hull as a collider, a solver for the litter) and writes VDBs for Blender. |
| [`environments/sound/`](environments/sound/) | The sound: `fetch.mjs` downloads the recordings, `mix_street.mjs` builds the seven-layer mix with ffmpeg. [`CREDITS.md`](environments/sound/CREDITS.md) lists every recording. |
| [`environments/bts/`](environments/bts/), [`bts_spinner/`](environments/bts_spinner/) | The making-of films: studio views of the paths, the simulation layer by layer, the picture step by step. |

![The simulation on its own: jets, smoke and litter around the two cars](docs/simulation.jpg)

## Running it

You need Blender 5.2, Houdini 22 (for the simulation and the Houdini checks), ffmpeg and Node. Each notes file gives
its commands in order; the short version for the car is in [`spinner/NOTES.md`](spinner/NOTES.md#running-it) and for
the shot in [`environments/ANIMATION.md`](environments/ANIMATION.md#how-to-render).

Three things to know first:

- **Renders went to a cloud GPU farm.** The `farm.sh` scripts write a list of independent headless Blender jobs and
  hand it to a farm client through [`farm_run.sh`](farm_run.sh). The client is not part of this repository: copy
  `local.example.sh` to `local.sh` and point it at yours, or run the jobs in the spec yourself, one Blender command
  line each.
- **Two helpers live in sibling repositories:** [AnyWreck](https://github.com/apekshik/anywreck) ages the cabin
  (`spinner/wear.sh`) and [AnyScene](https://github.com/apekshik/anyscene) packs a scene for the farm. `local.sh`
  says where they are. The method the car follows is written up in
  [AnyMachine's `PIPELINE.md`](https://github.com/apekshik/anymachine/blob/main/PIPELINE.md).
- **Heavy and borrowed files are not here:** render frames, simulation caches, texture bakes and videos are rebuilt
  by the scripts; the recordings are downloaded by `fetch.mjs`; the reference stills the car was modelled from are
  not ours to pass on. The making-of scripts need those rendered frames in place, as their notes say.

## What it cost

About $125 of cloud GPU time for the car's texture bakes and every test, preview and final render of the shot, on
RTX 5090 workers. The making-of renders were about $23 more.

## Licence and credit

MIT for the code and the model, see [`LICENSE`](LICENSE). The recordings in the mix are public domain (CC0), from
freesound.org.

This is a fan project. Blade Runner 2099 and its designs belong to their owners; no footage, stills or sound from
the series is in this repository.
