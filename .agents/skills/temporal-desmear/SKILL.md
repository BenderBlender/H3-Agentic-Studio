---
name: temporal-desmear
description: Default temporal upscaler `(Draft) + (LMS Chrono)` (`lms_chrono`, 28.9 min / 15 s) and HQ backup `Chrono Draft + (LMS Chrono)` (`chrono_lms_chrono_hq`, 56.5 min / 15 s) for MiniMax-H3 fast-motion 1-4-4-4 smear removal without ComfyUI. Calm drafts stay on fast LMS 1x (12.8 min).
---

# Temporal Upscale / De-Smear for MiniMax-H3 (`v2.1`, No ComfyUI)

Single source of truth: [`knowledge_base/12_temporal_desmear/SKILL.md`](../../../knowledge_base/12_temporal_desmear/SKILL.md) · Decision playbook: [`AGENT_DECISION_PLAYBOOK.md`](../../../knowledge_base/12_temporal_desmear/guides/AGENT_DECISION_PLAYBOOK.md) · Technical matrix & SHA256 hashes: [`TEMPORAL_DESMEAR_MATRIX.md`](../../../knowledge_base/12_temporal_desmear/guides/TEMPORAL_DESMEAR_MATRIX.md).

## Default Standard (`v2.1` — `LMS Chrono` + `Chrono + LMS Chrono HQ`)

Always run temporal upscaling on the **RAW `1x` Stage 1 draft (`lms_enhance=off`) BEFORE Stage 2 `2K Tessera HQ6` / `RelayVSR x2`**. Never run ordinary un-dilated `LMS 1x` over `Chrono Trigger v3` (it re-packs `362f` into un-dilated `1-4-4-4` tokens, dropping `lap_all` to `-9.89%` and killing `2–4f` wooden ramp recoil).

1. **★ DEFAULT (Temporal Upscale) — `lms_chrono` (`(Draft) + (LMS Chrono)`, single pass, commercial-clean):**
   - Runs adaptive Chrono `1x–4x` dilation (`362f -> 1042f`) + `H3-Re-Time-v1 0.40` **directly inside `h3_lms_restore.py --chrono-trigger`** (`TaoMate 1.0 + LMS 0.85 + ReTime 0.40` on `bin_retime/tela_retime.exe` + `H3-VAE-MT FP16`).
   - `15 s` car cliff-jump (`362f`): **`28.9 min`** (`1731.6 s`, `11.5 min` faster than old `40.4 min`!), `ten_all +14.23%`, `ten_mot +11.74%`, `ghost 0.3347 (#1)`, `hood_dL +0.34`, `ramp_res_mag_rms 4.799 (#1)`, `ramp_luma_jerk 123.9%`.
   - **Regular calm drafts** (no temporal upscale requested) stay fast on ordinary un-dilated `LMS 1x` (`off`, **`12.8 min`**).
2. **★ HQ BACKUP — `chrono_lms_chrono_hq` (`Chrono Draft + (LMS Chrono)`, 2 passes, commercial-clean):**
   - Pass 1 `Chrono Trigger v3` (`27.6 min`) -> Pass 2 `LMS Chrono` (`28.8 min`) = **`56.5 min`** (`3387.0 s`).
   - **#1 across all sharpness & ramp metrics:** `lap_all +16.61%`, `ten_all +23.56%`, `lap_mot +17.68%`, `ten_mot +23.57%`, razor-sharp `R A / 123–125` license plate, `KÄRCHER` & sparks, `ramp_osc 111.9%`, `ramp_luma_jerk 118.2%`.
3. **Raw `chrono_trigger` & selectable alternatives:**
   - **`chrono_trigger`** (`27.6 min / 15 s`, `8.09 min / 5 s`, QA `9.3/10`, `dE 6.26`, commercial-ok): standalone raw Chrono v3 without LMS.
   - **`derope_pika`** (`6.3–8.1 min / 5 s`, commercial-ok): fast sparks/waving option (warn: `dE 9.4–12.6`, `hood_dL +8.35`, sign swaps & 2D flicker).
   - **`hyro_v3_ultra`** (`7.1–8.9 min / 5 s`, **`CC BY-NC 4.0` non-commercial only**): short bursts & signage.
   - **`retime_pika_roundtrip`** (`10.5–29 min / 5 s`, commercial-ok): cleanest flat 2D ink contours (`ref_image_size=h3_1_5mp` cuts 6-ref runtime `~2x`).

## Entry Points & Demo Archive

- **Unified runner:** `tools/temporal_desmear_runner.py` (`DEFAULT_SYSTEM = "lms_chrono"`, 8 systems) · `tools/h3_lms_restore.py --chrono-trigger` · `tools/h3_regenerate_workflow.py --draft-temporal-upscale lms_chrono|chrono_lms_chrono_hq|chrono_trigger`.
- **Tela Flow (`15/41/41`):** pack `temporal_desmear` (`v2.1`, `desmear.chrono_trigger` with `pipeline_mode="lms_chrono"` default + `upscale.lms_restore(chrono_trigger)`) + templates **`temporal_upscale_chrono_standard`**, **`temporal_upscale_chrono_hq`**, and **`temporal_upscale_chrono_1x`**.
- **Tela Studio:** `Temporal Upscale · LMS Chrono (v2.1)` dropdown in Video tab (`Basic`/`Pro`), card `Skill #12 · v2.1`, API `/api/temporal-desmear/*`.
- **Permanent demos (`V:`):** `V:\Tela_Output\Knowledge_Base_Demos\12_temporal_desmear\Compare_Temporal_Desmear.html` and `chrono_trigger_v3\` (`cliff_lms_chrono_default.mp4`, `cliff_chrono_plus_lms_chrono_hq.mp4`, `grid4_chrono_lms_variants.mp4`, `compare_v1_vs_v2.mp4`, `inspect_4variants_crops.jpg`, `inspect_ramp_shake_strip.jpg`, `metrics_chrono_lms_4way.json`).

## Quick Commands (Templates in `knowledge_base/12_temporal_desmear/templates/`)

```powershell
$env:TEMP = "V:\Tela_Cache\tmp"; $env:TMP = "V:\Tela_Cache\tmp"; $env:TMPDIR = "V:\Tela_Cache\tmp"
$env:TELA_MODELS = "V:\Tela_Models"; $env:COMFYUI_MODELS = "off"
$env:TELA_VRAM_BUDGET = "18gb"; $env:TELA_GPU_LIMIT = "80"; $env:PYTHONWARNINGS = "ignore"
$PY = "M:\Neyrosety\Tela_MiniMax-H3\work\regenerate\python\python.exe"
# Python 3.12 (CUDA + safetensors) runs the ports & tests; C:\Python310 runs stabilize_retime.py, metrics.py, build_report.py.
```

## Mandatory Invariants

- Never modify `bin/tela.exe` / `bin/tela.dll` or any global defaults (`ReTime` & 4D `HyRo` mask run inside isolated `bin_retime/tela_retime.exe`).
- Never run two `tela*.exe` processes concurrently on the 24 GB RTX 4090.
- Never pass `--denoise < 1.0` with custom `--knots` in `tela*.exe` (`inpaint::denoise_sigmas()` overwrites `--knots`); `retime_port.py` pre-splits via `SplitSigmasDenoise(round)` and passes `--denoise 1.0`.
- Per-frame decoder is `ostris_h3_image_vae_fp16.safetensors` (`33.54 dB / 25.3 s`), NOT `step1597` (`28.31–28.95 dB / 16–36 min`).
- Always inspect `metrics.py` `peaks.jpg` 1:1 visually (`warp_err`/`ghost` drop under blur).
