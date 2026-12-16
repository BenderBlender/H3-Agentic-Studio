# Astra 6.3 Motion Playbook — 17 Examples & 6 Open-Source Repos

Source: https://movez-astra-motion.vercel.app/#gallery

## Open-Source Repos

- **[MaksZeD/motion-remix](https://github.com/MaksZeD/motion-remix)**: Python draws every frame of a 29-second launch-style edit (kinetic type, glass search bar, prints, gradient outro); a small C++ renderer and FFmpeg export 1080p. Edit scene.json, drop photos in media/, run film.py.
- **[amirmushichge/blender-cinematic-loops](https://github.com/amirmushichge/blender-cinematic-loops)**: Direct, render and break down seamless Blender loops.
- **[amirmushichge/anime-game-builder](https://github.com/amirmushichge/anime-game-builder)**: Art direction and playtest workflow for 3D anime towns.
- **[norio/tokyo-platform](https://github.com/norio/tokyo-platform)**: Walkable Kōenji Station in Three.js, 2026 and 2126.
- **[earthtojake/2.5d](https://github.com/earthtojake/2.5d)**: Swingverse: painterly open-world swinging in Three.js.
- **[pradeepxkapoor/above-the-forgotten-kingdom](https://github.com/pradeepxkapoor/above-the-forgotten-kingdom)**: Dragon flight game in C# + Direct3D.

## Community Examples (17)

### 01. Rain-soaked Tokyo alley at magic hour (`@norio`)
- **Category:** `three` | **Stack:** `Three.js · HDR GI · Astra 6.3 (max)` | **Time:** `33 min` | **Duration:** `20s`
- **Summary:** A walkable first-person alley after rain: wet asphalt mirrors the sky, warm windows fight a cold blue hour. The author published the full prompt with the post.
- **Original post:** https://x.com/norio/status/2132064425373016086
- **Video:** https://video.twimg.com/amplify_video/2132063135528067072/vid/avc1/1280x720/9bQvX1YKnyF4uxJ-.mp4?tag=29
- **Extra links:** [Full prompt (Japanese) on X](https://x.com/norio/status/2132064425373016086)
- **Prompt recipe:**
  - Stage: a narrow residential lane after rain, old two-storey houses, block walls, utility poles with tangled wires, potted plants, AC units, gutters, one car with headlights at the far bend.
  - Wear: cracked asphalt, rain streaks, moss, weathering; strong contrast between mirror-like puddles and matte dry surfaces.
  - Light: golden hour turning to blue hour, sculpted cumulus clouds, retro street lamps and warm window spill reflected in the puddles.
  - Camera: bodycam walk at eye height, head bob, wide lens, auto exposure, slight distortion and film grain.
  - Workflow: fetch references, run the scene, screenshot from several angles, fix scale/exposure/floating objects, split work across sub-agents (renderer+sky, architecture, props, textures).

### 02. Enoden railway crossing by the sea (`@norio`)
- **Category:** `three` | **Stack:** `Three.js · HDR GI · reference photo` | **Time:** `38 min` | **Duration:** `20s`
- **Summary:** Same five-block prompt, new location: a famous seaside level crossing at golden hour, with a reference photo attached.
- **Original post:** https://x.com/norio/status/2132485780388073814
- **Video:** https://video.twimg.com/amplify_video/2132484983600414721/vid/avc1/1280x720/LujO_URcNS56Es-8.mp4?tag=29
- **Extra links:** [Full prompt (Japanese) on X](https://x.com/norio/status/2132485780388073814)
- **Prompt recipe:**
  - Stage: a slope down to a single-track railway crossing, a coastal highway and the sea with an island on the horizon.
  - Detail: crossing gates and flashing signals, ballast, overhead wires, guardrails, convex mirrors, road markings, a retro green-and-cream train passing.
  - Wear: salt rust on metal, worn paint, concrete streaks and moss; matte ballast vs. glittering sea and glossy train paint.
  - Light: low backlit sun over the bay, specular sparkle on waves, long shadows, light sea haze, red signal lamps vs. warm sun.
  - Camera + workflow: bodycam walk; capture named angles (classic hilltop view, close to the crossing, sea side) and iterate until it matches the reference.

### 03. Kōenji Station, 2026 / 2126 (`@norio`)
- **Category:** `three` | **Stack:** `Three.js · Vite · open source` | **Time:** `~40 min first pass` | **Duration:** `48s`
- **Summary:** A platform you can walk at sunset, then press T to jump a century ahead. Playable in the browser, source on GitHub.
- **Original post:** https://x.com/norio/status/2131837319884013804
- **Video:** https://video.twimg.com/amplify_video/2131836857478742016/vid/avc1/1280x720/igB7kMhw_L7DDrL2.mp4?tag=29
- **Extra links:** [Play the demo](https://norio.github.io/tokyo-platform/), [GitHub: norio/tokyo-platform](https://github.com/norio/tokyo-platform)
- **Prompt recipe:**
  - One location, two eras: build the present-day station first, then a future version toggled by a key.
  - Ship it as a repo with CC0 asset credits and a live demo link.
  - Use screen-space vs. planar reflections as a switchable quality option.

### 04. Abandoned rail terminal, reclaimed by nature (`@max7dev`)
- **Category:** `three` | **Stack:** `Three.js r185 · custom engine · Devin + Astra 6.3` | **Time:** `60 fps @1080p` | **Duration:** `20s`
- **Summary:** A photoreal first-person terminal with baked GI from a custom C++ path tracer. The full prompt is in the replies.
- **Original post:** https://x.com/max7dev/status/2131820088084906209
- **Video:** https://video.twimg.com/amplify_video/2131813452133834752/vid/avc1/1280x720/XqKZ5-Wc0ag0ig_G.mp4?tag=29
- **Extra links:** [Prompt in the replies](https://x.com/max7dev/status/2131824568675213817)
- **Prompt recipe:**
  - Art direction: a lonely post-human railway terminal, morning sun through broken glass, overgrown plants, rusted trains, wet floors, floating dust.
  - Tech: Three.js + WebGL2 as a base for a custom engine; seeded procedural geometry, batching, worker-based debris.
  - Lighting: offline C++ path tracer bakes lightmaps and volumetric probes; mix with real-time sun, soft shadows, SSAO, volumetrics, planar reflections, TAA, bloom, grading.
  - Production: generate a visual target first, build in layers, capture gameplay at eye height, compare and iterate; measure real FPS.
  - Deliver: documented repo, reproducible pipelines, tests and a 20-second 4K trailer. No pre-rendered backgrounds or fake gameplay.

### 05. Afterlight — custom global illumination (`@Dimillian`)
- **Category:** `three` | **Stack:** `three.js base · C++ GI · GLSL BRDF` | **Time:** `3 h persistent job` | **Duration:** `30s`
- **Summary:** Started as a clean-room GI experiment and grew into a full browser demo. Textures generated by an image model, then worn and noised in code; every model built in code.
- **Original post:** https://x.com/Dimillian/status/2131676819099361417
- **Video:** https://video.twimg.com/amplify_video/2131676259318939648/vid/avc1/1280x720/LtcVY__GzWEGW9qk.mp4?tag=29
- **Extra links:** [Try Afterlight](https://afterlight-piscine-des-ormes.openai.chatgpt.site/)
- **Prompt recipe:**
  - Ask for a clean-room implementation of one hard rendering feature (multi-bounce diffuse GI) and let it grow.
  - Generate texture maps with an image model, then add wear and noise procedurally.
  - Steer a long persistent run with short notes about detail and effects.

### 06. Cyberpunk open-world racer in two prompts (`@TokenGremlin`)
- **Category:** `game` | **Stack:** `Blender + Three.js + WebGPU · single 9.99 MB HTML` | **Time:** `1 h 2 min` | **Duration:** `47s`
- **Summary:** Prompt 1 builds an open-world racer; prompt 2 is an all-out polish pass that turns the city cyberpunk. Both prompts are in the replies.
- **Original post:** https://x.com/TokenGremlin/status/2132062028676112460
- **Video:** https://video.twimg.com/amplify_video/2132060914308296704/vid/avc1/1280x720/mqBURlY_DOMUGYcd.mp4?tag=29
- **Extra links:** [Both prompts](https://x.com/TokenGremlin/status/2132063169350615307), [Play it](https://shuto-edenfall.tokengremlin.chatgpt.site/)
- **Prompt recipe:**
  - Prompt 1: a photoreal open-world racer in a dense Japanese city — crowds, traffic, storefronts, drivable cars, physics, drifting, weather, wet asphalt, reflections, chase cam, HUD. No external assets; keep testing until it feels AAA.
  - Prompt 2: replace every placeholder with detailed Blender models, transform the world (cyberpunk + nature, robotic dragons, waterfalls, wildlife), push PBR, volumetrics and animation; take hours, no shortcuts.
  - Result: scripts generate 10 Blender projects, IK driver arms, 120 Hz physics, synthesized audio.

### 07. A 3D world in one HTML file (`@TokenGremlin`)
- **Category:** `game` | **Stack:** `Three.js · single HTML <15 MB` | **Time:** `1 h 11 min` | **Duration:** `51s`
- **Summary:** An entire explorable world with zero external assets, running straight in the browser.
- **Original post:** https://x.com/TokenGremlin/status/2131553197080576035
- **Video:** https://video.twimg.com/amplify_video/2131553070819446785/vid/avc1/1280x720/Rgn_NlEOVj6yCBWQ.mp4?tag=29
- **Extra links:** [Play it](https://sunwind-cycling-h7k9.tokengremlin.chatgpt.site/)
- **Prompt recipe:**
  - Constrain the output: one self-contained HTML file under a size budget, no external assets.
  - Run in max mode and let the agent playtest its own build.

### 08. Swingverse — painterly rope-swinging city (`@earthtojake`)
- **Category:** `game` | **Stack:** `Three.js · custom shaders · open source` | **Time:** `~68 prompts / 23 h` | **Duration:** `30s`
- **Summary:** A 2.5D painterly Brooklyn at dusk. The author is clear it was not one-shot: many rounds of specific feedback on style and physics, two restarts.
- **Original post:** https://x.com/earthtojake/status/2131870709098107222
- **Video:** https://video.twimg.com/amplify_video/2131869786107748352/vid/avc1/1280x720/dpoPxcD1oezsca3R.mp4?tag=29
- **Extra links:** [Play: swingverse](https://25d.earthtojake.com), [GitHub: earthtojake/2.5d](https://github.com/earthtojake/2.5d)
- **Prompt recipe:**
  - Name a reference style in words (2.5D painterly animation) and a mechanic you love.
  - Playtest every build and give precise notes on feel and look.
  - Expect restarts; keep the human steering.

### 09. Blender cinematic loops skill (`@AmirMushich`)
- **Category:** `blender` | **Stack:** `Blender 5.x · Cycles · Python · FFmpeg` | **Time:** `18 s film` | **Duration:** `18s`
- **Summary:** A free skill that turns the agent into a motion designer: direct a shot, render a seamless loop, then reveal how it was built (wireframe, tracking, lighting passes).
- **Original post:** https://x.com/AmirMushich/status/2132582651802628355
- **Video:** https://video.twimg.com/amplify_video/2132575590779588609/vid/avc1/1280x720/WSAux7StIcY62k1I.mp4?tag=29
- **Extra links:** [GitHub: blender-cinematic-loops](https://github.com/amirmushichge/blender-cinematic-loops)
- **Prompt recipe:**
  - Brief: subject + action + camera + aspect + duration, e.g. a six-second vertical loop at 24 fps.
  - Ask for a low-res motion test before the final render.
  - Deliver the editable scene, clean MP4 and a wireframe reveal.

### 10. Anime game builder skill (`@AmirMushich`)
- **Category:** `blender` | **Stack:** `Unity / Three.js / Unreal + Blender` | **Time:** `skill` | **Duration:** `41s`
- **Summary:** A skill for cozy 3D anime towns: cel shading, a walkable first minute, one strange event and a changed return route.
- **Original post:** https://x.com/AmirMushich/status/2132567097574359326
- **Video:** https://video.twimg.com/amplify_video/2132564444794224640/vid/avc1/1196x720/g_kEpZoJvmDU03GK.mp4?tag=29
- **Extra links:** [GitHub: anime-game-builder](https://github.com/amirmushichge/anime-game-builder)
- **Prompt recipe:**
  - Brief: a place, a time of day and one strange thing that happens there.
  - Ask to see the first playable camera frame before the neighborhood expands.
  - Pair with an advanced-assets workflow for hero props.

### 11. Kowloon Walled City, 1987 (`@mizugame_22`)
- **Category:** `blender` | **Stack:** `Blender (Cycles) · music synthesized in code` | **Time:** `50 s · 14 cuts` | **Duration:** `50s`
- **Summary:** Picture, people, cars, buildings and the soundtrack all built by the model in Blender scripts and code — no video models. The thread shows final → clay → wireframe.
- **Original post:** https://x.com/mizugame_22/status/2131902869825888407
- **Video:** https://video.twimg.com/amplify_video/2131900784879296512/vid/avc1/1280x720/UCCl2OCyWnuWvaVK.mp4?tag=29
- **Extra links:** [Breakdown thread](https://x.com/mizugame_22/status/2131944257166733476)
- **Prompt recipe:**
  - Work as three conversations: picture, street sound, music.
  - Generate the city procedurally from map outlines and documented heights; use old photos only for comparison.
  - Few, targeted correction rounds (4 on picture, 1 each on music and ambience).
  - Publish a breakdown of the same frame as final, clay and wireframe.

### 12. Elden-Ring-style theme park (`@MengTo`)
- **Category:** `blender` | **Stack:** `Blender + Tripo3D rigs → Three.js` | **Time:** `30 h persistent` | **Duration:** `91s`
- **Summary:** Characters, scenes and rigs generated over a long persistent run, then brought into a Three.js game.
- **Original post:** https://x.com/MengTo/status/2132368758350225447
- **Video:** https://video.twimg.com/amplify_video/2132364864991657984/vid/avc1/1280x720/2tyEy6rsTHNDq70Y.mp4?tag=29
- **Prompt recipe:**
  - Let a persistent run own a big brief for many hours.
  - Use a 3D-gen API for characters and auto-rigging; build scenes in Blender for realism.

### 13. Scene V1 in two hours (`@dhruvalgolakiya`)
- **Category:** `blender` | **Stack:** `Astra 6.3 + Blender + fal` | **Time:** `2 h` | **Duration:** `19s`
- **Summary:** A full scene first pass guided by a single reference video.
- **Original post:** https://x.com/dhruvalgolakiya/status/2132175187894555069
- **Video:** https://video.twimg.com/amplify_video/2132174977638268928/vid/avc1/1280x720/tlqCOnARZZhxuOYx.mp4?tag=29
- **Prompt recipe:**
  - Give one reference video for motion and mood.
  - Drive Blender through Python/MCP and pull textures or assets from generation APIs.

### 14. Cinematic gameplay in Unreal (`@kevin_t_ngo`)
- **Category:** `engine` | **Stack:** `Astra 6.3 + Unreal + Blender + fal` | **Time:** `18 h` | **Duration:** `130s`
- **Summary:** All in-engine, no AI video. The rain scene took longest — drops landing on the gun and soaking into the glove.
- **Original post:** https://x.com/kevin_t_ngo/status/2132139799821820360
- **Video:** https://video.twimg.com/amplify_video/2132138580537692160/vid/avc1/1280x720/XRU57SkAwWUwU53P.mp4?tag=29
- **Prompt recipe:**
  - Spend detail where the camera goes closest (hands, weapon, fabric).
  - Combine an engine, Blender and generation APIs; record real gameplay.

### 15. Open-world city on a $200 plan (`@xikhar`)
- **Category:** `engine` | **Stack:** `Astra 6.3 + fal + Unreal` | **Time:** `~12 h` | **Duration:** `97s`
- **Summary:** A large open-world prototype with no external 3D assets, built from images, video, 3D-gen and audio models behind one API.
- **Original post:** https://x.com/xikhar/status/2132653719141646577
- **Video:** https://video.twimg.com/amplify_video/2132649918749986816/vid/avc1/1280x720/-0fsTLoZRJ-lhULk.mp4?tag=29
- **Prompt recipe:**
  - Stack: images for references and textures, video for animation guidance, 3D-gen for complex assets, audio models for music and SFX.
  - Use one gateway (API key or MCP) so the agent can call all models in one workflow.

### 16. Endless runner in one HTML file (`@oguzsai`)
- **Category:** `game` | **Stack:** `Three.js · reviewed by a second model` | **Time:** `~3 h · 5 iterations` | **Duration:** `72s`
- **Summary:** Idea to playable runner with 18 mechanics. A second model reviewed the gameplay and flagged issues; Astra fixed them.
- **Original post:** https://x.com/oguzsai/status/2132331944327156138
- **Video:** https://video.twimg.com/amplify_video/2132323685864235008/vid/avc1/1280x720/sjbIezrjPZSG9Wqh.mp4?tag=29
- **Prompt recipe:**
  - Show examples and explain what you need instead of modeling assets.
  - Use a second model as a gameplay reviewer between iterations.

### 17. Dragon-riding flight game for Windows (`@pradeepXkapoor`)
- **Category:** `engine` | **Stack:** `C# · Direct3D 11 shaders` | **Time:** `~54 fps @1080p` | **Duration:** `43s`
- **Summary:** A native Windows test: fly over a valley, through maple woods and into the clouds. Source in the release ZIP.
- **Original post:** https://x.com/pradeepXkapoor/status/2132774197252464838
- **Video:** https://video.twimg.com/amplify_video/2132773384669069312/vid/avc1/1280x720/EsKijL72xFdXCdXd.mp4?tag=29
- **Extra links:** [GitHub: above-the-forgotten-kingdom](https://github.com/pradeepxkapoor/above-the-forgotten-kingdom)
- **Prompt recipe:**
  - Same workflow outside the browser: a native engine in C# with custom shaders.
  - Ship a portable build with clear controls and requirements.
