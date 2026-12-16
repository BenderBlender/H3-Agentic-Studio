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

**Spark is off for drafts and on for Regenerate 2K.** Studio Basic, Pro, MCP and the Tela workflow use dense attention for every draft, including `--draft-only`. Standard, IC and tiled refinement keep Spark enabled. The general Spark selector belongs to single-pass rendering. Studio's separate Turbo v4 draft preset also selects dense attention.

The owner selected this policy after reviewing vehicle motion in [drafts 05 and 06](../Monociclo_Compare/Turbo8_080_NoDistance/Compare_05_06_Spark.mp4). The second pass keeps CFG 1. The Studio plan, output metadata and `workflow.json` record `draft_spark` and `refine_spark` separately. For a draft-only run the second value describes the planned refinement.

**Distance Attention is off by default for new Turbo v4 and Turbo 8step drafts.** Basic and Pro share the **Distance Attention · draft only** checkbox under Draft Sigma Refiner. The two toggles are independent. When enabled, preset B applies Distance Attention only to the first two draft steps with spatial scale 15 and temporal scale 2. The standard sigma range is 1 to 0.98. Custom Turbo step counts use an adjusted cutoff when needed to limit the mask to the first two steps. The second pass receives the original latent, images and prompt with no distance mask.

Use `--draft-distance-attention` to enable preset B or `--no-draft-distance-attention` to disable it explicitly. MCP accepts `draft_distance_attention` as a boolean and defaults to `false`. Studio restores the saved choice when present and leaves the checkbox clear when the field is missing. The manifest records this value, `draft_distance_params` and `refine_distance_attention`. PDD and base-25 CLI drafts do not use Distance Attention. The single-window Turbo 8step worker implements both mask settings. Turbo v4 and windowed drafts use `bin/h3_distance.dll` for the optional mask. [Studio screenshot](../Monociclo_Compare/Distance_Faces/Studio_B.png) · [A/B/C study](../Monociclo_Compare/Distance_Faces/REPORT.html).

1. Basic and Pro start with **Open H3 Regenerate 2K IC · hf8**. This is also the default on both Tela Regenerate command lines and for new single-image, multireference or text video jobs via MCP. IC hf8 takes eight steps starting at σ 1. The user selected it for its handling of the night sky. The default draft is #10 with Dynamic CFG.
2. Choose the output format and a duration up to 15 seconds. Use standard video for one image or multi-reference video to supply images in `<Picture N>` order. The pipeline uses the original images at up to 1.5 MP each, at both stages.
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

**Draft Sigma Refiner** and **Distance Attention** are independent and default to off. Sigma Refiner adds one Euler evaluation. The default #10 schedule uses base CFG 1.1 with `0.9 1.1 3.0 0.0` (low, high, start σ, end σ). Across the eight steps the effective CFG rises from 1.033333 to 1.057895. The draft process sets the schedule only for #10. Check `draft_library`, `draft_dynamic_cfg`, `draft_cfg_base`, `draft_cfg_schedule` and `refine_dynamic_cfg` in the manifest. Prompt Relay and explicit draft windows default to #09. Selecting #10 explicitly requires a single draft window.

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
| IC up4 | `--ic-sampler up4` | `open_h3_regenerate_ic_up4` | Upscaled latent, sigma 0.923077 |
| **IC hf8 (default)** | `--ic-sampler hf8` | `open_h3_regenerate_ic_hf8` | Pure noise, sigma 1 |

Each profile sends a second copy of the original native draft latent to Ref2VA as the video reference, with conditioning strength 0.999. Qwen receives the draft frames, the ordered source images and the NVIDIA enhancement instruction followed by the original caption. IC uses a fixed HyperFlow grid, Euler, CFG 1 and Sharp 1. Tail, spatial strips, manual starting sigma and segmented prompts belong to standard Regenerate. The render uses frozen silent audio latents. The final export copies the draft soundtrack.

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

Repeat `--ref` in `<Picture N>` order. Use `--refine-steps 3`, `--refine-steps 4` or `--refine-steps 5` for the second pass. These options explicitly select standard Regenerate. With no profile arguments the default is `--ic-sampler hf8`. For standard Regenerate, `--sigma-refiner` is an alias for `--refine-steps 4`. `--frames 360` exports exactly 15.000 s at 24 fps. Tela trims padded internal frames at export. Studio MCP exposes the same profiles through `submit_video` with `video_pipeline` set to `open_h3_regenerate`, `open_h3_regenerate_3_steps` or `open_h3_regenerate_sigma`. Use `--draft-sigma-refiner` in the CLI or set `draft_sigma_refiner` to `true` in MCP to enable the additional draft step.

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

## References

- [NVIDIA Open H3 Regenerate 2K](https://github.com/NVlabs/Sana/tree/sol-engine/models/Open-H3-Regenerate-2K)
- [YCNodes Sigma Refiner](https://github.com/yichengup/ComfyUI-YCNodes-MiniMax-H3#5-h3-sigma-refiner%E4%BD%8E%E5%99%AA%E7%BB%86%E8%8A%82%E7%B2%BE%E4%BF%AE)
- [LBH-123-AI H3 latent upscaler](https://github.com/LBH-123-AI/Comfyui_Minimax_h3_latent_Upscaler)
