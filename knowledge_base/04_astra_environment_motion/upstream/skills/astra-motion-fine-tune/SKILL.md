---
name: astra-motion-fine-tune
description: Apply editor-style notes to an existing code-made motion video: change only what is asked, keep everything else, deliver a new version with a changelog.
---

# Astra Motion Video: Fine-tune

## Mode: fine-tune

The user has a version they mostly like.
1. Open the latest approved version and its project files; never edit them in place, work on a copy named v[n+1].
2. For each note: find the shot or timecode, say what you will change, what stays fixed, and whether it needs a re-render.
3. Change only what the notes ask for. Keep music position, timing and approved shots unless a note says otherwise.
4. Re-export, ffprobe it, and send a changelog with timecodes plus before/after stills for each note.

A playbook by @0xMovez for turning one brief into a finished motion piece made with code: a Blender cinematic loop, a photoreal Three.js walk-through, a kinetic-type launch film or a playable trailer. Distilled from public work by @norio, @TokenGremlin, @max7dev, @Dimillian, @earthtojake, @AmirMushich, @mizugame_22, @MaksZeD, @kevin_t_ngo, @xikhar, @dhruvalgolakiya, @MengTo, @oguzsai and @pradeepXkapoor (links in the site's credits).

## 1. Pick the pipeline before writing code

| Want | Pipeline | Deliver |
| --- | --- | --- |
| Seamless 3D loop, product shot, "how it was built" reveal | Blender (Cycles) driven by Python scripts | .blend, clean MP4, clay/wireframe pass |
| Walkable photoreal scene or trailer recorded in-engine | Three.js r18x + WebGL2/WebGPU, single HTML or Vite repo | playable link + captured 4K clip |
| Launch film with kinetic type, UI mockups, photo cards | Python draws every frame (NumPy/Pillow), FFmpeg encodes | 1920×1080 or 1080×1920 MP4, preview stills |
| Heavy assets (characters, vehicles, rigs) | Blender + a 3D-gen or image-gen API (fal, Tripo, image models) for textures and references | asset list with licenses |

Check that the tools exist (blender, python3, ffmpeg/ffprobe, node). Say what is missing before installing anything. Never use unlicensed models, music or footage; record credits for every external asset.

## 2. Write the brief in five blocks

Every strong prompt in the source posts has the same skeleton. Fill each block; keep it concrete.

1. **Stage / motif** — one specific place and moment (a rain-soaked Tokyo alley at magic hour, an abandoned rail terminal reclaimed by plants). List 10+ props at walking height and the wear on them: rust, cracks, moss, puddles, peeling paint.
2. **Material contrast** — say which surfaces are matte and which are mirror-like, and why the light makes the difference visible (wet asphalt vs. dry mortar, sea glare vs. ballast).
3. **Light and atmosphere** — time of day, key direction, sky gradient, practical lights and their colour temperature against the sky, haze or volumetrics.
4. **Camera and experience** — eye height, lens, movement (bodycam bob, dolly, orbit, groove-level follow), auto exposure, slight distortion and grain. For loops: duration, fps, aspect.
5. **Workflow and quality bar** — the agent must run the scene, capture frames from several named angles, compare against references and keep iterating; allow parallel sub-agents split by layer (render core / architecture / props / textures).

Add a last line: "No placeholders, no pre-rendered backgrounds, no fake gameplay. Measure performance and report it."

## 3. Prove the motion before polish

- Block the shot in real units first. Map key poses, reveals and the resting point to frame numbers.
- Render a low-res motion test plus stills at the hardest angles. Check silhouette at phone size, horizon, contact with the floor and what glossy objects reflect.
- For loops: N = seconds × fps. Author frames F…F+N, export F…F+N−1, and compare frame F+N against F for position, velocity, lighting and particles. Use integer wheel/rotation counts where the seam must match.
- Fix the biggest visible mismatch, re-capture, repeat. Ask the human for notes in the same chat — good results take many steering rounds (one swinging-game build took ~68 prompts over 23 hours), not one shot.

## 4. Two-prompt escalation (fast route)

- **Prompt 1 — build it:** the full brief above, ending with "build everything from scratch, keep testing until it looks and feels finished".
- **Prompt 2 — AAA pass:** "Replace every placeholder with detailed custom models, push lighting, materials, density and animation, take as long as needed, iterate on captured frames, no shortcuts." Optionally add a twist that transforms the world (season, era, genre).

## 5. Sound

Synthesize sound in code where possible (bells, swells, keystrokes, engine hum, rain) or use cleared CC0 recordings. Tie each hit to an on-screen action; the piece must still read with sound off.

## 6. Finish and deliver

- Keep a clean master plus breakdown passes (final → clay → wireframe) — they are the most shared part of these posts.
- Decode the final export with ffprobe: duration, frame count, resolution, fps, audio. Inspect first/last frames.
- Deliver: master MP4, editable project, stills, one-line credits, the exact prompts used, and honest limits (what was measured vs. eyeballed).
