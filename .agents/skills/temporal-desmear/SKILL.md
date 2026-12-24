---
name: temporal-desmear
description: Fix fast-motion temporal smear (1-4-4-4 Video-VAE blur) in MiniMax-H3 without ComfyUI using standalone ports in tools/temporal_desmear/ (Alex240z ReTime 1-1-1-1 + vae_roundtrip/flow_bilateral, HyRo34 V3 DopeRef+FlashGen+mask1x CC BY-NC 4.0, MAINodes De-RoPE). Use when a fast action/cartoon/fight clip smears limbs or loses contours.
---

# Temporal De-Smear for MiniMax-H3 (No ComfyUI)

Single source of truth and full benchmark (`20/20` clips, `124f = 5.17 s`): [`knowledge_base/12_temporal_desmear/SKILL.md`](../../../knowledge_base/12_temporal_desmear/SKILL.md) (technical matrix & SHA256 hashes: [`TEMPORAL_DESMEAR_MATRIX.md`](../../../knowledge_base/12_temporal_desmear/guides/TEMPORAL_DESMEAR_MATRIX.md)).

## Escalation Policy ("от быстрого к эталонному")

Always run temporal de-smear at **`1x` draft resolution BEFORE Stage 2 `2K Tessera HQ6` / `RelayVSR x2`**.

1. **Step 1 — Fast pass (`~6–9 min` / 5 s):**
   - **First choice on non-commercial work:** **`hyro_v3_ultra`** (`HyRo34 V3 author_ultra_v2`, `7.1–8.9 min` cold, `1.6–1.7 min` pure DiT, `psnr_static 50.6 dB / dE 3.47` on `R_raw`). **George0667 base weights are `CC BY-NC 4.0` — confirm non-commercial use first.**
   - **Commercial projects / max sparks & particles:** **`derope_pika`** (`MAINodes De-RoPE author_pika`, `6.3–8.1 min`, `+64%` avg `lap_motion`, commercial-ok per H3 license; warn about `dE 10–12` shift and background sign/pose changes).
2. **Step 2 — Maximum quality (`~12–29 min` / 5 s):**
   - Escalate to **`retime_pika_roundtrip`** (`Alex240z ReTime 1-1-1-1 + vae_roundtrip`) when cleanest 2D contours / strict fight poses are required. **Warn upfront:** `12.5–13.1 min` on `<=3 MP` refs vs `26.5–28.9 min` on `14 MP` `:max` refs (`ref_image_size=h3_1_5mp` cuts 5–6-ref runtime `~2x`).

## Entry Points & Demo Archive

- **Unified pure-stdlib runner:** `tools/temporal_desmear_runner.py` (`status`, `systems`, `run`; auto-pads `5+17k` with `tpad`+`apad` and auto-encodes missing `.safetensors` via `bin_retime/tela_retime.exe encode`).
- **Tela Flow (`15/40/38`):** pack `temporal_desmear` (`desmear.hyro_v3`, `desmear.derope`, `desmear.retime`, supports `DRAFT_BUNDLE` in/out) + templates `temporal_desmear_hyro_fast`, `temporal_desmear_derope_fast`, `temporal_desmear_retime_hq`.
- **Tela Studio:** card `Skill #12 · Темпоральный де-смир` + `/api/temporal-desmear/systems`, `/api/generate/temporal-desmear`, `/api/temporal-desmear/demos/{subpath:path}`.
- **Permanent demos (`V:`):** `V:\Tela_Output\Knowledge_Base_Demos\12_temporal_desmear\Compare_Temporal_Desmear.html` (`Compare_Blind.html`, `REPORT.html`, `grid_*.mp4`).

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
