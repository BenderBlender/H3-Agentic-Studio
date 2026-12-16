# How to Make Motion Videos with Astra 6.3 — Playbook (@0xMovez)

- Source: https://movez-astra-motion.vercel.app/#setup
- Author: @0xMovez
- Reference post: https://x.com/0xMovez/status/2132862813362131384

## Intro

this week my timeline filled up with things nobody used to make alone: a rain-soaked Tokyo alley in 33 minutes, a Kowloon Walled City film where even the music is code, an open-world racer from two prompts. all of them made with Astra 6.3, mostly without a video model.

i went through the posts, the replies and the repos behind them and wrote down the jobs they hand to the agent. that became the 12 chapters below, each with a prompt you can paste.

the short version: get five seconds rendering first, write the brief like a location scout, put stills on the music before anything moves, and steer every round like an editor. the agent does the building; you keep the taste.

pick a mode at the top and paste the skill into Astra with your brief. "storyboard first" is the one to use before you spend hours of renders or credits on generations.

## Chapters

### 01. The setup — prove the pipeline in five seconds.
*Anchor:* `#setup`

before you describe a single neon sign, make the agent render five seconds of anything. a grey cube turning on a floor, encoded to MP4, played back. if that loop works, every later problem is a creative one.

open a project folder in an Astra workspace (Codex or ChatGPT with file access) that can read and write files and run commands. the usual kit is Blender for shots and loops, Node with Three.js for walkable scenes, Python with NumPy for frame-by-frame graphics, and FFmpeg plus ffprobe for every export.

ask it to list what is installed and what is missing before it installs anything. then ask it to prove the round trip: script in, frames out, video encoded, file decoded and checked. the first time a render silently comes out black, you will be glad it was a five-second cube and not a forty-minute city.

**Examples in this chapter:**
- **@AmirMushich** (Blender cinematic loops skill, 18s): the Blender loops skill asks for a low-res motion test before any final render — [Post](https://x.com/AmirMushich/status/2132582651802628355) | [Video](https://video.twimg.com/amplify_video/2132575590779588609/vid/avc1/1280x720/WSAux7StIcY62k1I.mp4?tag=29)

**Prompt 01 — Test the motion pipeline:**

```text
Use $astra-motion-video. Before we design anything, prove the pipeline.
1. List the tools you can run here: blender, python3 (+numpy, pillow), node, ffmpeg, ffprobe. Tell me what is missing and how you'd install it. Install nothing yet.
2. Make a 5-second 1920x1080 test at 24 fps: a grey cube rotating once on a floor with one soft light. Use the tool that fits best (Blender if available, otherwise Three.js or Python).
3. Encode it with FFmpeg (H.264, yuv420p, +faststart), then decode it with ffprobe and report duration, frame count, fps and resolution.
4. Save the scene file, the script and the MP4 in /test. Show me frame 1 and frame 60 as stills.
```

### 02. The brief — one place, one moment, one strange thing.
*Anchor:* `#brief`

the strongest prompts in this collection all read like a location scout's notes. not "a cool city" but a narrow lane right after rain, two-storey houses, block walls, a tangle of wires overhead and one car waiting at the far bend with its headlights on.

write the brief in five blocks: the stage, the materials, the light, the camera, and the way of working. list at least ten props at walking height and say how each one is worn: rust, moss, cracked asphalt, peeling paint. say which surfaces are mirrors and which are matte, because that contrast is what makes a frame read as real.

end with the quality bar in plain words. no placeholders, no pre-rendered backgrounds, no fake gameplay. measure the frame rate and report it. the agent will hold itself to whatever you write last.

**Examples in this chapter:**
- **@norio** (Rain-soaked Tokyo alley at magic hour, 20s): @norio published a five-block brief like this one with the post: 33 minutes, one prompt — [Post](https://x.com/norio/status/2132064425373016086) | [Video](https://video.twimg.com/amplify_video/2132063135528067072/vid/avc1/1280x720/9bQvX1YKnyF4uxJ-.mp4?tag=29)
- **@norio** (Enoden railway crossing by the sea, 20s): the same structure, a new location and one reference photo — [Post](https://x.com/norio/status/2132485780388073814) | [Video](https://video.twimg.com/amplify_video/2132484983600414721/vid/avc1/1280x720/LujO_URcNS56Es-8.mp4?tag=29)

**Prompt 02 — Write the five-block brief:**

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

### 03. The concept — give the camera something to discover.
*Anchor:* `#concept`

a beautiful place is a wallpaper. a beautiful place where something changes is a video. decide what the viewer will see in the last seconds that they could not see in the first.

it can be a reveal of the craft itself: a perfectly lit street that turns out to be grey clay and wireframe. it can be a switch: press one key and the same station is a hundred years older. it can be scale: the camera rises and the alley you walked through is one of a thousand in the block.

write the change as one sentence and put it in the brief. then every other choice (light, lens, pace) has a job: set up that moment and get out of its way.

**Examples in this chapter:**
- **@mizugame_22** (Kowloon Walled City, 1987, 50s): Kowloon, 1987: fourteen cuts in Blender, ending on a moment that shows it is all CG — [Post](https://x.com/mizugame_22/status/2131902869825888407) | [Video](https://video.twimg.com/amplify_video/2131900784879296512/vid/avc1/1280x720/UCCl2OCyWnuWvaVK.mp4?tag=29)
- **@norio** (Kōenji Station, 2026 / 2126, 48s): Kōenji Station: one key jumps the platform from 2026 to 2126 — [Post](https://x.com/norio/status/2131837319884013804) | [Video](https://video.twimg.com/amplify_video/2131836857478742016/vid/avc1/1280x720/igB7kMhw_L7DDrL2.mp4?tag=29)

**Prompt 03 — Find the change:**

```text
Use $astra-motion-video. Here is my brief: [paste]. Pitch me five concepts for a [duration]-second video.
For each: the opening frame, the one thing that changes, the final frame, and why someone would watch to the end.
Include at least one craft reveal (final -> clay -> wireframe), one time or season switch and one scale reveal.
Recommend one and say what it costs in render time compared with the others.
```

### 04. References — make a visual target before code.
*Anchor:* `#references`

agents are excellent at closing a gap they can see. so show them the target. attach the photo of the real crossing. or ask Astra to generate an original concept frame first, then build until the real-time capture matches it.

give every reference one job. one image for the light, one for the materials, one for the composition. if you drop five images with no notes, the agent averages them into mush.

keep the references in the repo with a short note next to each, and make the comparison part of the loop: capture from the same angle, put both side by side, list the three biggest differences.

**Examples in this chapter:**
- **@max7dev** (Abandoned rail terminal, reclaimed by nature, 20s): the brief asked for an original visual target first, then gameplay captures compared against it — [Post](https://x.com/max7dev/status/2131820088084906209) | [Video](https://video.twimg.com/amplify_video/2131813452133834752/vid/avc1/1280x720/XqKZ5-Wc0ag0ig_G.mp4?tag=29)

**Prompt 04 — Build the reference board:**

```text
Use $astra-motion-video. Make a reference board for this brief: [paste].
1. Generate (or collect, if I attached them) 4 images: LIGHT, MATERIALS, COMPOSITION, DETAIL. Give each a one-line note on what to copy from it and what to ignore.
2. Write the 5 camera angles we will compare against during look-dev, with lens and height.
3. Save everything in /refs with a README. Only use images I own, generated images, or ones with a clear licence, and record the source of each.
```

### 05. The storyboard — put the stills on the beat.
*Anchor:* `#storyboard`

before anything moves, watch the video as stills. block the scene with simple shapes, render one frame per shot and cut them on the actual music. it costs minutes and it tells you whether the reveal lands at second 12 or drags to second 20.

map every key pose, reveal and resting point to a frame number. name every shot (S01_alley_wide, S02_puddle_close) and keep the names from the board to the final edit, so a note like "S04 is too long" means one thing.

this is the place to change your mind. a new camera angle here costs one still. after look-dev it costs a night of rendering.

**Examples in this chapter:**
- **@AmirMushich** (Anime game builder skill, 41s): the anime builder skill insists on the first playable camera frame before the neighbourhood grows — [Post](https://x.com/AmirMushich/status/2132567097574359326) | [Video](https://video.twimg.com/amplify_video/2132564444794224640/vid/avc1/1196x720/g_kEpZoJvmDU03GK.mp4?tag=29)

**Prompt 05 — Cut the animatic to music:**

```text
Use $astra-motion-video in storyboard mode. Concept: [paste]. Music: [attached file, or "none yet, use a 100 bpm click"].
1. Write a shot list with names (S01_...), duration, camera, action and the frame number of each key pose.
2. Block each shot with simple shapes in the real scene scale and render one still per shot.
3. Cut the stills to the music into an animatic MP4 with shot names burned in the corner.
4. Tell me where the reveal lands in seconds and what you would cut if we need 15% shorter. Do not render anything final.
```

### 06. Building the world — split the world into layers.
*Anchor:* `#build`

big scenes come from many small builds running at once. ask Astra to split the work by layer: the renderer and sky, the architecture, the props, the textures. sub-agents can build each one in parallel while the main agent owns the scene file.

assets can be made entirely in code: procedural buildings, Python scripts that author Blender files, textures generated by an image model and then worn down with noise. for characters, vehicles and rigs, a 3D-generation API saves hours. record every external asset and its licence as you go.

two prompts can go a surprisingly long way. the first builds the thing. the second is a polish pass: replace every placeholder, push density and detail, take as long as needed, no shortcuts.

**Examples in this chapter:**
- **@TokenGremlin** (Cyberpunk open-world racer in two prompts, 47s): @TokenGremlin: two prompts, 1 hour 2 minutes, ten Blender projects generated by script — [Post](https://x.com/TokenGremlin/status/2132062028676112460) | [Video](https://video.twimg.com/amplify_video/2132060914308296704/vid/avc1/1280x720/mqBURlY_DOMUGYcd.mp4?tag=29)
- **@Dimillian** (Afterlight — custom global illumination, 30s): Afterlight: every model in code, textures from an image model, wear added procedurally — [Post](https://x.com/Dimillian/status/2131676819099361417) | [Video](https://video.twimg.com/amplify_video/2131676259318939648/vid/avc1/1280x720/LtcVY__GzWEGW9qk.mp4?tag=29)

**Prompt 06 — Build it in parallel layers:**

```text
Use $astra-motion-video. Build the scene from our brief and animatic.
Split the work into sub-agents: (1) renderer, sky and post, (2) architecture and ground, (3) props at walking height, (4) original textures and roughness maps. You own the main scene and merge their work.
No external assets unless I approve them; log every generated or downloaded asset with its source and licence in ASSETS.md.
When the first full pass runs, capture our 5 reference angles and show them to me next to the targets.
```

### 07. Light & materials — light decides what looks real.
*Anchor:* `#lookdev`

most "CG look" comes from flat roughness and light with no direction. give every surface a reason to read differently: puddles as mirrors next to dry mortar, glossy train paint next to dusty ballast, chrome edges with a bevel to catch a glint.

shape light like a cinematographer: one strong key, a cooler sky fill, warm practicals for contrast, a little haze so light has something to hit. if the engine allows it, bake global illumination offline and combine it with real-time sun and reflections.

then let the agent look. capture the same angles every round, check for blown highlights, crushed shadows, floating objects and wrong scale, fix the biggest problem first. check the ungraded image before adding bloom and grain.

**Examples in this chapter:**
- **@max7dev** (Abandoned rail terminal, reclaimed by nature, 20s): an offline C++ path tracer bakes the GI; real-time sun, SSAO and volumetrics on top — [Post](https://x.com/max7dev/status/2131820088084906209) | [Video](https://video.twimg.com/amplify_video/2131813452133834752/vid/avc1/1280x720/XqKZ5-Wc0ag0ig_G.mp4?tag=29)
- **@norio** (Rain-soaked Tokyo alley at magic hour, 20s): wet asphalt as a mirror against matte walls carries the whole frame — [Post](https://x.com/norio/status/2132064425373016086) | [Video](https://video.twimg.com/amplify_video/2132063135528067072/vid/avc1/1280x720/9bQvX1YKnyF4uxJ-.mp4?tag=29)

**Prompt 07 — Run a look-dev round:**

```text
Use $astra-motion-video. Run one look-dev round on the current scene.
1. Capture our 5 named angles, ungraded and graded.
2. For each, list the 3 biggest differences from the reference: exposure, colour temperature, roughness contrast, scale, floating or intersecting objects.
3. Fix the single biggest problem across all angles, re-capture and show before/after side by side.
4. Report the frame rate at 1080p and what the fix cost in performance.
```

### 08. Camera & motion — every move needs a reason.
*Anchor:* `#camera`

a camera that moves all the time says nothing. couple each move to an event: push in because something is about to change, rise because the scale is the point, hold still so the eye can rest after the reveal.

for a walk-through, sell the body: eye height, a slight head bob, a wide lens, auto exposure catching up as you step out of shade. for a loop, do the maths: N frames = seconds × fps, author one extra frame, export N, and compare the first and the extra frame for position, speed, light and particles.

keep a sharp point of interest even in fast motion. if the subject smears into the background at phone size, change the lens or the pose, not the motion blur.

**Examples in this chapter:**
- **@AmirMushich** (Blender cinematic loops skill, 18s): a looping Blender shot: tracking, wireframe and lighting passes over the same six seconds — [Post](https://x.com/AmirMushich/status/2132582651802628355) | [Video](https://video.twimg.com/amplify_video/2132575590779588609/vid/avc1/1280x720/WSAux7StIcY62k1I.mp4?tag=29)
- **@earthtojake** (Swingverse — painterly rope-swinging city, 30s): swing physics and camera feel took many rounds of specific playtest notes — [Post](https://x.com/earthtojake/status/2131870709098107222) | [Video](https://video.twimg.com/amplify_video/2131869786107748352/vid/avc1/1280x720/dpoPxcD1oezsca3R.mp4?tag=29)

**Prompt 08 — Direct the camera:**

```text
Use $astra-motion-video. Direct the camera for [shot names].
For each shot write: the event it follows, start and end position, lens, speed curve and where the eye rests.
If it loops: N = [seconds] x [fps]; author frame N+1, export 1..N, and show me frame 1 next to frame N+1 with a list of any differences.
Render a low-res motion test of the camera alone (proxy geometry is fine) and check the subject's silhouette at 360px wide.
```

### 09. Motion graphics — type is a layer you can still edit.
*Anchor:* `#graphics`

a launch film is mostly typography, UI and timing. you do not need an editor for it: Python can draw every frame, a small renderer can shade a 3D room, and FFmpeg encodes the result. the whole film becomes a config file and a script.

keep every word in one place (a scene.json) so changing "build" to "create" is an edit, not a re-animation. give the type its own timing cues, and let the background change underneath it as much as you like.

always ask for preview stills of specific frames before the full render. six stills at the beats tell you more than a 30-second encode you have to scrub.

**Repo:** [MaksZeD/motion-remix](https://github.com/MaksZeD/motion-remix) — a 29.48-second motion sequence where Python draws every frame: kinetic type, glass search bar, prints and gradient outro, all driven by scene.json

**Prompt 09 — Build the motion-graphics pass:**

```text
Use $astra-motion-video. Build a [duration]-second 1920x1080 25 fps motion-graphics film where Python draws every frame and FFmpeg encodes.
Put every word, colour and timing cue in scene.json. Beats: [list beats with seconds].
Use my real UI screenshots from /media and my fonts from /fonts; keep all text editable.
Before the full render, export preview stills at frames [list] and wait for my OK.
Deliver the MP4, scene.json, the script and the exact command to re-render.
```

### 10. Revisions — steer it like an editor.
*Anchor:* `#revisions`

almost nothing here was one-shot. the swinging-city game took about 68 prompts over 23 hours, with two restarts. the people who get great results are the ones who play the build and send specific notes.

a good note names the shot, the problem and what must not move: "S06 feels slow, cut 12 frames before the jump, keep the music hit where it is." a weak note is "make it better". ask the agent to say what it can fix with the current material and what needs a new render.

a second model can be a useful critic. have it watch the capture and list problems, then hand that list back to Astra to fix. and keep every approved version, so a bad round can be undone in one step.

**Examples in this chapter:**
- **@earthtojake** (Swingverse — painterly rope-swinging city, 30s): ~68 prompts over 23 hours and two restarts, because a human kept steering — [Post](https://x.com/earthtojake/status/2131870709098107222) | [Video](https://video.twimg.com/amplify_video/2131869786107748352/vid/avc1/1280x720/dpoPxcD1oezsca3R.mp4?tag=29)
- **@oguzsai** (Endless runner in one HTML file, 72s): five iterations; a second model reviewed the gameplay and Astra fixed what it found — [Post](https://x.com/oguzsai/status/2132331944327156138) | [Video](https://video.twimg.com/amplify_video/2132323685864235008/vid/avc1/1280x720/sjbIezrjPZSG9Wqh.mp4?tag=29)

**Prompt 10 — Apply a round of notes:**

```text
Use $astra-motion-video in fine-tune mode. Current version: [attached file or path]. Notes:
- [shot name or timecode]: [problem]. Keep: [what must not change].
- ...
For each note, tell me what you will change and whether it needs a re-render. Change only what the notes ask for.
Save the result as a new version (v[n+1]), keep v[n] untouched, and send me a changelog with timecodes.
```

### 11. Sound design — synthesize the sound in code.
*Anchor:* `#sound`

sound is where a code-made video starts to feel physical. bells, swells, keystrokes, engine hum, rain on metal can all be synthesized in a script, timed to the exact frame of the action that causes them.

when you need real texture, use recordings you are allowed to use (CC0 libraries are fine) and log each file. keep music, ambience and effects on separate tracks so one change never forces a full remix.

then check both ways: watch it muted, the story must still read. watch it with sound, every hit should belong to something you can see.

**Examples in this chapter:**
- **@mizugame_22** (Kowloon Walled City, 1987, 50s): music synthesized in code; street sound built from CC0 recordings — [Post](https://x.com/mizugame_22/status/2131902869825888407) | [Video](https://video.twimg.com/amplify_video/2131900784879296512/vid/avc1/1280x720/UCCl2OCyWnuWvaVK.mp4?tag=29)
- **@TokenGremlin** (Cyberpunk open-world racer in two prompts, 47s): engine, rain, waterfalls and passing trains synthesized in real time — [Post](https://x.com/TokenGremlin/status/2132062028676112460) | [Video](https://video.twimg.com/amplify_video/2132060914308296704/vid/avc1/1280x720/mqBURlY_DOMUGYcd.mp4?tag=29)

**Prompt 11 — Design and mix the sound:**

```text
Use $astra-motion-video. Design the sound for [file].
1. Make a cue list: timecode, on-screen action, sound, source (synthesized or file + licence), length.
2. Synthesize what you can in code; use only CC0 or my own files for the rest.
3. Keep music, ambience and effects on separate stems and mix around the moment that matters most.
4. Export the mix, the stems and the cue list, and tell me which cues you'd cut first if it feels busy.
```

### 12. Final export — ship the master and the breakdown.
*Anchor:* `#export`

decode the exact file you are going to post. check duration, frame count, resolution, fps and audio with ffprobe, and look at the first and last frames. then watch it once on your phone, muted.

export the versions you need: 16:9 for X and YouTube, 4:5 for the feed, 9:16 for vertical. and make the breakdown, because the clay and wireframe passes of the same moment are what people share and ask about.

save the approved master next to the scene files, the prompts you used, the asset log and the credits. next week you will want to change one word.

**Examples in this chapter:**
- **@AmirMushich** (Blender cinematic loops skill, 18s): the same shot as final, geometry, wireframe and lighting passes — [Post](https://x.com/AmirMushich/status/2132582651802628355) | [Video](https://video.twimg.com/amplify_video/2132575590779588609/vid/avc1/1280x720/WSAux7StIcY62k1I.mp4?tag=29)
- **@mizugame_22** (Kowloon Walled City, 1987, 50s): the thread that showed final → clay → wireframe of the same frames — [Post](https://x.com/mizugame_22/status/2131902869825888407) | [Video](https://video.twimg.com/amplify_video/2131900784879296512/vid/avc1/1280x720/UCCl2OCyWnuWvaVK.mp4?tag=29)

**Prompt 12 — Check, export and hand over:**

```text
Use $astra-motion-video. Finalize [master file].
1. ffprobe the master and report duration, frames, fps, resolution, audio; show the first and last frames.
2. Export 1920x1080, 1080x1350 and 1080x1920 versions with safe crops (no text cut off).
3. Make a 10-second breakdown of the hero moment: final -> clay -> wireframe -> final, synced to the music.
4. Put the masters, project files, prompts used, ASSETS.md and a one-line credit in /delivery and list what was measured vs only eyeballed.
```
