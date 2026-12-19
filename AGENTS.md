# `tela` Agent Instructions

For the local Windows installation, read [START_HERE.md](START_HERE.md) first. Verify write access to `V:\Tela_Output` and `V:\Tela_Cache` before rendering. Keep new outputs on V: and existing project files in place.

## Project Knowledge Base (Скиллы-Проекты)

Reusable project pipelines, animation/previz styles, Neon & Astra playbooks, and accumulated experiment logs live in **[`knowledge_base/`](knowledge_base/INDEX.md)**:
- **[`knowledge_base/INDEX.md`](knowledge_base/INDEX.md)** — registry of all active project skills (human guide: **[`knowledge_base/00_Knowledge_Base_Guide_RU.pdf`](knowledge_base/00_Knowledge_Base_Guide_RU.pdf)**).
- **[`knowledge_base/01_previz_blocking_animation/SKILL.md`](knowledge_base/01_previz_blocking_animation/SKILL.md)** — complete Neon + Astra 3D previz (`v4fl_marked` 1/4 Ref-VAE default across `marked`/`cubes_color`/`cubes`/`detailed`, plus selectable `v4ref`, `base25`, ControlNet **A–D**, and 2K Regenerate).
- **[`knowledge_base/02_narrated_2d_cartoon/SKILL.md`](knowledge_base/02_narrated_2d_cartoon/SKILL.md)** — рисованный 2D-мультфильм по фонограмме, от режиссуры и превиза до проверки дублей, шумов и английских субтитров.
- **[`knowledge_base/07_banodoco_hivemind/SKILL.md`](knowledge_base/07_banodoco_hivemind/SKILL.md)** — быстрый read-only поиск практик, настроек, LoRA и воркфлоу по **MiniMax-H3** в живой базе Banodoco Hivemind (`banodoco/hivemind` + `brain-of-bndc`).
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

Use **[docs/TELA_FLOW_AGENT_GUIDE.md](docs/TELA_FLOW_AGENT_GUIDE.md)** whenever operating or extending **Tela Flow** (`tela_flow/`, launcher **[start_tela_flow.bat](start_tela_flow.bat)**, 11 packs / 28 nodes / 23 templates). Always query `/api/flow/engine` and `/api/flow/catalog`, validate graphs with `POST /api/flow/plan` before `POST /api/flow/run`, inspect `[tela:perf]` telemetry, keep sessions/cache/temp strictly on `V:` (`V:\Tela_Output\Sessions`, zero hardlinks), and preserve Open H3 `#10` defaults. For 3D previz / blocking (`v4fl_marked` 1/4 Ref-VAE default across 4 styles, with selectable `v4ref`/`base25` and `:prompt` + ControlNet Depth presets **A–D**), follow **[docs/BLOCKING_WORKFLOW_GUIDE.md](docs/BLOCKING_WORKFLOW_GUIDE.md)**.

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

Keep Spark off for all new drafts in Tela and Studio, including Turbo v4 and Turbo 8step. Keep Spark on for Regenerate 2K (IC, standard and tiled). The owner chose this after reviewing vehicle motion in [the Spark comparison](Monociclo_Compare/Turbo8_080_NoDistance/Compare_05_06_Spark.mp4). Verify both stage settings in the workflow manifest. Only use Spark on a draft for an explicitly requested comparison.

Distance Attention is off by default for new Turbo drafts. To enable [preset B](Monociclo_Compare/Distance_Faces/REPORT.html), pass `--draft-distance-attention` to the workflow or set `draft_distance_attention=true` in MCP. Apply it only to the first two draft steps. Keep it off in Regenerate 2K. This choice is independent of Sigma Refiner. Dynamic CFG runs only in single-window drafts. Keep CFG 1 for Regenerate 2K.

Keep CodecOPSD off by default (`--ref-tokens full`) across Tela, Studio, MCP, and Tela Flow. The weights and UI/CLI switches remain installed for opt-in use only. The owner selected this after reviewing the A/B comparisons (`V:\Tela_Output\CodecOPSD_AB_Tests\01_AIBrief_Ref\Compare.html` and `V:\Tela_Output\CodecOPSD_AB_Tests\02_Riviera_Blocking_1344\Compare.html`), as CodecOPSD degrades final visual fidelity.

Use [the shared Tela and Studio workflow](docs/OPEN_H3_REGENERATE.md) for two-pass 2K generation. Pass the fresh native draft latent, original prompt, and ordered source image references together into Regenerate. The default is **IC up4_nosharp (`B2`)** (Ref2VA, four fixed steps starting from the 3D-upscaled latent at sigma `0.923077`, `time:fold + hyperflow + ic`, without `sharp.safetensors`, full draft as a video reference, Spark ON) with image references defaulting to **`:max` (`comfy_max`, short edge <= 2048 px, never upscaling, auto-converted to numeric `:<mp>mp` for the `0.5.18` Regenerate binaries)** — selected by the owner for lower noise and jitter after comparing `V:\Tela_Output\Sessions\2026-12-15\002_riviera_chase_15s\Compare_ExpB_Stage2_2688.html` (`B2_ic_up4_nosharp_2688.mp4` vs `B_max_sigma_ic_hf8_max_2688.mp4`). `IC up4` (with Sharp), `IC hf8`, `up3`, `up3_full`, and standard Regenerate remain explicitly selectable. Global `--ref-image-size` and per-reference `--ref-size` / `:<size>` / Flow card overrides are supported across Stage 1 and Stage 2 (`h3_1_5mp` preserves the legacy 1.5 MP cap). The owner chose [draft #10](Monociclo_Compare/Sofia_Spark_OFF_06_08_09/Compare.html) as the default (`turbo_8step_dynamic_cfg`, Dynamic CFG base 1.1, schedule `0.9 1.1 3.0 0.0`) and #09 second (`turbo_8step`, CFG 1). Both use Turbo 8step at 80%, eight Euler steps and Spark off. Keep draft Sigma Refiner on by default (+1 final-interval step, e.g. 0.5771 on Turbo v4; off automatically for pdd_8step) and keep Distance Attention off unless requested independently. Use #09 for Prompt Relay and explicit draft windows. Preserve Turbo v4 at 100% as the third option. To select the previous standard Regenerate profile use --refine-steps 5 --start-sigma 0.48 or video_pipeline=open_h3_regenerate. Keep the three-step profile for baseline runs and select the fourth-step Sigma Refiner explicitly for tests.

## Reference Image Size (`:match` / `:max` Defaults)

Keep `:match` (`comfy_match`) as the default reference image size for single-pass generation in Studio (`standard` / image / swap) and Tela Flow (`tela_native` / `tela_image`), and keep `:max` (`comfy_max`) as the default for two-pass **Open H3 Regenerate 2K**. When launching a single-pass generation through an agent rather than setting per-reference sizes manually, always ask upfront whether specific references (such as faces or key hero details) should be upgraded to `:max` — and which ones — instead of silently downscaling them (e.g. to `:0.25mp`).

## No Silent Shortcuts or Quality Trade-offs

Never silently shorten frame count / duration, reduce resolution, downscale references, lower step count, or swap models/LoRAs/profiles to speed up or "optimize" a generation or test. Always run at the full requested parameters, or explicitly ask the user for approval before applying any shortcut or quality/speed trade-off.
