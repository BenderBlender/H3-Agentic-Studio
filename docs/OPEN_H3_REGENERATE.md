# Open H3 Regenerate 2K workflow v10

Use this workflow for H3 video generation followed by a 2K refinement of the same latent. Tela Studio and the command line call the same script, `tools/h3_regenerate_workflow.py`. The validated runtime is Tela v0.5.18 on the RTX 4090 with the standalone CUDA PyTorch 2.11 environment.

## Reproducible draft references

The shared CLI and Studio workflow sets `quant=vae-video-enc=fp16` for every draft with image references (presets #10, #09, and Turbo v4) and also passes `--quant vae-video-enc=fp16` (or `quant=vae-video-enc=fp16` in `tools/h3_regenerate_tiles.py`) in Stage 2 (`tools/open_h3_regenerate.py` IC and standard modes) whenever image references or Tail frame guides are supplied. Check `draft_vae_encode` and `refine_vae_encode` in the plan and `workflow.json` manifest: each is `"fp16"` when inputs are encoded for that pass and `null` otherwise. Video decoding (`vae-video-dec`) keeps its own settings.

Published `.regenerate` bundles are copied out of `TemporaryDirectory` via `publish_bundle` before renaming into place so nested files and folders inherit the output directory's Windows ACL instead of retaining a private temporary DACL.

The previous INT8 reference path accumulated normalization statistics in variable order. For a repeat test, keep the seed, prompt, ordered images, model files, runtime, device and text cache fixed. Compare the latent and decoded frames against an FP16 baseline. Keep the approved original #10 latent for its exact composition. See the [two-run verification](../Monociclo_Compare/Sofia_Spark_OFF_06_08_09/Repeatability_10/REPORT.md).

## X2 Detail VAE

After [comparing #10, #11 and #12](../Monociclo_Compare/Sofia_Spark_OFF_06_08_09/Compare_10_11_12.html), the owner kept #10 as the default. Leave both X2 preview and B32 reference enhancement off for new jobs. Use the original images and the native draft decoder. Regenerate 2K remains enabled in the two-pass workflow.

Enable **Save X2 Detail VAE preview** in Basic or Pro, use `draft_x2=true` in MCP, or add `--draft-x2` to the workflow. This opt-in export also works with `--draft-only`. The full checkpoint is discovered under `vae/H3/04_MiniMax-H3-X2-Detail-v1`, `vae/H3` or `vae`. The CLI also accepts `--draft-x2 PATH`. The original `*_draft.mp4` and `draft.safetensors` remain the inputs to Regenerate. The extra `*_draft_x2.mp4` doubles both draft dimensions, including 1344 × 768 → 2688 × 1536. Check the `draft_x2` section in workflow.json for the requested export and settings.

[Mode 1 in the model card](https://huggingface.co/speach1sdef178/MiniMax-H3-X2-Detail-VAE) uses the full MiniMax-H3-X2-Detail-v1 checkpoint (SHA-256 `2296840f4acedcaa976688e7d7b97f7bf570b136e400385d3f46224011897aac`). The isolated worker calls [MiniMax H3 VAE Decode (fast)](https://github.com/TripleHeadedMonkey/ComfyUI-MiniMaxH3_LatentUpscaler) directly with spatial tiling 256/64, CPU output and temporal tiling off. The node converts 12 packed channels via PixelShuffle ×2. The worker uses the native H3 video tensor, trims temporal padding to the manifest frame count and copies the original AAC. Mode 2 (B32) is a separate RGB preprocessing step. Only #12 used it before generation. The X2 preview checkbox controls decoding alone.

The local runtime uses the installed ComfyUI Python and node files without starting its server. Override `TELA_X2_PYTHON` and `TELA_COMFYUI_DIR` together if needed. To decode an existing bundle with no new diffusion pass, use the following PowerShell command from the project root, setting `$bundle` and `$dest` to the bundle directory and an unused MP4 path.

~~~powershell
$comfyRoot = 'M:\ComfyUI-Easy-Install_9_work_1\ComfyUI-Easy-Install'
$vae = 'M:\Models\vae\H3\04_MiniMax-H3-X2-Detail-v1\MiniMax-H3-X2-Detail-v1.safetensors'
& "$comfyRoot\python_embeded\python.exe" -B tools/h3_draft_x2.py --bundle $bundle --vae $vae --output $dest --comfyui-dir "$comfyRoot\ComfyUI"
~~~

## Studio

**Spark is off for drafts and for Tessera 2D Tiles (`tessera_lms_hq6`, `tessera_lms`, `tessera_lms_hq5`, `taomate_refvsr`), and stays on for legacy Regenerate 2K (`open_h3_regenerate.py` IC/standard/tiled).** On `Tela v0.5.26-hq` (2026-12-22), `tools/h3_tessera_refine.py` and Tela Flow `h3.tessera_refine` default to **`tessera_lms_hq6`** (5 Euler steps `0.90,0.74,0.58,0.40,0.20,0.0`, `seam-overlap=96`, `2D_Conv_v1` tier 3, auto **`H3-VAE-MT FP16`** decoder, `Spark OFF`), keeping `tessera_lms` (`B4p`), `tessera_lms_hq5` (`B4m`), and standalone **`taomate_refvsr`** (`#452`) selectable alongside. Windows 24 GB launchers and Python runners default to **`TELA_VRAM_BUDGET=18gb`** and **`TELA_GPU_LIMIT=80`** (`RelayVSR x2` default 4K post-finisher). Studio Basic, Pro, MCP and the Tela workflow use dense attention for every draft, including `--draft-only`. The general Spark selector belongs to single-pass rendering. Studio's separate Turbo v4 draft preset also selects dense attention.

The owner selected this policy after reviewing vehicle motion in [drafts 05 and 06](../Monociclo_Compare/Turbo8_080_NoDistance/Compare_05_06_Spark.mp4). The second pass keeps CFG 1. The Studio plan, output metadata and `workflow.json` record `draft_spark` and `refine_spark` separately. For a draft-only run the second value describes the planned refinement.

**Distance Attention is off by default for new Turbo v4 and Turbo 8step drafts.** Basic and Pro share the **Distance Attention · draft only** checkbox under Draft Sigma Refiner. The two toggles are independent. When enabled, preset B applies Distance Attention only to the first two draft steps with spatial scale 15 and temporal scale 2. The standard sigma range is 1 to 0.98. Custom Turbo step counts use an adjusted cutoff when needed to limit the mask to the first two steps. The second pass receives the original latent, images and prompt with no distance mask.

Use `--draft-distance-attention` to enable preset B or `--no-draft-distance-attention` to disable it explicitly. MCP accepts `draft_distance_attention` as a boolean and defaults to `false`. Studio restores the saved choice when present and leaves the checkbox clear when the field is missing. The manifest records this value, `draft_distance_params` and `refine_distance_attention`. PDD and base-25 CLI drafts do not use Distance Attention. The single-window Turbo 8step worker implements both mask settings. Turbo v4 and windowed drafts use `bin/h3_distance.dll` for the optional mask. [Studio screenshot](../Monociclo_Compare/Distance_Faces/Studio_B.png) · [A/B/C study](../Monociclo_Compare/Distance_Faces/REPORT.html).

1. Basic and Pro start with **Open H3 Regenerate 2K IC · up4 no-sharp** (`B2`: Ref2VA, four steps from the 3D-upscaled latent at σ `0.923077`, without `sharp.safetensors`). This is also the default on both Tela Regenerate command lines and for new single-image, multireference or text video jobs via MCP (legacy `IC hf8`, Sharp `up4`, `up3`, `up3_full`, and standard 5-step Regenerate remain selectable). The default draft is #10 with Dynamic CFG.
2. Choose the output format and a duration up to 15 seconds. Use standard video for one image or multi-reference video to supply images in `<Picture N>` order. By default both Stage 1 and Stage 2 use `:max` (`comfy_max`: short edge up to 2048 px, never upscaling, automatically converted to numeric `:<mp>mp` for the `0.5.18` Regenerate binaries). You can override the global or per-reference size via Studio's reference-size selector, Tela Flow per-card controls, `--ref-image-size`, or per-reference `--ref-size` / `:<size>` (use `h3_1_5mp` for the legacy 1.5 MP cap).
3. Enter the prompt and run generation. Studio queues one job for both stages. The first-pass `*_draft.mp4` appears in the video gallery while Regenerate works. The final MP4 is saved in the same directory.

| Output | Draft grid | Final grid |
|---|---|---|
| 16:9 | 1344×768 | 2560×1440 |
| 21:9 | 1344×576 | 2688×1152 |

**Draft preset** follows the [four-draft comparison](../Monociclo_Compare/Sofia_Spark_OFF_06_08_09/Compare.html) in Basic, Pro, MCP and the workflow CLI.

| Preset | CLI and MCP profile | LoRA | Euler steps | Draft CFG |
|---|---|---|---|---|
| #10 (default) | `turbo_8step_dynamic_cfg` | Turbo 8step 80% | 8 | Dynamic |
| #09 | `turbo_8step` | Turbo 8step 80% | 8 | 1 |
| Turbo v4 | `turbo_v4` | Turbo v4 100% | 6 | 1 |
| Turbo v4 + Motion_Repair 0.5 *(⚠ camera shift!)* | `turbo_v4_mr05` | Turbo v4 100% + `Motion_Repair:0.5:branch` | 6 | 1 |

**Draft Sigma Refiner** and **Distance Attention** are independent: Draft Sigma Refiner defaults to on (off automatically for `pdd_8step`), while Distance Attention defaults to off. Sigma Refiner adds one Euler evaluation. The default #10 schedule uses base CFG 1.1 with `0.9 1.1 3.0 0.0` (low, high, start σ, end σ). Across the eight steps the effective CFG rises from 1.033333 to 1.057895. The draft process sets the schedule only for #10. Check `draft_library`, `draft_dynamic_cfg`, `draft_cfg_base`, `draft_cfg_schedule` and `refine_dynamic_cfg` in the manifest. Prompt Relay and explicit draft windows default to #09. Selecting #10 explicitly requires a single draft window.

Both single-window 8-step profiles use `bin/h3_draft_cfg.dll` on this RTX 4090. This is the identical native worker used for #09 and #10, installed from `work/dynamic_cfg_draft/h3_distance.dll`. See [build notes](../tools/distance_attention/README.md). The [Studio temperature control](STUDIO_THERMAL.md) operates independently of both passes' sampling schedules.

The IC controls show a fixed starting σ. Click **Adjust σ in Regenerate (5 steps)** to switch profiles. The previous **Open H3 Regenerate 2K (5 steps)** profile starts at sigma **0.48**. In Basic and Pro use **Starting σ · second pass** to adjust the noise applied to the enlarged draft. Lower values retain more of the source and can keep existing blur. Higher values let the model redraw more detail and can change identity. The draft Sigma Refiner checkbox only controls the first pass.

| Standard second pass | Euler schedule |
|---|---|
| 3 steps | `0.48, 0.36, 0.12, 0` |
| 4 steps | `0.48, 0.36, 0.24, 0.12, 0` |
| 5 steps (standard Regenerate) | `0.48, 0.42, 0.36, 0.24, 0.12, 0` |

The package and the two Tela command line tools accept `--start-sigma 0.32`, `0.48`, `0.8` and `0.909375`. MCP uses `regenerate_start_sigma`. The legacy standalone test package keeps its three-step duration. To reproduce an older render, supply its saved sigma and step count explicitly.

## Regenerate IC

Select an IC profile in either video menu. The corresponding CLI option works in the full workflow and the second-pass worker. The usual five-step recipe remains the default for standard Regenerate.

| Studio | Command line | MCP video_pipeline | Start |
|---|---|---|---|
| IC up3 | `--ic-sampler up3` | `open_h3_regenerate_ic_up3` | Upscaled latent, sigma 0.834942 |
| IC up3 with the full Qwen context | `--ic-sampler up3_full` | `open_h3_regenerate_ic_up3_full` | Upscaled latent, sigma 0.834942 |
| IC up4 no-sharp (`B2`, previous Stage 2 default) | `--ic-sampler up4_nosharp` | `open_h3_regenerate_ic_up4_nosharp` | Upscaled latent, sigma 0.923077, no Sharp LoRA |
| IC up4 (with Sharp) | `--ic-sampler up4` | `open_h3_regenerate_ic_up4` | Upscaled latent, sigma 0.923077 |
| IC hf8 | `--ic-sampler hf8` | `open_h3_regenerate_ic_hf8` | Pure noise, sigma 1 |

Each profile sends a second copy of the original native draft latent to Ref2VA as the video reference, with conditioning strength 0.999. Qwen receives the draft frames, the ordered source images and the NVIDIA enhancement instruction followed by the original caption. IC uses a fixed HyperFlow grid, Euler, CFG 1 and Sharp 1 (`up4_nosharp` omits `sharp.safetensors`). Tail, spatial strips, manual starting sigma and segmented prompts belong to standard Regenerate. The render uses frozen silent audio latents. The final export copies the draft soundtrack.

This local implementation uses the Tela 0.5.18 INT8 Ref2VA checkpoint, the separate worker under `work/regenerate/ic/bin`, the existing decoder, Spark and windowed sampling for long shots. NVIDIA's reference uses a full transformer, 124 frames and a single draft video as reference. The local path adds the original image references when supplied. The 21:9 grid and longer durations are Tela extensions.

In a windowed IC render the video model reads the full draft latent across all windows. Qwen receives every twelfth RGB frame from the first window. On the ten-second night test the first window covers 124 frames and supplies 11 samples through 5.00 s. The separate `tools/build_h3_ic.py --full-context` build in `work/regenerate/ic/bin_full` lets Qwen sample the whole guide for comparison. The test uses 21 samples including the repeated last frame in the padded guide. This build leaves Studio and the default worker unchanged.

The time overlay contains 50 block projections and the output head. It combines the local checkpoint curve, the HyperFlow offsets calculated from Ref2VA by WanGP and the 50 Sharp curve branches. The eight generated times occupy eight columns. Reference video and fixed audio use separate modality channels of the bias. The worker checks the grid before sampling. Use only with this Ref2VA checkpoint and the supplied HyperFlow settings.

Sources include [NVIDIA IC](https://huggingface.co/Efficient-Large-Model/Open-H3-Regenerate-2K-IC/tree/54a7104b204fb46486cf85c2f600942118186d57), [WanGP HyperFlow](https://github.com/deepbeepmeep/WanGP/blob/main/models/minimax_h3/hyperflow.py) and [the precomputed offsets](https://huggingface.co/DeepBeepMeep/MiniMax-H3/blob/bc4ff4c252410549ee91f5abb6c6e106d567b195/loras/minimax_h3_hyperflow_8step_lora_bf16.safetensors).

Studio looks for Turbo 8step in `loras/H3/Minimax-h3-Turbo` under the same root as the model weights. It finds the complete Regenerate model set in the configured extra or primary model directory and finds the Turbo v4 adapter pair in either directory's `loras` folder. This installation uses `M:\Models` and `V:\Tela_Models\loras`. The standalone Python runtime is `work\regenerate\python\python.exe`. Set `TELA_REGENERATE_PYTHON` before launching Studio to use another Python with CUDA PyTorch, NumPy, and safetensors. Tela, `h3.dll`, FFmpeg, and FFprobe are taken from `bin`.

## Tela for agents

Run from the Tela project directory on `M:`. Use a new output path under V:\Tela_Output after verifying write access. Model roots can remain on their existing drives.

```powershell
.\work\regenerate\python\python.exe -B -u .\tools\h3_regenerate_workflow.py `
  --models M:\Models --draft-lora-dir V:\Tela_Models\loras `
  --prompt-file .\prompt.txt --aspect 21:9 --frames 360 --seed 1963 `
  --ref .\reference_01.png --ref .\reference_02.png `
  --output V:\Tela_Output\videos\regenerate_21x9.mp4
```

Repeat `--ref` in `<Picture N>` order. Use `--refine-steps 3`, `--refine-steps 4` or `--refine-steps 5` for the second pass. These options explicitly select standard Regenerate. With no profile arguments the default is `--ic-sampler up4_nosharp` (pass `--ic-sampler hf8` for the 8-step noise-init pass). For standard Regenerate, `--sigma-refiner` is an alias for `--refine-steps 4`. `--frames 360` exports exactly 15.000 s at 24 fps. Tela trims padded internal frames at export. Studio MCP exposes the same profiles through `submit_video` with `video_pipeline` set to `open_h3_regenerate`, `open_h3_regenerate_3_steps` or `open_h3_regenerate_sigma`. Draft Sigma Refiner is on by default (except `pdd_8step`); pass `--no-draft-sigma-refiner` in the CLI or set `draft_sigma_refiner` to `false` in MCP to disable it.

For controlled CLI comparisons, choose `--draft-profile turbo_v4`, `turbo_8step` or `base_25`. With draft Sigma enabled, the profiles use 7, 9 and 25 Euler steps respectively. The last profile uses 24 regular steps and one Sigma step and disables all first-pass LoRA. Each profile feeds its own native latent into the same Regenerate 2K pass.

The full workflow and the second-pass CLI treat `--start-sigma`, `--refine-steps`, `--sigma-refiner`, spatial tiling and Tail as standard Regenerate options. Segment prompts also select standard Regenerate in the full workflow. An explicit IC profile rejects incompatible options. In Studio and MCP, choose `standard` for native single-pass video. The application preserves untagged historical jobs as native single-pass jobs. For API calls, tag the pipeline explicitly when sending custom native sampling settings.

### Optional controls

- **Prompt by segment** is a separate Studio pipeline and MCP `video_pipeline: open_h3_regenerate_relay`. In the CLI, add `--prompt-by-window` and separate two or three draft prompt segments with `||`. Repeat shared appearance and style details in each segment. Tela uses overlapping draft windows and sends one prompt segment to each window. The second pass receives the complete text and original references. For a plain-prompt control run with matching draft windows, copy `draft_window_frames` and `draft_window_overlap` from the comparison manifest to `--draft-window-frames` and `--draft-window-overlap`.
- **Spatial tiling (low VRAM)** is available in both Studio modes, as `--spatial-tiles` in the CLI and `regenerate_spatial_tiles: true` in MCP. It splits the 2K sampling and decoding along the longer side and blends overlapping regions. Tela reserves part of the currently free VRAM for the CUDA context and other applications. An explicit `TELA_VRAM_BUDGET` overrides the calculated budget. The native upscaler still runs on the full latent. Two separate strips can change fine detail and processing time.
- **Tail frame guides** in Studio accept one or two optional images for the first and last published frames of the 2K pass. The CLI flags are `--tail-first` and `--tail-last`, and MCP accepts `tail_first_media_id` and `tail_last_media_id`. The workflow snapshots those images separately from the ordered references. They guide the composition and are intended for cuts that need a specific opening or ending frame. The generated frame can differ from its guide.

The `--draft-profile pdd_8step --no-draft-sigma-refiner` comparison uses the local FL2VA PDD-Acc overlay and branch adapters, eight native Euler steps and Spark off for the draft. The `--draft-lora-dir` must contain both PDD-Acc files.

Without draft flags the CLI uses #10. Select `--draft-profile turbo_8step` for #09. An explicit `--draft-lora-strength` overrides the selected preset for the first pass.
Use `--draft-profile turbo_8step --draft-steps 16` to compare 16 total draft Euler steps, including the extra final-interval step when draft Sigma is enabled.

## What passes between stages

- Tela's C API writes the native video latent out of the draft render as `draft.safetensors`, with layout `[1, 24, T, H/16, W/16]`. The original prompt and ordered image snapshots are saved alongside it. The 2K process requires this latent. IC uses it as a video reference. The hf8 canvas starts from noise. The other profiles initialize from the upscaled latent.
- The draft and standard Regenerate use MiniMax H3 FL2VA Pruned INT8 ConvRot. IC uses Ref2VA Pruned INT8 ConvRot. Both stages use Qwen3-VL 32B MiniMax H3 INT8. The default draft uses Turbo 8step branch LoRA at 80%, shift `12/3` and Dynamic CFG.
- Standard Regenerate uses the BF16 3D latent upscaler, the Open H3 Regenerate 2K LoRA and 50 Sharp AdaLN curves. The base knots are `0.48, 0.36, 0.12, 0`, shift is `6/6`, CFG is `1`, and the refine seed is `1766580932`. The Sharp adapter is fitted at the sampled sigmas for the selected profile.
- Longer 2K runs use native 124-frame windows with overlap and joint averaging. The final MP4 uses the draft AAC soundtrack. Both stages run directly in Tela.

The draft is published beside the final video as `<output stem>_draft.mp4` before the second pass starts. The sibling `<output stem>.regenerate` directory contains the draft MP4, `draft.safetensors`, `inputs/` and `workflow.json` with the seed, model paths, and hashes. Both the draft preview and the bundle are kept if the refine fails. To repeat only the refine, run `tools/open_h3_regenerate.py` with the bundle's `--input`, `--latent`, `--prompt-file`, and saved `--ref` paths in manifest order. Supply the same `--models`, `--size`, `--window-frames 124`, and a fresh `--output` path. Use the native `draft.safetensors` file from the same bundle as the preview.

Use `--draft-only` to inspect motion before starting the second pass. It saves the preview and native draft bundle using the same paths as a full run.

For IC replays pass `--ic-sampler` from `ic_sampler` in `workflow.json`. For standard replays explicitly pass both `--refine-steps` and `--start-sigma` from the saved manifest. For older bundles count the intervals in the saved `sigmas` list.

- **Current Stage 2 2K default (`B4p`, `σ=0.90→0`, `Spark OFF`):** `tools/h3_tessera_refine.py` / **Tela Flow** `h3.tessera_refine` (`--recipe tessera_lms`, `knots=0.90,0.65,0.35,0.0`, `spark=off`, `dc_match=frame`, `frame_match=dc_transient`, `video_ref_crop=per_tile`, `:max` refs; use `--prompt-mode tile_safe` on wide shots with empty sky/water tiles to prevent `<Picture N>` cloning seen in `001_robbie_dream`, and `--knots 0.75,0.50,0.25,0.0` `B4o` as calmer fallback).
- `tools/open_h3_regenerate.py` CLI and **Tela Flow** `h3.regenerate_ic` (`up4_nosharp` (`B2`), previous Stage 2 default, `Spark ON`) remain explicitly selectable for single-pass IC Regenerate 2K.

## Tessera 2D Tiled Refinement

For native 2D spatial tiling on high-resolution renders (2K/4K) without ComfyUI, use `tools/h3_tessera_refine.py` (or the **Tela Flow** node `h3.tessera_refine`).

- **Engine & design:** Drives `bin/tela.exe` (`tela_thermal.exe` when `TELA_STUDIO_DUTY_FILE` is set, `0.5.20` ABI v5) with `--decode=off -o tile.safetensors`. Because `tela.exe` forbids combining `latent --canvas` with `--mask`, tiles run in Tessera's **overlap-blend** mode: adjacent tiles expand across partitions by `--seam-overlap` (default `64 px`), run full-window sampling with even 32 px grid placement + per-tile draft video crops, match per-frame spatial DC (`--dc-match frame`), crossfade seams linearly in latent space via weighted accumulation (`tile_weight`), apply clip-wide transient exposure anchoring (`--frame-match dc_transient`), and decode once at `--knots 0.000001,0.0` (or via 2-strip `--decode-mode tiled`).
- **Built-in recipes (`--recipe`):**
  - `tessera_lms` *(Stage 2 default, `B4p`)*: `Ref2VA` + `TaoMate-H3` (`1.0:branch`) + `LMS v1.0 r64` (`0.85:branch`), `euler`, `knots=0.90,0.65,0.35,0.0`, **`spark=off`**, `dc_match=frame`, `frame_match=dc_transient`, `per_tile` video guide crop (`tile_safe` prompt mode recommended for wide shots with empty sky/water tiles).
  - `tessera_lms_hq5` *(`HQ 5-step`, `B4m`)*: same stack with 5 Euler steps (`knots=0.75,0.55,0.35,0.18,0.06,0.0`), **`spark=off`**, for minimal inter-window seam error (`seam_l1_mean=0.0091`). Pair with a focused Stage 2 prompt (identity/logo anchors, no Stage 1 timecodes or film-grain cues).
  - `tessera_split`: `Ref2VA` head (`er_sde`, `LMS 0.75`, `1.0->0.7`) handing off via exact noise-compensated canvas at `sigma=0.7` to `euler` tail (`LMS 1.0`, `0.7->0.4->0.0`), `prompt_mode=tessera_minimal` by default. Multi-step `er_sde` automatically uses `--window-blend pin` when windowed. Also supports optional standalone `tela_tessera.exe` (`--inband-guide`, `guide_release`, `motion_adapt`, `full_qwen`, `TELA_DECODE_ONLY=1`).
  - `regen_std_nosharp`: `FL2VA` + `open_h3_regenerate_2k_lora`, 5 steps from `0.48`.
  - `turbo8_nosharp`: `FL2VA` + `turbo_8step` (`0.8`), 5 steps from `0.48`.
- **Optional controls:** `--canvas` skips the BF16 3D upscaler when a pre-upscaled `.safetensors` latent is supplied; `--hero-rect` / `--hero-mask` isolates a priority hero window (with automatic hole punching and rim crossfade); `--tile-ref-filter {auto,on,off}` (default **`auto`**, `--tile-ref-pad 24`) runs local `Qwen3-VL-8B` keyframe 2D bbox grounding on the Stage 1 draft so each tile receives only present `<Picture N>` refs (sequentially renumbered, absent `<Subject>` clauses pruned; `on` enforces VLM runtime presence, `off` sends all refs to every tile); `--input-grain <0..100>` (default `0`; e.g. `6` ≈ luma-only `std 1.9/255` lossless `-crf 0` pre-pass before cropping) adds subtle micro-relief on weathered metal/stone without dark-sky noise; `--plan-only` and `--dry-run` inspect geometry, coverage invariants, and motion/cut oracles without running GPU inference.

## Draft LMS Enhance 1× (`ours_taomate_ref`, Smart Default)

After Stage 1 `FL2VA` draft generation, `tools/h3_lms_restore.py` (`ours_taomate_ref` default: `Ref2VA INT8 + TaoMate-H3:1.0:branch + LMS v1.0 r64:0.85:branch`, `--canvas` + `--ref`, `euler`, `knots=0.90,0.74,0.58,0.40,0.20,0.0`, `shift=6/6`, `cfg=1`, `spark=off`, auto `H3-VAE-MT FP16`) sharpens drafts 1:1 (`+40.6% lap_var`, exact framing). Selectable fixed author presets `author_lms` (`LMS 1.0`) and `author_lms_13` (`LMS 1.3`) use `--canvas + --extend :at=0:no-audio:soft` (`canvas_and_inband_cond`) + `--audio generate` + `TaoMate-H3:1.0:branch` + `knots=0.85,0.70,0.54,0.38,0.20,0.0` + `shift=6/6` to eliminate pure-noise drift/hallucinations while preserving source colorimetry and VHS flashes (`author_lms`: `PSNR=25.80 dB`, `ΔE76=5.45`, `f115_ΔE76=13.07`, `+38.4% lap_var`; `author_lms_13`: `+54.6% lap_var`).

- **Default (`--draft-lms-enhance {auto,on,off}`, default `auto`):**
  - **`auto`:** runs **ON** for **all** drafts — both standalone (`--draft-only`, `RelayVSR ×2`, `media.export`, `h3.sam3_refine`) **and before 2K Stage 2 (`Tessera HQ6` / `IC 2K` / `Classic 2K`)** whenever the LMS weights are installed, updating both `draft.mp4` (`*_draft.mp4`) and `draft.safetensors`. Verified on Sofia `#10` 2K `Tessera HQ6` A/B (`1344×576 → 2688×1152`, `120f`): `+6.84%` global `lap_var`, `+8.53%` face/hair, `+14.33%` cobblestones, `+23.68%` facade, `-2.9%` cleaner latent tile seams (`0.22308` vs `0.22982`), zero halos (`+5.6 min` net).
  - **`on` / `off`, `--draft-lms-preset`, `--draft-lms-prompt-preset`, `--draft-lms-prompt`, `--draft-lms-audio-mode`:** explicit overrides in `tools/h3_regenerate_workflow.py`, `tools/mannequin_master.py`, Tela Flow (`h3.draft`, `upscale.lms_restore`, `mannequin.to_previz`), Studio Basic/Pro/Mannequin (`GET /api/lms/prompt-presets`), and MCP `submit_video`.
- **Audio-from-Draft & Interactive Style Prompts (2026-12-24):**
  - `ours_taomate_ref` now defaults to **`--audio-mode input`** (extracts the draft MP4's own audio track padded with silence to `17k+5` and feeds it into DiT; falls back to `none` if silent; `author_lms*` keep `generate` unless overridden to `input`/`draft`).
  - Interactive `--prompt-preset` (`author_photo` default photorealistic, `cartoon_2d`, `stylized_3d`, `neutral_preserve`, `preserve_dialogue`, `custom`) and verbatim `--prompt`/`--prompt-file` let agents and users drop the hardcoded photorealistic phrasing. On `D1` 15s A/B (`sound_ms=671.9`), switching to `audio=input` + 2D cartoon lip-sync prompt fixed all three distorted/popped mouths (`f110`, `f128`, `f290`) with zero masks or lower `knots`.
  - The same `--audio-mode {auto,input,silence}` (default `auto`: real input audio, fallback to silence) and `--enhance-style` (`tessera_minimal`) are now enabled in `tools/h3_tessera_refine.py` (`tessera_lms*` / `taomate_refvsr`) and `tools/h3_sam3_crop_stitch.py` (with `areverse` for `--reverse-shot`).
- **Mandatory caveats (shown in UI, pre-flight, and MCP schema):**
  1. **Time:** adds `+4..12 min` (`Ref2VA INT8` pass + `H3-VAE-MT FP16` decode; `+7.9 min` standalone / `+5.6 min` net before `Tessera HQ6`).
  2. **1-frame VHS/glitch effects:** causal `σ=0.90` refinement temporally blends ultra-short single-frame flashes/glitches with neighbor frames — apply post-effects *after* LMS, pick `author_lms` to preserve color flashes better than `canvas+ref`, or set LMS to `off` on pre-glitched footage.

## Temporal Upscale (`Skill #12 · v2.1` — `LMS Chrono`, `--draft-temporal-upscale`)

For fast-motion action shots (jumps, chases, fighting, waving props, ramp recoil), pass `--draft-temporal-upscale lms_chrono` (or pick **`LMS Chrono · default`** in Studio Basic/Pro, or use Tela Flow templates `temporal_upscale_chrono_standard` / `temporal_upscale_chrono_hq` / `temporal_upscale_chrono_1x`).

- **Default for temporal upscale (`lms_chrono`, 1 pass):** runs adaptive Chrono `1×–4×` dilation (`362f → 1042f`) + `H3-Re-Time-v1 0.40` **directly inside `h3_lms_restore.py --chrono-trigger`** (`TaoMate 1.0 + LMS 0.85 + ReTime 0.40`, `H3-VAE-MT FP16`, commercial-clean). `15 s` car cliff-jump: **`28.9 min`** (vs `40.4 min` legacy chain), `ten_all +14.23%`, `ghost 0.3347 (#1)`, `hood_dL +0.34`, `ramp_res 4.799 (#1)`.
- **HQ backup (`chrono_lms_chrono_hq`, 2 passes):** runs `Chrono Trigger v3` (`27.6 min`) → `LMS Chrono` (`28.8 min`) = **`56.5 min / 15 s`** (`#1` across all sharpness & ramp metrics: `lap_all +16.61%`, `ten_all +23.56%`, `lap_mot +17.68%`, `ten_mot +23.57%`, `ramp_osc 111.9%`).
- **Raw `chrono_trigger`:** runs standalone `Chrono Trigger v3` (`27.6 min / 15 s`, QA `9.3/10`, `dE 6.26`) without LMS inside it. Do **not** chain ordinary un-dilated `LMS 1×` over `Chrono Trigger v3` (drops `lap_all` to `-9.89%` and kills `2–4f` ramp recoil).
- **Regular calm drafts:** `DEFAULT_DRAFT_TEMPORAL_UPSCALE` stays `off`, so calm shots keep fast un-dilated `LMS 1×` (`~12.8 min / 15 s`).

## References

- [NVIDIA Open H3 Regenerate 2K](https://github.com/NVlabs/Sana/tree/sol-engine/models/Open-H3-Regenerate-2K)
- [YCNodes Sigma Refiner](https://github.com/yichengup/ComfyUI-YCNodes-MiniMax-H3#5-h3-sigma-refiner%E4%BD%8E%E5%99%AA%E7%BB%86%E8%8A%82%E7%B2%BE%E4%BF%AE)
- [LBH-123-AI H3 latent upscaler](https://github.com/LBH-123-AI/Comfyui_Minimax_h3_latent_Upscaler)
