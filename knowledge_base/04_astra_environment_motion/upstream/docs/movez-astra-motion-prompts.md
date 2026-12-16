# Astra 6.3 Motion Playbook — All 12 Prompts

Source: https://movez-astra-motion.vercel.app/

## 01. Test the motion pipeline (`#setup`)

```text
Use $astra-motion-video. Before we design anything, prove the pipeline.
1. List the tools you can run here: blender, python3 (+numpy, pillow), node, ffmpeg, ffprobe. Tell me what is missing and how you'd install it. Install nothing yet.
2. Make a 5-second 1920x1080 test at 24 fps: a grey cube rotating once on a floor with one soft light. Use the tool that fits best (Blender if available, otherwise Three.js or Python).
3. Encode it with FFmpeg (H.264, yuv420p, +faststart), then decode it with ffprobe and report duration, frame count, fps and resolution.
4. Save the scene file, the script and the MP4 in /test. Show me frame 1 and frame 60 as stills.
```

## 02. Write the five-block brief (`#brief`)

```text
Use $astra-motion-video. Help me turn this idea into a five-block brief: [one sentence idea].
Write it as:
STAGE: one specific place at one specific moment, 10+ props at walking height and the wear on each.
MATERIALS: which surfaces are mirror-like, which are matte, and what light makes the difference visible.
LIGHT: time of day, key direction, sky colours, practical lights and their colour temperature, haze.
CAMERA: eye height, lens, movement, exposure, grain. Duration, fps and aspect for the final video.
WORKFLOW: run it, capture named angles, compare, fix the biggest mismatch, repeat. Sub-agents allowed by layer.
Finish with: no placeholders, no pre-rendered backgrounds, no fake gameplay, measure performance.
Ask me at most three questions if something important is missing.
```

## 03. Find the change (`#concept`)

```text
Use $astra-motion-video. Here is my brief: [paste]. Pitch me five concepts for a [duration]-second video.
For each: the opening frame, the one thing that changes, the final frame, and why someone would watch to the end.
Include at least one craft reveal (final -> clay -> wireframe), one time or season switch and one scale reveal.
Recommend one and say what it costs in render time compared with the others.
```

## 04. Build the reference board (`#references`)

```text
Use $astra-motion-video. Make a reference board for this brief: [paste].
1. Generate (or collect, if I attached them) 4 images: LIGHT, MATERIALS, COMPOSITION, DETAIL. Give each a one-line note on what to copy from it and what to ignore.
2. Write the 5 camera angles we will compare against during look-dev, with lens and height.
3. Save everything in /refs with a README. Only use images I own, generated images, or ones with a clear licence, and record the source of each.
```

## 05. Cut the animatic to music (`#storyboard`)

```text
Use $astra-motion-video in storyboard mode. Concept: [paste]. Music: [attached file, or "none yet, use a 100 bpm click"].
1. Write a shot list with names (S01_...), duration, camera, action and the frame number of each key pose.
2. Block each shot with simple shapes in the real scene scale and render one still per shot.
3. Cut the stills to the music into an animatic MP4 with shot names burned in the corner.
4. Tell me where the reveal lands in seconds and what you would cut if we need 15% shorter. Do not render anything final.
```

## 06. Build it in parallel layers (`#build`)

```text
Use $astra-motion-video. Build the scene from our brief and animatic.
Split the work into sub-agents: (1) renderer, sky and post, (2) architecture and ground, (3) props at walking height, (4) original textures and roughness maps. You own the main scene and merge their work.
No external assets unless I approve them; log every generated or downloaded asset with its source and licence in ASSETS.md.
When the first full pass runs, capture our 5 reference angles and show them to me next to the targets.
```

## 07. Run a look-dev round (`#lookdev`)

```text
Use $astra-motion-video. Run one look-dev round on the current scene.
1. Capture our 5 named angles, ungraded and graded.
2. For each, list the 3 biggest differences from the reference: exposure, colour temperature, roughness contrast, scale, floating or intersecting objects.
3. Fix the single biggest problem across all angles, re-capture and show before/after side by side.
4. Report the frame rate at 1080p and what the fix cost in performance.
```

## 08. Direct the camera (`#camera`)

```text
Use $astra-motion-video. Direct the camera for [shot names].
For each shot write: the event it follows, start and end position, lens, speed curve and where the eye rests.
If it loops: N = [seconds] x [fps]; author frame N+1, export 1..N, and show me frame 1 next to frame N+1 with a list of any differences.
Render a low-res motion test of the camera alone (proxy geometry is fine) and check the subject's silhouette at 360px wide.
```

## 09. Build the motion-graphics pass (`#graphics`)

```text
Use $astra-motion-video. Build a [duration]-second 1920x1080 25 fps motion-graphics film where Python draws every frame and FFmpeg encodes.
Put every word, colour and timing cue in scene.json. Beats: [list beats with seconds].
Use my real UI screenshots from /media and my fonts from /fonts; keep all text editable.
Before the full render, export preview stills at frames [list] and wait for my OK.
Deliver the MP4, scene.json, the script and the exact command to re-render.
```

## 10. Apply a round of notes (`#revisions`)

```text
Use $astra-motion-video in fine-tune mode. Current version: [attached file or path]. Notes:
- [shot name or timecode]: [problem]. Keep: [what must not change].
- ...
For each note, tell me what you will change and whether it needs a re-render. Change only what the notes ask for.
Save the result as a new version (v[n+1]), keep v[n] untouched, and send me a changelog with timecodes.
```

## 11. Design and mix the sound (`#sound`)

```text
Use $astra-motion-video. Design the sound for [file].
1. Make a cue list: timecode, on-screen action, sound, source (synthesized or file + licence), length.
2. Synthesize what you can in code; use only CC0 or my own files for the rest.
3. Keep music, ambience and effects on separate stems and mix around the moment that matters most.
4. Export the mix, the stems and the cue list, and tell me which cues you'd cut first if it feels busy.
```

## 12. Check, export and hand over (`#export`)

```text
Use $astra-motion-video. Finalize [master file].
1. ffprobe the master and report duration, frames, fps, resolution, audio; show the first and last frames.
2. Export 1920x1080, 1080x1350 and 1080x1920 versions with safe crops (no text cut off).
3. Make a 10-second breakdown of the hero moment: final -> clay -> wireframe -> final, synced to the music.
4. Put the masters, project files, prompts used, ASSETS.md and a one-line credit in /delivery and list what was measured vs only eyeballed.
```
