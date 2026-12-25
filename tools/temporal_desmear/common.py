"""Shared helpers for the temporal de-smear ports (HyRo34 V3, MAINodes De-RoPE, Alex240z ReTime).

No ComfyUI. Runtime: work/regenerate/python (torch cu130). Native work goes through bin/tela.exe.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import wave
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import torch
from safetensors.torch import load_file, save_file

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

BIN = ROOT / "bin"
FFMPEG = BIN / "ffmpeg.exe"
FFPROBE = BIN / "ffprobe.exe"
FPS = 24
SAMPLE_RATE = 48000  # H3 audio wav written by drafts

MODELS = Path(r"M:\Models")
CHECKPOINT = MODELS / r"diffusion_models\H3\minimax_h3_fl2va_pruned_int8_convrot.safetensors"
TEXT_ENCODER = MODELS / r"text_encoders\H3\qwen3vl_32b_minimax_h3_int8_convrot.safetensors"
VIDEO_VAE = MODELS / r"vae\H3\minimax_h3_video_vae_fp16.safetensors"
VIDEO_VAE_DECODE = MODELS / r"vae\H3\int8\minimax_h3_video_vae_int8_convrot.safetensors"
AUDIO_VAE = MODELS / r"vae\H3\minimax_h3_audio_vae_fp32.safetensors"
TURBO8_LORA = MODELS / r"loras\H3\Minimax-h3-Turbo\minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors"


def env() -> dict[str, str]:
    e = dict(os.environ)
    tmp = r"V:\Tela_Cache\tmp"
    e.update(TEMP=tmp, TMP=tmp, TMPDIR=tmp, TELA_MODELS=r"V:\Tela_Models", COMFYUI_MODELS="off",
             TELA_VRAM_BUDGET=e.get("TELA_VRAM_BUDGET", "18gb"), TELA_GPU_LIMIT=e.get("TELA_GPU_LIMIT", "80"),
             TELA_OVERWRITE="0")
    return e


# ---------------------------------------------------------------- frame / latent geometry
def padded_frames(count: int) -> int:
    """Pixel frame count accepted by H3 (17k+5)."""
    return count if count <= 5 else 5 + -(-(count - 5) // 17) * 17


def latent_t(frames: int) -> int:
    """Latent time length for a 17k+5 pixel clip (1 + 4 + 4 ... => 5k+2 per 17 frames)."""
    if frames == 1:
        return 1
    assert (frames - 5) % 17 == 0, frames
    return (frames - 5) // 17 * 5 + 2


def frames_for_latent_t(t: int) -> int:
    assert t == 1 or (t - 2) % 5 == 0, t
    return 1 if t == 1 else (t - 2) // 5 * 17 + 5


def load_latent(path: Path) -> torch.Tensor:
    """Return [24,T,H,W] float32."""
    v = load_file(str(path))["video"].float()
    return v[0] if v.ndim == 5 else v


def save_canvas(latent: torch.Tensor, path: Path) -> None:
    lat = latent[0] if latent.ndim == 5 else latent
    save_file({"video": lat.float().contiguous()}, str(path))


# ---------------------------------------------------------------- ffmpeg I/O
def run(cmd, **kw):
    cmd = [str(c) for c in cmd]
    print("[run]", " ".join(cmd), flush=True)
    return subprocess.run(cmd, check=True, env=kw.pop("env", env()), **kw)


def probe(path: Path) -> dict:
    out = subprocess.run([str(FFPROBE), "-v", "error", "-show_streams", "-count_frames", "-of", "json", str(path)],
                         check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def video_info(path: Path) -> tuple[int, int, int]:
    st = next(s for s in probe(path)["streams"] if s["codec_type"] == "video")
    return int(st["width"]), int(st["height"]), int(st.get("nb_read_frames") or st["nb_frames"])


def read_frames(path: Path) -> np.ndarray:
    """uint8 [N,H,W,3] RGB."""
    w, h, _ = video_info(path)
    raw = subprocess.run([str(FFMPEG), "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         check=True, capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3).copy()


def write_frames(frames: np.ndarray, path: Path, lossless: bool = True, audio: Path | None = None) -> None:
    n, h, w, _ = frames.shape
    cmd = [str(FFMPEG), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(FPS),
           "-i", "-"]
    if audio:
        cmd += ["-i", str(audio), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "320k", "-shortest"]
    if lossless:
        cmd += ["-c:v", "libx264", "-crf", "0", "-preset", "veryfast", "-pix_fmt", "yuv444p"]
    else:
        cmd += ["-c:v", "libx264", "-crf", "12", "-preset", "slow", "-pix_fmt", "yuv420p"]
    cmd += ["-movflags", "+faststart", str(path)]
    subprocess.run(cmd, input=np.ascontiguousarray(frames).tobytes(), check=True)


def extract_audio(video: Path, wav: Path) -> None:
    streams = probe(video).get("streams") or []
    if not any(s.get("codec_type") == "audio" for s in streams):
        _, _, n_frames = video_info(video)
        n_samples = max(1, int(round(n_frames / float(FPS) * SAMPLE_RATE)))
        write_wav(wav, np.zeros((n_samples, 2), dtype=np.int16), SAMPLE_RATE)
        return
    run([FFMPEG, "-y", "-v", "error", "-i", video, "-vn", "-ac", "2", "-ar", SAMPLE_RATE, "-c:a", "pcm_s16le", wav])


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as s:
        sr, ch, n = s.getframerate(), s.getnchannels(), s.getnframes()
        data = np.frombuffer(s.readframes(n), np.int16).reshape(-1, ch).copy()
    return data, sr


def write_wav(path: Path, data: np.ndarray, sr: int) -> None:
    with wave.open(str(path), "wb") as s:
        s.setnchannels(data.shape[1]); s.setsampwidth(2); s.setframerate(sr)
        s.writeframes(np.ascontiguousarray(data.astype(np.int16)).tobytes())


def mux(video: Path, audio: Path, out: Path, frames: int) -> None:
    """Final export: video re-encoded once (crf 12), Pass-1 audio, exact frame count."""
    run([FFMPEG, "-y", "-v", "error", "-i", video, "-i", audio, "-map", "0:v:0", "-map", "1:a:0",
         "-vf", f"trim=end_frame={frames},setpts=PTS-STARTPTS", "-c:v", "libx264", "-crf", "12", "-preset", "slow",
         "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
         "-c:a", "aac", "-b:a", "320k", "-t", f"{frames / FPS:.6f}", "-movflags", "+faststart",
         out])


# ---------------------------------------------------------------- tela render (DiT pass on a canvas)
@dataclass
class RenderSpec:
    canvas: Path                # latent .safetensors ([24,T,H,W]) or video
    prompt: Path
    refs: list[Path]
    width: int
    height: int
    frames: int                 # 17k+5 pixel frames of the canvas
    knots: str                  # e.g. "0.45,0.3,0.15,0"
    out: Path                   # .mp4 (decoded) or .safetensors with --stop-after-step
    audio: Path | str = "generate"   # pass-1 wav => frozen audio
    loras: list[str] = field(default_factory=lambda: [f"{TURBO8_LORA}:0.8:branch"])
    seed: int = 24124
    sampler: str = "euler"
    shift: str = "6/6"
    cfg: float = 1.0
    ref_image_size: str = "comfy_max"
    exe: Path = BIN / "tela.exe"
    checkpoint: Path = CHECKPOINT
    video_vae: Path = VIDEO_VAE
    video_vae_decode: Path = VIDEO_VAE_DECODE
    extra: list[str] = field(default_factory=list)


def ref_args(refs: list[Path], width: int, height: int, mode: str = "comfy_max") -> list[str]:
    from h3_regenerate_workflow import normalize_ref_size, resolve_ref_megapixels
    default = normalize_ref_size(mode)
    out: list[str] = []
    for p in refs:
        st = next(s for s in probe(p)["streams"] if s["codec_type"] == "video")
        _, mp = resolve_ref_megapixels(default, int(st["width"]), int(st["height"]), total_refs=len(refs),
                                       target_size=(width, height), default=default)
        out += ["--ref", f"{p}:{mp:.9f}mp" if mp > 0 else str(p)]
    return out


def tela_command(spec: RenderSpec) -> list[str]:
    """Exact argv tela_render() runs (used for --dry-run printing)."""
    cmd = [spec.exe, "render", "--models", MODELS, "--video-vae", spec.video_vae, "--audio-vae", AUDIO_VAE,
           "--video-vae-decode", spec.video_vae_decode, "--checkpoint", spec.checkpoint, "--text-encoder", TEXT_ENCODER,
           "--quant", "dit=int8", "--quant", "text=int8", "--quant", "vae-video-dec=int8:bf16",
           "--quant", "vae-video-enc=fp16", "--device", "0"]
    for l in spec.loras:
        cmd += ["--lora", l]
    cmd += ["--canvas", spec.canvas, "--size", f"{spec.width}x{spec.height}", "--frames", spec.frames,
            "--window-frames", spec.frames, "--sampler", spec.sampler, "--knots", spec.knots,
            "--shift", spec.shift, "--cfg", spec.cfg, "--spark", "off", "--audio", spec.audio,
            "--ref-tokens", "full", *ref_args(spec.refs, spec.width, spec.height, spec.ref_image_size),
            "--crf", "0", "--pix-fmt", "yuv444p", "--seed", spec.seed, "--prompt", "@" + str(spec.prompt),
            *spec.extra, "-o", spec.out]
    return [str(c) for c in cmd]


def tela_render(spec: RenderSpec) -> dict:
    cmd = tela_command(spec)
    t0 = time.perf_counter()
    proc = subprocess.run([str(c) for c in cmd], env=env(), capture_output=True, text=True, encoding="utf-8",
                          errors="replace")
    dt = time.perf_counter() - t0
    log = spec.out.with_suffix(".tela.log")
    log.write_text(" ".join(map(str, cmd)) + "\n\n" + proc.stdout + "\n" + proc.stderr, encoding="utf-8")
    if proc.returncode:
        raise RuntimeError(f"tela failed ({proc.returncode}), see {log}")
    perf = [l for l in (proc.stderr + proc.stdout).splitlines() if l.startswith("[tela:perf")]
    return {"seconds": dt, "cmd": [str(c) for c in cmd], "perf": perf, "log": str(log)}


def write_run_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
