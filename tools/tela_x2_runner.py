# -*- coding: utf-8 -*-
"""Orchestrates bin/h3.dll DiT rendering + MiniMax-H3-X2-Detail-VAE (2-in-1)."""

from __future__ import annotations

import ctypes
from ctypes import POINTER, CFUNCTYPE, Structure, byref, c_char_p, c_double, c_float, c_int, c_size_t, c_uint8, c_uint32, c_uint64, c_void_p
import json
import os
from pathlib import Path
import random
import shutil
import struct
import subprocess
import sys
import tempfile


ROOT_DIR = Path(__file__).resolve().parent.parent
BIN_DIR = ROOT_DIR / "bin"
DEFAULT_H3_DLL = BIN_DIR / "h3.dll"
DEFAULT_FFMPEG = BIN_DIR / "ffmpeg.exe"
DEFAULT_FFPROBE = BIN_DIR / "ffprobe.exe"
WORKER_SCRIPT = ROOT_DIR / "tools" / "h3_x2_detail_worker.py"
DEFAULT_X2_PYTHON = Path(r"M:\ComfyUI-Easy-Install_9_work_1\ComfyUI-Easy-Install\python_embeded\python.exe")
DEFAULT_COMFYUI_DIR = Path(r"M:\ComfyUI-Easy-Install_9_work_1\ComfyUI-Easy-Install\ComfyUI")

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi"}
AUDIO_EXTS = {".wav", ".mp3", ".flac", ".ogg", ".m4a"}
AUDIO_MODE_WORDS = {"forced", "generate", "none"}

# H3 stage constants from include/h3/engine.h
H3_STAGE_ENCODE_START = 0
H3_STAGE_ENCODE_DONE = 1
H3_STAGE_SAMPLE_START = 2
H3_STAGE_BLOCK = 3
H3_STAGE_STEP_X0 = 4
H3_STAGE_DECODE_START = 5
H3_STAGE_DECODE_DONE = 6
H3_STAGE_DONE = 7
H3_STAGE_CALIBRATE = 8


class H3Picture(Structure):
    _fields_ = [
        ("rgb", POINTER(c_uint8)),
        ("width", c_int),
        ("height", c_int),
        ("megapixels", c_double),
        ("window_mask", c_uint64),
    ]


class H3Video(Structure):
    _fields_ = [
        ("rgb", POINTER(c_uint8)),
        ("frames", c_int),
        ("width", c_int),
        ("height", c_int),
        ("fps", c_float),
        ("megapixels", c_double),
        ("audio", POINTER(c_float)),
        ("audio_samples", c_int),
        ("audio_rate", c_int),
        ("audio_channels", c_int),
        ("window_mask", c_uint64),
    ]


class H3AudioRef(Structure):
    _fields_ = [
        ("pcm", POINTER(c_float)),
        ("samples", c_int),
        ("rate", c_int),
        ("channels", c_int),
    ]


class H3Inputs(Structure):
    _fields_ = [
        ("guide", POINTER(c_uint8)),
        ("guide_frames", c_int),
        ("guide_width", c_int),
        ("guide_height", c_int),
        ("guide_fps", c_float),
        ("sheet", POINTER(c_uint8)),
        ("sheet_width", c_int),
        ("sheet_height", c_int),
        ("prompt", c_char_p),
        ("audio", POINTER(c_float)),
        ("audio_samples", c_int),
        ("audio_rate", c_int),
        ("audio_channels", c_int),
        ("width", c_int),
        ("height", c_int),
        ("frames", c_int),
        ("seed", c_uint64),
        ("request", c_char_p),
        ("sheets", POINTER(H3Picture)),
        ("sheet_count", c_int),
        ("prompt_neg", c_char_p),
        ("cfg_scale", c_float),
        ("guides", POINTER(H3Video)),
        ("guide_count", c_int),
        ("audio_refs", POINTER(H3AudioRef)),
        ("audio_ref_count", c_int),
    ]


class H3Outputs(Structure):
    _fields_ = [
        ("frames", POINTER(c_uint8)),
        ("frame_count", c_int),
        ("width", c_int),
        ("height", c_int),
        ("audio", POINTER(c_float)),
        ("audio_samples", c_int),
        ("audio_rate", c_int),
        ("latent", POINTER(c_float)),
        ("latent_floats", c_size_t),
        ("is_cache_hit", c_int),
        ("encode_ms", c_double),
        ("pack_ms", c_double),
        ("sample_ms", c_double),
        ("decode_ms", c_double),
        ("restore_ms", c_double),
        ("step_ms", POINTER(c_double)),
        ("steps", c_int),
        ("peak_bytes", c_size_t),
    ]


class H3OutputSpec(Structure):
    _fields_ = [
        ("fps", c_float),
        ("latent_c", c_int),
        ("latent_t", c_int),
        ("latent_h", c_int),
        ("latent_w", c_int),
        ("family", c_char_p),
    ]


class H3ProgressEvent(Structure):
    _fields_ = [
        ("stage", c_int),
        ("step", c_int),
        ("steps", c_int),
        ("block", c_int),
        ("blocks", c_int),
        ("frames", c_int),
        ("width", c_int),
        ("height", c_int),
        ("video_t", c_int),
        ("video_h", c_int),
        ("video_w", c_int),
        ("packed_rows", c_int),
        ("resident_blocks", c_int),
        ("total_blocks", c_int),
        ("is_spark", c_int),
        ("spark_topk", c_float),
        ("cc", c_int),
        ("gpu_name", c_char_p),
        ("quant", c_char_p),
        ("vram_budget", c_size_t),
        ("stream_bytes", c_size_t),
        ("stage_ms", c_double),
        ("encode_ms", c_double),
        ("dit_ms", c_double),
        ("decode_ms", c_double),
        ("denoised", POINTER(c_float)),
        ("is_device", c_int),
        ("cuda_stream", c_void_p),
        ("label", c_char_p),
        ("decoded_rgb", POINTER(c_uint8)),
        ("decoded_w", c_int),
        ("decoded_h", c_int),
        ("latent_channels", c_int),
        ("step_tflops", c_double),
    ]


H3_PROGRESS_CB = CFUNCTYPE(None, c_void_p, POINTER(H3ProgressEvent))


def load_and_verify_h3_dll(dll_path: Path = DEFAULT_H3_DLL):
    if os.getenv("TELA_STUDIO_DUTY_FILE") and dll_path.name.lower() == "h3.dll":
        dll_path = dll_path.with_name("h3_thermal.dll")
    if not dll_path.is_file():
        raise FileNotFoundError(f"h3.dll not found: {dll_path}")
    if os.name == "nt":
        os.add_dll_directory(str(dll_path.parent))
    dll = ctypes.CDLL(str(dll_path))

    abi_checks = [
        ("h3_abi_version", None, 5),
        ("h3_inputs_bytes", H3Inputs, 160),
        ("h3_outputs_bytes", H3Outputs, 128),
        ("h3_picture_bytes", H3Picture, 32),
        ("h3_video_bytes", H3Video, 64),
        ("h3_audio_ref_bytes", H3AudioRef, 24),
        ("h3_output_spec_bytes", H3OutputSpec, 32),
        ("h3_progress_event_bytes", H3ProgressEvent, 200),
    ]
    for fn_name, st_cls, expected in abi_checks:
        fn = getattr(dll, fn_name)
        fn.restype = c_uint32 if fn_name == "h3_abi_version" else c_size_t
        val = int(fn())
        if val != expected:
            raise RuntimeError(f"ABI mismatch in {fn_name}: got {val}, expected {expected}")
        if st_cls is not None and ctypes.sizeof(st_cls) != val:
            raise RuntimeError(f"ctypes size mismatch for {st_cls.__name__}: {ctypes.sizeof(st_cls)} != {val}")

    dll.h3_open_ex.argtypes = [POINTER(c_char_p), c_int, H3_PROGRESS_CB, c_void_p]
    dll.h3_open_ex.restype = c_void_p
    dll.h3_render.argtypes = [c_void_p, POINTER(H3Inputs), POINTER(H3Outputs)]
    dll.h3_render.restype = c_int
    dll.h3_close.argtypes = [c_void_p]
    dll.h3_close.restype = None
    dll.h3_error.argtypes = [c_void_p]
    dll.h3_error.restype = c_char_p
    dll.h3_free_vram.argtypes = [c_void_p]
    dll.h3_free_vram.restype = c_int
    dll.h3_get_output_spec.argtypes = [c_void_p, POINTER(H3OutputSpec)]
    dll.h3_get_output_spec.restype = c_int
    return dll


def _parse_size_token(val: str):
    low = val.strip().lower()
    if low.endswith("mp"):
        try:
            mp = float(low[:-2])
            if mp > 0:
                return ("mp", mp, low[:-2])
        except ValueError:
            return None
    if "x" in low:
        parts = low.split("x", 1)
        try:
            w, h = int(parts[0]), int(parts[1])
            if w > 0 and h > 0:
                return ("wh", w, h)
        except ValueError:
            return None
    return None


def _parse_ref_spec(spec: str) -> tuple[str, Path, float, str]:
    path_str = spec
    parsed_sz = None
    sep = max(spec.rfind("/"), spec.rfind("\\"))
    colon = spec.rfind(":")
    if colon != -1 and (sep == -1 or colon > sep):
        sz = _parse_size_token(spec[colon + 1 :])
        if sz is not None:
            path_str = spec[:colon]
            parsed_sz = sz
    if not path_str:
        raise ValueError(f"--ref missing file path in '{spec}'")
    p = Path(path_str)
    ext = p.suffix.lower()
    if ext in IMAGE_EXTS:
        mp = 0.0
        if parsed_sz is not None:
            if parsed_sz[0] == "mp":
                mp = float(parsed_sz[1])
            else:
                mp = float(parsed_sz[1]) * float(parsed_sz[2]) / (1024.0 * 1024.0)
        return ("image", p, mp, "")
    if ext in VIDEO_EXTS:
        if parsed_sz is not None and parsed_sz[0] != "mp":
            raise ValueError(f"--ref video size must be <float>mp, got '{spec}'")
        return ("video", p, 0.0, parsed_sz[2] if parsed_sz is not None else "")
    if ext in AUDIO_EXTS:
        if parsed_sz is not None:
            raise ValueError(f"--ref audio does not accept :<size>, got '{spec}'")
        return ("audio", p, 0.0, "")
    raise ValueError(f"Unsupported --ref extension '{ext}' in '{spec}'")


def _resolve_prompt(val: str) -> str:
    if val.startswith("@"):
        fpath = Path(val[1:])
        if not fpath.is_file():
            raise FileNotFoundError(f"Prompt file not found: {fpath}")
        return fpath.read_text(encoding="utf-8", errors="replace").rstrip(" \t\r\n")
    return val


def _round_up_frames(frames: int) -> int:
    while frames % 17 != 5:
        frames += 1
    return frames


def parse_runner_cli(argv: list[str]) -> dict:
    tokens = list(argv)
    if tokens and tokens[0].lower() == "render":
        tokens = tokens[1:]

    x2_vae = ""
    x2_detail_ref = False
    x2_detail_strength = 1.0
    x2_fp16_accum = 1
    x2_python = os.environ.get("TELA_X2_PYTHON", str(DEFAULT_X2_PYTHON))
    comfyui_dir = os.environ.get("TELA_COMFYUI_DIR", str(DEFAULT_COMFYUI_DIR))

    render_tokens: list[str] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok == "--":
            render_tokens.extend(tokens[i + 1 :])
            break
        key, eq = (tok.split("=", 1) if ("=" in tok and tok.startswith("--")) else (tok, None))
        if key in ("--x2-vae", "--x2-detail-ref", "--x2-detail-strength", "--x2-fp16-accum", "--x2-python", "--comfyui-dir"):
            if eq is not None:
                val = eq
                i += 1
            else:
                if i + 1 >= len(tokens):
                    raise ValueError(f"Missing value after {key}")
                val = tokens[i + 1]
                i += 2
            if key == "--x2-vae":
                x2_vae = val
            elif key == "--x2-detail-ref":
                x2_detail_ref = val.strip().lower() in ("1", "true", "on", "yes")
            elif key == "--x2-detail-strength":
                x2_detail_strength = float(val)
            elif key == "--x2-fp16-accum":
                x2_fp16_accum = 1 if val.strip().lower() in ("1", "true", "on", "yes") else 0
            elif key == "--x2-python":
                x2_python = val
            elif key == "--comfyui-dir":
                comfyui_dir = val
            continue
        render_tokens.append(tok)
        i += 1

    if render_tokens and render_tokens[0].lower() == "render":
        render_tokens = render_tokens[1:]

    sheets: list[tuple[Path, float]] = []
    guides: list[tuple[Path, str]] = []
    audio_refs: list[Path] = []
    audio_file: Path | None = None
    first_frame: Path | None = None
    last_frame: Path | None = None
    prompt = ""
    prompt_neg = ""
    cfg_scale = 0.0
    width = 0
    height = 0
    frames = 0
    seed = random.SystemRandom().randint(0, (1 << 63) - 1)
    crf = 16
    pix_fmt = "yuv420p"
    out_path = ""
    explicit_models = ""
    engine_options: list[str] = []
    no_value_flags = {"--facefix"}

    j = 0
    while j < len(render_tokens):
        tok = render_tokens[j]
        if tok in ("-o", "--output"):
            out_path = render_tokens[j + 1]
            j += 2
            continue
        if not tok.startswith("--"):
            raise ValueError(f"Unexpected positional token: {tok}")
        flag, eq = (tok.split("=", 1) if "=" in tok else (tok, None))
        key = flag[2:].lower()
        if flag in no_value_flags and eq is None:
            if j + 1 < len(render_tokens) and not render_tokens[j + 1].startswith("-"):
                val = render_tokens[j + 1]
                j += 2
            else:
                val = "on"
                j += 1
        elif eq is not None:
            val = eq
            j += 1
        else:
            if j + 1 >= len(render_tokens):
                raise ValueError(f"Missing value after {flag}")
            val = render_tokens[j + 1]
            j += 2

        if key == "ref":
            kind, rpath, rmp, gmp = _parse_ref_spec(val)
            if kind == "image":
                sheets.append((rpath, rmp))
            elif kind == "video":
                guides.append((rpath, gmp))
                if gmp:
                    engine_options.append(f"guide-megapixels={gmp}")
            else:
                audio_refs.append(rpath)
        elif key == "sheet":
            sheets.append((Path(val), 0.0))
        elif key == "guide":
            guides.append((Path(val), ""))
        elif key == "prompt":
            prompt = _resolve_prompt(val)
        elif key == "prompt-neg":
            prompt_neg = _resolve_prompt(val)
        elif key == "cfg":
            cfg_scale = float(val)
        elif key == "size":
            sz = _parse_size_token(val)
            if sz is None:
                raise ValueError(f"Invalid --size value: {val}")
            if sz[0] == "mp":
                width = height = 0
                engine_options.append(f"megapixels={sz[2]}")
            else:
                width, height = int(sz[1]), int(sz[2])
        elif key == "width":
            width = int(val)
        elif key == "height":
            height = int(val)
        elif key == "frames":
            frames = int(val)
        elif key == "seed":
            s_low = val.strip().lower()
            if s_low not in ("-1", "random"):
                seed = int(val)
        elif key == "crf":
            crf = int(val)
        elif key == "pix-fmt":
            pix_fmt = val.strip().lower()
        elif key == "audio":
            if val.strip().lower() in AUDIO_MODE_WORDS:
                engine_options.append(f"audio={val.strip().lower()}")
            else:
                audio_file = Path(val)
        elif key == "first-frame":
            if val.strip().lower() in ("off", "none", ""):
                first_frame = None
                engine_options.append(f"first-frame={val}")
            else:
                first_frame = Path(val)
        elif key == "last-frame":
            if val.strip().lower() in ("off", "none", ""):
                last_frame = None
                engine_options.append(f"last-frame={val}")
            else:
                last_frame = Path(val)
        elif key == "models":
            explicit_models = val
        elif key == "image-vae":
            pass
        else:
            engine_options.append(f"{key}={val}")

    if not x2_vae:
        raise ValueError("--x2-vae <path> is required")
    if not prompt:
        raise ValueError("--prompt is required")
    if not out_path:
        raise ValueError("-o <output_path> is required")

    return {
        "x2_vae": Path(x2_vae),
        "x2_detail_ref": x2_detail_ref,
        "x2_detail_strength": x2_detail_strength,
        "x2_fp16_accum": x2_fp16_accum,
        "x2_python": Path(x2_python),
        "comfyui_dir": Path(comfyui_dir),
        "sheets": sheets,
        "guides": guides,
        "audio_refs": audio_refs,
        "audio_file": audio_file,
        "first_frame": first_frame,
        "last_frame": last_frame,
        "prompt": prompt,
        "prompt_neg": prompt_neg,
        "cfg_scale": cfg_scale,
        "width": width,
        "height": height,
        "frames": frames,
        "seed": seed,
        "crf": crf,
        "pix_fmt": pix_fmt,
        "out_path": Path(out_path),
        "explicit_models": explicit_models,
        "engine_options": engine_options,
    }


def write_safetensors_f32(path: Path, tensors: dict) -> None:
    """Writes a pure little-endian float32 safetensors file without requiring torch."""
    import numpy as np

    header = {}
    chunks = []
    offset = 0
    for name, arr in tensors.items():
        c_arr = np.ascontiguousarray(arr, dtype="<f4")
        raw = c_arr.tobytes()
        header[name] = {
            "dtype": "F32",
            "shape": list(c_arr.shape),
            "data_offsets": [offset, offset + len(raw)],
        }
        chunks.append(raw)
        offset += len(raw)

    hdr_bytes = json.dumps(header, separators=(",", ":")).encode("utf-8")
    pad = (8 - (len(hdr_bytes) % 8)) % 8
    if pad:
        hdr_bytes += b" " * pad

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as f:
        f.write(struct.pack("<Q", len(hdr_bytes)))
        f.write(hdr_bytes)
        for chunk in chunks:
            f.write(chunk)


def write_wav_f32(path: Path, samples_f32, sample_rate: int, channels: int = 2) -> None:
    """Writes standard IEEE float32 WAV (format tag 3) readable by ffmpeg."""
    import numpy as np

    pcm = np.ascontiguousarray(samples_f32, dtype="<f4")
    raw = pcm.tobytes()
    bits = 32
    byte_rate = int(sample_rate) * int(channels) * (bits // 8)
    block_align = int(channels) * (bits // 8)
    riff_size = 36 + len(raw)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as f:
        f.write(b"RIFF")
        f.write(struct.pack("<I", riff_size))
        f.write(b"WAVE")
        f.write(b"fmt ")
        f.write(struct.pack("<IHHIIHH", 16, 3, int(channels), int(sample_rate), byte_rate, block_align, bits))
        f.write(b"data")
        f.write(struct.pack("<I", len(raw)))
        f.write(raw)


def _probe_video_meta(video_path: Path) -> tuple[int, int, bool]:
    cmd = [
        str(DEFAULT_FFPROBE),
        "-v", "error",
        "-show_entries", "stream=codec_type,width,height",
        "-of", "json",
        str(video_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    data = json.loads(proc.stdout or "{}")
    w = h = 0
    has_audio = False
    for st in data.get("streams") or []:
        if st.get("codec_type") == "video" and w == 0:
            w = int(st.get("width") or 0)
            h = int(st.get("height") or 0)
        elif st.get("codec_type") == "audio":
            has_audio = True
    if w <= 0 or h <= 0:
        raise RuntimeError(f"Could not read video dimensions for {video_path}")
    return w, h, has_audio


def _decode_video_frames_rgb24(video_path: Path, max_frames: int = 0):
    import numpy as np

    w, h, has_audio = _probe_video_meta(video_path)
    cmd = [
        str(DEFAULT_FFMPEG),
        "-v", "error",
        "-i", str(video_path),
        "-vf", "fps=24",
    ]
    if max_frames > 0:
        cmd += ["-frames:v", str(max_frames)]
    cmd += ["-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    proc = subprocess.run(cmd, capture_output=True, check=True)
    raw = proc.stdout
    frame_bytes = w * h * 3
    n_frames = len(raw) // frame_bytes
    if n_frames <= 0:
        raise RuntimeError(f"Decoded 0 video frames from {video_path}")
    arr = np.frombuffer(raw[: n_frames * frame_bytes], dtype=np.uint8).copy()
    audio_arr = None
    if has_audio:
        audio_arr = _decode_audio_f32(video_path)
    return arr, n_frames, w, h, audio_arr


def _decode_audio_f32(media_path: Path):
    import numpy as np

    cmd = [
        str(DEFAULT_FFMPEG),
        "-v", "error",
        "-i", str(media_path),
        "-vn",
        "-f", "f32le",
        "-ac", "2",
        "-ar", "32000",
        "pipe:1",
    ]
    proc = subprocess.run(cmd, capture_output=True, check=True)
    raw = proc.stdout
    usable = (len(raw) // 8) * 8
    if usable <= 0:
        return None
    return np.frombuffer(raw[:usable], dtype="<f4").copy()


def _enhance_ref_image(
    src_path: Path,
    dst_path: Path,
    *,
    x2_python: Path,
    comfyui_dir: Path,
    x2_vae: Path,
    strength: float,
    env: dict[str, str],
) -> None:
    cmd = [
        str(x2_python),
        "-X", "utf8",
        str(WORKER_SCRIPT),
        "--mode", "detail-ref",
        "--vae", str(x2_vae),
        "--in", str(src_path),
        "--out", str(dst_path),
        "--strength", f"{strength:g}",
        "--comfyui-dir", str(comfyui_dir),
    ]
    proc = subprocess.run(
        cmd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.stdout:
        for ln in proc.stdout.splitlines():
            print(ln, flush=True)
    if proc.stderr:
        for ln in proc.stderr.splitlines():
            print(ln, file=sys.stderr, flush=True)
    if proc.returncode != 0 or not dst_path.is_file():
        raise RuntimeError(f"B32 detail-ref failed for {src_path.name} (exit {proc.returncode})")


def main(argv: list[str] | None = None) -> int:
    import numpy as np
    from PIL import Image

    cfg = parse_runner_cli(sys.argv[1:] if argv is None else argv)
    x2_vae: Path = cfg["x2_vae"]
    x2_python: Path = cfg["x2_python"]
    comfyui_dir: Path = cfg["comfyui_dir"]
    if not x2_vae.is_file():
        raise FileNotFoundError(f"X2 VAE file not found: {x2_vae}")
    if not x2_python.is_file():
        raise FileNotFoundError(f"X2 Python runtime not found: {x2_python}")
    if not comfyui_dir.is_dir():
        raise FileNotFoundError(f"ComfyUI directory not found: {comfyui_dir}")

    child_env = dict(os.environ)
    comfy_env = (child_env.get("COMFYUI_MODELS") or "").strip()
    if cfg["explicit_models"]:
        if comfy_env and comfy_env.lower() not in ("off", "none"):
            child_env["TELA_MODELS"] = cfg["explicit_models"]
            os.environ["TELA_MODELS"] = cfg["explicit_models"]
        else:
            cfg["engine_options"].append(f"models={cfg['explicit_models']}")

    dll = load_and_verify_h3_dll()

    # Avoid loading 1x image VAE during Stage 2 since Stage 3 decodes via X2 VAE.
    options_list = list(cfg["engine_options"]) + ["image-vae=off"]
    if not any(o.startswith("tokenizer=") for o in options_list):
        tok_dir = ROOT_DIR / "assets" / "qwen2-tokenizer"
        if (tok_dir / "vocab.json").is_file():
            options_list.append(f"tokenizer={tok_dir}")
    if not any(o.startswith(("preset=", "checkpoint=")) for o in options_list):
        def_preset = ROOT_DIR / "presets" / "default.txt"
        if def_preset.is_file():
            options_list.insert(0, f"preset={def_preset}")

    tmp_root = child_env.get("TEMP") or child_env.get("TMP") or tempfile.gettempdir()
    Path(tmp_root).mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix=f"tela_x2_{os.getpid()}_", dir=tmp_root))

    try:
        # ------------------------------------------------------------------
        # Stage 1: Mode 2 — Optional B32 Reference Detail Enhancement
        # ------------------------------------------------------------------
        eff_sheets = list(cfg["sheets"])
        eff_first = cfg["first_frame"]
        eff_last = cfg["last_frame"]

        if cfg["x2_detail_ref"]:
            if eff_sheets or eff_first is not None or eff_last is not None:
                print(f"[tela-x2] Stage 1: B32 detail enhancement (strength={cfg['x2_detail_strength']:g})", flush=True)
            for idx, (spath, smp) in enumerate(eff_sheets):
                if not spath.is_file():
                    raise FileNotFoundError(f"Reference image not found: {spath}")
                dst = work_dir / f"b32_sheet_{idx}.png"
                _enhance_ref_image(
                    spath,
                    dst,
                    x2_python=x2_python,
                    comfyui_dir=comfyui_dir,
                    x2_vae=x2_vae,
                    strength=cfg["x2_detail_strength"],
                    env=child_env,
                )
                eff_sheets[idx] = (dst, smp)
            if eff_first is not None:
                if not eff_first.is_file():
                    raise FileNotFoundError(f"First frame not found: {eff_first}")
                dst_ff = work_dir / "b32_first_frame.png"
                _enhance_ref_image(
                    eff_first,
                    dst_ff,
                    x2_python=x2_python,
                    comfyui_dir=comfyui_dir,
                    x2_vae=x2_vae,
                    strength=cfg["x2_detail_strength"],
                    env=child_env,
                )
                eff_first = dst_ff
            if eff_last is not None:
                if not eff_last.is_file():
                    raise FileNotFoundError(f"Last frame not found: {eff_last}")
                dst_lf = work_dir / "b32_last_frame.png"
                _enhance_ref_image(
                    eff_last,
                    dst_lf,
                    x2_python=x2_python,
                    comfyui_dir=comfyui_dir,
                    x2_vae=x2_vae,
                    strength=cfg["x2_detail_strength"],
                    env=child_env,
                )
                eff_last = dst_lf

        if eff_first is not None:
            options_list.append(f"first-frame={eff_first}")
        if eff_last is not None:
            options_list.append(f"last-frame={eff_last}")

        # ------------------------------------------------------------------
        # Stage 2: bin/h3.dll DiT Render -> Host Float32 Latent + Audio
        # ------------------------------------------------------------------
        keepalive = []

        opt_bytes = [o.encode("utf-8") for o in options_list]
        keepalive.append(opt_bytes)
        opt_arr = (c_char_p * len(opt_bytes))(*opt_bytes)
        keepalive.append(opt_arr)

        last_stage = [-1]
        last_step = [-1]

        @H3_PROGRESS_CB
        def _on_progress(_ctx, ev_ptr):
            if not ev_ptr:
                return
            ev = ev_ptr.contents
            if ev.stage != last_stage[0]:
                last_stage[0] = ev.stage
                if ev.stage == H3_STAGE_ENCODE_START:
                    print("[tela-x2] Stage 2: encoding conditioning ...", flush=True)
                elif ev.stage == H3_STAGE_SAMPLE_START:
                    print(f"[tela-x2] Stage 2: DiT sampling ({ev.width}x{ev.height}, {ev.frames}f -> X2 {ev.width*2}x{ev.height*2}) ...", flush=True)
                elif ev.stage == H3_STAGE_DECODE_START:
                    print("[tela-x2] Stage 2: extracting latent / audio from DiT ...", flush=True)
            if ev.stage == H3_STAGE_STEP_X0 and ev.step != last_step[0]:
                last_step[0] = ev.step
                print(f"[tela-x2]   DiT step {ev.step + 1}/{ev.steps} ({ev.stage_ms:.0f} ms)", flush=True)

        print(f"[tela-x2] opening bin/h3.dll (options={len(opt_bytes)}) ...", flush=True)
        engine = dll.h3_open_ex(opt_arr, len(opt_bytes), _on_progress, None)
        if not engine:
            err = dll.h3_error(None)
            raise RuntimeError(f"h3_open_ex failed: {err.decode('utf-8', errors='replace') if err else 'unknown error'}")

        lat_np = None
        audio_np = None
        audio_rate = 32000

        try:
            inp = H3Inputs()
            prompt_b = cfg["prompt"].encode("utf-8")
            keepalive.append(prompt_b)
            inp.prompt = prompt_b
            if cfg["prompt_neg"]:
                pneg_b = cfg["prompt_neg"].encode("utf-8")
                keepalive.append(pneg_b)
                inp.prompt_neg = pneg_b
            inp.cfg_scale = float(cfg["cfg_scale"])

            out_path: Path = cfg["out_path"]
            is_explicit_img = out_path.suffix.lower() in IMAGE_EXTS
            eff_frames = 1 if (cfg["frames"] == 0 and is_explicit_img) else int(cfg["frames"])
            inp.width = int(cfg["width"])
            inp.height = int(cfg["height"])
            inp.frames = eff_frames
            inp.seed = int(cfg["seed"])

            # Load sheet pictures
            if eff_sheets:
                pic_arr = (H3Picture * len(eff_sheets))()
                keepalive.append(pic_arr)
                for idx, (spath, smp) in enumerate(eff_sheets):
                    if not spath.is_file():
                        raise FileNotFoundError(f"Reference image not found: {spath}")
                    im = Image.open(str(spath)).convert("RGB")
                    arr = np.ascontiguousarray(np.asarray(im, dtype=np.uint8))
                    keepalive.append(arr)
                    ptr = arr.ctypes.data_as(POINTER(c_uint8))
                    pic_arr[idx] = H3Picture(rgb=ptr, width=int(im.width), height=int(im.height), megapixels=float(smp), window_mask=0)
                inp.sheet = pic_arr[0].rgb
                inp.sheet_width = pic_arr[0].width
                inp.sheet_height = pic_arr[0].height
                inp.sheets = pic_arr
                inp.sheet_count = len(eff_sheets)

            # Load guide video(s)
            max_clip_frames = _round_up_frames(eff_frames) if eff_frames > 0 else 0
            guide_audios = []
            if cfg["guides"]:
                vid_arr = (H3Video * len(cfg["guides"]))()
                keepalive.append(vid_arr)
                for idx, (vpath, gmp) in enumerate(cfg["guides"]):
                    if not vpath.is_file():
                        raise FileNotFoundError(f"Guide video not found: {vpath}")
                    vframes, vcnt, vw, vh, vaud = _decode_video_frames_rgb24(vpath, max_frames=max_clip_frames)
                    keepalive.append(vframes)
                    if vaud is not None:
                        keepalive.append(vaud)
                        guide_audios.append(vaud)
                        aud_ptr = vaud.ctypes.data_as(POINTER(c_float))
                        aud_samples = int(vaud.size // 2)
                        aud_rate = 32000
                        aud_ch = 2
                    else:
                        aud_ptr = POINTER(c_float)()
                        aud_samples = aud_rate = aud_ch = 0
                    mp_val = float(gmp) if gmp else 0.0
                    vid_arr[idx] = H3Video(
                        rgb=vframes.ctypes.data_as(POINTER(c_uint8)),
                        frames=vcnt,
                        width=vw,
                        height=vh,
                        fps=24.0,
                        megapixels=mp_val,
                        audio=aud_ptr,
                        audio_samples=aud_samples,
                        audio_rate=aud_rate,
                        audio_channels=aud_ch,
                        window_mask=0,
                    )
                inp.guide = vid_arr[0].rgb
                inp.guide_frames = vid_arr[0].frames
                inp.guide_width = vid_arr[0].width
                inp.guide_height = vid_arr[0].height
                inp.guide_fps = 24.0
                inp.guides = vid_arr
                inp.guide_count = len(cfg["guides"])

            # Forced or custom soundtrack audio
            if cfg["audio_file"] is not None:
                if not cfg["audio_file"].is_file():
                    raise FileNotFoundError(f"Audio file not found: {cfg['audio_file']}")
                ext_pcm = _decode_audio_f32(cfg["audio_file"])
                if ext_pcm is not None and ext_pcm.size > 0:
                    keepalive.append(ext_pcm)
                    inp.audio = ext_pcm.ctypes.data_as(POINTER(c_float))
                    inp.audio_samples = int(ext_pcm.size // 2)
                    inp.audio_rate = 32000
                    inp.audio_channels = 2
            elif guide_audios and not any(o in ("audio=none", "audio=generate") for o in cfg["engine_options"]):
                g_pcm = guide_audios[0]
                inp.audio = g_pcm.ctypes.data_as(POINTER(c_float))
                inp.audio_samples = int(g_pcm.size // 2)
                inp.audio_rate = 32000
                inp.audio_channels = 2

            # Multimodal audio references
            if cfg["audio_refs"]:
                aref_list = []
                for apath in cfg["audio_refs"]:
                    if not apath.is_file():
                        raise FileNotFoundError(f"Audio ref not found: {apath}")
                    apcm = _decode_audio_f32(apath)
                    if apcm is not None and apcm.size > 0:
                        keepalive.append(apcm)
                        aref_list.append(apcm)
                if aref_list:
                    a_arr = (H3AudioRef * len(aref_list))()
                    keepalive.append(a_arr)
                    for idx, apcm in enumerate(aref_list):
                        a_arr[idx] = H3AudioRef(
                            pcm=apcm.ctypes.data_as(POINTER(c_float)),
                            samples=int(apcm.size // 2),
                            rate=32000,
                            channels=2,
                        )
                    inp.audio_refs = a_arr
                    inp.audio_ref_count = len(aref_list)

            out_s = H3Outputs()
            rc = dll.h3_render(engine, byref(inp), byref(out_s))
            if rc != 0:
                err = dll.h3_error(engine)
                raise RuntimeError(f"h3_render failed ({rc}): {err.decode('utf-8', errors='replace') if err else 'unknown error'}")

            spec = H3OutputSpec()
            if dll.h3_get_output_spec(engine, byref(spec)) != 0:
                raise RuntimeError("h3_get_output_spec failed")
            if not out_s.latent or out_s.latent_floats == 0:
                raise RuntimeError("h3_render returned empty latent buffer")

            expected_floats = int(spec.latent_c) * int(spec.latent_t) * int(spec.latent_h) * int(spec.latent_w)
            if int(out_s.latent_floats) != expected_floats:
                raise RuntimeError(f"Latent float count mismatch: got {out_s.latent_floats}, spec expects {expected_floats}")

            lat_flat = np.ctypeslib.as_array(out_s.latent, shape=(expected_floats,)).copy()
            lat_np = lat_flat.reshape(1, int(spec.latent_c), int(spec.latent_t), int(spec.latent_h), int(spec.latent_w))

            if out_s.audio and out_s.audio_samples > 0:
                audio_rate = int(out_s.audio_rate) if out_s.audio_rate > 0 else 32000
                audio_np = np.ctypeslib.as_array(out_s.audio, shape=(int(out_s.audio_samples) * 2,)).copy()

            print(
                f"[tela-x2] DiT complete: latent={list(lat_np.shape)} encode={out_s.encode_ms:.0f}ms dit={out_s.sample_ms:.0f}ms",
                flush=True,
            )
        finally:
            try:
                dll.h3_free_vram(engine)
            except Exception:
                pass
            try:
                dll.h3_close(engine)
            except Exception:
                pass

        # ------------------------------------------------------------------
        # Stage 3: Mode 1 — X2-Detail VAE 2x Decode
        # ------------------------------------------------------------------
        lat_file = work_dir / "dit_latent.safetensors"
        write_safetensors_f32(lat_file, {"video": lat_np})

        wav_file = ""
        if audio_np is not None and lat_np.shape[2] >= 2 and out_path.suffix.lower() not in IMAGE_EXTS:
            wav_p = work_dir / "dit_audio.wav"
            write_wav_f32(wav_p, audio_np, audio_rate, channels=2)
            wav_file = str(wav_p)

        dec_cmd = [
            str(x2_python),
            "-X", "utf8",
            str(WORKER_SCRIPT),
            "--mode", "decode",
            "--vae", str(x2_vae),
            "--latent", str(lat_file),
            "--out", str(out_path),
            "--fps", "24",
            "--crf", str(cfg["crf"]),
            "--pix-fmt", cfg["pix_fmt"],
            "--fp16-accum", str(cfg["x2_fp16_accum"]),
            "--ffmpeg", str(DEFAULT_FFMPEG),
            "--comfyui-dir", str(comfyui_dir),
        ]
        if wav_file:
            dec_cmd += ["--audio", wav_file]

        print(f"[tela-x2] Stage 3: decoding X2 VAE ({x2_vae.name}) ...", flush=True)
        proc = subprocess.Popen(
            dec_cmd,
            env=child_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        assert proc.stdout is not None
        for ln in proc.stdout:
            print(ln.rstrip("\r\n"), flush=True)
        rc = proc.wait()
        if rc != 0 or not out_path.is_file():
            raise RuntimeError(f"X2 VAE decode stage failed (exit {rc})")
        print(f"[tela-x2] DONE -> {out_path}", flush=True)
        return 0
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
