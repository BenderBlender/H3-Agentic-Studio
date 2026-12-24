"""Per-frame SAM3 floating-mask crop-and-stitch refinement pipeline for Tela 0.5.20.

Supports open-vocabulary video tracking (human faces, robot heads, full mechs,
vehicles, arbitrary objects) via locally installed ComfyUI Easy-SAM3, smooth
zero-phase floating crop extraction, Differential Diffusion refinement via
`bin/tela.exe`, border-ring color matching, and seamless feathered stitch-back.

All temporary/staging paths default strictly to `V:\\Tela_Cache\\tmp`.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Callable

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TEMP_DIR = Path(r"V:\Tela_Cache\tmp")
DEFAULT_BIN_DIR = ROOT / "bin"
DEFAULT_MODELS_DIR = Path(r"M:\Models")
DEFAULT_TELA_MODELS = Path(r"V:\Tela_Models")
DEFAULT_COMFYUI_DIR = Path(r"M:\ComfyUI-Easy-Install_9_work_1\ComfyUI-Easy-Install\ComfyUI")
DEFAULT_SAM3_MODEL = Path(r"M:\Models\sam3\sam3.pt")
DEFAULT_SAM3_FALLBACK = Path(r"M:\Models\sam3\sam3.safetensors")

REF2VA_CKPT = r"diffusion_models\H3\minimax_h3_ref2va_pruned_int8_convrot.safetensors"
TEXT_ENC = r"text_encoders\H3\qwen3vl_32b_minimax_h3_int8_convrot.safetensors"
VIDEO_VAE = r"vae\H3\minimax_h3_video_vae_fp16.safetensors"
VIDEO_VAE_MT_FP16 = r"vae\minimax_h3_video_vae_mt_fp16.safetensors"
VIDEO_VAE_MT_ALT = r"vae\H3\minimax_h3_video_vae_mt_fp16.safetensors"
VIDEO_VAE_DEC = r"vae\H3\int8\minimax_h3_video_vae_int8_convrot.safetensors"
AUDIO_VAE = r"vae\H3\minimax_h3_audio_vae_fp32.safetensors"
TAOMATE_LORA = r"loras\H3\TaoMate-H3\KJ\minimax_h3_taomate_3step_lora_avg_rank_19_bf16.safetensors"
LMS_LORA = r"loras\H3\Minimax-H3-ComfyUI\loras\minimax_h3_lms_v1.0_r64.safetensors"
REF2V_TURBO_V4_OVERLAY = r"loras\minimax_h3_turbo_v4_step600_ema_ref2va_tela_overlay.safetensors"
REF2V_TURBO_V4_LORA = r"loras\minimax_h3_turbo_v4_step600_ema_ref2va_tela.safetensors"
REF2V_TURBO8_LORA = r"loras\H3\Minimax-h3-Turbo\minimax_h3_ref2v_turbo_8step_v1.0_768p_comfyui_bf16.safetensors"
REF2V_PDD8_OVERLAY = r"loras\minimax_h3_ref2va_pdd_acc_8step_tela_overlay.safetensors"
REF2V_PDD8_LORA = r"loras\minimax_h3_ref2va_pdd_acc_8step_tela.safetensors"
VIGGLE_SWAP_FRO_LORA = r"loras\char_swap\viggle_remake_swap_fro098.safetensors"
AKATZ_V15_LORA = r"loras\char_swap\h3_character_swap_v1.5.safetensors"
KOBE_V1_LORA = r"loras\char_swap\h3_character_swap_pro4500_1000.safetensors"
ALISSON_V11_LORA = r"loras\char_swap\minimax_h3_character_swap_v1.1_ref2va_fro.safetensors"
ALISSON_PREP_MAP_LORA = r"loras\char_swap\minimax_h3_character_swap_v1.0_preprocessor_map_fro099.safetensors"


def _shifted_knots(steps: int, shift: float = 6.0) -> tuple[float, ...]:
    s = float(shift)
    n = int(steps)
    return tuple(round(s * i / (n + (s - 1.0) * i), 4) for i in range(n, -1, -1))


LORA_PRESETS: dict[str, dict[str, Any]] = {
    "taomate_lms": {
        "label": "TaoMate-H3:1:branch + LMS v1.0 r64:0.85:branch",
        "shift": "6/6",
        "default_knots": None,  # uses MODE_PRESETS[mode]["knots"]
        "loras": (
            ("models", TAOMATE_LORA, 1.0, "branch"),
            ("models", LMS_LORA, 0.85, "branch"),
        ),
    },
    "ref2v_turbo_v4": {
        "label": "Ref2VA Turbo v4 step600 EMA (overlay:fold + main:branch, 6+1 steps)",
        "shift": "12/3",
        "default_knots": (1.0, 0.9836, 0.96, 0.9231, 0.8571, 0.7059, 0.5771, 0.0),
        "loras": (
            ("tela_models", REF2V_TURBO_V4_OVERLAY, 1.0, "fold"),
            ("tela_models", REF2V_TURBO_V4_LORA, 1.0, "branch"),
        ),
    },
    "ref2v_turbo8": {
        "label": "Ref2VA Turbo 8-step v1.0 768p:0.85:branch",
        "shift": "6/6",
        "default_knots": _shifted_knots(8, 6.0),
        "loras": (
            ("models", REF2V_TURBO8_LORA, 0.85, "branch"),
        ),
    },
    "ref2v_pdd8": {
        "label": "Ref2VA PDD-Acc 8-step (overlay:fold + main:branch)",
        "shift": "6/6",
        "default_knots": _shifted_knots(8, 6.0),
        "loras": (
            ("tela_models", REF2V_PDD8_OVERLAY, 1.0, "fold"),
            ("tela_models", REF2V_PDD8_LORA, 1.0, "branch"),
        ),
    },
    "base": {
        "label": "none (base Ref2VA, 20 steps)",
        "shift": "6/6",
        "default_knots": _shifted_knots(20, 6.0),
        "loras": (),
    },
    "base_25": {
        "label": "none (base Ref2VA, 25 steps)",
        "shift": "6/6",
        "default_knots": _shifted_knots(25, 6.0),
        "loras": (),
    },
    "akatz_v15": {
        "label": "Akatz Character Swap v1.5:1:branch + Turbo 8-step:1:branch",
        "shift": "12/3",
        "default_knots": _shifted_knots(8, 12.0),
        "loras": (
            ("tela_models", AKATZ_V15_LORA, 1.0, "branch"),
            ("models", REF2V_TURBO8_LORA, 1.0, "branch"),
        ),
    },
    "kobe_v1": {
        "label": "Kobe202455 Character Swap v1 (pro4500):1:branch (25 steps)",
        "shift": "6/6",
        "default_knots": _shifted_knots(25, 6.0),
        "loras": (
            ("tela_models", KOBE_V1_LORA, 1.0, "branch"),
        ),
    },
    "alisson_v11": {
        "label": "Alissonerdx Character Swap v1.1 FRO:1:branch + Turbo 8-step:1:branch",
        "shift": "12/3",
        "default_knots": _shifted_knots(8, 12.0),
        "loras": (
            ("tela_models", ALISSON_V11_LORA, 1.0, "branch"),
            ("models", REF2V_TURBO8_LORA, 1.0, "branch"),
        ),
    },
    "alisson_prep_map": {
        "label": "Alissonerdx Preprocessor Map v1.0 FRO 0.99:1:branch + Turbo 8-step:1:branch",
        "shift": "12/3",
        "default_knots": _shifted_knots(8, 12.0),
        "loras": (
            ("tela_models", ALISSON_PREP_MAP_LORA, 1.0, "branch"),
            ("models", REF2V_TURBO8_LORA, 1.0, "branch"),
        ),
    },
}

MODE_PRESETS: dict[str, dict[str, Any]] = {
    "refine_face": {
        "knots": (0.75, 0.50, 0.25, 0.0),
        "crop_size": (512, 512),
        "pad_factor": 2.4,
        "grow_px": 6,
        "feather_px": 6,
        "stitch_grow_px": 0,
        "stitch_feather_px": 5,
        "mask_close_px": 0,
        "grow_shape": "round",
        "feather_mode": "outward",
        "diff_diffusion": "on",
        "diff_diffusion_softness": 0.2,
        "denoise": 1.0,
    },
    "refine_object": {
        "knots": (0.60, 0.40, 0.20, 0.0),
        "crop_size": (768, 768),
        "pad_factor": 1.45,
        "grow_px": 6,
        "feather_px": 6,
        "stitch_grow_px": 0,
        "stitch_feather_px": 5,
        "mask_close_px": 0,
        "grow_shape": "round",
        "feather_mode": "outward",
        "diff_diffusion": "on",
        "diff_diffusion_softness": 0.2,
        "denoise": 1.0,
    },
    "replace": {
        "knots": (0.95, 0.72, 0.45, 0.20, 0.0),
        "crop_size": (640, 640),
        "pad_factor": 1.6,
        "grow_px": 6,
        "feather_px": 6,
        "stitch_grow_px": 0,
        "stitch_feather_px": 5,
        "mask_close_px": 0,
        "grow_shape": "round",
        "feather_mode": "outward",
        "diff_diffusion": "on",
        "diff_diffusion_softness": 0.2,
        "denoise": 1.0,
    },
    "remove": {
        "knots": (0.95, 0.72, 0.45, 0.20, 0.0),
        "crop_size": (640, 640),
        "pad_factor": 1.7,
        "grow_px": 18,
        "feather_px": 10,
        "stitch_grow_px": 4,
        "stitch_feather_px": 10,
        "mask_close_px": 2,
        "grow_shape": "round",
        "feather_mode": "outward",
        "diff_diffusion": "on",
        "diff_diffusion_softness": 0.2,
        "denoise": 1.0,
    },
}


@dataclass(frozen=True)
class SegmentPlan:
    index: int
    start_frame: int
    end_frame: int  # inclusive
    crop_w: int
    crop_h: int
    src_box_w: int
    src_box_h: int
    rects: list[tuple[int, int, int, int]]  # (x0, y0, x1, y1) per frame in [start..end]
    valid_mask_frames: int
    interpolated_frames: int

    @property
    def frame_count(self) -> int:
        return self.end_frame - self.start_frame + 1


def _ensure_temp_dir(temp_dir: Path | None = None) -> Path:
    td = temp_dir or DEFAULT_TEMP_DIR
    td.mkdir(parents=True, exist_ok=True)
    for key in ("TEMP", "TMP", "TMPDIR"):
        os.environ[key] = str(td)
    return td


def _snap_up(val: int, mult: int = 32) -> int:
    return ((int(val) + mult - 1) // mult) * mult


def h3_padded_frames(frame_count: int) -> int:
    """Round pixel frame count up to the causal H3 VAE 5 + 17*k grid (e.g. 124, 362)."""
    n = int(frame_count)
    return 5 + 17 * max(0, (n - 5 + 16) // 17)


def probe_video(path: Path, ffprobe: Path) -> dict[str, Any]:
    raw = subprocess.check_output([
        str(ffprobe), "-v", "error", "-count_frames",
        "-show_entries", "stream=index,codec_type,codec_name,width,height,r_frame_rate,nb_read_frames:format=duration",
        "-of", "json", str(path),
    ], text=True)
    data = json.loads(raw)
    vstream = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    if vstream is None:
        raise ValueError(f"No video stream found in {path}")
    astream = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    num, den = vstream["r_frame_rate"].split("/")
    return {
        "width": int(vstream["width"]),
        "height": int(vstream["height"]),
        "fps": float(num) / float(den),
        "r_frame_rate": vstream["r_frame_rate"],
        "frames": int(vstream.get("nb_read_frames") or 0),
        "has_audio": astream is not None,
    }


def mask_bbox(mask_2d: np.ndarray, threshold: float = 0.5) -> tuple[int, int, int, int] | None:
    """Return tight (x0, y0, x1, y1) exclusive bbox for a 2D mask, or None if empty."""
    ys, xs = np.where(mask_2d >= threshold)
    if xs.size == 0:
        return None
    return (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)


def _median_filter_1d(vals: np.ndarray, k: int) -> np.ndarray:
    if k <= 1 or vals.size < 3:
        return vals.copy()
    k = k if k % 2 == 1 else k + 1
    half = k // 2
    padded = np.pad(vals, (half, half), mode="edge")
    out = np.empty_like(vals)
    for i in range(vals.size):
        out[i] = float(np.median(padded[i : i + k]))
    return out


def _zero_phase_ema(vals: np.ndarray, alpha: float) -> np.ndarray:
    if vals.size <= 1 or alpha >= 1.0:
        return vals.copy()
    a = max(0.01, min(1.0, float(alpha)))
    fwd = np.empty_like(vals, dtype=np.float64)
    fwd[0] = vals[0]
    for i in range(1, vals.size):
        fwd[i] = a * vals[i] + (1.0 - a) * fwd[i - 1]
    bwd = np.empty_like(vals, dtype=np.float64)
    bwd[-1] = vals[-1]
    for i in range(vals.size - 2, -1, -1):
        bwd[i] = a * vals[i] + (1.0 - a) * bwd[i + 1]
    return 0.5 * (fwd + bwd)


def _clamp_box_in_frame(cx: float, cy: float, bw: int, bh: int, frame_w: int, frame_h: int) -> tuple[int, int, int, int]:
    bw = max(2, min(int(bw), int(frame_w)))
    bh = max(2, min(int(bh), int(frame_h)))
    x0 = int(round(cx - bw / 2.0))
    y0 = int(round(cy - bh / 2.0))
    x0 = max(0, min(frame_w - bw, x0))
    y0 = max(0, min(frame_h - bh, y0))
    return (x0, y0, x0 + bw, y0 + bh)


def _round_corridor(vals: np.ndarray, lo: np.ndarray, hi: np.ndarray) -> np.ndarray:
    ilo = np.ceil(lo - 1e-6)
    ihi = np.floor(hi + 1e-6)
    x = np.clip(np.round(vals), ilo, ihi)
    return np.where(ilo > ihi, np.round(0.5 * (lo + hi)), x).astype(int)


def _solve_lp_tracked_rects(
    bx0: np.ndarray,
    bx1: np.ndarray,
    by0: np.ndarray,
    by1: np.ndarray,
    frame_w: int,
    frame_h: int,
    *,
    target_ar: float,
    pad_factor: float = 1.6,
    min_src_side: int = 96,
    movement_cost: float = 1.0,
    min_padding_allowed: float = 0.7,
    min_padding_window: int = 16,
    pad_deficit_tol: float = 16.0,
    pad_surplus_tol: float = 32.0,
    center_pull: float = 1e-4,
    end_tightening: float = 0.0,
    end_tightening_window: int = 0,
) -> tuple[int, int, list[tuple[int, int, int, int]]]:
    """Jointly optimize constant AR-locked crop size (W, H) and per-frame (x, y) via sparse HiGHS LP.

    Adapted from MaskVidExperiments/planner.py (`_solve_tracked`): minimizes total L1 pan travel,
    padding deficit, and oversize rent while enforcing hard bbox containment whenever feasible.
    Falls back cleanly to the largest in-frame AR-locked box if the subject exceeds frame bounds.
    """
    from scipy import sparse
    from scipy.optimize import linprog

    n = int(bx0.size)
    # Convert exclusive [bx0, bx1) coordinates into inclusive-friendly bounds clamped to image.
    x0_c = np.clip(bx0.astype(np.float64), 0.0, float(frame_w - 1))
    x1_c = np.clip(bx1.astype(np.float64), x0_c + 1.0, float(frame_w))
    y0_c = np.clip(by0.astype(np.float64), 0.0, float(frame_h - 1))
    y1_c = np.clip(by1.astype(np.float64), y0_c + 1.0, float(frame_h))

    if n == 1:
        w0 = max(float(min_src_side), float(x1_c[0] - x0_c[0]) * float(pad_factor))
        h0 = max(float(min_src_side), float(y1_c[0] - y0_c[0]) * float(pad_factor))
        if w0 / h0 < target_ar:
            w0 = h0 * target_ar
        else:
            h0 = w0 / target_ar
        sc = min(1.0, frame_w / w0, frame_h / h0)
        bw = min(frame_w, max(2, int(round(w0 * sc / 2.0)) * 2))
        bh = min(frame_h, max(2, int(round(h0 * sc / 2.0)) * 2))
        cx = 0.5 * float(x0_c[0] + x1_c[0])
        cy = 0.5 * float(y0_c[0] + y1_c[0])
        return bw, bh, [_clamp_box_in_frame(cx, cy, bw, bh, frame_w, frame_h)]

    s0 = max(0, int(end_tightening_window)) if end_tightening < 1.0 else 0
    if s0 > 0:
        hold = lambda a: np.concatenate([np.full(s0, a[0]), a, np.full(s0, a[-1])])
        tx0, tx1, ty0, ty1 = hold(x0_c), hold(x1_c), hold(y0_c), hold(y1_c)
    else:
        tx0, tx1, ty0, ty1 = x0_c, x1_c, y0_c, y1_c
    m = int(tx0.size)

    extw = tx1 - tx0
    exth = ty1 - ty0
    w_max = min(float(frame_w), float(target_ar) * float(frame_h))
    h_max = min(float(frame_h), float(frame_w) / float(target_ar))
    h_min_need = max(float(exth.max()), float(extw.max()) / float(target_ar), float(min_src_side) / max(1.0, float(target_ar)), float(min_src_side))
    feasible_hard = (h_min_need <= h_max + 1e-6) and (float(extw.max()) <= w_max + 1e-6)
    if not feasible_hard:
        # Avoid degenerate fixed-bound A_eq solves in HiGHS: use the largest in-frame AR box
        # and smooth centers via median + zero-phase EMA (warnings will still report clipping).
        bw = min(frame_w, max(2, int(round(w_max / 2.0)) * 2))
        bh = min(frame_h, max(2, int(round(h_max / 2.0)) * 2))
        cxs = _zero_phase_ema(_median_filter_1d(0.5 * (x0_c + x1_c), 5), 0.25)
        cys = _zero_phase_ema(_median_filter_1d(0.5 * (y0_c + y1_c), 5), 0.25)
        return bw, bh, [_clamp_box_in_frame(cxs[i], cys[i], bw, bh, frame_w, frame_h) for i in range(n)]

    scale = max(1.0, float(pad_factor))
    padx = 0.5 * (scale - 1.0) * extw
    pady = 0.5 * (scale - 1.0) * exth
    lx = np.maximum(tx0 - padx, 0.0)
    rx = np.minimum(tx1 + padx, float(frame_w))
    ly = np.maximum(ty0 - pady, 0.0)
    ry = np.minimum(ty1 + pady, float(frame_h))

    g = max(1, int(min_padding_window)) | 1
    # Use pure-NumPy _median_filter_1d rather than scipy.ndimage.median_filter:
    # SciPy 1.15.1 on Windows exhibits heap corruption / non-deterministic output when size > len(arr).
    sx0 = _median_filter_1d(tx0, g)
    sx1 = _median_filter_1d(tx1, g)
    sy0 = _median_filter_1d(ty0, g)
    sy1 = _median_filter_1d(ty1, g)
    floor = max(0.0, min(1.0, float(min_padding_allowed))) if feasible_hard else 0.0
    pad_fx = floor * 0.5 * (scale - 1.0) * (sx1 - sx0)
    pad_fy = floor * 0.5 * (scale - 1.0) * (sy1 - sy0)
    flo_x = np.minimum(sx1 + pad_fx, float(frame_w))
    fhi_x = np.maximum(sx0 - pad_fx, 0.0)
    flo_y = np.minimum(sy1 + pad_fy, float(frame_h))
    fhi_y = np.maximum(sy0 - pad_fy, 0.0)
    if floor > 0.0:
        ex_f = np.maximum(flo_x - fhi_x - w_max, 0.0)
        flo_x = np.maximum(flo_x - 0.5 * ex_f, tx1)
        fhi_x = np.minimum(fhi_x + 0.5 * ex_f, tx0)
        flo_x = np.minimum(flo_x, tx0 + w_max)
        fhi_x = np.maximum(fhi_x, tx1 - w_max)
        ey_f = np.maximum(flo_y - fhi_y - h_max, 0.0)
        flo_y = np.maximum(flo_y - 0.5 * ey_f, ty1)
        fhi_y = np.minimum(fhi_y + 0.5 * ey_f, ty0)
        flo_y = np.minimum(flo_y, ty0 + h_max)
        fhi_y = np.maximum(fhi_y, ty1 - h_max)

    rent_scale = np.ones(m, dtype=np.float64)
    if s0 > 0:
        rent_scale[:s0] = float(end_tightening)
        rent_scale[m - s0 :] = float(end_tightening)

    soft_c = 1.0 / max(float(pad_deficit_tol), 1e-6)
    rent_c = rent_scale / max(float(pad_surplus_tol), 1e-6)
    mc = max(0.0, float(movement_cost))
    eps = max(0.0, float(center_pull))

    # Variable layout: W(1), H(1), x(m), y(m), tx(m-1), ty(m-1), vx(m), vy(m), rx(m), ry(m), ux(m), uy(m)
    nt = m - 1
    off_W, off_H = 0, 1
    off_x = 2
    off_y = off_x + m
    off_tx = off_y + m
    off_ty = off_tx + nt
    off_vx = off_ty + nt
    off_vy = off_vx + m
    off_rx = off_vy + m
    off_ry = off_rx + m
    off_ux = off_ry + m
    off_uy = off_ux + m
    nv = off_uy + m

    c = np.zeros(nv, dtype=np.float64)
    c[off_tx : off_tx + nt] = mc
    c[off_ty : off_ty + nt] = mc
    c[off_vx : off_vx + m] = soft_c
    c[off_vy : off_vy + m] = soft_c
    c[off_rx : off_rx + m] = rent_c
    c[off_ry : off_ry + m] = rent_c
    c[off_ux : off_ux + m] = eps
    c[off_uy : off_uy + m] = eps

    lo_b = np.zeros(nv, dtype=np.float64)
    hi_b = np.full(nv, np.inf, dtype=np.float64)
    if feasible_hard:
        lo_h = max(float(exth.max()), float(extw.max()) / float(target_ar), 2.0)
        lo_w = max(float(extw.max()), lo_h * float(target_ar))
        lo_b[off_W], hi_b[off_W] = min(lo_w, w_max), w_max
        lo_b[off_H], hi_b[off_H] = min(lo_h, h_max), h_max
        ub_x = np.minimum(tx0, fhi_x) if floor > 0.0 else tx0
        ub_y = np.minimum(ty0, fhi_y) if floor > 0.0 else ty0
    else:
        lo_b[off_W] = hi_b[off_W] = w_max
        lo_b[off_H] = hi_b[off_H] = h_max
        ub_x = np.full(m, max(0.0, float(frame_w) - w_max), dtype=np.float64)
        ub_y = np.full(m, max(0.0, float(frame_h) - h_max), dtype=np.float64)
    hi_b[off_x : off_x + m] = np.maximum(0.0, ub_x)
    hi_b[off_y : off_y + m] = np.maximum(0.0, ub_y)

    ri: list[int] = []
    ci: list[int] = []
    vv: list[float] = []
    rhs: list[float] = []

    def _row(cols: list[int], vals: list[float], b: float) -> None:
        r = len(rhs)
        ri.extend([r] * len(cols))
        ci.extend(cols)
        vv.extend(vals)
        rhs.append(float(b))

    for i in range(nt):
        xa, xb, txi = off_x + i, off_x + i + 1, off_tx + i
        _row([xb, xa, txi], [1.0, -1.0, -1.0], 0.0)
        _row([xb, xa, txi], [-1.0, 1.0, -1.0], 0.0)
        ya, yb, tyi = off_y + i, off_y + i + 1, off_ty + i
        _row([yb, ya, tyi], [1.0, -1.0, -1.0], 0.0)
        _row([yb, ya, tyi], [-1.0, 1.0, -1.0], 0.0)

    for i in range(m):
        xi, yi = off_x + i, off_y + i
        vxi, vyi = off_vx + i, off_vy + i
        rxi, ryi = off_rx + i, off_ry + i
        uxi, uyi = off_ux + i, off_uy + i
        _row([xi, off_W], [1.0, 1.0], float(frame_w))
        _row([yi, off_H], [1.0, 1.0], float(frame_h))
        if feasible_hard:
            _row([xi, off_W], [-1.0, -1.0], -float(tx1[i]))
            _row([yi, off_H], [-1.0, -1.0], -float(ty1[i]))
            if floor > 0.0:
                _row([xi, off_W], [-1.0, -1.0], -float(flo_x[i]))
                _row([yi, off_H], [-1.0, -1.0], -float(flo_y[i]))
        _row([xi, vxi], [1.0, -1.0], float(lx[i]))
        _row([xi, off_W, vxi], [-1.0, -1.0, -1.0], -float(rx[i]))
        _row([yi, vyi], [1.0, -1.0], float(ly[i]))
        _row([yi, off_H, vyi], [-1.0, -1.0, -1.0], -float(ry[i]))
        _row([off_W, rxi], [1.0, -1.0], min(float(extw[i] + 2.0 * padx[i]), float(frame_w)))
        _row([off_H, ryi], [1.0, -1.0], min(float(exth[i] + 2.0 * pady[i]), float(frame_h)))
        cx_i = 0.5 * float(tx0[i] + tx1[i])
        cy_i = 0.5 * float(ty0[i] + ty1[i])
        _row([xi, off_W, uxi], [1.0, 0.5, -1.0], cx_i)
        _row([xi, off_W, uxi], [-1.0, -0.5, -1.0], -cx_i)
        _row([yi, off_H, uyi], [1.0, 0.5, -1.0], cy_i)
        _row([yi, off_H, uyi], [-1.0, -0.5, -1.0], -cy_i)

    A_ub = sparse.csr_matrix((vv, (ri, ci)), shape=(len(rhs), nv))
    A_eq = sparse.csr_matrix(([1.0, -float(target_ar)], ([0, 0], [off_W, off_H])), shape=(1, nv))
    bounds = [(float(lo_b[i]), None if math.isinf(hi_b[i]) else float(hi_b[i])) for i in range(nv)]
    res = linprog(c, A_ub=A_ub, b_ub=np.asarray(rhs, dtype=np.float64), A_eq=A_eq, b_eq=np.array([0.0]), bounds=bounds, method="highs")
    if not res.success:
        raise RuntimeError(f"LP crop planner solve failed: {res.message}")

    Wf = float(res.x[off_W])
    Hf = float(res.x[off_H])
    bw = min(frame_w, max(2, int(math.ceil(Wf / 2.0)) * 2))
    bh = min(frame_h, max(2, int(math.ceil(Hf / 2.0)) * 2))
    xt = res.x[off_x : off_x + m]
    yt = res.x[off_y : off_y + m]
    if feasible_hard:
        lo_x = np.maximum(tx1 - bw, 0.0)
        hi_x = np.minimum(tx0, float(frame_w - bw))
        lo_y = np.maximum(ty1 - bh, 0.0)
        hi_y = np.minimum(ty0, float(frame_h - bh))
        if floor > 0.0:
            lo_x = np.maximum(lo_x, np.minimum(flo_x - bw, hi_x))
            hi_x = np.minimum(hi_x, np.maximum(fhi_x, lo_x))
            lo_y = np.maximum(lo_y, np.minimum(flo_y - bh, hi_y))
            hi_y = np.minimum(hi_y, np.maximum(fhi_y, lo_y))
    else:
        lo_x = np.zeros(m, dtype=np.float64)
        hi_x = np.full(m, float(frame_w - bw), dtype=np.float64)
        lo_y = np.zeros(m, dtype=np.float64)
        hi_y = np.full(m, float(frame_h - bh), dtype=np.float64)
    xi = _round_corridor(xt, lo_x, hi_x)[s0 : s0 + n]
    yi = _round_corridor(yt, lo_y, hi_y)[s0 : s0 + n]
    rects = [
        (
            int(min(max(0, xi[i]), frame_w - bw)),
            int(min(max(0, yi[i]), frame_h - bh)),
            int(min(max(0, xi[i]), frame_w - bw)) + bw,
            int(min(max(0, yi[i]), frame_h - bh)) + bh,
        )
        for i in range(n)
    ]
    return bw, bh, rects


def resolve_crop_size_for_megapixels(
    width: int,
    height: int,
    megapixels: float,
    *,
    mult: int = 32,
) -> tuple[int, int]:
    """Scale `(width, height)` up to ~`megapixels` on `mult` grid (positive value never downscales)."""
    w, h = max(int(mult), int(width)), max(int(mult), int(height))
    mp = float(megapixels)
    if not math.isfinite(mp) or mp == 0.0:
        return _snap_up(w, mult), _snap_up(h, mult)
    scale = math.sqrt(abs(mp) * 1024.0 * 1024.0 / float(max(1, w * h)))
    if mp > 0.0 and scale <= 1.0:
        return _snap_up(w, mult), _snap_up(h, mult)
    ow = max(mult, int(round(w * scale / mult)) * mult)
    oh = max(mult, int(round(h * scale / mult)) * mult)
    return ow, oh


def resize_rgb_frame(img: np.ndarray, out_w: int, out_h: int, method: str = "auto") -> np.ndarray:
    """Resize RGB uint8 frame using MaskVidExperiments filter rule (`auto`: lanczos shrink, bicubic upscale)."""
    import cv2

    ih, iw = img.shape[:2]
    if iw == int(out_w) and ih == int(out_h):
        return img
    m = str(method or "auto").strip().lower()
    if m == "auto":
        interp = cv2.INTER_LANCZOS4 if (out_w * out_h) < (iw * ih) else cv2.INTER_CUBIC
    elif m == "bicubic":
        interp = cv2.INTER_CUBIC
    else:
        interp = cv2.INTER_LANCZOS4
    return cv2.resize(img, (int(out_w), int(out_h)), interpolation=interp)


def detect_hard_cut_at(
    video_mp4: Path,
    frame_a: int,
    frame_b: int,
    *,
    mad_thresh: float = 28.0,
    corr_thresh: float = 0.55,
) -> bool:
    """Return True when two adjacent frame indices cross a hard scene cut (blocks cross-cut CTX bleed)."""
    try:
        import cv2

        cap = cv2.VideoCapture(str(video_mp4))
        if not cap.isOpened():
            return False
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(frame_a))
        ok_a, img_a = cap.read()
        if int(frame_b) != int(frame_a) + 1:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(frame_b))
        ok_b, img_b = cap.read()
        cap.release()
        if not (ok_a and ok_b) or img_a is None or img_b is None:
            return False
        sa = cv2.resize(img_a, (160, 120), interpolation=cv2.INTER_AREA)
        sb = cv2.resize(img_b, (160, 120), interpolation=cv2.INTER_AREA)
        mad = float(np.mean(np.abs(sa.astype(np.float32) - sb.astype(np.float32))))
        ha = cv2.calcHist([cv2.cvtColor(sa, cv2.COLOR_BGR2HSV)], [0, 1], None, [24, 16], [0, 180, 0, 256])
        hb = cv2.calcHist([cv2.cvtColor(sb, cv2.COLOR_BGR2HSV)], [0, 1], None, [24, 16], [0, 180, 0, 256])
        cv2.normalize(ha, ha)
        cv2.normalize(hb, hb)
        corr = float(cv2.compareHist(ha, hb, cv2.HISTCMP_CORREL))
        return bool(mad >= mad_thresh or corr <= corr_thresh)
    except Exception:
        return False


def compute_causal_overlap_count(
    prev_seg: SegmentPlan | None,
    cur_seg: SegmentPlan,
    requested_frames: int = 9,
    *,
    max_window: int = 124,
    hard_cut: bool = False,
) -> int:
    """Return largest valid MiniMax-H3 causal prefix slot count in {9, 5, 1, 0} for adjacent segments.

    H3 causal VAE groups frames as `{0}, {1..4}, {5..8}, ...`, so 9 frames = 3 complete pinned slots.
    When `hard_cut=True`, returns 0 so context frames from the previous shot never bleed across a cut.
    """
    req = max(0, int(requested_frames))
    if prev_seg is None or req <= 0 or hard_cut:
        return 0
    if cur_seg.start_frame != prev_seg.end_frame + 1:
        return 0
    budget = min(req, max(0, int(max_window) - cur_seg.frame_count), prev_seg.frame_count)
    for valid_n in (9, 5, 1):
        if budget >= valid_n:
            return valid_n
    return 0


GREY_REPLACE_PRESETS: dict[str, dict[str, float]] = {
    "grey_mannequin": {"base_gray": 0.45, "luma_scale": 0.45, "blur_sigma": 7.5},
    "flat_grey": {"base_gray": 0.52, "luma_scale": 0.12, "blur_sigma": 12.0},
}
REPLACE_MODES = ("standard", "grey_mannequin", "flat_grey")
UPSCALE_COMPOSITE_MODES = ("off", "lanczos", "relayvsr_x2", "seedvr2_3b", "seedvr2_7b_sharp")


def resolve_grey_params(
    replace_mode: str,
    *,
    base_gray: float = -1.0,
    luma_scale: float = -1.0,
    blur_sigma: float = -1.0,
) -> tuple[float, float, float]:
    """Resolve OpenJutsu grey silhouette parameters for `grey_mannequin` or `flat_grey`."""
    preset = GREY_REPLACE_PRESETS.get(replace_mode, GREY_REPLACE_PRESETS["grey_mannequin"])
    bg = float(base_gray) if float(base_gray) >= 0.0 else preset["base_gray"]
    ls = float(luma_scale) if float(luma_scale) >= 0.0 else preset["luma_scale"]
    bs = float(blur_sigma) if float(blur_sigma) >= 0.0 else preset["blur_sigma"]
    return bg, ls, bs


def should_auto_reverse_shot(
    masks_u8: np.ndarray,
    start_frame: int,
    end_frame: int,
    *,
    ratio_thresh: float = 0.30,
    min_exit_px: int = 256,
) -> bool:
    """Return True when entry frame is heavily occluded/tiny vs unoccluded exit frame."""
    s = max(0, int(start_frame))
    e = min(masks_u8.shape[0] - 1, int(end_frame))
    if e <= s:
        return False
    first_area = int((masks_u8[s] > 127).sum())
    last_area = int((masks_u8[e] > 127).sum())
    return last_area >= int(min_exit_px) and first_area < float(ratio_thresh) * float(last_area)


def detect_small_object_segments(
    masks_u8: np.ndarray,
    work_w: int,
    work_h: int,
    *,
    min_px: int = 160,
    max_gap: int = 12,
) -> list[dict[str, Any]]:
    """Find contiguous masked intervals whose median bbox width in working-res pixels is `< min_px`."""
    n, mh, mw = masks_u8.shape
    sx = float(work_w) / max(1, mw)
    sy = float(work_h) / max(1, mh)
    active = [i for i in range(n) if np.any(masks_u8[i] > 127)]
    if not active:
        return []
    groups: list[list[int]] = [[active[0]]]
    for fi in active[1:]:
        if fi - groups[-1][-1] <= int(max_gap) + 1:
            groups[-1].append(fi)
        else:
            groups.append([fi])
    small: list[dict[str, Any]] = []
    for idx, grp in enumerate(groups):
        widths: list[float] = []
        heights: list[float] = []
        for fi in grp:
            ys, xs = np.where(masks_u8[fi] > 127)
            if xs.size == 0:
                continue
            widths.append(float(xs.max() - xs.min() + 1) * sx)
            heights.append(float(ys.max() - ys.min() + 1) * sy)
        if not widths:
            continue
        med_w = float(np.median(widths))
        med_h = float(np.median(heights))
        if med_w < float(min_px):
            s_f, e_f = grp[0], grp[-1]
            small.append({
                "index": idx,
                "start_frame": s_f,
                "end_frame": e_f,
                "median_w_work": round(med_w, 1),
                "median_h_work": round(med_h, 1),
                "suggest_reverse_shot": should_auto_reverse_shot(masks_u8, s_f, e_f),
            })
    return small


def prepare_full_frame_working_inputs(
    orig_mp4: Path,
    masks_u8: np.ndarray,
    work_w: int,
    work_h: int,
    out_mp4: Path,
    *,
    bin_dir: Path = DEFAULT_BIN_DIR,
) -> tuple[np.ndarray, int, int]:
    """Downscale/resize full-frame canvas & masks to `work_w x work_h` and pad tail to H3 `5+17k` grid."""
    import cv2

    info = probe_video(orig_mp4, bin_dir / "ffprobe.exe")
    orig_f = int(info["frames"])
    padded_f = h3_padded_frames(orig_f)
    pad_tail = max(0, padded_f - orig_f)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    vf_parts = [f"scale={int(work_w)}:{int(work_h)}:flags=lanczos"]
    if pad_tail > 0:
        vf_parts.append(f"tpad=stop_mode=clone:stop={pad_tail}")
    subprocess.run([
        str(bin_dir / "ffmpeg.exe"), "-y", "-nostdin", "-v", "error",
        "-i", str(orig_mp4), "-vf", ",".join(vf_parts),
        "-an", "-c:v", "libx264", "-crf", "12", "-preset", "fast",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_mp4),
    ], check=True)
    m_src_n = min(orig_f, masks_u8.shape[0])
    out_m = np.zeros((padded_f, int(work_h), int(work_w)), dtype=np.uint8)
    for i in range(m_src_n):
        if masks_u8[i].shape != (int(work_h), int(work_w)):
            r = cv2.resize(masks_u8[i], (int(work_w), int(work_h)), interpolation=cv2.INTER_AREA)
            out_m[i] = np.where(r >= 128, 255, 0).astype(np.uint8)
        else:
            out_m[i] = masks_u8[i]
    if m_src_n > 0:
        for j in range(pad_tail):
            out_m[orig_f + j] = out_m[m_src_n - 1]
    return out_m, orig_f, pad_tail


def composite_upscaled_onto_native(
    orig_mp4: Path,
    gen_mp4: Path,
    masks_u8: np.ndarray,
    output_mp4: Path,
    *,
    grow_px: int = 8,
    feather_px: int = 12,
    grow_shape: str = "round",
    feather_mode: str = "outward",
    crf: int = 13,
    bin_dir: Path = DEFAULT_BIN_DIR,
) -> dict[str, Any]:
    """Soft-composite generated/upscaled frames back onto native `orig_mp4`, keeping empty frames verbatim."""
    import cv2

    info_o = probe_video(orig_mp4, bin_dir / "ffprobe.exe")
    info_g = probe_video(gen_mp4, bin_dir / "ffprobe.exe")
    ow, oh, total_f = int(info_o["width"]), int(info_o["height"]), int(info_o["frames"])
    gw, gh = int(info_g["width"]), int(info_g["height"])
    fps_s = info_o["r_frame_rate"]
    output_mp4.parent.mkdir(parents=True, exist_ok=True)

    dec_o = subprocess.Popen([
        str(bin_dir / "ffmpeg.exe"), "-nostdin", "-v", "error",
        "-i", str(orig_mp4), "-f", "rawvideo", "-pix_fmt", "bgr24", "-",
    ], stdout=subprocess.PIPE)
    dec_g = subprocess.Popen([
        str(bin_dir / "ffmpeg.exe"), "-nostdin", "-v", "error",
        "-i", str(gen_mp4), "-f", "rawvideo", "-pix_fmt", "bgr24", "-",
    ], stdout=subprocess.PIPE)
    enc_cmd = [
        str(bin_dir / "ffmpeg.exe"), "-y", "-nostdin", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{ow}x{oh}", "-r", fps_s, "-i", "pipe:0",
    ]
    if info_o["has_audio"]:
        enc_cmd.extend(["-i", str(orig_mp4), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "copy"])
    else:
        enc_cmd.extend(["-map", "0:v:0"])
    enc_cmd.extend([
        "-c:v", "libx264", "-crf", str(int(crf)), "-preset", "fast",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(output_mp4),
    ])
    enc = subprocess.Popen(enc_cmd, stdin=subprocess.PIPE)
    assert dec_o.stdout and dec_g.stdout and enc.stdin
    fb_o = ow * oh * 3
    fb_g = gw * gh * 3
    comp_count = 0
    restored_count = 0
    prev_gen: np.ndarray | None = None
    try:
        for fi in range(total_f):
            bo = dec_o.stdout.read(fb_o)
            if len(bo) != fb_o:
                break
            bg = dec_g.stdout.read(fb_g)
            if len(bg) == fb_g:
                gen_cur = np.frombuffer(bg, dtype=np.uint8).reshape(gh, gw, 3)
                prev_gen = gen_cur
            else:
                gen_cur = prev_gen
            orig_bgr = np.frombuffer(bo, dtype=np.uint8).reshape(oh, ow, 3)
            has_m = fi < masks_u8.shape[0] and bool(np.any(masks_u8[fi] > 127))
            if has_m and gen_cur is not None:
                g_res = gen_cur if (gw == ow and gh == oh) else cv2.resize(gen_cur, (ow, oh), interpolation=cv2.INTER_LANCZOS4)
                m_f = (masks_u8[fi] > 127).astype(np.float32)
                if m_f.shape != (oh, ow):
                    m_f = cv2.resize(m_f, (ow, oh), interpolation=cv2.INTER_NEAREST)
                alpha = build_soft_alpha(
                    m_f, grow_px=int(grow_px), feather_px=int(feather_px),
                    rim_clamp_px=0, grow_shape=grow_shape, feather_mode=feather_mode,
                )[..., None]
                out = np.clip(np.round(orig_bgr.astype(np.float32) * (1.0 - alpha) + g_res.astype(np.float32) * alpha), 0, 255).astype(np.uint8)
                enc.stdin.write(out.tobytes())
                comp_count += 1
            else:
                enc.stdin.write(bo)
                restored_count += 1
    finally:
        dec_o.stdout.close()
        dec_g.stdout.close()
        enc.stdin.close()
    if dec_o.wait() or enc.wait():
        raise RuntimeError("FFmpeg error while compositing upscaled output onto native background")
    dec_g.wait()
    return {
        "mode": "upscale_composite_native",
        "total_frames": comp_count + restored_count,
        "composited_frames": comp_count,
        "restored_orig_frames": restored_count,
        "grow_px": int(grow_px),
        "feather_px": int(feather_px),
        "output": str(output_mp4),
    }


def build_grey_mannequin_video(
    src_mp4: Path,
    masks_u8: np.ndarray,
    out_mp4: Path,
    *,
    blur_sigma: float = 7.5,
    base_gray: float = 0.45,
    luma_scale: float = 0.45,
    bin_dir: Path = DEFAULT_BIN_DIR,
) -> dict[str, Any]:
    """Build OpenJutsu-style H3GreyMannequins guide video inside `masks_u8`.

    Replaces masked actor pixels with `base_gray + luma_scale * GaussianBlur(luma, blur_sigma)`,
    removing source outfit/face color while keeping pose, head turn, limbs, and scene untouched.
    """
    import cv2

    info = probe_video(src_mp4, bin_dir / "ffprobe.exe")
    w, h, total_f = info["width"], info["height"], info["frames"]
    fps_s = info["r_frame_rate"]
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    dec = subprocess.Popen([
        str(bin_dir / "ffmpeg.exe"), "-nostdin", "-v", "error",
        "-i", str(src_mp4), "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ], stdout=subprocess.PIPE)
    enc = subprocess.Popen([
        str(bin_dir / "ffmpeg.exe"), "-y", "-nostdin", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", fps_s, "-i", "pipe:0",
        "-c:v", "libx264", "-crf", "12", "-preset", "fast",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_mp4),
    ], stdin=subprocess.PIPE)
    assert dec.stdout and enc.stdin
    frame_bytes = w * h * 3
    masked_frames = 0
    written = 0
    try:
        for fi in range(total_f):
            buf = dec.stdout.read(frame_bytes)
            if len(buf) != frame_bytes:
                break
            rgb = np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 3)
            if fi < masks_u8.shape[0] and np.any(masks_u8[fi] > 127):
                masked_frames += 1
                m = (masks_u8[fi] > 127).astype(np.float32)
                if m.shape != (h, w):
                    m = cv2.resize(m, (w, h), interpolation=cv2.INTER_NEAREST)
                f_rgb = rgb.astype(np.float32) / 255.0
                luma = f_rgb[..., 0] * 0.299 + f_rgb[..., 1] * 0.587 + f_rgb[..., 2] * 0.114
                luma_b = cv2.GaussianBlur(luma, (0, 0), sigmaX=float(blur_sigma))
                grey = np.clip(float(base_gray) + float(luma_scale) * luma_b, 0.0, 1.0)[..., None]
                alpha = cv2.GaussianBlur(m, (3, 3), 0.7)[..., None]
                out = f_rgb * (1.0 - alpha) + grey * alpha
                rgb_out = np.clip(np.round(out * 255.0), 0, 255).astype(np.uint8)
            else:
                rgb_out = rgb
            enc.stdin.write(rgb_out.tobytes())
            written += 1
    finally:
        dec.stdout.close()
        enc.stdin.close()
    if dec.wait() or enc.wait():
        raise RuntimeError("FFmpeg error while generating OpenJutsu grey mannequin guide video")
    return {"guide_mp4": str(out_mp4), "frames": written, "masked_frames": masked_frames, "blur_sigma": blur_sigma}


def apply_detail_contrast_video(
    src_mp4: Path,
    out_mp4: Path,
    *,
    detail_contrast: float = -0.2,
    blur_sigma: float = 6.0,
    audio_source_mp4: Path | None = None,
    crf: int = 16,
    bin_dir: Path = DEFAULT_BIN_DIR,
) -> dict[str, Any]:
    """Apply OpenJutsu ImageDetailContrast (`img + c * (img - GaussianBlur(img, sigma))`) without `-shortest`."""
    import cv2

    info = probe_video(src_mp4, bin_dir / "ffprobe.exe")
    w, h, total_f = info["width"], info["height"], info["frames"]
    fps_s = info["r_frame_rate"]
    audio_src = audio_source_mp4 if (audio_source_mp4 is not None and audio_source_mp4.is_file()) else src_mp4
    ainfo = probe_video(audio_src, bin_dir / "ffprobe.exe")
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    dec = subprocess.Popen([
        str(bin_dir / "ffmpeg.exe"), "-nostdin", "-v", "error",
        "-i", str(src_mp4), "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ], stdout=subprocess.PIPE)
    enc_cmd = [
        str(bin_dir / "ffmpeg.exe"), "-y", "-nostdin", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", fps_s, "-i", "pipe:0",
    ]
    if ainfo["has_audio"]:
        enc_cmd.extend(["-i", str(audio_src), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "copy"])
    else:
        enc_cmd.extend(["-map", "0:v:0"])
    enc_cmd.extend([
        "-c:v", "libx264", "-crf", str(int(crf)), "-preset", "fast",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_mp4),
    ])
    enc = subprocess.Popen(enc_cmd, stdin=subprocess.PIPE)
    assert dec.stdout and enc.stdin
    frame_bytes = w * h * 3
    c = float(detail_contrast)
    sigma = max(0.5, float(blur_sigma))
    written = 0
    try:
        for _ in range(total_f):
            buf = dec.stdout.read(frame_bytes)
            if len(buf) != frame_bytes:
                break
            f = np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 3).astype(np.float32) / 255.0
            blur = cv2.GaussianBlur(f, (0, 0), sigmaX=sigma)
            adj = np.clip(f + c * (f - blur), 0.0, 1.0)
            enc.stdin.write(np.clip(np.round(adj * 255.0), 0, 255).astype(np.uint8).tobytes())
            written += 1
    finally:
        dec.stdout.close()
        enc.stdin.close()
    if dec.wait() or enc.wait():
        raise RuntimeError("FFmpeg error while applying ImageDetailContrast")
    return {"output_mp4": str(out_mp4), "frames": written, "detail_contrast": c, "blur_sigma": sigma}


def compose_full_frame_raw_output(
    orig_mp4: Path,
    gen_raw_mp4: Path,
    masks_u8: np.ndarray,
    output_mp4: Path,
    *,
    crf: int = 16,
    bin_dir: Path = DEFAULT_BIN_DIR,
) -> dict[str, Any]:
    """Use direct RAW tela.exe frames for masked frames and restore untouched empty-mask frames from `orig_mp4`.

    Avoids external stitch pencil seams while keeping shots without the target actor 100% original.
    Copies original AAC audio without `-shortest`.
    """
    info = probe_video(orig_mp4, bin_dir / "ffprobe.exe")
    w, h, total_f = info["width"], info["height"], info["frames"]
    fps_s = info["r_frame_rate"]
    output_mp4.parent.mkdir(parents=True, exist_ok=True)

    dec_o = subprocess.Popen([
        str(bin_dir / "ffmpeg.exe"), "-nostdin", "-v", "error",
        "-i", str(orig_mp4), "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ], stdout=subprocess.PIPE)
    dec_g = subprocess.Popen([
        str(bin_dir / "ffmpeg.exe"), "-nostdin", "-v", "error",
        "-i", str(gen_raw_mp4), "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ], stdout=subprocess.PIPE)
    enc_cmd = [
        str(bin_dir / "ffmpeg.exe"), "-y", "-nostdin", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", fps_s, "-i", "pipe:0",
    ]
    if info["has_audio"]:
        enc_cmd.extend(["-i", str(orig_mp4), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "copy"])
    else:
        enc_cmd.extend(["-map", "0:v:0"])
    enc_cmd.extend([
        "-c:v", "libx264", "-crf", str(int(crf)), "-preset", "fast",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(output_mp4),
    ])
    enc = subprocess.Popen(enc_cmd, stdin=subprocess.PIPE)
    assert dec_o.stdout and dec_g.stdout and enc.stdin
    frame_bytes = w * h * 3
    gen_kept = 0
    orig_restored = 0
    try:
        for fi in range(total_f):
            bo = dec_o.stdout.read(frame_bytes)
            bg = dec_g.stdout.read(frame_bytes)
            if len(bo) != frame_bytes:
                break
            has_mask = fi < masks_u8.shape[0] and bool(np.any(masks_u8[fi] > 127))
            if has_mask and len(bg) == frame_bytes:
                enc.stdin.write(bg)
                gen_kept += 1
            else:
                enc.stdin.write(bo)
                orig_restored += 1
    finally:
        dec_o.stdout.close()
        dec_g.stdout.close()
        enc.stdin.close()
    if dec_o.wait() or enc.wait():
        raise RuntimeError("FFmpeg error while composing full-frame RAW output")
    dec_g.wait()
    return {
        "mode": "full_frame_raw",
        "total_frames": gen_kept + orig_restored,
        "generated_frames": gen_kept,
        "restored_orig_frames": orig_restored,
        "output": str(output_mp4),
    }


def write_full_mask_video(
    masks_u8: np.ndarray,
    out_mp4: Path,
    *,
    fps: float = 24.0,
    bin_dir: Path = DEFAULT_BIN_DIR,
) -> None:
    """Encode binary uint8 `[T, H, W]` mask archive as H.264 grayscale-RGB MP4 for full-frame tela.exe runs."""
    t, h, w = masks_u8.shape
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    enc = subprocess.Popen([
        str(bin_dir / "ffmpeg.exe"), "-y", "-nostdin", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{w}x{h}", "-r", f"{float(fps):g}", "-i", "pipe:0",
        "-c:v", "libx264", "-crf", "10", "-preset", "fast",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_mp4),
    ], stdin=subprocess.PIPE)
    assert enc.stdin
    try:
        for fi in range(t):
            enc.stdin.write(np.where(masks_u8[fi] > 127, 255, 0).astype(np.uint8).tobytes())
    finally:
        enc.stdin.close()
    if enc.wait():
        raise RuntimeError("FFmpeg error while encoding full-frame mask video")


def parse_frame_ranges(text: str, frames: int) -> list[int]:
    """Parse Python-slice frame ranges (`0:24, 40, 100:end`, `-1`, `0::2`) ported from MaskVidExperiments."""
    if frames <= 0:
        raise ValueError(f"frames must be > 0, got {frames}")
    num_re = re.compile(r"^-?\d+$")

    def _bound(tok: str, stop_pos: bool) -> int | None:
        if tok == "":
            return None
        if tok == "end":
            if not stop_pos:
                raise ValueError("'end' is only valid as the stop bound of a range")
            return None
        if not num_re.match(tok):
            raise ValueError(f"Invalid frame bound {tok!r}; expected integer, empty, or 'end'")
        return int(tok)

    selected: set[int] = set()
    for seg in re.split(r"[,\n]", str(text or "")):
        seg = "".join(seg.split())
        if not seg:
            continue
        if num_re.match(seg):
            idx = int(seg)
            if not -frames <= idx < frames:
                raise ValueError(f"Frame {idx} is outside batch of {frames} frames")
            selected.add(idx % frames)
            continue
        parts = seg.split(":")
        if len(parts) > 3:
            raise ValueError(f"Invalid frame range {seg!r}; expected start:stop[:step]")
        start = _bound(parts[0], False)
        stop = _bound(parts[1], True)
        step = _bound(parts[2], False) if len(parts) == 3 else None
        if step == 0:
            raise ValueError(f"Frame range {seg!r} has step 0")
        selected.update(range(*slice(start, stop, step).indices(frames)))
    return sorted(selected)


def build_frame_range_masks_npz(
    width: int,
    height: int,
    frames: int,
    ranges: str,
    out_npz: Path,
    *,
    fps: float = 24.0,
) -> dict[str, Any]:
    """Generate a solid 0/255 `.npz` mask archive from Python-slice frame ranges."""
    w, h, n = max(2, int(width)), max(2, int(height)), max(1, int(frames))
    idxs = parse_frame_ranges(ranges, n)
    masks = np.zeros((n, h, w), dtype=np.uint8)
    if idxs:
        masks[idxs] = np.uint8(255)
    out_npz.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        str(out_npz),
        masks=masks,
        width=np.int32(w),
        height=np.int32(h),
        start_frame=np.int32(0),
        fps=np.float32(fps),
    )
    return {
        "out_masks": str(out_npz),
        "width": w,
        "height": h,
        "frames": n,
        "masked_frames": len(idxs),
        "ranges": ranges,
    }


def plan_floating_segments(
    raw_boxes: list[tuple[int, int, int, int] | None],
    frame_w: int,
    frame_h: int,
    *,
    crop_w: int = 512,
    crop_h: int = 512,
    pad_factor: float = 2.4,
    min_src_side: int = 96,
    max_gap: int = 12,
    min_segment_frames: int = 1,
    median_k: int = 5,
    ema_alpha: float = 0.25,
    size_percentile: float = 95.0,
    planner: str = "ema",
    lp_movement_cost: float = 1.0,
    lp_min_padding: float = 0.7,
    lp_end_tightening: float = 0.0,
    lp_end_tightening_window: int = 0,
) -> list[SegmentPlan]:
    """Group detected bboxes into smoothed constant-size floating crop segments.

    Gaps up to `max_gap` frames are linearly interpolated; longer absences split
    into separate active segments so empty frames never waste diffusion steps.
    Segments shorter than `min_segment_frames` are dropped as tracking blips.
    `planner="ema"` uses median + zero-phase EMA (default). `planner="lp_tracked"`
    solves the sparse HiGHS LP from MaskVidExperiments for minimum pan travel
    with hard containment constraints.
    """
    if planner not in ("ema", "lp_tracked", "combined"):
        raise ValueError(f"Unknown crop planner {planner!r}; expected 'ema', 'lp_tracked', or 'combined'")
    n = len(raw_boxes)
    if n == 0:
        return []
    if crop_w % 32 != 0 or crop_h % 32 != 0:
        raise ValueError(f"crop size must be multiples of 32, got {crop_w}x{crop_h}")

    present = [i for i, b in enumerate(raw_boxes) if b is not None]
    if not present:
        return []

    spans: list[tuple[int, int]] = []
    s = e = present[0]
    for idx in present[1:]:
        if idx - e - 1 <= max_gap:
            e = idx
        else:
            spans.append((s, e))
            s = e = idx
    spans.append((s, e))
    min_len = max(1, int(min_segment_frames))
    spans = [(sf, ef) for sf, ef in spans if (ef - sf + 1) >= min_len]
    if not spans:
        return []

    target_ar = float(crop_w) / float(crop_h)
    plans: list[SegmentPlan] = []
    for seg_idx, (sf, ef) in enumerate(spans):
        seg_len = ef - sf + 1
        known_idx: list[int] = []
        known_x0: list[float] = []
        known_y0: list[float] = []
        known_x1: list[float] = []
        known_y1: list[float] = []
        for local_i in range(seg_len):
            b = raw_boxes[sf + local_i]
            if b is not None:
                x0, y0, x1, y1 = b
                known_idx.append(local_i)
                known_x0.append(float(x0))
                known_y0.append(float(y0))
                known_x1.append(float(max(x0 + 1, x1)))
                known_y1.append(float(max(y0 + 1, y1)))

        t = np.arange(seg_len, dtype=np.float64)
        ki = np.asarray(known_idx, dtype=np.float64)
        if planner == "combined":
            # Static bounding box enclosing the entire segment's motion (MaskVidExperiments `combined` mode).
            ux0 = min(known_x0)
            uy0 = min(known_y0)
            ux1 = max(known_x1)
            uy1 = max(known_y1)
            cx = 0.5 * (ux0 + ux1)
            cy = 0.5 * (uy0 + uy1)
            base_w = max(float(min_src_side), (ux1 - ux0) * float(pad_factor))
            base_h = max(float(min_src_side), (uy1 - uy0) * float(pad_factor))
            if base_w / base_h < target_ar:
                base_w = base_h * target_ar
            else:
                base_h = base_w / target_ar
            scale_cap = min(1.0, frame_w / base_w, frame_h / base_h)
            src_bw = min(frame_w, max(2, int(round(base_w * scale_cap / 2.0)) * 2))
            src_bh = min(frame_h, max(2, int(round(base_h * scale_cap / 2.0)) * 2))
            static_rect = _clamp_box_in_frame(cx, cy, src_bw, src_bh, frame_w, frame_h)
            rects = [static_rect] * seg_len
        elif planner == "lp_tracked":
            bx0 = np.interp(t, ki, known_x0)
            by0 = np.interp(t, ki, known_y0)
            bx1 = np.interp(t, ki, known_x1)
            by1 = np.interp(t, ki, known_y1)
            src_bw, src_bh, rects = _solve_lp_tracked_rects(
                bx0, bx1, by0, by1, frame_w, frame_h,
                target_ar=target_ar,
                pad_factor=pad_factor,
                min_src_side=min_src_side,
                movement_cost=lp_movement_cost,
                min_padding_allowed=lp_min_padding,
                end_tightening=lp_end_tightening,
                end_tightening_window=lp_end_tightening_window,
            )
        else:
            known_cx = [0.5 * (a + b) for a, b in zip(known_x0, known_x1)]
            known_cy = [0.5 * (a + b) for a, b in zip(known_y0, known_y1)]
            known_w = [max(1.0, b - a) for a, b in zip(known_x0, known_x1)]
            known_h = [max(1.0, b - a) for a, b in zip(known_y0, known_y1)]
            cxs = np.interp(t, ki, known_cx)
            cys = np.interp(t, ki, known_cy)
            ws = np.interp(t, ki, known_w)
            hs = np.interp(t, ki, known_h)

            # Smooth center trajectories with outlier rejection + zero-phase EMA
            cxs = _zero_phase_ema(_median_filter_1d(cxs, median_k), ema_alpha)
            cys = _zero_phase_ema(_median_filter_1d(cys, median_k), ema_alpha)

            # Fixed box size per segment prevents zoom pumping during diffusion
            base_w = max(float(min_src_side), float(np.percentile(ws, size_percentile)) * float(pad_factor))
            base_h = max(float(min_src_side), float(np.percentile(hs, size_percentile)) * float(pad_factor))
            if base_w / base_h < target_ar:
                base_w = base_h * target_ar
            else:
                base_h = base_w / target_ar

            # Fit cleanly inside full frame while preserving target aspect ratio
            scale_cap = min(1.0, frame_w / base_w, frame_h / base_h)
            src_bw = max(2, int(round(base_w * scale_cap / 2.0)) * 2)
            src_bh = max(2, int(round(base_h * scale_cap / 2.0)) * 2)
            src_bw = min(src_bw, frame_w)
            src_bh = min(src_bh, frame_h)
            rects = [_clamp_box_in_frame(cxs[i], cys[i], src_bw, src_bh, frame_w, frame_h) for i in range(seg_len)]
        valid_cnt = len(known_idx)
        plans.append(SegmentPlan(
            index=seg_idx,
            start_frame=sf,
            end_frame=ef,
            crop_w=int(crop_w),
            crop_h=int(crop_h),
            src_box_w=src_bw,
            src_box_h=src_bh,
            rects=rects,
            valid_mask_frames=valid_cnt,
            interpolated_frames=seg_len - valid_cnt,
        ))
    return plans


def build_soft_alpha(
    mask_2d: np.ndarray,
    *,
    grow_px: int = 14,
    feather_px: int = 18,
    rim_clamp_px: int = 4,
    close_px: int = 0,
    grow_shape: str = "round",
    feather_mode: str = "symmetric",
) -> np.ndarray:
    """Close small pinholes, dilate mask, feather (symmetric or outward-only), and clamp crop border."""
    import cv2

    m = np.clip(mask_2d.astype(np.float32), 0.0, 1.0)
    if close_px > 0:
        ck = max(3, int(close_px) * 2 + 1)
        ckernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ck, ck))
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, ckernel)
    shape_cv = cv2.MORPH_RECT if grow_shape == "square" else cv2.MORPH_ELLIPSE
    if grow_px > 0:
        k = max(3, int(grow_px) * 2 + 1)
        kernel = cv2.getStructuringElement(shape_cv, (k, k))
        m = cv2.dilate(m, kernel)
    if feather_px > 0:
        sigma = max(0.5, float(feather_px) / 2.5)
        ksize = max(3, int(round(sigma * 6)) | 1)
        if feather_mode == "outward":
            core = m.copy()
            fk = max(3, int(feather_px) * 2 + 1)
            fkernel = cv2.getStructuringElement(shape_cv, (fk, fk))
            dil = cv2.dilate(core, fkernel)
            blurred = cv2.GaussianBlur(dil, (ksize, ksize), sigmaX=sigma, sigmaY=sigma, borderType=cv2.BORDER_CONSTANT)
            m = np.maximum(core, blurred)
        else:
            m = cv2.GaussianBlur(m, (ksize, ksize), sigmaX=sigma, sigmaY=sigma, borderType=cv2.BORDER_CONSTANT)
    m = np.clip(m, 0.0, 1.0)
    if rim_clamp_px > 0:
        r = min(int(rim_clamp_px), m.shape[0] // 2, m.shape[1] // 2)
        if r > 0:
            ramp = np.linspace(0.0, 1.0, r, dtype=np.float32)
            m[:r, :] *= ramp[:, None]
            m[-r:, :] *= ramp[::-1, None]
            m[:, :r] *= ramp[None, :]
            m[:, -r:] *= ramp[None, ::-1]
    return m


def scale_px_to_source(px: int, seg: SegmentPlan) -> int:
    """Scale a pixel radius defined in crop canvas space to the extracted source box space."""
    if px <= 0:
        return 0
    scale = 0.5 * (float(seg.src_box_w) / max(1, seg.crop_w) + float(seg.src_box_h) / max(1, seg.crop_h))
    return max(1, int(round(float(px) * scale)))


def _temporal_mask_weights(smooth_k: int) -> np.ndarray:
    k = int(smooth_k)
    if k <= 1:
        return np.array([1.0], dtype=np.float32)
    if k % 2 == 0:
        k += 1
    if k == 3:
        return np.array([0.2, 0.6, 0.2], dtype=np.float32)
    half = k // 2
    sigma = max(0.6, float(half) / 1.25)
    xs = np.arange(-half, half + 1, dtype=np.float32)
    w = np.exp(-0.5 * (xs / sigma) ** 2)
    return w / float(w.sum())


def _read_mask_frame(masks_u8: np.ndarray, fi: int, overrides: dict[int, np.ndarray] | None = None) -> np.ndarray:
    if overrides is not None and fi in overrides:
        return overrides[fi]
    return masks_u8[fi]


def get_smoothed_mask_patch(
    masks_u8: np.ndarray,
    fi: int,
    seg_start: int,
    seg_end: int,
    y0: int,
    y1: int,
    x0: int,
    x1: int,
    *,
    smooth_k: int = 1,
    overrides: dict[int, np.ndarray] | None = None,
) -> np.ndarray:
    """Return temporally smoothed float32 [0..1] mask patch clamped to [seg_start, seg_end]."""
    w = _temporal_mask_weights(smooth_k)
    if w.size == 1:
        return _read_mask_frame(masks_u8, fi, overrides)[y0:y1, x0:x1].astype(np.float32) / 255.0
    half = w.size // 2
    acc = np.zeros((y1 - y0, x1 - x0), dtype=np.float32)
    for d in range(-half, half + 1):
        nf = max(int(seg_start), min(int(seg_end), int(fi) + d))
        patch = _read_mask_frame(masks_u8, nf, overrides)[y0:y1, x0:x1].astype(np.float32)
        acc += float(w[d + half]) * patch
    return np.clip(acc / 255.0, 0.0, 1.0)


def fill_segment_mask_gaps(
    masks_u8: np.ndarray,
    plans: list[SegmentPlan],
    *,
    threshold: int = 128,
) -> tuple[dict[int, np.ndarray], list[int]]:
    """Fill empty SAM3 dropout frames inside active segments via centroid-aligned mask warping.

    Returns `(overrides, filled_frame_indices)` so the caller avoids copying the full mask volume.
    """
    import cv2

    overrides: dict[int, np.ndarray] = {}
    filled: list[int] = []
    if not plans:
        return overrides, filled
    h, w = int(masks_u8.shape[1]), int(masks_u8.shape[2])

    for seg in plans:
        present: list[int] = []
        for fi in range(seg.start_frame, seg.end_frame + 1):
            if int(_read_mask_frame(masks_u8, fi, overrides).max()) >= threshold:
                present.append(fi)
        if not present:
            continue
        for pos in range(len(present) - 1):
            p_fi = present[pos]
            n_fi = present[pos + 1]
            if n_fi - p_fi <= 1:
                continue
            pm = _read_mask_frame(masks_u8, p_fi, overrides)
            nm = _read_mask_frame(masks_u8, n_fi, overrides)
            pys, pxs = np.where(pm >= threshold)
            nys, nxs = np.where(nm >= threshold)
            if pxs.size == 0 or nxs.size == 0:
                continue
            pcx, pcy = float(pxs.mean()), float(pys.mean())
            ncx, ncy = float(nxs.mean()), float(nys.mean())
            dx, dy = ncx - pcx, ncy - pcy

            rx0 = max(0, int(min(pxs.min(), nxs.min())) - 8)
            ry0 = max(0, int(min(pys.min(), nys.min())) - 8)
            rx1 = min(w, int(max(pxs.max(), nxs.max())) + 9)
            ry1 = min(h, int(max(pys.max(), nys.max())) + 9)
            rw, rh = rx1 - rx0, ry1 - ry0
            p_roi = pm[ry0:ry1, rx0:rx1].astype(np.float32)
            n_roi = nm[ry0:ry1, rx0:rx1].astype(np.float32)

            span = float(n_fi - p_fi)
            for g_fi in range(p_fi + 1, n_fi):
                t = float(g_fi - p_fi) / span
                mp = np.array([[1.0, 0.0, t * dx], [0.0, 1.0, t * dy]], dtype=np.float32)
                mn = np.array([[1.0, 0.0, -(1.0 - t) * dx], [0.0, 1.0, -(1.0 - t) * dy]], dtype=np.float32)
                wp = cv2.warpAffine(p_roi, mp, (rw, rh), flags=cv2.INTER_LINEAR, borderValue=0.0)
                wn = cv2.warpAffine(n_roi, mn, (rw, rh), flags=cv2.INTER_LINEAR, borderValue=0.0)
                blended = (1.0 - t) * wp + t * wn
                binary = blended >= float(threshold)
                if not np.any(binary):
                    binary = (wp >= float(threshold)) if t <= 0.5 else (wn >= float(threshold))
                if not np.any(binary):
                    binary = (p_roi >= float(threshold)) if t <= 0.5 else (n_roi >= float(threshold))
                full = np.zeros((h, w), dtype=np.uint8)
                full[ry0:ry1, rx0:rx1] = binary.astype(np.uint8) * 255
                overrides[g_fi] = full
                filled.append(g_fi)

    filled.sort()
    return overrides, filled


def match_border_color(
    refined_rgb: np.ndarray,
    orig_rgb: np.ndarray,
    alpha: np.ndarray,
    *,
    std_clamp: tuple[float, float] = (0.85, 1.18),
    min_ring_pixels: int = 64,
    ema_state: dict[str, np.ndarray] | None = None,
    ema_alpha: float = 1.0,
) -> tuple[np.ndarray, dict[str, float]]:
    """Shift/scale refined crop RGB toward original crop over the feather transition band.

    When `ema_state` is supplied with `0 < ema_alpha < 1`, channel gain/offset parameters are
    temporally smoothed across frames to suppress flicker when background texture crosses the rim.
    """
    ref_f = refined_rgb.astype(np.float32)
    ori_f = orig_rgb.astype(np.float32)
    ring = (alpha >= 0.05) & (alpha <= 0.45)
    if int(ring.sum()) < min_ring_pixels:
        ring = alpha >= 0.02

    a = max(0.01, min(1.0, float(ema_alpha)))
    use_ema = ema_state is not None and a < 1.0
    if int(ring.sum()) < min_ring_pixels:
        if use_ema and "rm" in ema_state:
            rm_v = ema_state["rm"]
            om_v = ema_state["om"]
            sc_v = ema_state["sc"]
            out = ref_f.copy()
            for ch in range(3):
                out[:, :, ch] = (ref_f[:, :, ch] - float(rm_v[ch])) * float(sc_v[ch]) + float(om_v[ch])
            return np.clip(out, 0.0, 255.0), {
                "mean_shift": round(float(np.mean(np.abs(om_v - rm_v))), 3),
                "scale": round(float(np.mean(sc_v)), 4),
            }
        return ref_f, {"mean_shift": 0.0, "scale": 1.0}

    rm_raw = np.empty(3, dtype=np.float32)
    om_raw = np.empty(3, dtype=np.float32)
    sc_raw = np.empty(3, dtype=np.float32)
    lo, hi = float(std_clamp[0]), float(std_clamp[1])
    for ch in range(3):
        rv = ref_f[:, :, ch][ring]
        ov = ori_f[:, :, ch][ring]
        rm_raw[ch] = float(rv.mean())
        om_raw[ch] = float(ov.mean())
        rs = float(rv.std())
        os_ = float(ov.std())
        sc_raw[ch] = 1.0 if rs < 1.0 else max(lo, min(hi, os_ / rs))

    if use_ema:
        assert ema_state is not None
        if "rm" not in ema_state:
            rm_v, om_v, sc_v = rm_raw.copy(), om_raw.copy(), sc_raw.copy()
        else:
            rm_v = a * rm_raw + (1.0 - a) * ema_state["rm"]
            om_v = a * om_raw + (1.0 - a) * ema_state["om"]
            sc_v = a * sc_raw + (1.0 - a) * ema_state["sc"]
        ema_state["rm"] = rm_v
        ema_state["om"] = om_v
        ema_state["sc"] = sc_v
    else:
        rm_v, om_v, sc_v = rm_raw, om_raw, sc_raw

    out = ref_f.copy()
    for ch in range(3):
        out[:, :, ch] = (ref_f[:, :, ch] - float(rm_v[ch])) * float(sc_v[ch]) + float(om_v[ch])
    return np.clip(out, 0.0, 255.0), {
        "mean_shift": round(float(np.mean(np.abs(om_v - rm_v))), 3),
        "scale": round(float(np.mean(sc_v)), 4),
    }


def _resolve_sam3_checkpoint(explicit: Path | None) -> Path:
    if explicit is not None:
        if not explicit.is_file():
            raise FileNotFoundError(f"SAM3 checkpoint not found: {explicit}")
        return explicit
    for cand in (DEFAULT_SAM3_MODEL, DEFAULT_SAM3_FALLBACK):
        if cand.is_file():
            return cand
    raise FileNotFoundError(f"No SAM3 checkpoint found under {DEFAULT_SAM3_MODEL.parent}")


def run_sam3_track(
    input_mp4: Path,
    prompt_text: str,
    out_masks_npz: Path,
    *,
    comfyui_dir: Path = DEFAULT_COMFYUI_DIR,
    checkpoint_path: Path | None = None,
    score_threshold: float = 0.30,
    start_frame: int = 0,
    max_frames: int = -1,
    anchor_frame: int = 0,
    device: str = "cuda",
    bin_dir: Path = DEFAULT_BIN_DIR,
) -> dict[str, Any]:
    """Run Easy-SAM3 text-prompted video segmentation directly (no ComfyUI server)."""
    _ensure_temp_dir()
    ckpt = _resolve_sam3_checkpoint(checkpoint_path)
    easy_sam3_dir = comfyui_dir / "custom_nodes" / "comfyui-easy-sam3"
    if not easy_sam3_dir.is_dir():
        raise FileNotFoundError(f"comfyui-easy-sam3 not found: {easy_sam3_dir}")

    info = probe_video(input_mp4, bin_dir / "ffprobe.exe")
    w, h, total_f = info["width"], info["height"], info["frames"]
    track_f = total_f if max_frames <= 0 else min(total_f, int(max_frames))

    # Extract frames into a temporary JPEG folder on V: for SAM3 video predictor (low RAM, exact indices)
    if str(comfyui_dir) not in sys.path:
        sys.path.insert(0, str(comfyui_dir))
    easy_parent = str(comfyui_dir / "custom_nodes")
    if easy_parent not in sys.path:
        sys.path.insert(0, easy_parent)

    import torch
    from PIL import Image

    # Import vendored `sam3` package directly from comfyui-easy-sam3 without Comfy node registration
    if str(easy_sam3_dir) not in sys.path:
        sys.path.insert(0, str(easy_sam3_dir))
    from sam3.model_builder import build_sam3_video_predictor  # type: ignore

    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="sam3-frames-", dir=str(DEFAULT_TEMP_DIR)) as tmp_dir:
        frames_dir = Path(tmp_dir)
        cmd = [
            str(bin_dir / "ffmpeg.exe"), "-nostdin", "-v", "error",
            "-i", str(input_mp4),
            "-vf", f"select='between(n,{start_frame},{start_frame + track_f - 1})'",
            "-fps_mode", "passthrough", "-q:v", "2",
            str(frames_dir / "%06d.jpg"),
        ]
        subprocess.run(cmd, check=True)
        frame_files = sorted(frames_dir.glob("*.jpg"))
        if not frame_files:
            raise RuntimeError("No frames extracted for SAM3 tracking")
        pil_frames = [Image.open(fp).convert("RGB") for fp in frame_files]

        predictor = build_sam3_video_predictor(checkpoint_path=str(ckpt), gpus_to_use=None)
        if hasattr(predictor.model, "score_threshold_detection"):
            predictor.model.score_threshold_detection = float(score_threshold)
        resp = predictor.handle_request(request=dict(type="start_session", resource_path=pil_frames))
        session_id = resp["session_id"]
        predictor.model.to(torch.device(device))

        masks_u8 = np.zeros((len(pil_frames), h, w), dtype=np.uint8)
        try:
            with torch.autocast("cuda" if device.startswith("cuda") else "cpu", dtype=torch.bfloat16):
                predictor.handle_request(request=dict(
                    type="add_prompt",
                    session_id=session_id,
                    frame_index=int(anchor_frame),
                    text=prompt_text,
                ))
                for prop in predictor.handle_stream_request(request=dict(
                    type="propagate_in_video",
                    session_id=session_id,
                    propagation_direction="both",
                    start_frame_index=int(anchor_frame),
                    max_frame_num_to_track=None,
                )):
                    fi = int(prop.get("frame_index", 0))
                    outs = prop.get("outputs") or {}
                    bm = outs.get("out_binary_masks")
                    if bm is not None and getattr(bm, "shape", (0,))[0] > 0 and 0 <= fi < len(pil_frames):
                        merged = np.any(np.asarray(bm), axis=0)
                        masks_u8[fi] = (merged.astype(np.uint8) * 255)
        finally:
            try:
                predictor.handle_request(request=dict(type="close_session", session_id=session_id))
            except Exception:
                pass
            try:
                predictor.model.to("cpu")
                predictor.shutdown()
            except Exception:
                pass
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

    out_masks_npz.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        str(out_masks_npz),
        masks=masks_u8,
        width=np.int32(w),
        height=np.int32(h),
        start_frame=np.int32(start_frame),
        fps=np.float32(info["fps"]),
    )
    non_empty = int(np.sum(masks_u8.reshape(masks_u8.shape[0], -1).max(axis=1) > 0))
    summary = {
        "input": str(input_mp4),
        "prompt": prompt_text,
        "checkpoint": str(ckpt),
        "frames_tracked": int(masks_u8.shape[0]),
        "frames_detected": non_empty,
        "coverage_pct": round(100.0 * non_empty / max(1, masks_u8.shape[0]), 2),
        "elapsed_s": round(time.perf_counter() - t0, 2),
        "masks_npz": str(out_masks_npz),
    }
    return summary


def cleanup_mask_open_reconstruct(
    masks_u8: np.ndarray,
    *,
    shrink_px: int = 4,
    min_frames: int = 1,
    edge_grow_px: int = 0,
    threshold: int = 128,
) -> tuple[np.ndarray, int, int]:
    """3D (t, y, x) morphological opening by reconstruction (adapted from MaskVidExperiments).

    Erodes spatially so thin flickering specks vanish, then keeps the exact original silhouette
    (including thin protrusions like flags/antennae) of every 3D connected component with a
    surviving core and persistence >= `min_frames`. Returns `(cleaned_u8, dropped_components, dropped_pixels)`.
    """
    if shrink_px <= 0 and min_frames <= 1:
        return masks_u8, 0, 0
    from scipy import ndimage

    binary = masks_u8 >= int(threshold)
    if not np.any(binary):
        return masks_u8, 0, 0

    spatial = np.zeros((3, 3, 3), dtype=bool)
    spatial[1] = [[0, 1, 0], [1, 1, 1], [0, 1, 0]]
    eroded = (
        ndimage.binary_erosion(binary, structure=spatial, iterations=int(shrink_px), border_value=1)
        if shrink_px > 0
        else binary
    )
    labels, count = ndimage.label(binary, structure=np.ones((3, 3, 3), dtype=bool))
    if count == 0:
        return masks_u8, 0, 0

    keep = np.zeros(count + 1, dtype=bool)
    keep[np.unique(labels[eroded])] = True
    if min_frames > 1:
        for lbl, loc in enumerate(ndimage.find_objects(labels), start=1):
            if loc is not None and (loc[0].stop - loc[0].start) < int(min_frames):
                keep[lbl] = False
    keep[0] = False
    dropped_components = int(count - int(keep[1:].sum()))
    mask_keep = keep[labels]
    if edge_grow_px > 0 and np.any(mask_keep):
        mask_keep = ndimage.binary_dilation(mask_keep, structure=spatial, iterations=int(edge_grow_px))
    cleaned = np.where(mask_keep, masks_u8, np.uint8(0))
    dropped_pixels = int(np.count_nonzero(binary) - np.count_nonzero(cleaned >= int(threshold)))
    return cleaned, dropped_components, max(0, dropped_pixels)


def cleanup_mask_components(
    masks_u8: np.ndarray,
    *,
    min_area: int = 500,
    min_frames: int = 2,
    threshold: int = 128,
) -> tuple[np.ndarray, int, int]:
    """3D (t, y, x) connected-component cleanup (adapted from MaskVidExperiments `components` mode).

    A blob survives if its peak single-frame area >= `min_area` and it is either subject-sized
    (peak >= 50% of the largest blob) or persists for >= `min_frames` frames.
    """
    from scipy import ndimage

    binary = masks_u8 >= int(threshold)
    if not np.any(binary):
        return masks_u8, 0, 0
    labels, count = ndimage.label(binary, structure=np.ones((3, 3, 3), dtype=bool))
    if count == 0:
        return masks_u8, 0, 0
    span = np.zeros(count + 1, dtype=np.int64)
    for lbl, loc in enumerate(ndimage.find_objects(labels), start=1):
        if loc is not None:
            span[lbl] = loc[0].stop - loc[0].start
    peak = np.zeros(count + 1, dtype=np.int64)
    for frame in labels:
        peak = np.maximum(peak, np.bincount(frame.ravel(), minlength=count + 1))
    span[0] = 0
    peak[0] = 0
    subject = peak >= 0.5 * peak.max() if peak.max() > 0 else np.zeros_like(peak, dtype=bool)
    keep = (peak >= max(0, int(min_area))) & (subject | (span >= max(1, int(min_frames))))
    keep[0] = False
    dropped_components = int(count - int(keep[1:].sum()))
    cleaned = np.where(keep[labels], masks_u8, np.uint8(0))
    dropped_pixels = int(np.count_nonzero(binary) - np.count_nonzero(cleaned >= int(threshold)))
    return cleaned, dropped_components, max(0, dropped_pixels)


def project_h3_token_grid_2d(alpha_2d: np.ndarray, *, cell_px: int = 32, active_thresh: float = 1e-3) -> np.ndarray:
    """Expand a 2D mask to the exact MiniMax-H3 16x16 VAE * 2x2 DiT patch token footprint (32x32 crop px)."""
    h, w = alpha_2d.shape[:2]
    c = max(1, int(cell_px))
    gh = (h + c - 1) // c
    gw = (w + c - 1) // c
    padded = np.zeros((gh * c, gw * c), dtype=np.float32)
    padded[:h, :w] = alpha_2d.astype(np.float32)
    blocks = padded.reshape(gh, c, gw, c).max(axis=(1, 3))
    active = (blocks > float(active_thresh)).astype(np.uint8)
    return np.repeat(np.repeat(active, c, axis=0), c, axis=1)[:h, :w]


def _draw_working_mask_overlay(
    frame_rgb: np.ndarray,
    fi: int,
    masks_u8: np.ndarray,
    seg_hit: tuple[SegmentPlan, int] | None,
    *,
    mask_overrides: dict[int, np.ndarray] | None = None,
    mask_smooth_frames: int = 3,
    mask_close_px: int = 5,
    gen_grow_px: int = 6,
    gen_feather_px: int = 6,
    gen_grow_shape: str = "round",
    gen_feather_mode: str = "outward",
    stitch_grow_px: int = -1,
    stitch_feather_px: int = -1,
    scale_to_source: bool = True,
    filled_set: set[int] | None = None,
    show_token_grid: bool = True,
    reverse_shot: bool = False,
) -> tuple[np.ndarray, bool]:
    """Overlay the exact working generation mask, stitch feather ring, and crop box onto a source frame.

    Returns `(overlay_rgb, is_clipped)` where `is_clipped` is True when mask pixels extend outside `src_box`.
    """
    import cv2

    vis = frame_rgb.copy()
    h, w = vis.shape[:2]
    font_s = max(0.55, w / 2200.0)
    thick = max(2, w // 700)

    if seg_hit is None:
        hud = f"f{fi:03d} | UNTRACKED (original)"
        (tw_, th_), _ = cv2.getTextSize(hud, cv2.FONT_HERSHEY_SIMPLEX, font_s, 2)
        cv2.rectangle(vis, (8, 8), (22 + tw_, 20 + th_), (0, 0, 0), -1)
        cv2.putText(vis, hud, (15, 13 + th_), cv2.FONT_HERSHEY_SIMPLEX, font_s, (200, 200, 200), 2, cv2.LINE_AA)
        return vis, False

    seg, li = seg_hit
    x0, y0, x1, y1 = seg.rects[li]
    full_m = _read_mask_frame(masks_u8, fi, mask_overrides)

    # Check if raw mask extends outside src_box (guillotine clipping) at exact source coordinates
    fys, fxs = np.where(full_m >= 128)
    is_clipped = False
    outside_raw: np.ndarray | None = None
    if fxs.size > 0:
        if int(fxs.min()) < x0 or int(fxs.max()) >= x1 or int(fys.min()) < y0 or int(fys.max()) >= y1:
            is_clipped = True
            outside_raw = full_m >= 128
            outside_raw[y0:y1, x0:x1] = False

    # Compute morphology/blur in ROI cropped to preview resolution when downscaled (identical visuals, ~10-15x faster!)
    raw_patch = get_smoothed_mask_patch(
        masks_u8, fi, seg.start_frame, seg.end_frame, y0, y1, x0, x1,
        smooth_k=mask_smooth_frames, overrides=mask_overrides,
    )
    if outside_raw is not None and np.any(outside_raw):
        vis[outside_raw] = np.clip(
            vis[outside_raw].astype(np.float32) * 0.45 + np.array([255, 35, 35], dtype=np.float32) * 0.55,
            0, 255,
        ).astype(np.uint8)
        ocnts, _ = cv2.findContours(outside_raw.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(vis, ocnts, -1, (255, 30, 30), max(2, thick))

    eff_c = scale_px_to_source(int(mask_close_px), seg) if scale_to_source else max(0, int(mask_close_px))
    eff_gg = scale_px_to_source(int(gen_grow_px), seg) if scale_to_source else max(0, int(gen_grow_px))
    eff_gf = scale_px_to_source(int(gen_feather_px), seg) if scale_to_source else max(0, int(gen_feather_px))
    base_sg = int(stitch_grow_px) if int(stitch_grow_px) >= 0 else int(gen_grow_px)
    base_sf = int(stitch_feather_px) if int(stitch_feather_px) >= 0 else int(gen_feather_px)
    eff_sg = scale_px_to_source(base_sg, seg) if scale_to_source else max(0, base_sg)
    eff_sf = scale_px_to_source(base_sf, seg) if scale_to_source else max(0, base_sf)

    if float(raw_patch.max()) > 0.0:
        rh, rw = raw_patch.shape
        # Work at <=640px max side for fast morphology/blur (exact visual match at preview resolution)
        work_scale = min(1.0, 640.0 / max(1, max(rw, rh)))
        if work_scale < 0.99:
            wrw = max(2, int(round(rw * work_scale)))
            wrh = max(2, int(round(rh * work_scale)))
            p_work = cv2.resize(raw_patch, (wrw, wrh), interpolation=cv2.INTER_AREA)
            wc = max(1, int(round(eff_c * work_scale))) if eff_c > 0 else 0
            wgg = max(1, int(round(eff_gg * work_scale))) if eff_gg > 0 else 0
            wgf = max(1, int(round(eff_gf * work_scale))) if eff_gf > 0 else 0
            wsg = max(1, int(round(eff_sg * work_scale))) if eff_sg > 0 else 0
            wsf = max(1, int(round(eff_sf * work_scale))) if eff_sf > 0 else 0
        else:
            p_work, wc, wgg, wgf, wsg, wsf = raw_patch, eff_c, eff_gg, eff_gf, eff_sg, eff_sf

        gen_alpha_w = build_soft_alpha(
            p_work, grow_px=wgg, feather_px=wgf, rim_clamp_px=0, close_px=wc,
            grow_shape=gen_grow_shape, feather_mode=gen_feather_mode,
        )
        gen_alpha = gen_alpha_w if work_scale >= 0.99 else cv2.resize(gen_alpha_w, (rw, rh), interpolation=cv2.INTER_LINEAR)
        if gen_feather_px <= 0:
            gen_bin = gen_alpha >= 0.35
            roi = vis[y0:y1, x0:x1]
            roi[gen_bin] = np.clip(
                roi[gen_bin].astype(np.float32) * 0.62 + np.array([0, 235, 85], dtype=np.float32) * 0.38,
                0, 255,
            ).astype(np.uint8)
            g_u8 = gen_bin.astype(np.uint8)
        else:
            a3 = (gen_alpha * 0.42)[:, :, None]
            roi = vis[y0:y1, x0:x1].astype(np.float32)
            tint = np.array([0, 235, 85], dtype=np.float32)
            vis[y0:y1, x0:x1] = np.clip(roi * (1.0 - a3) + tint * a3, 0, 255).astype(np.uint8)
            g_u8 = (gen_alpha >= 0.35).astype(np.uint8)
        gcnts, _ = cv2.findContours(g_u8, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(vis, gcnts, -1, (0, 255, 70), max(2, thick // 2), offset=(x0, y0))

        if eff_sf > 0 or eff_sg != eff_gg:
            st_alpha_w = build_soft_alpha(p_work, grow_px=wsg, feather_px=wsf, rim_clamp_px=max(1, int(round(4 * work_scale))), close_px=wc)
            st_alpha = st_alpha_w if work_scale >= 0.99 else cv2.resize(st_alpha_w, (rw, rh), interpolation=cv2.INTER_LINEAR)
            scnts, _ = cv2.findContours((st_alpha >= 0.12).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            cv2.drawContours(vis, scnts, -1, (255, 210, 0), max(2, thick // 2), offset=(x0, y0))

        if show_token_grid:
            # Show the actual stepped 16x16x4 * 2x2 H3 DiT token grid footprint in crop space (32 crop px cells).
            tok_mask_crop = project_h3_token_grid_2d(
                cv2.resize(gen_alpha, (seg.crop_w, seg.crop_h), interpolation=cv2.INTER_LINEAR),
                cell_px=32,
                active_thresh=1e-3,
            )
            tok_src = cv2.resize(tok_mask_crop, (rw, rh), interpolation=cv2.INTER_NEAREST)
            tcnts, _ = cv2.findContours(tok_src, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            cv2.drawContours(vis, tcnts, -1, (235, 65, 255), max(1, thick // 2), offset=(x0, y0))

    box_col = (255, 40, 40) if is_clipped else (0, 255, 255)
    cv2.rectangle(vis, (x0, y0), (x1 - 1, y1 - 1), box_col, max(2, thick))
    tag = "CLIPPED!" if is_clipped else ("FILLED" if (filled_set and fi in filled_set) else "OK")
    if reverse_shot:
        tag = f"{tag} [REV]"
    hud_col = (255, 80, 80) if is_clipped else (255, 255, 0)
    hud = f"f{fi:03d} | s{seg.index} [{seg.src_box_w}x{seg.src_box_h}->{seg.crop_w}x{seg.crop_h}] {tag}"
    (tw_, th_), _ = cv2.getTextSize(hud, cv2.FONT_HERSHEY_SIMPLEX, font_s, 2)
    cv2.rectangle(vis, (8, 8), (22 + tw_, 20 + th_), (0, 0, 0), -1)
    cv2.putText(vis, hud, (15, 13 + th_), cv2.FONT_HERSHEY_SIMPLEX, font_s, hud_col, 2, cv2.LINE_AA)
    return vis, is_clipped


def render_working_mask_preview(
    input_mp4: Path,
    masks_u8: np.ndarray,
    plans: list[SegmentPlan],
    *,
    out_jpg: Path | None = None,
    out_mp4: Path | None = None,
    mask_overrides: dict[int, np.ndarray] | None = None,
    filled_frames: list[int] | None = None,
    mask_smooth_frames: int = 3,
    mask_close_px: int = 5,
    gen_grow_px: int = 6,
    gen_feather_px: int = 6,
    gen_grow_shape: str = "round",
    gen_feather_mode: str = "outward",
    stitch_grow_px: int = -1,
    stitch_feather_px: int = -1,
    scale_to_source: bool = True,
    reverse_shot: bool = False,
    reverse_segments: set[int] | None = None,
    samples: int = 12,
    max_preview_width: int = 1280,
    bin_dir: Path = DEFAULT_BIN_DIR,
) -> dict[str, Any]:
    """Render full-video overlay MP4 + contact sheet JPG showing the exact working mask over source video.

    Green fill/contour = working generation mask sent to `tela.exe` (gap-filled, smoothed, closed, dilated).
    Amber contour      = outer stitch feather zone (when different from generation mask).
    Cyan box           = floating `src_box` crop window (turns red with red mask tint if CLIPPED outside box).
    """
    import cv2

    _ensure_temp_dir()
    info = probe_video(input_mp4, bin_dir / "ffprobe.exe")
    w, h, total_f = info["width"], info["height"], info["frames"]
    fps_s = info["r_frame_rate"]
    frame_bytes = w * h * 3

    lookup: dict[int, tuple[SegmentPlan, int]] = {}
    for seg in plans:
        for li in range(seg.frame_count):
            lookup[seg.start_frame + li] = (seg, li)
    filled_set = set(filled_frames or ())

    pw = min(w, int(max_preview_width))
    pw = max(2, (pw // 2) * 2)
    ph = max(2, (int(round(h * pw / max(1, w))) // 2) * 2)

    if out_mp4 is not None:
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
    if out_jpg is not None:
        out_jpg.parent.mkdir(parents=True, exist_ok=True)

    # Pick balanced contact-sheet frame indices (prioritizing active segments + clipped/filled frames)
    sheet_tiles: dict[int, np.ndarray] = {}
    clipped_frames: list[int] = []
    if out_jpg is not None and total_f > 0:
        active_idxs = sorted(lookup.keys())
        base_pool = active_idxs if active_idxs else list(range(total_f))
        picks: list[int] = []
        if len(base_pool) <= samples:
            picks = list(base_pool)
        else:
            picks = sorted({base_pool[int(round(i * (len(base_pool) - 1) / max(1, samples - 1)))] for i in range(samples)})
        for ff in sorted(filled_set):
            if ff not in picks and len(picks) < samples + 4:
                picks.append(ff)
        pick_set = set(picks)
    else:
        pick_set = set()

    dec = subprocess.Popen([
        str(bin_dir / "ffmpeg.exe"), "-nostdin", "-v", "error",
        "-i", str(input_mp4), "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ], stdout=subprocess.PIPE)
    enc = None
    tmp_mp4 = None
    tmp_ctx = None
    if out_mp4 is not None:
        tmp_ctx = tempfile.TemporaryDirectory(prefix="sam3-mprev-", dir=str(DEFAULT_TEMP_DIR))
        tmp_mp4 = Path(tmp_ctx.name) / "mask_preview.mp4"
        enc = subprocess.Popen([
            str(bin_dir / "ffmpeg.exe"), "-y", "-nostdin", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{pw}x{ph}", "-r", fps_s, "-i", "pipe:0",
            "-c:v", "libx264", "-crf", "23", "-preset", "veryfast",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(tmp_mp4),
        ], stdin=subprocess.PIPE)

    assert dec.stdout is not None
    try:
        for fi in range(total_f):
            buf = dec.stdout.read(frame_bytes)
            if len(buf) != frame_bytes:
                break
            frame = np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 3)
            seg_hit = lookup.get(fi)
            seg_rev = bool(reverse_shot or (reverse_segments is not None and seg_hit is not None and seg_hit[0].index in reverse_segments))
            vis, is_clip = _draw_working_mask_overlay(
                frame, fi, masks_u8, seg_hit,
                mask_overrides=mask_overrides,
                mask_smooth_frames=mask_smooth_frames,
                mask_close_px=mask_close_px,
                gen_grow_px=gen_grow_px,
                gen_feather_px=gen_feather_px,
                gen_grow_shape=gen_grow_shape,
                gen_feather_mode=gen_feather_mode,
                stitch_grow_px=stitch_grow_px,
                stitch_feather_px=stitch_feather_px,
                scale_to_source=scale_to_source,
                filled_set=filled_set,
                reverse_shot=seg_rev,
            )
            if is_clip:
                clipped_frames.append(fi)
            if enc is not None and enc.stdin is not None:
                small = vis if (pw == w and ph == h) else cv2.resize(vis, (pw, ph), interpolation=cv2.INTER_AREA)
                enc.stdin.write(small.tobytes())
            if out_jpg is not None and (fi in pick_set or (is_clip and len(sheet_tiles) < samples + 4)):
                sheet_tiles[fi] = cv2.resize(vis, (640, max(120, int(round(640 * h / max(1, w))))), interpolation=cv2.INTER_AREA)
        if enc is not None and enc.stdin is not None:
            enc.stdin.close()
    finally:
        dec.stdout.close()
        if enc is not None and enc.stdin is not None and not enc.stdin.closed:
            enc.stdin.close()
    if dec.wait() or (enc is not None and enc.wait()):
        if tmp_ctx is not None:
            tmp_ctx.cleanup()
        raise RuntimeError("FFmpeg error while rendering working mask preview")

    if out_mp4 is not None and tmp_mp4 is not None:
        shutil.copyfile(str(tmp_mp4), str(out_mp4))
    if tmp_ctx is not None:
        tmp_ctx.cleanup()

    if out_jpg is not None and sheet_tiles:
        # Ensure up to `samples` tiles, keeping clipped frames visible first if any exist
        chosen_fs = sorted(sheet_tiles.keys())
        if len(chosen_fs) > samples:
            must = [f for f in clipped_frames if f in sheet_tiles][: max(1, samples // 3)]
            rest = [f for f in chosen_fs if f not in must]
            need = max(0, samples - len(must))
            if need and rest:
                sub = [rest[int(round(i * (len(rest) - 1) / max(1, need - 1)))] for i in range(min(need, len(rest)))]
            else:
                sub = []
            chosen_fs = sorted(set(must + sub))
        tw, th = next(iter(sheet_tiles.values())).shape[1], next(iter(sheet_tiles.values())).shape[0]
        cols = min(4, len(chosen_fs))
        rows = (len(chosen_fs) + cols - 1) // cols
        canvas = np.zeros((rows * th, cols * tw, 3), dtype=np.uint8)
        for k, fi in enumerate(chosen_fs):
            r_i, c_i = divmod(k, cols)
            canvas[r_i * th : (r_i + 1) * th, c_i * tw : (c_i + 1) * tw] = sheet_tiles[fi]
        cv2.imwrite(str(out_jpg), cv2.cvtColor(canvas, cv2.COLOR_RGB2BGR), [int(cv2.IMWRITE_JPEG_QUALITY), 90])

    return {
        "preview_jpg": str(out_jpg) if out_jpg is not None else "",
        "preview_mp4": str(out_mp4) if out_mp4 is not None else "",
        "frames_total": total_f,
        "preview_size": f"{pw}x{ph}",
        "clipped_frames": clipped_frames,
    }


def save_track_preview(
    input_mp4: Path,
    masks_u8: np.ndarray,
    plans: list[SegmentPlan],
    out_jpg: Path,
    bin_dir: Path = DEFAULT_BIN_DIR,
    samples: int = 8,
    mask_overrides: dict[int, np.ndarray] | None = None,
) -> None:
    """Render an evenly-spaced preview sheet showing green SAM3 masks and cyan floating crop boxes."""
    import cv2

    n = int(masks_u8.shape[0])
    idxs = sorted({int(round(i * (n - 1) / max(1, samples - 1))) for i in range(min(samples, n))})
    rect_by_frame: dict[int, tuple[int, int, int, int]] = {}
    for seg in plans:
        for i, r in enumerate(seg.rects):
            rect_by_frame[seg.start_frame + i] = r

    sel = "+".join(f"eq(n,{i})" for i in idxs)
    info = probe_video(input_mp4, bin_dir / "ffprobe.exe")
    raw = subprocess.check_output([
        str(bin_dir / "ffmpeg.exe"), "-nostdin", "-v", "error",
        "-i", str(input_mp4), "-vf", f"select='{sel}'", "-fps_mode", "passthrough",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ])
    frames = np.frombuffer(raw, dtype=np.uint8).reshape(len(idxs), info["height"], info["width"], 3)

    tw, th = 480, max(120, int(round(480 * info["height"] / info["width"])))
    cols = min(4, len(idxs))
    rows = (len(idxs) + cols - 1) // cols
    canvas = np.zeros((rows * th, cols * tw, 3), dtype=np.uint8)
    for k, fi in enumerate(idxs):
        vis = frames[k].copy()
        m = _read_mask_frame(masks_u8, fi, mask_overrides) > 127
        if np.any(m):
            vis[m] = np.clip(vis[m].astype(np.float32) * 0.6 + np.array([0, 220, 80], dtype=np.float32) * 0.4, 0, 255).astype(np.uint8)
        if fi in rect_by_frame:
            x0, y0, x1, y1 = rect_by_frame[fi]
            cv2.rectangle(vis, (x0, y0), (x1 - 1, y1 - 1), (0, 255, 255), max(2, info["width"] // 500))
        tile = cv2.resize(vis, (tw, th), interpolation=cv2.INTER_AREA)
        cv2.rectangle(tile, (0, 0), (130, 24), (0, 0, 0), -1)
        cv2.putText(tile, f"f{fi}", (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 0), 1, cv2.LINE_AA)
        r_i, c_i = divmod(k, cols)
        canvas[r_i * th : (r_i + 1) * th, c_i * tw : (c_i + 1) * tw] = tile

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_jpg), cv2.cvtColor(canvas, cv2.COLOR_RGB2BGR), [int(cv2.IMWRITE_JPEG_QUALITY), 92])


def extract_segment_crops(
    input_mp4: Path,
    masks_u8: np.ndarray,
    seg: SegmentPlan,
    out_rgb_mp4: Path,
    out_mask_mp4: Path,
    *,
    fps: float = 24.0,
    mask_overrides: dict[int, np.ndarray] | None = None,
    mask_smooth_frames: int = 1,
    mask_close_px: int = 0,
    binarize_mask: bool = False,
    binarize_threshold: float = 0.35,
    resize_method: str = "auto",
    bin_dir: Path = DEFAULT_BIN_DIR,
) -> None:
    """Stream source frames and write padded H3-ready RGB + grayscale mask crop videos."""
    import cv2

    info = probe_video(input_mp4, bin_dir / "ffprobe.exe")
    w, h = info["width"], info["height"]
    frame_bytes = w * h * 3
    padded_n = h3_padded_frames(seg.frame_count)
    fps_s = f"{fps:.6f}".rstrip("0").rstrip(".")

    dec = subprocess.Popen([
        str(bin_dir / "ffmpeg.exe"), "-nostdin", "-v", "error",
        "-i", str(input_mp4),
        "-vf", f"select='between(n,{seg.start_frame},{seg.end_frame})'",
        "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ], stdout=subprocess.PIPE)
    enc_rgb = subprocess.Popen([
        str(bin_dir / "ffmpeg.exe"), "-y", "-nostdin", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{seg.crop_w}x{seg.crop_h}", "-r", fps_s, "-i", "pipe:0",
        "-c:v", "libx264", "-crf", "8", "-preset", "fast", "-pix_fmt", "yuv420p", str(out_rgb_mp4),
    ], stdin=subprocess.PIPE)
    enc_msk = subprocess.Popen([
        str(bin_dir / "ffmpeg.exe"), "-y", "-nostdin", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{seg.crop_w}x{seg.crop_h}", "-r", fps_s, "-i", "pipe:0",
        "-c:v", "libx264", "-crf", "0", "-preset", "fast", "-pix_fmt", "yuv420p", str(out_mask_mp4),
    ], stdin=subprocess.PIPE)

    ckernel = None
    if mask_close_px > 0:
        ck = max(3, int(mask_close_px) * 2 + 1)
        ckernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ck, ck))

    assert dec.stdout and enc_rgb.stdin and enc_msk.stdin
    last_rgb = last_msk = None
    count = 0
    try:
        for local_i, (x0, y0, x1, y1) in enumerate(seg.rects):
            buf = dec.stdout.read(frame_bytes)
            if len(buf) != frame_bytes:
                raise RuntimeError(f"Short read decoding frame {seg.start_frame + local_i}")
            frame = np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 3)
            fi = seg.start_frame + local_i
            m_f = get_smoothed_mask_patch(
                masks_u8, fi, seg.start_frame, seg.end_frame, y0, y1, x0, x1,
                smooth_k=mask_smooth_frames, overrides=mask_overrides,
            )
            if ckernel is not None:
                m_f = cv2.morphologyEx(m_f, cv2.MORPH_CLOSE, ckernel)
            if binarize_mask:
                m_u8 = (m_f >= float(binarize_threshold)).astype(np.uint8) * 255
            else:
                m_u8 = np.clip(np.round(m_f * 255.0), 0, 255).astype(np.uint8)
            crop_rgb = resize_rgb_frame(frame[y0:y1, x0:x1], seg.crop_w, seg.crop_h, method=resize_method)
            crop_msk = cv2.resize(m_u8, (seg.crop_w, seg.crop_h), interpolation=cv2.INTER_NEAREST if binarize_mask else cv2.INTER_AREA)
            enc_rgb.stdin.write(crop_rgb.tobytes())
            enc_msk.stdin.write(crop_msk.tobytes())
            last_rgb, last_msk = crop_rgb, crop_msk
            count += 1
        while count < padded_n and last_rgb is not None and last_msk is not None:
            enc_rgb.stdin.write(last_rgb.tobytes())
            enc_msk.stdin.write(last_msk.tobytes())
            count += 1
    finally:
        dec.stdout.close()
        enc_rgb.stdin.close()
        enc_msk.stdin.close()
    if dec.wait() or enc_rgb.wait() or enc_msk.wait():
        raise RuntimeError("FFmpeg error while extracting floating segment crops")


def resolve_lora_specs(
    lora_preset: str = "taomate_lms",
    *,
    lora_strength: float = -1.0,
    lora_file: Path | None = None,
    lora_mode: str = "branch",
    models: Path = DEFAULT_MODELS_DIR,
    tela_models: Path = DEFAULT_TELA_MODELS,
) -> list[str]:
    """Resolve CLI `--lora` values from a preset or custom file with optional strength override.

    `lora_strength < 0` keeps the preset's built-in weights (or `1.0` for `--lora-file`).
    `lora_strength == 0` disables LoRA (`["none"]`).
    For `overlay:fold + main:branch` companion presets, the `:fold` overlay stays at its built-in
    weight while the main `:branch` LoRA takes `lora_strength`. For multi-branch presets such as
    `taomate_lms`, all branch weights scale proportionally by `lora_strength`.
    """
    strength = float(lora_strength)
    if not math.isfinite(strength):
        raise ValueError(f"lora_strength must be finite, got {lora_strength!r}")
    if lora_mode not in ("branch", "fold"):
        raise ValueError(f"Invalid lora_mode {lora_mode!r}; expected 'branch' or 'fold'")
    if lora_file is not None:
        if strength == 0.0:
            return ["none"]
        eff_s = 1.0 if strength < 0.0 else strength
        return [f"{lora_file}:{eff_s:g}:{lora_mode}"]

    if lora_preset not in LORA_PRESETS:
        raise ValueError(f"Unknown lora_preset {lora_preset!r}; expected one of {tuple(LORA_PRESETS)}")
    lp = LORA_PRESETS[lora_preset]
    if not lp["loras"] or strength == 0.0:
        return ["none"]

    specs: list[str] = []
    has_fold_companion = any(mode == "fold" for _, _, _, mode in lp["loras"]) and any(
        mode != "fold" for _, _, _, mode in lp["loras"]
    )
    for root_kind, rel_path, base_strength, attach_mode in lp["loras"]:
        base_root = tela_models if root_kind == "tela_models" else models
        if strength < 0.0:
            eff_s = float(base_strength)
        elif has_fold_companion and attach_mode == "fold":
            eff_s = float(base_strength)
        elif has_fold_companion or len(lp["loras"]) == 1:
            eff_s = strength
        else:
            eff_s = float(base_strength) * strength
        specs.append(f"{base_root / rel_path}:{round(eff_s, 4):g}:{attach_mode}")
    return specs


def extract_continuation_context_crops(
    input_mp4: Path,
    masks_u8: np.ndarray,
    prev_seg: SegmentPlan,
    prev_refined_mp4: Path,
    cur_seg: SegmentPlan,
    ctx_count: int,
    out_rgb_mp4: Path,
    out_mask_mp4: Path,
    *,
    fps: float = 24.0,
    mask_overrides: dict[int, np.ndarray] | None = None,
    mask_smooth_frames: int = 3,
    mask_close_px: int = 0,
    stitch_grow_px: int = 0,
    stitch_feather_px: int = 5,
    scale_to_source: bool = True,
    binarize_mask: bool = False,
    binarize_threshold: float = 0.35,
    resize_method: str = "auto",
    bin_dir: Path = DEFAULT_BIN_DIR,
) -> int:
    """Build crop+mask videos prepending `ctx_count` stitched tail frames from `prev_seg` with `mask=0`.

    Works even when `prev_seg` and `cur_seg` have different `src_box` / `crop_size`, ensuring seamless
    causal continuation across adjacent H3 windows (`{0}, {1..4}, {5..8}`). Returns total active+ctx frames.
    """
    import cv2

    ctx_n = max(1, int(ctx_count))
    total_actual = ctx_n + cur_seg.frame_count
    padded_n = h3_padded_frames(total_actual)
    ctx_start = cur_seg.start_frame - ctx_n
    if ctx_start < prev_seg.start_frame or cur_seg.start_frame != prev_seg.end_frame + 1:
        raise ValueError(f"Segments are not contiguous for {ctx_n}f causal continuation")

    info = probe_video(input_mp4, bin_dir / "ffprobe.exe")
    w, h = info["width"], info["height"]
    fps_s = f"{fps:.6f}".rstrip("0").rstrip(".")

    def _read_span(mp4_p: Path, s_i: int, e_i: int, fw: int, fh: int) -> np.ndarray:
        raw = subprocess.check_output([
            str(bin_dir / "ffmpeg.exe"), "-nostdin", "-v", "error",
            "-i", str(mp4_p), "-vf", f"select='between(n,{s_i},{e_i})'",
            "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
        ])
        return np.frombuffer(raw, dtype=np.uint8).reshape(e_i - s_i + 1, fh, fw, 3)

    base_ctx = _read_span(input_mp4, ctx_start, cur_seg.start_frame - 1, w, h).copy()
    prev_local_s = ctx_start - prev_seg.start_frame
    prev_local_e = prev_seg.frame_count - 1
    prev_ref = _read_span(prev_refined_mp4, prev_local_s, prev_local_e, prev_seg.crop_w, prev_seg.crop_h)
    base_act = _read_span(input_mp4, cur_seg.start_frame, cur_seg.end_frame, w, h)

    pg = scale_px_to_source(int(stitch_grow_px), prev_seg) if scale_to_source else max(0, int(stitch_grow_px))
    pf = scale_px_to_source(int(stitch_feather_px), prev_seg) if scale_to_source else max(0, int(stitch_feather_px))
    pc = scale_px_to_source(int(mask_close_px), prev_seg) if scale_to_source else max(0, int(mask_close_px))

    enc_rgb = subprocess.Popen([
        str(bin_dir / "ffmpeg.exe"), "-y", "-nostdin", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{cur_seg.crop_w}x{cur_seg.crop_h}", "-r", fps_s, "-i", "pipe:0",
        "-c:v", "libx264", "-crf", "8", "-preset", "fast", "-pix_fmt", "yuv420p", str(out_rgb_mp4),
    ], stdin=subprocess.PIPE)
    enc_msk = subprocess.Popen([
        str(bin_dir / "ffmpeg.exe"), "-y", "-nostdin", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{cur_seg.crop_w}x{cur_seg.crop_h}", "-r", fps_s, "-i", "pipe:0",
        "-c:v", "libx264", "-crf", "0", "-preset", "fast", "-pix_fmt", "yuv420p", str(out_mask_mp4),
    ], stdin=subprocess.PIPE)

    ckernel = None
    if mask_close_px > 0:
        ck = max(3, int(mask_close_px) * 2 + 1)
        ckernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ck, ck))

    cx0, cy0, cx1, cy1 = cur_seg.rects[0]
    assert enc_rgb.stdin and enc_msk.stdin
    last_rgb = last_msk = None
    written = 0
    try:
        # 1) Leading context frames stitched from previous refined segment, strictly mask=0
        for ci in range(ctx_n):
            fi = ctx_start + ci
            pli = prev_local_s + ci
            px0, py0, px1, py1 = prev_seg.rects[pli]
            frame_ctx = base_ctx[ci]
            ref_rs = resize_rgb_frame(prev_ref[ci], px1 - px0, py1 - py0, method=resize_method)
            raw_pm = get_smoothed_mask_patch(
                masks_u8, fi, prev_seg.start_frame, prev_seg.end_frame, py0, py1, px0, px1,
                smooth_k=mask_smooth_frames, overrides=mask_overrides,
            )
            if float(raw_pm.max()) > 0.0:
                alpha_p = build_soft_alpha(raw_pm, grow_px=pg, feather_px=pf, rim_clamp_px=4, close_px=pc)
                a3 = alpha_p[:, :, None]
                blended = frame_ctx[py0:py1, px0:px1].astype(np.float32) * (1.0 - a3) + ref_rs.astype(np.float32) * a3
                frame_ctx[py0:py1, px0:px1] = np.clip(np.round(blended), 0, 255).astype(np.uint8)
            crop_rgb = resize_rgb_frame(frame_ctx[cy0:cy1, cx0:cx1], cur_seg.crop_w, cur_seg.crop_h, method=resize_method)
            crop_msk = np.zeros((cur_seg.crop_h, cur_seg.crop_w), dtype=np.uint8)
            enc_rgb.stdin.write(crop_rgb.tobytes())
            enc_msk.stdin.write(crop_msk.tobytes())
            last_rgb, last_msk = crop_rgb, crop_msk
            written += 1

        # 2) Active frames for cur_seg (temporal smooth bounded inside cur_seg so zero bleed into ctx)
        for li, (x0, y0, x1, y1) in enumerate(cur_seg.rects):
            fi = cur_seg.start_frame + li
            m_f = get_smoothed_mask_patch(
                masks_u8, fi, cur_seg.start_frame, cur_seg.end_frame, y0, y1, x0, x1,
                smooth_k=mask_smooth_frames, overrides=mask_overrides,
            )
            if ckernel is not None:
                m_f = cv2.morphologyEx(m_f, cv2.MORPH_CLOSE, ckernel)
            if binarize_mask:
                m_u8 = (m_f >= float(binarize_threshold)).astype(np.uint8) * 255
            else:
                m_u8 = np.clip(np.round(m_f * 255.0), 0, 255).astype(np.uint8)
            crop_rgb = resize_rgb_frame(base_act[li, y0:y1, x0:x1], cur_seg.crop_w, cur_seg.crop_h, method=resize_method)
            crop_msk = cv2.resize(m_u8, (cur_seg.crop_w, cur_seg.crop_h), interpolation=cv2.INTER_NEAREST if binarize_mask else cv2.INTER_AREA)
            enc_rgb.stdin.write(crop_rgb.tobytes())
            enc_msk.stdin.write(crop_msk.tobytes())
            last_rgb, last_msk = crop_rgb, crop_msk
            written += 1

        while written < padded_n and last_rgb is not None and last_msk is not None:
            enc_rgb.stdin.write(last_rgb.tobytes())
            enc_msk.stdin.write(last_msk.tobytes())
            written += 1
    finally:
        enc_rgb.stdin.close()
        enc_msk.stdin.close()
    if enc_rgb.wait() or enc_msk.wait():
        raise RuntimeError("FFmpeg error while extracting causal continuation crops")
    return total_actual


def reverse_segment_video_and_pad(
    src_mp4: Path,
    dst_mp4: Path,
    actual_frames: int,
    padded_frames: int,
    *,
    is_mask: bool = False,
    fps: float = 24.0,
    bin_dir: Path = DEFAULT_BIN_DIR,
) -> None:
    """Trim to `actual_frames`, reverse temporally, and clone-pad the new tail up to `padded_frames`."""
    n = max(1, int(actual_frames))
    pad_n = max(0, int(padded_frames) - n)
    vf = f"trim=end_frame={n},setpts=PTS-STARTPTS,reverse"
    if pad_n > 0:
        vf += f",tpad=stop_mode=clone:stop={pad_n}"
    fps_s = f"{fps:.6f}".rstrip("0").rstrip(".")
    crf = "0" if is_mask else "8"
    dst_mp4.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        str(bin_dir / "ffmpeg.exe"), "-y", "-nostdin", "-v", "error",
        "-i", str(src_mp4), "-vf", vf, "-r", fps_s,
        "-c:v", "libx264", "-crf", crf, "-preset", "fast", "-pix_fmt", "yuv420p",
        str(dst_mp4),
    ], check=True)


def unreverse_segment_video(
    src_mp4: Path,
    dst_mp4: Path,
    actual_frames: int,
    *,
    fps: float = 24.0,
    bin_dir: Path = DEFAULT_BIN_DIR,
) -> None:
    """Trim reversed `tela.exe` output to `actual_frames` and reverse back to forward order."""
    n = max(1, int(actual_frames))
    fps_s = f"{fps:.6f}".rstrip("0").rstrip(".")
    dst_mp4.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        str(bin_dir / "ffmpeg.exe"), "-y", "-nostdin", "-v", "error",
        "-i", str(src_mp4), "-vf", f"trim=end_frame={n},setpts=PTS-STARTPTS,reverse", "-r", fps_s,
        "-c:v", "libx264", "-crf", "8", "-preset", "fast", "-pix_fmt", "yuv420p",
        str(dst_mp4),
    ], check=True)


def build_tela_refine_command(
    *,
    models: Path,
    bin_dir: Path,
    crop_rgb_mp4: Path,
    crop_mask_mp4: Path,
    prompt_file: Path,
    output_mp4: Path,
    crop_w: int,
    crop_h: int,
    frames: int,
    knots: tuple[float, ...],
    grow_px: int,
    feather_px: int,
    denoise: float,
    refs: list[Path],
    seed: int = 202620,
    device: int = 0,
    spark: str = "off",
    diff_diffusion: str = "on",
    diff_diffusion_softness: float = 0.2,
    mask_token_align: bool = True,
    grow_shape: str = "round",
    feather_mode: str = "outward",
    lora_preset: str = "taomate_lms",
    lora_strength: float = -1.0,
    lora_file: Path | None = None,
    lora_mode: str = "branch",
    lora_specs: list[str] | None = None,
    tela_models: Path = DEFAULT_TELA_MODELS,
    audio_path: Path | None = None,
    vae_decode: str = "auto",
    video_vae_decode: Path | None = None,
    video_refs: list[Path] | None = None,
    cfg: float = 1.0,
    prompt_neg: str = "",
    full_frame_no_window: bool = False,
) -> list[str]:
    if lora_preset not in LORA_PRESETS:
        raise ValueError(f"Unknown lora_preset {lora_preset!r}; expected one of {tuple(LORA_PRESETS)}")
    lp = LORA_PRESETS[lora_preset]
    resolved_loras = (
        list(lora_specs)
        if lora_specs is not None
        else resolve_lora_specs(
            lora_preset,
            lora_strength=lora_strength,
            lora_file=lora_file,
            lora_mode=lora_mode,
            models=models,
            tela_models=tela_models,
        )
    )
    if not resolved_loras:
        resolved_loras = ["none"]
    vae_dec_mode = str(vae_decode or "auto").strip().lower()
    if vae_dec_mode not in ("auto", "int8", "fp16"):
        raise ValueError(f"Invalid vae_decode {vae_decode!r}; expected 'auto', 'int8', or 'fp16'")
    enc_path = models / VIDEO_VAE
    def _find_mt_vae() -> Path | None:
        cands = [models / VIDEO_VAE_MT_FP16, models / VIDEO_VAE_MT_ALT]
        if models.resolve() in {DEFAULT_MODELS_DIR.resolve(), DEFAULT_TELA_MODELS.resolve()}:
            cands.append(tela_models / VIDEO_VAE_MT_FP16)
        for cand in cands:
            if cand.is_file():
                return cand
        return None
    if video_vae_decode is not None:
        dec_path = video_vae_decode
        if vae_dec_mode == "auto":
            dec_quant = "int8:bf16" if "int8" in dec_path.name.lower() else "fp16"
        else:
            dec_quant = "fp16" if vae_dec_mode == "fp16" else "int8:bf16"
        if dec_quant == "fp16" and not enc_path.is_file():
            enc_path = video_vae_decode
    elif vae_dec_mode == "int8":
        dec_path = models / VIDEO_VAE_DEC
        dec_quant = "int8:bf16"
    elif vae_dec_mode == "fp16":
        mt_vae = _find_mt_vae()
        dec_path = mt_vae if mt_vae is not None else (models / VIDEO_VAE)
        dec_quant = "fp16"
    else:
        mt_vae = _find_mt_vae()
        if mt_vae is not None:
            dec_path = mt_vae
            dec_quant = "fp16"
        else:
            dec_path = models / VIDEO_VAE_DEC
            dec_quant = "int8:bf16"
    padded_f = h3_padded_frames(frames)
    cmd = [
        str(bin_dir / "tela.exe"), "render",
        "--models", str(models),
        "--checkpoint", str(models / REF2VA_CKPT),
        "--text-encoder", str(models / TEXT_ENC),
        "--video-vae", str(enc_path),
        "--video-vae-decode", str(dec_path),
        "--audio-vae", str(models / AUDIO_VAE),
        "--device", str(device),
        "--quant", "dit=int8",
        "--quant", "text=int8",
        "--quant", f"vae-video-dec={dec_quant}",
    ]
    if refs:
        cmd.extend(["--quant", "vae-video-enc=fp16"])
    for spec in resolved_loras:
        cmd.extend(["--lora", spec])
    mask_spec = f"{crop_mask_mp4}:grow={int(grow_px)}:feather={int(feather_px)}"
    if grow_shape not in ("square", "round"):
        raise ValueError(f"Invalid grow_shape {grow_shape!r}; expected 'square' or 'round'")
    if feather_mode not in ("symmetric", "outward"):
        raise ValueError(f"Invalid feather_mode {feather_mode!r}; expected 'symmetric' or 'outward'")
    if grow_shape != "square":
        mask_spec += f":grow_shape={grow_shape}"
    if feather_mode != "symmetric":
        mask_spec += f":feather_mode={feather_mode}"
    soft = float(diff_diffusion_softness)
    if not math.isfinite(soft) or soft < 0.0 or soft > 1.0:
        raise ValueError(f"diff_diffusion_softness must be in [0, 1], got {diff_diffusion_softness!r}")
    eff_cfg = float(cfg)
    if eff_cfg > 1.0 and not str(prompt_neg or "").strip():
        raise ValueError("tela.exe requires a non-empty --prompt-neg whenever --cfg > 1.0")
    cmd.extend([
        "--canvas", str(crop_rgb_mp4),
        "--mask", mask_spec,
        "--denoise", f"{float(denoise):.4f}".rstrip("0").rstrip("."),
        "--diff-diffusion", str(diff_diffusion),
        "--size", f"{crop_w}x{crop_h}",
        "--frames", str(padded_f),
        "--sampler", "euler",
        "--knots", ",".join(f"{k:g}" for k in knots),
        "--shift", str(lp["shift"]),
        "--cfg", f"{eff_cfg:g}",
        "--spark", spark,
        "--ref-tokens", "full",
        "--seed", str(int(seed)),
        "--prompt", "@" + str(prompt_file),
        "--preview", "off",
        "--metadata", "none",
    ])
    if str(prompt_neg or "").strip():
        cmd.extend(["--prompt-neg", str(prompt_neg).strip()])
    if soft > 0.0:
        cmd.extend(["--diff-diffusion-softness", f"{soft:g}"])
    if not mask_token_align:
        cmd.extend(["--mask-token-align", "off"])
    if full_frame_no_window:
        cmd.extend(["--window-frames", "0"])
    elif padded_f > 124:
        cmd.extend(["--window-frames", "124", "--window-overlap", "22", "--window-rope", "local", "--window-blend", "average"])
    if audio_path is not None:
        cmd.extend(["--audio", str(audio_path)])
    for vref in (video_refs or []):
        cmd.extend(["--ref", str(vref)])
    for ref in refs:
        cmd.extend(["--ref", f"{ref}:max"])
    cmd.extend(["-o", str(output_mp4)])
    return cmd


def stitch_segments_into_video(
    base_mp4: Path,
    masks_u8: np.ndarray,
    segment_outputs: list[tuple[SegmentPlan, Path]],
    output_mp4: Path,
    *,
    grow_px: int = 14,
    feather_px: int = 18,
    stitch_grow_px: int = -1,
    stitch_feather_px: int = -1,
    scale_to_source: bool = True,
    mask_close_px: int = 0,
    mask_smooth_frames: int = 1,
    mask_overrides: dict[int, np.ndarray] | None = None,
    rim_clamp_px: int = 4,
    color_match: bool = True,
    color_smooth_alpha: float = 0.25,
    fade_frames: int = 0,
    resize_method: str = "auto",
    crf: int = 16,
    bin_dir: Path = DEFAULT_BIN_DIR,
) -> dict[str, Any]:
    """Composite refined floating crops seamlessly onto full-res video and copy original AAC.

    `grow_px` and `feather_px` are interpreted in crop canvas pixels and scaled to each segment's
    extracted source box unless `scale_to_source=False`. `stitch_grow_px`/`stitch_feather_px`
    override the stitch-side radii (still scaled from crop space) so generation can use a crisp
    mask while final compositing keeps a soft feathered edge.
    """
    import cv2

    _ensure_temp_dir()
    info = probe_video(base_mp4, bin_dir / "ffprobe.exe")
    w, h, total_f = info["width"], info["height"], info["frames"]
    frame_bytes = w * h * 3
    fps_s = info["r_frame_rate"]

    if output_mp4.exists():
        raise FileExistsError(f"Output already exists: {output_mp4}")
    output_mp4.parent.mkdir(parents=True, exist_ok=True)

    # Map frame index -> (SegmentPlan, local_idx, cap)
    seg_caps: list[tuple[SegmentPlan, Any]] = []
    seg_radii: list[tuple[int, int, int]] = []
    frame_lookup: dict[int, tuple[int, int]] = {}
    base_g = int(stitch_grow_px) if int(stitch_grow_px) >= 0 else int(grow_px)
    base_f = int(stitch_feather_px) if int(stitch_feather_px) >= 0 else int(feather_px)
    for seg_pos, (seg, ref_mp4) in enumerate(segment_outputs):
        cap = subprocess.Popen([
            str(bin_dir / "ffmpeg.exe"), "-nostdin", "-v", "error",
            "-i", str(ref_mp4), "-frames:v", str(seg.frame_count),
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
        ], stdout=subprocess.PIPE)
        seg_caps.append((seg, cap))
        eff_g = scale_px_to_source(base_g, seg) if scale_to_source else max(0, base_g)
        eff_f = scale_px_to_source(base_f, seg) if scale_to_source else max(0, base_f)
        eff_c = scale_px_to_source(int(mask_close_px), seg) if scale_to_source else max(0, int(mask_close_px))
        seg_radii.append((eff_g, eff_f, eff_c))
        for li in range(seg.frame_count):
            frame_lookup[seg.start_frame + li] = (seg_pos, li)

    dec = subprocess.Popen([
        str(bin_dir / "ffmpeg.exe"), "-nostdin", "-v", "error",
        "-i", str(base_mp4), "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ], stdout=subprocess.PIPE)

    shifts: list[float] = []
    scales: list[float] = []
    skipped_empty: list[int] = []
    seg_color_states: dict[int, dict[str, np.ndarray]] = {}
    seg_stitched: list[int] = [0] * len(segment_outputs)
    stitched_frames = 0
    fade_n = max(0, int(fade_frames))
    with tempfile.TemporaryDirectory(prefix="sam3-stitch-", dir=str(DEFAULT_TEMP_DIR)) as tmp_dir:
        tmp_mp4 = Path(tmp_dir) / "stitched.mp4"
        enc_cmd = [
            str(bin_dir / "ffmpeg.exe"), "-y", "-nostdin", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", fps_s, "-i", "pipe:0",
        ]
        if info["has_audio"]:
            enc_cmd.extend(["-i", str(base_mp4), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "copy"])
        else:
            enc_cmd.extend(["-map", "0:v:0"])
        enc_cmd.extend([
            "-c:v", "libx264", "-crf", str(int(crf)), "-preset", "fast",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(tmp_mp4),
        ])
        enc = subprocess.Popen(enc_cmd, stdin=subprocess.PIPE)
        assert dec.stdout and enc.stdin
        try:
            for fi in range(total_f):
                buf = dec.stdout.read(frame_bytes)
                if len(buf) != frame_bytes:
                    break
                frame = np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 3).copy()
                hit = frame_lookup.get(fi)
                if hit is not None:
                    seg_pos, li = hit
                    seg, cap = seg_caps[seg_pos]
                    eff_g, eff_f, eff_c = seg_radii[seg_pos]
                    c_bytes = seg.crop_w * seg.crop_h * 3
                    assert cap.stdout is not None
                    cbuf = cap.stdout.read(c_bytes)
                    if len(cbuf) == c_bytes:
                        x0, y0, x1, y1 = seg.rects[li]
                        bw, bh = x1 - x0, y1 - y0
                        ref_crop = np.frombuffer(cbuf, dtype=np.uint8).reshape(seg.crop_h, seg.crop_w, 3)
                        ref_rs = resize_rgb_frame(ref_crop, bw, bh, method=resize_method)
                        raw_m = get_smoothed_mask_patch(
                            masks_u8, fi, seg.start_frame, seg.end_frame, y0, y1, x0, x1,
                            smooth_k=mask_smooth_frames, overrides=mask_overrides,
                        )
                        if float(raw_m.max()) > 0.0:
                            alpha = build_soft_alpha(
                                raw_m, grow_px=eff_g, feather_px=eff_f,
                                rim_clamp_px=rim_clamp_px, close_px=eff_c,
                            )
                            if fade_n > 0 and seg.frame_count > 1:
                                fade_in = min(1.0, float(li + 1) / float(fade_n))
                                fade_out = min(1.0, float(seg.frame_count - li) / float(fade_n))
                                alpha *= min(fade_in, fade_out)
                            orig_patch = frame[y0:y1, x0:x1]
                            if color_match:
                                ema_state = seg_color_states.setdefault(seg_pos, {})
                                ref_f, stats = match_border_color(
                                    ref_rs, orig_patch, alpha,
                                    ema_state=ema_state, ema_alpha=color_smooth_alpha,
                                )
                                shifts.append(stats["mean_shift"])
                                scales.append(stats["scale"])
                            else:
                                ref_f = ref_rs.astype(np.float32)
                            a3 = alpha[:, :, None]
                            blended = orig_patch.astype(np.float32) * (1.0 - a3) + ref_f * a3
                            frame[y0:y1, x0:x1] = np.clip(np.round(blended), 0, 255).astype(np.uint8)
                            stitched_frames += 1
                            seg_stitched[seg_pos] += 1
                        else:
                            skipped_empty.append(fi)
                enc.stdin.write(frame.tobytes())
        finally:
            dec.stdout.close()
            enc.stdin.close()
            for _, cap in seg_caps:
                if cap.stdout:
                    cap.stdout.close()
                cap.wait()
        if dec.wait() or enc.wait():
            raise RuntimeError("FFmpeg error during stitch-back")
        shutil.copyfile(str(tmp_mp4), str(output_mp4))

    return {
        "output": str(output_mp4),
        "out_bytes": output_mp4.stat().st_size,
        "frames_total": total_f,
        "frames_stitched": stitched_frames,
        "skipped_empty_in_seg": skipped_empty,
        "mean_color_shift": round(float(np.mean(shifts)), 3) if shifts else 0.0,
        "mean_color_scale": round(float(np.mean(scales)), 4) if scales else 1.0,
        "color_smooth_alpha": float(color_smooth_alpha),
        "fade_frames": fade_n,
        "segments_stitch": [
            {
                "index": seg.index,
                "effective_grow_px": seg_radii[i][0],
                "effective_feather_px": seg_radii[i][1],
                "effective_close_px": seg_radii[i][2],
                "frames_stitched": seg_stitched[i],
            }
            for i, (seg, _) in enumerate(segment_outputs)
        ],
    }


def make_before_after_sheet(
    base_mp4: Path,
    out_mp4: Path,
    plans: list[SegmentPlan],
    out_jpg: Path,
    *,
    bin_dir: Path = DEFAULT_BIN_DIR,
    samples: int = 6,
) -> None:
    """Create zoomed side-by-side before/after crop sheet across active tracked frames."""
    import cv2

    if not plans:
        return
    all_pairs = [(seg.start_frame + i, r) for seg in plans for i, r in enumerate(seg.rects)]
    picks = sorted({int(round(i * (len(all_pairs) - 1) / max(1, samples - 1))) for i in range(min(samples, len(all_pairs)))})
    chosen = [all_pairs[p] for p in picks]
    idxs = [f for f, _ in chosen]
    info = probe_video(base_mp4, bin_dir / "ffprobe.exe")
    sel = "+".join(f"eq(n,{i})" for i in idxs)

    def _read(path: Path) -> np.ndarray:
        raw = subprocess.check_output([
            str(bin_dir / "ffmpeg.exe"), "-nostdin", "-v", "error",
            "-i", str(path), "-vf", f"select='{sel}'", "-fps_mode", "passthrough",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
        ])
        return np.frombuffer(raw, dtype=np.uint8).reshape(len(idxs), info["height"], info["width"], 3)

    b_arr, o_arr = _read(base_mp4), _read(out_mp4)
    cw, ch = 320, 320
    canvas = np.zeros((ch * 2, cw * len(chosen), 3), dtype=np.uint8)
    for col, (fi, (x0, y0, x1, y1)) in enumerate(chosen):
        for row, (label, arr) in enumerate((("BEFORE", b_arr), ("AFTER", o_arr))):
            patch = cv2.resize(arr[col, y0:y1, x0:x1], (cw, ch), interpolation=cv2.INTER_LANCZOS4)
            cv2.rectangle(patch, (0, 0), (140, 22), (0, 0, 0), -1)
            cv2.putText(patch, f"{label} f{fi}", (5, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 0), 1, cv2.LINE_AA)
            canvas[row * ch : (row + 1) * ch, col * cw : (col + 1) * cw] = patch
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_jpg), cv2.cvtColor(canvas, cv2.COLOR_RGB2BGR), [int(cv2.IMWRITE_JPEG_QUALITY), 92])


def load_and_union_masks(paths: list[Path]) -> tuple[np.ndarray, int, int, float]:
    """Load one or more SAM3 `.npz` mask archives and merge them via pixelwise OR."""
    if not paths:
        raise ValueError("Provide at least one mask archive")
    merged: np.ndarray | None = None
    w = h = 0
    fps = 24.0
    for idx, p in enumerate(paths):
        data = np.load(str(p))
        arr = data["masks"]
        pw, ph, pfps = int(data["width"]), int(data["height"]), float(data["fps"])
        if idx == 0:
            merged = arr.copy()
            w, h, fps = pw, ph, pfps
        else:
            if (pw, ph) != (w, h) or arr.shape != merged.shape:
                raise ValueError(
                    f"Mask shape mismatch for {p}: expected {merged.shape} ({w}x{h}), got {arr.shape} ({pw}x{ph})"
                )
            merged = np.maximum(merged, arr)
    assert merged is not None
    return merged, w, h, fps


def check_downscale_warnings(plans: list[SegmentPlan]) -> list[str]:
    """Warn when a target crop canvas is smaller than the extracted source box."""
    warns: list[str] = []
    for seg in plans:
        if seg.crop_w < seg.src_box_w or seg.crop_h < seg.src_box_h:
            warns.append(
                f"seg {seg.index} (f{seg.start_frame}..f{seg.end_frame}): DOWNSCALE "
                f"{seg.src_box_w}x{seg.src_box_h} -> {seg.crop_w}x{seg.crop_h} "
                "(may soften fine rivets/edges; raise --crop-size >= src_box when refining large objects)."
            )
    return warns


def check_segment_warnings(
    plans: list[SegmentPlan],
    masks_u8: np.ndarray | None = None,
    *,
    mask_overrides: dict[int, np.ndarray] | None = None,
    filled_frames: list[int] | None = None,
    diff_diffusion: str = "auto",
    rim_margin_px: int = 12,
    total_frames: int | None = None,
    mode: str = "",
    grow_px: int = -1,
    stitch_grow_px: int = -1,
    stitch_feather_px: int = -1,
) -> list[str]:
    """Emit actionable pre-flight warnings for downscale, gap repairs, edge clipping, halo risk, and windowing."""
    warns = check_downscale_warnings(plans)
    eff_sg = stitch_grow_px if stitch_grow_px >= 0 else grow_px
    if (
        mode == "replace"
        and diff_diffusion == "off"
        and grow_px >= 20
        and (eff_sg >= 10 or stitch_feather_px >= 12)
    ):
        warns.append(
            f"WIDE_MASK_HALO_RISK: grow_px={grow_px} (+ 16x16x4 latent & 2x2 DiT patch max-pool) with "
            f"stitch_grow={eff_sg}/stitch_feather={stitch_feather_px} and diff_diffusion=off can paint and paste "
            "a warm yellow halo over sunlit edges behind the object (seen on base_25 f210/f214 & pdd8 f109/f137). "
            "Use tighter grow_px=6..8 and stitch_grow_px=0..2, stitch_feather_px=5..6 on accurate masks with shadow."
        )
    if filled_frames:
        sample = ",".join(f"f{i}" for i in filled_frames[:12])
        more = f" (+{len(filled_frames) - 12} more)" if len(filled_frames) > 12 else ""
        warns.append(f"FILLED_GAPS: auto-repaired {len(filled_frames)} empty mask frame(s) inside segments [{sample}{more}].")

    if plans and total_frames is not None and total_frames > 0:
        gaps: list[str] = []
        if plans[0].start_frame > 0:
            gaps.append(f"f0..f{plans[0].start_frame - 1}")
        for i in range(len(plans) - 1):
            g0, g1 = plans[i].end_frame + 1, plans[i + 1].start_frame - 1
            if g0 <= g1:
                gaps.append(f"f{g0}..f{g1}")
        if plans[-1].end_frame < total_frames - 1:
            gaps.append(f"f{plans[-1].end_frame + 1}..f{total_frames - 1}")
        if gaps:
            warns.append("UNTRACKED_GAPS: original video left untouched on " + ", ".join(gaps) + ".")

    for seg in plans:
        if diff_diffusion == "off" and seg.frame_count > 124:
            warns.append(
                f"seg {seg.index} (f{seg.start_frame}..f{seg.end_frame}): WINDOWED_NO_DD ({seg.frame_count}f > 124 with "
                "--diff-diffusion off; Window 1+ seams may erase/drift objects — split into shorter segments)."
            )
        if masks_u8 is not None:
            clip_hits = 0
            max_ol = max_or = max_ot = max_ob = 0
            edge_hits = 0
            for li, (x0, y0, x1, y1) in enumerate(seg.rects):
                fi = seg.start_frame + li
                full_m = _read_mask_frame(masks_u8, fi, mask_overrides)
                fys, fxs = np.where(full_m >= 128)
                if fxs.size > 0:
                    ol = max(0, x0 - int(fxs.min()))
                    or_ = max(0, int(fxs.max()) + 1 - x1)
                    ot = max(0, y0 - int(fys.min()))
                    ob = max(0, int(fys.max()) + 1 - y1)
                    if ol or or_ or ot or ob:
                        clip_hits += 1
                        max_ol = max(max_ol, ol)
                        max_or = max(max_or, or_)
                        max_ot = max(max_ot, ot)
                        max_ob = max(max_ob, ob)
                if rim_margin_px > 0:
                    m = full_m[y0:y1, x0:x1]
                    ys, xs = np.where(m >= 128)
                    if xs.size == 0:
                        continue
                    bw, bh = x1 - x0, y1 - y0
                    mx = max(1, int(round(rim_margin_px * bw / max(1, seg.crop_w))))
                    my = max(1, int(round(rim_margin_px * bh / max(1, seg.crop_h))))
                    if int(xs.min()) < mx or int(ys.min()) < my or int(xs.max()) >= bw - mx or int(ys.max()) >= bh - my:
                        edge_hits += 1
            if clip_hits > 0:
                warns.append(
                    f"seg {seg.index} (f{seg.start_frame}..f{seg.end_frame}): MASK_CLIPPED_BY_BOX "
                    f"({clip_hits}/{seg.frame_count} frames extend outside src_box {seg.src_box_w}x{seg.src_box_h}; "
                    f"max_over L={max_ol}px R={max_or}px T={max_ot}px B={max_ob}px — match --crop-size aspect ratio "
                    "to the source/mask, e.g. 1344x576 for 2688x1152)."
                )
            if edge_hits > 0:
                warns.append(
                    f"seg {seg.index} (f{seg.start_frame}..f{seg.end_frame}): EDGE_CLIP ({edge_hits}/{seg.frame_count} "
                    "frames have mask near crop border / rim_clamp; raise --pad-factor or --crop-size)."
                )
    return warns


def _format_sam3_preflight(
    *,
    mode: str,
    input_mp4: Path,
    output_mp4: Path,
    crop_w: int,
    crop_h: int,
    pad_factor: float,
    knots: tuple[float, ...],
    grow_px: int,
    feather_px: int,
    stitch_grow_px: int,
    stitch_feather_px: int,
    mask_close_px: int,
    mask_smooth_frames: int,
    color_smooth_alpha: float,
    fade_frames: int,
    diff_diffusion: str,
    diff_diffusion_softness: float = 0.2,
    grow_shape: str = "round",
    feather_mode: str = "outward",
    mask_token_align: str = "on",
    crop_planner: str = "ema",
    mask_cleanup_shrink: int = 0,
    mask_cleanup_min_frames: int = 1,
    mask_cleanup_method: str = "shrink_grow",
    mask_cleanup_min_area: int = 500,
    causal_overlap_frames: int = 9,
    crop_upscale_mp: float = 0.0,
    crop_resize_method: str = "auto",
    reverse_shot: bool = False,
    lora_preset: str = "taomate_lms",
    lora_strength: float = -1.0,
    lora_file: Path | None = None,
    lora_specs_display: list[str] | None = None,
    denoise: float,
    spark: str,
    min_segment_frames: int,
    refs: list[Path],
    plans: list[SegmentPlan],
    warnings: list[str],
    replace_mode: str = "standard",
    full_frame: bool = False,
    work_size: str = "",
    upscale_composite: str = "off",
    reverse_shot_auto: bool = False,
    detail_contrast: float = 0.0,
    cfg: float = 1.0,
) -> str:
    sg = stitch_grow_px if stitch_grow_px >= 0 else grow_px
    sf = stitch_feather_px if stitch_feather_px >= 0 else feather_px
    lp_label = LORA_PRESETS.get(lora_preset, {}).get("label", lora_preset)
    if lora_specs_display:
        def _short_lora_spec(spec: str) -> str:
            if spec == "none":
                return "none"
            parts = spec.rsplit(":", 2)
            if len(parts) == 3 and parts[2] in ("branch", "fold"):
                return f"{Path(parts[0]).name}:{parts[1]}:{parts[2]}"
            parts2 = spec.rsplit(":", 1)
            if len(parts2) == 2 and parts2[1] not in ("", "\\", "/"):
                return f"{Path(parts2[0]).name}:{parts2[1]}"
            return Path(spec).name

        lora_desc = ", ".join(_short_lora_spec(s) for s in lora_specs_display)
    elif lora_file is not None:
        lora_desc = f"{lora_file.name} (w={'auto(1.0)' if lora_strength < 0 else f'{lora_strength:g}'})"
    else:
        w_tag = "preset" if lora_strength < 0 else f"w={lora_strength:g}"
        lora_desc = f"{lp_label} [{w_tag}]"
    lines = [
        f"========== PRE-FLIGHT ENHANCERS (SAM3 {mode}) ==========",
        f"  Input: {input_mp4.name} -> {output_mp4.name}",
        f"  Crop: {crop_w}x{crop_h} | pad={pad_factor:g} | planner={crop_planner} | up_mp={crop_upscale_mp:g} | resize={crop_resize_method} | causal_ovl={causal_overlap_frames}f | reverse={str(reverse_shot).lower()} | "
        f"gen_mask(grow={grow_px}px {grow_shape}, feather={feather_px}px {feather_mode}) | "
        f"stitch_mask(grow={sg}px, feather={sf}px, crop-scaled) | min_seg={min_segment_frames}f",
        f"  Mask repair: close={mask_close_px}px | smooth={mask_smooth_frames}f | cleanup=({mask_cleanup_method}, s={mask_cleanup_shrink}, a={mask_cleanup_min_area}, mf={mask_cleanup_min_frames}) | color_ema={color_smooth_alpha:g} | fade={fade_frames}f",
        f"  LoRA preset [{lora_preset}]: {lora_desc} | dd={diff_diffusion}(soft={diff_diffusion_softness:g}) | tok32={mask_token_align} | Spark: {spark} | CodecOPSD: full",
        f"  Replace: mode={replace_mode} | full_frame={str(full_frame).lower()} | work_size={work_size or 'native'} | up_comp={upscale_composite} | rev_auto={str(reverse_shot_auto).lower()} | cfg={cfg:g} | detail_contrast={detail_contrast:g}",
        f"  Knots: {','.join(f'{k:g}' for k in knots)} | denoise={denoise:g} | refs={len(refs)} (:max)",
        f"  Active segments ({len(plans)}): "
        + ", ".join(
            f"s{p.index}[f{p.start_frame}..f{p.end_frame}, {p.src_box_w}x{p.src_box_h}->{p.crop_w}x{p.crop_h}, "
            f"st_f={scale_px_to_source(sf, p)}px]"
            for p in plans
        ),
    ]
    for w in warnings:
        lines.append(f"  [!] {w}")
    lines.append("=======================================================")
    return "\n".join(lines)


def _parse_knots(raw: str) -> tuple[float, ...]:
    vals = tuple(float(x.strip()) for x in raw.split(",") if x.strip())
    if len(vals) < 2 or any(not math.isfinite(v) or v < 0.0 or v > 1.0 for v in vals):
        raise ValueError(f"Invalid knots CSV: {raw!r}")
    if any(vals[i] <= vals[i + 1] for i in range(len(vals) - 1)):
        raise ValueError(f"Knots must strictly decrease: {vals}")
    return vals


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_track = sub.add_parser("track", help="Run SAM3 text-prompted video tracking only.")
    p_track.add_argument("--input", type=Path, required=True)
    p_track.add_argument("--text", required=True, help="Open-vocab SAM3 prompt, e.g. 'woman face' or 'robot head'.")
    p_track.add_argument("--out-masks", type=Path, required=True)
    p_track.add_argument("--preview", type=Path, default=None)
    p_track.add_argument("--checkpoint", type=Path, default=None)
    p_track.add_argument("--score-threshold", type=float, default=0.30)
    p_track.add_argument("--anchor-frame", type=int, default=0)
    p_track.add_argument("--max-frames", type=int, default=-1)
    p_track.add_argument("--bin", type=Path, default=DEFAULT_BIN_DIR)

    p_fmask = sub.add_parser("frame-mask", help="Build solid .npz mask archive from Python-slice frame ranges.")
    p_fmask.add_argument("--width", type=int, required=True)
    p_fmask.add_argument("--height", type=int, required=True)
    p_fmask.add_argument("--frames", type=int, required=True)
    p_fmask.add_argument("--ranges", required=True, help="Slice ranges, e.g. '0:24, 40, 100:end'.")
    p_fmask.add_argument("--fps", type=float, default=24.0)
    p_fmask.add_argument("--out-masks", type=Path, required=True)

    p_tok = sub.add_parser("token-preview", help="Render 32x32 DiT token-grid mask overlay MP4/JPG over source video.")
    p_tok.add_argument("--input", type=Path, required=True)
    p_tok.add_argument("--masks", type=Path, required=True)
    p_tok.add_argument("--crop-size", default="512x512")
    p_tok.add_argument("--grow-px", type=int, default=6)
    p_tok.add_argument("--feather-px", type=int, default=6)
    p_tok.add_argument("--grow-shape", choices=("square", "round"), default="round")
    p_tok.add_argument("--feather-mode", choices=("symmetric", "outward"), default="outward")
    p_tok.add_argument("--stitch-grow-px", type=int, default=0)
    p_tok.add_argument("--stitch-feather-px", type=int, default=5)
    p_tok.add_argument("--mask-close-px", type=int, default=0)
    p_tok.add_argument("--mask-smooth-frames", type=int, default=3)
    p_tok.add_argument("--crop-planner", choices=("ema", "lp_tracked", "combined"), default="ema")
    p_tok.add_argument("--pad-factor", type=float, default=2.0)
    p_tok.add_argument("--min-segment-frames", type=int, default=3)
    p_tok.add_argument("--max-gap", type=int, default=12)
    p_tok.add_argument("--out-mp4", type=Path, required=True)
    p_tok.add_argument("--out-jpg", type=Path, required=True)
    p_tok.add_argument("--bin", type=Path, default=DEFAULT_BIN_DIR)

    p_unc = sub.add_parser("uncrop", help="Paste an externally refined crop MP4 back onto source video using masks .npz.")
    p_unc.add_argument("--input", type=Path, required=True)
    p_unc.add_argument("--crop-video", type=Path, required=True)
    p_unc.add_argument("--masks", type=Path, required=True)
    p_unc.add_argument("--output", type=Path, required=True)
    p_unc.add_argument("--crop-planner", choices=("ema", "lp_tracked", "combined"), default="ema")
    p_unc.add_argument("--pad-factor", type=float, default=2.0)
    p_unc.add_argument("--grow-px", type=int, default=6)
    p_unc.add_argument("--feather-px", type=int, default=6)
    p_unc.add_argument("--grow-shape", choices=("square", "round"), default="round")
    p_unc.add_argument("--feather-mode", choices=("symmetric", "outward"), default="outward")
    p_unc.add_argument("--stitch-grow-px", type=int, default=0)
    p_unc.add_argument("--stitch-feather-px", type=int, default=5)
    p_unc.add_argument("--mask-close-px", type=int, default=0)
    p_unc.add_argument("--mask-smooth-frames", type=int, default=3)
    p_unc.add_argument("--color-smooth-alpha", type=float, default=0.25)
    p_unc.add_argument("--fade-frames", type=int, default=0)
    p_unc.add_argument("--resize-method", choices=("auto", "lanczos", "bicubic"), default="auto")
    p_unc.add_argument("--no-color-match", action="store_true")
    p_unc.add_argument("--min-segment-frames", type=int, default=3)
    p_unc.add_argument("--max-gap", type=int, default=12)
    p_unc.add_argument("--bin", type=Path, default=DEFAULT_BIN_DIR)

    p_run = sub.add_parser("run", help="End-to-end track -> crop -> refine -> stitch.")
    p_run.add_argument("--input", type=Path, required=True)
    p_run.add_argument("--masks", type=Path, default=None, help="Existing .npz masks (skips SAM3 GPU pass).")
    p_run.add_argument("--union-masks", type=Path, action="append", default=[],
                       help="Merge multiple existing .npz masks (OR) into one unified floating-mask object.")
    p_run.add_argument("--text", default="", help="SAM3 prompt when --masks is omitted.")
    p_run.add_argument("--mode", choices=tuple(MODE_PRESETS), default="refine_face")
    p_run.add_argument("--prompt-file", type=Path, required=True)
    p_run.add_argument("--ref", type=Path, action="append", default=[])
    p_run.add_argument("--output", type=Path, required=True)
    p_run.add_argument("--work-dir", type=Path, default=None)
    p_run.add_argument("--crop-size", default="", help="Override WxH (multiples of 32).")
    p_run.add_argument("--pad-factor", type=float, default=0.0)
    p_run.add_argument("--knots", default="")
    p_run.add_argument("--grow-px", type=int, default=-1, help="Mask grow radius in crop px (scaled to source on stitch).")
    p_run.add_argument("--feather-px", type=int, default=-1, help="Mask feather radius in crop px (0 keeps hard mask for tela.exe).")
    p_run.add_argument("--stitch-grow-px", type=int, default=-1, help="Override stitch grow radius in crop px (-1 = match --grow-px).")
    p_run.add_argument("--stitch-feather-px", type=int, default=-1, help="Override stitch feather radius in crop px (-1 = match --feather-px).")
    p_run.add_argument("--mask-close-px", type=int, default=-1, help="Morphological close radius in crop px (-1 = mode preset).")
    p_run.add_argument("--mask-smooth-frames", type=int, default=3, help="Temporal mask smoothing window in frames (1 disables).")
    p_run.add_argument("--color-smooth-alpha", type=float, default=0.25, help="EMA alpha for border color match smoothing (1.0 = per-frame).")
    p_run.add_argument("--fade-frames", type=int, default=0, help="Linear alpha fade-in/fade-out frames at segment edges (0 disables).")
    p_run.add_argument("--denoise", type=float, default=0.0)
    p_run.add_argument("--min-segment-frames", type=int, default=3,
                       help="Drop isolated tracking blips shorter than N frames (default: 3).")
    p_run.add_argument("--max-gap", type=int, default=12,
                       help="Linearly interpolate mask gaps up to N frames (default: 12).")
    p_run.add_argument("--crop-planner", choices=("ema", "lp_tracked", "combined"), default="ema",
                       help="Crop trajectory planner: ema, lp_tracked (MaskVidExperiments HiGHS LP), or combined (static segment box).")
    p_run.add_argument("--crop-upscale-mp", type=float, default=0.0,
                       help="Optional target crop floor in megapixels (0 disables; positive never downscales).")
    p_run.add_argument("--crop-resize-method", choices=("auto", "lanczos", "bicubic"), default="auto",
                       help="Resize filter: auto (lanczos shrink, bicubic upscale), lanczos, or bicubic.")
    p_run.add_argument("--causal-overlap-frames", type=int, default=9,
                       help="Prepend N context frames ({9,5,1,0}) with mask=0 from previous adjacent segment (default: 9).")
    p_run.add_argument("--lp-movement-cost", type=float, default=1.0,
                       help="L1 pan movement penalty per px-frame for --crop-planner lp_tracked.")
    p_run.add_argument("--lp-min-padding", type=float, default=0.7,
                       help="Hard sustained padding floor fraction [0..1] for --crop-planner lp_tracked.")
    p_run.add_argument("--lp-end-tightening", type=float, default=0.0,
                       help="Phantom end-frame rent weight [0..1] for --crop-planner lp_tracked.")
    p_run.add_argument("--reverse-shot", action="store_true",
                       help="Run tela.exe on temporally reversed segment frames (re-padded at new tail) and reverse back.")
    p_run.add_argument("--reverse-shot-auto", action="store_true",
                       help="Auto-reverse any segment whose first frame is heavily occluded/tiny vs exit frame (<30%% area).")
    p_run.add_argument("--replace-mode", choices=REPLACE_MODES, default="standard",
                       help="standard, grey_mannequin (OpenJutsu actors: 0.45/0.45/7.5), or flat_grey (vehicles/chrome: 0.52/0.12/12.0).")
    p_run.add_argument("--grey-base", type=float, default=-1.0, help="Override base_gray for grey_mannequin/flat_grey (-1 = mode default).")
    p_run.add_argument("--grey-luma-scale", type=float, default=-1.0, help="Override luma_scale for grey_mannequin/flat_grey (-1 = mode default).")
    p_run.add_argument("--grey-blur-sigma", type=float, default=-1.0, help="Override blur_sigma for grey_mannequin/flat_grey (-1 = mode default).")
    p_run.add_argument("--full-frame", action="store_true",
                       help="Run a single full-frame canvas pass (--window-frames 0, RAW output restoring empty-mask frames from source).")
    p_run.add_argument("--work-size", default="",
                       help="Optional WxH working resolution for --full-frame (e.g. 1344x576 for 2688x1152 sources; auto-pads to H3 5+17k grid).")
    p_run.add_argument("--upscale-composite", choices=UPSCALE_COMPOSITE_MODES, default="off",
                       help="After --full-frame, upscale (RelayVSR/SeedVR2/Lanczos) and soft-composite back onto native input background.")
    p_run.add_argument("--detail-contrast", type=float, default=0.0,
                       help="Optional OpenJutsu ImageDetailContrast post-filter (e.g. -0.2 for soft 1980s VHS match; 0 disables).")
    p_run.add_argument("--detail-contrast-sigma", type=float, default=6.0,
                       help="Gaussian blur sigma for --detail-contrast (default: 6.0).")
    p_run.add_argument("--cfg", type=float, default=1.0,
                       help="CFG scale (default: 1.0; >1.0 requires non-empty --prompt-neg).")
    p_run.add_argument("--audio-mode", choices=("auto", "input", "silence"), default="auto",
                       help="Audio conditioning during DiT sampling: auto (default: feed time-aligned audio from --input MP4, fallback to silence), input, or silence.")
    p_run.add_argument("--prompt-neg", default="",
                       help="Negative prompt (required when --cfg > 1.0).")
    p_run.add_argument("--seed", type=int, default=202620)
    p_run.add_argument("--device", type=int, default=0)
    p_run.add_argument("--spark", choices=("off", "on"), default="off")
    p_run.add_argument("--lora-preset", choices=tuple(LORA_PRESETS), default="taomate_lms",
                       help="LoRA bundle for Ref2VA edit/refine (default: taomate_lms; escalate to base_25 or ref2v_turbo_v4 -> ref2v_turbo8 on issues).")
    p_run.add_argument("--lora-strength", type=float, default=-1.0,
                       help="-1 = preset default weights, 0 = disable LoRA, >0 = override strength (or scale multi-branch presets).")
    p_run.add_argument("--lora-file", type=Path, default=None,
                       help="Optional custom .safetensors LoRA path overriding preset LoRAs while keeping shift/knots.")
    p_run.add_argument("--lora-mode", choices=("branch", "fold"), default="branch",
                       help="Attachment mode for --lora-file (default: branch).")
    p_run.add_argument("--lora-spec", action="append", default=None,
                       help="Pre-expanded tela.exe --lora spec (repeatable; used by Tela Flow for companion overlays).")
    p_run.add_argument("--diff-diffusion", choices=("auto", "on", "off"), default=None,
                       help="Default comes from mode preset ('on'). Use 'off' for legacy hard-mask behavior.")
    p_run.add_argument("--diff-diffusion-softness", type=float, default=-1.0,
                       help="Soft DD ramp width in [0..1] (-1 = mode preset 0.2; 0 = hard binary DD).")
    p_run.add_argument("--mask-token-align", choices=("on", "off"), default="on",
                       help="Align mixed 2x2 DiT patch inputs to patch max (ComfyUI PR #15375 x_blend_weight).")
    p_run.add_argument("--grow-shape", choices=("square", "round"), default=None,
                       help="Mask dilation shape passed to tela.exe (default: mode preset 'round').")
    p_run.add_argument("--feather-mode", choices=("symmetric", "outward"), default=None,
                       help="Outward feathering keeps object core strictly at 1.0 (default: mode preset 'outward').")
    p_run.add_argument("--mask-cleanup-method", choices=("shrink_grow", "components"), default="shrink_grow",
                       help="3D mask cleanup method: shrink_grow (opening by reconstruction) or components (area+duration filter).")
    p_run.add_argument("--mask-cleanup-min-area", type=int, default=500,
                       help="Minimum peak single-frame area in px for --mask-cleanup-method components.")
    p_run.add_argument("--mask-cleanup-shrink", type=int, default=0,
                       help="3D opening-by-reconstruction speck removal shrink radius in px (0 disables).")
    p_run.add_argument("--mask-cleanup-min-frames", type=int, default=1,
                       help="Minimum component persistence in frames during mask cleanup.")
    p_run.add_argument("--mask-cleanup-edge-grow", type=int, default=0,
                       help="Extra px dilation after mask cleanup to keep soft SAM3 edges.")
    p_run.add_argument("--score-threshold", type=float, default=0.30)
    p_run.add_argument("--anchor-frame", type=int, default=0)
    p_run.add_argument("--no-color-match", action="store_true")
    p_run.add_argument("--vae-decode", choices=("auto", "int8", "fp16"), default="auto",
                       help="Video VAE decoder precision (default: auto keeps int8:bf16 unless --video-vae is FP16).")
    p_run.add_argument("--video-vae", type=Path, default=None,
                       help="Optional custom video VAE checkpoint (FP16 overrides encode+decode, INT8 overrides decode).")
    p_run.add_argument("--stitch-crf", type=int, default=16,
                       help="Final stitched H.264 CRF (use 10..12 for HQ master).")
    p_run.add_argument("--allow-box-clip", action="store_true",
                       help="Allow running even when MASK_CLIPPED_BY_BOX detects mask pixels outside src_box.")
    p_run.add_argument("--preview-only", action="store_true",
                       help="Render working mask overlay JPG/MP4 over source video and exit without running tela.exe.")
    p_run.add_argument("--preview-mp4", type=Path, default=None,
                       help="Custom path for working mask overlay MP4 (default: <output_stem>_mask_preview.mp4).")
    p_run.add_argument("--preview-jpg", type=Path, default=None,
                       help="Custom path for working mask overlay JPG sheet (default: <output_stem>_mask_preview.jpg).")
    p_run.add_argument("--models", type=Path, default=DEFAULT_MODELS_DIR)
    p_run.add_argument("--bin", type=Path, default=DEFAULT_BIN_DIR)
    p_run.add_argument("--dry-run", action="store_true")

    args = ap.parse_args(argv)
    _ensure_temp_dir()

    if args.cmd == "track":
        summary = run_sam3_track(
            args.input, args.text, args.out_masks,
            checkpoint_path=args.checkpoint,
            score_threshold=args.score_threshold,
            anchor_frame=args.anchor_frame,
            max_frames=args.max_frames,
            bin_dir=args.bin,
        )
        if args.preview is not None:
            data = np.load(str(args.out_masks))
            m = data["masks"]
            boxes = [mask_bbox(m[i] / 255.0) for i in range(m.shape[0])]
            plans = plan_floating_segments(boxes, int(data["width"]), int(data["height"]))
            save_track_preview(args.input, m, plans, args.preview, bin_dir=args.bin)
            summary["preview"] = str(args.preview)
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "frame-mask":
        res = build_frame_range_masks_npz(
            args.width, args.height, args.frames, args.ranges, args.out_masks, fps=float(args.fps),
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "token-preview":
        data = np.load(str(args.masks))
        masks_u8 = data["masks"]
        mw, mh = int(data["width"]), int(data["height"])
        tcw, tch = (int(x) for x in str(args.crop_size).lower().replace("×", "x").split("x"))
        boxes = [mask_bbox(masks_u8[i].astype(np.float32) / 255.0) for i in range(masks_u8.shape[0])]
        plans = plan_floating_segments(
            boxes, mw, mh, crop_w=tcw, crop_h=tch, pad_factor=float(args.pad_factor),
            max_gap=int(args.max_gap), min_segment_frames=int(args.min_segment_frames),
            planner=args.crop_planner,
        )
        ov, fl = fill_segment_mask_gaps(masks_u8, plans)
        rep = render_working_mask_preview(
            args.input, masks_u8, plans,
            out_jpg=args.out_jpg, out_mp4=args.out_mp4,
            mask_overrides=ov, filled_frames=fl,
            mask_smooth_frames=int(args.mask_smooth_frames), mask_close_px=int(args.mask_close_px),
            gen_grow_px=int(args.grow_px), gen_feather_px=int(args.feather_px),
            gen_grow_shape=args.grow_shape, gen_feather_mode=args.feather_mode,
            stitch_grow_px=int(args.stitch_grow_px), stitch_feather_px=int(args.stitch_feather_px),
            scale_to_source=True, bin_dir=args.bin,
        )
        print(json.dumps({"mask_preview": rep, "segments": [asdict(p) for p in plans]}, indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "uncrop":
        data = np.load(str(args.masks))
        masks_u8 = data["masks"]
        mw, mh = int(data["width"]), int(data["height"])
        cinfo = probe_video(args.crop_video, args.bin / "ffprobe.exe")
        boxes = [mask_bbox(masks_u8[i].astype(np.float32) / 255.0) for i in range(masks_u8.shape[0])]
        plans = plan_floating_segments(
            boxes, mw, mh, crop_w=_snap_up(cinfo["width"], 32), crop_h=_snap_up(cinfo["height"], 32),
            pad_factor=float(args.pad_factor), max_gap=int(args.max_gap),
            min_segment_frames=int(args.min_segment_frames), planner=args.crop_planner,
        )
        if not plans:
            raise RuntimeError("No active segments found in masks archive for uncrop")
        seg = plans[0]
        # Allow actual crop video frame count to drive uncrop when dimensions match
        seg_use = SegmentPlan(
            index=seg.index, start_frame=seg.start_frame, end_frame=seg.end_frame,
            crop_w=cinfo["width"], crop_h=cinfo["height"],
            src_box_w=seg.src_box_w, src_box_h=seg.src_box_h,
            rects=seg.rects, valid_mask_frames=seg.valid_mask_frames,
            interpolated_frames=seg.interpolated_frames,
        )
        ov, fl = fill_segment_mask_gaps(masks_u8, [seg_use])
        prev_mp4 = args.output.with_name(f"{args.output.stem}_mask_preview.mp4")
        prev_jpg = args.output.with_name(f"{args.output.stem}_mask_preview.jpg")
        prev_rep = render_working_mask_preview(
            args.input, masks_u8, [seg_use], out_jpg=prev_jpg, out_mp4=prev_mp4,
            mask_overrides=ov, filled_frames=fl,
            mask_smooth_frames=int(args.mask_smooth_frames), mask_close_px=int(args.mask_close_px),
            gen_grow_px=int(args.grow_px), gen_feather_px=int(args.feather_px),
            gen_grow_shape=args.grow_shape, gen_feather_mode=args.feather_mode,
            stitch_grow_px=int(args.stitch_grow_px), stitch_feather_px=int(args.stitch_feather_px),
            scale_to_source=True, bin_dir=args.bin,
        )
        stitch_rep = stitch_segments_into_video(
            args.input, masks_u8, [(seg_use, args.crop_video)], args.output,
            grow_px=int(args.grow_px), feather_px=int(args.feather_px),
            stitch_grow_px=int(args.stitch_grow_px), stitch_feather_px=int(args.stitch_feather_px),
            scale_to_source=True, mask_close_px=int(args.mask_close_px),
            mask_smooth_frames=int(args.mask_smooth_frames), mask_overrides=ov,
            color_match=(not args.no_color_match), color_smooth_alpha=float(args.color_smooth_alpha),
            fade_frames=int(args.fade_frames), resize_method=args.resize_method, bin_dir=args.bin,
        )
        rep = {"stitch": stitch_rep, "mask_preview_mp4": str(prev_mp4), "mask_preview_jpg": str(prev_jpg), "mask_preview": prev_rep}
        args.output.with_suffix(".report.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(rep, indent=2, ensure_ascii=False))
        return 0

    preset = MODE_PRESETS[args.mode]
    if args.crop_size:
        cw, ch = (int(x) for x in args.crop_size.lower().split("x"))
    else:
        cw, ch = preset["crop_size"]
    pad_factor = float(args.pad_factor) if args.pad_factor > 0 else float(preset["pad_factor"])
    lp_knots = LORA_PRESETS[args.lora_preset]["default_knots"]
    knots = _parse_knots(args.knots) if args.knots else tuple(lp_knots if lp_knots is not None else preset["knots"])
    if args.replace_mode in ("grey_mannequin", "flat_grey"):
        def_g = 10 if args.replace_mode == "flat_grey" else 24
        def_f = 10 if args.replace_mode == "flat_grey" else 14
        grow_px = int(args.grow_px) if args.grow_px >= 0 else def_g
        feather_px = int(args.feather_px) if args.feather_px >= 0 else def_f
        diff_diffusion_softness = float(args.diff_diffusion_softness) if float(args.diff_diffusion_softness) >= 0.0 else 0.55
    else:
        grow_px = int(args.grow_px) if args.grow_px >= 0 else int(preset["grow_px"])
        feather_px = int(args.feather_px) if args.feather_px >= 0 else int(preset["feather_px"])
        diff_diffusion_softness = float(args.diff_diffusion_softness) if float(args.diff_diffusion_softness) >= 0.0 else float(preset.get("diff_diffusion_softness", 0.2))
    stitch_grow_px = int(args.stitch_grow_px) if args.stitch_grow_px >= 0 else int(preset.get("stitch_grow_px", grow_px))
    stitch_feather_px = int(args.stitch_feather_px) if args.stitch_feather_px >= 0 else int(preset.get("stitch_feather_px", feather_px))
    mask_close_px = int(args.mask_close_px) if args.mask_close_px >= 0 else int(preset.get("mask_close_px", 0))
    diff_diffusion = str(args.diff_diffusion) if args.diff_diffusion is not None else str(preset.get("diff_diffusion", "on"))
    grow_shape = str(args.grow_shape) if args.grow_shape is not None else str(preset.get("grow_shape", "round"))
    feather_mode = str(args.feather_mode) if args.feather_mode is not None else str(preset.get("feather_mode", "outward"))
    denoise = float(args.denoise) if args.denoise > 0 else float(preset["denoise"])

    work_dir = args.work_dir or (DEFAULT_TEMP_DIR / f"sam3_cs_{args.output.stem}")
    work_dir.mkdir(parents=True, exist_ok=True)
    if args.masks and args.union_masks:
        raise ValueError("Use either --masks or --union-masks, not both.")
    union_list = [Path(p) for p in (args.union_masks or [])]
    masks_npz = args.masks or (work_dir / "masks.npz")

    audio_mode = str(getattr(args, "audio_mode", "auto") or "auto").strip().lower()
    if args.dry_run:
        try:
            src_has_audio = bool(probe_video(args.input, args.bin / "ffprobe.exe").get("has_audio", False))
        except Exception:
            src_has_audio = False
        plan_info = {
            "mode": args.mode,
            "input": str(args.input),
            "output": str(args.output),
            "crop_size": f"{cw}x{ch}",
            "pad_factor": pad_factor,
            "crop_planner": args.crop_planner,
            "lp_movement_cost": float(args.lp_movement_cost),
            "lp_min_padding": float(args.lp_min_padding),
            "lp_end_tightening": float(args.lp_end_tightening),
            "reverse_shot": bool(args.reverse_shot),
            "reverse_shot_auto": bool(args.reverse_shot_auto),
            "replace_mode": args.replace_mode,
            "grey_params": list(resolve_grey_params(args.replace_mode, base_gray=args.grey_base, luma_scale=args.grey_luma_scale, blur_sigma=args.grey_blur_sigma)) if args.replace_mode != "standard" else [],
            "full_frame": bool(args.full_frame),
            "work_size": str(args.work_size),
            "upscale_composite": str(args.upscale_composite),
            "detail_contrast": float(args.detail_contrast),
            "detail_contrast_sigma": float(args.detail_contrast_sigma),
            "cfg": float(args.cfg),
            "audio_mode_requested": audio_mode,
            "audio_mode_effective": "input" if (audio_mode != "silence" and src_has_audio) else "silence",
            "prompt_neg": str(args.prompt_neg),
            "knots": list(knots),
            "grow_px": grow_px,
            "feather_px": feather_px,
            "stitch_grow_px": stitch_grow_px,
            "stitch_feather_px": stitch_feather_px,
            "mask_close_px": mask_close_px,
            "mask_smooth_frames": int(args.mask_smooth_frames),
            "color_smooth_alpha": float(args.color_smooth_alpha),
            "fade_frames": int(args.fade_frames),
            "diff_diffusion": diff_diffusion,
            "diff_diffusion_softness": diff_diffusion_softness,
            "mask_token_align": args.mask_token_align,
            "grow_shape": grow_shape,
            "feather_mode": feather_mode,
            "mask_cleanup_method": args.mask_cleanup_method,
            "mask_cleanup_min_area": int(args.mask_cleanup_min_area),
            "mask_cleanup_shrink": int(args.mask_cleanup_shrink),
            "mask_cleanup_min_frames": int(args.mask_cleanup_min_frames),
            "mask_cleanup_edge_grow": int(args.mask_cleanup_edge_grow),
            "crop_upscale_mp": float(args.crop_upscale_mp),
            "crop_resize_method": args.crop_resize_method,
            "causal_overlap_frames": int(args.causal_overlap_frames),
            "lora_preset": args.lora_preset,
            "lora_strength": float(args.lora_strength),
            "lora_file": str(args.lora_file) if args.lora_file is not None else "",
            "lora_mode": args.lora_mode,
            "lora_specs": list(args.lora_spec) if args.lora_spec else [],
            "denoise": denoise,
            "min_segment_frames": int(args.min_segment_frames),
            "max_gap": int(args.max_gap),
            "spark": args.spark,
            "vae_decode": args.vae_decode,
            "video_vae": str(args.video_vae) if args.video_vae is not None else "",
            "stitch_crf": int(args.stitch_crf),
            "refs": [str(r) for r in args.ref],
            "masks_npz": [str(p) for p in union_list] if union_list else str(masks_npz),
            "work_dir": str(work_dir),
        }
        print(json.dumps(plan_info, indent=2, ensure_ascii=False))
        return 0

    if union_list:
        missing = [str(p) for p in union_list if not p.is_file()]
        if missing:
            raise FileNotFoundError("Missing --union-masks files: " + ", ".join(missing))
        masks_u8, w, h, fps = load_and_union_masks(union_list)
        if not masks_npz.exists():
            np.savez_compressed(
                str(masks_npz),
                masks=masks_u8,
                width=np.int32(w),
                height=np.int32(h),
                start_frame=np.int32(0),
                fps=np.float32(fps),
            )
    else:
        if not masks_npz.is_file():
            if not args.text:
                raise ValueError("Supply --text for SAM3 tracking or an existing --masks .npz file")
            track_sum = run_sam3_track(
                args.input, args.text, masks_npz,
                score_threshold=args.score_threshold,
                anchor_frame=args.anchor_frame,
                bin_dir=args.bin,
            )
            print(f"[sam3] Tracked: {track_sum}", flush=True)

        data = np.load(str(masks_npz))
        masks_u8 = data["masks"]
        w, h, fps = int(data["width"]), int(data["height"]), float(data["fps"])
    cleanup_stats = {"method": args.mask_cleanup_method, "dropped_components": 0, "dropped_pixels": 0}
    if args.mask_cleanup_method == "components" and (int(args.mask_cleanup_min_area) > 0 or int(args.mask_cleanup_min_frames) > 1):
        masks_u8, drop_c, drop_p = cleanup_mask_components(
            masks_u8,
            min_area=int(args.mask_cleanup_min_area),
            min_frames=int(args.mask_cleanup_min_frames),
        )
        cleanup_stats = {"method": "components", "dropped_components": drop_c, "dropped_pixels": drop_p}
        print(f"[sam3] Mask cleanup (components min_area={args.mask_cleanup_min_area}, min_f={args.mask_cleanup_min_frames}): "
              f"dropped {drop_c} component(s), {drop_p} px", flush=True)
    elif int(args.mask_cleanup_shrink) > 0 or int(args.mask_cleanup_min_frames) > 1:
        masks_u8, drop_c, drop_p = cleanup_mask_open_reconstruct(
            masks_u8,
            shrink_px=int(args.mask_cleanup_shrink),
            min_frames=int(args.mask_cleanup_min_frames),
            edge_grow_px=int(args.mask_cleanup_edge_grow),
        )
        cleanup_stats = {"method": "shrink_grow", "dropped_components": drop_c, "dropped_pixels": drop_p}
        print(f"[sam3] Mask cleanup (open-reconstruct shrink={args.mask_cleanup_shrink}, min_f={args.mask_cleanup_min_frames}): "
              f"dropped {drop_c} component(s), {drop_p} px", flush=True)
    if float(args.crop_upscale_mp) > 0.0:
        cw, ch = resolve_crop_size_for_megapixels(cw, ch, float(args.crop_upscale_mp), mult=32)
    raw_boxes = [mask_bbox(masks_u8[i].astype(np.float32) / 255.0) for i in range(masks_u8.shape[0])]
    plans = plan_floating_segments(
        raw_boxes, w, h, crop_w=cw, crop_h=ch, pad_factor=pad_factor,
        max_gap=int(args.max_gap), min_segment_frames=int(args.min_segment_frames),
        planner=args.crop_planner,
        lp_movement_cost=float(args.lp_movement_cost),
        lp_min_padding=float(args.lp_min_padding),
        lp_end_tightening=float(args.lp_end_tightening),
    )
    if not plans:
        raise RuntimeError("SAM3 produced zero active segments after filtering")

    if args.lora_file is not None and not args.lora_file.is_file():
        raise FileNotFoundError(f"Custom LoRA file not found: {args.lora_file}")
    resolved_lora_specs = (
        list(args.lora_spec)
        if args.lora_spec
        else resolve_lora_specs(
            args.lora_preset,
            lora_strength=float(args.lora_strength),
            lora_file=args.lora_file,
            lora_mode=args.lora_mode,
            models=args.models,
        )
    )
    mask_overrides, filled_frames = fill_segment_mask_gaps(masks_u8, plans)
    seg_warns = check_segment_warnings(
        plans, masks_u8,
        mask_overrides=mask_overrides,
        filled_frames=filled_frames,
        diff_diffusion=diff_diffusion,
        total_frames=int(masks_u8.shape[0]),
        mode=args.mode,
        grow_px=grow_px,
        stitch_grow_px=stitch_grow_px,
        stitch_feather_px=stitch_feather_px,
    )
    print(_format_sam3_preflight(
        mode=args.mode, input_mp4=args.input, output_mp4=args.output,
        crop_w=cw, crop_h=ch, pad_factor=pad_factor, knots=knots,
        grow_px=grow_px, feather_px=feather_px,
        stitch_grow_px=stitch_grow_px, stitch_feather_px=stitch_feather_px,
        mask_close_px=mask_close_px, mask_smooth_frames=int(args.mask_smooth_frames),
        color_smooth_alpha=float(args.color_smooth_alpha), fade_frames=int(args.fade_frames),
        diff_diffusion=diff_diffusion,
        diff_diffusion_softness=diff_diffusion_softness,
        grow_shape=grow_shape,
        feather_mode=feather_mode,
        mask_token_align=args.mask_token_align,
        crop_planner=args.crop_planner,
        mask_cleanup_shrink=int(args.mask_cleanup_shrink),
        mask_cleanup_min_frames=int(args.mask_cleanup_min_frames),
        mask_cleanup_method=args.mask_cleanup_method,
        mask_cleanup_min_area=int(args.mask_cleanup_min_area),
        causal_overlap_frames=int(args.causal_overlap_frames),
        crop_upscale_mp=float(args.crop_upscale_mp),
        crop_resize_method=args.crop_resize_method,
        reverse_shot=bool(args.reverse_shot),
        lora_preset=args.lora_preset,
        lora_strength=float(args.lora_strength), lora_file=args.lora_file,
        lora_specs_display=resolved_lora_specs,
        denoise=denoise, spark=args.spark,
        min_segment_frames=int(args.min_segment_frames), refs=args.ref,
        plans=plans, warnings=seg_warns,
        replace_mode=args.replace_mode, full_frame=bool(args.full_frame),
        work_size=str(args.work_size), upscale_composite=str(args.upscale_composite),
        reverse_shot_auto=bool(args.reverse_shot_auto),
        detail_contrast=float(args.detail_contrast), cfg=float(args.cfg),
    ), flush=True)

    mask_preview_mp4 = args.preview_mp4 or args.output.with_name(f"{args.output.stem}_mask_preview.mp4")
    mask_preview_jpg = args.preview_jpg or args.output.with_name(f"{args.output.stem}_mask_preview.jpg")
    preview_rep = render_working_mask_preview(
        args.input, masks_u8, plans,
        out_jpg=mask_preview_jpg, out_mp4=mask_preview_mp4,
        mask_overrides=mask_overrides, filled_frames=filled_frames,
        mask_smooth_frames=int(args.mask_smooth_frames),
        mask_close_px=mask_close_px,
        gen_grow_px=grow_px, gen_feather_px=feather_px,
        gen_grow_shape=grow_shape, gen_feather_mode=feather_mode,
        stitch_grow_px=stitch_grow_px,
        stitch_feather_px=stitch_feather_px,
        scale_to_source=True,
        reverse_shot=bool(args.reverse_shot),
        bin_dir=args.bin,
    )
    print(
        f"[sam3] Working mask preview saved: {mask_preview_mp4} ({preview_rep['preview_size']}) & {mask_preview_jpg}",
        flush=True,
    )

    if args.preview_only:
        prev_json = {
            "mode": args.mode,
            "preview_only": True,
            "masks_npz": str(masks_npz),
            "mask_cleanup": cleanup_stats,
            "filled_gap_frames": filled_frames,
            "warnings": seg_warns,
            "segments": [asdict(p) for p in plans],
            "mask_preview": preview_rep,
        }
        prev_rep_path = mask_preview_jpg.with_suffix(".report.json")
        prev_rep_path.write_text(json.dumps(prev_json, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(prev_json, indent=2, ensure_ascii=False))
        return 0

    box_clips = [msg for msg in seg_warns if "MASK_CLIPPED_BY_BOX" in msg]
    if box_clips and not args.allow_box_clip:
        raise ValueError(
            "Aborting before GPU render because mask pixels fall outside the crop box "
            "(would guillotine the object with straight edges): "
            + " | ".join(box_clips)
            + f" (inspect {mask_preview_mp4} / {mask_preview_jpg}; pass --allow-box-clip only if intentional)."
        )

    preview_jpg = mask_preview_jpg

    # Prepare fallback silent WAV; real audio is extracted from args.input when audio_mode != 'silence'.
    src_has_audio = bool(probe_video(args.input, args.bin / "ffprobe.exe").get("has_audio", False))
    silence_wav = work_dir / "silence.wav"
    if not silence_wav.is_file():
        subprocess.run([
            str(args.bin / "ffmpeg.exe"), "-y", "-nostdin", "-v", "error",
            "-f", "lavfi", "-i", "anullsrc=r=32000:cl=stereo",
            "-t", f"{h3_padded_frames(max(s.frame_count for s in plans)) / max(1.0, fps):.6f}",
            str(silence_wav),
        ], check=True)

    def _seg_audio_wav(tag: str, start_f: int, total_f: int, *, reverse: bool = False) -> Path:
        if audio_mode == "silence" or not src_has_audio:
            return silence_wav
        dst = work_dir / f"audio_{tag}.wav"
        dur = total_f / max(1.0, fps)
        af = f"apad=whole_dur={dur:.6f}" + (",areverse" if reverse else "")
        cmd_a = [str(args.bin / "ffmpeg.exe"), "-y", "-nostdin", "-v", "error"]
        if start_f > 0:
            cmd_a.extend(["-ss", f"{start_f / max(1.0, fps):.6f}"])
        cmd_a.extend([
            "-i", str(args.input), "-map", "0:a:0", "-vn",
            "-af", af, "-t", f"{dur:.6f}",
            "-ar", "32000", "-ac", "2", "-c:a", "pcm_s16le", str(dst),
        ])
        subprocess.run(cmd_a, check=True)
        return dst

    seg_outputs: list[tuple[SegmentPlan, Path]] = []
    env = dict(os.environ)
    env["TEMP"] = str(DEFAULT_TEMP_DIR)
    env["TMP"] = str(DEFAULT_TEMP_DIR)
    env["TMPDIR"] = str(DEFAULT_TEMP_DIR)
    env["TELA_MODELS"] = str(DEFAULT_TELA_MODELS)
    env["TELA_CACHE"] = r"V:\Tela_Cache"
    if not env.get("TELA_VRAM_BUDGET"):
        env["TELA_VRAM_BUDGET"] = "18gb"
    if not env.get("TELA_GPU_LIMIT"):
        env["TELA_GPU_LIMIT"] = "80"
    env.pop("CUDA_VISIBLE_DEVICES", None)

    causal_ovl_applied: dict[str, int] = {}
    hard_cuts_skipped: list[str] = []
    gm_guide_mp4: Path | None = None
    work_input_mp4 = args.input
    work_masks_u8 = masks_u8
    work_orig_frames = int(masks_u8.shape[0])
    work_pad_tail = 0
    if args.full_frame and str(args.work_size).strip():
        ww, wh = (int(x) for x in str(args.work_size).lower().split("x"))
        work_input_mp4 = work_dir / f"full_work_{ww}x{wh}.mp4"
        work_masks_u8, work_orig_frames, work_pad_tail = prepare_full_frame_working_inputs(
            args.input, masks_u8, ww, wh, work_input_mp4, bin_dir=args.bin,
        )
        print(f"[sam3] Prepared working canvas {ww}x{wh}: {work_orig_frames}f -> {work_orig_frames + work_pad_tail}f (pad={work_pad_tail}f)", flush=True)
        small_segs = detect_small_object_segments(work_masks_u8[:work_orig_frames], ww, wh, min_px=160)
        for ss in small_segs:
            print(
                f"[sam3] [!] SMALL_OBJECT_SEGMENT s{ss['index']} f{ss['start_frame']}..f{ss['end_frame']} "
                f"(median bbox {ss['median_w_work']}x{ss['median_h_work']}px @ {ww}x{wh}; "
                f"recommend zoomed flat_grey pass, reverse_shot={ss['suggest_reverse_shot']})",
                flush=True,
            )
    if args.replace_mode in ("grey_mannequin", "flat_grey"):
        g_base, g_scale, g_sigma = resolve_grey_params(
            args.replace_mode, base_gray=args.grey_base, luma_scale=args.grey_luma_scale, blur_sigma=args.grey_blur_sigma,
        )
        gm_guide_mp4 = work_dir / f"{args.replace_mode}_guide.mp4"
        gm_rep = build_grey_mannequin_video(
            work_input_mp4, work_masks_u8, gm_guide_mp4,
            blur_sigma=g_sigma, base_gray=g_base, luma_scale=g_scale, bin_dir=args.bin,
        )
        print(f"[sam3] Built {args.replace_mode} <Video 1> guide (base={g_base:g}, scale={g_scale:g}, sigma={g_sigma:g}): {gm_guide_mp4} ({gm_rep['masked_frames']}/{gm_rep['frames']} masked frames)", flush=True)

    if args.full_frame:
        src_info = probe_video(work_input_mp4, args.bin / "ffprobe.exe")
        full_mask_mp4 = work_dir / "full_frame_mask.mp4"
        write_full_mask_video(work_masks_u8, full_mask_mp4, fps=fps, bin_dir=args.bin)
        raw_out = work_dir / f"{args.output.stem}_full_raw.mp4"
        cmd = build_tela_refine_command(
            models=args.models, bin_dir=args.bin,
            crop_rgb_mp4=work_input_mp4, crop_mask_mp4=full_mask_mp4,
            prompt_file=args.prompt_file, output_mp4=raw_out,
            crop_w=src_info["width"], crop_h=src_info["height"], frames=src_info["frames"],
            knots=knots, grow_px=grow_px, feather_px=feather_px, denoise=denoise,
            refs=args.ref, seed=args.seed, device=args.device,
            spark=args.spark, diff_diffusion=diff_diffusion,
            diff_diffusion_softness=diff_diffusion_softness,
            mask_token_align=(args.mask_token_align == "on"),
            grow_shape=grow_shape, feather_mode=feather_mode,
            lora_preset=args.lora_preset,
            lora_strength=float(args.lora_strength), lora_file=args.lora_file,
            lora_mode=args.lora_mode, lora_specs=resolved_lora_specs,
            audio_path=_seg_audio_wav("full", 0, src_info["frames"]),
            vae_decode=str(args.vae_decode), video_vae_decode=args.video_vae,
            video_refs=[gm_guide_mp4] if gm_guide_mp4 is not None else None,
            cfg=float(args.cfg), prompt_neg=str(args.prompt_neg),
            full_frame_no_window=True,
        )
        print(f"[sam3] Full-frame 1-pass ({args.replace_mode}) {src_info['frames']}f @ {src_info['width']}x{src_info['height']} -> {raw_out}", flush=True)
        subprocess.run(cmd, cwd=str(ROOT), env=env, check=True)
        dc_val = float(args.detail_contrast)
        composed_target = (work_dir / f"{args.output.stem}_composed_pre_dc.mp4") if abs(dc_val) > 1e-4 else args.output
        work_composed = work_dir / f"{args.output.stem}_work_composed.mp4"
        stitch_rep = compose_full_frame_raw_output(work_input_mp4, raw_out, work_masks_u8, work_composed, crf=14, bin_dir=args.bin)
        work_trimmed = work_composed
        if work_pad_tail > 0:
            work_trimmed = work_dir / f"{args.output.stem}_work_trimmed_{work_orig_frames}f.mp4"
            orig_info = probe_video(args.input, args.bin / "ffprobe.exe")
            trim_cmd = [
                str(args.bin / "ffmpeg.exe"), "-y", "-nostdin", "-v", "error",
                "-i", str(work_composed),
            ]
            if orig_info["has_audio"]:
                trim_cmd.extend(["-i", str(args.input), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "copy"])
            else:
                trim_cmd.extend(["-map", "0:v:0"])
            trim_cmd.extend([
                "-frames:v", str(work_orig_frames),
                "-c:v", "libx264", "-crf", "14", "-preset", "fast", "-pix_fmt", "yuv420p",
                "-movflags", "+faststart", str(work_trimmed),
            ])
            subprocess.run(trim_cmd, check=True)
        up_mode = str(args.upscale_composite or "off")
        if up_mode != "off":
            up_src = work_trimmed
            if up_mode in ("relayvsr_x2", "seedvr2_3b", "seedvr2_7b_sharp"):
                model_map = {"relayvsr_x2": "RelayVSR", "seedvr2_3b": "SeedVR2", "seedvr2_7b_sharp": "SeedVR2-7B-Sharp"}
                up_mp4 = work_dir / f"{args.output.stem}_{up_mode}.mp4"
                subprocess.run([
                    sys.executable, "-X", "utf8", str(ROOT / "tools" / "relay_video.py"),
                    str(work_trimmed), "--scale", "2", "--model", model_map[up_mode],
                    "--color-fix", "lab", "--budget", "18gb", "--limit", "80",
                    "-o", str(up_mp4),
                ], env=env, check=True)
                up_src = up_mp4
            comp_g = int(args.stitch_grow_px) if int(args.stitch_grow_px) >= 0 else 8
            comp_f = int(args.stitch_feather_px) if int(args.stitch_feather_px) >= 0 else 12
            stitch_rep = composite_upscaled_onto_native(
                args.input, up_src, masks_u8, composed_target,
                grow_px=comp_g, feather_px=comp_f,
                grow_shape=grow_shape, feather_mode=feather_mode,
                crf=int(args.stitch_crf), bin_dir=args.bin,
            )
            stitch_rep["upscale_composite"] = up_mode
            stitch_rep["work_size"] = str(args.work_size or "native")
        else:
            if work_trimmed != composed_target:
                shutil.copy2(str(work_trimmed), str(composed_target))
            stitch_rep["output"] = str(composed_target)
        if abs(dc_val) > 1e-4:
            dc_rep = apply_detail_contrast_video(
                composed_target, args.output, detail_contrast=dc_val,
                blur_sigma=float(args.detail_contrast_sigma), audio_source_mp4=args.input,
                crf=int(args.stitch_crf), bin_dir=args.bin,
            )
            stitch_rep["detail_contrast"] = dc_rep
    else:
        prev_seg_done: tuple[SegmentPlan, Path] | None = None
        for seg in plans:
            s_rgb = work_dir / f"seg_{seg.index:02d}_rgb.mp4"
            s_msk = work_dir / f"seg_{seg.index:02d}_mask.mp4"
            s_out = work_dir / f"seg_{seg.index:02d}_refined.mp4"
            seg_rev = bool(args.reverse_shot) or (
                bool(args.reverse_shot_auto) and should_auto_reverse_shot(masks_u8, seg.start_frame, seg.end_frame)
            )
            is_cut = False
            if (not seg_rev) and prev_seg_done is not None and seg.start_frame == prev_seg_done[0].end_frame + 1:
                is_cut = detect_hard_cut_at(args.input, prev_seg_done[0].end_frame, seg.start_frame)
                if is_cut:
                    tag_cut = f"s{prev_seg_done[0].index}->s{seg.index}(f{prev_seg_done[0].end_frame}->f{seg.start_frame})"
                    hard_cuts_skipped.append(tag_cut)
                    print(f"[sam3] Hard cut detected at {tag_cut}; skipping CTX overlap.", flush=True)
            ctx_n = (
                0
                if seg_rev or prev_seg_done is None
                else compute_causal_overlap_count(prev_seg_done[0], seg, int(args.causal_overlap_frames), hard_cut=is_cut)
            )
            if ctx_n > 0 and prev_seg_done is not None:
                total_run_f = extract_continuation_context_crops(
                    args.input, masks_u8, prev_seg_done[0], prev_seg_done[1], seg, ctx_n,
                    s_rgb, s_msk,
                    fps=fps,
                    mask_overrides=mask_overrides,
                    mask_smooth_frames=int(args.mask_smooth_frames),
                    mask_close_px=mask_close_px,
                    stitch_grow_px=stitch_grow_px,
                    stitch_feather_px=stitch_feather_px,
                    scale_to_source=True,
                    binarize_mask=(feather_px <= 0),
                    resize_method=args.crop_resize_method,
                    bin_dir=args.bin,
                )
                run_out = work_dir / f"seg_{seg.index:02d}_refined_ctx.mp4"
                causal_ovl_applied[f"s{seg.index}"] = ctx_n
            else:
                extract_segment_crops(
                    args.input, masks_u8, seg, s_rgb, s_msk,
                    fps=fps,
                    mask_overrides=mask_overrides,
                    mask_smooth_frames=int(args.mask_smooth_frames),
                    mask_close_px=mask_close_px,
                    binarize_mask=(feather_px <= 0),
                    resize_method=args.crop_resize_method,
                    bin_dir=args.bin,
                )
                total_run_f = seg.frame_count
                run_out = s_out
            run_rgb, run_msk = s_rgb, s_msk
            seg_vrefs: list[Path] | None = None
            if gm_guide_mp4 is not None:
                seg_gm = work_dir / f"seg_{seg.index:02d}_grey_guide.mp4"
                seg_gm_msk = work_dir / f"seg_{seg.index:02d}_grey_mask_unused.mp4"
                extract_segment_crops(
                    gm_guide_mp4, masks_u8, seg, seg_gm, seg_gm_msk,
                    fps=fps, mask_overrides=mask_overrides, mask_smooth_frames=1,
                    mask_close_px=0, binarize_mask=False, resize_method=args.crop_resize_method, bin_dir=args.bin,
                )
                seg_vrefs = [seg_gm]
            if seg_rev:
                padded_f = h3_padded_frames(seg.frame_count)
                run_rgb = work_dir / f"seg_{seg.index:02d}_rgb_rev.mp4"
                run_msk = work_dir / f"seg_{seg.index:02d}_mask_rev.mp4"
                run_out = work_dir / f"seg_{seg.index:02d}_refined_rev.mp4"
                reverse_segment_video_and_pad(s_rgb, run_rgb, seg.frame_count, padded_f, is_mask=False, fps=fps, bin_dir=args.bin)
                reverse_segment_video_and_pad(s_msk, run_msk, seg.frame_count, padded_f, is_mask=True, fps=fps, bin_dir=args.bin)
                if seg_vrefs:
                    seg_gm_rev = work_dir / f"seg_{seg.index:02d}_grey_guide_rev.mp4"
                    reverse_segment_video_and_pad(seg_vrefs[0], seg_gm_rev, seg.frame_count, padded_f, is_mask=False, fps=fps, bin_dir=args.bin)
                    seg_vrefs = [seg_gm_rev]
            cmd = build_tela_refine_command(
                models=args.models, bin_dir=args.bin,
                crop_rgb_mp4=run_rgb, crop_mask_mp4=run_msk,
                prompt_file=args.prompt_file, output_mp4=run_out,
                crop_w=seg.crop_w, crop_h=seg.crop_h, frames=total_run_f,
                knots=knots, grow_px=grow_px, feather_px=feather_px, denoise=denoise,
                refs=args.ref, seed=args.seed + seg.index, device=args.device,
                spark=args.spark, diff_diffusion=diff_diffusion,
                diff_diffusion_softness=diff_diffusion_softness,
                mask_token_align=(args.mask_token_align == "on"),
                grow_shape=grow_shape,
                feather_mode=feather_mode,
                lora_preset=args.lora_preset,
                lora_strength=float(args.lora_strength), lora_file=args.lora_file,
                lora_mode=args.lora_mode, lora_specs=resolved_lora_specs,
                audio_path=_seg_audio_wav(
                    f"s{seg.index:02d}{'_rev' if seg_rev else ''}",
                    max(0, int(seg.start_frame) - (0 if seg_rev else ctx_n)),
                    total_run_f,
                    reverse=bool(seg_rev),
                ),
                vae_decode=str(args.vae_decode),
                video_vae_decode=args.video_vae,
                video_refs=seg_vrefs,
                cfg=float(args.cfg),
                prompt_neg=str(args.prompt_neg),
            )
            tag_s = " [REV]" if seg_rev else (f" [CTX={ctx_n}f]" if ctx_n > 0 else "")
            print(f"[sam3] Refining seg {seg.index}{tag_s} f{seg.start_frame}..f{seg.end_frame} ({total_run_f}f @ {seg.crop_w}x{seg.crop_h})", flush=True)
            subprocess.run(cmd, cwd=str(ROOT), env=env, check=True)
            if seg_rev:
                unreverse_segment_video(run_out, s_out, seg.frame_count, fps=fps, bin_dir=args.bin)
            elif ctx_n > 0:
                subprocess.run([
                    str(args.bin / "ffmpeg.exe"), "-y", "-nostdin", "-v", "error",
                    "-i", str(run_out), "-vf", f"trim=start_frame={ctx_n}:end_frame={total_run_f},setpts=PTS-STARTPTS",
                    "-c:v", "libx264", "-crf", "8", "-preset", "fast", "-pix_fmt", "yuv420p", str(s_out),
                ], check=True)
            seg_outputs.append((seg, s_out))
            prev_seg_done = (seg, s_out)

        dc_val = float(args.detail_contrast)
        stitched_target = (work_dir / f"{args.output.stem}_stitched_pre_dc.mp4") if abs(dc_val) > 1e-4 else args.output
        stitch_rep = stitch_segments_into_video(
            args.input, masks_u8, seg_outputs, stitched_target,
            grow_px=grow_px, feather_px=feather_px,
            stitch_grow_px=stitch_grow_px,
            stitch_feather_px=stitch_feather_px,
            scale_to_source=True,
            mask_close_px=mask_close_px,
            mask_smooth_frames=int(args.mask_smooth_frames),
            mask_overrides=mask_overrides,
            color_match=(not args.no_color_match),
            color_smooth_alpha=float(args.color_smooth_alpha),
            fade_frames=int(args.fade_frames),
            resize_method=args.crop_resize_method,
            crf=int(args.stitch_crf),
            bin_dir=args.bin,
        )
        if abs(dc_val) > 1e-4:
            dc_rep = apply_detail_contrast_video(
                stitched_target, args.output, detail_contrast=dc_val,
                blur_sigma=float(args.detail_contrast_sigma), audio_source_mp4=args.input,
                crf=int(args.stitch_crf), bin_dir=args.bin,
            )
            stitch_rep["detail_contrast"] = dc_rep
    ba_jpg = args.output.with_name(f"{args.output.stem}_before_after.jpg")
    make_before_after_sheet(args.input, args.output, plans, ba_jpg, bin_dir=args.bin)

    report = {
        "mode": args.mode,
        "params": {
            "crop_size": f"{cw}x{ch}",
            "pad_factor": pad_factor,
            "crop_planner": args.crop_planner,
            "lp_movement_cost": float(args.lp_movement_cost),
            "lp_min_padding": float(args.lp_min_padding),
            "lp_end_tightening": float(args.lp_end_tightening),
            "reverse_shot": bool(args.reverse_shot),
            "reverse_shot_auto": bool(args.reverse_shot_auto),
            "replace_mode": args.replace_mode,
            "grey_params": list(resolve_grey_params(args.replace_mode, base_gray=args.grey_base, luma_scale=args.grey_luma_scale, blur_sigma=args.grey_blur_sigma)) if args.replace_mode != "standard" else [],
            "full_frame": bool(args.full_frame),
            "work_size": str(args.work_size),
            "upscale_composite": str(args.upscale_composite),
            "detail_contrast": float(args.detail_contrast),
            "detail_contrast_sigma": float(args.detail_contrast_sigma),
            "cfg": float(args.cfg),
            "audio_mode_requested": audio_mode,
            "audio_mode_effective": "input" if (audio_mode != "silence" and src_has_audio) else "silence",
            "prompt_neg": str(args.prompt_neg),
            "knots": list(knots),
            "grow_px": grow_px,
            "feather_px": feather_px,
            "stitch_grow_px": stitch_grow_px,
            "stitch_feather_px": stitch_feather_px,
            "mask_close_px": mask_close_px,
            "mask_smooth_frames": int(args.mask_smooth_frames),
            "color_smooth_alpha": float(args.color_smooth_alpha),
            "fade_frames": int(args.fade_frames),
            "diff_diffusion": diff_diffusion,
            "diff_diffusion_softness": diff_diffusion_softness,
            "mask_token_align": args.mask_token_align,
            "grow_shape": grow_shape,
            "feather_mode": feather_mode,
            "mask_cleanup_method": args.mask_cleanup_method,
            "mask_cleanup_min_area": int(args.mask_cleanup_min_area),
            "mask_cleanup_shrink": int(args.mask_cleanup_shrink),
            "mask_cleanup_min_frames": int(args.mask_cleanup_min_frames),
            "mask_cleanup_edge_grow": int(args.mask_cleanup_edge_grow),
            "crop_upscale_mp": float(args.crop_upscale_mp),
            "crop_resize_method": args.crop_resize_method,
            "causal_overlap_frames": int(args.causal_overlap_frames),
            "lora_preset": args.lora_preset,
            "lora_strength": float(args.lora_strength),
            "lora_file": str(args.lora_file) if args.lora_file is not None else "",
            "lora_mode": args.lora_mode,
            "lora_specs": resolved_lora_specs,
            "denoise": denoise,
            "max_gap": int(args.max_gap),
            "min_segment_frames": int(args.min_segment_frames),
            "vae_decode": args.vae_decode,
            "video_vae": str(args.video_vae) if args.video_vae is not None else "",
            "stitch_crf": int(args.stitch_crf),
        },
        "mask_cleanup": cleanup_stats,
        "replace_mode": args.replace_mode,
        "full_frame": bool(args.full_frame),
        "detail_contrast": float(args.detail_contrast),
        "grey_mannequin_guide_mp4": str(gm_guide_mp4) if gm_guide_mp4 is not None else "",
        "hard_cuts_skipped_ctx": hard_cuts_skipped,
        "causal_overlap_applied": causal_ovl_applied,
        "filled_gap_frames": filled_frames,
        "warnings": seg_warns,
        "segments": [asdict(p) for p in plans],
        "stitch": stitch_rep,
        "preview_jpg": str(preview_jpg),
        "mask_preview_jpg": str(mask_preview_jpg),
        "mask_preview_mp4": str(mask_preview_mp4),
        "before_after_jpg": str(ba_jpg),
    }
    rep_json = args.output.with_suffix(".report.json")
    rep_json.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(stitch_rep, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
