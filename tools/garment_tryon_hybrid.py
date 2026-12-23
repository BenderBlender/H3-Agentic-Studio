"""Universal Garment Try-On v3: Anatomical Clothes-Only Grey Mannequin + Unified Ref2VA `base_25`.

Video-agnostic 6-stage architecture that eliminates ghosting on cutaway shots, studio-white
shoulder halos, pasted close-up contrast, and black tactical strap leftovers:

  1. Stage 1 — Clean Garment Reference (`SAM3` silhouette + hole-fill + uniform corner reject):
     removes bright studio backdrops and places the garment on a neutral mid-grey canvas
     matched to the target video's ambient luminance, with gentle highlight soft-knee.
  2. Stage 2 — Per-Shot Tracking & Appearance Disambiguation (never crosses hard cuts):
     tracks `track_text` independently per shot with per-object-ID torso HSV+luma signatures
     to reject distractor actors on cutaways (`0` mask pixels = verbatim `SOURCE`), plus
     close-up fallback (`jacket, coat, shirt`) and enclosed-hole torso completion.
  3. Stage 3 — Anatomical Clothes-Only Soft Masks (`A_garment`):
     subtracts `head,face,hair` (with faceless close-up top-edge guard), `hand`, and
     hand-connected held props (so disconnected chest bandoliers/straps stay in the
     clothing mask and get replaced!) plus any co-occurring non-target actor shield.
     Produces pre-feathered 256-level asymmetric soft alpha `A_outer * (1 - S_inner)` and
     mandatory full-length `0..N-1` mask & grey-mannequin preview MP4/JPG.
  4. Stage 4 — Optional WearAct-480p Drape Anchor (`hybrid` mode) / Shot-Safe `wearact_only`:
     runs WearAct on ONE best frontal shot (`<= 33f`) at exact 32-aligned source AR with the
     cleaned neutral-grey garment ref, matted onto neutral grey as `<Picture 2>` (zero wall
     or white-background bleed). In `wearact_only`, resets KV/VAE at every cut and skips
     cutaways.
  5. Stage 5 — Unified OpenJutsu Clothes-Only `Ref2VA INT8 base_25` Pass:
     batches shots along hard cuts (`<= 362f` single `--window-frames 0` pass), auto-generates
     an official 6-section MiniMax-H3 `Ref2VA` prompt with per-shot `[t0-t1s]` beats, feeds
     `:grow=0:feather=1` so pre-feathered soft masks enter `tela.exe` verbatim with
     `--diff-diffusion on --diff-diffusion-softness 0.55`, `Spark=OFF`, `--ref-tokens full`,
     `H3-VAE-MT FP16`, and upscales via `RelayVSR x2` when source > 0.50 MP.
  6. Stage 6 — Adaptive Film-Stock Integration & Exact Soft Composite onto Native `SOURCE`:
     matches source sharpness/grain (`ImageDetailContrast` auto-tuned from `lap_480`),
     soft-knees per-shot highlight ceiling, recovers subtle transient smoke veils over dark
     fabric, restores empty cutaway frames verbatim (`MAD == 0.00`), and muxes AAC without
     `-shortest`.
"""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Any

import cv2
import numpy as np
from scipy import ndimage

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import h3_sam3_crop_stitch as sam3_cs

DEFAULT_TEMP_DIR = Path(r"V:\Tela_Cache\tmp")
DEFAULT_BIN_DIR = REPO_ROOT / "bin"
DEFAULT_TELA_EXE = DEFAULT_BIN_DIR / "tela.exe"
DEFAULT_FFMPEG = DEFAULT_BIN_DIR / "ffmpeg.exe"
DEFAULT_FFPROBE = DEFAULT_BIN_DIR / "ffprobe.exe"
DEFAULT_COMFY_PY = Path(r"M:\ComfyUI-Easy-Install_9_work_1\ComfyUI-Easy-Install\python_embeded\python.exe")
DEFAULT_COMFY_DIR = Path(r"M:\ComfyUI-Easy-Install_9_work_1\ComfyUI-Easy-Install\ComfyUI")
DEFAULT_SAM3_PT = Path(r"M:\Models\sam3\sam3.pt")
DEFAULT_REF2VA_INT8 = Path(r"M:\Models\diffusion_models\H3\minimax_h3_ref2va_pruned_int8_convrot.safetensors")
DEFAULT_TEXT_ENC = Path(r"M:\Models\text_encoders\H3\qwen3vl_32b_minimax_h3_int8_convrot.safetensors")
DEFAULT_VIDEO_VAE = Path(r"M:\Models\vae\H3\minimax_h3_video_vae_fp16.safetensors")
DEFAULT_VIDEO_VAE_DEC = Path(r"V:\Tela_Models\vae\minimax_h3_video_vae_mt_fp16.safetensors")
DEFAULT_AUDIO_VAE = Path(r"M:\Models\vae\H3\minimax_h3_audio_vae_fp32.safetensors")
DEFAULT_FALLBACK_GARMENT_PROMPTS = ["jacket", "coat", "shirt"]
DEFAULT_REF_SEG_PROMPTS = ["clothing", "garment", "coat", "outfit", "jacket", "dress", "shirt"]


def _ensure_temp() -> None:
    DEFAULT_TEMP_DIR.mkdir(parents=True, exist_ok=True)
    for k in ("TEMP", "TMP", "TMPDIR"):
        os.environ[k] = str(DEFAULT_TEMP_DIR)


def _pad_h3_frames(n: int) -> int:
    return sam3_cs.h3_padded_frames(max(n, 22))


def _resolve_cuda_py() -> Path:
    return DEFAULT_COMFY_PY if DEFAULT_COMFY_PY.is_file() else Path(sys.executable)


def _read_video_bgr(path: Path) -> tuple[list[np.ndarray], float, str]:
    info = sam3_cs.probe_video(path, DEFAULT_FFPROBE)
    cap = cv2.VideoCapture(str(path))
    fps = float(cap.get(cv2.CAP_PROP_FPS) or info.get("fps") or 24.0)
    frames: list[np.ndarray] = []
    try:
        while True:
            ok, fr = cap.read()
            if not ok:
                break
            frames.append(fr)
    finally:
        cap.release()
    if not frames:
        raise ValueError(f"Could not read video frames: {path}")
    return frames, fps, info["r_frame_rate"]


def _fps_float(fps_str: str) -> float:
    if "/" in fps_str:
        num, den = fps_str.split("/", 1)
        return float(num) / max(1e-6, float(den))
    return float(fps_str or 24.0)


def _write_frames_mp4(frames_bgr: list[np.ndarray], out_mp4: Path, fps_str: str, crf: int = 12) -> None:
    if not frames_bgr:
        raise ValueError(f"No frames to write: {out_mp4}")
    h, w = frames_bgr[0].shape[:2]
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(
        [
            str(DEFAULT_FFMPEG), "-y", "-nostdin", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", fps_str, "-i", "pipe:0",
            "-c:v", "libx264", "-crf", str(crf), "-preset", "fast",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_mp4),
        ],
        stdin=subprocess.PIPE,
    )
    assert proc.stdin is not None
    try:
        for fr in frames_bgr:
            proc.stdin.write(fr.tobytes())
    finally:
        proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError(f"FFmpeg encode failed: {out_mp4}")


def _write_gray_mp4(frames_u8: np.ndarray, out_mp4: Path, fps_str: str, crf: int = 6) -> None:
    t, h, w = frames_u8.shape
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(
        [
            str(DEFAULT_FFMPEG), "-y", "-nostdin", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{w}x{h}", "-r", fps_str, "-i", "pipe:0",
            "-c:v", "libx264", "-crf", str(crf), "-preset", "fast",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_mp4),
        ],
        stdin=subprocess.PIPE,
    )
    assert proc.stdin is not None
    try:
        for i in range(t):
            proc.stdin.write(np.ascontiguousarray(frames_u8[i], dtype=np.uint8).tobytes())
    finally:
        proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError(f"FFmpeg gray encode failed: {out_mp4}")


def _mux_audio_no_shortest(video_mp4: Path, audio_src: Path, out_mp4: Path) -> None:
    probe = subprocess.run(
        [str(DEFAULT_FFPROBE), "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(audio_src)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    if not probe.stdout.strip():
        if video_mp4.resolve() != out_mp4.resolve():
            shutil.copy2(str(video_mp4), str(out_mp4))
        return
    subprocess.run(
        [
            str(DEFAULT_FFMPEG), "-y", "-nostdin", "-v", "error",
            "-i", str(video_mp4), "-i", str(audio_src),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
            str(out_mp4),
        ],
        check=True,
    )


def _create_silence_wav(out_wav: Path, duration_s: float) -> None:
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            str(DEFAULT_FFMPEG), "-y", "-nostdin", "-v", "error",
            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
            "-t", f"{max(0.5, duration_s):.3f}", str(out_wav),
        ],
        check=True,
    )


def _partition_all_shots(
    frames_bgr: list[np.ndarray],
    mad_thresh: float = 28.0,
    corr_thresh: float = 0.55,
) -> list[tuple[int, int]]:
    """Partition 0..N-1 contiguously into exact hard-cut shots with zero dropped frames."""
    n = len(frames_bgr)
    if n == 0:
        return []
    cuts = [0]
    prev_s = cv2.resize(frames_bgr[0], (160, 120), interpolation=cv2.INTER_AREA)
    prev_h = cv2.calcHist([cv2.cvtColor(prev_s, cv2.COLOR_BGR2HSV)], [0, 1], None, [16, 16], [0, 180, 0, 256])
    cv2.normalize(prev_h, prev_h)
    for i in range(1, n):
        cur_s = cv2.resize(frames_bgr[i], (160, 120), interpolation=cv2.INTER_AREA)
        mad_all = float(np.abs(cur_s.astype(np.float32) - prev_s.astype(np.float32)).mean())
        cur_h = cv2.calcHist([cv2.cvtColor(cur_s, cv2.COLOR_BGR2HSV)], [0, 1], None, [16, 16], [0, 180, 0, 256])
        cv2.normalize(cur_h, cur_h)
        corr = float(cv2.compareHist(prev_h, cur_h, cv2.HISTCMP_CORREL))
        if mad_all >= mad_thresh or corr <= corr_thresh:
            cuts.append(i)
        prev_s = cur_s
        prev_h = cur_h
    cuts.append(n)
    return [(cuts[j], cuts[j + 1] - 1) for j in range(len(cuts) - 1) if cuts[j + 1] > cuts[j]]


def _measure_video_ambience(frames_bgr: list[np.ndarray]) -> dict[str, float]:
    """Estimate ambient non-flash luma, p99 ceiling, and 480p-normalized sharpness."""
    step = max(1, len(frames_bgr) // 48)
    luma_meds: list[float] = []
    luma_p99s: list[float] = []
    laps_480: list[float] = []
    h0, w0 = frames_bgr[0].shape[:2]
    sc_480 = 480.0 / max(1.0, float(min(h0, w0)))
    for fr in frames_bgr[::step]:
        y = cv2.cvtColor(fr, cv2.COLOR_BGR2YCrCb)[:, :, 0]
        luma_meds.append(float(np.median(y)))
        luma_p99s.append(float(np.percentile(y, 99)))
        if abs(sc_480 - 1.0) > 0.05:
            rw = max(64, int(round(w0 * sc_480)))
            rh = max(64, int(round(h0 * sc_480)))
            g = cv2.cvtColor(cv2.resize(fr, (rw, rh), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        else:
            g = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
        # Measure interior 10%-82% region so bottom analog VHS tracking bars / letterbox edges don't skew sharpness
        gh = g.shape[0]
        g_int = g[int(gh * 0.10) : int(gh * 0.82), :]
        laps_480.append(float(cv2.Laplacian(g_int, cv2.CV_32F).var()))
    return {
        "ambient_luma": round(float(np.median(luma_meds)), 2),
        "p99_luma": round(float(np.median(luma_p99s)), 2),
        "lap_480": round(float(np.median(laps_480)), 2),
    }


def _apply_highlight_soft_knee_bgr(img_bgr: np.ndarray, knee_start: float = 188.0, ceiling: float = 218.0) -> np.ndarray:
    """Compress studio-blown highlights smoothly in YCrCb without dulling midtones or shadows."""
    if ceiling <= knee_start + 1.0:
        return img_bgr
    ycrcb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2YCrCb).astype(np.float32)
    y = ycrcb[:, :, 0]
    above = y > knee_start
    if np.any(above):
        span = 255.0 - knee_start
        t = np.clip((y[above] - knee_start) / max(1.0, span), 0.0, 1.0)
        # Smooth cubic shoulder mapping [knee_start..255] -> [knee_start..ceiling]
        y[above] = knee_start + (ceiling - knee_start) * (1.0 - (1.0 - t) ** 1.65)
        ycrcb[:, :, 0] = np.clip(y, 0.0, 255.0)
    return cv2.cvtColor(np.round(ycrcb).astype(np.uint8), cv2.COLOR_YCrCb2BGR)


def _complete_torso_silhouette(masks_u8: np.ndarray, scale: float) -> np.ndarray:
    """Fill enclosed interior holes (e.g. chest gunsmoke haze) and close small gaps per frame."""
    k_sz = max(5, int(round(11 * scale)) | 1)
    k_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_sz, k_sz))
    out = np.zeros_like(masks_u8)
    for i in range(masks_u8.shape[0]):
        b = masks_u8[i] > 127
        if not np.any(b):
            continue
        c = cv2.morphologyEx(b.astype(np.uint8) * 255, cv2.MORPH_CLOSE, k_close) > 127
        filled = ndimage.binary_fill_holes(c)
        out[i] = filled.astype(np.uint8) * 255
    return out


def _cleanup_shot_masks(masks_u8: np.ndarray, h: int, w: int) -> np.ndarray:
    min_area = max(800, int(0.004 * h * w))
    if not np.any(masks_u8 > 127):
        return masks_u8
    cleaned, _, _ = sam3_cs.cleanup_mask_components(masks_u8, min_area=min_area, min_frames=2, threshold=128)
    return cleaned


def _load_masks_u8(npz_path: Path, expected_n: int, target_h: int, target_w: int) -> np.ndarray:
    d = np.load(str(npz_path))
    m = d["masks"]
    out = np.zeros((expected_n, target_h, target_w), dtype=np.uint8)
    for i in range(min(expected_n, m.shape[0])):
        fr = m[i]
        u8 = (fr > 127).astype(np.uint8) * 255 if fr.max() > 1 else (fr > 0).astype(np.uint8) * 255
        if u8.shape != (target_h, target_w):
            u8 = cv2.resize(u8, (target_w, target_h), interpolation=cv2.INTER_NEAREST)
        out[i] = u8
    return out


def _classify_exclude_role(prompt: str) -> str:
    low = prompt.strip().lower()
    if any(k in low for k in ("hand", "palm", "finger", "wrist", "fist")):
        return "hand"
    if any(k in low for k in ("head", "face", "hair", "neck", "beard", "ear", "helmet", "hat", "cap")):
        return "identity"
    return "prop"


def _run_unified_sam3_pipeline(
    *,
    src_frames: list[np.ndarray],
    reference_image: Path,
    shots: list[tuple[int, int]],
    track_text: str,
    exclude_prompts: list[str],
    precomputed_person_masks: np.ndarray | None,
    ambient_luma: float,
    video_p99_luma: float,
    work_dir: Path,
    fps_str: str,
    score_threshold: float = 0.25,
    reuse_cache: bool = False,
) -> dict[str, Any]:
    """Single-process SAM3 CUDA worker for Stage 1 (garment ref), Stage 2 (wearer track), and Stage 3 (anatomical excludes)."""
    _ensure_temp()
    sam_dir = work_dir / "sam3_v3"
    sam_dir.mkdir(parents=True, exist_ok=True)
    clean_ref_png = sam_dir / "clean_garment_ref.png"
    meta_json = sam_dir / "sam3_v3_meta.json"
    person_npz = sam_dir / "person_completed.npz"
    preserve_npz = sam_dir / "preserve_union.npz"
    id_hh_npz = sam_dir / "identity_head_hair.npz"
    id_face_npz = sam_dir / "identity_face.npz"
    fg_prop_npz = sam_dir / "preserve_fg_props.npz"
    shield_npz = sam_dir / "other_actor_shield.npz"

    if (
        reuse_cache
        and clean_ref_png.is_file()
        and meta_json.is_file()
        and person_npz.is_file()
        and preserve_npz.is_file()
        and id_hh_npz.is_file()
        and id_face_npz.is_file()
        and fg_prop_npz.is_file()
        and shield_npz.is_file()
    ):
        print(f"[sam3-v3] Reusing cached Stage 1-3 outputs from {sam_dir}", flush=True)
        return {
            "clean_garment_ref": clean_ref_png,
            "person_masks": np.load(str(person_npz))["masks"],
            "preserve_masks": np.load(str(preserve_npz))["masks"],
            "id_head_hair": np.load(str(id_hh_npz))["masks"],
            "id_face": np.load(str(id_face_npz))["masks"],
            "fg_props": np.load(str(fg_prop_npz))["masks"],
            "shield_masks": np.load(str(shield_npz))["masks"],
            "meta": json.loads(meta_json.read_text(encoding="utf-8")),
        }

    h, w = src_frames[0].shape[:2]
    n_total = len(src_frames)
    sc = min(w, h) / 480.0
    shots_dir = sam_dir / "shot_clips"
    shots_dir.mkdir(parents=True, exist_ok=True)

    shot_items: list[dict[str, Any]] = []
    for j, (s0, s1) in enumerate(shots):
        nf = s1 - s0 + 1
        clip_mp4 = shots_dir / f"shot_{j:02d}_f{s0:03d}_{s1:03d}.mp4"
        pm_file = shots_dir / f"shot_{j:02d}_pm.npz"
        if nf >= 3:
            if not clip_mp4.is_file():
                _write_frames_mp4(src_frames[s0 : s1 + 1], clip_mp4, fps_str, crf=10)
            if precomputed_person_masks is not None:
                pm_shot = _cleanup_shot_masks(precomputed_person_masks[s0 : s1 + 1], h, w)
                np.savez_compressed(str(pm_file), masks=pm_shot)
            elif pm_file.is_file():
                pm_file.unlink()
        shot_items.append({
            "index": j,
            "start": s0,
            "end": s1,
            "frames": nf,
            "clip_mp4": str(clip_mp4) if nf >= 3 else "",
            "pm_npz": str(pm_file) if (nf >= 3 and precomputed_person_masks is not None) else "",
        })

    job = {
        "comfy_dir": str(DEFAULT_COMFY_DIR),
        "sam3_ckpt": str(DEFAULT_SAM3_PT),
        "reference_image": str(reference_image),
        "clean_garment_ref": str(clean_ref_png),
        "ref_prompts": DEFAULT_REF_SEG_PROMPTS,
        "fallback_garment_prompts": DEFAULT_FALLBACK_GARMENT_PROMPTS,
        "track_text": track_text.strip() or "person",
        "exclude_prompts": exclude_prompts,
        "exclude_roles": {p: _classify_exclude_role(p) for p in exclude_prompts},
        "score_threshold": float(score_threshold),
        "ambient_luma": float(ambient_luma),
        "video_p99_luma": float(video_p99_luma),
        "width": w,
        "height": h,
        "total_frames": n_total,
        "scale": sc,
        "has_precomputed_masks": precomputed_person_masks is not None,
        "person_npz": str(person_npz),
        "preserve_npz": str(preserve_npz),
        "id_hh_npz": str(id_hh_npz),
        "id_face_npz": str(id_face_npz),
        "fg_prop_npz": str(fg_prop_npz),
        "shield_npz": str(shield_npz),
        # Add `raw_oids_cache` and `raw_oids_debug_jpg` to job JSON
        "raw_oids_dir": str(sam_dir / "raw_oids"),
        "raw_oids_debug_jpg": str(sam_dir / "stage2_raw_oids_debug.jpg"),
        "meta_json": str(meta_json),
        "shots": shot_items,
    }
    job_path = sam_dir / "sam3_v3_job.json"
    job_path.write_text(json.dumps(job, indent=2, ensure_ascii=False), encoding="utf-8")

    worker_py = sam_dir / "_sam3_v3_worker.py"
    worker_py.write_text(r'''
import json, os, sys
from pathlib import Path
for _k in ("TEMP", "TMP", "TMPDIR"):
    os.environ[_k] = r"V:\Tela_Cache\tmp"

import cv2
import numpy as np
from PIL import Image
from scipy import ndimage
import torch

job = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
comfy_dir = Path(job["comfy_dir"])
easy_dir = comfy_dir / "custom_nodes" / "comfyui-easy-sam3"
for p in (comfy_dir, comfy_dir / "custom_nodes", easy_dir):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
from sam3.model_builder import build_sam3_video_predictor  # type: ignore

W, H = int(job["width"]), int(job["height"])
N_TOT = int(job["total_frames"])
SC = float(job["scale"])

def _soft_knee_bgr(img_bgr, knee_start=188.0, ceiling=218.0):
    ycrcb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2YCrCb).astype(np.float32)
    y = ycrcb[:, :, 0]
    above = y > knee_start
    if np.any(above):
        t = np.clip((y[above] - knee_start) / max(1.0, 255.0 - knee_start), 0.0, 1.0)
        y[above] = knee_start + (ceiling - knee_start) * (1.0 - (1.0 - t) ** 1.65)
        ycrcb[:, :, 0] = np.clip(y, 0.0, 255.0)
    return cv2.cvtColor(np.round(ycrcb).astype(np.uint8), cv2.COLOR_YCrCb2BGR)

def _extract_oid_masks(outputs_per_frame, num_f, h, w):
    """Return {oid: uint8[num_f, h, w]} keeping instance IDs separated."""
    by_oid = {}
    for fi, out in outputs_per_frame.items():
        if fi < 0 or fi >= num_f:
            continue
        masks = out.get("out_binary_masks", None)
        if masks is None or len(masks) == 0:
            continue
        arr = masks.detach().cpu().numpy() if hasattr(masks, "detach") else np.asarray(masks)
        if arr.ndim == 4:
            arr = arr[:, 0]
        if arr.ndim == 2:
            arr = arr[None]
        oids_raw = out.get("out_obj_ids", None)
        if oids_raw is None:
            oids = list(range(arr.shape[0]))
        else:
            o_np = oids_raw.detach().cpu().numpy() if hasattr(oids_raw, "detach") else np.asarray(oids_raw)
            oids = [int(x) for x in o_np.reshape(-1)]
        for k in range(arr.shape[0]):
            oid = oids[k] if k < len(oids) else k
            m = (arr[k] > 0.5).astype(np.uint8) * 255
            if m.shape != (h, w):
                m = cv2.resize(m, (w, h), interpolation=cv2.INTER_NEAREST)
            if oid not in by_oid:
                by_oid[oid] = np.zeros((num_f, h, w), dtype=np.uint8)
            by_oid[oid][fi] = np.maximum(by_oid[oid][fi], m)
    return by_oid

def _union_oid_masks(by_oid, num_f, h, w):
    u = np.zeros((num_f, h, w), dtype=np.uint8)
    for arr in by_oid.values():
        u = np.maximum(u, arr)
    return u

def _run_track_prompt(predictor, pil_frames, prompt_text, score_thr, try_anchors=(0.5, 0.2, 0.8)):
    if hasattr(predictor.model, "score_threshold_detection"):
        predictor.model.score_threshold_detection = float(score_thr)
    num_f = len(pil_frames)
    w, h = pil_frames[0].size
    best_by_oid = {}
    best_cov = -1.0
    tried = set()
    for frac in try_anchors:
        anchor = max(0, min(num_f - 1, int(round((num_f - 1) * frac))))
        if anchor in tried:
            continue
        tried.add(anchor)
        resp = predictor.handle_request(request=dict(type="start_session", resource_path=pil_frames))
        sid = resp["session_id"]
        try:
            out0 = predictor.handle_request(request=dict(type="add_prompt", session_id=sid, frame_index=anchor, text=prompt_text))
            outputs = {anchor: out0.get("outputs", {})}
            for p_out in predictor.handle_stream_request(request=dict(type="propagate_in_video", session_id=sid, propagation_direction="both", start_frame_index=anchor, max_frame_num_to_track=None)):
                outputs[int(p_out["frame_index"])] = p_out.get("outputs", {})
            by_oid = _extract_oid_masks(outputs, num_f, h, w)
            u = _union_oid_masks(by_oid, num_f, h, w)
            cov = float(np.sum((u > 127).sum(axis=(1, 2)) > 0)) / max(1.0, float(num_f))
            if cov > best_cov:
                best_cov = cov
                best_by_oid = by_oid
            if cov >= 0.30:
                break
        finally:
            predictor.handle_request(request=dict(type="close_session", session_id=sid))
    return best_by_oid, best_cov

def _complete_torso(pm_u8, sc):
    k_sz = max(5, int(round(11 * sc)) | 1)
    k_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_sz, k_sz))
    out = np.zeros_like(pm_u8)
    for i in range(pm_u8.shape[0]):
        b = pm_u8[i] > 127
        if not np.any(b):
            continue
        c = cv2.morphologyEx(b.astype(np.uint8) * 255, cv2.MORPH_CLOSE, k_close) > 127
        out[i] = ndimage.binary_fill_holes(c).astype(np.uint8) * 255
    return out

def _torso_signature(frames_bgr, mask_u8):
    """Build universal CIELab + HSV + luminance-distribution signature inside torso (25%-78% Y, 15%-85% X)."""
    lab_acc = np.zeros((8, 8, 8), dtype=np.float32)
    l_acc = np.zeros((16,), dtype=np.float32)
    hs_acc = np.zeros((16, 16), dtype=np.float32)
    stats_rows = []
    areas = []
    n_det = 0
    for i in range(mask_u8.shape[0]):
        m = mask_u8[i] > 127
        area = int(m.sum())
        if area < 400:
            continue
        n_det += 1
        areas.append(area)
        ys, xs = np.where(m)
        y0, y1 = int(ys.min()), int(ys.max())
        x0, x1 = int(xs.min()), int(xs.max())
        ty0 = y0 + int((y1 - y0) * 0.25)
        ty1 = max(ty0 + 4, y0 + int((y1 - y0) * 0.78))
        tx0 = x0 + int((x1 - x0) * 0.15)
        tx1 = max(tx0 + 4, x0 + int((x1 - x0) * 0.85))
        tm = np.zeros_like(m)
        tm[ty0:ty1, tx0:tx1] = m[ty0:ty1, tx0:tx1]
        if int(tm.sum()) < 200:
            tm = m
        tm_u8 = tm.astype(np.uint8) * 255
        lab = cv2.cvtColor(frames_bgr[i], cv2.COLOR_BGR2LAB)
        hsv = cv2.cvtColor(frames_bgr[i], cv2.COLOR_BGR2HSV)
        ycc = cv2.cvtColor(frames_bgr[i], cv2.COLOR_BGR2YCrCb)
        lab_acc += cv2.calcHist([lab], [0, 1, 2], tm_u8, [8, 8, 8], [0, 256, 0, 256, 0, 256])
        hs_acc += cv2.calcHist([hsv], [0, 1], tm_u8, [16, 16], [0, 180, 0, 256])
        l_acc += cv2.calcHist([ycc], [0], tm_u8, [16], [0, 256]).reshape(-1)
        y_px = ycc[:, :, 0][tm]
        s_px = hsv[:, :, 1][tm]
        a_px = lab[:, :, 1][tm]
        b_px = lab[:, :, 2][tm]
        stats_rows.append((
            float(np.percentile(y_px, 10)),
            float(np.percentile(y_px, 25)),
            float(np.median(y_px)),
            float(np.percentile(y_px, 75)),
            float(np.percentile(y_px, 90)),
            float(np.median(s_px)),
            float(np.median(a_px)),
            float(np.median(b_px)),
        ))
    if n_det == 0:
        return None
    if lab_acc.sum() > 0:
        lab_acc /= lab_acc.sum()
    if hs_acc.sum() > 0:
        hs_acc /= hs_acc.sum()
    if l_acc.sum() > 0:
        l_acc /= l_acc.sum()
    rv = np.array(stats_rows, dtype=np.float32)
    p10, p25, p50, p75, p90, s_med, a_med, b_med = [float(np.median(rv[:, k])) for k in range(8)]
    return {
        "lab": lab_acc.reshape(-1),
        "hs": hs_acc,
        "lh": l_acc,
        "p10": p10,
        "p25": p25,
        "p50": p50,
        "p75": p75,
        "p90": p90,
        "spread": p90 - p10,
        "s_med": s_med,
        "a_med": a_med,
        "b_med": b_med,
        "det_frames": n_det,
        "med_area": float(np.median(areas)),
    }

def _sig_similarity(a, b):
    if a is None or b is None:
        return 0.0
    # Cosine/Bhattacharyya style affinity in CIELab + chroma/luma distribution (tolerant to smoke haze!)
    ab_dist = float(np.hypot(a["a_med"] - b["a_med"], a["b_med"] - b["b_med"]))
    lab_bc = float(np.sum(np.sqrt(np.maximum(0.0, a["lab"] * b["lab"]))))
    hs_bc = float(np.sum(np.sqrt(np.maximum(0.0, a["hs"] * b["hs"]))))
    lh_bc = float(np.sum(np.sqrt(np.maximum(0.0, a["lh"] * b["lh"]))))
    p25_diff = abs(a["p25"] - b["p25"])
    p50_diff = abs(a["p50"] - b["p50"])
    p90_diff = abs(a["p90"] - b["p90"])
    spread_diff = abs(a["spread"] - b["spread"])
    s_diff = abs(a["s_med"] - b["s_med"])
    # Penalize strong garment-palette shifts (e.g. dark jacket vs bright grey/white shirt) softly so smoke never breaks a true match
    pen = (
        min(0.35, max(0.0, (p25_diff - 22.0) / 70.0))
        + min(0.35, max(0.0, (p50_diff - 28.0) / 75.0))
        + min(0.35, max(0.0, (p90_diff - 45.0) / 85.0))
        + min(0.25, max(0.0, (spread_diff - 45.0) / 110.0))
        + min(0.25, max(0.0, (ab_dist - 8.0) / 24.0))
        + min(0.20, max(0.0, (s_diff - 35.0) / 80.0))
    )
    return 0.40 * lab_bc + 0.30 * hs_bc + 0.30 * lh_bc - pen

def _sig_core_stats(a, b):
    if a is None or b is None:
        return 0.0, 0.0, 255.0, 255.0
    hs_bc = float(np.sum(np.sqrt(np.maximum(0.0, a["hs"] * b["hs"]))))
    lh_bc = float(np.sum(np.sqrt(np.maximum(0.0, a["lh"] * b["lh"]))))
    return hs_bc, lh_bc, abs(a["p25"] - b["p25"]), abs(a["p50"] - b["p50"])

print("[sam3-v3] Loading SAM3 predictor once for Stages 1-3...", flush=True)
predictor = build_sam3_video_predictor(checkpoint_path=job["sam3_ckpt"], gpus_to_use=None)
predictor.model.to(torch.device("cuda"))

# ── Stage 1: Clean garment reference (remove bright studio backdrop -> neutral mid-grey) ──
ref_bgr = cv2.imread(job["reference_image"], cv2.IMREAD_COLOR)
if ref_bgr is None:
    raise RuntimeError(f"Could not read reference_image: {job['reference_image']}")
rh, rw = ref_bgr.shape[:2]
ref_pil = Image.fromarray(cv2.cvtColor(ref_bgr, cv2.COLOR_BGR2RGB))
l_bg = int(np.clip(round(job["ambient_luma"]), 88, 124))
ref_mask = np.zeros((rh, rw), dtype=bool)
with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
    if hasattr(predictor.model, "score_threshold_detection"):
        predictor.model.score_threshold_detection = 0.20
    resp = predictor.handle_request(request=dict(type="start_session", resource_path=[ref_pil]))
    sid = resp["session_id"]
    try:
        for pr in job["ref_prompts"]:
            out0 = predictor.handle_request(request=dict(type="add_prompt", session_id=sid, frame_index=0, text=pr))
            outputs = {0: out0.get("outputs", {})}
            u = _union_oid_masks(_extract_oid_masks(outputs, 1, rh, rw), 1, rh, rw)[0] > 127
            # Ignore degenerate whole-image masks (>92% of image)
            frac = float(u.mean())
            if 0.03 <= frac <= 0.92:
                ref_mask |= u
    finally:
        predictor.handle_request(request=dict(type="close_session", session_id=sid))

# Check corner backdrop uniformity for flood-rejection
c_sz = max(4, min(rh, rw) // 25)
corners = np.concatenate([
    ref_bgr[:c_sz, :c_sz].reshape(-1, 3),
    ref_bgr[:c_sz, -c_sz:].reshape(-1, 3),
    ref_bgr[-c_sz:, :c_sz].reshape(-1, 3),
    ref_bgr[-c_sz:, -c_sz:].reshape(-1, 3),
], axis=0).astype(np.float32)
corner_med = np.median(corners, axis=0)
corner_std = float(np.mean(np.std(corners, axis=0)))
border_uniform = corner_std < 18.0
if not np.any(ref_mask) and border_uniform:
    ref_mask = np.linalg.norm(ref_bgr.astype(np.float32) - corner_med[None, None, :], axis=2) >= 22.0

# Keep largest foreground component(s) and fill holes so white cravat/waistcoat/buttons remain intact
ref_mask = ndimage.binary_fill_holes(ref_mask)
if border_uniform:
    dist_bg = np.max(np.abs(ref_bgr.astype(np.float32) - corner_med[None, None, :]), axis=2)
    is_bg_color = dist_bg < 24.0
    bg_seed = np.zeros((rh, rw), dtype=bool)
    bg_seed[0, :] = is_bg_color[0, :]
    bg_seed[-1, :] = is_bg_color[-1, :]
    bg_seed[:, 0] = is_bg_color[:, 0]
    bg_seed[:, -1] = is_bg_color[:, -1]
    lbl_bg, n_bg = ndimage.label(is_bg_color)
    conn_labels = np.unique(lbl_bg[bg_seed])
    conn_labels = conn_labels[conn_labels > 0]
    if len(conn_labels) > 0:
        conn_bg = np.isin(lbl_bg, conn_labels)
        ref_mask = ref_mask & (~conn_bg)
ref_mask = ndimage.binary_fill_holes(ref_mask)
lbl_fg, n_fg = ndimage.label(ref_mask)
if n_fg > 1:
    sizes = np.bincount(lbl_fg.ravel())[1:]
    keep_fg = [i + 1 for i, s in enumerate(sizes) if s >= 0.04 * sizes.max()]
    ref_mask = np.isin(lbl_fg, keep_fg)
# Clean edge matte (1.5 px AA) onto neutral mid-grey canvas
alpha_ref = cv2.GaussianBlur(ref_mask.astype(np.float32), (0, 0), sigmaX=1.2)
alpha_ref = np.clip((alpha_ref - 0.15) / 0.70, 0.0, 1.0)
fg_ycc = cv2.cvtColor(ref_bgr, cv2.COLOR_BGR2YCrCb)
fg_p99 = float(np.percentile(fg_ycc[:, :, 0][ref_mask], 99)) if np.any(ref_mask) else 255.0
knee_applied = False
ref_work = ref_bgr.copy()
if job["video_p99_luma"] < 215.0 and fg_p99 > 230.0:
    ref_work = _soft_knee_bgr(ref_work, knee_start=188.0, ceiling=218.0)
    knee_applied = True
canvas = np.full_like(ref_work, l_bg, dtype=np.float32)
a3 = alpha_ref[..., None]
comp_ref = np.clip(np.round(ref_work.astype(np.float32) * a3 + canvas * (1.0 - a3)), 0, 255).astype(np.uint8)
ys, xs = np.where(ref_mask)
if len(xs) >= 100:
    x0, x1 = int(xs.min()), int(xs.max())
    y0, y1 = int(ys.min()), int(ys.max())
    bw, bh = max(1, x1 - x0), max(1, y1 - y0)
    px = max(8, int(round(bw * 0.08)))
    py = max(8, int(round(bh * 0.08)))
    # Build padded neutral-grey crop even if garment touches original border
    out_w, out_h = bw + 2 * px, bh + 2 * py
    out_ref = np.full((out_h, out_w, 3), l_bg, dtype=np.uint8)
    sx0, sx1 = max(0, x0), min(rw, x1 + 1)
    sy0, sy1 = max(0, y0), min(rh, y1 + 1)
    out_ref[py : py + (sy1 - sy0), px : px + (sx1 - sx0)] = comp_ref[sy0:sy1, sx0:sx1]
else:
    out_ref = comp_ref
cv2.imwrite(job["clean_garment_ref"], out_ref)
print(f"[sam3-v3] Stage 1 clean_garment_ref: fg_frac={float(ref_mask.mean()):.3f} L_bg={l_bg} border_uniform={border_uniform} corner_std={corner_std:.1f} fg_p99={fg_p99:.1f} knee={knee_applied} -> {out_ref.shape[1]}x{out_ref.shape[0]}", flush=True)

# ── Load all shot frames once ──
def _load_clip_frames(clip_mp4):
    cap = cv2.VideoCapture(clip_mp4)
    bgrs, pils = [], []
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        bgrs.append(fr)
        pils.append(Image.fromarray(cv2.cvtColor(fr, cv2.COLOR_BGR2RGB)))
    cap.release()
    return bgrs, pils

person_all = np.zeros((N_TOT, H, W), dtype=np.uint8)
preserve_all = np.zeros((N_TOT, H, W), dtype=np.uint8)
id_hh_all = np.zeros((N_TOT, H, W), dtype=np.uint8)
id_face_all = np.zeros((N_TOT, H, W), dtype=np.uint8)
fg_prop_all = np.zeros((N_TOT, H, W), dtype=np.uint8)
shield_all = np.zeros((N_TOT, H, W), dtype=np.uint8)
shot_meta = []

# ── Stage 2: Per-shot wearer tracking & distractor rejection ──
with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
    if job["has_precomputed_masks"]:
        for sh in job["shots"]:
            if not sh["pm_npz"] or not Path(sh["pm_npz"]).is_file():
                shot_meta.append({"index": sh["index"], "start": sh["start"], "end": sh["end"], "frames": sh["frames"], "active": False, "track_src": "precomputed_empty"})
                continue
            pm_raw = np.load(sh["pm_npz"])["masks"]
            pm_comp = _complete_torso(pm_raw, SC)
            det_f = int(((pm_comp > 127).sum(axis=(1, 2)) > 0).sum())
            if det_f > 0:
                person_all[sh["start"] : sh["end"] + 1] = pm_comp
            shot_meta.append({"index": sh["index"], "start": sh["start"], "end": sh["end"], "frames": sh["frames"], "active": det_f > 0, "det_frames": det_f, "track_src": "precomputed"})
    else:
        # First pass: track `track_text` per shot keeping separate object IDs (+ cache & debug sheet!)
        raw_oids_dir = Path(job["raw_oids_dir"])
        raw_oids_dir.mkdir(parents=True, exist_ok=True)
        debug_tiles = []
        raw_shot_candidates = {}
        for sh in job["shots"]:
            if sh["frames"] < 3 or not sh["clip_mp4"]:
                raw_shot_candidates[sh["index"]] = {}
                continue
            bgrs, pils = _load_clip_frames(sh["clip_mp4"])
            cache_npz = raw_oids_dir / f"shot_{sh['index']:02d}.npz"
            if cache_npz.is_file():
                d = np.load(str(cache_npz))
                by_oid = {int(k.split("_")[1]): d[k] for k in d.files if k.startswith("oid_")}
            else:
                by_oid, _ = _run_track_prompt(predictor, pils, job["track_text"], job["score_threshold"], try_anchors=(0.5, 0.2, 0.8))
                if by_oid:
                    np.savez_compressed(str(cache_npz), **{f"oid_{oid}": arr for oid, arr in by_oid.items()})
                else:
                    np.savez_compressed(str(cache_npz), empty=np.zeros((1,), dtype=np.uint8))
            min_a = max(600, int(0.004 * H * W))
            cands = {}
            mid_fi = len(bgrs) // 2
            vis_mid = bgrs[mid_fi].copy()
            oid_colors = [(0, 255, 0), (0, 128, 255), (255, 0, 255), (255, 255, 0)]
            for idx_o, (oid, arr) in enumerate(sorted(by_oid.items())):
                sig = _torso_signature(bgrs, arr)
                if sig is None or sig["det_frames"] < 2 or sig["med_area"] < min_a:
                    continue
                cands[oid] = {"masks": arr, "sig": sig, "cov": float(sig["det_frames"]) / max(1.0, float(sh["frames"]))}
                col = oid_colors[idx_o % len(oid_colors)]
                # pick best non-empty frame for tile visualization
                f_areas = (arr > 127).sum(axis=(1, 2))
                best_f = int(np.argmax(f_areas))
                if f_areas[best_f] > 0:
                    cnt, _ = cv2.findContours((arr[best_f] > 127).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                    if best_f == mid_fi:
                        cv2.drawContours(vis_mid, cnt, -1, col, 2)
                    else:
                        cv2.drawContours(vis_mid, cnt, -1, col, 1)
            raw_shot_candidates[sh["index"]] = cands
            lbl = f"s{sh['index']:02d} f{sh['start']:03d}..{sh['end']:03d} ({sh['frames']}f) n={len(cands)}"
            cv2.rectangle(vis_mid, (4, 4), (min(W - 4, 340), 26), (0, 0, 0), -1)
            cv2.putText(vis_mid, lbl, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (140, 255, 160), 1, cv2.LINE_AA)
            debug_tiles.append(cv2.resize(vis_mid, (320, 240), interpolation=cv2.INTER_AREA))
            print(
                f"[sam3-v3] Stage 2 raw shot {sh['index']:02d} f{sh['start']:03d}..f{sh['end']:03d} ({sh['frames']}f) "
                f"oids={[(o, c['sig']['det_frames'], int(c['sig']['med_area']), round(c['sig']['p50'],1), round(c['sig']['spread'],1), round(c['sig']['s_med'],1), round(c['sig']['a_med'],1), round(c['sig']['b_med'],1)) for o, c in cands.items()]}",
                flush=True,
            )
        if debug_tiles:
            while len(debug_tiles) % 4 != 0:
                debug_tiles.append(np.zeros_like(debug_tiles[0]))
            rows = [np.hstack(debug_tiles[k : k + 4]) for k in range(0, len(debug_tiles), 4)]
            cv2.imwrite(job["raw_oids_debug_jpg"], np.vstack(rows), [int(cv2.IMWRITE_JPEG_QUALITY), 90])

        # Pick anchor target-wearer signature from strongest dominant candidate across shots
        anchor_shot_idx = None
        anchor_oid = None
        anchor_score = -1.0
        for sh in job["shots"]:
            cands = raw_shot_candidates[sh["index"]]
            for oid, info in cands.items():
                dur_w = min(1.0, sh["frames"] / 24.0)
                area_w = min(1.0, info["sig"]["med_area"] / (0.28 * H * W))
                sc_a = info["cov"] * (0.4 + 0.6 * dur_w) * (0.35 + 0.65 * area_w)
                if sc_a > anchor_score:
                    anchor_score = sc_a
                    anchor_shot_idx = sh["index"]
                    anchor_oid = oid

        target_sigs = []
        distractor_sigs = []
        if anchor_shot_idx is not None:
            anchor_info = raw_shot_candidates[anchor_shot_idx][anchor_oid]
            target_sigs.append(anchor_info["sig"])
            # Only record a co-occurring FULL-SIZE other person as distractor (never let a tiny arm/gun sliver steal the target label!)
            for sh in job["shots"]:
                cands = raw_shot_candidates[sh["index"]]
                if len(cands) < 2:
                    continue
                max_area = max(inf["sig"]["med_area"] for inf in cands.values())
                big_cands = {o: inf for o, inf in cands.items() if inf["sig"]["med_area"] >= 0.45 * max_area and inf["cov"] >= 0.50}
                if len(big_cands) < 2:
                    continue
                best_oid, best_sim = None, -9.0
                for oid, info in big_cands.items():
                    sim = _sig_similarity(info["sig"], target_sigs[0])
                    if sim > best_sim:
                        best_sim = sim
                        best_oid = oid
                if best_oid is not None and best_sim >= 0.30:
                    t_m = big_cands[best_oid]["masks"] > 127
                    for oid, info in big_cands.items():
                        if oid == best_oid:
                            continue
                        d_m = info["masks"] > 127
                        both_f = (t_m.sum(axis=(1, 2)) > 0) & (d_m.sum(axis=(1, 2)) > 0)
                        if int(both_f.sum()) >= 2:
                            inter = int((t_m[both_f] & d_m[both_f]).sum())
                            union = max(1, int((t_m[both_f] | d_m[both_f]).sum()))
                            if inter / float(union) < 0.25 and _sig_similarity(info["sig"], target_sigs[0]) < best_sim - 0.10:
                                distractor_sigs.append(info["sig"])
                                print(f"[sam3-v3] Recorded distractor signature from shot {sh['index']:02d} oid={oid} p50={info['sig']['p50']:.1f} spread={info['sig']['spread']:.1f} s={info['sig']['s_med']:.1f} area={int(info['sig']['med_area'])}", flush=True)
            print(f"[sam3-v3] Anchor target: shot={anchor_shot_idx:02d} oid={anchor_oid} p25={target_sigs[0]['p25']:.1f} p50={target_sigs[0]['p50']:.1f} p90={target_sigs[0]['p90']:.1f} spread={target_sigs[0]['spread']:.1f} s={target_sigs[0]['s_med']:.1f} (distractors={len(distractor_sigs)})", flush=True)

        # Evaluate each shot against target vs distractor appearance signatures (favoring full-body dominant candidates over small prop slivers)
        for sh in job["shots"]:
            s0, s1 = sh["start"], sh["end"]
            cands = raw_shot_candidates[sh["index"]]
            chosen_oid = None
            chosen_reason = "no_detection"
            chosen_sim_t, chosen_sim_d = 0.0, 0.0
            if target_sigs and cands:
                max_area = max(inf["sig"]["med_area"] for inf in cands.values())
                best_oid, best_sim_t, best_sim_d, best_rank = None, -9.0, -9.0, -9.0
                for oid, info in cands.items():
                    sim_t = max(_sig_similarity(info["sig"], ts) for ts in target_sigs)
                    sim_d = max((_sig_similarity(info["sig"], ds) for ds in distractor_sigs), default=-1.0)
                    # Penalize tiny sliver masks (<35% of largest person mask in same shot) so a gun/forearm never outranks the wearer
                    area_ratio = info["sig"]["med_area"] / max(1.0, max_area)
                    rank = sim_t - (0.45 if area_ratio < 0.35 else 0.0)
                    if rank > best_rank:
                        best_rank = rank
                        best_sim_t = sim_t
                        best_sim_d = sim_d
                        best_oid = oid
                best_info = cands[best_oid]
                hs_bc, lh_bc, p25_d, p50_d = _sig_core_stats(best_info["sig"], target_sigs[0])
                p90_d = abs(best_info["sig"]["p90"] - target_sigs[0]["p90"])
                ab_d = float(np.hypot(best_info["sig"]["a_med"] - target_sigs[0]["a_med"], best_info["sig"]["b_med"] - target_sigs[0]["b_med"]))
                is_anchor = (sh["index"] == anchor_shot_idx and best_oid == anchor_oid)
                if is_anchor:
                    chosen_oid, chosen_reason = best_oid, "anchor_target"
                elif distractor_sigs and best_sim_d > best_sim_t + 0.05:
                    chosen_reason = f"rejected_distractor(sim_t={best_sim_t:.2f}<sim_d={best_sim_d:.2f})"
                elif best_sim_t >= 0.55 and p25_d <= 36.0 and p50_d <= 48.0 and p90_d <= 75.0 and ab_d <= 18.0:
                    chosen_oid, chosen_reason = best_oid, f"matched_target(sim_t={best_sim_t:.2f},sim_d={best_sim_d:.2f},hs={hs_bc:.2f},lh={lh_bc:.2f},p50d={p50_d:.1f},ab={ab_d:.1f})"
                else:
                    chosen_reason = f"rejected_appearance(sim_t={best_sim_t:.2f},sim_d={best_sim_d:.2f},p25d={p25_d:.1f},p50d={p50_d:.1f},p90d={p90_d:.1f},ab={ab_d:.1f})"
                chosen_sim_t, chosen_sim_d = best_sim_t, best_sim_d
                print(f"[sam3-v3] Stage 2 eval shot {sh['index']:02d} f{s0:03d}..f{s1:03d} best_oid={best_oid} -> {chosen_reason}", flush=True)

            if chosen_oid is not None:
                pm_comp = _complete_torso(cands[chosen_oid]["masks"], SC)
                person_all[s0 : s1 + 1] = pm_comp
                # Shield all co-occurring distinct actors in this shot
                for oid, info in cands.items():
                    if oid != chosen_oid:
                        inter = int(((info["masks"] > 127) & (pm_comp > 127)).sum())
                        union = max(1, int(((info["masks"] > 127) | (pm_comp > 127)).sum()))
                        if inter / float(union) < 0.25:
                            shield_all[s0 : s1 + 1] = np.maximum(shield_all[s0 : s1 + 1], info["masks"])
                det_f = int(((pm_comp > 127).sum(axis=(1, 2)) > 0).sum())
                shot_meta.append({"index": sh["index"], "start": s0, "end": s1, "frames": sh["frames"], "active": True, "det_frames": det_f, "track_src": f"primary:{chosen_reason}", "sim_target": round(chosen_sim_t, 3), "sim_distractor": round(chosen_sim_d, 3)})
                # Add high-confidence clean match to target signature pool for better multi-angle recall
                if chosen_sim_t >= 0.55 and len(target_sigs) < 4:
                    target_sigs.append(cands[chosen_oid]["sig"])
            elif sh["frames"] >= 3 and sh["clip_mp4"] and target_sigs and not cands:
                # Close-up fallback ONLY when primary `track_text` returned 0 objects (e.g. faceless chest close-up)
                bgrs, pils = _load_clip_frames(sh["clip_mp4"])
                fb_union_oid = {}
                for fp_txt in job["fallback_garment_prompts"]:
                    by_o, _ = _run_track_prompt(predictor, pils, fp_txt, 0.20, try_anchors=(0.5,))
                    for oid, arr in by_o.items():
                        fb_union_oid[f"{fp_txt}:{oid}"] = arr
                fb_best = np.zeros((sh["frames"], H, W), dtype=np.uint8)
                for k, arr in fb_union_oid.items():
                    fb_best = np.maximum(fb_best, arr)
                fb_sig = _torso_signature(bgrs, fb_best)
                hs_c, lh_c, p25_d, p50_d = _sig_core_stats(fb_sig, target_sigs[0])
                sim_t = _sig_similarity(fb_sig, target_sigs[0]) if fb_sig else -1.0
                sim_d = max((_sig_similarity(fb_sig, ds) for ds in distractor_sigs), default=-1.0) if fb_sig else -1.0
                area_frac = (fb_sig["med_area"] / float(H * W)) if fb_sig else 0.0
                if fb_sig is not None and area_frac >= 0.15 and hs_c >= 0.45 and p25_d <= 32.0 and sim_t > sim_d:
                    pm_comp = _complete_torso(fb_best, SC)
                    person_all[s0 : s1 + 1] = pm_comp
                    det_f = int(((pm_comp > 127).sum(axis=(1, 2)) > 0).sum())
                    shot_meta.append({"index": sh["index"], "start": s0, "end": s1, "frames": sh["frames"], "active": True, "det_frames": det_f, "track_src": f"closeup_fallback(area={area_frac:.2f},hs={hs_c:.2f},p25d={p25_d:.1f})", "sim_target": round(sim_t, 3), "sim_distractor": round(sim_d, 3)})
                    print(f"[sam3-v3] Stage 2 CLOSEUP FALLBACK ACCEPTED shot {sh['index']:02d} f{s0:03d}..f{s1:03d} area={area_frac:.2f} hs={hs_c:.2f} lh={lh_c:.2f} p25d={p25_d:.1f} p50d={p50_d:.1f}", flush=True)
                else:
                    shot_meta.append({"index": sh["index"], "start": s0, "end": s1, "frames": sh["frames"], "active": False, "det_frames": 0, "track_src": f"cutaway_after_fallback(area={area_frac:.2f},hs={hs_c:.2f},p25d={p25_d:.1f})"})
                    print(f"[sam3-v3] Stage 2 SHOT {sh['index']:02d} f{s0:03d}..f{s1:03d} -> EMPTY CUTAWAY (fallback rejected: area={area_frac:.2f} hs={hs_c:.2f} p25d={p25_d:.1f})", flush=True)
            else:
                shot_meta.append({"index": sh["index"], "start": s0, "end": s1, "frames": sh["frames"], "active": False, "det_frames": 0, "track_src": chosen_reason})
                print(f"[sam3-v3] Stage 2 SHOT {sh['index']:02d} f{s0:03d}..f{s1:03d} -> EMPTY CUTAWAY ({chosen_reason})", flush=True)

    # ── Stage 3: Anatomical Clothes-Only Exclude Masks (with Close-Up & Hand-Connectivity Guards) ──
    for meta in shot_meta:
        if not meta["active"]:
            meta["shot_class"] = "cutaway"
            meta["face_ratio"] = 0.0
            meta["head_hair_ratio"] = 0.0
            meta["exclude_stats"] = {}
            continue
        sh = job["shots"][meta["index"]]
        s0, s1 = sh["start"], sh["end"]
        nf = sh["frames"]
        pm_shot = person_all[s0 : s1 + 1]
        _, pils = _load_clip_frames(sh["clip_mp4"])
        med_pm_area = float(np.median([(pm_shot[i] > 127).sum() for i in range(nf)]))
        is_large_closeup = med_pm_area > 0.35 * H * W
        top_edge_limit = int(round(0.12 * H))

        raw_by_role = {"identity": {}, "hand": {}, "prop": {}}
        ex_stats = {}
        for pr in job["exclude_prompts"]:
            role = job["exclude_roles"].get(pr, "prop")
            pr_thr = 0.40 if role == "prop" else float(job["score_threshold"])
            by_o, _ = _run_track_prompt(predictor, pils, pr, pr_thr, try_anchors=(0.5,))
            u = _union_oid_masks(by_o, nf, H, W)
            # Restrict leak check to target person area (with small margin for hand/gun sticking out)
            cap = 0.40 if role == "identity" else (0.25 if role == "hand" else 0.35)
            dropped = 0
            for fi in range(nf):
                pm_f = pm_shot[fi] > 127
                pm_a = int(pm_f.sum())
                if pm_a >= 500:
                    ov = int((u[fi] > 127)[pm_f].sum())
                    if ov / float(pm_a) > cap:
                        u[fi] = 0
                        dropped += 1
            if dropped:
                valid = [fi for fi in range(nf) if int((u[fi] > 127).sum()) > 0]
                if valid:
                    for fi in range(nf):
                        if int((u[fi] > 127).sum()) == 0:
                            nearest = min(valid, key=lambda k: abs(k - fi))
                            u[fi] = u[nearest]
            raw_by_role[role][pr] = u
            ex_stats[pr] = {"role": role, "leak_dropped": dropped, "px_mean": int((u > 127).sum(axis=(1, 2)).mean())}

        # Determine meaningful face detection ratio (>=900 px / 0.3% frame area so tiny noise specks don't fake a frontal close-up)
        face_mask = raw_by_role["identity"].get("face", np.zeros((nf, H, W), dtype=np.uint8))
        min_face_px = max(900, int(0.003 * H * W))
        face_det_f = int(((face_mask > 127).sum(axis=(1, 2)) >= min_face_px).sum())
        face_ratio = float(face_det_f) / max(1.0, float(nf))

        # Faceless Close-Up Guard: if no real persistent face is visible in a large torso close-up, drop ALL identity masks
        # (including tiny false "face" specks, ammo pouches, gunsmoke puffs, dark collars mislabeled as "head"/"hair").
        if is_large_closeup and face_ratio < 0.25:
            for pr in list(raw_by_role["identity"].keys()):
                arr = raw_by_role["identity"][pr]
                dropped_px = int((arr > 127).sum())
                raw_by_role["identity"][pr] = np.zeros_like(arr)
                ex_stats[pr]["closeup_no_face_dropped_px"] = dropped_px
                ex_stats[pr]["px_mean"] = 0
            face_mask = np.zeros_like(face_mask)
            face_ratio = 0.0

        id_union = np.zeros((nf, H, W), dtype=np.uint8)
        for arr in raw_by_role["identity"].values():
            id_union = np.maximum(id_union, arr)
        hand_union = np.zeros((nf, H, W), dtype=np.uint8)
        for arr in raw_by_role["hand"].values():
            hand_union = np.maximum(hand_union, arr)

        # Universal Hand-Connectivity Filter for held props (tight 6px contact + drops disconnected worn pouches/holsters!)
        k_r = max(3, int(round(6 * SC)))
        k_hand = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_r * 2 + 1, k_r * 2 + 1))
        worn_union = np.zeros((nf, H, W), dtype=np.uint8)
        if raw_by_role["prop"] and is_large_closeup:
            for wp in ("ammo pouch", "bandolier", "holster"):
                w_o, _ = _run_track_prompt(predictor, pils, wp, 0.25, try_anchors=(0.5,))
                worn_union = np.maximum(worn_union, _union_oid_masks(w_o, nf, H, W))
        prop_union = np.zeros((nf, H, W), dtype=np.uint8)
        for pr, arr in raw_by_role["prop"].items():
            filt = np.zeros_like(arr)
            comp_dropped = 0
            for fi in range(nf):
                m = (arr[fi] > 127) & (worn_union[fi] <= 127)
                if not np.any(m):
                    continue
                hz = cv2.dilate((hand_union[fi] > 127).astype(np.uint8) * 255, k_hand, iterations=1) > 127
                if not np.any(hz):
                    h0_i, h1_i = max(0, fi - 2), min(nf, fi + 3)
                    hand_ref = np.any(hand_union[h0_i:h1_i] > 127, axis=0)
                    if not np.any(hand_ref):
                        filt[fi] = np.where(m, 255, 0).astype(np.uint8)
                        continue
                    hz = cv2.dilate(hand_ref.astype(np.uint8) * 255, k_hand, iterations=1) > 127
                lbl, n_c = ndimage.label(m)
                for c_i in range(1, n_c + 1):
                    cm = lbl == c_i
                    if np.any(cm & hz):
                        filt[fi][cm] = 255
                    else:
                        comp_dropped += 1
            # Fill brief prop dropouts (incl. 0-px dropouts from muzzle-flash/smoke occlusion or `worn` over-subtraction) aligned by hand centroid
            p_areas = np.array([int((filt[fi] > 127).sum()) for fi in range(nf)], dtype=np.float32)
            pos_areas = p_areas[p_areas > 200]
            if pos_areas.size >= 3:
                med_pa = float(np.median(pos_areas))
                good_idxs = [fi for fi in range(nf) if p_areas[fi] >= 0.60 * med_pa]
                if good_idxs:
                    for fi in range(nf):
                        if p_areas[fi] < 0.60 * med_pa:
                            nearest = min(good_idxs, key=lambda k: abs(k - fi))
                            src_m = filt[nearest]
                            hy_f, hx_f = np.where(hand_union[fi] > 127)
                            hy_n, hx_n = np.where(hand_union[nearest] > 127)
                            if len(hx_f) >= 50 and len(hx_n) >= 50:
                                dx = float(hx_f.mean() - hx_n.mean())
                                dy = float(hy_f.mean() - hy_n.mean())
                                M = np.float32([[1.0, 0.0, dx], [0.0, 1.0, dy]])
                                src_m = cv2.warpAffine(src_m, M, (W, H), flags=cv2.INTER_NEAREST, borderValue=0)
                            filt[fi] = np.maximum(filt[fi], src_m)
            prop_union = np.maximum(prop_union, filt)
            ex_stats[pr]["disconnected_dropped"] = comp_dropped
            ex_stats[pr]["px_mean_after_hand_filter"] = int((filt > 127).sum(axis=(1, 2)).mean())

        # Protect identity, hands, and hand-connected held props ONLY where near/inside the target actor
        # Role-separated v3.1: drop disconnected shoulder ovals from identity and block props from biting into head/neck.
        k_near = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(7, int(round(24 * SC)) * 2 + 1), max(7, int(round(24 * SC)) * 2 + 1)))
        k_hg_r = max(3, int(round(8 * SC)))
        k_hg = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_hg_r * 2 + 1, k_hg_r * 2 + 1))
        k_hc = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))

        hh_raw = np.zeros((nf, H, W), dtype=np.uint8)
        for pr, arr in raw_by_role["identity"].items():
            if pr.lower() != "face":
                hh_raw = np.maximum(hh_raw, arr)
        face_raw = raw_by_role["identity"].get("face", np.zeros((nf, H, W), dtype=np.uint8)).copy()

        id_hh_shot = np.zeros((nf, H, W), dtype=np.uint8)
        id_face_shot = np.zeros((nf, H, W), dtype=np.uint8)
        fg_prop_shot = np.zeros((nf, H, W), dtype=np.uint8)
        pres_shot = np.zeros((nf, H, W), dtype=np.uint8)
        id_blobs_dropped = 0
        prop_neck_clipped_px = 0
        for fi in range(nf):
            pm_f = pm_shot[fi] > 127
            pm_near = cv2.dilate(pm_f.astype(np.uint8) * 255, k_near, iterations=1) > 127
            hh_f = np.where((hh_raw[fi] > 127) & pm_near, 255, 0).astype(np.uint8)
            fc_f = np.where((face_raw[fi] > 127) & pm_near, 255, 0).astype(np.uint8)

            # Drop stray disconnected shoulder/background blobs from identity masks
            id_comb = (hh_f > 127) | (fc_f > 127)
            if np.any(id_comb) and np.any(pm_f):
                lbl_id, n_id = ndimage.label(id_comb)
                if n_id > 1:
                    pm_ys = np.where(pm_f)[0]
                    pm_y0, pm_y1 = int(pm_ys.min()), int(pm_ys.max())
                    pm_mid = pm_y0 + 0.50 * (pm_y1 - pm_y0)
                    pm_upper = pm_y0 + 0.65 * (pm_y1 - pm_y0)
                    comps = []
                    for c_i in range(1, n_id + 1):
                        cm = lbl_id == c_i
                        ys_c = np.where(cm)[0]
                        comps.append((c_i, int(cm.sum()), float(ys_c.mean())))
                    upper_comps = [c for c in comps if c[2] <= pm_upper]
                    main_c = max(upper_comps if upper_comps else comps, key=lambda c: c[1])
                    keep_ids = {main_c[0]}
                    for c_i, area_c, cy_c in comps:
                        if c_i != main_c[0] and area_c >= 0.35 * main_c[1] and cy_c < pm_mid:
                            keep_ids.add(c_i)
                    valid_id = np.isin(lbl_id, list(keep_ids))
                    id_blobs_dropped += max(0, n_id - len(keep_ids))
                    hh_f = np.where(valid_id & (hh_f > 127), 255, 0).astype(np.uint8)
                    fc_f = np.where(valid_id & (fc_f > 127), 255, 0).astype(np.uint8)

            # Block prop masks (gun/submachine gun) from encroaching into head/neck unless directly on a hand
            id_valid_b = (hh_f > 127) | (fc_f > 127)
            head_guard = cv2.dilate(id_valid_b.astype(np.uint8) * 255, k_hg, iterations=1) > 127
            hand_core = cv2.dilate((hand_union[fi] > 127).astype(np.uint8) * 255, k_hc, iterations=1) > 127
            p_raw_b = prop_union[fi] > 127
            p_clip_b = p_raw_b & head_guard & (~hand_core)
            if np.any(p_clip_b):
                prop_neck_clipped_px += int(p_clip_b.sum())
            p_clean_b = p_raw_b & (~p_clip_b)
            fg_b = ((hand_union[fi] > 127) | p_clean_b) & pm_near

            id_hh_shot[fi] = hh_f
            id_face_shot[fi] = fc_f
            fg_prop_shot[fi] = np.where(fg_b, 255, 0).astype(np.uint8)
            pres_shot[fi] = np.where(id_valid_b | fg_b, 255, 0).astype(np.uint8)

        id_hh_all[s0 : s1 + 1] = id_hh_shot
        id_face_all[s0 : s1 + 1] = id_face_shot
        fg_prop_all[s0 : s1 + 1] = fg_prop_shot
        preserve_all[s0 : s1 + 1] = pres_shot
        ex_stats["_v31_guards"] = {"id_blobs_dropped": id_blobs_dropped, "prop_neck_clipped_px": prop_neck_clipped_px}

        hh_union = np.zeros((nf, H, W), dtype=bool)
        for pr, arr in raw_by_role["identity"].items():
            if any(k in pr.lower() for k in ("head", "hair")):
                hh_union |= (arr > 127)
        hh_ratio = float(np.sum(hh_union.sum(axis=(1, 2)) > 200)) / max(1.0, float(nf))
        # Intersect head and face with target actor neighborhood so other foreground actors' heads don't skew frontal/rear classification
        head_arr = raw_by_role["identity"].get("head", np.zeros((nf, H, W), dtype=np.uint8))
        head_in = int(((head_arr > 127) & (pm_shot > 127)).sum())
        face_in = int(((face_mask > 127) & (pm_shot > 127)).sum())
        face_over_head = (float(face_in) / float(head_in)) if head_in >= 500 * nf else 0.0
        if is_large_closeup and face_ratio < 0.25:
            s_cls = "torso_closeup"
        elif face_ratio >= 0.15 and face_over_head >= 0.22:
            s_cls = "frontal"
        elif hh_ratio >= 0.20:
            s_cls = "rear"
        else:
            s_cls = "torso_closeup"
        meta["shot_class"] = s_cls
        meta["face_ratio"] = round(face_ratio, 3)
        meta["head_hair_ratio"] = round(hh_ratio, 3)
        meta["exclude_stats"] = ex_stats
        print(f"[sam3-v3] Stage 3 shot {meta['index']:02d} f{s0:03d}..f{s1:03d} class={s_cls} face_r={face_ratio:.2f} hh_r={hh_ratio:.2f} stats={ex_stats}", flush=True)

try:
    predictor.model.to("cpu")
    predictor.shutdown()
except Exception:
    pass
if torch.cuda.is_available():
    torch.cuda.empty_cache()

np.savez_compressed(job["person_npz"], masks=person_all)
np.savez_compressed(job["preserve_npz"], masks=preserve_all)
np.savez_compressed(job["id_hh_npz"], masks=id_hh_all)
np.savez_compressed(job["id_face_npz"], masks=id_face_all)
np.savez_compressed(job["fg_prop_npz"], masks=fg_prop_all)
np.savez_compressed(job["shield_npz"], masks=shield_all)
Path(job["meta_json"]).write_text(json.dumps({
    "l_bg": l_bg,
    "border_uniform": border_uniform,
    "corner_std": round(corner_std, 2),
    "fg_p99": round(fg_p99, 2),
    "knee_applied": knee_applied,
    "shots": shot_meta,
}, indent=2, ensure_ascii=False), encoding="utf-8")
print("[sam3-v3] ALL_DONE", flush=True)
''', encoding="utf-8")

    cuda_py = _resolve_cuda_py()
    proc = subprocess.run([str(cuda_py), "-B", "-u", "-X", "utf8", str(worker_py), str(job_path)], check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"SAM3 v3 worker failed (exit={proc.returncode})")

    return {
        "clean_garment_ref": clean_ref_png,
        "person_masks": np.load(str(person_npz))["masks"],
        "preserve_masks": np.load(str(preserve_npz))["masks"],
        "id_head_hair": np.load(str(id_hh_npz))["masks"],
        "id_face": np.load(str(id_face_npz))["masks"],
        "fg_props": np.load(str(fg_prop_npz))["masks"],
        "shield_masks": np.load(str(shield_npz))["masks"],
        "meta": json.loads(meta_json.read_text(encoding="utf-8")),
    }


def _build_asymmetric_garment_masks(
    person_masks: np.ndarray,
    id_head_hair: np.ndarray,
    id_face: np.ndarray,
    fg_props: np.ndarray,
    shield_masks: np.ndarray,
    shot_meta: list[dict[str, Any]],
    grow_px: int,
    feather_px: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Build v3.1 per-frame G_core, S_inner_gen, S_inner_comp, and A_garment with k=5 identity smoothing & collar recession."""
    n, h, w = person_masks.shape
    sc = min(w, h) / 480.0
    g_core_all = np.zeros((n, h, w), dtype=np.uint8)
    s_inner_gen_all = np.zeros((n, h, w), dtype=np.float32)
    s_inner_comp_all = np.zeros((n, h, w), dtype=np.float32)
    a_garment_all = np.zeros((n, h, w), dtype=np.float32)

    eff_g = max(2, int(round(grow_px * sc)))
    eff_f = max(2, int(round(feather_px * sc)))
    eff_sg = max(1, int(round(2 * sc)))
    eff_sf = max(2, int(round(4 * sc)))
    k_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    w5 = (0.10, 0.20, 0.40, 0.20, 0.10)

    def _torso_above_reach(torso_b: np.ndarray, pm_b: np.ndarray, recede_px: int, h_pad: int) -> np.ndarray:
        if recede_px <= 0:
            return np.zeros_like(torso_b)
        kh = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (h_pad * 2 + 1, 3))
        torso_h_dil = cv2.dilate(torso_b.astype(np.uint8) * 255, kh, iterations=1) > 127
        t_reach = np.zeros_like(torso_h_dil)
        for dy in range(1, min(recede_px, h - 1) + 1):
            t_reach[:-dy, :] |= torso_h_dil[dy:, :]
        return t_reach & pm_b

    def _blend_id_alpha(id_core_b: np.ndarray, carve_b: np.ndarray, collar_feather: int) -> np.ndarray:
        if not np.any(id_core_b):
            return np.zeros((h, w), dtype=np.float32)
        s_crown = sam3_cs.build_soft_alpha(
            id_core_b.astype(np.float32),
            grow_px=max(1, int(round(1 * sc))),
            feather_px=max(2, int(round(3 * sc))),
            rim_clamp_px=0, grow_shape="round", feather_mode="outward",
        )
        if not np.any(carve_b):
            return s_crown
        # True Euclidean ramp starting AT id_core_b boundary (prevents outward dilation undoing collar recession!)
        dist_out = cv2.distanceTransform((~id_core_b).astype(np.uint8), cv2.DIST_L2, 5)
        s_neck = np.clip(1.0 - dist_out / max(1.0, float(collar_feather)), 0.0, 1.0)
        k_cz = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (collar_feather * 2 + 5, collar_feather * 2 + 5))
        cz_dil = cv2.dilate(carve_b.astype(np.uint8) * 255, k_cz, iterations=1) > 127
        cz_w = cv2.GaussianBlur(cz_dil.astype(np.float32), (0, 0), sigmaX=max(2.0, 3.0 * sc))
        return np.clip(s_crown * (1.0 - cz_w) + s_neck * cz_w, 0.0, 1.0)

    for sm in shot_meta:
        if not sm.get("active"):
            continue
        s0, s1 = int(sm["start"]), int(sm["end"])
        nf = s1 - s0 + 1

        # 1) 5-frame Gaussian temporal smoothing of identity masks strictly inside shot boundaries
        hh_f32 = (id_head_hair[s0 : s1 + 1] > 127).astype(np.float32)
        fc_f32 = (id_face[s0 : s1 + 1] > 127).astype(np.float32)
        if nf >= 3:
            hh_s = np.zeros((nf, h, w), dtype=bool)
            fc_s = np.zeros((nf, h, w), dtype=bool)
            for off in range(nf):
                acc_h = np.zeros((h, w), dtype=np.float32)
                acc_f = np.zeros((h, w), dtype=np.float32)
                for k_off, wt in zip((-2, -1, 0, 1, 2), w5):
                    idx_k = min(nf - 1, max(0, off + k_off))
                    acc_h += wt * hh_f32[idx_k]
                    acc_f += wt * fc_f32[idx_k]
                hh_s[off] = acc_h >= 0.50
                fc_s[off] = acc_f >= 0.50
        else:
            hh_s = hh_f32 >= 0.50
            fc_s = fc_f32 >= 0.50

        # 2) Anatomical neck-collar recession (ONLY where id_full sits directly above torso pixels)
        id_core_gen_shot = np.zeros((nf, h, w), dtype=bool)
        s_id_gen_shot = np.zeros((nf, h, w), dtype=np.float32)
        s_id_comp_shot = np.zeros((nf, h, w), dtype=np.float32)
        raw_g = np.zeros((nf, h, w), dtype=np.uint8)

        for off in range(nf):
            fi = s0 + off
            pm_b = person_masks[fi] > 127
            sh_b = shield_masks[fi] > 127
            fp_b = fg_props[fi] > 127
            face_s = fc_s[off]
            id_full = hh_s[off] | face_s
            torso_only = pm_b & (~id_full) & (~sh_b)

            if np.any(id_full) and np.any(torso_only):
                ys_id, xs_id = np.where(id_full)
                head_h = max(16, int(ys_id.max() - ys_id.min() + 1))
                head_w = max(16, int(xs_id.max() - xs_id.min() + 1))
                recede_gen = int(np.clip(round(0.14 * head_h), 5, 13))
                recede_comp = int(np.clip(round(0.18 * head_h), 7, 16))
                collar_feather = int(np.clip(round(0.18 * head_h), 6, 14))
                h_pad = max(6, int(round(0.22 * head_w)))

                t_reach_gen = _torso_above_reach(torso_only, pm_b, recede_gen, h_pad)
                t_reach_comp = _torso_above_reach(torso_only, pm_b, recede_comp, h_pad)

                # Curved anatomical vital core: morphological erosion of id_full (eliminates rectangular L-steps on rear shots)
                ke_g = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (recede_gen * 2 + 1, recede_gen * 2 + 1))
                ke_c = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (recede_comp * 2 + 1, recede_comp * 2 + 1))
                vital_g = cv2.erode(id_full.astype(np.uint8) * 255, ke_g, iterations=1) > 127
                vital_c = cv2.erode(id_full.astype(np.uint8) * 255, ke_c, iterations=1) > 127
                if sm.get("shot_class") == "frontal" and int(face_s.sum()) >= max(400, int(0.0013 * h * w)):
                    fe_r = max(2, int(round(0.08 * head_h)))
                    k_fe = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (fe_r * 2 + 1, fe_r * 2 + 1))
                    face_core = cv2.erode(face_s.astype(np.uint8) * 255, k_fe, iterations=1) > 127
                    vital_g |= face_core
                    vital_c |= face_core

                carve_gen = id_full & t_reach_gen & (~vital_g)
                carve_comp = id_full & t_reach_comp & (~vital_c)
                id_core_gen = (id_full & (~carve_gen)) | vital_g
                id_core_comp = (id_full & (~carve_comp)) | vital_c

                id_core_gen_shot[off] = id_core_gen
                s_id_gen_shot[off] = _blend_id_alpha(id_core_gen, carve_gen, collar_feather)
                s_id_comp_shot[off] = _blend_id_alpha(id_core_comp, carve_comp, collar_feather + 2)
            else:
                id_core_gen_shot[off] = id_full
                if np.any(id_full):
                    s_id_only = sam3_cs.build_soft_alpha(
                        id_full.astype(np.float32),
                        grow_px=max(1, int(round(1 * sc))),
                        feather_px=max(2, int(round(3 * sc))),
                        rim_clamp_px=0, grow_shape="round", feather_mode="outward",
                    )
                    s_id_gen_shot[off] = s_id_only
                    s_id_comp_shot[off] = s_id_only

            g = pm_b & (~id_core_gen_shot[off]) & (~fp_b) & (~sh_b)
            raw_g[off] = cv2.morphologyEx(g.astype(np.uint8) * 255, cv2.MORPH_CLOSE, k_close)

        # 3) 3-frame majority temporal smooth for garment core strictly inside shot boundaries
        for off in range(nf):
            fi = s0 + off
            fp_b = fg_props[fi] > 127
            sh_b = shield_masks[fi] > 127
            if nf >= 3:
                a = max(0, off - 1)
                b = min(nf, off + 2)
                g_bin = (np.mean((raw_g[a:b] > 127).astype(np.float32), axis=0) >= 0.5).astype(np.float32)
            else:
                g_bin = (raw_g[off] > 127).astype(np.float32)
            hard_keep = id_core_gen_shot[off] | fp_b | sh_b
            g_bin = np.where(hard_keep, 0.0, g_bin)
            g_core_all[fi] = (g_bin > 0.5).astype(np.uint8) * 255
            if not np.any(g_bin > 0.5):
                continue
            a_outer = sam3_cs.build_soft_alpha(
                g_bin, grow_px=eff_g, feather_px=eff_f, rim_clamp_px=0,
                grow_shape="round", feather_mode="outward",
            )
            fg_keep = fp_b | sh_b
            s_fg = sam3_cs.build_soft_alpha(
                fg_keep.astype(np.float32), grow_px=eff_sg, feather_px=eff_sf, rim_clamp_px=0,
                grow_shape="round", feather_mode="outward",
            ) if np.any(fg_keep) else np.zeros((h, w), dtype=np.float32)
            s_inner_gen_all[fi] = np.maximum(s_id_gen_shot[off], s_fg)
            s_inner_comp_all[fi] = np.maximum(s_id_comp_shot[off], s_fg)
            a_garment_all[fi] = np.clip(a_outer * (1.0 - s_inner_gen_all[fi]), 0.0, 1.0)
    return g_core_all, s_inner_gen_all, s_inner_comp_all, a_garment_all


def _build_grey_mannequin_frames(
    src_frames: list[np.ndarray],
    a_garment: np.ndarray,
) -> list[np.ndarray]:
    """Build v3.2 pure smooth scale-invariant Gaussian grey mannequin frames blended strictly by `a_garment`."""
    h, w = src_frames[0].shape[:2]
    sc = min(w, h) / 480.0
    out: list[np.ndarray] = []
    for i, fr in enumerate(src_frames):
        ag = a_garment[i]
        if not np.any(ag > 0.005):
            out.append(fr)
            continue
        xs = np.where(ag > 0.25)[1]
        torso_w = max(48.0, float(xs.max() - xs.min() + 1)) if len(xs) >= 20 else (120.0 * sc)
        t_cu = float(np.clip((torso_w / float(w) - 0.50) / 0.20, 0.0, 1.0))
        sigma_base = (8.5 + 15.5 * t_cu) * sc

        f_rgb = cv2.cvtColor(fr, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        luma = f_rgb[..., 0] * 0.299 + f_rgb[..., 1] * 0.587 + f_rgb[..., 2] * 0.114
        base_b = cv2.GaussianBlur(luma, (0, 0), sigmaX=sigma_base)
        grey = np.clip(0.45 + 0.45 * base_b, 0.25, 0.88)[..., None]
        a3 = ag[..., None]
        mg_rgb = np.clip(np.round((f_rgb * (1.0 - a3) + grey * a3) * 255.0), 0, 255).astype(np.uint8)
        out.append(cv2.cvtColor(mg_rgb, cv2.COLOR_RGB2BGR))
    return out


def _render_full_mask_preview(
    src_frames: list[np.ndarray],
    a_garment: np.ndarray,
    preserve_masks: np.ndarray,
    shield_masks: np.ndarray,
    gm_frames: list[np.ndarray],
    shot_meta: list[dict[str, Any]],
    out_mp4: Path,
    out_jpg: Path,
    fps_str: str,
) -> None:
    """Mandatory full-length 0..N-1 working mask & Clothes-Only Grey Mannequin preview."""
    n = len(src_frames)
    h, w = src_frames[0].shape[:2]
    by_frame: dict[int, dict[str, Any]] = {}
    for sm in shot_meta:
        for fi in range(int(sm["start"]), int(sm["end"]) + 1):
            by_frame[fi] = sm

    # Pick 12 informative tiles covering cutaway + frontal + rear + torso_closeup
    picks: list[int] = []
    for sm in shot_meta:
        s0, s1 = int(sm["start"]), int(sm["end"])
        if s1 - s0 + 1 < 4:
            continue
        mid = (s0 + s1) // 2
        picks.append(mid)
        if s1 - s0 + 1 >= 40:
            picks.append(s0 + (s1 - s0) // 4)
            picks.append(s0 + (3 * (s1 - s0)) // 4)
    if len(picks) > 12:
        step = np.linspace(0, len(picks) - 1, 12).round().astype(int)
        picks = [picks[k] for k in step]
    pick_set = set(picks[:12])

    pairs: list[np.ndarray] = []
    tiles: list[np.ndarray] = []
    for fi in range(n):
        sm = by_frame.get(fi, {"index": -1, "shot_class": "cutaway", "active": False})
        ov = src_frames[fi].copy()
        ag = a_garment[fi]
        pres = preserve_masks[fi] > 127
        shld = shield_masks[fi] > 127
        if np.any(ag > 0.02):
            tint_c = np.array([255, 220, 0], dtype=np.float32)  # Cyan = garment replaced
            a3 = (ag * 0.58)[..., None]
            ov = np.clip(ov.astype(np.float32) * (1.0 - a3) + tint_c * a3, 0, 255).astype(np.uint8)
            tok = sam3_cs.project_h3_token_grid_2d(ag, cell_px=32, active_thresh=0.02)
            tcnt, _ = cv2.findContours(tok, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            cv2.drawContours(ov, tcnt, -1, (255, 65, 235), 1)
        if np.any(pres):
            ov[pres] = (ov[pres].astype(np.float32) * 0.45 + np.array([40, 40, 235]) * 0.55).astype(np.uint8)  # Red = keep
        if np.any(shld):
            ov[shld] = (ov[shld].astype(np.float32) * 0.45 + np.array([0, 140, 255]) * 0.55).astype(np.uint8)  # Orange = other actor
        cls = sm.get("shot_class", "cutaway")
        if cls == "cutaway":
            hud = f"f{fi:03d} | s{sm['index']:02d} EMPTY CUTAWAY (100% SOURCE)"
            col = (140, 255, 140)
        else:
            hud = f"f{fi:03d} | s{sm['index']:02d} [{cls}] CYAN=cloth RED=keep"
            col = (255, 255, 255)
        cv2.rectangle(ov, (4, 4), (min(w - 4, 400), 26), (0, 0, 0), -1)
        cv2.putText(ov, hud, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.48, col, 1, cv2.LINE_AA)

        gm = gm_frames[fi].copy()
        cv2.rectangle(gm, (4, 4), (min(w - 4, 300), 26), (0, 0, 0), -1)
        cv2.putText(gm, "Clothes-Only Grey Mannequin", (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (120, 255, 255), 1, cv2.LINE_AA)
        pair = np.hstack([ov, gm])
        pairs.append(pair)
        if fi in pick_set:
            tiles.append(cv2.resize(pair, (640, max(120, int(round(320 * h / max(1, w))))), interpolation=cv2.INTER_AREA))

    _write_frames_mp4(pairs, out_mp4, fps_str, crf=20)
    if tiles:
        out_jpg.parent.mkdir(parents=True, exist_ok=True)
        # 2 columns of pairs for readable contact sheet
        if len(tiles) % 2 == 1:
            tiles.append(np.zeros_like(tiles[0]))
        rows = [np.hstack([tiles[k], tiles[k + 1]]) for k in range(0, len(tiles), 2)]
        cv2.imwrite(str(out_jpg), np.vstack(rows), [int(cv2.IMWRITE_JPEG_QUALITY), 90])


def _extract_clean_garment_desc(prompt: str, garment_desc: str) -> str:
    if garment_desc and "shown in [image1]" not in garment_desc:
        return garment_desc.strip()
    if prompt:
        cleaned = re.sub(r"\[image\d+\]", "", prompt)
        cleaned = re.sub(r"^replace\s+.*?with\s+", "", cleaned.strip(), flags=re.IGNORECASE)
        cleaned = re.sub(r",?\s*preserving\s+.*$", "", cleaned, flags=re.IGNORECASE).strip(" .")
        if len(cleaned) >= 12:
            return cleaned
    return "the exact ornate garment outfit shown in the reference, preserving every fabric texture, color, trim, embroidery, button, collar, sleeve, and drape detail"


def _synthesize_wearact_drape_anchor(
    src_frames: list[np.ndarray],
    person_masks: np.ndarray,
    shot_meta: list[dict[str, Any]],
    clean_ref_png: Path,
    garment_desc: str,
    l_bg: int,
    video_p99_luma: float,
    work_dir: Path,
    fps_str: str,
    seed: int,
    reuse_cache: bool = False,
) -> Path | None:
    """Run WearAct-480p on ONE best frontal shot (<=33f) at exact 32-aligned source AR, matted onto neutral grey."""
    anchor_dir = work_dir / "wearact_anchor"
    out_png = anchor_dir / "wearact_drape_anchor.png"
    if reuse_cache and out_png.is_file():
        print(f"[tryon-v3] Reusing cached Stage 4 WearAct drape anchor -> {out_png}", flush=True)
        return out_png
    cands = [sm for sm in shot_meta if sm.get("active") and sm.get("shot_class") == "frontal" and int(sm["frames"]) >= 16]
    if not cands:
        cands = [sm for sm in shot_meta if sm.get("active") and int(sm["frames"]) >= 16]
    if not cands:
        return None
    h, w = src_frames[0].shape[:2]
    # Score candidate shots by sharpness * mid-scale suitability
    best_sm = None
    best_fi_global = 0
    best_score = -1.0
    for sm in cands:
        s0, s1 = int(sm["start"]), int(sm["end"])
        for fi in range(s0, s1 + 1):
            mk = person_masks[fi] > 127
            area_f = float(mk.sum()) / float(H_W := max(1, h * w))
            if not (0.08 <= area_f <= 0.42):
                continue
            gray = cv2.cvtColor(src_frames[fi], cv2.COLOR_BGR2GRAY)
            sharp = float(cv2.Laplacian(gray[mk], cv2.CV_32F).var()) if np.any(mk) else 0.0
            sc_i = sharp * (1.0 - abs(area_f - 0.22))
            if sc_i > best_score:
                best_score = sc_i
                best_sm = sm
                best_fi_global = fi
    if best_sm is None:
        return None

    s0, s1 = int(best_sm["start"]), int(best_sm["end"])
    half = 16
    w0 = max(s0, best_fi_global - half)
    w1 = min(s1, w0 + 32)
    w0 = max(s0, w1 - 32)
    anchor_dir = work_dir / "wearact_anchor"
    anchor_dir.mkdir(parents=True, exist_ok=True)
    sub_mp4 = anchor_dir / f"anchor_src_f{w0:03d}_{w1:03d}.mp4"
    wa_mp4 = anchor_dir / f"anchor_wa_f{w0:03d}_{w1:03d}.mp4"
    out_png = anchor_dir / "wearact_drape_anchor.png"

    _write_frames_mp4(src_frames[w0 : w1 + 1], sub_mp4, fps_str, crf=10)
    wa_w = ((w + 31) // 32) * 32
    wa_h = ((h + 31) // 32) * 32
    wa_cmd = [
        str(_resolve_cuda_py()), "-B", "-u", "-X", "utf8", str(REPO_ROOT / "tools" / "wearact_tryon.py"),
        "--input-video", str(sub_mp4),
        "--reference-image", str(clean_ref_png),
        "--prompt", f"Dress the person in {garment_desc} from [image1], keeping face, hair, hands, pose, and lighting unchanged.",
        "--output-video", str(wa_mp4),
        "--width", str(wa_w), "--height", str(wa_h),
        "--no-audio", "--seed", str(seed),
    ]
    print(f"[tryon-v3] Stage 4 WearAct drape anchor: shot {best_sm['index']:02d} f{w0:03d}..f{w1:03d} ({w1 - w0 + 1}f @ {wa_w}x{wa_h})", flush=True)
    subprocess.run(wa_cmd, check=True)
    wa_frames, _, _ = _read_video_bgr(wa_mp4)
    if wa_frames[0].shape[:2] != (h, w):
        wa_frames = [cv2.resize(f, (w, h), interpolation=cv2.INTER_CUBIC) for f in wa_frames]

    # Pick sharpest well-dressed output frame inside person_mask
    pick_off = min(len(wa_frames) - 1, max(0, best_fi_global - w0))
    best_out_score = -1.0
    for off, wf in enumerate(wa_frames):
        fi = w0 + off
        mk = person_masks[fi] > 127
        if int(mk.sum()) < 2000:
            continue
        mad = float(np.abs(wf.astype(np.float32) - src_frames[fi].astype(np.float32))[mk].mean())
        sharp = float(cv2.Laplacian(cv2.cvtColor(wf, cv2.COLOR_BGR2GRAY)[mk], cv2.CV_32F).var())
        sc_o = mad * (1.0 + min(sharp, 800.0) / 800.0)
        if sc_o > best_out_score:
            best_out_score = sc_o
            pick_off = off

    chosen_fi = w0 + pick_off
    chosen_wf = wa_frames[pick_off]
    if video_p99_luma < 215.0:
        chosen_wf = _apply_highlight_soft_knee_bgr(chosen_wf, knee_start=188.0, ceiling=218.0)
    mk_u8 = (person_masks[chosen_fi] > 127).astype(np.uint8) * 255
    mk_dil = cv2.dilate(mk_u8, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)), iterations=1)
    mk = (mk_dil > 127).astype(np.float32)
    a = cv2.GaussianBlur(mk, (0, 0), sigmaX=1.2)
    a = np.clip((a - 0.15) / 0.70, 0.0, 1.0)[..., None]
    bg = np.full_like(chosen_wf, l_bg, dtype=np.float32)
    matted = np.clip(np.round(chosen_wf.astype(np.float32) * a + bg * (1.0 - a)), 0, 255).astype(np.uint8)
    ys, xs = np.where(mk > 0.5)
    if len(xs) >= 100:
        x0, x1 = int(xs.min()), int(xs.max())
        y0, y1 = int(ys.min()), int(ys.max())
        bw, bh = max(1, x1 - x0), max(1, y1 - y0)
        px = max(10, int(round(bw * 0.10)))
        py = max(10, int(round(bh * 0.10)))
        crop = np.full((bh + 2 * py, bw + 2 * px, 3), l_bg, dtype=np.uint8)
        crop[py : py + (y1 - y0 + 1), px : px + (x1 - x0 + 1)] = matted[y0 : y1 + 1, x0 : x1 + 1]
    else:
        crop = matted
    cv2.imwrite(str(out_png), crop)
    print(f"[tryon-v3] Stage 4 anchor saved: {out_png} (f{chosen_fi:03d}, {crop.shape[1]}x{crop.shape[0]}, neutral L_bg={l_bg})", flush=True)
    return out_png


def _build_h3_ref2va_prompt(
    batch_shots: list[dict[str, Any]],
    batch_start: int,
    fps_num: float,
    garment_desc: str,
    has_drape_anchor: bool,
    lap_480: float,
) -> str:
    """Auto-generate official 6-section MiniMax-H3 Ref2VA prompt with exact per-shot timeline beats."""
    ref_clause = "from <Picture 1> and draped on the actor in <Picture 2>" if has_drape_anchor else "from <Picture 1>"
    pic2_note = (
        " Use <Picture 2> strictly as an on-set drape, color tone, embroidery scale, and lighting reference "
        "(ignoring its neutral mid-grey backdrop)."
        if has_drape_anchor
        else ""
    )
    style_note = (
        "Slightly soft vintage analog film/VHS live-action footage matching the exact film grain, muted contrast, "
        "chroma softness, and practical on-set lighting of <Video 1>."
        if lap_480 < 120.0
        else "Seamless live-action cinema footage matching the exact grain, sharpness, color grading, and on-set lighting of <Video 1>."
    )
    # Merge consecutive same-class shots (and absorb tiny 1-2 frame empty transition blips into adjacent cutaway/span)
    merged: list[tuple[int, int, str]] = []
    for sm in batch_shots:
        s0, s1 = int(sm["start"]), int(sm["end"])
        cls = str(sm.get("shot_class", "cutaway"))
        if (s1 - s0 + 1) <= 2 and cls == "cutaway":
            continue
        if merged and merged[-1][2] == cls:
            merged[-1] = (merged[-1][0], s1, cls)
        else:
            merged.append((s0, s1, cls))
    beats: list[str] = []
    for s0, s1, cls in merged:
        t0 = max(0.0, (s0 - batch_start) / max(1.0, fps_num))
        t1 = max(t0 + 0.04, (s1 - batch_start + 1) / max(1.0, fps_num))
        if cls == "cutaway":
            beats.append(f"[{t0:.1f}-{t1:.1f}s] Cutaway shot of the scene without the target actor.")
        elif cls == "rear":
            beats.append(f"[{t0:.1f}-{t1:.1f}s] Rear/over-the-shoulder shot: dress only the smooth grey clothing silhouette in the back, shoulders, and sleeves of <Subject 1>, building a tailored high coat collar that wraps snugly around the nape of the neck right up to the hairline (showing ONLY the back of the garment, collar, and sleeves with rear trim — no front waistcoat, front buttons, or front cravat on the back). The collar, shoulders, and coat move and recoil as one rigid body with the actor's head and shoulders. Keep unmasked hair, head, hands, weapon, smoke, and all background actors 100% unchanged from <Video 1>.")
        elif cls == "torso_closeup":
            beats.append(f"[{t0:.1f}-{t1:.1f}s] Close-up torso/arm shot: dress the entire smooth grey torso and sleeve region continuously (including across any strap/shoulder area) in <Subject 1>, matching exact fabric folds, trims, buttons, and waistcoat front details around the intact real hand and held weapon. Smoke and muzzle flashes drift naturally in front of the fabric.")
        else:
            beats.append(f"[{t0:.1f}-{t1:.1f}s] Front/3-4 shot: dress only the smooth grey clothing silhouette on the actor's torso, arms, and coat skirts in <Subject 1>, building a structured coat collar and cravat/neckline that wraps anatomically around the base of the neck up to the jawline, rotating and recoiling rigidly with every head and shoulder movement. Keep the actor's original face, hair, skin, hands, held weapon, other characters, background walls, and muzzle flashes 100% unchanged from <Video 1>.")

    return "\n".join([
        "subject_definitions:",
        f"<Subject 1> is the complete outfit garment {ref_clause}: {garment_desc}.{pic2_note} "
        "It replaces ONLY the smooth neutral-grey masked clothing area of the target actor in <Video 1>, ignoring the neutral grey canvas background completely.",
        "<Subject 2> is the target actor's original intact face, head, hair, skin, hands, held weapon, every other character, and the full scene background, lighting, smoke, and muzzle flashes from <Video 1>, completely unchanged.",
        "<Video 1> is the source footage being edited, in which ONLY the clothing area to replace is masked as a smooth neutral-grey silhouette. It supplies exact pose, motion, folds, camera framing, hard cuts, lighting, and timing.",
        "",
        "summary:",
        "[video editing + reference generation] The target video is a seamless outfit replacement of <Video 1>. "
        "In every shot that contains a smooth neutral-grey clothing region, that region becomes <Subject 1>. "
        "In cutaway shots with no grey region, nothing changes. No grey mannequin color, no studio backdrop, and no white halo ever appear.",
        "",
        "retention_analysis:",
        "<Subject 1> (masked grey clothing region only): fully_preserved - exact fabric colors, trim, embroidery, buttons, collar, waistcoat, sleeves, and natural drape across every angle (front, 3/4, rear, close-up).",
        "<Subject 2> (face, hair, hands, held weapon, other actors, background, flashes, smoke): fully_preserved - 100% untouched from <Video 1>.",
        "<Video 1> (edited source): partially_preserved - only the smooth grey clothing silhouette is dressed in <Subject 1>; hard cuts and camera motion stay locked 1:1.",
        "",
        "detailed_description:",
        style_note,
        *beats,
        "The new garment sits physically under the exact scene lighting, shadows, motion blur, and atmospheric smoke of <Video 1> as if filmed on set. The collar seats seamlessly onto the actor's neck with natural contact shadow, zero black gap or cut line at the neck, and zero floating-head motion. Zero neutral-grey silhouette remains on the clothing, zero white studio background leaks behind the shoulders, and zero old original jacket peeks through.",
        "",
        "overall_soundscape: N/A",
        "non_diegetic_music: N/A",
        "",
    ])


def _group_shots_into_batches(shot_meta: list[dict[str, Any]], max_batch_frames: int = 362) -> list[tuple[int, int, list[dict[str, Any]]]]:
    """Group contiguous shots along hard-cut boundaries into batches of <= `max_batch_frames` (single 362f pass when possible)."""
    batches: list[tuple[int, int, list[dict[str, Any]]]] = []
    cur: list[dict[str, Any]] = []
    cur_start = 0
    for sm in shot_meta:
        s0, s1 = int(sm["start"]), int(sm["end"])
        if not cur:
            cur = [sm]
            cur_start = s0
            continue
        if (s1 - cur_start + 1) <= max_batch_frames:
            cur.append(sm)
        else:
            batches.append((cur_start, int(cur[-1]["end"]), cur))
            cur = [sm]
            cur_start = s0
    if cur:
        batches.append((cur_start, int(cur[-1]["end"]), cur))
    return batches


def _resolve_work_size(w: int, h: int, max_mp: float = 0.50) -> tuple[int, int, bool]:
    mp = (w * h) / (1024.0 * 1024.0)
    if (w % 32 == 0) and (h % 32 == 0) and mp <= max_mp:
        return w, h, False
    scale = math.sqrt(min(mp, max_mp) * 1024.0 * 1024.0 / max(1.0, float(w * h)))
    ww = max(256, int(round(w * scale / 32.0)) * 32)
    wh = max(256, int(round(h * scale / 32.0)) * 32)
    return ww, wh, True


def _integrate_and_composite(
    src_frames: list[np.ndarray],
    gen_frames: list[np.ndarray],
    g_core_all: np.ndarray,
    s_inner_all: np.ndarray,
    shot_meta: list[dict[str, Any]],
    *,
    grow_px: int,
    feather_px: int,
    lap_480: float,
    detail_contrast: float,
    auto_film_match: bool,
) -> tuple[list[np.ndarray], dict[str, Any]]:
    """Stage 6: adaptive film-stock match, per-shot highlight ceiling, smoke veil recovery, exact soft composite."""
    n = len(src_frames)
    h, w = src_frames[0].shape[:2]
    sc = min(w, h) / 480.0
    eff_g = max(2, int(round((grow_px + 1) * sc)))
    eff_f = max(2, int(round(feather_px * sc)))

    if abs(detail_contrast) > 1e-4:
        eff_dc = float(detail_contrast)
        dc_src = "explicit"
    elif auto_film_match:
        eff_dc = float(np.clip((lap_480 - 140.0) / 380.0, -0.22, 0.0))
        dc_src = f"auto(lap_480={lap_480:.1f})"
    else:
        eff_dc = 0.0
        dc_src = "off"
    add_grain_sigma = 1.8 if eff_dc < -0.10 else 0.0
    rng = np.random.default_rng(202622)

    shot_ceiling: dict[int, float] = {}
    shot_dark_base: dict[int, float] = {}
    shot_dark_bgr: dict[int, np.ndarray] = {}
    for sm in shot_meta:
        if not sm.get("active"):
            continue
        s0, s1 = int(sm["start"]), int(sm["end"])
        p98s: list[float] = []
        darks: list[float] = []
        dark_bgrs: list[np.ndarray] = []
        for fi in range(s0, s1 + 1):
            y_src = cv2.cvtColor(src_frames[fi], cv2.COLOR_BGR2YCrCb)[:, :, 0]
            p98s.append(float(np.percentile(y_src, 98)))
            gm = g_core_all[fi] > 127
            if int(gm.sum()) > 500:
                darks.append(float(np.percentile(y_src[gm], 25)))
                dark_bgrs.append(np.percentile(src_frames[fi][gm], 20, axis=0))
        shot_ceiling[sm["index"]] = float(np.clip(np.median(p98s) * 1.06, 188.0, 235.0))
        shot_dark_base[sm["index"]] = float(np.median(darks)) if darks else 45.0
        shot_dark_bgr[sm["index"]] = np.median(np.stack(dark_bgrs, axis=0), axis=0).astype(np.float32) if dark_bgrs else np.array([35.0, 35.0, 35.0], dtype=np.float32)

    by_frame: dict[int, dict[str, Any]] = {}
    for sm in shot_meta:
        for fi in range(int(sm["start"]), int(sm["end"]) + 1):
            by_frame[fi] = sm

    final_frames: list[np.ndarray] = []
    cutaway_verbatim = 0
    composited_count = 0
    for fi in range(n):
        sm = by_frame.get(fi, {"index": -1, "active": False})
        gc = g_core_all[fi] > 127
        if (not sm.get("active")) or (not np.any(gc)):
            final_frames.append(src_frames[fi])
            cutaway_verbatim += 1
            continue
        s_bgr = src_frames[fi]
        g_bgr = gen_frames[fi]
        if g_bgr.shape[:2] != (h, w):
            g_bgr = cv2.resize(g_bgr, (w, h), interpolation=cv2.INTER_LANCZOS4)

        # 1) Per-shot highlight ceiling soft-knee in YCrCb
        ceil_y = shot_ceiling.get(sm["index"], 220.0)
        g_work = _apply_highlight_soft_knee_bgr(g_bgr, knee_start=max(165.0, ceil_y * 0.85), ceiling=ceil_y).astype(np.float32)

        # 2) Film-stock micro-contrast match + subtle matched grain
        if abs(eff_dc) > 1e-3:
            blur = cv2.GaussianBlur(g_work, (0, 0), sigmaX=max(1.0, 6.0 * sc))
            g_work = np.clip(g_work + eff_dc * (g_work - blur), 0.0, 255.0)
        if add_grain_sigma > 0.0:
            g_work = np.clip(g_work + rng.normal(0.0, add_grain_sigma, (h, w, 1)).astype(np.float32), 0.0, 255.0)

        # 3) Optical screen-blend smoke veil recovery (only scatters bright low-sat haze; NEVER darkens bright cream/gold fabric!)
        dark_base = shot_dark_base.get(sm["index"], 45.0)
        if dark_base < 100.0:
            s_y = cv2.cvtColor(s_bgr, cv2.COLOR_BGR2YCrCb)[:, :, 0].astype(np.float32)
            s_sat = cv2.cvtColor(s_bgr, cv2.COLOR_BGR2HSV)[:, :, 1].astype(np.float32)
            haze_thr = max(92.0, dark_base + 42.0)
            smk_raw = np.where((s_y > haze_thr) & (s_sat < 65.0) & gc, np.clip((s_y - haze_thr) / 95.0, 0.0, 0.40), 0.0)
            if np.any(smk_raw > 0.01):
                d_bgr = shot_dark_bgr.get(sm["index"], np.array([35.0, 35.0, 35.0], dtype=np.float32))
                smoke_rgb = np.maximum(0.0, s_bgr.astype(np.float32) - d_bgr[None, None, :])
                smk_a = cv2.GaussianBlur(smk_raw.astype(np.float32), (0, 0), sigmaX=2.5)[..., None]
                veil = np.clip(smoke_rgb * smk_a, 0.0, 110.0)
                g_work = 255.0 - (255.0 - g_work) * (1.0 - veil / 255.0)

        # 4) Pixel-exact soft composite preserving head/hair/hands/gun/other-actors verbatim
        a_out = sam3_cs.build_soft_alpha(
            gc.astype(np.float32), grow_px=eff_g, feather_px=eff_f,
            rim_clamp_px=0, grow_shape="round", feather_mode="outward",
        )
        a_comp = np.clip(a_out * (1.0 - s_inner_all[fi]), 0.0, 1.0)[..., None]
        comp = np.clip(np.round(s_bgr.astype(np.float32) * (1.0 - a_comp) + g_work * a_comp), 0, 255).astype(np.uint8)
        final_frames.append(comp)
        composited_count += 1

    return final_frames, {
        "effective_detail_contrast": round(eff_dc, 3),
        "detail_contrast_source": dc_src,
        "grain_sigma": add_grain_sigma,
        "cutaway_verbatim_frames": cutaway_verbatim,
        "composited_frames": composited_count,
    }


def _print_preflight(
    *,
    mode: str,
    input_video: Path,
    w: int,
    h: int,
    work_w: int,
    work_h: int,
    n_total: int,
    batches: list[tuple[int, int, list[dict[str, Any]]]],
    clean_ref: Path,
    anchor_png: Path | None,
    grow_px: int,
    feather_px: int,
    dd_softness: float,
    cfg: float,
    lap_480: float,
    eff_dc: float,
    exclude_prompts: list[str],
) -> None:
    print("========== PRE-FLIGHT SUMMARY (Universal Garment Try-On v3.2) ==========", flush=True)
    print(f"  Mode: {mode} | Input: {input_video.name} ({w}x{h}, {n_total}f) -> work {work_w}x{work_h}", flush=True)
    print(f"  Model: Ref2VA INT8 + Qwen3-VL INT8 + H3-VAE-MT FP16 | LoRA: none (base_25, 25st euler, shift=6/6)", flush=True)
    print(f"  Enhancers: Motion_Repair=OFF | Spark=OFF | CodecOPSD=full (--ref-tokens full) | CFG={cfg:g} | denoise=1.0", flush=True)
    print(f"  Mask: pre-feathered soft (:grow=0:feather=1, outer={grow_px}r+{feather_px}o, dd_soft={dd_softness:g}) | exclude={exclude_prompts}", flush=True)
    print(f"  Refs: <Picture 1> {clean_ref.name}:max" + (f", <Picture 2> {anchor_png.name}:max" if anchor_png else "") + " | <Video 1> Clothes-Only Grey Mannequin", flush=True)
    print(f"  Film Match: lap_480={lap_480:.1f} -> detail_contrast={eff_dc:.3f} | Batches: {[(a, b) for a, b, _ in batches]}", flush=True)
    print("======================================================================", flush=True)


def _run_unified_openjutsu_batch(
    batch_src: list[np.ndarray],
    batch_a_garment: np.ndarray,
    batch_shots: list[dict[str, Any]],
    batch_start: int,
    clean_ref_png: Path,
    drape_anchor_png: Path | None,
    garment_desc: str,
    lap_480: float,
    batch_dir: Path,
    fps_str: str,
    *,
    work_w: int,
    work_h: int,
    need_relay: bool,
    dd_softness: float,
    cfg: float,
    seed: int,
    prompt_out_copy: Path | None = None,
    reuse_patches: bool = False,
    prompt_neg: str = "",
    raw_stem: str = "oj_v3",
) -> tuple[list[np.ndarray], dict[str, Any]]:
    batch_dir.mkdir(parents=True, exist_ok=True)
    n_orig = len(batch_src)
    n_pad = _pad_h3_frames(n_orig)
    h, w = batch_src[0].shape[:2]

    work_src = [cv2.resize(f, (work_w, work_h), interpolation=cv2.INTER_AREA) if (w != work_w or h != work_h) else f for f in batch_src]
    work_ag = np.stack([
        cv2.resize(batch_a_garment[i], (work_w, work_h), interpolation=cv2.INTER_AREA) if (w != work_w or h != work_h) else batch_a_garment[i]
        for i in range(n_orig)
    ], axis=0)
    if n_pad > n_orig:
        work_src = work_src + [work_src[-1]] * (n_pad - n_orig)
        work_ag = np.concatenate([work_ag, np.repeat(work_ag[-1:], n_pad - n_orig, axis=0)], axis=0)

    canvas_mp4 = batch_dir / "canvas_pad.mp4"
    mask_mp4 = batch_dir / "soft_garment_mask.mp4"
    guide_mp4 = batch_dir / "clothes_grey_mannequin.mp4"
    silence_wav = batch_dir / "silence.wav"
    prompt_txt = batch_dir / "ref2va_garment_prompt.txt"
    raw_mp4 = batch_dir / f"{raw_stem}_raw.mp4"
    log_path = batch_dir / f"{raw_stem}.log"

    fps_num = _fps_float(fps_str)
    prompt_str = _build_h3_ref2va_prompt(batch_shots, batch_start, fps_num, garment_desc, drape_anchor_png is not None, lap_480)
    prompt_txt.write_text(prompt_str, encoding="utf-8")
    if prompt_out_copy is not None:
        prompt_out_copy.parent.mkdir(parents=True, exist_ok=True)
        prompt_out_copy.write_text(prompt_str, encoding="utf-8")

    if reuse_patches and raw_mp4.is_file():
        print(f"[tryon-v3] Reusing cached OpenJutsu batch output -> {raw_mp4}", flush=True)
        elapsed = 0.0
    else:
        _write_frames_mp4(work_src, canvas_mp4, fps_str, crf=10)
        mask_u8 = np.clip(np.round(work_ag * 255.0), 0, 255).astype(np.uint8)
        _write_gray_mp4(mask_u8, mask_mp4, fps_str, crf=6)
        gm_frames = _build_grey_mannequin_frames(work_src, work_ag)
        _write_frames_mp4(gm_frames, guide_mp4, fps_str, crf=10)
        _create_silence_wav(silence_wav, n_pad / max(1.0, fps_num))

        cmd = [
            str(DEFAULT_TELA_EXE), "render",
            "--models", r"M:\Models",
            "--checkpoint", str(DEFAULT_REF2VA_INT8),
            "--text-encoder", str(DEFAULT_TEXT_ENC),
            "--video-vae", str(DEFAULT_VIDEO_VAE),
            "--video-vae-decode", str(DEFAULT_VIDEO_VAE_DEC),
            "--audio-vae", str(DEFAULT_AUDIO_VAE),
            "--device", "0",
            "--quant", "dit=int8", "--quant", "text=int8",
            "--quant", "vae-video-dec=fp16", "--quant", "vae-video-enc=fp16",
            "--vram-budget", "18gb", "--gpu-limit", "80",
            "--lora", "none",
            "--canvas", str(canvas_mp4),
            "--mask", f"{mask_mp4}:grow=0:feather=1",
            "--denoise", "1",
            "--diff-diffusion", "on", "--diff-diffusion-softness", f"{dd_softness:g}",
            "--mask-token-align", "on",
            "--ref", str(guide_mp4),
            "--ref", f"{clean_ref_png}:max",
        ]
        if drape_anchor_png is not None and drape_anchor_png.is_file():
            cmd += ["--ref", f"{drape_anchor_png}:max"]
        cmd += [
            "--audio", str(silence_wav),
            "--size", f"{work_w}x{work_h}", "--frames", str(n_pad), "--window-frames", "0",
            "--sampler", "euler", "--steps", "25", "--shift", "6/6", "--cfg", f"{cfg:g}",
            "--spark", "off", "--ref-tokens", "full",
            "--seed", str(seed),
            "--prompt", f"@{prompt_txt}",
            *(["--prompt-neg", prompt_neg] if prompt_neg else []),
            "--preview", "off", "--metadata", "none",
            "-o", str(raw_mp4),
        ]
        env = os.environ.copy()
        env["TELA_VRAM_BUDGET"] = "18gb"
        env["TELA_GPU_LIMIT"] = "80"
        t0 = time.perf_counter()
        with log_path.open("w", encoding="utf-8") as lf:
            lf.write("CMD: " + " ".join(cmd) + "\n\n")
            lf.flush()
            proc = subprocess.run(cmd, cwd=str(REPO_ROOT), env=env, stdout=lf, stderr=subprocess.STDOUT, check=False)
        elapsed = round(time.perf_counter() - t0, 2)
        if proc.returncode != 0:
            raise RuntimeError(f"tela.exe failed (exit={proc.returncode}); see {log_path}")

    out_src = raw_mp4
    if need_relay:
        relay_mp4 = batch_dir / f"{raw_stem}_relay_x2.mp4"
        env = os.environ.copy()
        env["TELA_VRAM_BUDGET"] = "18gb"
        env["TELA_GPU_LIMIT"] = "80"
        subprocess.run([
            sys.executable, "-X", "utf8", str(REPO_ROOT / "tools" / "relay_video.py"),
            str(raw_mp4), "--scale", "2", "--model", "RelayVSR", "--color-fix", "lab",
            "--budget", "18gb", "--limit", "80", "-o", str(relay_mp4),
        ], cwd=str(REPO_ROOT), env=env, check=True)
        out_src = relay_mp4

    gen_all, _, _ = _read_video_bgr(out_src)
    if len(gen_all) < n_orig:
        raise RuntimeError(f"Generated batch shorter than expected: {len(gen_all)} < {n_orig}")
    return gen_all[:n_orig], {
        "batch_start": batch_start,
        "frames": n_orig,
        "padded_frames": n_pad,
        "work_size": f"{work_w}x{work_h}",
        "elapsed_s": elapsed,
        "cfg": cfg,
        "seed": seed,
        "prompt_neg": prompt_neg,
        "log": str(log_path),
        "raw_mp4": str(raw_mp4),
        "prompt_txt": str(prompt_txt),
    }


def _measure_ref_garment_stats(clean_ref_png: Path) -> dict[str, Any]:
    ref_bgr = cv2.imread(str(clean_ref_png))
    if ref_bgr is None or ref_bgr.size == 0:
        return {"ref_sat": 0.0, "ref_ab": None, "ref_h_hist": None}
    gray = cv2.cvtColor(ref_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    hsv = cv2.cvtColor(ref_bgr, cv2.COLOR_BGR2HSV)
    sat = hsv[..., 1].astype(np.float32)
    lab = cv2.cvtColor(ref_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    border = np.concatenate([gray[0, :], gray[-1, :], gray[:, 0], gray[:, -1]])
    border_med = float(np.median(border))
    fg = (np.abs(gray - border_med) > 14.0) | (sat > 24.0)
    if int(fg.sum()) < 50:
        return {"ref_sat": 0.0, "ref_ab": None, "ref_h_hist": None}
    ref_sat = float(sat[fg].mean())
    ref_ab = lab[..., 1:3][fg].mean(axis=0).astype(np.float32)
    fg_sat = fg & (sat > 35.0)
    ref_h_hist = None
    if int(fg_sat.sum()) >= 50:
        h_hist = cv2.calcHist([hsv], [0], fg_sat.astype(np.uint8) * 255, [18], [0, 180])
        h_hist = h_hist / max(1e-6, float(h_hist.sum()))
        ref_h_hist = h_hist
    return {"ref_sat": ref_sat, "ref_ab": ref_ab, "ref_h_hist": ref_h_hist}


def _measure_shot_grey_metrics(
    src_frames: list[np.ndarray],
    gen_frames: list[np.ndarray],
    gm_frames: list[np.ndarray],
    a_garment_all: np.ndarray,
    s0: int,
    s1: int,
    ref_info: dict[str, Any],
) -> dict[str, float]:
    ref_sat = float(ref_info.get("ref_sat") or 0.0)
    ref_ab = ref_info.get("ref_ab")
    ref_h_hist = ref_info.get("ref_h_hist")
    gm_mads: list[float] = []
    src_mads: list[float] = []
    sats: list[float] = []
    ab_to_srcs: list[float] = []
    ab_to_refs: list[float] = []
    hue_ov_refs: list[float] = []
    low_sat_n = 0
    for fi in range(s0, s1 + 1):
        mk = a_garment_all[fi] > 0.5
        if int(mk.sum()) < 100:
            continue
        gen_f32 = gen_frames[fi].astype(np.float32)
        gm_mads.append(float(np.abs(gen_f32 - gm_frames[fi].astype(np.float32))[mk].mean()))
        src_mads.append(float(np.abs(gen_f32 - src_frames[fi].astype(np.float32))[mk].mean()))
        ghsv = cv2.cvtColor(gen_frames[fi], cv2.COLOR_BGR2HSV)
        sm_val = float(ghsv[..., 1][mk].astype(np.float32).mean())
        sats.append(sm_val)
        if ref_sat >= 30.0 and sm_val < 0.32 * ref_sat:
            low_sat_n += 1
        glab = cv2.cvtColor(gen_frames[fi], cv2.COLOR_BGR2LAB).astype(np.float32)
        slab = cv2.cvtColor(src_frames[fi], cv2.COLOR_BGR2LAB).astype(np.float32)
        gab = glab[..., 1:3][mk].mean(axis=0)
        sab = slab[..., 1:3][mk].mean(axis=0)
        ab_to_srcs.append(float(np.linalg.norm(gab - sab)))
        if ref_ab is not None:
            ab_to_refs.append(float(np.linalg.norm(gab - ref_ab)))
        if ref_h_hist is not None:
            ms_g = (mk & (ghsv[..., 1] > 30)).astype(np.uint8) * 255
            if int(ms_g.sum()) >= 50 * 255:
                hg = cv2.calcHist([ghsv], [0], ms_g, [18], [0, 180])
                hg = hg / max(1e-6, float(hg.sum()))
                hue_ov_refs.append(float(np.sum(np.minimum(hg, ref_h_hist))))
            else:
                hue_ov_refs.append(0.0)
    n_eval = max(1, len(sats))
    return {
        "eval_frames": float(len(sats)),
        "mannequin_mad": round(float(np.mean(gm_mads)) if gm_mads else 999.0, 2),
        "src_mad": round(float(np.mean(src_mads)) if src_mads else 999.0, 2),
        "sat_mean": round(float(np.mean(sats)) if sats else 0.0, 2),
        "low_sat_frames": float(low_sat_n),
        "low_sat_frac": round(float(low_sat_n) / float(n_eval), 3),
        "ab_to_src": round(float(np.mean(ab_to_srcs)) if ab_to_srcs else 999.0, 2),
        "ab_to_ref": round(float(np.mean(ab_to_refs)) if ab_to_refs else 0.0, 2),
        "hue_ov_ref": round(float(np.mean(hue_ov_refs)) if hue_ov_refs else 1.0, 3),
    }


def _classify_residual_metrics(before: dict[str, float], ref_sat: float) -> str:
    if before["eval_frames"] <= 0:
        return ""
    is_grey_mad = before["mannequin_mad"] < 14.0
    is_grey_sat = (
        ref_sat >= 30.0
        and before["sat_mean"] < 0.32 * ref_sat
        and before["low_sat_frac"] >= 0.50
    )
    is_unchanged_low_mad = (
        before["src_mad"] < 14.5
        and before["ab_to_src"] < 2.3
        and (
            before["ab_to_ref"] > 2.5 * max(0.6, before["ab_to_src"])
            or (ref_sat >= 30.0 and before["hue_ov_ref"] < 0.25)
        )
    )
    is_unchanged_chroma_lock = (
        before["src_mad"] < 20.0
        and before["ab_to_src"] < 2.0
        and before["ab_to_ref"] > 3.2 * max(0.7, before["ab_to_src"])
        and (ref_sat < 30.0 or before["hue_ov_ref"] < 0.34)
    )
    is_wrong_hue = (
        ref_sat >= 30.0
        and before["ab_to_ref"] >= 10.5
        and before["hue_ov_ref"] < 0.30
    )
    if is_grey_mad:
        return "mannequin_mad<14"
    if is_grey_sat:
        return "low_sat_vs_ref"
    if is_unchanged_low_mad or is_unchanged_chroma_lock:
        return "unchanged_src_garment"
    if is_wrong_hue:
        return "wrong_garment_hue"
    return ""


def _detect_and_repair_grey_residual_shots(
    src_frames: list[np.ndarray],
    raw_gen: list[np.ndarray],
    gm_frames: list[np.ndarray],
    a_garment_all: np.ndarray,
    shot_meta: list[dict[str, Any]],
    clean_ref_png: Path,
    drape_anchor_png: Path | None,
    garment_desc: str,
    lap_480: float,
    work_dir: Path,
    fps_str: str,
    *,
    work_w: int,
    work_h: int,
    need_relay: bool,
    dd_softness: float,
    seed: int,
    reuse_patches: bool = False,
    retry_cfg: float = 1.8,
) -> tuple[list[np.ndarray], list[dict[str, Any]]]:
    """Stage 5.5: 2-pass detector/repair for grey mannequins, unchanged original garments, or wrong-hue outfit drift."""
    ref_info = _measure_ref_garment_stats(clean_ref_png)
    ref_sat = float(ref_info["ref_sat"])
    neg_prompt = (
        "original unchanged clothing, old original jacket, wrong outfit color, "
        "mismatched clothing from other background characters, smooth grey mannequin, "
        "flat grey silhouette, unpainted grey clothing, solid grey torso, monochrome grey clay, white halo"
    )
    win_len = 20
    stride = 8
    retries: list[dict[str, Any]] = []

    for pass_idx in range(2):
        eff_cfg = retry_cfg if pass_idx == 0 else round(retry_cfg + 0.3, 2)
        seed_off = 101 if pass_idx == 0 else 307
        raw_stem = "oj_retry" if pass_idx == 0 else "oj_retry_p2"
        dir_suf = "" if pass_idx == 0 else "_p2"

        # Each entry: (span_shots, span_s0, span_s1, blend_left, blend_right, reasons)
        pending_items: list[tuple[list[dict[str, Any]], int, int, int, int, list[str]]] = []
        for sm in shot_meta:
            if not sm.get("active"):
                continue
            s0, s1 = int(sm["start"]), int(sm["end"])
            nf = s1 - s0 + 1
            before = _measure_shot_grey_metrics(src_frames, raw_gen, gm_frames, a_garment_all, s0, s1, ref_info)
            reason = _classify_residual_metrics(before, ref_sat)
            if reason:
                pending_items.append(([sm], s0, s1, 0, 0, [reason]))
                continue
            if nf <= 32:
                continue

            # Sliding sub-window scan across long continuous shots so partial failures never get masked by shot averaging
            starts = list(range(s0, max(s0, s1 - win_len + 1) + 1, stride))
            tail_start = s1 - win_len + 1
            if tail_start > s0 and (not starts or starts[-1] != tail_start):
                starts.append(tail_start)
            flagged_wins: list[tuple[int, int, str]] = []
            for w0 in starts:
                w1 = min(s1, w0 + win_len - 1)
                w_met = _measure_shot_grey_metrics(src_frames, raw_gen, gm_frames, a_garment_all, w0, w1, ref_info)
                w_reason = _classify_residual_metrics(w_met, ref_sat)
                if w_reason:
                    flagged_wins.append((w0, w1, w_reason))
            if not flagged_wins:
                continue

            sub_spans: list[tuple[int, int, set[str]]] = []
            for w0, w1, w_reason in flagged_wins:
                if sub_spans and w0 <= sub_spans[-1][1] + 8:
                    pa, pb, prs = sub_spans[-1]
                    prs.add(w_reason)
                    sub_spans[-1] = (pa, max(pb, w1), prs)
                else:
                    sub_spans.append((w0, w1, {w_reason}))

            flagged_len = sum(b - a + 1 for a, b, _ in sub_spans)
            use_localized_p2 = pass_idx == 1 and nf >= 40 and flagged_len < int(0.45 * nf)
            if use_localized_p2:
                for a, b, prs in sub_spans:
                    ra = max(s0, a - 6)
                    rb = min(s1, max(b + 6, ra + 21))
                    ra = max(s0, min(ra, rb - 21))
                    bl = a - ra
                    br = min(6, rb - b) if rb > b else 0
                    pending_items.append(([sm], ra, rb, bl, br, sorted(f"subwindow_p2:{r}" for r in prs)))
            elif nf <= 140 or flagged_len >= int(0.55 * nf):
                all_rs = sorted(set(f"subwindow_promoted:{r}" for _, _, prs in sub_spans for r in prs))
                pending_items.append(([sm], s0, s1, 0, 0, all_rs))
            else:
                pad = 6
                for a, b, prs in sub_spans:
                    ra = max(s0, a - pad)
                    rb = min(s1, b + pad)
                    pending_items.append(([sm], ra, rb, a - ra, rb - b, sorted(f"subwindow:{r}" for r in prs)))

        if not pending_items:
            if pass_idx > 0:
                print(f"[tryon-v3.2] Stage 5.5 pass {pass_idx + 1} verification PASSED (0 residuals remaining).", flush=True)
            break

        # Merge adjacent full-shot flagged items ONLY when at least one is a flash-split micro-shot (<22f) and combined <= 96f
        merged_spans: list[tuple[list[dict[str, Any]], int, int, int, int, list[str]]] = []
        for item in pending_items:
            shots_i, s0_i, s1_i, bl_i, br_i, rs_i = item
            if merged_spans:
                p_shots, p_s0, p_s1, p_bl, p_br, p_rs = merged_spans[-1]
                prev_len = p_s1 - p_s0 + 1
                cur_len = s1_i - s0_i + 1
                combined_len = s1_i - p_s0 + 1
                if (
                    bl_i == 0 and br_i == 0
                    and p_bl == 0 and p_br == 0
                    and (s0_i - p_s1 <= 2)
                    and (prev_len < 22 or cur_len < 22)
                    and combined_len <= 96
                ):
                    merged_spans[-1] = (p_shots + shots_i, p_s0, s1_i, 0, 0, sorted(set(p_rs + rs_i)))
                    continue
            merged_spans.append(item)

        for span_shots, span_s0, span_s1, blend_left, blend_right, reasons in merged_spans:
            first_sm, last_sm = span_shots[0], span_shots[-1]
            first_idx, last_idx = int(first_sm["index"]), int(last_sm["index"])
            before_span = _measure_shot_grey_metrics(src_frames, raw_gen, gm_frames, a_garment_all, span_s0, span_s1, ref_info)
            if blend_left > 0 or blend_right > 0:
                rdir = work_dir / f"retry_sub_s{first_idx:02d}_f{span_s0:03d}_{span_s1:03d}{dir_suf}"
                label = f"subspan s{first_idx:02d} f{span_s0:03d}..f{span_s1:03d} (p{pass_idx + 1})"
            elif len(span_shots) == 1:
                rdir = work_dir / f"retry_grey_s{first_idx:02d}_f{span_s0:03d}_{span_s1:03d}{dir_suf}"
                label = f"shot {first_idx:02d} (p{pass_idx + 1})"
            else:
                rdir = work_dir / f"retry_span_s{first_idx:02d}_{last_idx:02d}_f{span_s0:03d}_{span_s1:03d}{dir_suf}"
                label = f"span s{first_idx:02d}..s{last_idx:02d} (p{pass_idx + 1})"
            print(
                f"[tryon-v3.2] Stage 5.5 residual DETECTED: {label} f{span_s0:03d}..f{span_s1:03d} "
                f"(mad={before_span['mannequin_mad']:.2f}, src_mad={before_span['src_mad']:.2f}, "
                f"sat={before_span['sat_mean']:.1f}, ab_src={before_span['ab_to_src']:.1f}, ab_ref={before_span['ab_to_ref']:.1f}, "
                f"hue_ref={before_span['hue_ov_ref']:.2f}, low_sat={int(before_span['low_sat_frames'])}/{int(before_span['eval_frames'])}, "
                f"blend=({blend_left},{blend_right}), reasons={reasons}) -> retrying isolated (--cfg {eff_cfg:g} + negative prompt)",
                flush=True,
            )
            r_out, r_rep = _run_unified_openjutsu_batch(
                src_frames[span_s0 : span_s1 + 1],
                a_garment_all[span_s0 : span_s1 + 1],
                span_shots, span_s0, clean_ref_png, drape_anchor_png, garment_desc, lap_480,
                rdir, fps_str,
                work_w=work_w, work_h=work_h, need_relay=need_relay,
                dd_softness=dd_softness, cfg=eff_cfg, seed=seed + seed_off + first_idx + (span_s0 if (blend_left or blend_right) else 0),
                reuse_patches=reuse_patches,
                prompt_neg=neg_prompt,
                raw_stem=raw_stem,
            )
            n_r = len(r_out)
            for off, fr in enumerate(r_out):
                idx_g = span_s0 + off
                if blend_left > 0 and off < blend_left:
                    wt = float(0.5 - 0.5 * math.cos(math.pi * float(off + 1) / float(blend_left + 1)))
                    raw_gen[idx_g] = np.clip(
                        np.round(raw_gen[idx_g].astype(np.float32) * (1.0 - wt) + fr.astype(np.float32) * wt),
                        0, 255,
                    ).astype(np.uint8)
                elif blend_right > 0 and off >= n_r - blend_right:
                    k_from_end = n_r - 1 - off
                    wt = float(0.5 - 0.5 * math.cos(math.pi * float(k_from_end + 1) / float(blend_right + 1)))
                    raw_gen[idx_g] = np.clip(
                        np.round(raw_gen[idx_g].astype(np.float32) * (1.0 - wt) + fr.astype(np.float32) * wt),
                        0, 255,
                    ).astype(np.uint8)
                else:
                    raw_gen[idx_g] = fr
            after_span = _measure_shot_grey_metrics(src_frames, raw_gen, gm_frames, a_garment_all, span_s0, span_s1, ref_info)
            print(
                f"[tryon-v3.2] Stage 5.5 {label} repaired: gm_mad {before_span['mannequin_mad']:.2f}->{after_span['mannequin_mad']:.2f}, "
                f"src_mad {before_span['src_mad']:.2f}->{after_span['src_mad']:.2f}, "
                f"sat {before_span['sat_mean']:.1f}->{after_span['sat_mean']:.1f}, "
                f"ab_ref {before_span['ab_to_ref']:.1f}->{after_span['ab_to_ref']:.1f}, "
                f"hue_ref {before_span['hue_ov_ref']:.2f}->{after_span['hue_ov_ref']:.2f}, "
                f"low_sat {int(before_span['low_sat_frames'])}->{int(after_span['low_sat_frames'])}",
                flush=True,
            )
            retries.append({
                "pass": pass_idx + 1,
                "shot_indices": [int(s["index"]) for s in span_shots],
                "shot_index": first_idx,
                "start": span_s0,
                "end": span_s1,
                "frames": span_s1 - span_s0 + 1,
                "blend_left": blend_left,
                "blend_right": blend_right,
                "reason": ",".join(reasons),
                "ref_sat": round(ref_sat, 2),
                "before": before_span,
                "after": after_span,
                "batch": r_rep,
            })
    return raw_gen, retries


def _build_3panel_compare(
    src_frames: list[np.ndarray],
    mid_frames: list[np.ndarray],
    mid_label: str,
    final_frames: list[np.ndarray],
    final_label: str,
    out_mp4: Path,
    audio_src: Path,
    work_dir: Path,
    fps_str: str,
) -> None:
    panels: list[np.ndarray] = []
    n = len(src_frames)
    h, w = src_frames[0].shape[:2]
    pw, ph = 480, max(120, (int(round(480 * h / max(1, w))) // 2) * 2)
    for i in range(n):
        row = []
        for img, lbl in ((src_frames[i], "SOURCE"), (mid_frames[i], mid_label), (final_frames[i], final_label)):
            p = cv2.resize(img, (pw, ph), interpolation=cv2.INTER_AREA)
            cv2.rectangle(p, (6, 6), (min(pw - 6, 300), 32), (0, 0, 0), -1)
            cv2.putText(p, lbl, (12, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.54, (120, 255, 160), 2, cv2.LINE_AA)
            row.append(p)
        panels.append(np.hstack(row))
    tmp_cmp = work_dir / "compare_3panel_silent.mp4"
    _write_frames_mp4(panels, tmp_cmp, fps_str, crf=18)
    _mux_audio_no_shortest(tmp_cmp, audio_src, out_mp4)


def main(argv: list[str] | None = None) -> int:
    _ensure_temp()
    ap = argparse.ArgumentParser(description="Universal Garment Try-On v3 (OpenJutsu Anatomical Clothes-Only + Ref2VA base_25).")
    ap.add_argument("--mode", choices=("hybrid", "openjutsu_full", "wearact_only"), default="hybrid")
    ap.add_argument("--input-video", type=Path, required=True)
    ap.add_argument("--reference-image", type=Path, required=True)
    ap.add_argument("--garment-desc", default="")
    ap.add_argument("--prompt", default="")
    ap.add_argument("--masks-npz", type=Path, default=None, help="Optional precomputed target-wearer person masks.")
    ap.add_argument("--track-text", default="person", help="SAM3 prompt when --masks-npz is omitted.")
    ap.add_argument("--exclude-prompts", default="head,hair,face,hand,submachine gun,gun", help="Comma-separated SAM3 classes kept untouched.")
    ap.add_argument("--wearact-video", type=Path, default=None, help="Legacy optional comparison video (unused for synthesis in v3).")
    ap.add_argument("--compare-mid-video", type=Path, default=None, help="Optional previous-version MP4 for 3-panel comparison.")
    ap.add_argument("--compare-mid-label", default="Prev v2")
    ap.add_argument("--continuity-ref", type=Path, default=None, help="Optional pre-matted garment anchor PNG for <Picture 2>.")
    ap.add_argument("--output-video", type=Path, required=True)
    ap.add_argument("--compare-video", type=Path, default=None)
    ap.add_argument("--work-dir", type=Path, default=None)
    ap.add_argument("--report-json", type=Path, default=None)
    ap.add_argument("--repair-mad-threshold", type=float, default=11.0, help="Retained for CLI compatibility.")
    ap.add_argument("--grow-px", type=int, default=14)
    ap.add_argument("--feather-px", type=int, default=12)
    ap.add_argument("--dd-softness", type=float, default=0.55)
    ap.add_argument("--cfg", type=float, default=1.0)
    ap.add_argument("--detail-contrast", type=float, default=0.0, help="0.0 = auto film-stock match (when --auto-film-match enabled).")
    ap.add_argument("--no-auto-film-match", dest="auto_film_match", action="store_false")
    ap.add_argument("--score-threshold", type=float, default=0.25)
    ap.add_argument("--max-batch-frames", type=int, default=362)
    ap.add_argument("--seed", type=int, default=202622)
    ap.add_argument("--prepare-only", action="store_true")
    ap.add_argument("--reuse-sam3", action="store_true")
    ap.add_argument("--reuse-patches", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    excl_list = [x.strip() for x in args.exclude_prompts.split(",") if x.strip()]
    if args.dry_run:
        print(json.dumps({
            "version": "v3.2_seamfree_subwindow",
            "mode": args.mode,
            "input_video": str(args.input_video),
            "reference_image": str(args.reference_image),
            "output_video": str(args.output_video),
            "masks_npz": str(args.masks_npz) if args.masks_npz else "",
            "track_text": args.track_text,
            "exclude_prompts": excl_list,
            "grow_px": args.grow_px,
            "feather_px": args.feather_px,
            "dd_softness": args.dd_softness,
            "cfg": args.cfg,
            "detail_contrast": args.detail_contrast,
            "auto_film_match": args.auto_film_match,
        }, indent=2, ensure_ascii=False))
        return 0

    work_dir = args.work_dir or (DEFAULT_TEMP_DIR / f"garment_tryon_v3_{args.output_video.stem}")
    work_dir.mkdir(parents=True, exist_ok=True)
    src_frames, fps, fps_str = _read_video_bgr(args.input_video)
    h, w = src_frames[0].shape[:2]
    n_total = len(src_frames)
    amb = _measure_video_ambience(src_frames)
    shots = _partition_all_shots(src_frames)
    garment_desc = _extract_clean_garment_desc(args.prompt, args.garment_desc)
    print(f"[tryon-v3] Input {w}x{h} {n_total}f @ {fps:.3f} fps | shots={len(shots)} | ambience={amb}", flush=True)

    pre_pm = _load_masks_u8(args.masks_npz, n_total, h, w) if (args.masks_npz is not None and args.masks_npz.is_file()) else None

    # Stages 1-3 (single SAM3 CUDA load)
    s123 = _run_unified_sam3_pipeline(
        src_frames=src_frames,
        reference_image=args.reference_image,
        shots=shots,
        track_text=args.track_text,
        exclude_prompts=excl_list,
        precomputed_person_masks=pre_pm,
        ambient_luma=amb["ambient_luma"],
        video_p99_luma=amb["p99_luma"],
        work_dir=work_dir,
        fps_str=fps_str,
        score_threshold=args.score_threshold,
        reuse_cache=args.reuse_sam3,
    )
    clean_ref_png = s123["clean_garment_ref"]
    person_masks = s123["person_masks"]
    id_head_hair = s123["id_head_hair"]
    id_face = s123["id_face"]
    fg_props = s123["fg_props"]
    shield_masks = s123["shield_masks"]
    sam_meta = s123["meta"]
    shot_meta = sam_meta["shots"]

    g_core_all, s_inner_gen_all, s_inner_comp_all, a_garment_all = _build_asymmetric_garment_masks(
        person_masks, id_head_hair, id_face, fg_props, shield_masks, shot_meta,
        grow_px=args.grow_px, feather_px=args.feather_px,
    )
    gm_frames = _build_grey_mannequin_frames(src_frames, a_garment_all)

    preview_mp4 = args.output_video.with_name(args.output_video.stem + "_mask_preview.mp4")
    preview_jpg = args.output_video.with_name(args.output_video.stem + "_mask_preview.jpg")
    preview_keep = ((s_inner_gen_all > 0.5) & (~(shield_masks > 127))).astype(np.uint8) * 255
    _render_full_mask_preview(
        src_frames, a_garment_all, preview_keep, shield_masks, gm_frames, shot_meta,
        preview_mp4, preview_jpg, fps_str,
    )
    print(f"[tryon-v3] Mandatory full mask preview saved: {preview_mp4} & {preview_jpg}", flush=True)

    work_w, work_h, need_relay = _resolve_work_size(w, h)
    batches = _group_shots_into_batches(shot_meta, max_batch_frames=args.max_batch_frames)
    eff_dc_preview = args.detail_contrast if abs(args.detail_contrast) > 1e-4 else (float(np.clip((amb["lap_480"] - 140.0) / 380.0, -0.22, 0.0)) if args.auto_film_match else 0.0)

    if args.prepare_only:
        rep = {
            "version": "v3.2_seamfree_subwindow",
            "mode": args.mode,
            "prepare_only": True,
            "ambience": amb,
            "clean_garment_ref": str(clean_ref_png),
            "clean_garment_meta": {k: v for k, v in sam_meta.items() if k != "shots"},
            "mask_preview_mp4": str(preview_mp4),
            "mask_preview_jpg": str(preview_jpg),
            "effective_detail_contrast": round(eff_dc_preview, 3),
            "batches": [(a, b) for a, b, _ in batches],
            "shots": shot_meta,
        }
        rep_path = args.report_json or args.output_video.with_suffix(".report.json")
        rep_path.write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"[tryon-v3] PREPARE_ONLY complete -> {rep_path}", flush=True)
        return 0

    # Stage 4: WearAct drape anchor (hybrid) OR shot-safe WearAct per active shot (wearact_only)
    drape_anchor_png: Path | None = None
    grey_retries: list[dict[str, Any]] = []
    if args.mode == "wearact_only":
        raw_gen = [f.copy() for f in src_frames]
        wa_w = ((w + 31) // 32) * 32
        wa_h = ((h + 31) // 32) * 32
        for sm in shot_meta:
            if not sm.get("active"):
                continue
            s0, s1 = int(sm["start"]), int(sm["end"])
            sdir = work_dir / f"wearact_shot_{sm['index']:02d}"
            sdir.mkdir(parents=True, exist_ok=True)
            in_sub = sdir / "src.mp4"
            out_sub = sdir / "wa.mp4"
            _write_frames_mp4(src_frames[s0 : s1 + 1], in_sub, fps_str, crf=10)
            subprocess.run([
                str(_resolve_cuda_py()), "-B", "-u", "-X", "utf8", str(REPO_ROOT / "tools" / "wearact_tryon.py"),
                "--input-video", str(in_sub), "--reference-image", str(clean_ref_png),
                "--prompt", f"Dress the person in {garment_desc} from [image1], preserving face, hair, hands, and lighting.",
                "--output-video", str(out_sub), "--width", str(wa_w), "--height", str(wa_h),
                "--no-audio", "--seed", str(args.seed),
            ], check=True)
            wf, _, _ = _read_video_bgr(out_sub)
            for off in range(min(len(wf), s1 - s0 + 1)):
                raw_gen[s0 + off] = cv2.resize(wf[off], (w, h), interpolation=cv2.INTER_CUBIC) if wf[off].shape[:2] != (h, w) else wf[off]
        batch_reports: list[dict[str, Any]] = []
    else:
        if args.mode == "hybrid":
            if args.continuity_ref is not None and args.continuity_ref.is_file():
                drape_anchor_png = args.continuity_ref
            else:
                drape_anchor_png = _synthesize_wearact_drape_anchor(
                    src_frames, person_masks, shot_meta, clean_ref_png, garment_desc,
                    int(sam_meta["l_bg"]), amb["p99_luma"], work_dir, fps_str, args.seed,
                    reuse_cache=args.reuse_patches,
                )
        _print_preflight(
            mode=args.mode, input_video=args.input_video, w=w, h=h, work_w=work_w, work_h=work_h,
            n_total=n_total, batches=batches, clean_ref=clean_ref_png, anchor_png=drape_anchor_png,
            grow_px=args.grow_px, feather_px=args.feather_px, dd_softness=args.dd_softness,
            cfg=args.cfg, lap_480=amb["lap_480"], eff_dc=eff_dc_preview, exclude_prompts=excl_list,
        )
        # Stage 5: Unified OpenJutsu Clothes-Only Ref2VA base_25
        raw_gen = [f.copy() for f in src_frames]
        batch_reports = []
        prompt_copy = args.output_video.with_name(args.output_video.stem + "_prompt.txt")
        for bi, (b0, b1, b_shots) in enumerate(batches):
            if not any(s.get("active") for s in b_shots):
                continue
            bdir = work_dir / f"batch_{bi:02d}_f{b0:03d}_{b1:03d}"
            b_out, b_rep = _run_unified_openjutsu_batch(
                src_frames[b0 : b1 + 1],
                a_garment_all[b0 : b1 + 1],
                b_shots, b0, clean_ref_png, drape_anchor_png, garment_desc, amb["lap_480"],
                bdir, fps_str,
                work_w=work_w, work_h=work_h, need_relay=need_relay,
                dd_softness=args.dd_softness, cfg=args.cfg, seed=args.seed + bi,
                prompt_out_copy=prompt_copy if bi == 0 else None,
                reuse_patches=args.reuse_patches,
            )
            for off, fr in enumerate(b_out):
                raw_gen[b0 + off] = fr
            batch_reports.append(b_rep)

        # Stage 5.5: Universal grey-mannequin residual guard (isolated retry at higher CFG + negative prompt)
        raw_gen, grey_retries = _detect_and_repair_grey_residual_shots(
            src_frames, raw_gen, gm_frames, a_garment_all, shot_meta,
            clean_ref_png, drape_anchor_png, garment_desc, amb["lap_480"],
            work_dir, fps_str,
            work_w=work_w, work_h=work_h, need_relay=need_relay,
            dd_softness=args.dd_softness, seed=args.seed,
            reuse_patches=args.reuse_patches,
        )

    # Stage 6: Adaptive film-stock integration & pixel-exact soft composite onto native SOURCE
    final_frames, comp_meta = _integrate_and_composite(
        src_frames, raw_gen, g_core_all, s_inner_comp_all, shot_meta,
        grow_px=args.grow_px, feather_px=args.feather_px,
        lap_480=amb["lap_480"], detail_contrast=args.detail_contrast,
        auto_film_match=args.auto_film_match,
    )

    tmp_final = work_dir / "v3_final_silent.mp4"
    _write_frames_mp4(final_frames, tmp_final, fps_str, crf=12)
    _mux_audio_no_shortest(tmp_final, args.input_video, args.output_video)

    if args.compare_video is not None:
        mid_path = args.compare_mid_video or args.wearact_video
        if mid_path is not None and mid_path.is_file():
            mid_frames, _, _ = _read_video_bgr(mid_path)
            mid_lbl = args.compare_mid_label
            if len(mid_frames) < n_total:
                mid_frames = mid_frames + [mid_frames[-1]] * (n_total - len(mid_frames))
        else:
            mid_frames = raw_gen
            mid_lbl = "Raw Generated"
        _build_3panel_compare(
            src_frames, mid_frames[:n_total], mid_lbl, final_frames, "Universal v3.2",
            args.compare_video, args.input_video, work_dir, fps_str,
        )

    rep = {
        "version": "v3.2_seamfree_subwindow",
        "mode": args.mode,
        "input_video": str(args.input_video),
        "reference_image": str(args.reference_image),
        "clean_garment_ref": str(clean_ref_png),
        "drape_anchor_png": str(drape_anchor_png) if drape_anchor_png else "",
        "output_video": str(args.output_video),
        "compare_video": str(args.compare_video) if args.compare_video else "",
        "mask_preview_mp4": str(preview_mp4),
        "mask_preview_jpg": str(preview_jpg),
        "frames": n_total,
        "ambience": amb,
        "clean_garment_meta": {k: v for k, v in sam_meta.items() if k != "shots"},
        "composite": comp_meta,
        "shots": shot_meta,
        "batches": batch_reports,
        "grey_retries": grey_retries,
    }
    rep_path = args.report_json or args.output_video.with_suffix(".report.json")
    rep_path.write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[tryon-v3] DONE -> {args.output_video} ({n_total}f) | composite={comp_meta}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
