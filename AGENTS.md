# `tela` Agent Instructions

For the local Windows installation, read [START_HERE.md](START_HERE.md) first. Verify write access to `V:\Tela_Output` and `V:\Tela_Cache` before rendering. Keep new outputs on V: and existing project files in place.

## Project Knowledge Base (Скиллы-Проекты)

Reusable project pipelines, animation/previz styles, Neon & Astra playbooks, and accumulated experiment logs live in **[`knowledge_base/`](knowledge_base/INDEX.md)**:
- **[`knowledge_base/INDEX.md`](knowledge_base/INDEX.md)** — registry of all active project skills (human guide: **[`knowledge_base/00_Knowledge_Base_Guide_RU.pdf`](knowledge_base/00_Knowledge_Base_Guide_RU.pdf)**).
- **[`knowledge_base/01_previz_blocking_animation/SKILL.md`](knowledge_base/01_previz_blocking_animation/SKILL.md)** — complete Neon + Astra 3D previz (`v4fl_marked` 1/4 Ref-VAE default across `marked`/`cubes_color`/`cubes`/`detailed`, plus selectable `v4ref`, `base25`, ControlNet **A–D**, and 2K Regenerate).
- **[`knowledge_base/02_narrated_2d_cartoon/SKILL.md`](knowledge_base/02_narrated_2d_cartoon/SKILL.md)** — рисованный 2D-мультфильм по фонограмме, от режиссуры и превиза до проверки дублей, шумов и английских субтитров.
- **[`knowledge_base/07_banodoco_hivemind/SKILL.md`](knowledge_base/07_banodoco_hivemind/SKILL.md)** — быстрый read-only поиск практик, настроек, LoRA и воркфлоу по **MiniMax-H3** в живой базе Banodoco Hivemind (`banodoco/hivemind` + `brain-of-bndc`). Также подключён как workspace-скилл [`.agents/skills/banodoco-hivemind/SKILL.md`](.agents/skills/banodoco-hivemind/SKILL.md): **проактивно запускай read-only поиск через `hivemind_h3.py` перед переносом новых PR/компонентов и при разборе сложных артефактов/ошибок H3** (все посты — гипотезы сообщества, не отменяют дефолты без A/B и согласия владельца).
- **[`knowledge_base/08_tessera_and_sam3_refinement/SKILL.md`](knowledge_base/08_tessera_and_sam3_refinement/SKILL.md)** — `Tessera B4p` (`σ=0.90→0`, Spark OFF), `Motion_Repair 0.5` *(⚠ предупреждать про сдвиг траектории камеры!)*, обязательная pre-flight сводка, `tile_safe` против дубликатов (`001_robbie_dream`), пределы `X2 VAE` и `SAM3` плавающая маска (`taomate_lms` по умолч., эскалация `base_25`/`ref2v_turbo_v4` → `ref2v_turbo8`, сквозной трекинг `0..N-1`, фикс тёплого ореола).
- **[`knowledge_base/09_character_and_garment_swap/SKILL.md`](knowledge_base/09_character_and_garment_swap/SKILL.md)** — замена персонажа и одежды (`Dead Heat 15s / 362f` и `s1`): основной пресет персонажа **`OpenJutsu Grey Mannequin + base_25`** (`openjutsu_grey_mannequin`, `--replace-mode grey_mannequin --full-frame --detail-contrast -0.2`), запасной **`Viggle Remake FRO 0.98`** (`≤124f`), 15s замена крупных объектов **`OpenJutsu FlatGrey + RelayVSR ×2`** (`object_swap_openjutsu_hybrid_15s`), основной пресет одежды **`Universal Garment Try-On v3.2`** (`wearact_openjutsu_hybrid`, `tools/garment_tryon_hybrid.py`: `0/305 low_sat`, `0` флагов `20f`, `s4 shear 0.772`), быстрое превью одежды **`WearAct-480p`** (`wearact_tryon`, `58.8 s`) и варианты (`Preprocessor Map v1.0`, `Akatz v1.5`, `Kobe v1`, `Alissonerdx v1.1`, `Base25 soft`) в `tools/char_swap_runner.py` (`9/9`), Flow pack `char_swap` + 5 шаблонах и Studio (`/api/swap/systems`, `/api/generate/char-swap`, `/api/generate/wearact`).
- **[`knowledge_base/10_ref2va_scene_injection_and_glitch/SKILL.md`](knowledge_base/10_ref2va_scene_injection_and_glitch/SKILL.md)** — внедрение нового персонажа в готовое видео без маски (`Ref2VA INT8 base_25`, `1024×576`, `121f`, `--audio generate`), ночной цветокор + ISO-6400 и реалистичный V/H/S-глитч с сохранением криков (`reference_code/night_grade_and_glitch.py`, кейс `leaf_zombie_ambush`).
- **[`knowledge_base/HOW_TO_ADD_SKILL.md`](knowledge_base/HOW_TO_ADD_SKILL.md)** — mandatory contract when the user asks any agent to create a new project skill folder (`NN_<slug>` on `M:`, heavy media/caches on `V:`, zero hardlinks, PDF rebuild).

## Coding Style & Performance Engineering

Before editing `native/src/` or `native/apps/`, follow both core engineering guides:
- **[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)** — five-layer architecture, adding a new model under `models/<family>/`, and build/test/sanitizer commands.
- **[docs/CODING_STYLE.md](docs/CODING_STYLE.md)** — C++20/CUDA architecture, zero-stutter naming (`namespace = noun`, 1–2 word verb), RAII GPU resources, three-tier assertions, and comment/unslop discipline.
- **[docs/PERF_ENGINEERING.md](docs/PERF_ENGINEERING.md)** — runtime `[tela:perf]` telemetry, static `perf_lint` CI rules, and Nsight Systems profiling.
- **[docs/HOUSE/FUCKING_BIG_DICK_BUILDER.md](docs/HOUSE/FUCKING_BIG_DICK_BUILDER.md)** — first-try implementation standard for all production C++20/CUDA work (rewrite never wrap, one parameterized engine, PyTorch clarity + silicon speed, style hygiene from line 1, hostile self-review).
- **[docs/HOUSE/BIG_CHIEF_UNSLOP.md](docs/HOUSE/BIG_CHIEF_UNSLOP.md)** — mandatory persona for `unslop` audits and refactors. **Unless specified otherwise, every `unslop` pass (audit or refactor) MUST be run by the `BIG_CHIEF_UNSLOP` agent defined in `docs/HOUSE/BIG_CHIEF_UNSLOP.md`.**
- **[docs/HOUSE/GENERAL_OF_PRS.md](docs/HOUSE/GENERAL_OF_PRS.md)** — mandatory persona for PR reviews (verifies real problem/value, hunts code debt and `if/else` sprawl, scores `0–10`, and proposes a cleaner `CODING_STYLE.md` design for any PR below `9.0`).

## Canonical `native/src/` Layout

Keep the five-layer dependency DAG strictly acyclic (`core/ -> kernels/ -> lora/ -> nn/ -> models/{common,<family>}/ -> engine/`):

```text
native/src/
├── core/              # OS, GPU RAII, Arena/Bump/Heap/Ring, Safetensors, PinnedUploader
├── layout/            # Token layouts and regrouping
├── kernels/           # Hand-tuned CUDA/PTX kernels (linear/, flash/, attn/, norm/, conv/, embed/)
├── gpu/               # Hardware facts and precision/path selection
├── plan/              # Attention/reuse scheduling and Spark reblock cache
├── lora/              # LoRA folding and :branch fusion kernels
├── nn/                # One primitive per file pair (tensor.h, ctx.h, norm, linear, mlp, flash.h)
├── models/
│   ├── common/        # 100% model-agnostic runtime (graph, sampler, quantize, hessian, tokenizer, fit, tile, resample)
│   ├── h3/            # MiniMax-H3 family (dit*, dwd_head, video_vae*, image_vae, audio_vae*, kernels/)
│   └── qwen3vl/       # Qwen3-VL 32B family (qwen3vl*, kernels/)
└── engine/            # Pipeline, codecs, CLI options, cache, and C ABI
```

## Performance Engineering & Verification Tools

Every PR touching `native/src/` or `native/apps/` must verify runtime telemetry and pass static perf-lint.

### 1. Static Perf-Lint (`scripts/perf_lint.py`)

```bash
# CI gate (default & --strict) — fails (exit 1) on ANY unannotated violation (zero exemptions)
python3 scripts/perf_lint.py

# Full breakdown by rule and file (exits 0)
python3 scripts/perf_lint.py --report
```

**Red flags (blocked unless refactored or justified inline with `// perf-lint-ok: <reason>`):**
- `cudaDeviceSynchronize()` anywhere in `native/src/` or `native/apps/`.
- Hot-loop `cudaStreamSynchronize()`, `cudaMalloc()`, or `cudaFree()` in `models/`, `kernels/`, `lora/`, `plan/`, or `nn/`.
- Uncached `cublasLtMatmulAlgoGetHeuristic()` outside `kernels/linear/blas.cpp`.
- Uncached `std::getenv()` inside hot kernel/model paths.
- Unbounded `Pinned(` / `make_unique<Pinned>(` / `cudaHostRegister(` allocations without checking `host_mem_available_bytes()`.
- Unlogged `branch[i].empty()` / `can_swiglu` / `can_fuse_*` fusion bypasses in `models/h3/dit*`, `models/common/`, or `nn/`.
- Hardcoded magic eviction thresholds (e.g. `guide_frames > 80`) or per-encode codec evictions (`codecs.cpp`).
- Unguarded optional-vector `.data()` reads (`base.noise_video.data()`, `base.clean_audio.data()`, etc.) without `.empty()`/`.size()` checks.

### 2. Runtime Fast-Path Telemetry (`[tela:perf]`)

Printed automatically to `stderr` at the end of every `tela render` run:

```text
[tela:perf] qkv_chunk=OFF(rows<=32k) quant_norm=ON attn_gate=ON swiglu_quant=ON mlp_gate=ON cuda_graph=OFF(disabled) text_evictions=0 heap_parks=0 streamed_blocks=0/50 overlap_encode=ON enc=1.42s dit=0.85s vae=0.21s total=2.55s
```

**Red flags to investigate immediately:**
- Any fusion (`qkv_chunk`, `quant_norm`, `attn_gate`, `swiglu_quant`, `mlp_gate`) showing `OFF(<reason>)` unexpectedly (especially `branch_lora`, `group_rank`, `mode`, `ref_lora`).
- `cuda_graph=OFF(capture_failed)` when `--cuda-graph on` or `--cuda-graph auto` is enabled on a static-shape workload.
- `text_evictions > 0` (25.9 GB text encoder evicted after `encode_prompt`, causing cold reloads on CFG/multi-beat prompts).
- `heap_parks > 0` (mid-render DiT weight eviction to host RAM).
- `streamed_blocks > 0/50` on a GPU where the model should fit resident.
- Any `[tela:perf:warn]` line (including `perf::state().note(...)` fallback alerts such as `w4a8_unfused_quant`, `lora_scalar_gemm`, or `text_pageable`).

### 3. 1-Command Nsight Systems Profiler (`scripts/profile_nsys.sh`)

```bash
./scripts/profile_nsys.sh -o /tmp/tela_profile -- \
  ./build/tela render --prompt "a red apple on a wooden table" --frames 1 --steps 1 -o /tmp/out.png
```

**Red flags in `nsys stats` / GUI timeline:**
- GPU idle gaps **> 50 ms** between kernels (CPU sync stalls, pageable H2D/D2H transfers, or `cudaStreamSynchronize` barriers).
- `nvtx_sum`: `dit_step` significantly larger than `attention + linear`, or unexpected spikes in `encode` / `vae_decode`.
- `cuda_gpu_kern_sum`: naive/unfused fallback kernels (`small_gemm_bf16_kernel`, generic `quantize_act_*`) appearing near the top.
- `cuda_gpu_mem_time_sum`: large unexpected `Host-to-Device` or `Device-to-Host` copy stalls during DiT steps.

## Pre-Code & Test Discipline

- **Cold pre-code audit:** Before implementing or tuning a subsystem, inspect its actual current code paths, default values, metadata, and callers from a clean read rather than trusting prior summaries.
- **Production shapes, not toy sizes:** Benchmark and register-audit every kernel at full production tensor shapes, batch/token lengths, and target architectures (`ptxas -v` zero spills), never extrapolating solely from small unit-test shapes.
- **Wide dynamic-range test data & zero untested knobs:** Exercise quantization, math, and calibration code on heavy-tailed, wide-dynamic-range, rank-deficient, and partial-warp inputs; every user-visible option or default must be covered by an automated test and verified end-to-end.
- **Test failure, cache, and reload paths:** Explicitly test missing/unreadable files, corrupt or stale cache entries, concurrent writers, live option reloads, and unsupported-hardware skip/error paths rather than only the happy path.
- **Clean-checkout reproducibility:** Verify builds, linters, tests, and CLI workflows from a clean build tree with no hidden local scripts, private machine paths, or stale build artifacts.

## Tela Flow (Node Editor & Modular Pipelines)

Use **[docs/TELA_FLOW_AGENT_GUIDE.md](docs/TELA_FLOW_AGENT_GUIDE.md)** whenever operating or extending **Tela Flow** (`tela_flow/`, launcher **[start_tela_flow.bat](start_tela_flow.bat)**, 13 packs / 35 nodes / 33 templates). Always query `/api/flow/engine` and `/api/flow/catalog`, validate graphs with `POST /api/flow/plan` before `POST /api/flow/run`, inspect `[tela:perf]` telemetry, keep sessions/cache/temp strictly on `V:` (`V:\Tela_Output\Sessions`, zero hardlinks), and preserve Open H3 `#10` defaults. For 3D previz / blocking (`v4fl_marked` 1/4 Ref-VAE default across 4 styles, with selectable `v4ref`/`base25` and `:prompt` + ControlNet Depth presets **A–D**), follow **[docs/BLOCKING_WORKFLOW_GUIDE.md](docs/BLOCKING_WORKFLOW_GUIDE.md)**.

## Prompting Guides (Local)

Before writing generation prompts or driving **Tela Studio**, consult the local prompt engineering guides in **[docs/prompt_guides/](docs/prompt_guides/)** (also indexed for Studio agents in **[studio/PROMPT_GUIDES.md](studio/PROMPT_GUIDES.md)**):
- **[docs/BLOCKING_WORKFLOW_GUIDE.md](docs/BLOCKING_WORKFLOW_GUIDE.md)** — Agent guide for 3D previz/blocking (`v4fl_marked` 1/4 Ref-VAE default, 4 previz styles, 2K Regenerate, and selectable `:prompt` + ControlNet A–D / 6-section prompts).
- **[docs/prompt_guides/TELA_PROMPTING_CHEATSHEET.md](docs/prompt_guides/TELA_PROMPTING_CHEATSHEET.md)** — `tela.exe` C++ prompt/token behavior, Studio AI prompt endpoints, and copyable Base / Ref2VA / Seedance / JSON+H3 templates.
- **[docs/prompt_guides/VIDEO_PROMPT_WRITING_GUIDE_base_en.md](docs/prompt_guides/VIDEO_PROMPT_WRITING_GUIDE_base_en.md)** — Official MiniMax-H3 `T2VA`/`I2VA`/`FL2VA`/`L2VA` guide.
- **[docs/prompt_guides/VIDEO_PROMPT_WRITING_GUIDE_ref_en.md](docs/prompt_guides/VIDEO_PROMPT_WRITING_GUIDE_ref_en.md)** — Official MiniMax-H3 `Ref2VA` full-reference guide.
- **[docs/prompt_guides/MINIMAX_H3_OFFICIAL_SKILL.md](docs/prompt_guides/MINIMAX_H3_OFFICIAL_SKILL.md)** — Official MiniMax `h3-prompt-writing` skill.
- **[docs/prompt_guides/SEEDANCE_2_PROMPTS_GUIDE.md](docs/prompt_guides/SEEDANCE_2_PROMPTS_GUIDE.md)** — Seedance 2.5 structured multimodal & JSON/block prompting guide.

## Apples-to-Apples Benchmarks

- Every benchmark or comparison MUST be strictly apples-to-apples (identical task, inputs, resolution, frame count, attention/quant mode, and measured hardware — zero mixed workloads, zero unmeasured bars).

## Studio GPU temperature control

Studio enables automatic thermal pacing by default. Respect the saved `gpu_auto_thermal` choice. Keep the Studio-provided shared duty channel in the environment of both native passes. Standalone CLI jobs continue to use their own settings. See [temperature control and build instructions](docs/STUDIO_THERMAL.md).

## Open H3 Regenerate 2K

Keep X2 Detail VAE preview and B32 reference enhancement off by default in Tela and Studio. Use the original references and native draft decoder unless explicitly requested. The owner selected this after [comparing drafts #10, #11 and #12](Monociclo_Compare/Sofia_Spark_OFF_06_08_09/Compare_10_11_12.html). Regenerate 2K remains independent.

Keep Spark off for all new drafts in Tela and Studio, including Turbo v4 and Turbo 8step, and off by default for Tessera 2D Tiles (`tessera_lms`, `tessera_lms_hq5`). Keep Spark on for legacy Regenerate 2K (`open_h3_regenerate.py` IC/standard/tiled) unless explicitly changed. The owner chose this after reviewing vehicle motion in [the Spark comparison](Monociclo_Compare/Turbo8_080_NoDistance/Compare_05_06_Spark.mp4) and Stage 2 A/B runs (`B4l` vs `B4c`, `B4m` vs `B4i`). Verify both stage settings in the workflow manifest. Only use Spark on a draft for an explicitly requested comparison.

Distance Attention is off by default for new Turbo drafts. To enable [preset B](Monociclo_Compare/Distance_Faces/REPORT.html), pass `--draft-distance-attention` to the workflow or set `draft_distance_attention=true` in MCP. Apply it only to the first two draft steps. Keep it off in Regenerate 2K. This choice is independent of Sigma Refiner. Dynamic CFG runs only in single-window drafts. Keep CFG 1 for Regenerate 2K.

Keep CodecOPSD off by default (`--ref-tokens full`) across Tela, Studio, MCP, and Tela Flow. The weights and UI/CLI switches remain installed for opt-in use only. The owner selected this after reviewing the A/B comparisons (`V:\Tela_Output\CodecOPSD_AB_Tests\01_AIBrief_Ref\Compare.html` and `V:\Tela_Output\CodecOPSD_AB_Tests\02_Riviera_Blocking_1344\Compare.html`), as CodecOPSD degrades final visual fidelity.

Use [the shared Tela and Studio workflow](docs/OPEN_H3_REGENERATE.md) for two-pass 2K generation. Pass the fresh native draft latent, original prompt, and ordered source image references together into the Stage 2 refiner. The **current Stage 2 2K default (promoted 2026-12-22 on `Tela v0.5.26-hq`) is Tessera HQ6 (`tessera_lms_hq6`, 5-step `σ=0.90,0.74,0.58,0.40,0.20,0.0`, `seam-overlap=96`, `2D_Conv_v1` tier 3, `H3-VAE-MT FP16` decoder, Spark OFF, `--tile-ref-filter auto`)** (`tools/h3_tessera_refine.py` / Tela Flow `h3.tessera_refine`, `bin/tela.exe`, `Ref2VA`, `TaoMate-H3 1.0:branch + LMS v1.0 r64 0.85:branch`, `euler`, `shift 6/6`, `cfg 1`, `spark off`, `:max` image references, auto `H3-VAE-MT FP16` in both Tessera and `SAM3` when installed). **`--tile-ref-filter auto` (promoted 2026-12-23)** runs local `Qwen3-VL-8B` 2D bbox grounding on the Stage 1 draft so each tile receives only present `<Picture N>` references (sequentially renumbered, absent `<Subject>` clauses pruned; explicit `on` / `off` overrides available; validated on Sofia `#10` 2K `Tessera HQ6`: `100%` eliminated the cloned Bender head where `tile_safe` alone failed at `σ=0.90`, `5.0 min` faster `40.9 → 36.0 min`, `-12.7%` cleaner worst-edge seam). Optional `--input-grain <0..25>` (e.g. `6` luma-only lossless micro-grain before cropping) adds subtle micro-relief (`+4.2%` rusted metal / `+15.4%` distant villa `lap_var`, zero dark-sky flicker). Keep `tessera_lms` (`B4p`, 3-step `0.90,0.65,0.35,0.0`), `tessera_lms_hq5` (`B4m`, `0.75→0`), and **`taomate_refvsr` (`#452` standalone FP32 `r128`, 2-step `denoise=0.5`, 2.5× faster, exact `2.0×` framing)** selectable beside it. Use **`RelayVSR ×2`** as the default fast 4K post-finisher (`tools/relay_video.py`, `upscale.relayvsr`, `color-fix=lab` default for optional `SeedVR2 3B` / `7B Sharp`). Pin **`TELA_VRAM_BUDGET=18gb`** and **`TELA_GPU_LIMIT=80`** on Windows 24 GB RTX 4090 to eliminate WDDM swap lag with 0% quality loss (enforced across launchers, `executor.py`, `h3_tessera_refine.py`, `h3_sam3_crop_stitch.py`, and `relay_video.py`). The previous default **IC up4_nosharp (`B2`)** (`tools/open_h3_regenerate.py --ic-sampler up4_nosharp`, Ref2VA, four fixed steps starting at sigma `0.923077`, `time:fold + hyperflow + ic`, without `sharp.safetensors`, full draft as a video reference, Spark ON, `:max` image refs) remains explicitly selectable alongside `IC up4` (with Sharp), `IC hf8`, `up3`, `up3_full`, and standard Regenerate. Global `--ref-image-size` and per-reference `--ref-size` / `:<size>` / Flow card overrides are supported across Stage 1 and Stage 2 (`h3_1_5mp` preserves the legacy 1.5 MP cap). The owner chose [draft #10](Monociclo_Compare/Sofia_Spark_OFF_06_08_09/Compare.html) as the default (`turbo_8step_dynamic_cfg`, Dynamic CFG base 1.1, schedule `0.9 1.1 3.0 0.0`) and #09 second (`turbo_8step`, CFG 1). Both use Turbo 8step at 80%, eight Euler steps and Spark off. Keep draft Sigma Refiner on by default (+1 final-interval step, e.g. 0.5771 on Turbo v4; off automatically for pdd_8step) and keep Distance Attention off unless requested independently. Use #09 for Prompt Relay and explicit draft windows. Preserve Turbo v4 at 100% as the third option. To select the previous standard Regenerate profile use --refine-steps 5 --start-sigma 0.48 or video_pipeline=open_h3_regenerate. Keep the three-step profile for baseline runs and select the fourth-step Sigma Refiner explicitly for tests.

**Draft LMS Enhance 1× (`ours_taomate_ref`, Smart Default `auto`):** `tools/h3_lms_restore.py`, Tela Flow `upscale.lms_restore` / `lms_author_restore_1x`, and `h3.draft` / `h3_regenerate_workflow.py` / Studio / MCP (`--draft-lms-enhance {auto,on,off}`, default **`auto`**, `--draft-lms-preset {ours_taomate_ref,author_lms,author_lms_13}`, default **`ours_taomate_ref`**) promote `ours_taomate_ref` (`Ref2VA INT8 + TaoMate-H3:1.0:branch + LMS v1.0 r64:0.85:branch`, `--canvas + --ref`, `euler`, `knots=0.90,0.74,0.58,0.40,0.20,0.0`, `shift=6/6`, `Spark OFF`, `H3-VAE-MT FP16`, `+40.6% lap_var` with 1:1 framing). Both fixed author presets (`author_lms` / `author_lms_13`: `--canvas + --extend :at=0:no-audio:soft`, `--audio generate`, `TaoMate-H3:1.0:branch + LMS:{1.0|1.3}:branch`, `knots=0.85,0.70,0.54,0.38,0.20,0.0`, `shift=6/6`) are glitch-free, preserve source colorimetry and VHS flashes (`author_lms`: `PSNR=25.80 dB`, `ΔE76=5.45`, `f115_ΔE76=13.07`, `+38.4% lap_var`; `author_lms_13`: `+54.6% lap_var`), and are selectable everywhere. In **`auto`** mode, 1× LMS runs **ON** automatically for **all** drafts — both standalone (`--draft-only`, `RelayVSR ×2`, `media.export`, `h3.sam3_refine`) **and before 2K upscaling (`Tessera HQ6` / `IC 2K` / `Classic 2K`)** whenever the LMS weights are installed (validated on Sofia `#10` 2K `Tessera HQ6` A/B: `+6.84%` global / `+8.53%` face / `+14.33%` road / `+23.68%` facade `lap_var`, `-2.9%` cleaner latent tile seams, zero halos), updating both `draft.mp4` and `draft.safetensors`. Human UIs and agents can explicitly override `on` (strict weight check) / `off` (fast raw draft) and preset.

## Reference Image Size (`:match` / `:max` Defaults)

Keep `:match` (`comfy_match`) as the default reference image size for single-pass generation in Studio (`standard` / image / swap) and Tela Flow (`tela_native` / `tela_image`), and keep `:max` (`comfy_max`) as the default for two-pass **Open H3 Regenerate 2K**. When launching a single-pass generation through an agent rather than setting per-reference sizes manually, always ask upfront whether specific references (such as faces or key hero details) should be upgraded to `:max` — and which ones — instead of silently downscaling them (e.g. to `:0.25mp`).

## No Silent Shortcuts or Quality Trade-offs

Never silently shorten frame count / duration, reduce resolution, downscale references, lower step count, or swap models/LoRAs/profiles to speed up or "optimize" a generation or test. Always run at the full requested parameters, or explicitly ask the user for approval before applying any shortcut or quality/speed trade-off.

## Mandatory Pre-Flight Enhancer Summary & `Motion_Repair` Warning

Before starting **any** video generation or refinement run, print a concise, human-readable **pre-flight summary** listing every active enhancer and its exact parameters (draft profile, LoRAs, `Motion_Repair`, Draft Sigma Refiner, Distance Attention, **`Draft LMS Enhance 1×` (`auto`/`on`/`off`)**, Spark, CodecOPSD/`--ref-tokens`, reference sizes, Stage 2 recipe/σ knots/`prompt_mode`/`tile_ref_filter`/`input_grain`, and `SAM3` crop vs source box / `min_segment_frames`).

Whenever **`Motion_Repair`** (`--draft-profile turbo_v4_mr05` or `--draft-motion-repair > 0`) is enabled, **explicitly warn the user and ask whether they want it ON or OFF**: it boosts sharpness/stability (`lap_var +47%` in the full A/B cycle and cleaner roads on `f345`), **but slightly shifts camera trajectory compared to the uploaded video reference**.

Whenever **`Draft LMS Enhance 1×`** (`ours_taomate_ref` / `author_lms` / `author_lms_13`) is active (`on` or `auto` with installed weights), explicitly surface its 2 caveats: **(1) `+4..12 min` extra runtime** (`Ref2VA + H3-VAE-MT FP16`), and **(2) 1-frame VHS/glitch temporal blending** (apply glitch/flash post-effects *after* LMS, pick `author_lms` to preserve color flashes better than `canvas+ref`, or set LMS to `off` for fast raw previews / pre-glitched footage). *(Verified on Sofia `#10` 2K `Tessera HQ6`: running LMS 1× before Tessera HQ6 improves sharpness `+7..24%` with cleaner seams and no over-sharpening halos.)*

Multi-tile `Tessera` shots are protected by **`--tile-ref-filter auto`** by default (local `Qwen3-VL-8B` per-tile `<Picture N>` filtering). For wide shots with empty sky/water tiles or composite collage sheets containing stray pilots/characters, pair it with **`--prompt-mode tile_safe`** and clean single-subject reference crops (see `001_robbie_dream` and Sofia `#10` 4-way A/B in [`knowledge_base/08_tessera_and_sam3_refinement/SKILL.md`](knowledge_base/08_tessera_and_sam3_refinement/SKILL.md)).

## SAM3 Floating-Mask Defaults, Escalation & Halo Fix

- **Default `lora_preset`:** keep **`taomate_lms`** as the default in `tools/h3_sam3_crop_stitch.py` and Tela Flow (`h3.sam3_refine`). Flow and CLI also expose LoRA weight (`lora_strength` / `--lora-strength`, `-1` = preset auto, `0` = off, `>0` = override or multiplier) and custom LoRA file (`lora_file` / `--lora-file` + `--lora-mode`).
- **Escalation order on artifacts/erasure:** if `taomate_lms` drops objects, blurs props, or erases the subject in dust (as seen in `car_ferrari_v5`), escalate first to **`base_25`** or **`ref2v_turbo_v4`**, then **`ref2v_turbo8`**, and inspect the working mask overlay (`*_mask_preview.mp4/.jpg` / Flow `👁 Превью маски`).
- **Full-length tracking (`0..N-1`):** track objects across the entire clip including exits off-frame and re-entries, keeping the same mask shape/proportions; subtract foreground occluders **without** running `fill_segment_mask_gaps` over occluded frames.
- **Mandatory mask-overlay video output (always):** for **every** mask-based generation, refinement, or custom batch run (including scripts calling `build_tela_refine_command` / `tela.exe` directly outside `h3_sam3_crop_stitch.py run`), **always** render `*_mask_preview.mp4` (+ `*_mask_preview.jpg`) via `render_working_mask_preview(...)` using the **exact** working mask and parameters from that run (`grow_px`, `grow_shape`, `feather_px`, `feather_mode`, `stitch_grow_px`, `stitch_feather_px`, `mask_close_px`, `mask_smooth_frames`, `reverse_shot`/`reverse_segments`, `32×32` token grid), record `mask_preview_mp4` / `mask_preview_jpg` in `.report.json`, and **always provide a clickable link to that video to the user** so problem areas are immediately visible. Never reuse a preview rendered with different mask settings. In **Tela Flow**, `h3.sam3_refine` shows the generated `mask_preview_mp4` both before run (`👁 Превью маски`) and after run/reload/history (inline `Видео / Маска / ↗ MP4` toggle on the node card + inspector & provenance players).
- **Adjacent-segment seam continuity (causal 9-frame overlap):** never butt two independently rendered `<=124f` active segments back-to-back with 0 overlap (e.g. `s0 f0..f115` → `s1 f116..f231` caused a jarring scale/shape jump: `car_mad=50.52 / 44.36`). Always prepend **9 rendered context frames** from the previous segment (`3` exact causal VAE slots: `{0}, {1..4}, {5..8}`) with **`mask = 0`** into the next segment's `124f` canvas (`v6 seamfix` cut `f115→f116` `car_mad` from `50.52→26.83` on `turbo_v4` and `44.36→26.73` on `base_25`, matching `BASE=25.58`).
- **Warm halo prevention & promoted `RUN B` defaults (`PR #15375` + `PR #15988`):** the yellow rim over sunlit edges behind `replace` targets was caused by workflow mask bloat (`grow_px=24` square dilation → `16×16×4` latent max-pool → `2×2` DiT patch max-pool = `~45–65 source px` moat at `feather=0, diff_diffusion=off`) plus wide stitching (`stitch_grow=12, stitch_feather=14`) and missing `token_align`/velocity sync — **not** by a LoRA bug. Patched `bin/tela.{exe,dll}` (backup: `bin/tela_0520.{exe,dll}`) and promoted Python/Flow defaults now use **`grow_shape=round`**, **`feather_mode=outward`** (`max(core, blur(dilate(core)))`), **`diff_diffusion=on`**, **`diff_diffusion_softness=0.2`**, **`mask_token_align=on`**, **`k_mask_levels=256`**, `grow=6/feather=6/stitch=0/5/close=0` (`refine_face`/`refine_object`/`replace`; `remove`: `18/10/4/10/2`), cutting raw halo `yb>25` by **`−79.1%`** on `s1` and **`−78..82%`** on `s2`. Optional flags: `--crop-planner lp_tracked` (deterministic HiGHS LP, `0` box clips on `sofia s1` / `bender s2`, `ema` stays default for smoother fast-approach pans) and **`--reverse-shot`** (verified on `s2`: `+13.6%` mean `lap`, **`+28.4%`** on `f359`).

## Character & Garment Swap (`09`) & Scene Injection (`10`) Defaults

- **Multi-cut character swap (`>124f`):** **never** run maskless character-swap LoRAs (`viggle_remake_fro`, `akatz_v15`, `kobe_v1`, `alisson_v11`, `alisson_preprocessor_map`) single-pass on multi-cut clips `>124f` (all 5 shift cut timing past `~f139`). Always use **`openjutsu_grey_mannequin`** (`--replace-mode grey_mannequin --full-frame --detail-contrast -0.2`, `CFG 1.0`, `grow=24 round / feather=14 outward`, `dd_soft=0.55`, `RAW` output + verbatim untouched cutaways, AAC mux **without `-shortest`**). Reserve `viggle_remake_fro` (`≤124f` fastest fallback) and `alisson_preprocessor_map` (`≤124f` 2+ similar actors) for short single shots.
- **15s bright/chrome vehicle or large-object swap:** use **`object_swap_openjutsu_hybrid_15s`** (`--replace-mode flat_grey --work-size 1344x576 --upscale-composite relayvsr_x2`), plus zoom crop + `--reverse-shot-auto` for small segments (`median_bbox_w < 160 px`).
- **Clothing replacement (primary default = Universal Garment Try-On v3.2):** use **`wearact_openjutsu_hybrid`** (`tools/garment_tryon_hybrid.py --mode hybrid`; keep `wearact_tryon` for `58.8s` fast previews) and preserve its 4 verified invariants:
  1. Clean garment ref onto neutral grey `L_bg` (`[88..124]`) + highlight soft-knee `[188..255]→[188..218]` when `video_p99_luma < 215`.
  2. Pure smooth scale-invariant Gaussian grey mannequin in `<Video 1>` (**zero `CLAHE`/`DoG`**), while **`--canvas` (`canvas_pad.mp4`) stays untouched native `work_src`** (never paint dilated grey onto `--canvas`).
  3. Temporal `k=5` smoothing + curvilinear Euclidean `distanceTransform` collar ramp (prevents detached head / black collar paste-back).
  4. 2-pass sliding `20f` sub-window Stage 5.5 (`CFG 1.8 → 2.1`, checking `mannequin_mad<14`, `low_sat_vs_ref`, `unchanged_src_garment`, and `wrong_garment_hue`; merge adjacent shots **only** when at least one is `<22f` and `combined ≤ 96f`), plus mandatory `*_mask_preview.mp4` link.
- **Maskless scene injection + horror glitch (`≤124f`):** for inserting a brand-new character/creature into live footage without a mask, follow [`knowledge_base/10_ref2va_scene_injection_and_glitch/SKILL.md`](knowledge_base/10_ref2va_scene_injection_and_glitch/SKILL.md) (`Ref2VA INT8 base_25`, muted `<Video 1>`, `--audio generate`, `night_grade_and_glitch.py`).
