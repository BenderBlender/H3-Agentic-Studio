---
name: astra-environment-afterlight
description: Build photorealistic first-person 3D browser environments (Three.js + WebGL2/WebGPU HDR) with custom global illumination, dynamic reflections, procedural Web Audio, reference-driven look-dev, and visual regression testing—distilled from OpenAI's Afterlight case study.
---

# Astra Environment: Photorealistic 3D Browser Worlds (Afterlight Playbook)

Distilled from OpenAI Developers' engineering log: *Building a photorealistic browser game with GPT-6.3 Astra* (`docs/openai-building-afterlight-with-astra.md`).

## 1. Core Architecture & Rendering Principles

When building a walkable, photorealistic first-person 3D environment in the browser (e.g., Three.js + WebGL2/WebGPU):

1. **Hybrid Global Illumination (Baked + Real-Time):**
   - **Static sunlight / sky bounces (Baked):** Write or run an offline/pre-pass path tracer (e.g., C++ path tracer) to bake multi-bounce diffuse indirect light into lightmaps/probes for static architecture. This lets shaded walls pick up colored bounce light (e.g., green tile tint) from sunlit floors.
   - **Dynamic lights & moving objects (Real-Time):** Estimate at least 1 bounce of indirect light for dynamic sources (like a player flashlight) while checking occlusion against *all* room/wing partitions. Use separate dynamic shadow maps for moving props (e.g., floating objects) so they don't break baked room lighting.
   - **Debug toggle:** Expose a toggle (e.g., `G` key / pause menu) to switch bounced light on/off with **fixed exposure** so indirect lighting differences are verifiable without auto-exposure masking them.
2. **Material Contrast & Wetness:**
   - Separate wet/glossy surfaces (puddles, damp tiles, water) from dry/matte surfaces (concrete, plaster, rubble).
   - Update puddle/water reflections in real time via JavaScript + GLSL shaders as the camera moves.
   - Reuse procedural artwork across multiple roles (e.g., a code-drawn stained-glass skylight texture that colors the glass, filters the baked light, and projects colored caustics/patterns onto marble).
3. **HDR, Tone Mapping & Exposure:**
   - Keep internal lighting calculations in High Dynamic Range (HDR) even for SDR displays, then apply filmic tone mapping.
   - Support WebGPU HDR output on compatible displays/browsers for bright specular glints.
   - Implement asymmetric auto-exposure (darkens quickly when facing bright windows, brightens slowly when turning into shade).
4. **Body-Camera Feel & Procedural Audio (Web Audio API):**
   - Couple camera bob and footstep sounds to **actual post-collision movement distance** (walking into a wall produces zero steps; after sprinting, camera breathing slows gradually).
   - Synthesize ambient machinery, water, dripping, and room-dependent acoustics/reverb in code via the Web Audio API—no external music needed.

## 2. Agentic Workflow (Persistent Mode & Subagents)

1. **Start with a Reference Target:**
   - Generate or inspect reference images first to lock architectural proportions, window/aperture placement, and sun angle before committing to full geometry.
2. **Deliver a Playable Local Preview Early:**
   - Get a walkable local URL running early, walk around, and steer in **Persistent mode** with concrete visual feedback (e.g., room scale, clutter density, exterior vista through windows, wet vs. dry contrast).
3. **Split Work by Layer Among Subagents:**
   - Partition parallel work cleanly: rendering/GI core, architecture/rooms, clutter/props, materials/shaders, procedural sound.
4. **Automated Visual & Regression Verification:**
   - Capture screenshots from named positions and look directions.
   - When fixing visual bugs (e.g., lighting flicker, light leaking through partitions across wings, audio mix imbalance), save the exact camera position/movement path and re-run the same sweep/test after the fix.
   - When mixing audio, record/analyze a walkthrough to ensure footsteps don't drown out subtle environmental machinery.

## 3. Starter Prompt Template

```text
Build me the most photorealistic first-person experience you can get running in a browser. I want to see how far we can push a custom game engine with HDR and a global illumination system built from first principles.

[Describe the place, history, wear, time of day, and light direction—e.g., an abandoned municipal swimming pool at late afternoon golden hour with broken windows, wet tiles, graffiti, and sunlight hitting the deep end and bouncing onto shaded walls.]

I want to feel like I'm walking through this place with a body camera. Let me walk right up to things, look down at my feet, and turn around. The view back into the room should be just as convincing as the opening shot.

Study real photos for scale, materials, and light. Build the scene in code. Work out what you can bake ahead of time and what needs to react as I move. Inspect what you render, expose a local preview early, and split up the work among agents where it helps.
```
