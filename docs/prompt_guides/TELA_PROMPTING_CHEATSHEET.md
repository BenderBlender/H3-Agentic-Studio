# `tela` Prompting & Multimodal Reference Cheat Sheet (Code-Verified)

This reference summarizes what `tela.exe` and `Tela Studio` actually do under the hood, alongside ready-to-use prompt structures from the official MiniMax-H3 and Seedance 2.5 guides stored in this directory.

## Local Prompt Guides in `docs/prompt_guides/`

1. **`VIDEO_PROMPT_WRITING_GUIDE_base_en.md`** — Official MiniMax-H3 Base guide (`T2VA` / `I2VA` / `FL2VA` / `L2VA`).
2. **`VIDEO_PROMPT_WRITING_GUIDE_ref_en.md`** — Official MiniMax-H3 Full-Reference 6-section guide (`Ref2VA`, `<Subject N>`, `<Picture N>`, `<Video N>`, `<Audio N>`, `retention_analysis`).
3. **`MINIMAX_H3_OFFICIAL_SKILL.md`** — Portable upstream `h3-prompt-writing` workflow summary.
4. **`SEEDANCE_2_PROMPTS_GUIDE.md`** — Cleanly extracted Seedance 2.5 prompt guide (material-role mapping, staged timelines, audio punctuation, continuity locks, and JSON/structured directing).

---

## What `tela.exe` (C++20 Native Runtime) Actually Does to Prompts

Verified against `native/src/models/qwen3vl/qwen3vl_tokens.cpp`, `native/src/engine/codecs.cpp`, `native/src/engine/engine.cpp`, and `native/src/engine/geometry.cpp`:

1. **No Hidden LLM Rewrite in CLI / Engine:**
   - `tela.exe` encodes `in.prompt` verbatim through Qwen3-VL 32B (layer 50 truncation). It does **not** rewrite prose into JSON or H3 sections behind your back.
2. **Automatic Multimodal Prefix Token Injection:**
   - **Image references (`--ref img1.png --ref img2.png`):** `engine.cpp:146-148` selects `"<Picture %d>: "` when the DiT checkpoint has audio (`Ref2VA` / `FL2VA`), or `"Picture %d: "` for pure-image models (`MiniMax-H3-Image`).
   - **High-Res Reference Detail (`:1.5mp` / `:2.0mp` vs Studio `:0.5mp` cap):** `geometry.cpp:187-191` scales each `--ref` to canvas size by default (`1344×768` = `1.03 MP`), while `Tela Studio` caps multi-ref sheets (`>2` refs) down to `:0.5mp` (`studio/app.py:5130`). Passing explicit `--ref path:1.5mp` or `:2.0mp` (or `--sheet-megapixels 2.0`) plus `--ref-tokens full` preserves maximum reference detail (no upscale past native image size) across both Video VAE and Qwen3-VL Vision.
   - **Keyframes (`--first-frame`, `--last-frame`):** `codecs.cpp:525-540` appends `--first-frame` (fitted to `g.width × g.height`) and `--last-frame` right after `--ref` sheets so they receive `<Picture N>: ` tokens too. For pure I2VA (`--first-frame` only), that image is `<Picture 1>`.
   - **Critical Mutual Exclusivity (`geometry.cpp:119-120`):** `--first-frame` / `--last-frame` **CANNOT** be combined with `--ref` images, guide video, or `--pins` in the same `tela render` command. Bake character + product + set identity into the `first_frame` keyframe when using FL2VA I2VA/FL2VA, or use `--ref` + `<Picture N>` on `Ref2VA`.
   - **Guide Video & Audio:** `qwen3vl_tokens.cpp:163-174` automatically prepends `"<Audio 1>: "` (if `--audio forced` or audio track present) and `"<Video 1>: <0.0 seconds>...<t seconds>"` sampled at 2 fps before `in.prompt`.
   - **`--preset viggle-remake`:** Injects `remake_prefix_segments` (`<Video 1>: <t seconds>... <Picture 1>: ...`) ahead of text-only prompt encoding (`codecs.cpp:46-55, 512-523`).
3. **Special H3 Added Tokens (`qwen3vl_tokens.cpp:17-28`):**
   - Speech/Lyrics delimiters: `<d>[Russian] Text.</d>`, `<d>[English] Text.</d>` (exact `<d>` / `</d>` token IDs `151669` / `151670`).
   - Cut/Truncation tokens: `<|cutoff|>`, `<|lyrics_start|>`, `<|lyrics_end|>`, `<|caption_start|>`, `<|caption_end|>`, `<scenetrans>`.
4. **Native `tela` Multi-Window & Storyboard Controls:**
   - **`||` / `|` window separator:** Splits long single-clip renders (`--window-frames`) per window beat so each window receives its own prompt without repeating earlier beats.
   - **`--shots @storyboard.json`:** Renders multi-shot storyboards inside one warm `tela` process (`prompt`, `frames`/`seconds`, `ref`, `refmod`, `first_frame`, `last_frame`, `chain`, `seed`, `cfg`) with zero weight reloads.
   - **`--refmod name[:strength[:copies]]`:** Injects pre-encoded 3D Video VAE reference latents (`docs/refmod.md`).

## What `Tela Studio` Provides (`studio/app.py`)

When an OpenAI-compatible VLM/LLM endpoint is configured in Settings, `Tela Studio` exposes:
- `POST /api/ai-write-prompt` (`studio/app.py:8676-8786`): inspects up to 9 attached images + duration + notes and generates strict 3-section Base H3 (`I2VA` / `FL2VA` / `L2VA` with exact alignment header) or 6-section `Ref2VA` prompts (`_build_h3_video_prompt_rules`, supporting `||` beats).
- `POST /api/polish-prompt` (`studio/app.py:8790-8892`): expands short user notes into official 3-section Base H3, 6-section Ref2VA, Viggle Edit, or photographic H3-Image prompts.

---

## Quick-Copy Templates

### Template A — Official MiniMax-H3 Base I2VA (`--first-frame`, Single Shot <= 15s)
```text
For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.

integrated_multimodal_description: [Shot 1] Live-action, 35mm cinema film, beginning directly from the composition, scale, and subjects established in <Picture 1>. The camera tracks right at moderate speed as...

overall_soundscape: Concrete foley and physical ambience across the shot (no dialogue repeated here).

non_diegetic_music: Specific instrumentation, tempo, and dynamics (or N/A).
```

### Template B — Official MiniMax-H3 Ref2VA 6-Section (`--ref` Multi-Ref)
```text
subject_definitions:
<Subject 1> is the woman from <Picture 1>, keeping her exact face, outfit, and gloves.

summary:
[reference generation] 8-second live-action clip of <Subject 1>...

retention_analysis:
<Subject 1> (appears in [Shot 1]): fully_preserved - face, hair, and outfit preserved.

detailed_description:
The target video uses a grounded 35mm live-action style.
[Shot 1] Medium wide shot...

overall_soundscape: ...
non_diegetic_music: ...
```

### Template C — Experimental Hybrid: Cinema Production JSON + MiniMax-H3 Reference Tags
Useful when testing strict camera, lens, lighting, timeline beats, and negative exclusions alongside H3's `<Picture 1>` / `<Subject N>` / `[Shot 1]` anchors and audio sections:
```text
For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.

integrated_multimodal_description: [Shot 1] {
  "style": "Live-action 35mm anamorphic cinema, natural film grain, warm golden-hour Italian sunlight, photorealistic real-world scale",
  "references": {
    "opening_frame": "<Picture 1>",
    "<Subject 1>": "Full-size 3.5-meter weathered olive-drab steel mechanical robot from <Picture 1> with bold KÄRCHER yellow-stripe logo and white K",
    "<Subject 2>": "Young dark-haired Italian woman in red-white polka-dot headscarf, ivory knit top, high-waisted red trousers, and tan driving gloves"
  },
  "camera": {
    "shot_type": "Medium-wide eye-level tracking shot",
    "movement": "Push in with small amplitude at slow speed",
    "lens": "35mm anamorphic"
  },
  "action_timeline": {
    "0.0-2.5s": "...",
    "2.5-5.0s": "...",
    "5.0-7.3s": "..."
  },
  "exclusions": ["on-screen text overlays", "subtitles", "miniature toy look", "diorama base", "cartoon proportions"]
}

overall_soundscape: Warm industrial workshop ambience, metallic latches, diesel engine idle, authentic foley.

non_diegetic_music: Jaunty vintage Italian comedy brass, upright bass, and accordion at a lively tempo.
```
