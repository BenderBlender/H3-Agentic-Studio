"""Native 2D Tessera tiled latent refinement & RefVSR #452 on top of Tela 0.5.26-hq CLI."""

from __future__ import annotations

import argparse
from contextlib import ExitStack
from functools import reduce
import hashlib
import json
import logging
from math import lcm
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import wave
from typing import Any

import numpy as np
from safetensors.numpy import load_file as load_np_safetensors, save_file as save_np_safetensors

_TOOLS_DIR = Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from h3_regenerate_tiles import (  # noqa: E402
    DECODE_SIGMAS,
    LATENT_PIXELS,
    cosine_overlap,
    shared_noise_canvas,
    spatial_spans,
    tela_noise,
)
from h3_regenerate_workflow import (  # noqa: E402
    DEFAULT_REF_IMAGE_SIZE,
    FPS,
    MAX_FRAMES,
    MODEL_FILES,
    REFINE_SEED,
    REFINE_SPARK,
    REFINE_VAE_ENCODE,
    ROOT,
    TURBO_8STEP_LORA,
    WINDOW_FRAMES,
    add_ref_size_options,
    format_preflight_summary,
    ic_prompt,
    normalize_ref_size,
    publish_video,
    resolve_ref_megapixels,
    resolve_ref_size_options,
    spark_mode,
)


LOG = logging.getLogger("tela.tessera")

CELL = LATENT_PIXELS  # 16 px per latent cell
PATCH = 2             # 2 latent cells per H3 DiT patch
UNIT = CELL * PATCH   # 32 px DiT alignment unit
GROUP_PHASE = 5       # H3 FRAME_PER_TOKEN cycle length in latent frames
SAMPLE_RATE = 32000

SPATIAL_CAPS = {
    "high_vram": 1024,
    "low_vram": 768,
}

TAOMATE_LORA = "loras/H3/TaoMate-H3/KJ/minimax_h3_taomate_3step_lora_avg_rank_19_bf16.safetensors"
LMS_LORA = "loras/H3/Minimax-H3-ComfyUI/loras/minimax_h3_lms_v1.0_r64.safetensors"
REFVSR_R128_LORA = "loras/taomate_refvsr_r128_fp32.safetensors"
VIDEO_VAE_FP16 = "vae/H3/minimax_h3_video_vae_fp16.safetensors"
VIDEO_VAE_MT_FP16 = "vae/minimax_h3_video_vae_mt_fp16.safetensors"
VIDEO_VAE_MT_ALT = "vae/H3/minimax_h3_video_vae_mt_fp16.safetensors"
UPSCALER_2D_CONV_V1 = "latent_upscale_models/minimax_h3_latent_upscaler_2d_conv_v1_bf16.safetensors"
REFVSR_UPSAMPLER_FP32 = "latent_upscale_models/taomate_refvsr_upsampler_fp32.safetensors"
BT709_ARGS = ("-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709")

_DECODE_CAP_CACHE: dict[Path, bool] = {}

ZERO_HISTORY_SAMPLERS = frozenset({"lcm", "euler", "piflow", "res_2s", "euler_ancestral"})
VALID_SAMPLERS = frozenset({
    "lcm", "euler", "piflow", "res_multistep", "res_2s",
    "er_sde", "euler_ancestral", "dpmpp_2m", "dpmpp_2m_sde", "dpmpp_3m_sde",
})

RECIPES: dict[str, dict[str, Any]] = {
    "tessera_lms": {
        "model": "ref2va",
        "sampler": "euler",
        "knots": (0.90, 0.65, 0.35, 0.0),
        "shift": "6/6",
        "default_video_ref_crop": "per_tile",
        "default_spark": False,
        "loras": ((TAOMATE_LORA, 1.0, "branch"), (LMS_LORA, 0.85, "branch")),
        "fine_below_sigma": 0.0,
    },
    "tessera_lms_hq5": {
        "model": "ref2va",
        "sampler": "euler",
        "knots": (0.75, 0.55, 0.35, 0.18, 0.06, 0.0),
        "shift": "6/6",
        "default_video_ref_crop": "per_tile",
        "default_spark": False,
        "loras": ((TAOMATE_LORA, 1.0, "branch"), (LMS_LORA, 0.85, "branch")),
        "fine_below_sigma": 0.0,
    },
    "tessera_lms_hq6": {
        "model": "ref2va",
        "sampler": "euler",
        "knots": (0.90, 0.74, 0.58, 0.40, 0.20, 0.0),
        "shift": "6/6",
        "default_video_ref_crop": "per_tile",
        "default_spark": False,
        "loras": ((TAOMATE_LORA, 1.0, "branch"), (LMS_LORA, 0.85, "branch")),
        "fine_below_sigma": 0.0,
    },
    "tessera_refvsr_hq": {
        "model": "ref2va",
        "sampler": "euler",
        "knots": (0.50, 0.32, 0.16, 0.0),
        "shift": "6/6",
        "default_video_ref_crop": "per_tile",
        "default_spark": False,
        "loras": ((REFVSR_R128_LORA, 1.0, "branch"),),
        "fine_below_sigma": 0.0,
    },
    "taomate_refvsr": {
        "model": "ref2va",
        "sampler": "euler",
        "knots": (0.50, 0.25, 0.0),
        "shift": "6/6",
        "default_video_ref_crop": "off",
        "default_spark": False,
        "loras": ((REFVSR_R128_LORA, 1.0, "branch"),),
        "fine_below_sigma": 0.0,
        "standalone_refvsr": True,
        "refvsr_steps": 2,
        "refvsr_denoise": 0.5,
    },
    "tessera_split": {
        "model": "ref2va",
        "sampler": "euler",
        "knots": (1.0, 0.7, 0.4, 0.0),
        "shift": "6/6",
        "default_video_ref_crop": "per_tile",
        "loras": ((TAOMATE_LORA, 1.0, "branch"), (LMS_LORA, 1.0, "branch")),
        "fine_below_sigma": 0.75,
        "head_sampler": "er_sde",
        "head_loras": ((TAOMATE_LORA, 1.0, "branch"), (LMS_LORA, 0.75, "branch")),
    },
    "regen_std_nosharp": {
        "model": "fl2va",
        "sampler": "euler",
        "knots": (0.48, 0.40, 0.30, 0.18, 0.08, 0.0),
        "shift": "6/6",
        "default_video_ref_crop": "off",
        "loras": ((MODEL_FILES["lora"], 1.0, "branch"),),
        "fine_below_sigma": 0.0,
    },
    "turbo8_nosharp": {
        "model": "fl2va",
        "sampler": "euler",
        "knots": (0.48, 0.40, 0.30, 0.18, 0.08, 0.0),
        "shift": "6/6",
        "default_video_ref_crop": "off",
        "loras": ((TURBO_8STEP_LORA, 0.8, "branch"),),
        "fine_below_sigma": 0.0,
    },
    "custom": {
        "model": "ref2va",
        "sampler": "euler",
        "knots": (),
        "shift": "6/6",
        "default_video_ref_crop": "off",
        "loras": (),
        "fine_below_sigma": 0.0,
    },
}


class GeometryError(ValueError):
    """Raised when image, tile, border, or mask coordinates violate H3 alignment."""


def command(*args: Any, env: dict[str, str] | None = None, cwd: Path | None = None) -> None:
    """Run an external command, raising on non-zero exit."""
    subprocess.run([str(arg) for arg in args], check=True, env=env, cwd=str(cwd) if cwd else None)


def probe(path: Path, ffprobe: Path) -> dict[str, Any]:
    """Inspect media streams via ffprobe JSON output."""
    info = subprocess.check_output([
        str(ffprobe), "-v", "error", "-show_streams", "-of", "json", str(path),
    ])
    return json.loads(info)


def video_stream(info: dict[str, Any]) -> dict[str, Any]:
    """Return the first video stream descriptor or raise ValueError."""
    stream = next((item for item in info.get("streams", []) if item.get("codec_type") == "video"), None)
    if stream is None:
        raise ValueError("The input has no video stream")
    return stream


def padded_frames(count: int) -> int:
    """Round pixel frame count up to the causal H3 VAE 5 + 17*k grid."""
    return 5 + 17 * max(0, (count - 5 + 16) // 17)


def parse_size(value: str) -> tuple[int, int]:
    """Parse WIDTHxHEIGHT validating positive 32 px grid alignment."""
    try:
        width, height = map(int, value.lower().split("x"))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("--size must be WIDTHxHEIGHT") from exc
    if min(width, height) < UNIT or width % UNIT or height % UNIT:
        raise argparse.ArgumentTypeError("--size dimensions must be positive multiples of 32")
    return width, height


def parse_knots_csv(raw: str) -> tuple[float, ...]:
    """Parse comma-separated strictly decreasing sigma schedule ending at >= 0."""
    parts = [p.strip() for p in str(raw or "").split(",") if p.strip()]
    if len(parts) < 2:
        raise ValueError("knots must contain at least 2 comma-separated floats")
    vals = tuple(float(p) for p in parts)
    if not all(np.isfinite(vals)):
        raise ValueError("knots contain non-finite values")
    if any(vals[i] <= vals[i + 1] for i in range(len(vals) - 1)):
        raise ValueError(f"knots must strictly decrease: {vals}")
    if vals[0] > 1.0 or vals[-1] < 0.0:
        raise ValueError(f"knots must lie within [0, 1]: {vals}")
    return vals


def write_silence(path: Path, frames: int) -> None:
    """Write a stereo 32 kHz silent WAV matching the padded clip duration."""
    with wave.open(str(path), "wb") as stream:
        stream.setparams((2, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
        stream.writeframes(bytes(4 * round(frames * SAMPLE_RATE / FPS)))


ENHANCE_STYLE_PHRASES: dict[str, str] = {
    "author_photo": "Enhance this video with sharp, crisp details while preserving a natural photorealistic appearance.",
    "cartoon_2d": (
        "Enhance this 2D hand-painted animated video with sharp ink outlines, crisp brushstrokes, clear eyes, "
        "and rich painted textures while preserving the exact stylized cartoon look, colors, lighting, framing, "
        "and exact mouth shapes synchronized to the audio. Do not make it photorealistic. "
        "Do not open closed mouths or invent unprompted facial expressions."
    ),
    "stylized_3d": (
        "Enhance this stylized 3D animated video with crisp surface details, clean specular highlights, "
        "sharp character silhouettes, and rich materials while preserving the exact CGI art direction, colors, "
        "lighting, and exact mouth shapes synchronized to the audio. Do not convert to photorealistic live action. "
        "Do not open closed mouths or invent facial expressions."
    ),
    "neutral_preserve": (
        "Enhance this video with sharper, cleaner details and reduced compression artifacts while faithfully "
        "preserving the exact visual style, art medium, color palette, framing, facial expressions, "
        "and exact lip movements of the original video. Do not invent new expressions or open closed mouths."
    ),
    "preserve_dialogue": (
        "Enhance this video with crisp, clean details while strictly preserving the original visual style, "
        "colors, lighting, character identity, and exact mouth shapes and lip-sync timing from the audio track. "
        "Keep closed mouths closed during silence."
    ),
}
AUDIO_MODES: tuple[str, ...] = ("auto", "input", "silence")


def _has_audio_stream(info: dict[str, Any]) -> bool:
    return any(item.get("codec_type") == "audio" for item in info.get("streams", []))


def prepare_audio_wav(
    ffmpeg: Path,
    ffprobe: Path,
    src_mp4: Path,
    dst_wav: Path,
    frames: int,
    *,
    start_frame: int = 0,
    fps: float = FPS,
    audio_mode: str = "auto",
    env: dict[str, str] | None = None,
    dry_run: bool = False,
) -> tuple[str, str | None]:
    """Extract time-aligned stereo 32 kHz PCM WAV from `src_mp4` (padded with silence), or write silence."""
    mode = str(audio_mode or "auto").strip().lower()
    if mode not in AUDIO_MODES:
        raise ValueError(f"Unsupported --audio-mode: {audio_mode!r} (choices: {', '.join(AUDIO_MODES)})")
    if mode == "silence":
        if not dry_run:
            write_silence(dst_wav, frames)
        return "silence", None
    has_audio = _has_audio_stream(probe(src_mp4, ffprobe))
    if not has_audio:
        if not dry_run:
            write_silence(dst_wav, frames)
        return "silence", "input has no audio stream"
    if not dry_run:
        target_dur = frames / float(fps)
        cmd = [str(ffmpeg), "-nostdin", "-v", "error", "-y"]
        if start_frame > 0:
            cmd.extend(["-ss", f"{start_frame / float(fps):.6f}"])
        cmd.extend([
            "-i", str(src_mp4),
            "-map", "0:a:0",
            "-vn",
            "-af", f"apad=whole_dur={target_dur:.6f}",
            "-t", f"{target_dur:.6f}",
            "-ar", str(SAMPLE_RATE),
            "-ac", "2",
            "-c:a", "pcm_s16le",
            str(dst_wav),
        ])
        command(*cmd, env=env)
    return "input", None


def export_video(
    ffmpeg: Path,
    ffprobe: Path,
    rendered: Path,
    source: Path,
    output: Path,
    count: int,
    width: int,
    height: int,
    *,
    export_crf: int = 15,
    export_preset: str = "fast",
) -> None:
    """Trim padded frames to exact draft count, enforce BT.709 signaling, and mux original soundtrack."""
    streams = probe(source, ffprobe)["streams"]
    audio_codec = next((item["codec_name"] for item in streams if item["codec_type"] == "audio"), None)
    rendered_info = video_stream(probe(rendered, ffprobe))
    needs_reencode = (
        int(rendered_info["nb_frames"]) != count
        or rendered_info.get("pix_fmt") != "yuv420p"
        or rendered_info.get("color_space") != "bt709"
    )
    video_options = ["-c:v", "copy"]
    if needs_reencode:
        vf = (
            f"trim=end_frame={count},setpts=PTS-STARTPTS,setsar=1"
            if int(rendered_info["nb_frames"]) != count
            else "setsar=1"
        )
        video_options = [
            "-vf", vf,
            "-c:v", "libx264", "-crf", str(int(export_crf)), "-preset", str(export_preset),
            "-pix_fmt", "yuv420p", *BT709_ARGS,
        ]
    command(
        ffmpeg, "-nostdin", "-v", "error", "-i", rendered, "-i", source,
        "-map", "0:v:0", "-map", "1:a:0?", *video_options,
        "-c:a", "copy" if audio_codec == "aac" else "aac",
        "-t", f"{count / FPS:.9f}", "-movflags", "+faststart", output,
    )
    info = probe(output, ffprobe)
    video = video_stream(info)
    if (video["width"], video["height"], int(video["nb_frames"])) != (width, height, count):
        raise RuntimeError(f"Exported video does not match the {count}-frame {width}x{height} refine")
    if audio_codec and not any(item["codec_type"] == "audio" for item in info["streams"]):
        raise RuntimeError("The draft's soundtrack is missing from the export")


def load_latent_video(path: Path) -> np.ndarray:
    """Load an H3 latent tensor [24, T, H, W] (accepting F32, F16, or BF16) without torch."""
    with path.open("rb") as fh:
        raw_len = fh.read(8)
        if len(raw_len) < 8:
            raise ValueError(f"Truncated safetensors header: {path}")
        hdr_len = struct.unpack("<Q", raw_len)[0]
        header = json.loads(fh.read(hdr_len).decode("utf-8"))
        data_start = 8 + hdr_len
        tensor_keys = [k for k in header.keys() if k != "__metadata__"]
        key = next((cand for cand in ("video", "latent", "samples") if cand in header), None)
        if key is None:
            raise KeyError(f"Missing 'video' latent tensor in {path.name}; keys={tensor_keys}")
        meta = header[key]
        dtype = meta.get("dtype")
        shape = tuple(int(d) for d in meta.get("shape", ()))
        offsets = meta.get("data_offsets")
        if dtype == "BF16":
            fh.seek(data_start + int(offsets[0]))
            nbytes = int(offsets[1]) - int(offsets[0])
            raw_u16 = np.frombuffer(fh.read(nbytes), dtype=np.uint16)
            arr = (raw_u16.astype(np.uint32) << 16).view(np.float32).reshape(shape).copy()
        else:
            arr = np.asarray(load_np_safetensors(str(path))[key], dtype=np.float32)

    if arr.ndim == 5 and arr.shape[0] == 1:
        arr = arr[0]
    if arr.ndim != 4 or arr.shape[0] != 24:
        raise ValueError(f"Expected H3 latent shape [24, T, H, W] (or [1, 24, ...]), got {tuple(arr.shape)}")
    if not np.isfinite(arr).all():
        raise ValueError(f"Non-finite values found in latent file: {path}")
    return np.ascontiguousarray(arr, dtype=np.float32)


def save_latent_video(path: Path, array: np.ndarray) -> None:
    """Validate [24, T, H, W] float32 latent and write `'video'` safetensors."""
    arr = np.asarray(array, dtype=np.float32)
    if arr.ndim != 4 or arr.shape[0] != 24:
        raise ValueError(f"Cannot save latent with shape {tuple(arr.shape)}; expected [24, T, H, W]")
    if not np.isfinite(arr).all():
        raise ValueError(f"Refusing to write non-finite latent to {path}")
    save_np_safetensors(
        {"video": np.ascontiguousarray(arr, dtype=np.float32)},
        str(path),
        metadata={"format": "tela_av_latent_v1", "family": "h3"},
    )


def save_guide_latent(path: Path, array: np.ndarray) -> None:
    """Validate [24, T, H, W] float32 latent and write 5D `'guide'` for `tela_tessera.exe`."""
    arr = np.asarray(array, dtype=np.float32)
    if arr.ndim != 4 or arr.shape[0] != 24:
        raise ValueError(f"Cannot save guide latent with shape {tuple(arr.shape)}; expected [24, T, H, W]")
    if not np.isfinite(arr).all():
        raise ValueError(f"Refusing to write non-finite guide latent to {path}")
    save_np_safetensors({"guide": np.ascontiguousarray(arr[None], dtype=np.float32)}, str(path))


def noise_guide_latent(guide: np.ndarray, amount: float, seed: int) -> np.ndarray:
    """Full-band per-frame conditioning noise matching ComfyUI-Tessera `guide_release`."""
    arr = np.ascontiguousarray(guide, dtype=np.float32)
    if amount <= 0.0:
        return arr
    a = float(min(1.0, max(0.0, amount)))
    rng = np.random.default_rng(int(seed) ^ 0x6B1D)
    z_std = float(arr.std())
    noise = rng.standard_normal(arr.shape, dtype=np.float32) * np.float32(z_std)
    return np.ascontiguousarray(arr * np.float32(1.0 - a) + noise * np.float32(a), dtype=np.float32)


def compute_motion_adapt_release(
    guide_release: float, motions: list[float], s_l: int, e_l: int, floor: float = 0.0,
) -> float:
    """Scale `guide_release` down linearly across motion displacement [0.2, 1.2] cells/lat."""
    g_lo, g_hi = 0.2, 1.2
    seg = motions[max(0, s_l - 1):max(0, e_l - 1)]
    m = (sum(seg) / len(seg)) if seg else 0.0
    eff_floor = min(max(0.0, float(floor)), float(guide_release))
    sc = min(1.0, max(0.0, (g_hi - m) / (g_hi - g_lo)))
    return float(eff_floor + (guide_release - eff_floor) * sc)


def is_tessera_binary(tla: Path) -> bool:
    """Return True when targeting standalone `tela_tessera.exe` (0.5.18 env-gated hooks)."""
    return tla.name.lower().startswith("tela_tessera")


# ---------------------------------------------------------------------------
# Pure-NumPy 2D Tile Geometry & Hero Handling (ported from ComfyUI-Tessera)
# ---------------------------------------------------------------------------

def _axis_positions(total: int, tile: int, stride: int) -> list[int]:
    if tile > total:
        raise GeometryError(f"tile ({tile}) larger than image ({total}) on this axis")
    pos: list[int] = []
    v = 0
    while True:
        if v + tile >= total:
            pos.append(total - tile)
            break
        pos.append(v)
        v += stride
    return list(dict.fromkeys(pos))


def _axis_positions_anchored(total: int, tile: int, stride: int, center: int) -> list[int]:
    c = max(0, min(total - tile, center - tile // 2))
    positions = [c]
    p = c - stride
    while p > 0:
        positions.insert(0, p)
        p -= stride
    if positions[0] > 0:
        positions.insert(0, 0)
    p = c + stride
    while p + tile < total:
        positions.append(p)
        p += stride
    if positions[-1] + tile < total:
        positions.append(total - tile)
    return list(dict.fromkeys(positions))


def _axis_positions_even(total: int, tile: int, stride: int) -> list[int]:
    if tile >= total:
        return [max(0, total - tile)]
    n = -((total - tile) // -stride) + 1
    span = total - tile
    positions = [round(i * span / (n - 1)) for i in range(n)]
    for i in range(n - 2, -1, -1):
        positions[i] = max(positions[i], positions[i + 1] - stride)
    positions[0] = 0
    return list(dict.fromkeys(positions))


def _axis_positions_even_snapped(total: int, tile: int, stride: int, snap: int) -> list[int] | None:
    base = _axis_positions_even(total, tile, stride)
    if snap <= 1 or len(base) <= 2:
        return base
    pos = [base[0]]
    for p in base[1:-1]:
        pos.append(min(total - tile, max(0, int(round(p / snap)) * snap)))
    pos.append(base[-1])
    out = list(dict.fromkeys(pos))
    if any(out[i + 1] <= out[i] for i in range(len(out) - 1)):
        return None
    if any(out[i + 1] - out[i] > stride for i in range(len(out) - 1)):
        return None
    return out


def _axis_positions_even_hero(
    total: int, tile: int, border: int, snap: int, h0: int, h1: int,
) -> list[int]:
    stride = tile - 2 * border
    base = _axis_positions_even_snapped(total, tile, stride, snap) or _axis_positions_even(total, tile, stride)
    n = len(base)
    if n < 2 or h1 <= h0:
        return base
    tb = tile - border
    snap = max(1, snap)

    def bounds(pos: list[int]) -> list[int]:
        return [0] + [p + tb for p in pos[:-1]] + [total]

    def valid(pos: list[int]) -> bool:
        if pos[0] != 0 or pos[-1] != total - tile:
            return False
        return all(0 < b - a <= stride for a, b in zip(pos, pos[1:]))

    def score(pos: list[int]) -> tuple[int, float]:
        bnds = bounds(pos)
        swallowed = sum(1 for i in range(len(pos)) if bnds[i] >= h0 and bnds[i + 1] <= h1)
        gaps = [b - a for a, b in zip(pos, pos[1:])]
        mean = sum(gaps) / len(gaps)
        return (swallowed, -sum((g - mean) ** 2 for g in gaps))

    def respread(fixed: dict[int, int]) -> list[int]:
        pos = [0] * n
        for k, v in fixed.items():
            pos[k] = v
        anchors = sorted(fixed)
        for a, b in zip(anchors, anchors[1:]):
            for j in range(1, b - a):
                val = pos[a] + (pos[b] - pos[a]) * j / (b - a)
                pos[a + j] = int(round(val / snap)) * snap
        return pos

    best, best_s = base, score(base)
    lo_need = h0 - tb
    hi_need = h1 - tb
    for i in range(n):
        for k in range(1, min(3, n - i) + 1):
            j = i + k - 1
            fixed = {0: 0, n - 1: total - tile}
            if i == 0:
                if h0 > 0:
                    continue
            elif i - 1 == 0:
                if 0 < lo_need:
                    continue
            else:
                v = max(base[i - 1], -((-lo_need) // snap) * snap)
                if not (0 <= v <= total - tile):
                    continue
                fixed[i - 1] = v
            if j == n - 1:
                if h1 < total:
                    continue
            elif j >= n - 1:
                continue
            elif j == 0:
                if 0 > hi_need:
                    continue
            else:
                v = min(base[j], (hi_need // snap) * snap)
                if not (0 <= v <= total - tile):
                    continue
                if j in fixed and fixed[j] != v:
                    continue
                fixed[j] = v
            if any(fixed[a] >= fixed[b] for a, b in zip(sorted(fixed), sorted(fixed)[1:])):
                continue
            out = list(dict.fromkeys(respread(fixed)))
            if len(out) == n and valid(out):
                sc = score(out)
                if sc > best_s:
                    best, best_s = out, sc
    return best


def auto_tile_axis(total: int, cap: int, border: int, snap: int = 1) -> tuple[int, list[int]]:
    """Smallest tile count first, then smallest patch-snapped tile for one axis."""
    snap = max(1, snap)
    if cap >= total:
        return total, [0]
    b2 = 2 * border
    if cap - b2 <= 0:
        raise GeometryError(f"tile cap {cap} too small for context border {border} (stride {cap - b2})")
    n = -((total - b2) // -(cap - b2))
    need = -((total + (n - 1) * b2) // -n)
    s0 = -(need // -snap) * snap
    for s in range(s0, cap + 1, snap):
        pos = _axis_positions_even_snapped(total, s, s - b2, snap)
        if pos is not None:
            return s, pos
    s = min(cap, s0) if s0 > b2 else need
    return s, _axis_positions_even(total, s, s - b2)


def axis_plan(
    total: int,
    tile: int,
    border: int,
    anchor: int | None = None,
    placement: str = "even",
    pos_snap: int = 1,
    hero: tuple[int, int] | None = None,
) -> list[tuple[int, int, int, bool]]:
    """Plan [(tile_start, mask_start_within_tile, mask_end_within_tile, clamped), ...] in patch units."""
    if tile > total:
        raise GeometryError(f"tile ({tile}) larger than image ({total})")
    if border < 0:
        raise GeometryError(f"context border cannot be negative ({border})")
    if tile == total:
        return [(0, 0, total, False)]
    stride = tile - 2 * border
    if stride <= 0:
        raise GeometryError(f"border {border} too large for tile {tile}: stride would be {stride}")
    if placement == "even":
        if hero is not None:
            positions = _axis_positions_even_hero(total, tile, border, pos_snap, hero[0], hero[1])
        else:
            positions = _axis_positions_even_snapped(total, tile, stride, pos_snap) if pos_snap > 1 else None
            if positions is None:
                positions = _axis_positions_even(total, tile, stride)
    elif anchor is None:
        positions = _axis_positions(total, tile, stride)
    else:
        positions = _axis_positions_anchored(total, tile, stride, anchor)

    plan: list[tuple[int, int, int, bool]] = []
    gen_start = 0
    last = len(positions) - 1
    for i, p in enumerate(positions):
        gen_end = total if i == last else p + tile - border
        ms, me = gen_start - p, gen_end - p
        if ms < 0 or me > tile or ms >= me:
            raise GeometryError(f"degenerate mask on tile {i} at {p}: [{ms}, {me}) within tile of {tile}")
        if placement == "even":
            clamped = (
                (i > 0 and positions[i] - positions[i - 1] < stride - 1)
                or (i < last and positions[i + 1] - p < stride - 1)
            )
        elif anchor is None:
            clamped = p != i * stride
        else:
            clamped = (
                (i > 0 and p - positions[i - 1] < stride)
                or (i < last and positions[i + 1] - p < stride)
            )
        plan.append((p, ms, me, clamped))
        gen_start = gen_end
    return plan


def build_tile_plan(
    width_px: int,
    height_px: int,
    tile_w_px: int,
    tile_h_px: int,
    border_px: int,
    order: str = "serpentine",
    placement: str = "even",
    pos_snap_px: int = 0,
    anchor_x_px: int = -1,
    anchor_y_px: int = -1,
    hero_rect_px: tuple[int, int, int, int] | None = None,
) -> dict[str, Any]:
    """Build patch-aligned 2D tile grid plan returning cell coordinates."""
    for name, val, allow_zero in (
        ("width", width_px, False),
        ("height", height_px, False),
        ("tile_width", tile_w_px, False),
        ("tile_height", tile_h_px, False),
        ("context_border", border_px, True),
    ):
        if (val < 0 if allow_zero else val <= 0) or val % UNIT:
            lo = (max(0, val) // UNIT) * UNIT
            raise GeometryError(
                f"{name}={val} is not a valid multiple of {UNIT} (cell {CELL} x patch {PATCH}). "
                f"Use {lo} or {lo + UNIT}."
            )

    w_u, h_u = width_px // UNIT, height_px // UNIT
    tw_u, th_u = tile_w_px // UNIT, tile_h_px // UNIT
    b_u = border_px // UNIT
    snap_u = (pos_snap_px // UNIT) if (pos_snap_px > 0 and pos_snap_px % UNIT == 0) else 1

    anchored = anchor_x_px >= 0 and anchor_y_px >= 0
    if not anchored and order == "anchor_out" and hero_rect_px is not None:
        hx0, hy0, hx1, hy1 = hero_rect_px
        anchor_x_px = (hx0 + hx1) // 2
        anchor_y_px = (hy0 + hy1) // 2
        anchored = True
    ax_u = int(round(anchor_x_px / UNIT)) if anchored else None
    ay_u = int(round(anchor_y_px / UNIT)) if anchored else None

    hero_x = hero_y = None
    if hero_rect_px is not None:
        hx0, hy0, hx1, hy1 = hero_rect_px
        hero_x = (-((-hx0) // UNIT), hx1 // UNIT)
        hero_y = (-((-hy0) // UNIT), hy1 // UNIT)

    cols = axis_plan(w_u, tw_u, b_u, anchor=ax_u, placement=placement, pos_snap=snap_u, hero=hero_x)
    rows = axis_plan(h_u, th_u, b_u, anchor=ay_u, placement=placement, pos_snap=snap_u, hero=hero_y)

    eff_order = order
    if eff_order == "anchor_out" and not anchored:
        eff_order = "raster"

    tiles: list[dict[str, Any]] = []
    idx = 0
    for r, (y, my0, my1, cy) in enumerate(rows):
        row_iter = enumerate(cols) if (eff_order != "serpentine" or r % 2 == 0) else reversed(list(enumerate(cols)))
        for c, (x, mx0, mx1, cx) in row_iter:
            tiles.append({
                "index": idx,
                "row": r,
                "col": c,
                "x": x * PATCH,
                "y": y * PATCH,
                "w": tw_u * PATCH,
                "h": th_u * PATCH,
                "mx0": mx0 * PATCH,
                "mx1": mx1 * PATCH,
                "my0": my0 * PATCH,
                "my1": my1 * PATCH,
                "clamped": bool(cx or cy),
                "hero_tile": False,
            })
            idx += 1

    if eff_order == "anchor_out" and anchored and ax_u is not None and ay_u is not None:
        axc, ayc = ax_u * PATCH, ay_u * PATCH

        def _dist(tile: dict[str, Any]) -> tuple[float, int, int]:
            cx = tile["x"] + (tile["mx0"] + tile["mx1"]) / 2.0
            cy = tile["y"] + (tile["my0"] + tile["my1"]) / 2.0
            return ((cx - axc) ** 2 + (cy - ayc) ** 2, tile["row"], tile["col"])

        tiles.sort(key=_dist)
        for new_idx, tile in enumerate(tiles):
            tile["index"] = new_idx

    return {
        "cell": CELL,
        "patch": PATCH,
        "unit": UNIT,
        "width_px": width_px,
        "height_px": height_px,
        "lw": w_u * PATCH,
        "lh": h_u * PATCH,
        "tile_w_px": tile_w_px,
        "tile_h_px": tile_h_px,
        "border_px": border_px,
        "cols": len(cols),
        "rows": len(rows),
        "count": len(tiles),
        "order": eff_order,
        "placement": placement,
        "pos_snap_px": pos_snap_px if snap_u > 1 else 0,
        "tiles": tiles,
    }


def verify_coverage(plan: dict[str, Any]) -> None:
    """Assert every latent cell is owned exactly once across tiles (respecting holes)."""
    lw, lh = int(plan["lw"]), int(plan["lh"])
    hits = np.zeros((lh, lw), dtype=np.int32)
    for tile in plan["tiles"]:
        x0, y0 = int(tile["x"]), int(tile["y"])
        hits[y0 + tile["my0"]:y0 + tile["my1"], x0 + tile["mx0"]:x0 + tile["mx1"]] += 1
        if tile.get("hole"):
            hx0, hy0, hx1, hy1 = tile["hole"]
            hits[y0 + hy0:y0 + hy1, x0 + hx0:x0 + hx1] -= 1
    bad = hits != 1
    if np.any(bad):
        gaps = int(np.sum(hits == 0))
        dbl = int(np.sum(hits > 1))
        neg = int(np.sum(hits < 0))
        raise GeometryError(f"Tile coverage invariant failed (gaps={gaps}, double={dbl}, negative={neg})")


def compute_pos_snap_px(target_w: int, target_h: int, draft_w: int, draft_h: int) -> int:
    """Return ref-cell snap step in pixels so tile origins land cleanly on draft grid cells."""
    if draft_w > 0 and draft_h > 0 and target_w % draft_w == 0 and target_h % draft_h == 0:
        return reduce(lcm, (UNIT, (target_w // draft_w) * CELL, (target_h // draft_h) * CELL))
    return UNIT


def resolve_tile_size(
    target_w: int,
    target_h: int,
    spatial_tile: str,
    border_px: int,
    tile_w_px: int = 0,
    tile_h_px: int = 0,
    pos_snap_px: int = UNIT,
) -> tuple[int, int]:
    """Resolve 32-aligned `(tile_w_px, tile_h_px)` from preset or explicit bounds."""
    for name, val in (("target_w", target_w), ("target_h", target_h)):
        if val < UNIT or val % UNIT:
            raise GeometryError(f"{name}={val} must be a positive multiple of {UNIT}")
    if border_px < 0 or border_px % UNIT:
        raise GeometryError(f"context_border={border_px} must be a non-negative multiple of {UNIT}")

    mode = str(spatial_tile or "high_vram").strip().lower()
    if mode == "off":
        return target_w, target_h
    if mode == "custom":
        if tile_w_px <= 0 or tile_h_px <= 0 or tile_w_px % UNIT or tile_h_px % UNIT:
            raise GeometryError(f"Custom tile size {tile_w_px}x{tile_h_px} must be positive multiples of {UNIT}")
        if tile_w_px > target_w or tile_h_px > target_h:
            raise GeometryError(f"Custom tile {tile_w_px}x{tile_h_px} exceeds target frame {target_w}x{target_h}")
        return tile_w_px, tile_h_px
    if mode not in SPATIAL_CAPS:
        raise GeometryError(f"Unsupported spatial_tile mode: {spatial_tile!r}")

    cap_u = SPATIAL_CAPS[mode] // UNIT
    snap_u = max(1, (pos_snap_px // UNIT) if (pos_snap_px > 0 and pos_snap_px % UNIT == 0) else 1)
    border_u = border_px // UNIT
    tw_u, _ = auto_tile_axis(target_w // UNIT, cap_u, border_u, snap=snap_u)
    th_u, _ = auto_tile_axis(target_h // UNIT, cap_u, border_u, snap=snap_u)
    return tw_u * UNIT, th_u * UNIT


def parse_hero_rect(spec: str, plate_w: int, plate_h: int) -> tuple[int, int, int, int]:
    """Parse `'x0,y0,x1,y1'` hero rect and align outward to 32 px grid with >= 64 px per axis."""
    parts = [p.strip() for p in str(spec or "").split(",") if p.strip()]
    if len(parts) != 4:
        raise GeometryError(f"hero_rect must be 'x0,y0,x1,y1', got {spec!r}")
    try:
        x0, y0, x1, y1 = (int(p) for p in parts)
    except ValueError as exc:
        raise GeometryError(f"hero_rect coordinates must be integers: {spec!r}") from exc
    if not (0 <= x0 < x1 <= plate_w and 0 <= y0 < y1 <= plate_h):
        raise GeometryError(f"hero_rect {(x0, y0, x1, y1)} out of bounds for {plate_w}x{plate_h}")

    sx0 = max(0, (x0 // UNIT) * UNIT)
    sy0 = max(0, (y0 // UNIT) * UNIT)
    sx1 = min(plate_w, -((-x1) // UNIT) * UNIT)
    sy1 = min(plate_h, -((-y1) // UNIT) * UNIT)
    if sx1 - sx0 < 2 * UNIT:
        sx1 = min(plate_w, sx0 + 2 * UNIT)
        sx0 = max(0, min(sx0, sx1 - 2 * UNIT))
    if sy1 - sy0 < 2 * UNIT:
        sy1 = min(plate_h, sy0 + 2 * UNIT)
        sy0 = max(0, min(sy0, sy1 - 2 * UNIT))
    if (sx0, sy0, sx1, sy1) != (x0, y0, x1, y1):
        LOG.info("Snapped hero_rect %s -> %s (32 px grid)", (x0, y0, x1, y1), (sx0, sy0, sx1, sy1))
    return sx0, sy0, sx1, sy1


def load_mask_gray(path: Path, ffprobe: Path, ffmpeg: Path) -> np.ndarray:
    """Decode PNG or video mask to float32 [N, H, W] in [0, 1] using ffprobe/ffmpeg only."""
    st = video_stream(probe(path, ffprobe))
    mw, mh = int(st["width"]), int(st["height"])
    if mw <= 0 or mh <= 0:
        raise ValueError(f"Invalid mask dimensions in {path}: {mw}x{mh}")
    raw = subprocess.check_output([
        str(ffmpeg), "-nostdin", "-v", "error", "-i", str(path),
        "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1",
    ])
    frame_bytes = mw * mh
    if not raw or len(raw) % frame_bytes != 0:
        raise ValueError(f"Unexpected gray mask payload size {len(raw)} for {mw}x{mh} from {path}")
    arr = np.frombuffer(raw, dtype=np.uint8).reshape(-1, mh, mw)
    return (arr.astype(np.float32) / 255.0).copy()


def hero_bbox_from_mask(
    mask: np.ndarray,
    plate_w: int,
    plate_h: int,
    pad_px: int = 64,
    fit: str = "median",
    warnings: list[str] | None = None,
) -> tuple[int, int, int, int] | None:
    """Compute unit-aligned hero bbox (x0, y0, x1, y1) from a binary/soft [N, H, W] mask."""
    m = np.asarray(mask, dtype=np.float32)
    if m.ndim == 2:
        m = m[None]
    if m.ndim != 3 or m.shape[0] == 0:
        raise ValueError(f"Expected 2D or 3D mask array, got {tuple(m.shape)}")
    mh, mw = m.shape[-2], m.shape[-1]
    mask_ar = mw / max(1, mh)
    plate_ar = plate_w / max(1, plate_h)
    if abs(mask_ar - plate_ar) / max(0.01, plate_ar) > 0.02:
        msg = (
            f"hero_mask is {mw}x{mh} (AR {mask_ar:.3f}) while plate is {plate_w}x{plate_h} "
            f"(AR {plate_ar:.3f}); supply a full-frame mask."
        )
        LOG.warning("[tessera] %s", msg)
        if warnings is not None:
            warnings.append(msg)

    sx, sy = plate_w / mw, plate_h / mh
    boxes: list[tuple[float, float, float, float]] = []
    for f in range(m.shape[0]):
        ys, xs = np.nonzero(m[f] > 0.5)
        if xs.size:
            boxes.append((float(xs.min()), float(ys.min()), float(xs.max()) + 1.0, float(ys.max()) + 1.0))
    if not boxes:
        return None
    bx = np.asarray(boxes, dtype=np.float64)
    if fit == "median" and len(boxes) > 2:
        cx = float(np.median((bx[:, 0] + bx[:, 2]) * 0.5))
        cy = float(np.median((bx[:, 1] + bx[:, 3]) * 0.5))
        bw = float(np.median(bx[:, 2] - bx[:, 0]))
        bh = float(np.median(bx[:, 3] - bx[:, 1]))
        x0, x1 = (cx - bw * 0.5) * sx - pad_px, (cx + bw * 0.5) * sx + pad_px
        y0, y1 = (cy - bh * 0.5) * sy - pad_px, (cy + bh * 0.5) * sy + pad_px
    else:
        x0 = float(bx[:, 0].min()) * sx - pad_px
        y0 = float(bx[:, 1].min()) * sy - pad_px
        x1 = float(bx[:, 2].max()) * sx + pad_px
        y1 = float(bx[:, 3].max()) * sy + pad_px

    ix0 = max(0, int(x0 // UNIT) * UNIT)
    iy0 = max(0, int(y0 // UNIT) * UNIT)
    ix1 = min(plate_w, int(-((-x1) // UNIT)) * UNIT)
    iy1 = min(plate_h, int(-((-y1) // UNIT)) * UNIT)
    if ix1 - ix0 < 2 * UNIT:
        ix1 = min(plate_w, ix0 + 2 * UNIT)
        ix0 = max(0, min(ix0, ix1 - 2 * UNIT))
    if iy1 - iy0 < 2 * UNIT:
        iy1 = min(plate_h, iy0 + 2 * UNIT)
        iy0 = max(0, min(iy0, iy1 - 2 * UNIT))
    return ix0, iy0, ix1, iy1


def hero_floor(
    hb: tuple[int, int, int, int], min_px: int, plate_w: int, plate_h: int,
) -> tuple[int, int, int, int]:
    """Expand hero rect around its center to at least `min_px` (aligned to 32 px grid)."""
    if min_px <= 0:
        return hb
    x0, y0, x1, y1 = hb
    res: list[tuple[int, int]] = []
    for lo, hi, total in ((x0, x1, plate_w), (y0, y1, plate_h)):
        m = ((min_px + UNIT - 1) // UNIT) * UNIT
        m = min(m, (total // UNIT) * UNIT)
        if hi - lo >= m:
            res.append((lo, hi))
            continue
        c = (lo + hi) // 2
        nlo = ((c - m // 2) // UNIT) * UNIT
        nlo = max(0, min(nlo, ((total - m) // UNIT) * UNIT))
        res.append((nlo, nlo + m))
    (nx0, nx1), (ny0, ny1) = res
    return nx0, ny0, nx1, ny1


def insert_hero_and_holes(
    tiles: list[dict[str, Any]], hero_rect_px: tuple[int, int, int, int],
) -> tuple[list[dict[str, Any]], list[int]]:
    """Prepend hero tile, drop grid tiles swallowed by hero, and punch local `'hole'` rects."""
    hx0, hy0, hx1, hy1 = hero_rect_px
    lx0, ly0, lx1, ly1 = hx0 // CELL, hy0 // CELL, hx1 // CELL, hy1 // CELL
    hero_tile = {
        "index": -1,
        "row": -1,
        "col": -1,
        "x": lx0,
        "y": ly0,
        "w": lx1 - lx0,
        "h": ly1 - ly0,
        "mx0": 0,
        "my0": 0,
        "mx1": lx1 - lx0,
        "my1": ly1 - ly0,
        "clamped": False,
        "hero_tile": True,
    }
    kept: list[dict[str, Any]] = []
    swallowed: list[int] = []
    for tile in tiles:
        copy = dict(tile)
        gx0 = copy["x"] + copy["mx0"]
        gy0 = copy["y"] + copy["my0"]
        gx1 = copy["x"] + copy["mx1"]
        gy1 = copy["y"] + copy["my1"]
        if gx0 >= lx0 and gx1 <= lx1 and gy0 >= ly0 and gy1 <= ly1:
            swallowed.append(int(copy["index"]))
            continue
        ox0, oy0 = max(gx0, lx0), max(gy0, ly0)
        ox1, oy1 = min(gx1, lx1), min(gy1, ly1)
        if ox0 < ox1 and oy0 < oy1:
            copy["hole"] = (ox0 - copy["x"], oy0 - copy["y"], ox1 - copy["x"], oy1 - copy["y"])
        kept.append(copy)
    return [hero_tile, *kept], swallowed


def apply_seam_regen(
    tiles: list[dict[str, Any]],
    seam_e: int,
    lw: int,
    lh: int,
    patch: int = PATCH,
    forward: bool = True,
    warnings: list[str] | None = None,
) -> tuple[list[dict[str, Any]], int, int, int]:
    """Grow mask edges by `seam_e` cells across partitions and shrink hero holes cleanly."""
    working = [dict(t) for t in tiles]
    if seam_e <= 0:
        return working, 0, 0, 0
    if seam_e % patch:
        raise GeometryError(f"seam_overlap cells ({seam_e}) must be a multiple of patch ({patch})")

    def rect(t: dict[str, Any]) -> tuple[int, int, int, int]:
        return t["x"] + t["mx0"], t["y"] + t["my0"], t["x"] + t["mx1"], t["y"] + t["my1"]

    base = [dict(t) for t in working]
    n_edges = n_cells = 0
    for pos, t in enumerate(list(working)):
        if t.get("hero_tile"):
            continue
        bx0, by0, bx1, by1 = rect(t)
        new = dict(t)
        for side in ("left", "right", "top", "bottom"):
            if side == "left":
                if bx0 <= 0:
                    continue
                seg = [(o, oy0, oy1) for o, (ox0, oy0, ox1, oy1) in ((o2, rect(o2)) for o2 in base)
                       if ox1 == bx0 and oy0 < by1 and oy1 > by0]
            elif side == "right":
                if bx1 >= lw:
                    continue
                seg = [(o, oy0, oy1) for o, (ox0, oy0, ox1, oy1) in ((o2, rect(o2)) for o2 in base)
                       if ox0 == bx1 and oy0 < by1 and oy1 > by0]
            elif side == "top":
                if by0 <= 0:
                    continue
                seg = [(o, ox0, ox1) for o, (ox0, oy0, ox1, oy1) in ((o2, rect(o2)) for o2 in base)
                       if oy1 == by0 and ox0 < bx1 and ox1 > bx0]
            else:
                if by1 >= lh:
                    continue
                seg = [(o, ox0, ox1) for o, (ox0, oy0, ox1, oy1) in ((o2, rect(o2)) for o2 in base)
                       if oy0 == by1 and ox0 < bx1 and ox1 > bx0]
            if not seg or any(o.get("hero_tile") for o, _, _ in seg):
                continue
            oid_match = [idx_b for idx_b, b_t in enumerate(base) if any(b_t is o for o, _, _ in seg)]
            if forward:
                if any(idx_b <= pos for idx_b in oid_match):
                    continue
            elif any(idx_b >= pos for idx_b in oid_match):
                continue
            lo = (by0, bx0)[side in ("top", "bottom")]
            hi = (by1, bx1)[side in ("top", "bottom")]
            reach = lo
            for a, b in sorted((max(a, lo), min(b, hi)) for _, a, b in seg):
                if a > reach:
                    break
                reach = max(reach, b)
            if reach < hi:
                continue

            if side == "left":
                e = min(seam_e, new["mx0"] - patch)
                if e >= patch:
                    new["mx0"] -= e
                    n_cells += e * (by1 - by0)
            elif side == "right":
                e = min(seam_e, (new["w"] - new["mx1"]) - patch)
                if e >= patch:
                    new["mx1"] += e
                    n_cells += e * (by1 - by0)
            elif side == "top":
                e = min(seam_e, new["my0"] - patch)
                if e >= patch:
                    new["my0"] -= e
                    n_cells += e * (bx1 - bx0)
            else:
                e = min(seam_e, (new["h"] - new["my1"]) - patch)
                if e >= patch:
                    new["my1"] += e
                    n_cells += e * (bx1 - bx0)

            if e >= patch:
                n_edges += 1
            else:
                msg = (
                    f"seam_overlap on tile {t['index']} ({side}) skipped: raise context_border "
                    f"(needs >= seam_overlap + {patch * CELL} px border)"
                )
                LOG.warning("[tessera] %s", msg)
                if warnings is not None:
                    warnings.append(msg)
        if new != t:
            working[pos] = new

    hero_t = next((t for t in working if t.get("hero_tile")), None)
    n_rim = 0
    if hero_t is not None:
        hx0_g, hy0_g = int(hero_t["x"]), int(hero_t["y"])
        hx1_g, hy1_g = hx0_g + int(hero_t["w"]), hy0_g + int(hero_t["h"])
        ix0, iy0, ix1, iy1 = hx0_g, hy0_g, hx1_g, hy1_g
        if hx0_g > 0 and (ix1 - ix0) > seam_e + 2 * patch:
            ix0 += seam_e
        if hx1_g < lw and (ix1 - ix0) > seam_e + 2 * patch:
            ix1 -= seam_e
        if hy0_g > 0 and (iy1 - iy0) > seam_e + 2 * patch:
            iy0 += seam_e
        if hy1_g < lh and (iy1 - iy0) > seam_e + 2 * patch:
            iy1 -= seam_e

        for pos, t in enumerate(working):
            if t.get("hero_tile"):
                continue
            gx0 = t["x"] + t["mx0"]
            gy0 = t["y"] + t["my0"]
            gx1 = t["x"] + t["mx1"]
            gy1 = t["y"] + t["my1"]
            ox0, oy0 = max(gx0, ix0), max(gy0, iy0)
            ox1, oy1 = min(gx1, ix1), min(gy1, iy1)
            new = dict(t)
            old_hole = new.get("hole")
            if ox0 < ox1 and oy0 < oy1:
                new["hole"] = (ox0 - t["x"], oy0 - t["y"], ox1 - t["x"], oy1 - t["y"])
                if old_hole != new["hole"]:
                    n_rim += 1
            elif "hole" in new:
                new.pop("hole", None)
                n_rim += 1
            working[pos] = new
    return working, n_edges, n_cells, n_rim


def resolve_and_build_plan(
    *,
    target_w: int,
    target_h: int,
    draft_w: int = 0,
    draft_h: int = 0,
    spatial_tile: str = "high_vram",
    tile_w_px: int = 0,
    tile_h_px: int = 0,
    context_border_px: int = 96,
    seam_overlap_px: int = 64,
    order: str = "serpentine",
    placement: str = "even",
    anchor_x_px: int = -1,
    anchor_y_px: int = -1,
    hero_rect_px: tuple[int, int, int, int] | None = None,
) -> dict[str, Any]:
    """Resolve full 2D grid geometry, verify disjoint coverage, and apply seam overlap."""
    if seam_overlap_px < 0 or seam_overlap_px % UNIT:
        raise GeometryError(f"seam_overlap={seam_overlap_px} must be a non-negative multiple of {UNIT}")

    warnings: list[str] = []
    pos_snap_px = compute_pos_snap_px(target_w, target_h, draft_w, draft_h)
    eff_tw, eff_th = resolve_tile_size(
        target_w, target_h, spatial_tile, context_border_px,
        tile_w_px=tile_w_px, tile_h_px=tile_h_px, pos_snap_px=pos_snap_px,
    )
    if eff_tw == target_w and eff_th == target_h:
        # Single full-frame tile covers the canvas directly; hero/seam splitting is unnecessary.
        base_plan = build_tile_plan(
            target_w, target_h, eff_tw, eff_th, context_border_px,
            order=order, placement=placement, pos_snap_px=pos_snap_px,
            anchor_x_px=anchor_x_px, anchor_y_px=anchor_y_px, hero_rect_px=hero_rect_px,
        )
        verify_coverage(base_plan)
        base_plan["seam_overlap_px"] = seam_overlap_px
        base_plan["seam_e"] = seam_overlap_px // CELL
        base_plan["hero_rect_px"] = hero_rect_px
        base_plan["swallowed_tiles"] = []
        base_plan["seam_stats"] = {"edges": 0, "cells": 0, "rim_edges": 0}
        base_plan["warnings"] = warnings
        return base_plan

    base_plan = build_tile_plan(
        target_w, target_h, eff_tw, eff_th, context_border_px,
        order=order, placement=placement, pos_snap_px=pos_snap_px,
        anchor_x_px=anchor_x_px, anchor_y_px=anchor_y_px, hero_rect_px=hero_rect_px,
    )
    tiles = base_plan["tiles"]
    swallowed: list[int] = []
    if hero_rect_px is not None:
        tiles, swallowed = insert_hero_and_holes(tiles, hero_rect_px)
    pre_seam_plan = {**base_plan, "tiles": tiles}
    verify_coverage(pre_seam_plan)

    seam_e = seam_overlap_px // CELL
    grown_tiles, n_edges, n_cells, n_rim = apply_seam_regen(
        tiles, seam_e, int(base_plan["lw"]), int(base_plan["lh"]),
        patch=PATCH, forward=True, warnings=warnings,
    )
    return {
        **base_plan,
        "count": len(grown_tiles),
        "seam_overlap_px": seam_overlap_px,
        "seam_e": seam_e,
        "hero_rect_px": hero_rect_px,
        "swallowed_tiles": swallowed,
        "seam_stats": {"edges": n_edges, "cells": n_cells, "rim_edges": n_rim},
        "warnings": warnings,
        "tiles": grown_tiles,
    }


# ---------------------------------------------------------------------------
# Latent Compositor, DC Matching, Noise Compensation & Head/Tail Split
# ---------------------------------------------------------------------------

def tile_weight(tile: dict[str, Any], seam_e: int, lw: int, lh: int) -> np.ndarray:
    """Compute float32 [my1 - my0, mx1 - mx0] paste weights with boundary pinning and hole ramp."""
    h = int(tile["my1"] - tile["my0"])
    w = int(tile["mx1"] - tile["mx0"])
    if seam_e <= 0:
        wmat = np.ones((h, w), dtype=np.float32)
    else:
        def _ramp(n: int, lo_open: bool, hi_open: bool) -> np.ndarray:
            v = np.ones(n, dtype=np.float32)
            m = min(seam_e, n)
            r = np.arange(1, m + 1, dtype=np.float32) / np.float32(seam_e + 1)
            if not lo_open:
                v[:m] = np.minimum(v[:m], r)
            if not hi_open:
                v[n - m:] = np.minimum(v[n - m:], r[::-1])
            return v

        ax0, ay0 = int(tile["x"] + tile["mx0"]), int(tile["y"] + tile["my0"])
        wx = _ramp(w, ax0 <= 0, ax0 + w >= lw)
        wy = _ramp(h, ay0 <= 0, ay0 + h >= lh)
        wmat = np.minimum(wy[:, None], wx[None, :]).astype(np.float32)

    if tile.get("hole"):
        hx0, hy0, hx1, hy1 = (int(v) for v in tile["hole"])
        hx0 -= int(tile["mx0"])
        hx1 -= int(tile["mx0"])
        hy0 -= int(tile["my0"])
        hy1 -= int(tile["my0"])
        ix = np.arange(w, dtype=np.float32)
        iy = np.arange(h, dtype=np.float32)
        dx = np.maximum(np.maximum(hx0 - ix, ix - (hx1 - 1)), 0.0)
        dy = np.maximum(np.maximum(hy0 - iy, iy - (hy1 - 1)), 0.0)
        dist = np.maximum(dy[:, None], dx[None, :])
        wmat = np.minimum(wmat, np.clip(dist / np.float32(max(1, seam_e + 1)), 0.0, 1.0))
    return np.ascontiguousarray(wmat, dtype=np.float32)


def tile_active_mask(tile: dict[str, Any]) -> np.ndarray:
    """Boolean [h, w] mask in tile coordinates covering owned cells outside any hero hole."""
    h, w = int(tile["h"]), int(tile["w"])
    mask = np.zeros((h, w), dtype=bool)
    mask[int(tile["my0"]):int(tile["my1"]), int(tile["mx0"]):int(tile["mx1"])] = True
    if tile.get("hole"):
        hx0, hy0, hx1, hy1 = (int(v) for v in tile["hole"])
        mask[hy0:hy1, hx0:hx1] = False
    return mask


def match_dc_frame(out: np.ndarray, ref: np.ndarray, active_mask: np.ndarray | None = None) -> np.ndarray:
    """Match per-channel per-temporal-frame spatial DC offset over `active_mask` back to `ref`."""
    out_f = np.asarray(out, dtype=np.float32)
    ref_f = np.asarray(ref, dtype=np.float32)
    if out_f.shape != ref_f.shape:
        raise ValueError(f"DC match shape mismatch: {tuple(out_f.shape)} vs {tuple(ref_f.shape)}")
    if active_mask is None:
        m = np.ones(out_f.shape[-2:], dtype=bool)
    else:
        m = np.asarray(active_mask, dtype=bool)
        if m.shape != out_f.shape[-2:]:
            raise ValueError(f"active_mask shape {tuple(m.shape)} != {out_f.shape[-2:]}")
    if not np.any(m):
        return out_f.copy()
    om = out_f[..., m].mean(axis=-1)[..., None, None]
    rm = ref_f[..., m].mean(axis=-1)[..., None, None]
    res = out_f.copy()
    res[..., m] = (out_f + (rm - om))[..., m]
    return res


def match_frame_dc_transient(
    work: np.ndarray, plate: np.ndarray, active_mask: np.ndarray | None = None,
) -> np.ndarray:
    """Anchor per-frame transient exposure arc to `plate` while preserving the static offset."""
    work_f = np.asarray(work, dtype=np.float32)
    plate_f = np.asarray(plate, dtype=np.float32)
    if work_f.shape != plate_f.shape:
        raise ValueError(f"Transient DC shape mismatch: {tuple(work_f.shape)} vs {tuple(plate_f.shape)}")
    if work_f.ndim != 4 or work_f.shape[1] < 2:
        return work_f.copy()
    if active_mask is not None:
        m = np.asarray(active_mask, dtype=bool)
        if not np.any(m):
            return work_f.copy()
        w_mean = work_f[..., m].mean(axis=-1)[..., None, None]
        p_mean = plate_f[..., m].mean(axis=-1)[..., None, None]
    else:
        w_mean = work_f.mean(axis=(-2, -1), keepdims=True)
        p_mean = plate_f.mean(axis=(-2, -1), keepdims=True)
    delta = p_mean - w_mean
    delta = delta - delta.mean(axis=1, keepdims=True)
    return np.ascontiguousarray(work_f + delta, dtype=np.float32)


def accumulate_tiles(
    plate: np.ndarray, entries: list[tuple[dict[str, Any], np.ndarray]], seam_e: int,
) -> np.ndarray:
    """Blend owned tile latents with `tile_weight` normalization, keeping `plate` where weight is zero."""
    plate_f = np.asarray(plate, dtype=np.float32)
    c_dim, t_dim, lh, lw = plate_f.shape
    acc = np.zeros_like(plate_f, dtype=np.float32)
    wsum = np.zeros((lh, lw), dtype=np.float32)
    for tile, owned in entries:
        owned_f = np.asarray(owned, dtype=np.float32)
        wt = tile_weight(tile, seam_e, lw, lh)
        exp_shape = (c_dim, t_dim, wt.shape[0], wt.shape[1])
        if owned_f.shape != exp_shape:
            raise ValueError(f"Owned slice shape {tuple(owned_f.shape)} != expected {exp_shape}")
        ax0 = int(tile["x"] + tile["mx0"])
        ay0 = int(tile["y"] + tile["my0"])
        ah, aw = wt.shape
        acc[:, :, ay0:ay0 + ah, ax0:ax0 + aw] += owned_f * wt[None, None, :, :]
        wsum[ay0:ay0 + ah, ax0:ax0 + aw] += wt
    lit = wsum > 1e-6
    denom = np.where(lit, wsum, 1.0)[None, None, :, :]
    blended = acc / denom
    return np.ascontiguousarray(np.where(lit[None, None, :, :], blended, plate_f), dtype=np.float32)


def compute_tile_canvas(
    plate_slice: np.ndarray,
    global_noise_slice: np.ndarray | None,
    seed: int,
    sigma0: float,
    warnings: list[str] | None = None,
) -> tuple[np.ndarray, bool]:
    """Build tile canvas with shared global-noise compensation when `0 < sigma0 < 1`."""
    arr = np.ascontiguousarray(plate_slice, dtype=np.float32)
    if global_noise_slice is None:
        return arr, False
    if not (0.0 < sigma0 < 1.0 - 1e-4):
        msg = f"Shared-noise compensation disabled at entry sigma={sigma0:g} (1 - sigma0 == 0)"
        if warnings is None or msg not in warnings:
            LOG.warning("[tessera] %s", msg)
            if warnings is not None:
                warnings.append(msg)
        return arr, False
    return shared_noise_canvas(arr, np.asarray(global_noise_slice, dtype=np.float32), seed, sigma0), True


def split_knots_head_tail(
    knots: tuple[float, ...], fine_below_sigma: float,
) -> tuple[tuple[float, ...], tuple[float, ...] | None]:
    """Split strictly decreasing sigma schedule at the first knot <= `fine_below_sigma`."""
    if fine_below_sigma <= 0.0 or len(knots) < 3:
        return knots, None
    split_idx = next((idx for idx in range(1, len(knots) - 1) if knots[idx] <= fine_below_sigma), None)
    if split_idx is None:
        return knots, None
    return knots[:split_idx + 1], knots[split_idx:]


def tail_handoff_canvas(x_mid: np.ndarray, tail_seed: int, sigma_k: float) -> np.ndarray:
    """Invert `(1 - s_k)*canvas + s_k*local_noise == x_mid` for zero-noise head->tail handoff."""
    if not (0.0 < sigma_k < 1.0 - 1e-4):
        raise ValueError(f"tail handoff requires 0 < sigma_k < 1, got {sigma_k}")
    x_arr = np.asarray(x_mid, dtype=np.float32)
    local_noise = tela_noise(x_arr.shape, tail_seed)
    denom = np.float32(1.0) - np.float32(sigma_k)
    return np.ascontiguousarray((x_arr - np.float32(sigma_k) * local_noise) / denom, dtype=np.float32)


# ---------------------------------------------------------------------------
# Temporal Oracles & Group-Phase Chunk Planner
# ---------------------------------------------------------------------------

def lat_to_px_frame(lat_idx: int) -> int:
    """Approximate pixel frame index for latent index `lat_idx` on H3's 2 + 5*k grid."""
    return 0 if lat_idx < 2 else round((lat_idx - 2) * 17 / 5 + 5)


def px_to_lat_count(total_frames: int) -> int:
    """Convert padded H3 pixel frame count to latent frame count."""
    return (total_frames - 5) // 17 * 5 + 2


def lat_to_px_count(t_lat: int) -> int:
    """Convert latent frame count `2 + 5*k` back to padded pixel frames."""
    if t_lat < 2 or (t_lat - 2) % GROUP_PHASE != 0:
        raise ValueError(f"Invalid H3 latent time length {t_lat}; expected 2 + 5*k")
    return 5 + 17 * ((t_lat - 2) // GROUP_PHASE)


def motion_oracle(
    z: np.ndarray, thresh: float = 2.0, min_span: int = 2, fast_abs: float = 1.2,
) -> tuple[list[float], list[tuple[int, int, float]], float | None]:
    """Per-latent-frame motion displacement oracle on `[C, T, H, W]` latent."""
    zf = np.asarray(z, dtype=np.float32)
    if zf.ndim != 4 or zf.shape[1] < 3:
        return [], [], None
    dt = np.abs(zf[:, 1:] - zf[:, :-1]).mean(axis=(0, 2, 3))
    dx = np.abs(zf[:, :, :, 1:] - zf[:, :, :, :-1]).mean(axis=(0, 2, 3))
    dy = np.abs(zf[:, :, 1:, :] - zf[:, :, :-1, :]).mean(axis=(0, 2, 3))
    sg = np.maximum((dx[1:] + dy[1:]) * 0.5, 1e-6)
    disp = dt / sg
    med = float(np.median(disp))
    hot = ((disp > fast_abs) | (disp > thresh * max(med, 1e-6))).tolist()
    spans: list[tuple[int, int, float]] = []
    start: int | None = None
    for i, flag in enumerate(hot):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            if i - start >= min_span:
                spans.append((start + 1, i + 1, float(disp[start:i].max())))
            start = None
    if start is not None and len(hot) - start >= min_span:
        spans.append((start + 1, len(hot) + 1, float(disp[start:].max())))
    global_fast = med if sum(hot) > 0.7 * len(hot) else None
    return [float(x) for x in disp], spans, global_fast


def cut_oracle(z: np.ndarray) -> tuple[list[int], float, float]:
    """Detect scene cuts via 2-step latent cosine correlation dips."""
    zf = np.asarray(z, dtype=np.float32)
    t_lat = zf.shape[1] if zf.ndim == 4 else 0
    if t_lat <= 8:
        return [], 1.0, 0.72
    zt = np.transpose(zf, (1, 0, 2, 3)).reshape(t_lat, -1)
    zt = zt - zt.mean(axis=1, keepdims=True)
    norms = np.maximum(np.linalg.norm(zt, axis=1, keepdims=True), 1e-6)
    zn = zt / norms
    cs = (zn[:-2] * zn[2:]).sum(axis=1)
    csl = [float(c) for c in cs]
    cmed = sorted(csl)[len(csl) // 2]
    thr = min(0.72, 0.8 * cmed)
    cand = [(c, i + 1) for i, c in enumerate(csl) if c < thr]
    walls: list[int] = []
    while cand:
        _, seedw = min(cand)
        walls.append(seedw)
        cand = [(c, w_) for c, w_ in cand if abs(w_ - seedw) > 3]
    walls.sort()
    return walls, float(cmed), float(thr)


def plan_temporal_chunks(
    t_lat: int,
    chunk_frames: int = WINDOW_FRAMES,
    temporal_border: int = 4,
    motions: list[float] | None = None,
    warnings: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Plan phase-aligned (`start_lat % 5 == 0`) temporal chunks with DP motion awareness."""
    if t_lat < 2 or (t_lat - 2) % GROUP_PHASE != 0:
        raise ValueError(f"Expected H3 latent time length 2 + 5*k, got {t_lat}")
    chunk_lat = px_to_lat_count(padded_frames(max(5, chunk_frames)))
    wl = min(chunk_lat, t_lat)
    while wl > 7 and 0 < t_lat - wl < max(4, temporal_border):
        wl -= GROUP_PHASE
    if t_lat <= wl:
        return [{
            "start_lat": 0,
            "end_lat": t_lat,
            "px_frames": lat_to_px_count(t_lat),
            "overlap_prev": 0,
            "phase_ok": True,
        }]

    if wl < 17:
        msg = (
            f"Temporal chunk width {wl} latent (~{lat_to_px_frame(wl)} px) falls below "
            f"H3 content-time floor (~56 px frames); expect mild texture churn."
        )
        LOG.warning("[tessera] %s", msg)
        if warnings is not None:
            warnings.append(msg)

    stride_s = max(1, wl - temporal_border)
    last_s = t_lat - wl
    n_mv = max(1, -(-last_s // stride_s))
    pos = sorted({round(i * last_s / n_mv) for i in range(n_mv + 1)})

    if motions and len(pos) > 2:
        def _bcost(idx: int) -> float:
            k = min(len(motions) - 1, max(0, idx - 1))
            return float(motions[k])

        even = list(pos)
        n_p = len(pos)
        dp: list[dict[int, tuple[float, int]]] = [{} for _ in range(n_p)]
        dp[0][0] = (0.0, -1)
        for i in range(1, n_p):
            fixed_last = i == n_p - 1
            cands = [last_s] if fixed_last else list(range(1, last_s))
            for p in cands:
                best: tuple[float, int] | None = None
                for pp, (cst, _) in dp[i - 1].items():
                    if 1 <= p - pp <= stride_s:
                        if best is None or cst < best[0]:
                            best = (cst, pp)
                if best is None:
                    continue
                cost = best[0] + (0.0 if fixed_last else _bcost(p + wl) + 0.02 * abs(p - even[i]))
                old = dp[i].get(p)
                if old is None or cost < old[0]:
                    dp[i][p] = (cost, best[1])
        if last_s in dp[-1]:
            seq = [last_s]
            i, p = n_p - 1, last_s
            while i > 0:
                p = dp[i][p][1]
                seq.append(p)
                i -= 1
            pos = sorted(seq)

    # Snap mid-span starts to multiples of 5 so H3's FRAME_PER_TOKEN cadence stays in phase.
    if len(pos) > 2:
        snapped = [pos[0]]
        for p in pos[1:-1]:
            q = GROUP_PHASE * round(p / float(GROUP_PHASE))
            while q - snapped[-1] > stride_s:
                q -= GROUP_PHASE
            if q - snapped[-1] >= 1 and q < last_s:
                snapped.append(q)
        if last_s - snapped[-1] > stride_s:
            q = last_s - stride_s
            q += (-q) % GROUP_PHASE
            if q - snapped[-1] >= 1 and last_s - q >= 1:
                snapped.append(q)
        snapped.append(last_s)
        pos = snapped

    chunks: list[dict[str, Any]] = []
    prev_end = 0
    for idx, start_l in enumerate(pos):
        end_l = start_l + wl
        overlap = max(0, prev_end - start_l) if idx > 0 else 0
        phase_ok = (start_l % GROUP_PHASE == 0)
        if not phase_ok:
            msg = f"Temporal chunk {idx} start latent={start_l} is not divisible by {GROUP_PHASE}"
            LOG.warning("[tessera] %s", msg)
            if warnings is not None:
                warnings.append(msg)
        chunks.append({
            "start_lat": start_l,
            "end_lat": end_l,
            "px_frames": lat_to_px_count(wl),
            "overlap_prev": overlap,
            "phase_ok": phase_ok,
        })
        prev_end = end_l
    return chunks


# ---------------------------------------------------------------------------
# Engine Resolution, Command Building & Execution
# ---------------------------------------------------------------------------

def resolve_tela_binary(bin_dir: Path, use_thermal: bool | None = None, *, inband_guide: bool = False) -> Path:
    """Resolve `tela_tessera.exe`, `bin/tela_thermal.exe`, or `bin/tela.exe`."""
    if inband_guide:
        cand = bin_dir / "tela_tessera.exe"
        if cand.is_file():
            return cand
        fallback = ROOT / "work" / "regenerate" / "tessera" / "bin" / "tela_tessera.exe"
        if fallback.is_file():
            return fallback
        return cand
    if use_thermal is None:
        use_thermal = bool((os.getenv("TELA_STUDIO_DUTY_FILE") or "").strip())
    if use_thermal:
        therm = bin_dir / "tela_thermal.exe"
        if therm.is_file():
            return therm
    local_tess = bin_dir / "tela_tessera.exe"
    if not (bin_dir / "tela.exe").is_file() and local_tess.is_file():
        return local_tess
    return bin_dir / "tela.exe"


def _resolve_ffmpeg_tools(bin_dir: Path) -> tuple[Path, Path]:
    ffmpeg, ffprobe = bin_dir / "ffmpeg.exe", bin_dir / "ffprobe.exe"
    if not ffmpeg.is_file():
        alt = ROOT / "bin" / "ffmpeg.exe"
        if alt.is_file():
            ffmpeg = alt
    if not ffprobe.is_file():
        alt = ROOT / "bin" / "ffprobe.exe"
        if alt.is_file():
            ffprobe = alt
    return ffmpeg, ffprobe


def parse_lora_spec(raw: str) -> tuple[str, float, str]:
    """Parse `<path>[:strength[:fold|branch|ref]]` without breaking Windows drive letters."""
    text = str(raw or "").strip()
    if not text:
        raise ValueError("Empty --lora spec")
    sep = max(text.rfind("/"), text.rfind("\\"))
    tail_idx = max(sep, 1)
    first_colon = text.find(":", tail_idx)
    if first_colon < 0:
        return text, 1.0, "branch"
    path_part = text[:first_colon]
    rest = text[first_colon + 1:].split(":")
    if len(rest) > 2:
        raise ValueError(f"Invalid --lora spec: {raw!r}")
    strength = float(rest[0]) if rest[0] else 1.0
    mode = rest[1].strip().lower() if len(rest) == 2 and rest[1].strip() else "branch"
    if mode not in ("fold", "branch", "ref"):
        raise ValueError(f"Invalid LoRA attach mode {mode!r} in {raw!r}")
    return path_part, strength, mode


def resolve_recipe_config(args: argparse.Namespace) -> dict[str, Any]:
    """Merge recipe preset defaults with explicit CLI overrides."""
    name = str(getattr(args, "recipe", "tessera_lms_hq6") or "tessera_lms_hq6")
    if name not in RECIPES:
        raise ValueError(f"Unknown recipe: {name!r}")
    base = RECIPES[name]

    model = getattr(args, "model", None) or base["model"]
    sampler = getattr(args, "sampler", None) or base["sampler"]
    if sampler not in VALID_SAMPLERS:
        raise ValueError(f"Unsupported sampler: {sampler!r}")
    shift = getattr(args, "shift", None) or base["shift"]
    raw_knots = getattr(args, "knots", None)
    knots = parse_knots_csv(raw_knots) if raw_knots else tuple(base["knots"])
    if not knots:
        raise ValueError(f"Recipe {name!r} requires --knots")

    raw_loras = list(getattr(args, "lora", None) or [])
    loras = tuple(parse_lora_spec(spec) for spec in raw_loras) if raw_loras else tuple(base["loras"])

    raw_crop = str(getattr(args, "video_ref_crop", "auto") or "auto").strip().lower()
    video_ref_crop = base["default_video_ref_crop"] if raw_crop == "auto" else raw_crop

    head_sampler = base.get("head_sampler", sampler)
    head_loras = tuple(base.get("head_loras", loras))
    fine_below = float(base.get("fine_below_sigma", 0.0))

    spark_choice = str(getattr(args, "spark", "auto") or "auto").strip().lower()
    default_spark = bool(base.get("default_spark", REFINE_SPARK))
    spark_on = default_spark if spark_choice == "auto" else (spark_choice == "on")

    hero_knots = parse_knots_csv(args.hero_knots) if getattr(args, "hero_knots", "") else None
    raw_h_loras = list(getattr(args, "hero_lora", None) or [])
    hero_loras = tuple(parse_lora_spec(spec) for spec in raw_h_loras) if raw_h_loras else None
    hero_sampler = str(getattr(args, "hero_sampler", "") or "").strip() or None
    if hero_sampler and hero_sampler not in VALID_SAMPLERS:
        raise ValueError(f"Unsupported --hero-sampler: {hero_sampler!r}")

    return {
        "recipe": name,
        "model": model,
        "sampler": sampler,
        "knots": knots,
        "shift": shift,
        "loras": loras,
        "head_sampler": head_sampler,
        "head_loras": head_loras,
        "fine_below_sigma": fine_below,
        "video_ref_crop": video_ref_crop,
        "spark": spark_on,
        "hero_knots": hero_knots,
        "hero_loras": hero_loras,
        "hero_sampler": hero_sampler,
        "standalone_refvsr": bool(base.get("standalone_refvsr", False)),
        "refvsr_steps": int(base.get("refvsr_steps", 2)),
        "refvsr_denoise": float(base.get("refvsr_denoise", 0.5)),
    }


def binary_supports_decode(tla: Path) -> bool:
    """Return True if `tla` supports the direct `tela decode` subcommand (PR #500+)."""
    if is_tessera_binary(tla) or not tla.is_file():
        return False
    key = tla.resolve()
    if key in _DECODE_CAP_CACHE:
        return _DECODE_CAP_CACHE[key]
    try:
        proc = subprocess.run([str(tla), "decode", "--help"], capture_output=True, timeout=10)
        ok = (proc.returncode == 0 and b"usage: tela decode" in (proc.stdout + proc.stderr))
    except Exception:
        ok = False
    _DECODE_CAP_CACHE[key] = ok
    return ok


def _resolve_mt_video_vae(models: Path) -> Path | None:
    """Locate H3-VAE-MT FP16 without leaking host roots into isolated temp-dir unit tests."""
    for rel in (VIDEO_VAE_MT_FP16, VIDEO_VAE_MT_ALT):
        cand = _resolve_asset_multi(models, rel)
        if cand.is_file():
            return cand
    return None


def _resolve_video_decoder_opts(
    models: Path, vae_decode: str, video_vae_override: Path | None,
) -> tuple[str, Path]:
    """Resolve effective `(vae_dec_quant, decoder_path)` for final Video VAE decoding."""
    choice = str(vae_decode or "auto").strip().lower()
    if video_vae_override is not None:
        if choice == "auto":
            choice = "fp16" if "fp16" in video_vae_override.name.lower() else "int8"
        quant = "fp16" if choice == "fp16" else "int8:bf16"
        return quant, video_vae_override
    if choice == "int8":
        return "int8:bf16", models / MODEL_FILES["video_decoder"]
    mt_path = _resolve_mt_video_vae(models)
    if choice == "auto":
        if mt_path is not None:
            return "fp16", mt_path
        return "int8:bf16", models / MODEL_FILES["video_decoder"]
    if choice == "fp16":
        if mt_path is not None:
            return "fp16", mt_path
        cand = _resolve_asset_multi(models, VIDEO_VAE_FP16)
        if cand.is_file():
            return "fp16", cand
        return "fp16", models / VIDEO_VAE_FP16
    return "int8:bf16", models / MODEL_FILES["video_decoder"]


def _resolve_asset_multi(models: Path, raw: str) -> Path:
    p = Path(raw)
    if p.is_absolute():
        return p
    cand = models / p
    if cand.is_file():
        return cand
    # Only fall back to alternate real model roots when `models` itself is a real model root
    # (never mask missing-file errors inside isolated temp-dir unit tests).
    if models.resolve() in {Path(r"M:\Models").resolve(), Path(r"V:\Tela_Models").resolve()}:
        for root_alt in (Path(r"V:\Tela_Models"), Path(r"M:\Models")):
            alt = root_alt / p
            if alt.is_file():
                return alt
    return cand


def _resolve_upscaler_path(models: Path, override: Path | None, *, standalone_refvsr: bool = False) -> Path:
    if override is not None:
        return override
    if standalone_refvsr:
        return _resolve_asset_multi(models, REFVSR_UPSAMPLER_FP32)
    cand_2d = _resolve_asset_multi(models, UPSCALER_2D_CONV_V1)
    if cand_2d.is_file():
        return cand_2d
    return models / MODEL_FILES["upscaler"]


def resolve_recipe_paths(
    models: Path,
    cfg: dict[str, Any],
    *,
    upscaler_override: Path | None = None,
    vae_decode: str = "auto",
    video_vae_override: Path | None = None,
) -> dict[str, Any]:
    """Resolve checkpoint, codecs, upscaler, and all LoRA paths under `models`."""
    ckpt_key = "curve_base" if cfg["model"] == "ref2va" else "checkpoint"
    dec_quant, dec_path = _resolve_video_decoder_opts(models, vae_decode, video_vae_override)
    paths: dict[str, Any] = {
        "checkpoint": models / MODEL_FILES[ckpt_key],
        "text": models / MODEL_FILES["text"],
        "vae": models / MODEL_FILES["vae"],
        "video_decoder": dec_path,
        "video_decode_quant": dec_quant,
        "audio_vae": models / MODEL_FILES["audio_vae"],
        "upscaler": _resolve_upscaler_path(
            models, upscaler_override, standalone_refvsr=bool(cfg.get("standalone_refvsr", False)),
        ),
        "loras": [(_resolve_asset_multi(models, p), s, m) for p, s, m in cfg["loras"]],
        "head_loras": [(_resolve_asset_multi(models, p), s, m) for p, s, m in cfg["head_loras"]],
    }
    if cfg.get("hero_loras") is not None:
        paths["hero_loras"] = [(_resolve_asset_multi(models, p), s, m) for p, s, m in cfg["hero_loras"]]
    return paths


def compute_draft_crop(
    tile: dict[str, Any], target_w: int, target_h: int, draft_w: int, draft_h: int,
) -> tuple[int, int, int, int, bool]:
    """Map tile pixel coordinates back onto even yuv420p crop bounds on the draft video."""
    px0, py0 = int(tile["x"]) * CELL, int(tile["y"]) * CELL
    pw, ph = int(tile["w"]) * CELL, int(tile["h"]) * CELL
    sx0_f = px0 * draft_w / float(target_w)
    sy0_f = py0 * draft_h / float(target_h)
    sx1_f = (px0 + pw) * draft_w / float(target_w)
    sy1_f = (py0 + ph) * draft_h / float(target_h)

    even_w = draft_w - (draft_w % 2)
    even_h = draft_h - (draft_h % 2)
    ix0 = max(0, min(even_w - 2, (int(round(sx0_f)) // 2) * 2))
    iy0 = max(0, min(even_h - 2, (int(round(sy0_f)) // 2) * 2))
    ix1 = max(ix0 + 2, min(even_w, ((int(round(sx1_f)) + 1) // 2) * 2))
    iy1 = max(iy0 + 2, min(even_h, ((int(round(sy1_f)) + 1) // 2) * 2))
    sw, sh = ix1 - ix0, iy1 - iy0
    exact = (
        abs(sx0_f - ix0) < 1e-4
        and abs(sy0_f - iy0) < 1e-4
        and abs((sx1_f - sx0_f) - sw) < 1e-4
        and abs((sy1_f - sy0_f) - sh) < 1e-4
    )
    return ix0, iy0, sw, sh, exact


def resolve_video_ref_spec(gpath: Path, width: int, height: int, mode: str) -> str:
    """Format `--ref` guide specification, optionally appending `:<mp>mp` up to H3's 0.98 MP cap."""
    norm = str(mode or "default").strip().lower()
    if norm in ("default", "0.23", "off", ""):
        return str(gpath)
    if norm == "native":
        mp = min(0.98, max(0.05, (int(width) * int(height)) / (1024.0 * 1024.0)))
        return f"{gpath}:{mp:.6f}mp"
    try:
        mp_val = float(norm)
    except ValueError as exc:
        raise ValueError(f"Unsupported --video-ref-mp value: {mode!r} (expected 'default', 'native', or float)") from exc
    if not (0.05 <= mp_val <= 2.0):
        raise ValueError(f"--video-ref-mp must lie in [0.05, 2.0], got {mp_val}")
    return f"{gpath}:{min(0.98, mp_val):.6f}mp"


def build_full_grain_guide_cmd(
    ffmpeg: Path,
    draft_mp4: Path,
    out_mp4: Path,
    total_frames: int,
    grain_strength: float,
    seed: int,
    *,
    soften_blend: float = 0.0,
    soften_sigma: float = 2.5,
) -> list[str]:
    """Build deterministic lossless x264 guide pre-pass (optional color-preserving HF soften and/or luma micro-grain)."""
    strength_i = max(0, min(100, int(round(float(grain_strength)))))
    alpha = max(0.0, min(1.0, float(soften_blend)))
    sigma = max(0.1, min(20.0, float(soften_sigma)))
    seed_i = int(seed) & 0x7FFFFFFF
    filters = [f"tpad=stop_mode=clone:stop={total_frames}"]
    color_args: tuple[str, ...] = ()
    if alpha > 0.0:
        if alpha >= 0.999:
            soft_chain = f"format=yuv420p10le,gblur=sigma={sigma:g}:steps=2:planes=7,format=yuv420p"
        else:
            # FFmpeg blend computes A * opacity + B * (1 - opacity), so [b] must be input A.
            soft_chain = (
                f"format=yuv420p10le,split[orig][bl];"
                f"[bl]gblur=sigma={sigma:g}:steps=2:planes=7[b];"
                f"[b][orig]blend=all_mode=normal:all_opacity={alpha:.4f},format=yuv420p"
            )
        filters.append(soft_chain)
        color_args = BT709_ARGS
    if strength_i > 0:
        filters.append(f"noise=c0s={strength_i}:c0f=t+u:c0_seed={seed_i}")
    filters.append("setsar=1")
    return [
        str(ffmpeg), "-nostdin", "-v", "error", "-i", str(draft_mp4), "-an",
        "-vf", ",".join(filters), "-frames:v", str(total_frames),
        "-c:v", "libx264", "-crf", "0", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        *color_args,
        str(out_mp4),
    ]


def build_crop_guide_cmd(
    ffmpeg: Path,
    draft_mp4: Path,
    out_mp4: Path,
    total_frames: int,
    crop: tuple[int, int, int, int] | None = None,
    trim_start: int = 0,
    count_frames: int | None = None,
) -> list[str]:
    """Build deterministic lossless x264 command extracting a video reference guide."""
    filters = [f"tpad=stop_mode=clone:stop={total_frames}"]
    if trim_start > 0:
        filters.append(f"trim=start_frame={trim_start},setpts=PTS-STARTPTS")
    if crop is not None:
        sx0, sy0, sw, sh = crop
        filters.append(f"crop={sw}:{sh}:{sx0}:{sy0}")
    filters.append("setsar=1")
    out_frames = count_frames if count_frames is not None else total_frames
    return [
        str(ffmpeg), "-nostdin", "-v", "error", "-i", str(draft_mp4), "-an",
        "-vf", ",".join(filters), "-frames:v", str(out_frames),
        "-c:v", "libx264", "-crf", "0", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        str(out_mp4),
    ]


def resolve_window_args(
    total_frames: int, window_frames: int, window_overlap: int, window_blend: str, sampler: str,
) -> list[str]:
    """Build `--window-*` CLI arguments ensuring compatibility with sampler history."""
    if not (0 < window_frames < total_frames):
        return ["--window-frames", str(total_frames)]
    raw_blend = str(window_blend or "auto").strip().lower()
    if raw_blend == "auto":
        blend = "average" if sampler in ZERO_HISTORY_SAMPLERS else "pin"
    else:
        head = raw_blend.split(":", 1)[0]
        if head in ("average", "warmup") and sampler not in ZERO_HISTORY_SAMPLERS:
            raise ValueError(
                f"Sampler {sampler!r} requires --window-blend pin (or auto), not {window_blend!r}"
            )
        blend = raw_blend
    return [
        "--window-frames", str(window_frames),
        "--window-overlap", str(window_overlap),
        "--window-blend", blend,
    ]


def _format_knot(val: float) -> str:
    txt = f"{float(val):.9f}".rstrip("0")
    return f"{txt}0" if txt.endswith(".") else txt


def build_tela_tile_cmd(
    *,
    tla: Path,
    models: Path,
    paths: dict[str, Any],
    device: int,
    loras: list[tuple[Path, float, str]] | tuple[tuple[Path, float, str], ...],
    canvas_path: Path,
    width_px: int,
    height_px: int,
    frames: int,
    window_args: list[str],
    sampler: str,
    knots: tuple[float, ...],
    shift: str,
    spark_on: bool,
    audio_path: Path,
    ref_args: list[str],
    seed: int,
    prompt_file: Path,
    output_path: Path,
    decode_off: bool = True,
    include_metadata: bool = True,
    extra_video_args: list[str] | None = None,
) -> list[str]:
    """Build a complete `tela.exe render` invocation for tile sampling or decode."""
    cmd = [
        str(tla), "render",
        "--models", str(models),
        "--video-vae", str(paths["vae"]),
        "--video-vae-decode", str(paths["video_decoder"]),
        "--audio-vae", str(paths["audio_vae"]),
        "--checkpoint", str(paths["checkpoint"]),
        "--text-encoder", str(paths["text"]),
        "--device", str(device),
        "--quant", "dit=int8",
        "--quant", "text=int8",
        "--quant", f"vae-video-dec={paths.get('video_decode_quant', 'int8:bf16')}",
    ]
    if ref_args:
        cmd.extend(["--quant", f"vae-video-enc={REFINE_VAE_ENCODE}"])
    if loras:
        for lp, strength, mode in loras:
            cmd.extend(["--lora", f"{lp}:{strength:g}:{mode}"])
    else:
        cmd.extend(["--lora", "none"])
    cmd.extend([
        "--canvas", str(canvas_path),
        "--size", f"{width_px}x{height_px}",
        "--frames", str(frames),
        *window_args,
        "--sampler", sampler,
        "--knots", ",".join(_format_knot(k) for k in knots),
        "--shift", shift,
        "--cfg", "1",
        "--spark", spark_mode(spark_on),
        "--audio", str(audio_path),
        "--ref-tokens", "full",
        *ref_args,
        "--seed", str(seed),
        "--prompt", "@" + str(prompt_file),
        "--preview", "off",
    ])
    if include_metadata:
        cmd.extend(["--metadata", "none"])
    if decode_off:
        cmd.append("--decode=off")
    if extra_video_args:
        cmd.extend(extra_video_args)
    cmd.extend(["-o", str(output_path)])
    return cmd


def _resolve_reference_args(
    args: argparse.Namespace, ffprobe: Path, target_size: tuple[int, int],
) -> tuple[list[str], list[dict[str, Any]]]:
    refs = list(getattr(args, "ref", None) or [])
    if not refs:
        return [], []
    ref_default = normalize_ref_size(getattr(args, "ref_image_size", DEFAULT_REF_IMAGE_SIZE))
    raw_sizes = list(getattr(args, "ref_size", None) or [])
    if raw_sizes and len(raw_sizes) != len(refs):
        raise ValueError("--ref-size must match the number of --ref arguments")
    ref_sizes = raw_sizes or [ref_default] * len(refs)
    ref_args: list[str] = []
    meta: list[dict[str, Any]] = []
    for idx, (path, raw_mode) in enumerate(zip(refs, ref_sizes), 1):
        st = video_stream(probe(path, ffprobe))
        rw, rh = int(st["width"]), int(st["height"])
        mode, mp = resolve_ref_megapixels(
            raw_mode, rw, rh, total_refs=len(refs), target_size=target_size, default=ref_default,
        )
        LOG.info("Ref %d/%d: %s (%dx%d, mode=%s -> %.6fmp)", idx, len(refs), path.name, rw, rh, mode, mp)
        ref_args.extend(["--ref", f"{path}:{mp:.9f}mp" if mp > 0 else str(path)])
        meta.append({"path": str(path), "width": rw, "height": rh, "mode": mode, "mp": mp})
    return ref_args, meta


def build_tela_decode_cmd(
    *,
    tla: Path,
    models: Path,
    paths: dict[str, Any],
    device: int,
    latent_path: Path,
    output_path: Path,
    extra_video_args: list[str] | None = None,
) -> list[str]:
    """Build direct `tela decode` command (PR #500+) without loading DiT or Qwen3-VL."""
    cmd = [
        str(tla), "decode", str(latent_path),
        "--models", str(models),
        "--video-vae-decode", str(paths["video_decoder"]),
        "--device", str(device),
        "--quant", f"vae-video-dec={paths.get('video_decode_quant', 'int8:bf16')}",
        "-o", str(output_path),
    ]
    if extra_video_args:
        cmd.extend(extra_video_args)
    return cmd


def build_tela_refvsr_standalone_cmd(
    *,
    tla: Path,
    models: Path,
    paths: dict[str, Any],
    device: int,
    loras: list[tuple[Path, float, str]] | tuple[tuple[Path, float, str], ...],
    input_mp4: Path,
    target_w: int,
    target_h: int,
    refvsr_steps: int,
    refvsr_denoise: float,
    frames: int,
    window_args: list[str],
    sampler: str,
    shift: str,
    spark_on: bool,
    audio_path: Path,
    ref_args: list[str],
    seed: int,
    prompt_file: Path,
    output_path: Path,
) -> list[str]:
    """Build native standalone TaoMate-RefVSR (#452) command on `tela.exe`."""
    lu_spec = (
        f"{paths['upscaler']}:size={target_w}x{target_h}"
        f":steps={int(refvsr_steps)}:denoise={float(refvsr_denoise):g}"
    )
    cmd = [
        str(tla), "render",
        "--models", str(models),
        "--video-vae", str(paths["vae"]),
        "--video-vae-decode", str(paths["video_decoder"]),
        "--audio-vae", str(paths["audio_vae"]),
        "--checkpoint", str(paths["checkpoint"]),
        "--text-encoder", str(paths["text"]),
        "--device", str(device),
        "--quant", "dit=int8",
        "--quant", "text=int8",
        "--quant", f"vae-video-dec={paths.get('video_decode_quant', 'int8:bf16')}",
    ]
    if ref_args:
        cmd.extend(["--quant", f"vae-video-enc={REFINE_VAE_ENCODE}"])
    if loras:
        for lp, strength, mode in loras:
            cmd.extend(["--lora", f"{lp}:{strength:g}:{mode}"])
    else:
        cmd.extend(["--lora", "none"])
    cmd.extend([
        "--canvas", str(input_mp4),
        "--latent-upscaler", lu_spec,
        "--frames", str(frames),
        *window_args,
        "--sampler", sampler,
        "--shift", shift,
        "--cfg", "1",
        "--spark", spark_mode(spark_on),
        "--audio", str(audio_path),
        "--ref-tokens", "full",
        *ref_args,
        "--seed", str(seed),
        "--prompt", "@" + str(prompt_file),
        "--preview", "off",
        "--crf", "0",
        "--pix-fmt", "yuv444p",
        "-o", str(output_path),
    ])
    return cmd


def _upscale_latent(
    latent_4d: np.ndarray,
    target_w: int,
    target_h: int,
    upscaler_path: Path,
    device: int,
    *,
    tier: int = 2,
) -> np.ndarray:
    """Lazy-import PyTorch + CUDA upscaler only during live execution when `--canvas` is omitted."""
    import torch
    from h3_latent_upscale import upscale

    torch.cuda.set_device(device)
    ten = torch.from_numpy(np.ascontiguousarray(latent_4d, dtype=np.float32)).unsqueeze(0)
    up = upscale(ten, target_w, target_h, upscaler_path, tier=tier).numpy()
    del ten
    torch.cuda.empty_cache()
    if not np.isfinite(up).all():
        raise RuntimeError("The latent upscaler returned non-finite values")
    return np.ascontiguousarray(up, dtype=np.float32)


_REF_STOPWORDS = frozenset({
    "the", "a", "an", "in", "on", "at", "from", "with", "for", "use", "preserve",
    "keep", "its", "he", "she", "they", "their", "them", "his", "her", "him",
    "subject", "picture", "video", "shot", "one", "two", "three", "four", "five",
    "original", "artwork", "portrait", "crop", "scale", "face", "sole", "rider",
    "passenger", "moving", "woman", "man", "robot", "mech", "large", "small",
    "silver", "olive", "weathered", "dark", "cream", "italian", "walking", "this",
    "that", "these", "those", "fully", "preserved", "match", "during", "only",
    "scene", "reference", "generation", "light", "none", "summary", "detailed",
    "description", "retention", "analysis", "overall", "soundscape", "music",
})

_ENV_CUE_WORDS = frozenset({
    "road", "landscape", "geography", "sky", "sea", "villas", "street", "background",
    "lighting", "palette", "style", "environment", "balustrade", "architecture",
    "hillside", "mountain", "room", "cliff", "bridge", "water", "city", "forest",
})

_DEFAULT_COMFY_PYTHON = Path(r"M:\ComfyUI-Easy-Install_9_work_1\ComfyUI-Easy-Install\python_embeded\python.exe")
_DEFAULT_QWEN3VL_DIR = Path(r"M:\Models\text_encoders\Qwen3-VL-8B-qwen-image-2.1-hf")
_DEFAULT_WEVISONE_DIR = Path(r"M:\Models\wevisone-vl\WeVisOne-VL-4B")


def _extract_subject_aliases(identity_phrase: str) -> list[str]:
    """Extract distinctive capitalized proper-noun aliases from a <Subject K> identity phrase."""
    cleaned = re.sub(r"<(?:Picture|Subject|Video)\s+\d+>", " ", identity_phrase)
    aliases: list[str] = []
    seen: set[str] = set()
    for tok in re.findall(r"(?<![^\W_])[^\W\d_][^\W_]*(?![^\W_])", cleaned):
        if len(tok) < 3:
            continue
        if tok[0].isupper() and tok.lower() not in _REF_STOPWORDS:
            low = tok.lower()
            if low not in seen:
                seen.add(low)
                aliases.append(tok)
    return aliases


def parse_prompt_reference_entities(prompt_raw: str, ref_count: int) -> list[dict[str, Any]]:
    """Parse <Subject K> and unbound <Picture P> entries from a prompt for per-tile ref routing."""
    if ref_count <= 0:
        return []
    entities: list[dict[str, Any]] = []
    bound_pics: set[int] = set()
    for match in re.finditer(r"(?m)^\s*<Subject\s+(\d+)>\s*(?:is|:|-)\s*(.+)$", prompt_raw):
        subj_idx = int(match.group(1))
        body = match.group(2).strip()
        pics = sorted({
            int(p) for p in re.findall(r"<Picture\s+(\d+)>", body)
            if 1 <= int(p) <= ref_count
        })
        if not pics:
            continue
        bound_pics.update(pics)
        first_sent = re.split(r"(?<=[.!?])\s+", body, maxsplit=1)[0].strip()
        id_phrase = re.split(
            r"\b(?:from|in\s+the\s+original|with\s+her\s+face|with\s+his\s+face)\b",
            first_sent, maxsplit=1, flags=re.IGNORECASE,
        )[0].strip(" ,.;:")
        clean_query = re.sub(r"<Picture\s+\d+>", " ", first_sent)
        clean_query = re.sub(r"\b(?:from|in|and)\s+(?=[,.;:]|$)", "", clean_query)
        clean_query = re.sub(r"\s+", " ", clean_query).strip(" ,.;:")
        clean_query = re.sub(r"(?:\s+\b(?:from|in|of|with|and|or))+\s*$", "", clean_query, flags=re.IGNORECASE).strip(" ,.;:")
        if not clean_query:
            clean_query = f"Subject {subj_idx}"
        entities.append({
            "id": f"subj_{subj_idx}",
            "subject_idx": subj_idx,
            "pics": pics,
            "kind": "entity",
            "query": clean_query,
            "aliases": _extract_subject_aliases(id_phrase or first_sent),
        })

    for p in range(1, ref_count + 1):
        if p in bound_pics:
            continue
        mention_lines = [
            ln.strip() for ln in prompt_raw.splitlines()
            if re.search(rf"<Picture\s+{p}>", ln)
        ]
        joined = " ".join(mention_lines).lower()
        words = set(re.findall(r"[a-z]+", joined))
        if mention_lines and (words & _ENV_CUE_WORDS):
            entities.append({
                "id": f"pic_{p}",
                "subject_idx": None,
                "pics": [p],
                "kind": "environment",
                "query": "",
                "aliases": [],
            })
        else:
            entities.append({
                "id": f"pic_{p}",
                "subject_idx": None,
                "pics": [p],
                "kind": "auto",
                "query": "",
                "aliases": [],
            })
    return entities


def _sentence_has_alias(sentence: str, alias: str) -> bool:
    return bool(re.search(rf"(?<![^\W_]){re.escape(alias)}(?![^\W_])", sentence))


def adapt_prompt_for_tile_refs(
    prompt_raw: str,
    prompt_mode: str,
    kept_pic_indices: list[int],
    total_refs: int,
    entities: list[dict[str, Any]],
    *,
    use_video_guide: bool,
    no_enhance_prompt: bool = False,
    enhance_style: str = "author_photo",
) -> str:
    """Prune absent <Subject>/<Picture> clauses and sequentially renumber surviving tags for one tile."""
    kept_sorted = sorted({int(p) for p in kept_pic_indices if 1 <= int(p) <= total_refs})
    all_pics = list(range(1, total_refs + 1))
    if kept_sorted == all_pics:
        if prompt_mode == "tessera_minimal":
            return build_tessera_minimal_prompt(total_refs, use_video_guide=use_video_guide, enhance_style=enhance_style)
        if prompt_mode == "tile_safe":
            return build_tile_safe_prompt(prompt_raw, total_refs, use_video_guide=use_video_guide)
        return (
            ic_prompt(prompt_raw)
            if (use_video_guide and "<Video 1>" not in prompt_raw and not no_enhance_prompt)
            else prompt_raw
        )

    if prompt_mode == "tessera_minimal":
        return build_tessera_minimal_prompt(len(kept_sorted), use_video_guide=use_video_guide, enhance_style=enhance_style)

    pic_remap = {old_p: new_i for new_i, old_p in enumerate(kept_sorted, 1)}
    dropped_pics = set(all_pics) - set(kept_sorted)
    kept_subjects: set[int] = set()
    dropped_subjects: set[int] = set()
    kept_aliases: set[str] = set()
    raw_dropped_aliases: set[str] = set()
    for ent in entities:
        s_idx = ent.get("subject_idx")
        if s_idx is None:
            continue
        if any(p in pic_remap for p in ent.get("pics", ())):
            kept_subjects.add(int(s_idx))
            kept_aliases.update(ent.get("aliases", ()))
        else:
            dropped_subjects.add(int(s_idx))
            raw_dropped_aliases.update(ent.get("aliases", ()))
    dropped_aliases = sorted(a for a in raw_dropped_aliases if a not in kept_aliases)
    subj_remap = {old_s: new_s for new_s, old_s in enumerate(sorted(kept_subjects), 1)}

    lines = prompt_raw.splitlines()
    out_lines: list[str] = []
    current_section = ""
    section_content_count = 0

    def _flush_section_fallback(next_section: str) -> None:
        if current_section == "summary" and section_content_count == 0 and use_video_guide:
            out_lines.append("[reference generation] Continuous shot matching <Video 1>.")
        _ = next_section

    for raw_ln in lines:
        stripped = raw_ln.strip()
        if not stripped:
            out_lines.append("")
            continue
        if re.match(r"^[a-z_]+:\s*$", stripped):
            _flush_section_fallback(stripped[:-1].lower())
            current_section = stripped[:-1].lower()
            section_content_count = 0
            out_lines.append(stripped)
            continue

        m_subj = re.match(r"^<Subject\s+(\d+)>", stripped)
        if m_subj and int(m_subj.group(1)) in dropped_subjects:
            continue
        m_pic = re.match(r"^<Picture\s+(\d+)>", stripped)
        if m_pic and int(m_pic.group(1)) in dropped_pics:
            continue

        # Handle timestamp prefix lines like "2.5-5.0 seconds. ..." while keeping prefix if body survives.
        time_prefix = ""
        body = stripped
        m_time = re.match(r"^(\d+\.\d+-\d+\.\d+\s+seconds\.\s+)(.*)$", stripped)
        if m_time:
            time_prefix, body = m_time.group(1), m_time.group(2)

        sents = re.split(r"(?<=[.!?])\s+", body)
        kept_sents: list[str] = []
        prev_dropped = False
        for sent in sents:
            if not sent.strip():
                continue
            ref_dropped_subj = any(
                int(x) in dropped_subjects for x in re.findall(r"<Subject\s+(\d+)>", sent)
            )
            ref_dropped_pic = any(
                int(x) in dropped_pics for x in re.findall(r"<Picture\s+(\d+)>", sent)
            )
            has_dropped_alias = any(_sentence_has_alias(sent, a) for a in dropped_aliases)
            has_kept_mention = (
                any(int(x) in subj_remap for x in re.findall(r"<Subject\s+(\d+)>", sent))
                or any(int(x) in pic_remap for x in re.findall(r"<Picture\s+(\d+)>", sent))
                or any(_sentence_has_alias(sent, a) for a in kept_aliases)
            )
            is_pronoun_cont = (
                prev_dropped
                and not has_kept_mention
                and bool(re.match(r"^(?:He|She|His|Her|Him|They|Their|Them)\b", sent.strip()))
            )
            if ref_dropped_subj or ref_dropped_pic or has_dropped_alias or is_pronoun_cont:
                prev_dropped = True
                continue
            prev_dropped = False
            kept_sents.append(sent)

        if not kept_sents:
            continue
        rebuilt = (time_prefix + " ".join(kept_sents)).strip()
        # Clean stray dangling "and ." / empty conjunctions if a drop occurred inside a list (defensive).
        rebuilt = re.sub(r"\s+", " ", rebuilt)
        out_lines.append(rebuilt)
        section_content_count += 1
    _flush_section_fallback("")

    # Collapse consecutive blank lines and drop empty section headers.
    compact_lines: list[str] = []
    for ln in out_lines:
        if ln == "" and (not compact_lines or compact_lines[-1] == ""):
            continue
        compact_lines.append(ln)
    adapted = "\n".join(compact_lines).strip()

    # Single-pass sequential tag renumbering prevents collisions (e.g., 5->3 then 3->2).
    adapted = re.sub(
        r"<Picture\s+(\d+)>",
        lambda m: f"<Picture {pic_remap[int(m.group(1))]}>" if int(m.group(1)) in pic_remap else "",
        adapted,
    )
    adapted = re.sub(
        r"<Subject\s+(\d+)>",
        lambda m: f"<Subject {subj_remap[int(m.group(1))]}>" if int(m.group(1)) in subj_remap else "",
        adapted,
    )
    adapted = re.sub(r"[ \t]{2,}", " ", adapted).strip()

    if prompt_mode == "tile_safe":
        return build_tile_safe_prompt(adapted, len(kept_sorted), use_video_guide=use_video_guide)

    wrapped = (
        ic_prompt(adapted)
        if (use_video_guide and "<Video 1>" not in adapted and not no_enhance_prompt)
        else adapted
    )
    if use_video_guide:
        return (
            wrapped
            + "\n\nTile constraint: This crop is one spatial section of <Video 1>. "
            "Preserve only the objects and silhouettes already visible in <Video 1>; "
            "do not insert any characters or heads absent from <Video 1>."
        )
    return wrapped


def _slice_ref_args(ref_args: list[str], kept_pics: list[int]) -> list[str]:
    """Select only the 1-based kept (--ref, spec) pairs while preserving original order."""
    pairs: list[tuple[str, str]] = []
    idx = 0
    while idx + 1 < len(ref_args):
        if ref_args[idx] == "--ref":
            pairs.append((ref_args[idx], ref_args[idx + 1]))
            idx += 2
        else:
            idx += 1
    out: list[str] = []
    for p in sorted(kept_pics):
        if 1 <= p <= len(pairs):
            out.extend(pairs[p - 1])
    return out


def _file_sha256_quick(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _has_vlm_grounding_runtime(models: Path) -> bool:
    """Return True when ComfyUI CUDA Python and local Qwen3-VL grounding weights are available."""
    if not _DEFAULT_COMFY_PYTHON.is_file():
        return False
    if (models / "text_encoders" / "Qwen3-VL-8B-qwen-image-2.1-hf").is_dir() or (
        models / "wevisone-vl" / "WeVisOne-VL-4B"
    ).is_dir():
        return True
    try:
        resolved = models.resolve()
    except OSError:
        resolved = models
    if resolved in {Path(r"M:\Models").resolve(), Path(r"V:\Tela_Models").resolve()}:
        return _DEFAULT_QWEN3VL_DIR.is_dir() or _DEFAULT_WEVISONE_DIR.is_dir()
    return False


def resolve_tile_ref_filter_active(
    mode: str,
    *,
    has_runtime: bool,
    ref_count: int,
    tile_count: int,
) -> bool:
    """Resolve whether per-tile VLM reference filtering runs for this pass."""
    norm = str(mode or "auto").strip().lower()
    if norm not in ("auto", "on", "off"):
        raise ValueError(f"Unsupported --tile-ref-filter mode: {mode!r}")
    if norm == "off" or int(ref_count) <= 0 or int(tile_count) <= 1:
        return False
    if norm == "on":
        return True
    return bool(has_runtime)


def _resolve_vlm_grounding_runtime() -> tuple[Path, Path, Path]:
    comfy_py = _DEFAULT_COMFY_PYTHON
    if not comfy_py.is_file():
        raise FileNotFoundError(f"ComfyUI CUDA Python required for --tile-ref-filter auto/on not found: {comfy_py}")
    if _DEFAULT_QWEN3VL_DIR.is_dir():
        proc_dir = _DEFAULT_WEVISONE_DIR if _DEFAULT_WEVISONE_DIR.is_dir() else _DEFAULT_QWEN3VL_DIR
        return comfy_py, _DEFAULT_QWEN3VL_DIR, proc_dir
    if _DEFAULT_WEVISONE_DIR.is_dir():
        return comfy_py, _DEFAULT_WEVISONE_DIR, _DEFAULT_WEVISONE_DIR
    raise FileNotFoundError(f"No local Qwen3-VL grounding model found under {_DEFAULT_QWEN3VL_DIR.parent}")


def _run_vlm_entity_grounding(
    *,
    input_mp4: Path,
    frame_count: int,
    ref_paths: list[Path],
    entities: list[dict[str, Any]],
    device: int,
    work: Path,
    env: dict[str, str],
) -> dict[str, Any]:
    """Run local Qwen3-VL-8B in an isolated subprocess to locate 2D bboxes for each subject across keyframes."""
    comfy_py, model_dir, proc_dir = _resolve_vlm_grounding_runtime()
    cache_root = Path(r"V:\Tela_Cache\tmp")
    cache_root.mkdir(parents=True, exist_ok=True)
    cache_key = hashlib.sha256(json.dumps({
        "v": 2,
        "input_sha": _file_sha256_quick(input_mp4),
        "refs_sha": [_file_sha256_quick(p) for p in ref_paths],
        "entities": entities,
        "frames": int(frame_count),
    }, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    cache_json = cache_root / f"tessera_ref_grounding_{cache_key}.json"
    if cache_json.is_file():
        LOG.info("[tessera:refs] Reusing cached VLM grounding %s", cache_json.name)
        return json.loads(cache_json.read_text(encoding="utf-8"))

    stride = max(1, min(12, int(frame_count) // 10))
    kf_indices = list(range(0, int(frame_count), stride))
    if kf_indices[-1] != int(frame_count) - 1:
        kf_indices.append(int(frame_count) - 1)

    req_json = work / "tile_ref_grounding_req.json"
    out_json = work / "tile_ref_grounding_out.json"
    req_json.write_text(json.dumps({
        "model_dir": str(model_dir),
        "proc_dir": str(proc_dir),
        "input_mp4": str(input_mp4),
        "ref_paths": [str(p) for p in ref_paths],
        "entities": entities,
        "kf_indices": kf_indices,
        "device": int(device),
    }, indent=2), encoding="utf-8")

    worker_code = r"""
import json, re, sys, time, cv2, torch
from PIL import Image
from transformers import AutoProcessor, Qwen3VLForConditionalGeneration

req = json.load(open(sys.argv[1], encoding="utf-8"))
out_path = sys.argv[2]
t0 = time.perf_counter()
proc = AutoProcessor.from_pretrained(req["proc_dir"], local_files_only=True, min_pixels=256*28*28, max_pixels=768*28*28)
model = Qwen3VLForConditionalGeneration.from_pretrained(
    req["model_dir"], torch_dtype=torch.bfloat16, device_map=f"cuda:{req['device']}", local_files_only=True,
).eval()

def ask_json(images, prompt_text, max_new=64):
    content = [{"type": "image", "image": im} for im in images]
    content.append({"type": "text", "text": prompt_text})
    txt = proc.apply_chat_template([{"role": "user", "content": content}], tokenize=False, add_generation_prompt=True)
    inp = proc(text=[txt], images=images, return_tensors="pt").to(f"cuda:{req['device']}")
    with torch.inference_mode():
        gen = model.generate(**inp, max_new_tokens=max_new, do_sample=False)
    raw = proc.batch_decode(gen[:, inp.input_ids.shape[1]:], skip_special_tokens=True)[0].strip()
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(0)), raw
        except Exception:
            pass
    return None, raw

def load_thumb(path, max_side=384):
    im = Image.open(path).convert("RGB")
    im.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    return im

entities = req["entities"]
ref_paths = req["ref_paths"]

# Classify unbound "auto" pictures as foreground entity vs environment/style ref.
for ent in entities:
    if ent.get("kind") == "auto":
        p_idx = ent["pics"][0] - 1
        thumb = load_thumb(ref_paths[p_idx])
        data, _ = ask_json(
            [thumb],
            'Classify this reference image for video upscaling. If it depicts a specific foreground character, creature, or unique hero object, output ONLY JSON {"kind": "entity", "query": "short visual description"}. If it is a background/location/environment/lighting/palette reference, output ONLY JSON {"kind": "environment", "query": ""}.',
            max_new=64,
        )
        if isinstance(data, dict) and data.get("kind") == "entity" and data.get("query"):
            ent["kind"] = "entity"
            ent["query"] = str(data["query"])
        else:
            ent["kind"] = "environment"

cap = cv2.VideoCapture(req["input_mp4"])
kfs = []
for fi in req["kf_indices"]:
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(fi))
    ok, bgr = cap.read()
    if ok:
        kfs.append((int(fi), Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))))
cap.release()

entity_list = [e for e in entities if e.get("kind") == "entity"]
detections = {}
for ent in entity_list:
    others = [o["query"] for o in entity_list if o["id"] != ent["id"] and o.get("query")]
    disamb = f" (NOT {', '.join(others)})" if others else ""
    ref_thumb = load_thumb(ref_paths[ent["pics"][0] - 1], max_side=384)
    per_frame = {}
    for fi, kf_im in kfs:
        data, raw = ask_json(
            [ref_thumb, kf_im],
            f"Image 1 is a reference of: {ent['query']}{disamb}. "
            f"Detect this exact subject in Image 2 (from any camera angle, including side or back view). "
            f"If clearly visible (even partially), output ONLY JSON "
            f"{{\"present\": true, \"bbox_2d\": [x1, y1, x2, y2]}} in 0..1000 coordinates. "
            f"If absent from Image 2, output ONLY {{\"present\": false, \"bbox_2d\": null}}.",
            max_new=48,
        )
        if isinstance(data, dict) and data.get("present") and isinstance(data.get("bbox_2d"), list) and len(data["bbox_2d"]) == 4:
            box = [max(0, min(1000, int(v))) for v in data["bbox_2d"]]
            if box[2] > box[0] and box[3] > box[1]:
                per_frame[str(fi)] = box
            else:
                per_frame[str(fi)] = None
        else:
            per_frame[str(fi)] = None
    detections[ent["id"]] = per_frame

res = {
    "model_dir": req["model_dir"],
    "kf_indices": [fi for fi, _ in kfs],
    "entities": entities,
    "detections": detections,
    "elapsed_s": round(time.perf_counter() - t0, 2),
}
open(out_path, "w", encoding="utf-8").write(json.dumps(res, indent=2))
print(f"[tessera:vlm] Grounded {len(entity_list)} entities across {len(kfs)} keyframes in {res['elapsed_s']:.1f}s", flush=True)
"""
    worker_py = work / "tile_ref_grounding_worker.py"
    worker_py.write_text(worker_code, encoding="utf-8")
    vlm_env = dict(env)
    command(str(comfy_py), "-B", "-u", str(worker_py), str(req_json), str(out_json), env=vlm_env)
    data = json.loads(out_json.read_text(encoding="utf-8"))
    cache_json.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data


def route_refs_per_tile(
    *,
    tiles: list[dict[str, Any]],
    chunk_frame_range: tuple[int, int] | None,
    target_w: int,
    target_h: int,
    draft_w: int,
    draft_h: int,
    ref_count: int,
    grounding: dict[str, Any],
    pad_px: int = 24,
) -> dict[int, list[int]]:
    """Intersect full-frame VLM entity bboxes against each tile's draft crop to pick present <Picture P> indices."""
    entities = grounding.get("entities") or []
    detections = grounding.get("detections") or {}
    env_pics = {
        int(p)
        for ent in entities
        if ent.get("kind") == "environment"
        for p in ent.get("pics", ())
        if 1 <= int(p) <= ref_count
    }
    routing: dict[int, list[int]] = {}
    for tile in tiles:
        sx0, sy0, sw, sh, _ = compute_draft_crop(tile, target_w, target_h, draft_w, draft_h)
        tx0, ty0, tx1, ty1 = sx0, sy0, sx0 + sw, sy0 + sh
        kept: set[int] = set(env_pics)
        for ent in entities:
            if ent.get("kind") != "entity":
                continue
            per_frame = detections.get(ent["id"]) or {}
            hit = False
            for fi_str, box in per_frame.items():
                if not box:
                    continue
                fi = int(fi_str)
                if chunk_frame_range is not None:
                    if not (chunk_frame_range[0] - 12 <= fi <= chunk_frame_range[1] + 12):
                        continue
                bx0 = box[0] * draft_w / 1000.0 - float(pad_px)
                by0 = box[1] * draft_h / 1000.0 - float(pad_px)
                bx1 = box[2] * draft_w / 1000.0 + float(pad_px)
                by1 = box[3] * draft_h / 1000.0 + float(pad_px)
                if bx1 > tx0 and bx0 < tx1 and by1 > ty0 and by0 < ty1:
                    hit = True
                    break
            if hit:
                kept.update(int(p) for p in ent.get("pics", ()) if 1 <= int(p) <= ref_count)
        routing[int(tile["index"])] = sorted(kept)
    return routing


def resolve_prompt_mode(raw_mode: str | None, recipe: str, *, no_enhance_prompt: bool = False) -> str:
    """Resolve effective prompt mode (`tessera_minimal`, `scene`, or `tile_safe`)."""
    if no_enhance_prompt:
        return "scene"
    mode = str(raw_mode or "auto").strip().lower()
    if mode == "auto":
        return "tessera_minimal" if recipe == "tessera_split" else "scene"
    if mode not in ("tessera_minimal", "scene", "tile_safe"):
        raise ValueError(f"Unsupported --prompt-mode: {raw_mode!r}")
    return mode


def build_tile_safe_prompt(scene_text: str, ref_count: int, *, use_video_guide: bool) -> str:
    """Wrap a scene style/palette prompt so empty tiles do not clone subjects from full-frame <Picture N>."""
    if use_video_guide:
        pic_clause = (
            "Use <Picture 1> solely as a palette, texture, lighting, and brushwork sample. "
            if ref_count == 1
            else (
                f"Use <Picture 1> through <Picture {ref_count}> solely as palette, texture, lighting, and brushwork samples. "
                if ref_count > 1
                else ""
            )
        )
        head = (
            "Enhance <Video 1> into a high-quality version of the same moving partial view. "
            "The sole source of shapes, positions, object count, and movement in every frame is the cropped footage <Video 1>. "
            "Preserve every visible silhouette and every empty space exactly. "
            "Keep the camera motion, proportions, timing, and framing unchanged throughout. "
            "This view is only one small section of a larger frame. "
            + pic_clause
            + "Do not reproduce the full scene or insert any characters or objects into this crop that are absent from <Video 1>."
        )
    else:
        head = (
            "Enhance the input frames as a moving partial view of a larger scene. "
            "Preserve every visible silhouette, object count, empty space, and framing exactly. "
            "No added subjects, no duplicated objects, no new motion or text."
        )
    body = scene_text.strip()
    if not body:
        return head
    return (
        head
        + "\n\nStyle/texture guidance: "
        + body
        + "\n\nPreserve only what already appears in this crop from first frame to last. "
        "No added subjects, no duplicated objects, no new motion or text."
    )


def build_tessera_minimal_prompt(
    ref_count: int, *, use_video_guide: bool, enhance_style: str = "author_photo",
) -> str:
    """Build neutral Tessera enhancement prompt matching `tessera_upscaler.json` (#8/#446)."""
    style_key = str(enhance_style or "author_photo").strip().lower()
    if style_key not in ENHANCE_STYLE_PHRASES:
        raise ValueError(f"Unsupported --enhance-style: {enhance_style!r} (choices: {', '.join(ENHANCE_STYLE_PHRASES)})")
    enhance_line = ENHANCE_STYLE_PHRASES[style_key]
    if use_video_guide:
        defs = [
            "subject_definitions:",
            "<Video 1>: the reference video. Its picture, motion, framing, timing and content are the target video's content.",
        ]
        if ref_count == 1:
            defs.append(
                "<Picture 1> is an optional identity and material reference; "
                "use it only where that subject or environment already appears in <Video 1>."
            )
        elif ref_count > 1:
            defs.append(
                f"<Picture 1> through <Picture {ref_count}> are optional identity and material references; "
                "use each only where that subject or environment already appears in <Video 1>."
            )
        extra = " Do not add objects or characters absent from <Video 1>." if ref_count > 0 else ""
        return (
            "\n".join(defs)
            + "\n\nretention_analysis:\n"
            + "<Video 1>: fully_preserved - <Video 1> is reproduced one to one as the target video. "
            + "Every frame matches the source.\n\n"
            + enhance_line
            + extra
        )
    if ref_count == 1:
        prefix = (
            "<Picture 1> is an optional identity and material reference; "
            "use it only where that subject or environment already appears in the frames.\n\n"
        )
        extra = " Do not add objects or characters absent from the input frames."
    elif ref_count > 1:
        prefix = (
            f"<Picture 1> through <Picture {ref_count}> are optional identity and material references; "
            "use each only where that subject or environment already appears in the frames.\n\n"
        )
        extra = " Do not add objects or characters absent from the input frames."
    else:
        prefix = ""
        extra = ""
    return (
        prefix
        + enhance_line
        + extra
    )


def latent_hf_energy(arr: np.ndarray) -> float:
    """Measure per-tile latent Laplacian HF energy matching ComfyUI-Tessera's `hf` probe."""
    a = np.asarray(arr, dtype=np.float32)
    if a.ndim != 4 or a.shape[-2] < 3 or a.shape[-1] < 3:
        return 0.0
    m = a.mean(axis=0)
    lap = m[:, 1:-1, 1:-1] * 4.0 - m[:, :-2, 1:-1] - m[:, 2:, 1:-1] - m[:, 1:-1, :-2] - m[:, 1:-1, 2:]
    return float(np.mean(lap * lap))


def safe_corr(a: np.ndarray, b: np.ndarray, max_samples: int = 262_144) -> float:
    """Compute bounded Pearson correlation on flattened arrays without GPU memory."""
    af = np.asarray(a, dtype=np.float32).ravel()
    bf = np.asarray(b, dtype=np.float32).ravel()
    n = min(af.size, bf.size)
    if n < 2:
        return 0.0
    if n > max_samples:
        step = max(1, n // max_samples)
        af = af[:n:step]
        bf = bf[:n:step]
    else:
        af = af[:n]
        bf = bf[:n]
    ac = af - float(af.mean())
    bc = bf - float(bf.mean())
    denom = float(np.linalg.norm(ac) * np.linalg.norm(bc))
    if denom < 1e-12:
        return 0.0
    return float(np.dot(ac, bc) / denom)


def measure_overlap_diffs(entries: list[tuple[dict[str, Any], np.ndarray]]) -> list[dict[str, Any]]:
    """Measure pre-blend L1 divergence across every overlapping pair of owned tile slices."""
    results: list[dict[str, Any]] = []
    rects: list[tuple[dict[str, Any], tuple[int, int, int, int], np.ndarray]] = []
    for tile, owned in entries:
        ax0 = int(tile["x"] + tile["mx0"])
        ay0 = int(tile["y"] + tile["my0"])
        ax1 = int(tile["x"] + tile["mx1"])
        ay1 = int(tile["y"] + tile["my1"])
        rects.append((tile, (ax0, ay0, ax1, ay1), np.asarray(owned, dtype=np.float32)))
    for i in range(len(rects)):
        ti, (ax0, ay0, ax1, ay1), ai = rects[i]
        for j in range(i + 1, len(rects)):
            tj, (bx0, by0, bx1, by1), bj = rects[j]
            ox0, oy0 = max(ax0, bx0), max(ay0, by0)
            ox1, oy1 = min(ax1, bx1), min(ay1, by1)
            if ox0 >= ox1 or oy0 >= oy1:
                continue
            sa = ai[:, :, oy0 - ay0:oy1 - ay0, ox0 - ax0:ox1 - ax0]
            sb = bj[:, :, oy0 - by0:oy1 - by0, ox0 - bx0:ox1 - bx0]
            diff = np.abs(sa - sb)
            results.append({
                "tile_a": int(ti["index"]),
                "tile_b": int(tj["index"]),
                "rect_cells": [ox0, oy0, ox1, oy1],
                "cells": int((ox1 - ox0) * (oy1 - oy0)),
                "l1_mean": round(float(diff.mean()), 5),
                "l1_max": round(float(diff.max()), 5),
            })
    return results


def _decode_latent_file(
    *,
    tla: Path,
    models: Path,
    paths: dict[str, Any],
    device: int,
    latent_path: Path,
    output_mp4: Path,
    width_px: int,
    height_px: int,
    frames: int,
    win_args: list[str],
    silence_wav: Path,
    prompt_file: Path,
    seed: int,
    extra_video_args: list[str] | None,
    dec_env: dict[str, str],
) -> None:
    """Decode one latent file via direct `tela decode` (PR #500+) or render fallback."""
    if binary_supports_decode(tla):
        cmd = build_tela_decode_cmd(
            tla=tla, models=models, paths=paths, device=device,
            latent_path=latent_path, output_path=output_mp4,
            extra_video_args=extra_video_args,
        )
    else:
        cmd = build_tela_tile_cmd(
            tla=tla, models=models, paths=paths, device=device,
            loras=(), canvas_path=latent_path, width_px=width_px, height_px=height_px,
            frames=frames, window_args=win_args, sampler="euler", knots=DECODE_SIGMAS,
            shift="6/6", spark_on=False, audio_path=silence_wav, ref_args=[], seed=seed,
            prompt_file=prompt_file, output_path=output_mp4, decode_off=False,
            include_metadata=not is_tessera_binary(tla),
            extra_video_args=extra_video_args,
        )
    command(*cmd, env=dec_env)


def _tile_pixel_weight(tile: dict[str, Any], seam_px: int, full_w: int, full_h: int) -> np.ndarray:
    """Compute raised-cosine FP32 pixel blend weights matching owned tile rect & holes."""
    ax0 = int(tile["x"] + tile["mx0"]) * CELL
    ay0 = int(tile["y"] + tile["my0"]) * CELL
    w = int(tile["mx1"] - tile["mx0"]) * CELL
    h = int(tile["my1"] - tile["my0"]) * CELL
    if seam_px <= 0:
        wmat = np.ones((h, w), dtype=np.float32)
    else:
        def _cos_ramp(n: int, lo_open: bool, hi_open: bool) -> np.ndarray:
            v = np.ones(n, dtype=np.float32)
            m = min(seam_px, n)
            t = np.arange(1, m + 1, dtype=np.float32) / np.float32(seam_px + 1)
            r = 0.5 - 0.5 * np.cos(np.float32(np.pi) * t)
            if not lo_open:
                v[:m] = np.minimum(v[:m], r)
            if not hi_open:
                v[n - m:] = np.minimum(v[n - m:], r[::-1])
            return v

        wx = _cos_ramp(w, ax0 <= 0, ax0 + w >= full_w)
        wy = _cos_ramp(h, ay0 <= 0, ay0 + h >= full_h)
        wmat = np.minimum(wy[:, None], wx[None, :]).astype(np.float32)

    if tile.get("hole"):
        hx0, hy0, hx1, hy1 = (int(v) * CELL for v in tile["hole"])
        hx0 -= int(tile["mx0"]) * CELL
        hx1 -= int(tile["mx0"]) * CELL
        hy0 -= int(tile["my0"]) * CELL
        hy1 -= int(tile["my0"]) * CELL
        ix = np.arange(w, dtype=np.float32)
        iy = np.arange(h, dtype=np.float32)
        dx = np.maximum(np.maximum(hx0 - ix, ix - (hx1 - 1)), 0.0)
        dy = np.maximum(np.maximum(hy0 - iy, iy - (hy1 - 1)), 0.0)
        dist = np.maximum(dy[:, None], dx[None, :])
        d_norm = np.clip(dist / np.float32(max(1, seam_px + 1)), 0.0, 1.0)
        wmat = np.minimum(wmat, 0.5 - 0.5 * np.cos(np.float32(np.pi) * d_norm))
    return np.ascontiguousarray(wmat, dtype=np.float32)


def composite_tile_videos_fp32(
    *,
    ffmpeg: Path,
    tile_videos: list[tuple[dict[str, Any], Path]],
    fallback_video: Path | None,
    output_mp4: Path,
    target_w: int,
    target_h: int,
    total_frames: int,
    seam_overlap_px: int,
    lossless_intermediate: bool = True,
) -> Path:
    """Blend per-tile MP4s across overlap seams in FP32 RGB pixel space (raised-cosine weights)."""
    inter_codec = (
        ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "0", "-pix_fmt", "yuv444p"]
        if lossless_intermediate
        else ["-c:v", "libx264", "-preset", "fast", "-crf", "15", "-pix_fmt", "yuv420p", *BT709_ARGS]
    )
    writer_cmd = [
        str(ffmpeg), "-nostdin", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{target_w}x{target_h}", "-r", str(FPS), "-i", "pipe:0", "-an",
        *inter_codec, "-movflags", "+faststart", str(output_mp4),
    ]
    weights = [_tile_pixel_weight(t, seam_overlap_px, target_w, target_h) for t, _ in tile_videos]
    wsum = np.zeros((target_h, target_w), dtype=np.float32)
    rects: list[tuple[int, int, int, int]] = []
    for (tile, _), wt in zip(tile_videos, weights):
        ax0 = int(tile["x"] + tile["mx0"]) * CELL
        ay0 = int(tile["y"] + tile["my0"]) * CELL
        ah, aw = wt.shape
        wsum[ay0:ay0 + ah, ax0:ax0 + aw] += wt
        rects.append((ax0, ay0, aw, ah))
    lit = wsum > 1e-6
    inv_wsum = np.where(lit, 1.0 / np.where(lit, wsum, 1.0), 0.0).astype(np.float32)

    with ExitStack() as stack:
        readers = [
            stack.enter_context(subprocess.Popen(
                [str(ffmpeg), "-nostdin", "-v", "error", "-i", str(mp4), "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"],
                stdout=subprocess.PIPE,
            ))
            for _, mp4 in tile_videos
        ]
        fb_reader = (
            stack.enter_context(subprocess.Popen(
                [str(ffmpeg), "-nostdin", "-v", "error", "-i", str(fallback_video), "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"],
                stdout=subprocess.PIPE,
            ))
            if fallback_video is not None and not np.all(lit)
            else None
        )
        writer = stack.enter_context(subprocess.Popen(writer_cmd, stdin=subprocess.PIPE))
        assert writer.stdin is not None
        acc = np.zeros((target_h, target_w, 3), dtype=np.float32)
        fb_bytes = target_h * target_w * 3
        for fi in range(total_frames):
            acc.fill(0.0)
            for (tile, _), rdr, wt, (ax0, ay0, aw, ah) in zip(tile_videos, readers, weights, rects):
                tw, th = int(tile["w"]) * CELL, int(tile["h"]) * CELL
                need = tw * th * 3
                buf = rdr.stdout.read(need) if rdr.stdout else b""
                if len(buf) != need:
                    raise RuntimeError(f"Pixel-composite reader for tile {tile['index']} ended early at frame {fi}")
                frm = np.frombuffer(buf, dtype=np.uint8).reshape((th, tw, 3))
                mx0, my0 = int(tile["mx0"]) * CELL, int(tile["my0"]) * CELL
                sub = frm[my0:my0 + ah, mx0:mx0 + aw].astype(np.float32)
                acc[ay0:ay0 + ah, ax0:ax0 + aw] += sub * wt[:, :, None]
            out_f = acc * inv_wsum[:, :, None]
            if fb_reader is not None:
                fbuf = fb_reader.stdout.read(fb_bytes) if fb_reader.stdout else b""
                if len(fbuf) != fb_bytes:
                    raise RuntimeError(f"Fallback pixel-composite reader ended early at frame {fi}")
                fb_arr = np.frombuffer(fbuf, dtype=np.uint8).reshape((target_h, target_w, 3)).astype(np.float32)
                out_f = np.where(lit[:, :, None], out_f, fb_arr)
            writer.stdin.write(memoryview(np.ascontiguousarray(np.clip(np.rint(out_f), 0, 255).astype(np.uint8))).cast("B"))
        writer.stdin.close()
        all_procs = (*readers, *((fb_reader,) if fb_reader is not None else ()), writer)
        for proc in all_procs:
            rc = proc.wait()
            if rc:
                raise RuntimeError(f"FFmpeg pixel-composite pipe failed (rc={rc})")
    return output_mp4


def _decode_pixel_composite(
    *,
    plate: np.ndarray,
    full_tile_entries: list[tuple[dict[str, Any], np.ndarray]],
    tla: Path,
    ffmpeg: Path,
    args: argparse.Namespace,
    paths: dict[str, Any],
    work: Path,
    silence_wav: Path,
    prompt_file: Path,
    target_w: int,
    target_h: int,
    total_frames: int,
    seam_overlap_px: int,
    lossless_intermediate: bool,
    env: dict[str, str],
    use_decode_only: bool = False,
) -> Path:
    """Decode each full tile latent separately and raised-cosine blend overlaps in FP32 RGB."""
    win_args = resolve_window_args(
        total_frames, args.window_frames, args.window_overlap, "average", "euler",
    )
    dec_env = dict(env)
    for k in ("TELA_SKIP_DECODE", "TELA_SAVE_LATENT", "TELA_TESSERA_GUIDE", "TELA_FULL_QWEN"):
        dec_env.pop(k, None)
    if use_decode_only:
        dec_env["TELA_DECODE_ONLY"] = "1"
    else:
        dec_env.pop("TELA_DECODE_ONLY", None)
    lossless_args = ["--crf", "0", "--pix-fmt", "yuv444p"]
    tile_videos: list[tuple[dict[str, Any], Path]] = []
    for tile, full_lat in full_tile_entries:
        tw_px, th_px = int(tile["w"]) * CELL, int(tile["h"]) * CELL
        tsf = work / f"pixdec_t{tile['index']}.safetensors"
        tmp4 = work / f"pixdec_t{tile['index']}.mp4"
        save_latent_video(tsf, full_lat)
        _decode_latent_file(
            tla=tla, models=args.models, paths=paths, device=args.device,
            latent_path=tsf, output_mp4=tmp4,
            width_px=tw_px, height_px=th_px, frames=total_frames,
            win_args=win_args, silence_wav=silence_wav, prompt_file=prompt_file,
            seed=args.seed, extra_video_args=lossless_args, dec_env=dec_env,
        )
        tile_videos.append((tile, tmp4))

    fb_mp4: Path | None = None
    covered = np.zeros((plate.shape[-2], plate.shape[-1]), dtype=bool)
    for tile, _ in full_tile_entries:
        ax0, ay0 = int(tile["x"] + tile["mx0"]), int(tile["y"] + tile["my0"])
        ax1, ay1 = int(tile["x"] + tile["mx1"]), int(tile["y"] + tile["my1"])
        covered[ay0:ay1, ax0:ax1] = True
    if not np.all(covered):
        fb_sf = work / "pixdec_plate.safetensors"
        fb_mp4 = work / "pixdec_plate.mp4"
        save_latent_video(fb_sf, plate)
        _decode_latent_file(
            tla=tla, models=args.models, paths=paths, device=args.device,
            latent_path=fb_sf, output_mp4=fb_mp4,
            width_px=target_w, height_px=target_h, frames=total_frames,
            win_args=win_args, silence_wav=silence_wav, prompt_file=prompt_file,
            seed=args.seed, extra_video_args=lossless_args, dec_env=dec_env,
        )

    return composite_tile_videos_fp32(
        ffmpeg=ffmpeg,
        tile_videos=tile_videos,
        fallback_video=fb_mp4,
        output_mp4=work / "decoded_pixel_composite.mp4",
        target_w=target_w,
        target_h=target_h,
        total_frames=total_frames,
        seam_overlap_px=seam_overlap_px,
        lossless_intermediate=lossless_intermediate,
    )


def _decode_merged_latent(
    *,
    decode_mode: str,
    merged: np.ndarray,
    tla: Path,
    ffmpeg: Path,
    args: argparse.Namespace,
    paths: dict[str, Any],
    work: Path,
    silence_wav: Path,
    prompt_file: Path,
    target_w: int,
    target_h: int,
    total_frames: int,
    lossless_intermediate: bool,
    env: dict[str, str],
    use_decode_only: bool = False,
) -> Path:
    """Decode assembled `[24, T, H, W]` latent using single pass or 2-strip cosine blend."""
    out_mp4 = work / "decoded.mp4"
    win_args = resolve_window_args(
        total_frames, args.window_frames, args.window_overlap, "average", "euler",
    )
    dec_env = dict(env)
    for k in ("TELA_SKIP_DECODE", "TELA_SAVE_LATENT", "TELA_TESSERA_GUIDE", "TELA_FULL_QWEN"):
        dec_env.pop(k, None)
    if use_decode_only:
        dec_env["TELA_DECODE_ONLY"] = "1"
    else:
        dec_env.pop("TELA_DECODE_ONLY", None)
    if decode_mode == "single":
        merged_sf = work / "merged_decode.safetensors"
        save_latent_video(merged_sf, merged)
        extra_args = ["--crf", "0", "--pix-fmt", "yuv444p"] if lossless_intermediate else None
        _decode_latent_file(
            tla=tla, models=args.models, paths=paths, device=args.device,
            latent_path=merged_sf, output_mp4=out_mp4,
            width_px=target_w, height_px=target_h, frames=total_frames,
            win_args=win_args, silence_wav=silence_wav, prompt_file=prompt_file,
            seed=args.seed, extra_video_args=extra_args, dec_env=dec_env,
        )
        return out_mp4

    horizontal = merged.shape[-1] >= merged.shape[-2]
    extent = merged.shape[-1 if horizontal else -2]
    spans = spatial_spans(extent)
    overlap_px = (spans[0][1] - spans[1][0]) * CELL
    blend = cosine_overlap(overlap_px).reshape((-1, 1, 1) if not horizontal else (1, -1, 1))
    strip_mp4s: list[Path] = []
    strip_shapes: list[tuple[int, int, int]] = []
    for idx, (s0, s1) in enumerate(spans):
        sub = merged[..., s0:s1] if horizontal else merged[..., s0:s1, :]
        sw_px = sub.shape[-1] * CELL
        sh_px = sub.shape[-2] * CELL
        strip_sf = work / f"decode_strip_{idx}.safetensors"
        strip_mp4 = work / f"decode_strip_{idx}.mp4"
        save_latent_video(strip_sf, sub)
        _decode_latent_file(
            tla=tla, models=args.models, paths=paths, device=args.device,
            latent_path=strip_sf, output_mp4=strip_mp4,
            width_px=sw_px, height_px=sh_px, frames=total_frames,
            win_args=win_args, silence_wav=silence_wav, prompt_file=prompt_file,
            seed=args.seed, extra_video_args=["--crf", "0", "--pix-fmt", "yuv444p"], dec_env=dec_env,
        )
        strip_mp4s.append(strip_mp4)
        strip_shapes.append((sh_px, sw_px, 3))

    inter_codec = (
        ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "0", "-pix_fmt", "yuv444p"]
        if lossless_intermediate
        else ["-c:v", "libx264", "-preset", "fast", "-crf", "15", "-pix_fmt", "yuv420p", *BT709_ARGS]
    )
    writer_cmd = [
        str(ffmpeg), "-nostdin", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{target_w}x{target_h}", "-r", str(FPS), "-i", "pipe:0", "-an",
        *inter_codec, "-movflags", "+faststart", str(out_mp4),
    ]
    with ExitStack() as stack:
        readers = [
            stack.enter_context(subprocess.Popen(
                [str(ffmpeg), "-nostdin", "-v", "error", "-i", str(mp4), "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"],
                stdout=subprocess.PIPE,
            ))
            for mp4 in strip_mp4s
        ]
        writer = stack.enter_context(subprocess.Popen(writer_cmd, stdin=subprocess.PIPE))
        assert writer.stdin is not None
        frame_sizes = [sh * sw * ch for (sh, sw, ch) in strip_shapes]
        for _ in range(total_frames):
            buf0 = readers[0].stdout.read(frame_sizes[0]) if readers[0].stdout else b""
            buf1 = readers[1].stdout.read(frame_sizes[1]) if readers[1].stdout else b""
            if len(buf0) != frame_sizes[0] or len(buf1) != frame_sizes[1]:
                raise RuntimeError("Tiled strip decoder terminated early")
            a = np.frombuffer(buf0, dtype=np.uint8).reshape(strip_shapes[0])
            b = np.frombuffer(buf1, dtype=np.uint8).reshape(strip_shapes[1])
            if horizontal:
                seam = np.rint(a[:, -overlap_px:] * (1.0 - blend) + b[:, :overlap_px] * blend).astype(np.uint8)
                joined = np.concatenate((a[:, :-overlap_px], seam, b[:, overlap_px:]), axis=1)
            else:
                seam = np.rint(a[-overlap_px:, :] * (1.0 - blend) + b[:overlap_px, :] * blend).astype(np.uint8)
                joined = np.concatenate((a[:-overlap_px, :], seam, b[overlap_px:, :]), axis=0)
            writer.stdin.write(memoryview(np.ascontiguousarray(joined)).cast("B"))
        writer.stdin.close()
        for proc in (*readers, writer):
            rc = proc.wait()
            if rc:
                raise RuntimeError(f"FFmpeg tiled decode pipe failed (rc={rc})")
    return out_mp4


def _build_env(work: Path) -> dict[str, str]:
    return dict(
        os.environ,
        TELA_CACHE=os.environ.get("TELA_CACHE") or str(work),
        TELA_OVERWRITE="0",
        COMFYUI_MODELS="off",
        TELA_VRAM_BUDGET=os.environ.get("TELA_VRAM_BUDGET") or "18gb",
        TELA_GPU_LIMIT=os.environ.get("TELA_GPU_LIMIT") or "80",
        TEMP=str(work),
        TMP=str(work),
        TMPDIR=str(work),
    )


def _select_active_tiles(
    plan: dict[str, Any], plate: np.ndarray | None, flat_skip: float,
) -> tuple[list[dict[str, Any]], list[int]]:
    if flat_skip <= 0.0 or plate is None:
        return list(plan["tiles"]), []
    active: list[dict[str, Any]] = []
    skipped: list[int] = []
    for tile in plan["tiles"]:
        if tile.get("hero_tile"):
            active.append(tile)
            continue
        gx0 = int(tile["x"] + tile["mx0"])
        gy0 = int(tile["y"] + tile["my0"])
        gx1 = int(tile["x"] + tile["mx1"])
        gy1 = int(tile["y"] + tile["my1"])
        if float(np.std(plate[:, :, gy0:gy1, gx0:gx1])) < flat_skip:
            skipped.append(int(tile["index"]))
        else:
            active.append(tile)
    return active, skipped


def _build_pass_env(
    base_env: dict[str, str],
    *,
    skip_decode_env: bool,
    save_latent: Path | None,
    guide_path: Path | None,
    full_qwen: bool,
) -> dict[str, str]:
    out = dict(base_env)
    for k in ("TELA_SKIP_DECODE", "TELA_SAVE_LATENT", "TELA_TESSERA_GUIDE", "TELA_FULL_QWEN", "TELA_DECODE_ONLY"):
        out.pop(k, None)
    if skip_decode_env:
        out["TELA_SKIP_DECODE"] = "1"
    if save_latent is not None:
        out["TELA_SAVE_LATENT"] = str(save_latent)
    if guide_path is not None:
        out["TELA_TESSERA_GUIDE"] = str(guide_path)
    if full_qwen:
        out["TELA_FULL_QWEN"] = "1"
    return out


def _run_tile_pass(
    *,
    tile: dict[str, Any],
    tile_pos: int,
    tile_total: int,
    tla: Path,
    models: Path,
    paths: dict[str, Any],
    cfg: dict[str, Any],
    device: int,
    plate_sub: np.ndarray,
    guide_head_sub: np.ndarray | None,
    guide_tail_sub: np.ndarray | None,
    global_noise_sub: np.ndarray | None,
    seed: int,
    frames: int,
    window_frames: int,
    window_overlap: int,
    window_blend: str,
    audio_path: Path,
    ref_args: list[str],
    prompt_file: Path,
    work: Path,
    tag: str,
    env: dict[str, str],
    skip_decode_env: bool,
    full_qwen: bool,
    dry_run: bool,
    planned_cmds: list[list[str]],
    planned_envs: list[dict[str, str]],
    warnings: list[str],
) -> np.ndarray | None:
    """Execute (or record for dry-run) head (+ optional tail) sampling on a single tile slice."""
    is_hero = bool(tile.get("hero_tile"))
    knots = cfg["hero_knots"] if (is_hero and cfg.get("hero_knots")) else cfg["knots"]
    sampler = cfg["hero_sampler"] if (is_hero and cfg.get("hero_sampler")) else cfg["sampler"]
    if is_hero and paths.get("hero_loras") is not None:
        loras = paths["hero_loras"]
    else:
        loras = paths["loras"]

    head_knots, tail_knots = split_knots_head_tail(
        knots, 0.0 if is_hero else float(cfg.get("fine_below_sigma", 0.0)),
    )
    head_sampler = sampler if (is_hero or tail_knots is None) else cfg["head_sampler"]
    head_loras = loras if (is_hero or tail_knots is None) else paths["head_loras"]

    tw_px, th_px = int(tile["w"]) * CELL, int(tile["h"]) * CELL
    canvas_in, _ = compute_tile_canvas(plate_sub, global_noise_sub, seed, head_knots[0], warnings=warnings)
    head_canvas = work / f"tile_{tag}_head_canvas.safetensors"
    head_out = work / f"tile_{tag}_head_out.safetensors"
    head_cli_out = (work / f"tile_{tag}_head_skip.mp4") if skip_decode_env else head_out
    head_guide = (work / f"tile_{tag}_head_guide.safetensors") if guide_head_sub is not None else None
    head_win = resolve_window_args(frames, window_frames, window_overlap, window_blend, head_sampler)
    head_cmd = build_tela_tile_cmd(
        tla=tla, models=models, paths=paths, device=device, loras=head_loras,
        canvas_path=head_canvas, width_px=tw_px, height_px=th_px, frames=frames,
        window_args=head_win, sampler=head_sampler, knots=head_knots, shift=cfg["shift"],
        spark_on=cfg["spark"], audio_path=audio_path, ref_args=ref_args, seed=seed,
        prompt_file=prompt_file, output_path=head_cli_out, decode_off=not skip_decode_env,
        include_metadata=not skip_decode_env,
    )
    head_env = _build_pass_env(
        env,
        skip_decode_env=skip_decode_env,
        save_latent=head_out if skip_decode_env else None,
        guide_path=head_guide,
        full_qwen=full_qwen,
    )
    head_env_meta = {k: head_env[k] for k in sorted(head_env) if k.startswith("TELA_") and k not in ("TELA_CACHE", "TELA_OVERWRITE")}

    msg = f"[tessera] tile {tile_pos}/{tile_total} idx={tile['index']} rect={int(tile['x']) * CELL},{int(tile['y']) * CELL},{tw_px}x{th_px}"
    if is_hero:
        msg += " [hero]"
    print(msg, flush=True)
    planned_cmds.append(head_cmd)
    planned_envs.append(head_env_meta)

    x_head: np.ndarray | None = None
    if not dry_run:
        save_latent_video(head_canvas, canvas_in)
        if guide_head_sub is not None and head_guide is not None:
            save_guide_latent(head_guide, guide_head_sub)
        command(*head_cmd, env=head_env)
        x_head = load_latent_video(head_out)
        c_gn = safe_corr(x_head, global_noise_sub) if global_noise_sub is not None else float("nan")
        print(
            f"[tessera:probe] tile={tag} phase=head sigma={head_knots[0]:g}->{head_knots[-1]:g} "
            f"mean={float(x_head.mean()):+.4f} std={float(x_head.std()):.4f} "
            f"hf={latent_hf_energy(x_head):.4f} corr_plate={safe_corr(x_head, plate_sub):+.4f} "
            f"corr_gnoise={c_gn:+.4f}",
            flush=True,
        )

    if tail_knots is None:
        return x_head

    tail_seed = seed + 1 if seed >= 0 else seed
    tail_canvas = work / f"tile_{tag}_tail_canvas.safetensors"
    tail_out = work / f"tile_{tag}_tail_out.safetensors"
    tail_cli_out = (work / f"tile_{tag}_tail_skip.mp4") if skip_decode_env else tail_out
    if guide_tail_sub is not None:
        tail_guide: Path | None = work / f"tile_{tag}_tail_guide.safetensors"
    else:
        tail_guide = head_guide
    tail_win = resolve_window_args(frames, window_frames, window_overlap, window_blend, sampler)
    tail_cmd = build_tela_tile_cmd(
        tla=tla, models=models, paths=paths, device=device, loras=loras,
        canvas_path=tail_canvas, width_px=tw_px, height_px=th_px, frames=frames,
        window_args=tail_win, sampler=sampler, knots=tail_knots, shift=cfg["shift"],
        spark_on=cfg["spark"], audio_path=audio_path, ref_args=ref_args, seed=tail_seed,
        prompt_file=prompt_file, output_path=tail_cli_out, decode_off=not skip_decode_env,
        include_metadata=not skip_decode_env,
    )
    tail_env = _build_pass_env(
        env,
        skip_decode_env=skip_decode_env,
        save_latent=tail_out if skip_decode_env else None,
        guide_path=tail_guide,
        full_qwen=full_qwen,
    )
    tail_env_meta = {k: tail_env[k] for k in sorted(tail_env) if k.startswith("TELA_") and k not in ("TELA_CACHE", "TELA_OVERWRITE")}
    planned_cmds.append(tail_cmd)
    planned_envs.append(tail_env_meta)
    if dry_run:
        return None
    assert x_head is not None
    handoff = tail_handoff_canvas(x_head, tail_seed, tail_knots[0])
    print(
        f"[tessera:probe] tile={tag} phase=handoff sigma_k={tail_knots[0]:g} "
        f"mean={float(handoff.mean()):+.4f} std={float(handoff.std()):.4f} "
        f"min={float(handoff.min()):+.3f} max={float(handoff.max()):+.3f}",
        flush=True,
    )
    save_latent_video(tail_canvas, handoff)
    if guide_tail_sub is not None and tail_guide is not None:
        save_guide_latent(tail_guide, guide_tail_sub)
    command(*tail_cmd, env=tail_env)
    x_tail = load_latent_video(tail_out)
    print(
        f"[tessera:probe] tile={tag} phase=tail sigma={tail_knots[0]:g}->{tail_knots[-1]:g} "
        f"mean={float(x_tail.mean()):+.4f} std={float(x_tail.std()):.4f} "
        f"hf={latent_hf_energy(x_tail):.4f} corr_plate={safe_corr(x_tail, plate_sub):+.4f}",
        flush=True,
    )
    return x_tail


def refine(args: argparse.Namespace) -> dict[str, Any]:
    """Plan, dry-run, or execute Tessera 2D tiled latent refinement."""
    cfg = resolve_recipe_config(args)
    paths = resolve_recipe_paths(
        args.models,
        cfg,
        upscaler_override=getattr(args, "upscaler_checkpoint", None),
        vae_decode=str(getattr(args, "vae_decode", "auto") or "auto"),
        video_vae_override=getattr(args, "video_vae", None),
    )
    composite_mode = str(getattr(args, "composite", "latent") or "latent").strip().lower()
    if composite_mode not in ("latent", "pixel"):
        raise ValueError(f"Unsupported --composite mode: {composite_mode!r}")
    upscaler_tier = int(getattr(args, "upscaler_tier", 2) or 2)
    export_crf = int(getattr(args, "export_crf", 15))
    export_preset = str(getattr(args, "export_preset", "fast") or "fast")
    inband_guide = bool(getattr(args, "inband_guide", False))
    full_qwen = bool(getattr(args, "full_qwen", False))
    tile_ref_filter = str(getattr(args, "tile_ref_filter", "auto") or "auto").strip().lower()
    if tile_ref_filter not in ("auto", "on", "off"):
        raise ValueError(f"Unsupported --tile-ref-filter mode: {tile_ref_filter!r}")
    tile_ref_pad = int(getattr(args, "tile_ref_pad", 24))
    if tile_ref_pad < 0:
        raise ValueError(f"--tile-ref-pad must be >= 0, got {tile_ref_pad}")
    input_grain = float(getattr(args, "input_grain", 0.0) or 0.0)
    if not (0.0 <= input_grain <= 100.0):
        raise ValueError(f"--input-grain must lie in [0, 100], got {input_grain}")
    guide_soften = float(getattr(args, "guide_soften", 0.0) or 0.0)
    if not (0.0 <= guide_soften <= 1.0):
        raise ValueError(f"--guide-soften must lie in [0, 1], got {guide_soften}")
    guide_soften_sigma = float(getattr(args, "guide_soften_sigma", 2.5) or 2.5)
    if not (0.1 <= guide_soften_sigma <= 20.0):
        raise ValueError(f"--guide-soften-sigma must lie in [0.1, 20], got {guide_soften_sigma}")
    video_ref_mp = str(getattr(args, "video_ref_mp", "default") or "default").strip().lower()
    resolve_video_ref_spec(Path("g.mp4"), 1024, 672, video_ref_mp)
    guide_release = float(getattr(args, "guide_release", 0.8))
    motion_adapt = bool(getattr(args, "motion_adapt", False))
    motion_release_floor = float(getattr(args, "motion_release_floor", 0.0))
    if not (0.0 <= guide_release <= 1.0):
        raise ValueError(f"--guide-release must lie in [0, 1], got {guide_release}")
    if not (0.0 <= motion_release_floor <= 1.0):
        raise ValueError(f"--motion-release-floor must lie in [0, 1], got {motion_release_floor}")
    tla = resolve_tela_binary(args.bin, inband_guide=inband_guide)
    use_tess_env = is_tessera_binary(tla)
    if inband_guide and not use_tess_env:
        raise ValueError(f"--inband-guide requires tela_tessera.exe, resolved {tla}")
    if full_qwen and not use_tess_env:
        raise ValueError(f"--full-qwen requires tela_tessera.exe, resolved {tla}")
    ffmpeg, ffprobe = _resolve_ffmpeg_tools(args.bin)

    if args.output.suffix.lower() != ".mp4" or args.output.exists():
        raise ValueError(f"Output must be a new .mp4 file: {args.output}")
    if not args.prompt_file.is_file():
        raise FileNotFoundError(f"Missing prompt file: {args.prompt_file}")
    prompt_raw = args.prompt_file.read_text(encoding="utf-8-sig").strip()
    if not prompt_raw:
        raise ValueError("The text prompt is empty")

    required_weights: list[Path] = [
        args.input, args.prompt_file, tla, ffmpeg, ffprobe,
        paths["checkpoint"], paths["text"], paths["vae"], paths["video_decoder"], paths["audio_vae"],
        *(lp for lp, _, _ in paths["loras"]),
        *(lp for lp, _, _ in paths["head_loras"]),
        *(lp for lp, _, _ in paths.get("hero_loras", ())),
        *list(getattr(args, "ref", None) or ()),
    ]
    standalone_refvsr = bool(cfg.get("standalone_refvsr", False))
    if standalone_refvsr:
        required_weights.append(paths["upscaler"])
    elif getattr(args, "canvas", None) is not None:
        required_weights.append(args.canvas)
    else:
        if args.latent is None:
            raise ValueError("Provide --latent (or pre-upscaled --canvas)")
        required_weights.extend((args.latent, paths["upscaler"]))
    if getattr(args, "hero_mask", None) is not None:
        required_weights.append(args.hero_mask)

    missing = [p for p in dict.fromkeys(required_weights) if not p.is_file()]
    if missing:
        raise FileNotFoundError("Missing Tessera input or weight:\n" + "\n".join(map(str, missing)))

    preview = video_stream(probe(args.input, ffprobe))
    count = int(preview["nb_frames"])
    draft_w, draft_h = int(preview["width"]), int(preview["height"])
    if not 5 <= count <= MAX_FRAMES or preview.get("r_frame_rate") != f"{FPS}/1":
        raise ValueError("The draft preview must be a 24 fps MP4 (5..360 frames)")
    if min(draft_w, draft_h) < UNIT or draft_w % UNIT or draft_h % UNIT:
        raise ValueError("The draft preview dimensions must be positive multiples of 32")

    total_frames = padded_frames(count)
    time_grid = px_to_lat_count(total_frames)
    default_size = (2560, 1440) if draft_w >= draft_h else (1440, 2560)
    target_w, target_h = args.size or default_size
    if target_w < draft_w or target_h < draft_h:
        raise ValueError(f"Output dimensions {target_w}x{target_h} cannot be smaller than draft {draft_w}x{draft_h}")

    if standalone_refvsr:
        ref_args_images, ref_meta = _resolve_reference_args(args, ffprobe, (target_w, target_h))
        plan_only = bool(getattr(args, "plan_only", False))
        dry_run = bool(getattr(args, "dry_run", False))
        warnings_r: list[str] = []
        if target_w != 2 * draft_w or target_h != 2 * draft_h:
            warnings_r.append(
                "standalone TaoMate-RefVSR (#452) center-crops non-exact 2.0x targets "
                "(~5% on 1344x768->2560x1440); use tessera_lms_hq6 for exact 1:1 non-2x framing"
            )
        plan_summary_r: dict[str, Any] = {
            "recipe": cfg["recipe"],
            "standalone_refvsr": True,
            "binary": str(tla),
            "draft_size": f"{draft_w}x{draft_h}",
            "target_size": f"{target_w}x{target_h}",
            "frames": count,
            "padded_frames": total_frames,
            "time_grid": time_grid,
            "spatial_tile": "off",
            "grid": "1x1",
            "tile_size_px": f"{target_w}x{target_h}",
            "tile_count": 1,
            "active_tiles": 1,
            "vae_decode_quant": paths.get("video_decode_quant", "int8:bf16"),
            "video_decoder": str(paths["video_decoder"]),
            "upscaler": str(paths["upscaler"]),
            "refvsr_steps": int(cfg.get("refvsr_steps", 2)),
            "refvsr_denoise": float(cfg.get("refvsr_denoise", 0.5)),
            "export_crf": export_crf,
            "export_preset": export_preset,
            "input_grain": input_grain,
            "guide_soften": guide_soften,
            "guide_soften_sigma": guide_soften_sigma,
            "refs": ref_meta,
            "warnings": warnings_r,
        }
        if plan_only and not dry_run:
            if getattr(args, "save_plan", None):
                args.save_plan.parent.mkdir(parents=True, exist_ok=True)
                args.save_plan.write_text(json.dumps(plan_summary_r, indent=2), encoding="utf-8")
            print(json.dumps(plan_summary_r, indent=2))
            return plan_summary_r

        args.output.parent.mkdir(parents=True, exist_ok=True)
        started_r = time.perf_counter()
        with tempfile.TemporaryDirectory(prefix="refvsr-h3-", dir=args.output.parent) as tmp_dir:
            work_r = Path(tmp_dir)
            env_r = _build_env(work_r)
            prompt_file_r = work_r / "prompt.txt"
            prompt_file_r.write_bytes(prompt_raw.encode("utf-8"))
            audio_mode_r = str(getattr(args, "audio_mode", "auto") or "auto").strip().lower()
            silence_wav_r = work_r / ("input_audio.wav" if audio_mode_r != "silence" else "silence.wav")
            eff_audio_r, audio_fb_r = prepare_audio_wav(
                ffmpeg, ffprobe, args.input, silence_wav_r, total_frames,
                audio_mode=audio_mode_r, env=env_r, dry_run=dry_run,
            )
            plan_summary_r["audio_mode"] = eff_audio_r
            if audio_fb_r:
                plan_summary_r["audio_fallback_reason"] = audio_fb_r
            win_args_r = resolve_window_args(
                total_frames, args.window_frames, args.window_overlap, args.window_blend, cfg["sampler"],
            )
            decoded_r = work_r / "refvsr_decoded.mp4"
            refvsr_input_mp4 = args.input
            if input_grain > 0.0 or guide_soften > 0.0:
                refvsr_input_mp4 = work_r / ("input_soft_guide.mp4" if guide_soften > 0.0 else "input_luma_grain.mp4")
                g_full_cmd = build_full_grain_guide_cmd(
                    ffmpeg, args.input, refvsr_input_mp4, total_frames, input_grain, args.seed,
                    soften_blend=guide_soften, soften_sigma=guide_soften_sigma,
                )
                if not dry_run:
                    command(*g_full_cmd, env=env_r)
            refvsr_cmd = build_tela_refvsr_standalone_cmd(
                tla=tla,
                models=args.models,
                paths=paths,
                device=args.device,
                loras=paths["loras"],
                input_mp4=refvsr_input_mp4,
                target_w=target_w,
                target_h=target_h,
                refvsr_steps=int(cfg.get("refvsr_steps", 2)),
                refvsr_denoise=float(cfg.get("refvsr_denoise", 0.5)),
                frames=total_frames,
                window_args=win_args_r,
                sampler=cfg["sampler"],
                shift=cfg["shift"],
                spark_on=cfg["spark"],
                audio_path=silence_wav_r,
                ref_args=ref_args_images,
                seed=args.seed,
                prompt_file=prompt_file_r,
                output_path=decoded_r,
            )
            plan_summary_r["planned_commands"] = [[str(x) for x in refvsr_cmd]]
            if dry_run:
                if getattr(args, "save_plan", None):
                    args.save_plan.parent.mkdir(parents=True, exist_ok=True)
                    args.save_plan.write_text(json.dumps(plan_summary_r, indent=2), encoding="utf-8")
                print(json.dumps(plan_summary_r, indent=2))
                return plan_summary_r
            lora_desc_r = ", ".join(f"{p.name}:{s:g}:{m}" for p, s, m in paths["loras"]) or "none"
            ref_desc_r = f"count={len(ref_meta)}, default={getattr(args, 'ref_image_size', DEFAULT_REF_IMAGE_SIZE)}, video_ref_crop=off"
            soft_tag_r = f"{guide_soften:g}(sigma={guide_soften_sigma:g})" if guide_soften > 0.0 else "0"
            print(format_preflight_summary(
                stage=f"TaoMate-RefVSR #452 ({cfg['recipe']})",
                size=f"{draft_w}x{draft_h} -> {target_w}x{target_h} (1x1 seamless)",
                frames=count,
                seed=args.seed,
                lora_summary=lora_desc_r,
                motion_repair=0.0,
                spark=spark_mode(cfg["spark"]),
                ref_sizes=ref_desc_r,
                stage2_summary=f"standalone=true, steps={cfg.get('refvsr_steps', 2)}, denoise={cfg.get('refvsr_denoise', 0.5):g}, vae_dec={paths.get('video_decode_quant')}, input_grain={input_grain:g}, guide_soften={soft_tag_r}",
                warnings=warnings_r,
            ), flush=True)
            command(*refvsr_cmd, env=env_r)
            ready_r = work_r / "ready.mp4"
            export_kw_r: dict[str, Any] = {}
            if export_crf != 15 or export_preset != "fast":
                export_kw_r = {"export_crf": export_crf, "export_preset": export_preset}
            export_video(ffmpeg, ffprobe, decoded_r, args.input, ready_r, count, target_w, target_h, **export_kw_r)
            publish_video(ready_r, args.output)
        plan_summary_r["elapsed_s"] = round(time.perf_counter() - started_r, 3)
        plan_summary_r["output"] = str(args.output)
        if getattr(args, "save_plan", None):
            args.save_plan.parent.mkdir(parents=True, exist_ok=True)
            args.save_plan.write_text(json.dumps(plan_summary_r, indent=2), encoding="utf-8")
        LOG.info("Published TaoMate-RefVSR #452 to %s in %.1fs", args.output, plan_summary_r["elapsed_s"])
        return plan_summary_r

    plate: np.ndarray | None = None
    draft_latent: np.ndarray | None = None
    if getattr(args, "canvas", None) is not None:
        plate = load_latent_video(args.canvas)
        exp_plate = (24, time_grid, target_h // CELL, target_w // CELL)
        if tuple(plate.shape) != exp_plate:
            raise RuntimeError(f"Expected --canvas shape {exp_plate}, got {tuple(plate.shape)}")
    else:
        assert args.latent is not None
        draft_latent = load_latent_video(args.latent)
        exp_draft = (24, time_grid, draft_h // CELL, draft_w // CELL)
        if tuple(draft_latent.shape) != exp_draft:
            raise RuntimeError(f"Expected --latent shape {exp_draft}, got {tuple(draft_latent.shape)}")

    oracle_src = plate if plate is not None else draft_latent
    assert oracle_src is not None
    motions, motion_spans, global_fast = motion_oracle(oracle_src)
    cut_walls, cut_med, cut_thr = cut_oracle(oracle_src)

    warnings: list[str] = []
    if global_fast is not None:
        warnings.append(f"motion_oracle: uniformly fast clip (median={global_fast:.2f} cells/lat)")
    if motion_spans:
        warnings.append(f"motion_oracle: fast spans at latents {motion_spans}")
    if cut_walls:
        wpx = [lat_to_px_frame(w) for w in cut_walls]
        warnings.append(f"cut_oracle: detected scene cut(s) at latent {cut_walls} (~px {wpx})")

    hero_rect: tuple[int, int, int, int] | None = None
    if getattr(args, "hero_rect", ""):
        hero_rect = hero_floor(parse_hero_rect(args.hero_rect, target_w, target_h), args.hero_min, target_w, target_h)
    elif getattr(args, "hero_mask", None) is not None:
        mask_arr = load_mask_gray(args.hero_mask, ffprobe, ffmpeg)
        raw_hb = hero_bbox_from_mask(
            mask_arr, target_w, target_h, pad_px=args.hero_pad, fit=args.hero_fit, warnings=warnings,
        )
        if raw_hb is not None:
            hero_rect = hero_floor(raw_hb, args.hero_min, target_w, target_h)
        else:
            warnings.append("hero_mask produced no foreground pixels (>0.5); hero tile skipped")

    plan = resolve_and_build_plan(
        target_w=target_w,
        target_h=target_h,
        draft_w=draft_w,
        draft_h=draft_h,
        spatial_tile=args.spatial_tile,
        tile_w_px=args.tile_width,
        tile_h_px=args.tile_height,
        context_border_px=args.context_border,
        seam_overlap_px=args.seam_overlap,
        order=args.order,
        placement=args.placement,
        anchor_x_px=args.anchor_x,
        anchor_y_px=args.anchor_y,
        hero_rect_px=hero_rect,
    )
    warnings.extend(plan.get("warnings", []))

    temporal_chunks = [{"start_lat": 0, "end_lat": time_grid, "px_frames": total_frames, "overlap_prev": 0, "phase_ok": True}]
    if args.temporal_mode == "chunked":
        temporal_chunks = plan_temporal_chunks(time_grid, chunk_frames=args.window_frames, motions=motions, warnings=warnings)
        if len(temporal_chunks) > 1:
            warnings.append("temporal_mode=chunked resets H3 head timing at interior chunk boundaries (no temporal mask with --canvas)")
        planned_temporal_chunks = temporal_chunks
    else:
        planned_temporal_chunks = plan_temporal_chunks(time_grid, chunk_frames=args.window_frames, motions=motions, warnings=None)

    ref_args_images, ref_meta = _resolve_reference_args(args, ffprobe, (target_w, target_h))
    active_tiles, skipped_flat = _select_active_tiles(plan, plate, args.flat_skip)
    plan_only = bool(getattr(args, "plan_only", False))
    dry_run = bool(getattr(args, "dry_run", False))
    has_vlm_rt = _has_vlm_grounding_runtime(args.models)
    tile_ref_filter_active = resolve_tile_ref_filter_active(
        tile_ref_filter, has_runtime=has_vlm_rt, ref_count=len(ref_meta), tile_count=len(active_tiles),
    )
    if plan_only and tile_ref_filter == "on" and not has_vlm_rt:
        _resolve_vlm_grounding_runtime()
    plan_summary = {
        "recipe": cfg["recipe"],
        "binary": str(tla),
        "draft_size": f"{draft_w}x{draft_h}",
        "target_size": f"{target_w}x{target_h}",
        "frames": count,
        "padded_frames": total_frames,
        "time_grid": time_grid,
        "spatial_tile": args.spatial_tile,
        "grid": f"{plan['cols']}x{plan['rows']}",
        "tile_size_px": f"{plan['tile_w_px']}x{plan['tile_h_px']}",
        "tile_count": len(plan["tiles"]),
        "active_tiles": len(active_tiles),
        "swallowed_tiles": plan.get("swallowed_tiles", []),
        "skipped_flat_tiles": skipped_flat,
        "hero_rect_px": hero_rect,
        "seam_stats": plan.get("seam_stats", {}),
        "video_ref_crop": cfg["video_ref_crop"],
        "video_ref_mp": video_ref_mp,
        "tile_ref_filter": tile_ref_filter,
        "tile_ref_filter_planned": tile_ref_filter_active,
        "tile_ref_filter_active": False,
        "temporal_mode": args.temporal_mode,
        "temporal_chunks": temporal_chunks,
        "planned_temporal_chunks": planned_temporal_chunks,
        "decode_mode": args.decode_mode,
        "refs": ref_meta,
        "oracles": {
            "oracle_source": "upscaled_canvas" if plate is not None else "draft_latent",
            "motion_median": round(float(np.median(motions)), 4) if motions else 0.0,
            "motion_spans": motion_spans,
            "cut_median": round(cut_med, 4),
            "cut_threshold": round(cut_thr, 4),
            "cut_walls": cut_walls,
        },
        "warnings": warnings,
        "tiles": plan["tiles"],
    }

    if plan_only and not dry_run:
        if getattr(args, "save_plan", None):
            args.save_plan.parent.mkdir(parents=True, exist_ok=True)
            args.save_plan.write_text(json.dumps(plan_summary, indent=2), encoding="utf-8")
        print(json.dumps(plan_summary, indent=2))
        return plan_summary

    args.output.parent.mkdir(parents=True, exist_ok=True)
    planned_cmds: list[list[str]] = []
    planned_envs: list[dict[str, str]] = []
    started = time.perf_counter()

    with tempfile.TemporaryDirectory(prefix="tessera-h3-", dir=args.output.parent) as tmp_dir:
        work = Path(tmp_dir)
        env = _build_env(work)

        if not dry_run and plate is None:
            assert draft_latent is not None
            LOG.info("Upscaling draft latent to %dx%d", target_w, target_h)
            plate = _upscale_latent(
                draft_latent, target_w, target_h, paths["upscaler"], args.device, tier=upscaler_tier,
            )
            del draft_latent
            active_tiles, skipped_flat = _select_active_tiles(plan, plate, args.flat_skip)
            plan_summary["active_tiles"] = len(active_tiles)
            plan_summary["skipped_flat_tiles"] = skipped_flat
            tile_ref_filter_active = resolve_tile_ref_filter_active(
                tile_ref_filter, has_runtime=has_vlm_rt, ref_count=len(ref_meta), tile_count=len(active_tiles),
            )
            plan_summary["tile_ref_filter_planned"] = tile_ref_filter_active

        use_video_guide = cfg["video_ref_crop"] != "off"
        prompt_mode = resolve_prompt_mode(
            getattr(args, "prompt_mode", "auto"),
            cfg["recipe"],
            no_enhance_prompt=bool(getattr(args, "no_enhance_prompt", False)),
        )
        enhance_style = str(getattr(args, "enhance_style", "author_photo") or "author_photo").strip().lower()
        if enhance_style not in ENHANCE_STYLE_PHRASES:
            raise ValueError(f"Unsupported --enhance-style: {enhance_style!r} (choices: {', '.join(ENHANCE_STYLE_PHRASES)})")
        audio_mode = str(getattr(args, "audio_mode", "auto") or "auto").strip().lower()
        if audio_mode not in AUDIO_MODES:
            raise ValueError(f"Unsupported --audio-mode: {audio_mode!r} (choices: {', '.join(AUDIO_MODES)})")
        if prompt_mode == "tessera_minimal":
            prompt_text = build_tessera_minimal_prompt(len(ref_meta), use_video_guide=use_video_guide, enhance_style=enhance_style)
            if not use_video_guide:
                warnings.append("prompt_mode=tessera_minimal with video_ref_crop=off omits <Video 1> tag")
        elif prompt_mode == "tile_safe":
            prompt_text = build_tile_safe_prompt(prompt_raw, len(ref_meta), use_video_guide=use_video_guide)
        else:
            prompt_text = (
                ic_prompt(prompt_raw)
                if (use_video_guide and "<Video 1>" not in prompt_raw and not getattr(args, "no_enhance_prompt", False))
                else prompt_raw
            )
            if cfg["knots"][0] >= 0.85 and len(ref_meta) > 0 and len(active_tiles) > 1 and not tile_ref_filter_active:
                warnings.append(
                    "HIGH DUPLICATION RISK (001_robbie_dream lesson): prompt_mode=scene with σ>=0.85 and full-frame "
                    "<Picture N> across multiple tiles can clone subjects (e.g., extra cats/mini-characters) into empty sky/water tiles. "
                    "Use --tile-ref-filter auto/on (and/or --prompt-mode tile_safe) for wide shots with empty tiles."
                )
        if not dry_run:
            lora_desc = ", ".join(f"{p.name}:{s:g}:{m}" for p, s, m in paths["loras"]) or "none"
            knot_desc = ",".join(f"{k:g}" for k in cfg["knots"])
            filt_tag = f"{tile_ref_filter}({'ON' if tile_ref_filter_active else 'OFF'})"
            ref_desc = f"count={len(ref_meta)}, default={getattr(args, 'ref_image_size', DEFAULT_REF_IMAGE_SIZE)}, video_ref_crop={cfg['video_ref_crop']}, tile_ref_filter={filt_tag}"
            if video_ref_mp != "default":
                ref_desc += f", video_ref_mp={video_ref_mp}"
            soft_tag = f"{guide_soften:g}(sigma={guide_soften_sigma:g})" if guide_soften > 0.0 else "0"
            print(format_preflight_summary(
                stage=f"Tessera {cfg['recipe']}",
                size=f"{draft_w}x{draft_h} -> {target_w}x{target_h} ({plan['cols']}x{plan['rows']}={len(active_tiles)} tiles)",
                frames=count,
                seed=args.seed,
                lora_summary=lora_desc,
                motion_repair=0.0,
                spark=spark_mode(cfg["spark"]),
                ref_sizes=ref_desc,
                stage2_summary=f"sampler={cfg['sampler']}, knots={knot_desc}, shift={cfg['shift']}, prompt_mode={prompt_mode}, tile_ref_filter={filt_tag}, tile_ref_pad={tile_ref_pad}, input_grain={input_grain:g}, guide_soften={soft_tag}, dc_match={args.dc_match}, frame_match={args.frame_match}",
                warnings=warnings,
            ), flush=True)
        plan_summary["prompt_mode"] = prompt_mode
        plan_summary["prompt_text"] = prompt_text
        plan_summary["tile_ref_filter"] = tile_ref_filter
        plan_summary["tile_ref_filter_planned"] = tile_ref_filter_active
        plan_summary["tile_ref_filter_active"] = False if dry_run else tile_ref_filter_active
        plan_summary["tile_ref_pad"] = tile_ref_pad
        plan_summary["input_grain"] = input_grain
        plan_summary["guide_soften"] = guide_soften
        plan_summary["guide_soften_sigma"] = guide_soften_sigma
        plan_summary["dc_match"] = args.dc_match
        plan_summary["frame_match"] = args.frame_match
        plan_summary["composite"] = composite_mode
        plan_summary["vae_decode_quant"] = paths.get("video_decode_quant", "int8:bf16")
        plan_summary["video_decoder"] = str(paths["video_decoder"])
        plan_summary["upscaler"] = str(paths["upscaler"])
        plan_summary["upscaler_tier"] = upscaler_tier
        plan_summary["export_crf"] = export_crf
        plan_summary["export_preset"] = export_preset
        plan_summary["lossless_intermediate"] = True
        plan_summary["seed_mode"] = args.seed_mode
        plan_summary["inband_guide"] = inband_guide
        plan_summary["guide_release"] = guide_release if inband_guide else 0.0
        plan_summary["motion_adapt"] = motion_adapt if inband_guide else False
        plan_summary["motion_release_floor"] = motion_release_floor if inband_guide else 0.0
        plan_summary["full_qwen"] = full_qwen
        plan_summary["skip_decode_env"] = use_tess_env
        plan_summary["decode_only"] = use_tess_env
        prompt_file = work / "prompt.txt"
        prompt_file.write_bytes(prompt_text.encode("utf-8"))
        silence_wav = work / ("input_audio.wav" if audio_mode != "silence" else "silence.wav")
        eff_audio, audio_fb = prepare_audio_wav(
            ffmpeg, ffprobe, args.input, silence_wav, total_frames,
            audio_mode=audio_mode, env=env, dry_run=dry_run,
        )
        plan_summary["audio_mode"] = eff_audio
        plan_summary["enhance_style"] = enhance_style
        if audio_fb:
            plan_summary["audio_fallback_reason"] = audio_fb

        grounding_data: dict[str, Any] | None = None
        parsed_entities: list[dict[str, Any]] = []
        if not dry_run and len(ref_meta) > 0 and len(active_tiles) > 1 and (tile_ref_filter == "on" or tile_ref_filter_active):
            ref_paths = [Path(m["path"]) for m in ref_meta]
            parsed_entities = parse_prompt_reference_entities(prompt_raw, len(ref_paths))
            grounding_data = _run_vlm_entity_grounding(
                input_mp4=args.input,
                frame_count=count,
                ref_paths=ref_paths,
                entities=parsed_entities,
                device=args.device,
                work=work,
                env=env,
            )
            plan_summary["tile_ref_grounding"] = {
                "model_dir": grounding_data.get("model_dir", ""),
                "kf_indices": grounding_data.get("kf_indices", []),
                "entities": grounding_data.get("entities", []),
                "detections": grounding_data.get("detections", {}),
                "elapsed_s": grounding_data.get("elapsed_s", 0.0),
            }
            plan_summary["tile_ref_routing"] = []

        # Shared global noise covers the full upscaled canvas cleanly.
        global_noise = (
            None if (dry_run or args.seed_mode != "global" or len(active_tiles) <= 1)
            else tela_noise((24, time_grid, int(plan["lh"]), int(plan["lw"])), args.seed)
        )

        # Optional full-frame lossless guide pre-pass (color-preserving HF soften and/or luma micro-grain) before cropping so overlaps match identically.
        guide_source_mp4 = args.input
        if (input_grain > 0.0 or guide_soften > 0.0) and cfg["video_ref_crop"] != "off":
            guide_source_mp4 = work / ("input_soft_guide.mp4" if guide_soften > 0.0 else "input_luma_grain.mp4")
            grain_cmd = build_full_grain_guide_cmd(
                ffmpeg, args.input, guide_source_mp4, total_frames, input_grain, args.seed,
                soften_blend=guide_soften, soften_sigma=guide_soften_sigma,
            )
            planned_cmds.append(grain_cmd)
            if not dry_run:
                LOG.info(
                    "[tessera:guide] Pre-pass c0s=%d soften=%.2f(sigma=%.2f) seed=%d -> %s",
                    int(round(input_grain)), guide_soften, guide_soften_sigma, args.seed, guide_source_mp4.name,
                )
                command(*grain_cmd, env=env)

        # Optional whole-frame video guide (or pre-extracted per-chunk whole guides)
        whole_guides: dict[int, Path] = {}
        if cfg["video_ref_crop"] == "global":
            for ci, ch in enumerate(temporal_chunks):
                gpath = work / f"guide_global_c{ci}.mp4"
                gcmd = build_crop_guide_cmd(
                    ffmpeg, guide_source_mp4, gpath, total_frames,
                    crop=None, trim_start=lat_to_px_frame(ch["start_lat"]), count_frames=ch["px_frames"],
                )
                planned_cmds.append(gcmd)
                if not dry_run:
                    command(*gcmd, env=env)
                whole_guides[ci] = gpath

        work_latent = None if (dry_run or plate is None) else plate.copy()
        crop_cache: dict[tuple[int, int, int, int, int], Path] = {}
        chunk_grels: list[float] = []
        pixel_tile_entries: list[tuple[dict[str, Any], np.ndarray]] = []

        for ci, ch in enumerate(temporal_chunks):
            s_l, e_l = int(ch["start_lat"]), int(ch["end_lat"])
            ch_frames = int(ch["px_frames"])
            ch_silence = silence_wav
            if len(temporal_chunks) > 1:
                ch_silence = work / (f"input_audio_c{ci}.wav" if eff_audio == "input" else f"silence_c{ci}.wav")
                prepare_audio_wav(
                    ffmpeg, ffprobe, args.input, ch_silence, ch_frames,
                    start_frame=lat_to_px_frame(s_l), audio_mode=eff_audio, env=env, dry_run=dry_run,
                )

            grel_eff = 0.0
            if inband_guide:
                grel_eff = (
                    compute_motion_adapt_release(guide_release, motions, s_l, e_l, motion_release_floor)
                    if motion_adapt else guide_release
                )
                chunk_grels.append(round(grel_eff, 4))
                if grel_eff > 0.0:
                    LOG.info("[tessera] chunk %d inband guide_release=%.4f (motion_adapt=%s)", ci, grel_eff, motion_adapt)
            guide_tail_full = (
                None if (dry_run or not inband_guide or grel_eff <= 0.0 or plate is None)
                else noise_guide_latent(plate[:, s_l:e_l], grel_eff, args.seed + ci)
            )

            chunk_ref_routing: dict[int, list[int]] | None = None
            if grounding_data is not None:
                chunk_rng = (
                    (lat_to_px_frame(s_l), lat_to_px_frame(s_l) + ch_frames - 1)
                    if len(temporal_chunks) > 1 else None
                )
                chunk_ref_routing = route_refs_per_tile(
                    tiles=active_tiles,
                    chunk_frame_range=chunk_rng,
                    target_w=target_w,
                    target_h=target_h,
                    draft_w=draft_w,
                    draft_h=draft_h,
                    ref_count=len(ref_meta),
                    grounding=grounding_data,
                    pad_px=tile_ref_pad,
                )

            chunk_entries: list[tuple[dict[str, Any], np.ndarray]] = []
            for t_idx, tile in enumerate(active_tiles, 1):
                x0, y0 = int(tile["x"]), int(tile["y"])
                w_l, h_l = int(tile["w"]), int(tile["h"])
                tile_seed = args.seed if args.seed_mode == "global" else (args.seed + t_idx - 1)

                tile_prompt_file = prompt_file
                if chunk_ref_routing is not None:
                    kept_pics = chunk_ref_routing.get(int(tile["index"]), list(range(1, len(ref_meta) + 1)))
                    dropped_pics = [p for p in range(1, len(ref_meta) + 1) if p not in kept_pics]
                    ref_args = _slice_ref_args(ref_args_images, kept_pics)
                    tile_prompt_txt = adapt_prompt_for_tile_refs(
                        prompt_raw,
                        prompt_mode,
                        kept_pics,
                        len(ref_meta),
                        grounding_data.get("entities", parsed_entities) if grounding_data else parsed_entities,
                        use_video_guide=use_video_guide,
                        no_enhance_prompt=bool(getattr(args, "no_enhance_prompt", False)),
                    )
                    tile_prompt_file = work / f"prompt_c{ci}_t{tile['index']}.txt"
                    tile_prompt_file.write_bytes(tile_prompt_txt.encode("utf-8"))
                    sx0_d, sy0_d, sw_d, sh_d, _ = compute_draft_crop(tile, target_w, target_h, draft_w, draft_h)
                    print(
                        f"[tessera:refs] tile idx={tile['index']} rect={sx0_d},{sy0_d},{sw_d}x{sh_d} "
                        f"kept={kept_pics} dropped={dropped_pics}",
                        flush=True,
                    )
                    plan_summary.setdefault("tile_ref_routing", []).append({
                        "chunk": ci,
                        "tile_index": int(tile["index"]),
                        "draft_rect": [sx0_d, sy0_d, sw_d, sh_d],
                        "kept_pictures": kept_pics,
                        "dropped_pictures": dropped_pics,
                        "prompt_preview": tile_prompt_txt[:600],
                    })
                else:
                    ref_args = list(ref_args_images)

                if cfg["video_ref_crop"] == "per_tile":
                    sx0, sy0, sw, sh, exact = compute_draft_crop(tile, target_w, target_h, draft_w, draft_h)
                    if not exact:
                        LOG.debug("Tile idx=%s draft crop %dx%d+%d+%d was even-rounded", tile["index"], sw, sh, sx0, sy0)
                    ckey = (ci, sx0, sy0, sw, sh)
                    gpath = crop_cache.get(ckey)
                    if gpath is None:
                        gpath = work / f"guide_c{ci}_{sx0}_{sy0}_{sw}x{sh}.mp4"
                        gcmd = build_crop_guide_cmd(
                            ffmpeg, guide_source_mp4, gpath, total_frames,
                            crop=(sx0, sy0, sw, sh),
                            trim_start=lat_to_px_frame(s_l),
                            count_frames=ch_frames,
                        )
                        planned_cmds.append(gcmd)
                        if not dry_run:
                            command(*gcmd, env=env)
                        crop_cache[ckey] = gpath
                    ref_args.extend(["--ref", resolve_video_ref_spec(gpath, sw, sh, video_ref_mp)])
                elif cfg["video_ref_crop"] == "global":
                    ref_args.extend(["--ref", resolve_video_ref_spec(whole_guides[ci], draft_w, draft_h, video_ref_mp)])

                if dry_run:
                    plate_sub = np.zeros((24, e_l - s_l, h_l, w_l), dtype=np.float32)
                    guide_head_sub = plate_sub if inband_guide else None
                    guide_tail_sub = plate_sub if (inband_guide and grel_eff > 0.0) else None
                    gnoise_sub = None
                else:
                    assert work_latent is not None and plate is not None
                    plate_sub = work_latent[:, s_l:e_l, y0:y0 + h_l, x0:x0 + w_l]
                    guide_head_sub = plate[:, s_l:e_l, y0:y0 + h_l, x0:x0 + w_l] if inband_guide else None
                    guide_tail_sub = (
                        None if guide_tail_full is None
                        else guide_tail_full[:, :, y0:y0 + h_l, x0:x0 + w_l]
                    )
                    gnoise_sub = (
                        None if global_noise is None
                        else global_noise[:, s_l:e_l, y0:y0 + h_l, x0:x0 + w_l]
                    )

                out_tile = _run_tile_pass(
                    tile=tile,
                    tile_pos=t_idx,
                    tile_total=len(active_tiles),
                    tla=tla,
                    models=args.models,
                    paths=paths,
                    cfg=cfg,
                    device=args.device,
                    plate_sub=plate_sub,
                    guide_head_sub=guide_head_sub,
                    guide_tail_sub=guide_tail_sub,
                    global_noise_sub=gnoise_sub,
                    seed=tile_seed,
                    frames=ch_frames,
                    window_frames=args.window_frames,
                    window_overlap=args.window_overlap,
                    window_blend=args.window_blend,
                    audio_path=ch_silence,
                    ref_args=ref_args,
                    prompt_file=tile_prompt_file,
                    work=work,
                    tag=f"c{ci}_i{t_idx}",
                    env=env,
                    skip_decode_env=use_tess_env,
                    full_qwen=full_qwen,
                    dry_run=dry_run,
                    planned_cmds=planned_cmds,
                    planned_envs=planned_envs,
                    warnings=warnings,
                )
                if out_tile is not None:
                    if args.dc_match == "frame":
                        out_tile = match_dc_frame(out_tile, plate_sub, tile_active_mask(tile))
                    if composite_mode == "pixel" and len(temporal_chunks) == 1:
                        pixel_tile_entries.append((tile, out_tile.copy()))
                    owned = out_tile[:, :, tile["my0"]:tile["my1"], tile["mx0"]:tile["mx1"]]
                    chunk_entries.append((tile, owned))

            if not dry_run and work_latent is not None and chunk_entries:
                ch_plate = work_latent[:, s_l:e_l]
                overlaps = measure_overlap_diffs(chunk_entries)
                plan_summary.setdefault("tile_overlap_probes", []).extend(
                    {"chunk": ci, **ov_rec} for ov_rec in overlaps
                )
                for ov_rec in overlaps:
                    print(
                        f"[tessera:seam] chunk={ci} tile_a={ov_rec['tile_a']} tile_b={ov_rec['tile_b']} "
                        f"cells={ov_rec['cells']} l1_mean={ov_rec['l1_mean']:.5f} l1_max={ov_rec['l1_max']:.5f}",
                        flush=True,
                    )
                ch_refined = accumulate_tiles(ch_plate, chunk_entries, int(plan["seam_e"]))
                ov = int(ch["overlap_prev"])
                if ov > 0 and ci > 0:
                    alpha = np.linspace(0.0, 1.0, ov + 2, dtype=np.float32)[1:-1].reshape(1, ov, 1, 1)
                    ch_refined[:, :ov] = ch_plate[:, :ov] * (1.0 - alpha) + ch_refined[:, :ov] * alpha
                work_latent[:, s_l:e_l] = ch_refined

        plan_summary["effective_chunk_guide_release"] = chunk_grels
        plan_summary["planned_commands"] = [[str(x) for x in c] for c in planned_cmds]
        plan_summary["planned_envs"] = planned_envs
        if dry_run:
            if getattr(args, "save_plan", None):
                args.save_plan.parent.mkdir(parents=True, exist_ok=True)
                args.save_plan.write_text(json.dumps(plan_summary, indent=2), encoding="utf-8")
            print(json.dumps(plan_summary, indent=2))
            return plan_summary

        assert work_latent is not None and plate is not None
        del global_noise
        if args.frame_match == "dc_transient":
            work_latent = match_frame_dc_transient(work_latent, plate)

        if getattr(args, "save_latent", None):
            args.save_latent.parent.mkdir(parents=True, exist_ok=True)
            save_latent_video(args.save_latent, work_latent)

        if composite_mode == "pixel" and pixel_tile_entries and len(temporal_chunks) == 1:
            if args.frame_match == "dc_transient":
                # Apply the same clip-wide temporal DC anchor shift per tile before FP32 RGB decode.
                orig_t_mean = plate.mean(axis=(2, 3), keepdims=True)
                ref_t_mean = work_latent.mean(axis=(2, 3), keepdims=True)
                # Shift computed by match_frame_dc_transient minus raw merged latent mean.
                raw_merged = accumulate_tiles(plate, [(t, o[:, :, t["my0"]:t["my1"], t["mx0"]:t["mx1"]]) for t, o in pixel_tile_entries], int(plan["seam_e"]))
                dc_delta = (work_latent - raw_merged).mean(axis=(2, 3), keepdims=True).astype(np.float32)
                del raw_merged, orig_t_mean, ref_t_mean
                pixel_tile_entries = [(t, np.ascontiguousarray(o + dc_delta, dtype=np.float32)) for t, o in pixel_tile_entries]
            decoded = _decode_pixel_composite(
                plate=plate,
                full_tile_entries=pixel_tile_entries,
                tla=tla,
                ffmpeg=ffmpeg,
                args=args,
                paths=paths,
                work=work,
                silence_wav=silence_wav,
                prompt_file=prompt_file,
                target_w=target_w,
                target_h=target_h,
                total_frames=total_frames,
                seam_overlap_px=int(plan["seam_overlap_px"]),
                lossless_intermediate=True,
                env=env,
                use_decode_only=use_tess_env,
            )
        else:
            if composite_mode == "pixel" and len(temporal_chunks) > 1:
                warnings.append("composite=pixel currently applies to single-chunk native temporal mode; falling back to latent")
            decoded = _decode_merged_latent(
                decode_mode=args.decode_mode,
                merged=work_latent,
                tla=tla,
                ffmpeg=ffmpeg,
                args=args,
                paths=paths,
                work=work,
                silence_wav=silence_wav,
                prompt_file=prompt_file,
                target_w=target_w,
                target_h=target_h,
                total_frames=total_frames,
                lossless_intermediate=True,
                env=env,
                use_decode_only=use_tess_env,
            )
        ready = work / "ready.mp4"
        export_kw: dict[str, Any] = {}
        if export_crf != 15 or export_preset != "fast":
            export_kw = {"export_crf": export_crf, "export_preset": export_preset}
        export_video(ffmpeg, ffprobe, decoded, args.input, ready, count, target_w, target_h, **export_kw)
        publish_video(ready, args.output)

    plan_summary["elapsed_s"] = round(time.perf_counter() - started, 3)
    plan_summary["output"] = str(args.output)
    if getattr(args, "save_plan", None):
        args.save_plan.parent.mkdir(parents=True, exist_ok=True)
        args.save_plan.write_text(json.dumps(plan_summary, indent=2), encoding="utf-8")
    LOG.info("Published Tessera refine to %s in %.1fs", args.output, plan_summary["elapsed_s"])
    return plan_summary


def build_arg_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser for native Tessera tiled refinement."""
    parser = argparse.ArgumentParser(description="Native Tessera 2D tiled refinement & RefVSR #452 using Tela 0.5.26-hq CLI.")
    parser.add_argument("--models", type=Path, default=Path(r"M:\Models"), help="Base H3 models directory.")
    parser.add_argument("--bin", type=Path, default=ROOT / "bin", help="Directory with tela.exe, ffmpeg.exe, ffprobe.exe.")
    parser.add_argument("--input", type=Path, required=True, help="Original draft MP4.")
    parser.add_argument("--latent", type=Path, default=None, help="Original native draft.safetensors.")
    parser.add_argument("--canvas", type=Path, default=None, help="Pre-upscaled latent canvas .safetensors (skips upscaler).")
    parser.add_argument("--prompt-file", type=Path, required=True, help="UTF-8 prompt text file.")
    parser.add_argument("--output", type=Path, required=True, help="Target .mp4 file path (must not exist).")
    parser.add_argument("--size", type=parse_size, default=None, help="Target WxH (multiple of 32).")
    parser.add_argument("--device", type=int, default=0, help="CUDA device ordinal.")
    parser.add_argument("--seed", type=int, default=REFINE_SEED, help="Base sampling seed.")

    parser.add_argument("--recipe", choices=tuple(RECIPES), default="tessera_lms_hq6")
    parser.add_argument("--model", choices=("ref2va", "fl2va"), default=None)
    parser.add_argument("--sampler", choices=sorted(VALID_SAMPLERS), default=None)
    parser.add_argument("--knots", default=None, help="Comma-separated decreasing sigma schedule.")
    parser.add_argument("--shift", default=None, help="Flow shift ratio, e.g. 6/6 or 12/12.")
    parser.add_argument("--lora", action="append", default=[], help="Repeatable path[:strength[:fold|branch|ref]].")
    parser.add_argument("--spark", choices=("auto", "on", "off"), default="auto")

    parser.add_argument("--spatial-tile", choices=("high_vram", "low_vram", "custom", "off"), default="high_vram")
    parser.add_argument("--tile-width", type=int, default=1024)
    parser.add_argument("--tile-height", type=int, default=672)
    parser.add_argument("--context-border", type=int, default=96)
    parser.add_argument("--seam-overlap", type=int, default=96)
    parser.add_argument("--order", choices=("serpentine", "raster", "anchor_out"), default="serpentine")
    parser.add_argument("--placement", choices=("even", "flush"), default="even")
    parser.add_argument("--anchor-x", type=int, default=-1)
    parser.add_argument("--anchor-y", type=int, default=-1)

    parser.add_argument("--video-ref-crop", choices=("auto", "per_tile", "global", "off"), default="auto")
    parser.add_argument("--hero-rect", default="", help="Manual hero rectangle 'x0,y0,x1,y1'.")
    parser.add_argument("--hero-mask", type=Path, default=None, help="Optional PNG or video hero mask.")
    parser.add_argument("--hero-fit", choices=("median", "union"), default="median")
    parser.add_argument("--hero-pad", type=int, default=64)
    parser.add_argument("--hero-min", type=int, default=896)
    parser.add_argument("--hero-knots", default="")
    parser.add_argument("--hero-lora", action="append", default=[])
    parser.add_argument("--hero-sampler", default="")

    parser.add_argument("--dc-match", choices=("frame", "off"), default="frame")
    parser.add_argument("--frame-match", choices=("dc_transient", "off"), default="dc_transient")
    parser.add_argument("--seed-mode", choices=("global", "per_tile"), default="global")
    parser.add_argument("--temporal-mode", choices=("native", "chunked"), default="native")
    parser.add_argument("--window-frames", type=int, default=WINDOW_FRAMES)
    parser.add_argument("--window-overlap", type=int, default=22)
    parser.add_argument("--window-blend", default="auto")
    parser.add_argument("--decode-mode", choices=("single", "tiled"), default="single")
    parser.add_argument("--composite", choices=("latent", "pixel"), default="latent",
                        help="Blend overlapping tiles in latent space (default) or decoded FP32 RGB pixel space.")
    parser.add_argument("--vae-decode", choices=("auto", "int8", "fp16"), default="auto",
                        help="Final Video VAE decoder precision (auto picks H3-VAE-MT FP16 when installed, else INT8).")
    parser.add_argument("--video-vae", type=Path, default=None,
                        help="Optional custom video decoder checkpoint (e.g., H3-VAE-MT FP16).")
    parser.add_argument("--upscaler-checkpoint", type=Path, default=None,
                        help="Optional latent upscaler checkpoint (3D_Conv_v1, 2D_Conv_v1, or TaoMate-RefVSR).")
    parser.add_argument("--upscaler-tier", type=int, default=3, choices=range(1, 7),
                        help="Sharpness tier (1..6) for LBH 2D_Conv_v1 latent upscaler (default 3).")
    parser.add_argument("--export-crf", type=int, default=15, help="Final H.264 CRF (use 10 for HQ master).")
    parser.add_argument("--export-preset", default="fast", help="Final H.264 x264 preset (use slow for HQ master).")
    parser.add_argument("--flat-skip", type=float, default=0.0)
    parser.add_argument(
        "--prompt-mode",
        choices=("auto", "tessera_minimal", "scene", "tile_safe"),
        default="auto",
        help="auto uses neutral Tessera prompt for tessera_split and scene prompt for tessera_lms/FL2VA recipes. "
             "tile_safe prevents full-frame <Picture N> subject cloning into empty tiles at high sigma.",
    )
    parser.add_argument(
        "--enhance-style",
        choices=tuple(ENHANCE_STYLE_PHRASES),
        default="author_photo",
        help="Style phrasing used by tessera_minimal prompt (default: author_photo; use cartoon_2d, stylized_3d, "
             "neutral_preserve, or preserve_dialogue to avoid photorealistic drift and protect closed mouths).",
    )
    parser.add_argument(
        "--audio-mode",
        choices=AUDIO_MODES,
        default="auto",
        help="Audio conditioning during sampling: auto (default: extract real audio from --input MP4, fallback to silence), "
             "input, or silence.",
    )
    parser.add_argument(
        "--tile-ref-filter",
        choices=("auto", "on", "off"),
        default="auto",
        help="Per-tile <Picture N> filtering via local Qwen3-VL-8B keyframe bbox grounding: "
             "auto (default: ON whenever Qwen3-VL-8B is installed and refs>0, tiles>1), "
             "on (strict VLM runtime check), or off (send all <Picture N> refs to every tile).",
    )
    parser.add_argument(
        "--tile-ref-pad",
        type=int,
        default=24,
        help="Padding in draft pixels added around VLM entity bboxes before intersecting tile crops (default 24).",
    )
    parser.add_argument(
        "--input-grain",
        type=float,
        default=0.0,
        help="Optional subtle luma-only (Y) temporal uniform film micro-grain added losslessly to the draft guide "
             "before per-tile cropping (FFmpeg noise c0s, 0=off, 6≈std 1.9/255).",
    )
    parser.add_argument(
        "--guide-soften",
        type=float,
        default=0.0,
        help="Optional color-preserving OpenJutsu-style HF softening blend (0..1) applied to <Video 1> before per-tile "
             "cropping so the model can redraw finer 2K micro-details without lifting dark blacks (0=off, 0.75=test strength).",
    )
    parser.add_argument(
        "--guide-soften-sigma",
        type=float,
        default=2.5,
        help="Gaussian blur sigma in draft pixels used when --guide-soften > 0 (default 2.5).",
    )
    parser.add_argument(
        "--video-ref-mp",
        default="default",
        help="Target megapixels for <Video 1> guide encoding: 'default' (0.23 MP engine default), "
             "'native' (exact crop WxH MP up to 0.98 MP for pre-upscaled 2K inputs), or explicit float MP.",
    )
    parser.add_argument("--no-enhance-prompt", action="store_true")
    parser.add_argument(
        "--inband-guide",
        action="store_true",
        help="Inject upscaled plate latent as in-band Kind::cond AddGuide via tela_tessera.exe.",
    )
    parser.add_argument(
        "--guide-release",
        type=float,
        default=0.8,
        help="Per-frame full-band noise mixed into the in-band guide during the tail pass (0..1).",
    )
    parser.add_argument(
        "--motion-adapt",
        action="store_true",
        help="Scale effective --guide-release down on fast-motion chunks (ComfyUI-Tessera oracle).",
    )
    parser.add_argument(
        "--motion-release-floor",
        type=float,
        default=0.0,
        help="Minimum --guide-release floor when --motion-adapt is active (0..1).",
    )
    parser.add_argument(
        "--full-qwen",
        action="store_true",
        help="Set TELA_FULL_QWEN=1 on tela_tessera.exe so Qwen3-VL sees all frames.",
    )

    parser.add_argument("--save-latent", type=Path, default=None)
    parser.add_argument("--save-plan", type=Path, default=None)
    parser.add_argument("--plan-only", action="store_true")
    parser.add_argument("--dry-run", action="store_true")

    parser.add_argument("--ref", action="append", default=[], help="Ordered image reference path[:size].")
    add_ref_size_options(parser)
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    resolve_ref_size_options(parser, args)
    refine(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
