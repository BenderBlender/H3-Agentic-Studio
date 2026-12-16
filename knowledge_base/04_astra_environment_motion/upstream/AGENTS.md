# Astra Environment & Motion Skills (`25_AstraEnvirementSkills`)

This directory contains ready-to-use agent skills, playbooks, prompts, examples, and engineering references for building photorealistic 3D environments, browser worlds, and code-driven motion videos with Astra / Codex / AI coding agents.

## Directory Structure

- `skills/` — Installable `SKILL.md` bundles (compatible with `.agents/skills/<name>/SKILL.md` or `~/.claude/skills/<name>/SKILL.md`):
  - `skills/astra-motion-first-cut/SKILL.md` — End-to-end motion video / 3D scene from brief, references, and track to playable first cut (Blender, Three.js, or Python+FFmpeg).
  - `skills/astra-motion-storyboard/SKILL.md` — Music-synced animatic & stills storyboard before spending on heavy renders/generations.
  - `skills/astra-motion-fine-tune/SKILL.md` — Targeted revision pass on an existing cut, changing only what the user asks for in a new version.
  - `skills/astra-environment-afterlight/SKILL.md` — Photorealistic first-person 3D browser environments (Three.js, baked + real-time GI, WebGPU HDR, procedural Web Audio, visual regression testing), distilled from OpenAI's Afterlight case study.
- `docs/` — Full reference documentation:
  - `docs/movez-astra-motion-playbook.md` — Complete 12-chapter Astra 6.3 motion playbook by `@0xMovez`.
  - `docs/movez-astra-motion-prompts.md` — Quick-reference list of all 12 prompts from the playbook.
  - `docs/movez-astra-motion-examples.md` — All 17 community examples (with stacks, timings, prompt recipes) and 6 open-source GitHub repositories.
  - `docs/openai-building-afterlight-with-astra.md` — Full OpenAI Developers blog post: *Building a photorealistic browser game with GPT-6.3 Astra* (Afterlight).
- `raw/` — Structured source data:
  - `raw/movez_playbook.json` — Raw JSON payload from `movez-astra-motion.vercel.app`.

## How an Agent Should Use This Pack

1. **For a new 3D motion video or playable scene:** Load `skills/astra-motion-first-cut/SKILL.md` (or `astra-motion-storyboard` if the user wants an animatic first, or `astra-motion-fine-tune` if iterating on an existing cut).
2. **For a photorealistic walkable browser 3D world (Three.js / WebGPU / GI):** Also load `skills/astra-environment-afterlight/SKILL.md` and consult `docs/openai-building-afterlight-with-astra.md` for architecture details (baked C++ path tracer + real-time reflections/1-bounce flashlight, fixed-exposure GI debugging, Web Audio API).
3. **For concrete prompts and recipes:** Read `docs/movez-astra-motion-prompts.md` and `docs/movez-astra-motion-examples.md` (or query `raw/movez_playbook.json`).
