"""Local Mannequin Master pipeline (DASungta/mannequin-master adapted for Tela 2.0 / RTX 4090).

Converts any multi-shot film/video clip into a red/white(/blue) matte plaster
mannequin master on a seamless matte green screen using local `bin/tela.exe`
(`Ref2VA INT8 base_25`), plus BT.709-accurate `fix_red`, YOLO `precolor`
de-identification, RVM `swap_matrix` role-swap repair, `hard_cut` dissolve
conversion, shot/QA sheets, and downstream `v4fl_marked` 1/4 Ref-VAE + `LMS 1x`
animated/live-action previz rendering.

All temp files, caches, and weights stay strictly off `C:`.
"""

from __future__ import annotations

import argparse
from fractions import Fraction
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
VENDOR_DIR = ROOT / "tools" / "mannequin_master_vendor"
VENDOR_SCRIPTS = VENDOR_DIR / "scripts"
DEFAULT_TEMP_DIR = Path(r"V:\Tela_Cache\tmp")
DEFAULT_BIN_DIR = ROOT / "bin"
DEFAULT_MODELS_DIR = Path(r"M:\Models")
DEFAULT_TELA_MODELS = Path(r"V:\Tela_Models")
DEFAULT_MM_MODELS = DEFAULT_TELA_MODELS / "mannequin_master"
DEFAULT_COMFY_PY = Path(r"M:\ComfyUI-Easy-Install_9_work_1\ComfyUI-Easy-Install\python_embeded\python.exe")

REF2VA_CKPT = r"diffusion_models\H3\minimax_h3_ref2va_pruned_int8_convrot.safetensors"
FL2VA_CKPT = r"diffusion_models\H3\minimax_h3_fl2va_pruned_int8_convrot.safetensors"
FL2VA_TURBO_V4_OVERLAY = r"loras\minimax_h3_turbo_v4_step600_ema_fl2va_tela_overlay.safetensors"
FL2VA_TURBO_V4_LORA = r"loras\minimax_h3_turbo_v4_step600_ema_fl2va_tela.safetensors"
TEXT_ENC = r"text_encoders\H3\qwen3vl_32b_minimax_h3_int8_convrot.safetensors"
VIDEO_VAE = r"vae\H3\minimax_h3_video_vae_fp16.safetensors"
VIDEO_VAE_MT_FP16 = r"vae\minimax_h3_video_vae_mt_fp16.safetensors"
VIDEO_VAE_MT_ALT = r"vae\H3\minimax_h3_video_vae_mt_fp16.safetensors"
VIDEO_VAE_DEC_INT8 = r"vae\H3\int8\minimax_h3_video_vae_int8_convrot.safetensors"
AUDIO_VAE = r"vae\H3\minimax_h3_audio_vae_fp32.safetensors"

RVM_WEIGHTS = DEFAULT_MM_MODELS / "rvm_resnet50_fp32.torchscript"
YOLO_SEG_WEIGHTS = DEFAULT_MM_MODELS / "yolo11x-seg.pt"
YOLO_POSE_WEIGHTS = DEFAULT_MM_MODELS / "yolo11x-pose.pt"
GVHMR_DIR = DEFAULT_MM_MODELS / "GVHMR"
PYTORCH3D_SRC_DIR = DEFAULT_MM_MODELS / "pytorch3d_src"
SMPLX_NEUTRAL = GVHMR_DIR / "inputs" / "checkpoints" / "body_models" / "smplx" / "SMPLX_NEUTRAL.npz"

ACCURATE_SCALE = "flags=accurate_rnd+full_chroma_int+full_chroma_inp"
BT709_TAGS = ("-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv")


def _make_env(bin_dir: Path = DEFAULT_BIN_DIR) -> dict[str, str]:
    DEFAULT_TEMP_DIR.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.update({
        "TEMP": str(DEFAULT_TEMP_DIR),
        "TMP": str(DEFAULT_TEMP_DIR),
        "TMPDIR": str(DEFAULT_TEMP_DIR),
        "TELA_MODELS": str(DEFAULT_TELA_MODELS),
        "TELA_CACHE": r"V:\Tela_Cache",
        "TELA_VRAM_BUDGET": env.get("TELA_VRAM_BUDGET") or "18gb",
        "TELA_GPU_LIMIT": env.get("TELA_GPU_LIMIT") or "80",
        "PYTHONUTF8": "1",
    })
    env.pop("CUDA_VISIBLE_DEVICES", None)
    # Prepend bundled bin/ so vendor scripts calling bare `ffmpeg`/`ffprobe` find them.
    env["PATH"] = str(bin_dir) + os.pathsep + env.get("PATH", "")
    return env


def _resolve_model(rel: str, models_dir: Path = DEFAULT_MODELS_DIR, tela_models: Path = DEFAULT_TELA_MODELS) -> Path | None:
    for root in (tela_models, models_dir):
        cand = root / rel
        if cand.is_file():
            return cand
    return None


def _resolve_video_decoder(models_dir: Path = DEFAULT_MODELS_DIR, tela_models: Path = DEFAULT_TELA_MODELS) -> tuple[Path, str]:
    for rel in (VIDEO_VAE_MT_FP16, VIDEO_VAE_MT_ALT):
        p = _resolve_model(rel, models_dir, tela_models)
        if p is not None:
            return p, "fp16"
    p_int8 = _resolve_model(VIDEO_VAE_DEC_INT8, models_dir, tela_models)
    if p_int8 is not None:
        return p_int8, "int8:bf16"
    p_fp16 = _resolve_model(VIDEO_VAE, models_dir, tela_models)
    if p_fp16 is None:
        raise FileNotFoundError("Missing Video VAE decoder weights.")
    return p_fp16, "fp16"


def check_mannequin_master_health(
    *,
    bin_dir: Path = DEFAULT_BIN_DIR,
    models_dir: Path = DEFAULT_MODELS_DIR,
    tela_models: Path = DEFAULT_TELA_MODELS,
    comfy_py: Path = DEFAULT_COMFY_PY,
) -> dict[str, Any]:
    core_missing: list[str] = []
    for exe in ("tela.exe", "ffmpeg.exe", "ffprobe.exe"):
        if not (bin_dir / exe).is_file():
            core_missing.append(str(bin_dir / exe))
    for rel in (REF2VA_CKPT, TEXT_ENC, VIDEO_VAE, AUDIO_VAE):
        if _resolve_model(rel, models_dir, tela_models) is None:
            core_missing.append(rel)
    if not (VENDOR_SCRIPTS / "hard_cut.py").is_file():
        core_missing.append(str(VENDOR_SCRIPTS / "hard_cut.py"))

    previz_missing: list[str] = []
    for rel in (FL2VA_CKPT, FL2VA_TURBO_V4_OVERLAY, FL2VA_TURBO_V4_LORA):
        if _resolve_model(rel, models_dir, tela_models) is None:
            previz_missing.append(rel)

    post_missing: list[str] = []
    if not comfy_py.is_file():
        post_missing.append(str(comfy_py))
    else:
        chk = subprocess.run(
            [str(comfy_py), "-B", "-c", "import ultralytics, cv2, torch"],
            capture_output=True, text=True,
        )
        if chk.returncode != 0:
            post_missing.append("ultralytics (in ComfyUI python)")
    for wp in (RVM_WEIGHTS, YOLO_SEG_WEIGHTS, YOLO_POSE_WEIGHTS):
        if not wp.is_file():
            post_missing.append(str(wp))

    mocap_missing: list[str] = []
    if not (GVHMR_DIR / ".git").exists():
        mocap_missing.append(str(GVHMR_DIR))
    if not (PYTORCH3D_SRC_DIR / "pytorch3d" / "transforms").is_dir():
        mocap_missing.append(str(PYTORCH3D_SRC_DIR / "pytorch3d" / "transforms"))
    if not SMPLX_NEUTRAL.is_file():
        mocap_missing.append(str(SMPLX_NEUTRAL) + " (manual registration required at smpl-x.is.tue.mpg.de)")
    if not Path(r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe").is_file():
        mocap_missing.append("Blender 5.2")

    return {
        "ok": not core_missing,
        "core_ready": not core_missing,
        "core_missing": core_missing,
        "previz_ready": not (core_missing or previz_missing),
        "previz_missing": previz_missing,
        "precolor_and_swap_ready": not post_missing,
        "precolor_and_swap_missing": post_missing,
        "mocap_ready": not mocap_missing,
        "mocap_missing": mocap_missing,
        "mocap_license": "non-commercial only (GVHMR + SMPL-X)",
        "vendor_dir": str(VENDOR_DIR),
        "models_dir": str(DEFAULT_MM_MODELS),
    }


def probe_video(path: Path, ffprobe: Path = DEFAULT_BIN_DIR / "ffprobe.exe") -> dict[str, Any]:
    proc = subprocess.run(
        [
            str(ffprobe), "-v", "error",
            "-show_entries", "format=duration",
            "-show_entries", "stream=codec_type,width,height,r_frame_rate,nb_frames,nb_read_frames",
            "-count_frames", "-of", "json", str(path),
        ],
        capture_output=True, text=True, check=True, encoding="utf-8", errors="replace",
    )
    doc = json.loads(proc.stdout)
    vstream = next((s for s in doc.get("streams", []) if s.get("codec_type") == "video"), None)
    astream = next((s for s in doc.get("streams", []) if s.get("codec_type") == "audio"), None)
    if vstream is None:
        raise ValueError(f"No video stream in {path}")
    fps_s = str(vstream.get("r_frame_rate") or "24/1")
    fps_f = float(Fraction(fps_s))
    nf = int(vstream.get("nb_read_frames") or vstream.get("nb_frames") or 0)
    dur = float((doc.get("format") or {}).get("duration") or (nf / max(fps_f, 1e-6)))
    return {
        "width": int(vstream["width"]),
        "height": int(vstream["height"]),
        "r_frame_rate": fps_s,
        "fps": fps_f,
        "frames": nf,
        "duration": dur,
        "has_audio": astream is not None,
    }


def _align_size(w: int, h: int, step: int = 32) -> tuple[int, int]:
    return max(256, (int(w) // step) * step), max(256, (int(h) // step) * step)


def _quarter_guide_size(w: int, h: int) -> tuple[int, int]:
    return max(16, (int(w) // 4) // 16 * 16), max(16, (int(h) // 4) // 16 * 16)


def padded_frames(frame_count: int) -> int:
    """Round pixel frame count up to the causal H3 VAE 5 + 17*k grid (min 5 for video guides)."""
    n = int(frame_count)
    if n < 1:
        raise ValueError(f"Frame count must be >= 1 (got {frame_count!r})")
    return 5 + 17 * max(0, (n - 5 + 16) // 17)


def _build_guide_vf(tw: int, th: int, orig_frames: int, pad_frames: int) -> str:
    vf = f"scale={tw}:{th}:{ACCURATE_SCALE}"
    extra = int(pad_frames) - int(orig_frames)
    if extra > 0:
        vf += f",tpad=stop_mode=clone:stop={extra}"
    return vf


def _parse_size(spec: str, fallback_w: int, fallback_h: int) -> tuple[int, int]:
    s = (spec or "").strip().lower()
    if not s or s == "auto":
        return _align_size(fallback_w, fallback_h, 32)
    m = re.match(r"^(\d+)x(\d+)$", s)
    if not m:
        raise ValueError(f"Invalid size {spec!r}; expected WxH or 'auto'.")
    return _align_size(int(m.group(1)), int(m.group(2)), 32)


def _drawtext_font() -> str:
    win_font = Path(r"C:\Windows\Fonts\consola.ttf")
    if win_font.is_file():
        return str(win_font).replace("\\", "/").replace(":", r"\:")
    return ""


def _label_filter(text_expr: str, fontsize: int = 16) -> str:
    font = _drawtext_font()
    fpart = f"fontfile='{font}':" if font else ""
    return f"drawtext={fpart}text='{text_expr}':x=6:y=6:fontsize={fontsize}:fontcolor=white:box=1:boxcolor=black@0.6"


def detect_cuts(
    src_mp4: Path,
    out_dir: Path,
    *,
    threshold: float = 6.0,
    sheet_fps: float = 2.0,
    bin_dir: Path = DEFAULT_BIN_DIR,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg = bin_dir / "ffmpeg.exe"
    ffprobe = bin_dir / "ffprobe.exe"
    info = probe_video(src_mp4, ffprobe)
    proc = subprocess.run(
        [str(ffmpeg), "-hide_banner", "-nostats", "-i", str(src_mp4), "-vf", f"scdet=threshold={threshold}", "-an", "-f", "null", "-"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", env=_make_env(bin_dir),
    )
    cuts: list[dict[str, Any]] = []
    for m in re.finditer(r"lavfi\.scd\.score:\s*([0-9.]+),\s*lavfi\.scd\.time:\s*([0-9.]+)", proc.stderr or ""):
        score = float(m.group(1))
        t_sec = float(m.group(2))
        frame = int(round(t_sec * info["fps"]))
        cuts.append({"sec": round(t_sec, 3), "frame": frame, "score": round(score, 2)})

    cols = 6
    n_tiles = max(1, int(round(info["duration"] * sheet_fps)))
    rows = (n_tiles + cols - 1) // cols
    sheet_jpg = out_dir / f"cuts_sheet_{sheet_fps:g}fps.jpg"
    lbl_expr = r"%{pts\:flt}s f%{n}"
    vf = f"fps={sheet_fps},scale=360:-2,{_label_filter(lbl_expr, 15)},tile={cols}x{rows}:padding=3:margin=3"
    subprocess.run(
        [str(ffmpeg), "-hide_banner", "-v", "error", "-y", "-i", str(src_mp4), "-vf", vf, "-frames:v", "1", str(sheet_jpg)],
        check=True, env=_make_env(bin_dir),
    )
    rep = {"input": str(src_mp4), "info": info, "threshold": threshold, "cuts": cuts, "sheet_jpg": str(sheet_jpg)}
    (out_dir / "cuts.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    return rep


def fix_red_bt709(
    src_mp4: Path,
    out_path: Path,
    *,
    hue: float = -12.0,
    sat: float = 0.25,
    frames: int = 0,
    preview_sec: float | None = None,
    bin_dir: Path = DEFAULT_BIN_DIR,
) -> Path:
    """Windows-native BT.709-accurate port of mannequin-master `fix_red.sh`."""
    ffmpeg = bin_dir / "ffmpeg.exe"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    to_rgb = f"scale=in_color_matrix=bt709:out_range=pc:{ACCURATE_SCALE},format=gbrp"
    fix = f"huesaturation=hue={hue}:saturation={sat}:colors=r:strength=3"
    to_yuv = f"scale=out_color_matrix=bt709:out_range=tv:{ACCURATE_SCALE},format=yuv420p"
    if preview_sec is not None:
        png = out_path.with_suffix(".png")
        subprocess.run([
            str(ffmpeg), "-hide_banner", "-v", "error", "-y",
            "-ss", str(preview_sec), "-i", str(src_mp4), "-frames:v", "1",
            "-filter_complex", f"[0:v]{to_rgb},split[a][b];[b]{fix}[c];[a][c]hstack,scale=iw/2:-2",
            str(png),
        ], check=True, env=_make_env(bin_dir))
        return png
    cmd = [str(ffmpeg), "-hide_banner", "-v", "error", "-y", "-i", str(src_mp4), "-an", "-vf", f"{to_rgb},{fix},{to_yuv}"]
    if frames > 0:
        cmd.extend(["-frames:v", str(frames)])
    cmd.extend(["-c:v", "libx264", "-preset", "slow", "-crf", "14", *BT709_TAGS, "-movflags", "+faststart", str(out_path)])
    subprocess.run(cmd, check=True, env=_make_env(bin_dir))
    return out_path


def mux_audio_no_shortest(
    video_mp4: Path,
    audio_src: Path,
    out_mp4: Path,
    *,
    trim_frames: int = 0,
    bin_dir: Path = DEFAULT_BIN_DIR,
) -> Path:
    """Mux original AAC/audio stream onto generated video WITHOUT `-shortest`."""
    ffmpeg = bin_dir / "ffmpeg.exe"
    ffprobe = bin_dir / "ffprobe.exe"
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    info = probe_video(audio_src, ffprobe)
    if not info["has_audio"]:
        if trim_frames > 0:
            subprocess.run([
                str(ffmpeg), "-hide_banner", "-v", "error", "-y", "-i", str(video_mp4),
                "-frames:v", str(trim_frames), "-c:v", "libx264", "-crf", "14", "-preset", "medium",
                "-pix_fmt", "yuv420p", *BT709_TAGS, "-an", "-movflags", "+faststart", str(out_mp4),
            ], check=True, env=_make_env(bin_dir))
        else:
            shutil.copy2(video_mp4, out_mp4)
        return out_mp4

    v_in = video_mp4
    tmp_trim: Path | None = None
    if trim_frames > 0:
        tmp_trim = DEFAULT_TEMP_DIR / f"mm_trim_{video_mp4.stem}_{os.getpid()}.mp4"
        DEFAULT_TEMP_DIR.mkdir(parents=True, exist_ok=True)
        subprocess.run([
            str(ffmpeg), "-hide_banner", "-v", "error", "-y", "-i", str(video_mp4),
            "-frames:v", str(trim_frames), "-c:v", "libx264", "-crf", "14", "-preset", "medium",
            "-pix_fmt", "yuv420p", *BT709_TAGS, "-an", str(tmp_trim),
        ], check=True, env=_make_env(bin_dir))
        v_in = tmp_trim
    try:
        subprocess.run([
            str(ffmpeg), "-hide_banner", "-v", "error", "-y",
            "-i", str(v_in), "-i", str(audio_src),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
            str(out_mp4),
        ], check=True, env=_make_env(bin_dir))
    finally:
        if tmp_trim is not None and tmp_trim.exists():
            tmp_trim.unlink()
    return out_mp4


def build_compare_sheet(
    ref_mp4: Path,
    gen_mp4: Path,
    out_jpg: Path,
    *,
    start_sec: float = 0.0,
    duration_sec: float = 0.0,
    fps: float = 2.0,
    cols: int = 6,
    bin_dir: Path = DEFAULT_BIN_DIR,
) -> Path:
    ffmpeg = bin_dir / "ffmpeg.exe"
    ffprobe = bin_dir / "ffprobe.exe"
    ia = probe_video(ref_mp4, ffprobe)
    ib = probe_video(gen_mp4, ffprobe)
    dur = duration_sec if duration_sec > 0 else max(0.2, min(ia["duration"], ib["duration"]) - start_sec)
    n = max(1, int(round(dur * fps)))
    rows = (n + cols - 1) // cols
    if ib["height"] > ib["width"]:
        pre, stack = "scale=-2:360", "hstack"
    else:
        pre, stack = "scale=360:-2", "vstack"
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    lbl_expr = r"%{pts\:hms\:" + str(start_sec) + "}"
    fc = (
        f"[0:v]fps={fps},{pre},setsar=1[a];[1:v]fps={fps},{pre},setsar=1[b];"
        f"[a][b]{stack}=shortest=1,{_label_filter(lbl_expr, 14)},"
        f"tile={cols}x{rows}:padding=4:margin=4:color=0x202020"
    )
    subprocess.run([
        str(ffmpeg), "-hide_banner", "-v", "error", "-y",
        "-ss", str(start_sec), "-t", f"{dur:.3f}", "-i", str(ref_mp4),
        "-ss", str(start_sec), "-t", f"{dur:.3f}", "-i", str(gen_mp4),
        "-filter_complex", fc, "-frames:v", "1", str(out_jpg),
    ], check=True, env=_make_env(bin_dir))
    return out_jpg


def build_compare_stack_mp4(
    videos: list[Path],
    out_mp4: Path,
    *,
    audio_src: Path | None = None,
    layout: str = "auto",
    width: int = 960,
    height: int = 540,
    bin_dir: Path = DEFAULT_BIN_DIR,
) -> Path:
    ffmpeg = bin_dir / "ffmpeg.exe"
    ffprobe = bin_dir / "ffprobe.exe"
    infos = [probe_video(v, ffprobe) for v in videos]
    fps_s = infos[-1]["r_frame_rate"]
    max_dur = max(i["duration"] for i in infos)
    if layout == "auto":
        layout = "h" if infos[-1]["height"] > infos[-1]["width"] or len(videos) >= 3 else "v"
    if layout == "h":
        scale, stack = f"scale=-2:{height}", "hstack"
    else:
        scale, stack = f"scale={width}:-2", "vstack"

    cmd: list[str] = [str(ffmpeg), "-hide_banner", "-v", "error", "-y"]
    fc_parts: list[str] = []
    labels: list[str] = []
    for idx, v in enumerate(videos):
        cmd.extend(["-i", str(v)])
        fc_parts.append(f"[{idx}:v]{scale},setsar=1,fps={fps_s},setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration=30[v{idx}]")
        labels.append(f"[v{idx}]")
    fc_parts.append(f"{''.join(labels)}{stack}=inputs={len(videos)},format=yuv420p[v]")
    if audio_src is not None and probe_video(audio_src, ffprobe)["has_audio"]:
        cmd.extend(["-i", str(audio_src)])
        amap = ["-map", f"{len(videos)}:a:0", "-c:a", "aac", "-b:a", "192k", "-af", "apad"]
    else:
        amap = ["-an"]
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd.extend([
        "-filter_complex", ";".join(fc_parts),
        "-map", "[v]", *amap,
        "-c:v", "libx264", "-crf", "18", "-t", f"{max_dur:.3f}", *BT709_TAGS, "-movflags", "+faststart", str(out_mp4),
    ])
    subprocess.run(cmd, check=True, env=_make_env(bin_dir))
    return out_mp4


def run_precolor_vendor(
    src_mp4: Path,
    out_mp4: Path,
    *,
    mode: str = "face",
    cuts: str = "",
    pose_sizes: str = "640,960,1280",
    cache_pkl: Path | None = None,
    bin_dir: Path = DEFAULT_BIN_DIR,
) -> Path:
    cmd = [
        str(DEFAULT_COMFY_PY), "-B", "-u", "-X", "utf8", str(VENDOR_SCRIPTS / "precolor.py"),
        str(src_mp4), str(out_mp4),
        "--mode", mode,
        "--seg-model", str(YOLO_SEG_WEIGHTS),
        "--pose-model", str(YOLO_POSE_WEIGHTS),
        "--pose-sizes", pose_sizes,
    ]
    if cuts:
        cmd.extend(["--cuts", cuts])
    if cache_pkl is not None:
        cmd.extend(["--cache", str(cache_pkl)])
    subprocess.run(cmd, check=True, env=_make_env(bin_dir))
    return out_mp4


def run_swap_roles_vendor(
    src_mp4: Path,
    out_mp4: Path,
    *,
    ranges: list[str],
    downsample: float = 0.5,
    bin_dir: Path = DEFAULT_BIN_DIR,
) -> Path:
    cmd = [
        str(DEFAULT_COMFY_PY), "-B", "-u", "-X", "utf8", str(VENDOR_SCRIPTS / "swap_matrix.py"),
        str(src_mp4), str(out_mp4),
        "--rvm", str(RVM_WEIGHTS),
        "--downsample", str(downsample),
    ]
    for rg in ranges:
        cmd.extend(["--ranges", rg])
    subprocess.run(cmd, check=True, env=_make_env(bin_dir))
    return out_mp4


def _run_tela_and_stream(cmd: list[str], env: dict[str, str]) -> list[str]:
    print("[mannequin_master] CMD:", " ".join(cmd), flush=True)
    proc = subprocess.Popen(
        cmd, cwd=str(ROOT), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace",
    )
    assert proc.stdout is not None
    lines: list[str] = []
    for line in proc.stdout:
        print(line, end="", flush=True)
        lines.append(line.rstrip("\n"))
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"tela.exe failed with exit code {rc}")
    return lines


def _extract_perf_line(lines: list[str]) -> str:
    for ln in reversed(lines):
        if "[tela:perf]" in ln:
            return ln
    return ""


def _build_default_mannequin_prompt(color_scheme: str, duration_s: float) -> str:
    roles = (
        "one subject as a solid bright fire-engine red matte plaster mannequin, "
        "a second subject as a solid pure white matte plaster mannequin, "
        "and a third subject as a solid pure cobalt blue matte plaster mannequin"
        if color_scheme == "red_white_blue"
        else "the primary subject as a solid bright fire-engine red matte plaster mannequin "
        "and all other subjects as solid pure white matte plaster mannequins"
    )
    return (
        f"Video 1 is the only motion source. Re-render Video 1 frame by frame for {duration_s:.2f} seconds: "
        "keep its exact motion, blocking, framing, camera angles, gaze direction, mouth timing, and every hard edit cut. "
        f"Turn the people in Video 1 into smooth bald 3D matte plaster/clay mannequins ({roles}), "
        "wearing plain matte crewneck short-sleeve T-shirts, straight trousers, and flat shoes in the same solid color as their body. "
        "Eyes and gaze specification (critical): every mannequin has sculpted 3D eyes with pure solid white sclera, clearly visible dark charcoal irises and sharp round pupils, and a crisp upper eyelid line. "
        "Except during natural blinks in Video 1, keep eyes open, lively, and tracking the exact eye gaze direction and eye turns from Video 1 frame by frame. "
        "Never draw blank solid white glowing eyes, never draw empty hollow black eye sockets, and never remove the pupils. When speaking, the mouth interior is solid matte plaster. "
        "Remove all original hair, eyeglasses, real skin, realistic clothing, set, walls, smoke clutter, and corner logos/badges. "
        "Replace the entire background with a seamless, flat, evenly lit matte chroma key green screen (#00B140) with gentle studio diffuse lighting and subtle ambient occlusion."
    )


def render_mannequin_master(
    src_mp4: Path,
    out_mp4: Path,
    *,
    prompt_file: Path | None = None,
    prompt_text: str = "",
    prompt_neg: str = "",
    prompt_neg_file: Path | None = None,
    color_scheme: str = "red_white",
    size: str = "auto",
    precolor_mode: str = "off",
    auto_fix_red: bool = False,
    fix_red_hue: float = -12.0,
    fix_red_sat: float = 0.25,
    swap_ranges: list[str] | None = None,
    seed: int = 202623,
    steps: int = 25,
    shift: str = "6/6",
    cfg: float = 1.0,
    keep_audio: bool = True,
    work_dir: Path | None = None,
    bin_dir: Path = DEFAULT_BIN_DIR,
    models_dir: Path = DEFAULT_MODELS_DIR,
    tela_models: Path = DEFAULT_TELA_MODELS,
    dry_run: bool = False,
) -> dict[str, Any]:
    info = probe_video(src_mp4, bin_dir / "ffprobe.exe")
    orig_frames = int(info["frames"])
    pad_frames = padded_frames(orig_frames)
    tw, th = _parse_size(size, info["width"], info["height"])
    guide_vf = _build_guide_vf(tw, th, orig_frames, pad_frames)
    wdir = work_dir or (DEFAULT_TEMP_DIR / f"mm_render_{out_mp4.stem}")
    wdir.mkdir(parents=True, exist_ok=True)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    guide_in = src_mp4
    if precolor_mode == "face":
        guide_in = wdir / "input_face_blurred.mp4"
        if not dry_run:
            run_precolor_vendor(src_mp4, guide_in, mode="face", bin_dir=bin_dir)

    if prompt_file is not None and prompt_file.is_file():
        prompt = prompt_file.read_text(encoding="utf-8").strip()
    elif prompt_text.strip():
        prompt = prompt_text.strip()
    else:
        prompt = _build_default_mannequin_prompt(color_scheme, info["duration"])
    pf = wdir / "mannequin_prompt.txt"
    pf.write_text(prompt + "\n", encoding="utf-8")

    # Strip audio and clone-pad the tail onto the H3 5 + 17*k grid so geometry.cpp never clips guide_frames down.
    guide_silent = wdir / "guide_silent.mp4"
    if not dry_run:
        subprocess.run([
            str(bin_dir / "ffmpeg.exe"), "-hide_banner", "-v", "error", "-y",
            "-i", str(guide_in), "-vf", guide_vf,
            "-an", "-c:v", "libx264", "-crf", "14", "-preset", "medium",
            "-pix_fmt", "yuv420p", *BT709_TAGS, str(guide_silent),
        ], check=True, env=_make_env(bin_dir))

    ref2va = _resolve_model(REF2VA_CKPT, models_dir, tela_models)
    tenc = _resolve_model(TEXT_ENC, models_dir, tela_models)
    vvae = _resolve_model(VIDEO_VAE, models_dir, tela_models)
    avae = _resolve_model(AUDIO_VAE, models_dir, tela_models)
    dec_vae, dec_quant = _resolve_video_decoder(models_dir, tela_models)
    assert ref2va and tenc and vvae and avae

    raw_mp4 = out_mp4.with_name(out_mp4.stem + "_raw.mp4")
    cmd = [
        str(bin_dir / "tela.exe"), "render",
        "--models", str(models_dir),
        "--checkpoint", str(ref2va),
        "--text-encoder", str(tenc),
        "--video-vae", str(vvae),
        "--video-vae-decode", str(dec_vae),
        "--audio-vae", str(avae),
        "--device", "0",
        "--quant", "dit=int8", "--quant", "text=int8",
        "--quant", f"vae-video-dec={dec_quant}", "--quant", "vae-video-enc=fp16",
        "--ref", str(guide_silent),
        "--audio", "none",
        "--size", f"{tw}x{th}", "--frames", str(pad_frames),
        "--window-frames", "0",
        "--sampler", "euler", "--steps", str(steps), "--shift", shift, "--cfg", f"{cfg:g}",
        "--spark", "off", "--ref-tokens", "full",
        "--seed", str(seed),
        "--prompt", f"@{pf}",
        "--preview", "off", "--metadata", "none",
        "-o", str(raw_mp4),
    ]
    neg_txt = ""
    if prompt_neg_file is not None and prompt_neg_file.is_file():
        neg_txt = prompt_neg_file.read_text(encoding="utf-8").strip()
    elif prompt_neg.strip():
        neg_txt = prompt_neg.strip()
    if neg_txt:
        nf = wdir / "mannequin_prompt_neg.txt"
        nf.write_text(neg_txt + "\n", encoding="utf-8")
        cmd.extend(["--prompt-neg", f"@{nf}"])

    print("========== PRE-FLIGHT SUMMARY (Mannequin Master Pass 1) ==========", flush=True)
    print(f"  Input: {src_mp4.name} ({info['width']}x{info['height']}, {orig_frames}f -> H3 grid {pad_frames}f @ {info['fps']:.3f} fps)", flush=True)
    print(f"  Output: {out_mp4.name} ({tw}x{th}) | color_scheme={color_scheme} | precolor={precolor_mode}", flush=True)
    print(f"  Engine: Ref2VA INT8 base_25 | steps={steps} | euler | shift={shift} | cfg={cfg:g} | Spark=OFF | CodecOPSD=full", flush=True)
    print(f"  Decoder: {dec_vae.name} ({dec_quant}) | Auto fix_red={auto_fix_red} (hue={fix_red_hue}, sat={fix_red_sat})", flush=True)
    print(f"  Audio: {'mux original (no -shortest)' if keep_audio else 'off'}", flush=True)
    print("==================================================================", flush=True)

    if dry_run:
        return {
            "dry_run": True,
            "cmd": cmd,
            "size": f"{tw}x{th}",
            "frames": orig_frames,
            "padded_frames": pad_frames,
            "guide_vf": guide_vf,
            "prompt_file": str(pf),
        }

    env = _make_env(bin_dir)
    t0 = time.perf_counter()
    lines = _run_tela_and_stream(cmd, env)
    elapsed = time.perf_counter() - t0
    perf_line = _extract_perf_line(lines)

    cur_mp4 = raw_mp4
    if swap_ranges:
        swapped = wdir / "mannequin_swapped.mp4"
        run_swap_roles_vendor(cur_mp4, swapped, ranges=swap_ranges, bin_dir=bin_dir)
        cur_mp4 = swapped

    if auto_fix_red:
        fixed = wdir / "mannequin_redfixed.mp4"
        fix_red_bt709(cur_mp4, fixed, hue=fix_red_hue, sat=fix_red_sat, frames=orig_frames, bin_dir=bin_dir)
        cur_mp4 = fixed
        trim_n = 0
    else:
        trim_n = orig_frames

    if keep_audio:
        mux_audio_no_shortest(cur_mp4, src_mp4, out_mp4, trim_frames=trim_n, bin_dir=bin_dir)
    elif trim_n > 0:
        mux_audio_no_shortest(cur_mp4, cur_mp4, out_mp4, trim_frames=trim_n, bin_dir=bin_dir)
    else:
        shutil.copy2(cur_mp4, out_mp4)

    cmp_jpg = out_mp4.with_name(out_mp4.stem + "_compare.jpg")
    cmp_mp4 = out_mp4.with_name(out_mp4.stem + "_compare_stack.mp4")
    build_compare_sheet(src_mp4, out_mp4, cmp_jpg, fps=2.0, cols=5, bin_dir=bin_dir)
    build_compare_stack_mp4([src_mp4, out_mp4], cmp_mp4, audio_src=src_mp4 if keep_audio else None, bin_dir=bin_dir)

    rep = {
        "stage": "mannequin_master",
        "input": str(src_mp4),
        "output": str(out_mp4),
        "raw_video": str(raw_mp4),
        "compare_jpg": str(cmp_jpg),
        "compare_mp4": str(cmp_mp4),
        "size": f"{tw}x{th}",
        "frames": orig_frames,
        "padded_frames": pad_frames,
        "color_scheme": color_scheme,
        "precolor_mode": precolor_mode,
        "auto_fix_red": auto_fix_red,
        "elapsed_s": round(elapsed, 2),
        "perf": perf_line,
        "prompt_file": str(pf),
    }
    out_mp4.with_suffix(".report.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    return rep


def render_mannequin_to_previz(
    mannequin_mp4: Path,
    out_mp4: Path,
    *,
    refs: list[Path],
    prompt_file: Path,
    orig_audio_src: Path | None = None,
    size: str = "1344x768",
    ref_size_mode: str = "max",
    lms_preset: str = "ours_taomate_ref",
    lms_prompt_preset: str = "author_photo",
    lms_prompt: str = "",
    lms_audio_mode: str = "auto",
    seed: int = 202624,
    work_dir: Path | None = None,
    bin_dir: Path = DEFAULT_BIN_DIR,
    models_dir: Path = DEFAULT_MODELS_DIR,
    tela_models: Path = DEFAULT_TELA_MODELS,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Pass 2 (v4fl_marked 1/4 Ref-VAE draft, FL2VA INT8 + Turbo v4) + Pass 3 (LMS Enhance 1x) + Audio Mux."""
    info = probe_video(mannequin_mp4, bin_dir / "ffprobe.exe")
    orig_frames = int(info["frames"])
    pad_frames = padded_frames(orig_frames)
    tw, th = _parse_size(size, info["width"], info["height"])
    gw, gh = _quarter_guide_size(tw, th)
    guide_vf = _build_guide_vf(gw, gh, orig_frames, pad_frames)
    guide_mp = round((gw * gh) / 1_048_576, 12)
    wdir = work_dir or (DEFAULT_TEMP_DIR / f"mm_previz_{out_mp4.stem}")
    wdir.mkdir(parents=True, exist_ok=True)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    guide_14 = wdir / f"guide_quarter_{gw}x{gh}.mp4"
    if not dry_run:
        subprocess.run([
            str(bin_dir / "ffmpeg.exe"), "-hide_banner", "-v", "error", "-y",
            "-i", str(mannequin_mp4), "-vf", guide_vf,
            "-an", "-c:v", "libx264", "-crf", "14", "-preset", "medium",
            "-pix_fmt", "yuv420p", *BT709_TAGS, str(guide_14),
        ], check=True, env=_make_env(bin_dir))

    fl2va = _resolve_model(FL2VA_CKPT, models_dir, tela_models)
    ov = _resolve_model(FL2VA_TURBO_V4_OVERLAY, models_dir, tela_models)
    lv4 = _resolve_model(FL2VA_TURBO_V4_LORA, models_dir, tela_models)
    tenc = _resolve_model(TEXT_ENC, models_dir, tela_models)
    vvae = _resolve_model(VIDEO_VAE, models_dir, tela_models)
    avae = _resolve_model(AUDIO_VAE, models_dir, tela_models)
    dec_vae, dec_quant = _resolve_video_decoder(models_dir, tela_models)
    assert fl2va and ov and lv4 and tenc and vvae and avae

    ref_suffix = ":match" if ref_size_mode == "match" else (":max" if ref_size_mode == "max" else f":{ref_size_mode}")
    draft_mp4 = out_mp4.with_name(out_mp4.stem + "_draft.mp4")
    draft_cmd = [
        str(bin_dir / "tela.exe"), "render",
        "--models", str(models_dir),
        "--checkpoint", str(fl2va),
        "--text-encoder", str(tenc),
        "--video-vae", str(vvae),
        "--video-vae-decode", str(dec_vae),
        "--audio-vae", str(avae),
        "--device", "0",
        "--quant", "dit=int8", "--quant", "text=int8",
        "--quant", f"vae-video-dec={dec_quant}", "--quant", "vae-video-enc=fp16",
        "--lora", f"{ov}:1:fold", "--lora", f"{lv4}:1:branch",
        "--ref", str(guide_14),
    ]
    for r in refs:
        draft_cmd.extend(["--ref", f"{r}{ref_suffix}"])
    draft_cmd.extend([
        "--audio", "none",
        "--size", f"{tw}x{th}", "--frames", str(pad_frames),
        "--window-frames", "0",
        "--sampler", "euler", "--steps", "6", "--shift", "12/3", "--cfg", "1",
        "--spark", "off", "--ref-tokens", "full",
        "--seed", str(seed),
        "--prompt", f"@{prompt_file}",
        "--preview", "off", "--metadata", "none",
        "-o", str(draft_mp4),
    ])

    lms_input_mp4 = draft_mp4
    audio_mux_src = orig_audio_src if (orig_audio_src is not None and orig_audio_src.is_file()) else mannequin_mp4
    if lms_preset != "off" and lms_audio_mode in ("auto", "input", "draft"):
        lms_input_mp4 = wdir / "draft_with_audio_for_lms.mp4"
    lms_raw_mp4 = out_mp4.with_name(out_mp4.stem + "_lms_raw.mp4")
    lms_cmd = [
        sys.executable, "-B", "-u", "-X", "utf8", str(ROOT / "tools" / "h3_lms_restore.py"),
        "--input", str(lms_input_mp4),
        "--output", str(lms_raw_mp4),
        "--preset", lms_preset,
        "--audio-mode", lms_audio_mode,
        "--size", f"{tw}x{th}",
        "--seed", str(seed + 100),
        "--vram-budget", "18gb",
        "--gpu-limit", "80",
        "--vae-decode", "auto",
    ]
    lms_custom_prompt = str(lms_prompt or "").strip()
    if lms_custom_prompt:
        lms_pf = wdir / "lms_custom_prompt.txt"
        if not dry_run:
            lms_pf.write_text(lms_custom_prompt + "\n", encoding="utf-8")
        lms_cmd.extend(["--prompt-preset", "custom", "--prompt-file", str(lms_pf)])
    else:
        lms_cmd.extend(["--prompt-preset", lms_prompt_preset])
    if lms_preset == "ours_taomate_ref":
        for r in refs:
            lms_cmd.extend(["--ref", f"{r}{ref_suffix}"])

    print("========== PRE-FLIGHT SUMMARY (Mannequin -> v4fl_marked + LMS 1x) ==========", flush=True)
    print(f"  Mannequin: {mannequin_mp4.name} ({orig_frames}f -> H3 grid {pad_frames}f) -> 1/4 Ref-VAE {gw}x{gh} ({guide_mp}mp)", flush=True)
    print(f"  Draft Pass 2: FL2VA INT8 + Turbo v4 EMA (overlay:1:fold + main:1:branch) | 6 Euler | shift=12/3 | cfg=1 | Spark=OFF | CodecOPSD=full", flush=True)
    print(f"  Output: {tw}x{th} | Refs: {len(refs)} ({ref_suffix}) | Decoder: {dec_vae.name} ({dec_quant})", flush=True)
    print(f"  LMS Enhance 1x Pass 3: {lms_preset if lms_preset != 'off' else 'OFF'} (NO 2K upscale)", flush=True)
    if lms_preset != "off":
        print("  [!] LMS caveat: +4..12 min runtime; blends 1-frame VHS/glitch flashes.", flush=True)
    print(f"  Audio: {'mux original (no -shortest)' if orig_audio_src else 'off'}", flush=True)
    print("============================================================================", flush=True)

    if dry_run:
        return {
            "dry_run": True,
            "draft_cmd": draft_cmd,
            "lms_cmd": lms_cmd if lms_preset != "off" else None,
            "guide_quarter": f"{gw}x{gh}",
            "frames": orig_frames,
            "padded_frames": pad_frames,
            "guide_vf": guide_vf,
        }

    env = _make_env(bin_dir)
    t0 = time.perf_counter()
    draft_lines = _run_tela_and_stream(draft_cmd, env)
    t_draft = time.perf_counter() - t0
    draft_perf = _extract_perf_line(draft_lines)

    t_lms = 0.0
    lms_perf = ""
    chosen_mp4 = draft_mp4
    if lms_preset != "off":
        if lms_input_mp4 != draft_mp4:
            mux_audio_no_shortest(draft_mp4, audio_mux_src, lms_input_mp4, trim_frames=orig_frames, bin_dir=bin_dir)
        t1 = time.perf_counter()
        lms_lines = _run_tela_and_stream(lms_cmd, env)
        t_lms = time.perf_counter() - t1
        lms_perf = _extract_perf_line(lms_lines)
        chosen_mp4 = lms_raw_mp4

    if orig_audio_src is not None and orig_audio_src.is_file():
        mux_audio_no_shortest(chosen_mp4, orig_audio_src, out_mp4, trim_frames=orig_frames, bin_dir=bin_dir)
    else:
        mux_audio_no_shortest(chosen_mp4, mannequin_mp4, out_mp4, trim_frames=orig_frames, bin_dir=bin_dir)

    rep = {
        "stage": "mannequin_to_previz",
        "mannequin": str(mannequin_mp4),
        "draft_video": str(draft_mp4),
        "lms_video": str(lms_raw_mp4) if lms_preset != "off" else "",
        "output": str(out_mp4),
        "size": f"{tw}x{th}",
        "guide_quarter": f"{gw}x{gh}",
        "frames": orig_frames,
        "padded_frames": pad_frames,
        "refs": [str(r) for r in refs],
        "ref_size_mode": ref_size_mode,
        "lms_preset": lms_preset,
        "lms_prompt_preset": "custom" if lms_custom_prompt else lms_prompt_preset,
        "lms_prompt": lms_custom_prompt,
        "lms_audio_mode": lms_audio_mode,
        "draft_elapsed_s": round(t_draft, 2),
        "draft_perf": draft_perf,
        "lms_elapsed_s": round(t_lms, 2),
        "lms_perf": lms_perf,
    }
    out_mp4.with_suffix(".report.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    return rep


def main(argv: list[str] | None = None) -> int:
    _make_env()
    ap = argparse.ArgumentParser(description="Tela Mannequin Master CLI (DASungta/mannequin-master).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="Check readiness of core H3, YOLO/RVM post tools, and optional GVHMR/SMPL-X mocap.")

    p_cuts = sub.add_parser("cuts", help="Detect scene cuts and render a labeled contact sheet.")
    p_cuts.add_argument("--input", type=Path, required=True)
    p_cuts.add_argument("--out-dir", type=Path, required=True)
    p_cuts.add_argument("--threshold", type=float, default=6.0)
    p_cuts.add_argument("--sheet-fps", type=float, default=2.0)

    p_hc = sub.add_parser("hard-cut", help="Convert dissolve/defocus transitions into hard cuts preserving duration.")
    p_hc.add_argument("--input", type=Path, required=True)
    p_hc.add_argument("--output", type=Path, required=True)
    p_hc.add_argument("--drop", action="append", required=True)

    p_pc = sub.add_parser("precolor", help="YOLO head-only blur or color de-identification.")
    p_pc.add_argument("--input", type=Path, required=True)
    p_pc.add_argument("--output", type=Path, required=True)
    p_pc.add_argument("--mode", choices=("face", "color"), default="face")
    p_pc.add_argument("--cuts", default="")
    p_pc.add_argument("--pose-sizes", default="640,960,1280")
    p_pc.add_argument("--cache", type=Path, default=None)

    p_fr = sub.add_parser("fix-red", help="BT.709-accurate red hue/sat correction (fix_red.sh port).")
    p_fr.add_argument("--input", type=Path, required=True)
    p_fr.add_argument("--output", type=Path, required=True)
    p_fr.add_argument("--hue", type=float, default=-12.0)
    p_fr.add_argument("--sat", type=float, default=0.25)
    p_fr.add_argument("--frames", type=int, default=0)
    p_fr.add_argument("--preview", type=float, default=None)

    p_sw = sub.add_parser("swap-roles", help="RVM + color-matrix red/white role swap repair (swap_matrix.py).")
    p_sw.add_argument("--input", type=Path, required=True)
    p_sw.add_argument("--output", type=Path, required=True)
    p_sw.add_argument("--ranges", action="append", required=True)
    p_sw.add_argument("--downsample", type=float, default=0.5)

    p_cmp = sub.add_parser("compare", help="Build labeled contact sheet and stacked/side-by-side compare MP4.")
    p_cmp.add_argument("--videos", type=Path, nargs="+", required=True)
    p_cmp.add_argument("--audio", type=Path, default=None)
    p_cmp.add_argument("--out-mp4", type=Path, required=True)
    p_cmp.add_argument("--out-jpg", type=Path, default=None)
    p_cmp.add_argument("--layout", choices=("auto", "h", "v"), default="auto")
    p_cmp.add_argument("--fps", type=float, default=2.0)

    p_ren = sub.add_parser("render", help="Render Mannequin Master via local MiniMax-H3 Ref2VA INT8.")
    p_ren.add_argument("--input", type=Path, required=True)
    p_ren.add_argument("--output", type=Path, required=True)
    p_ren.add_argument("--prompt-file", type=Path, default=None)
    p_ren.add_argument("--prompt", default="")
    p_ren.add_argument("--prompt-neg-file", type=Path, default=None)
    p_ren.add_argument("--prompt-neg", default="")
    p_ren.add_argument("--color-scheme", choices=("red_white", "red_white_blue"), default="red_white")
    p_ren.add_argument("--size", default="auto")
    p_ren.add_argument("--precolor", choices=("off", "face"), default="off")
    p_ren.add_argument("--auto-fix-red", action="store_true")
    p_ren.add_argument("--fix-red-hue", type=float, default=-12.0)
    p_ren.add_argument("--fix-red-sat", type=float, default=0.25)
    p_ren.add_argument("--swap-ranges", action="append", default=[])
    p_ren.add_argument("--seed", type=int, default=202623)
    p_ren.add_argument("--steps", type=int, default=25)
    p_ren.add_argument("--shift", default="6/6")
    p_ren.add_argument("--cfg", type=float, default=1.0)
    p_ren.add_argument("--no-audio", dest="keep_audio", action="store_false")
    p_ren.add_argument("--work-dir", type=Path, default=None)
    p_ren.add_argument("--dry-run", action="store_true")

    p_pv = sub.add_parser("to-previz", help="Run v4fl_marked 1/4 Ref-VAE draft + LMS Enhance 1x from a Mannequin Master.")
    p_pv.add_argument("--mannequin", type=Path, required=True)
    p_pv.add_argument("--output", type=Path, required=True)
    p_pv.add_argument("--ref", type=Path, action="append", required=True)
    p_pv.add_argument("--prompt-file", type=Path, required=True)
    p_pv.add_argument("--audio-source", type=Path, default=None)
    p_pv.add_argument("--size", default="1344x768")
    p_pv.add_argument("--ref-size", default="max")
    p_pv.add_argument("--lms-preset", choices=("ours_taomate_ref", "author_lms", "author_lms_13", "off"), default="ours_taomate_ref")
    p_pv.add_argument("--lms-prompt-preset", choices=("author_photo", "cartoon_2d", "stylized_3d", "neutral_preserve", "preserve_dialogue", "custom"), default="author_photo")
    p_pv.add_argument("--lms-prompt", type=str, default="")
    p_pv.add_argument("--lms-audio-mode", choices=("auto", "input", "draft", "none", "generate"), default="auto")
    p_pv.add_argument("--seed", type=int, default=202624)
    p_pv.add_argument("--work-dir", type=Path, default=None)
    p_pv.add_argument("--dry-run", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "status":
        print(json.dumps(check_mannequin_master_health(), indent=2, ensure_ascii=False))
        return 0
    if args.cmd == "cuts":
        print(json.dumps(detect_cuts(args.input, args.out_dir, threshold=args.threshold, sheet_fps=args.sheet_fps), indent=2, ensure_ascii=False))
        return 0
    if args.cmd == "hard-cut":
        cmd = [sys.executable, "-B", "-u", "-X", "utf8", str(VENDOR_SCRIPTS / "hard_cut.py"), str(args.input), str(args.output)]
        for d in args.drop:
            cmd.extend(["--drop", d])
        subprocess.run(cmd, check=True, env=_make_env())
        return 0
    if args.cmd == "precolor":
        out = run_precolor_vendor(args.input, args.output, mode=args.mode, cuts=args.cuts, pose_sizes=args.pose_sizes, cache_pkl=args.cache)
        print(json.dumps({"output": str(out)}, ensure_ascii=False))
        return 0
    if args.cmd == "fix-red":
        out = fix_red_bt709(args.input, args.output, hue=args.hue, sat=args.sat, frames=args.frames, preview_sec=args.preview)
        print(json.dumps({"output": str(out)}, ensure_ascii=False))
        return 0
    if args.cmd == "swap-roles":
        out = run_swap_roles_vendor(args.input, args.output, ranges=args.ranges, downsample=args.downsample)
        print(json.dumps({"output": str(out)}, ensure_ascii=False))
        return 0
    if args.cmd == "compare":
        mp4 = build_compare_stack_mp4(args.videos, args.out_mp4, audio_src=args.audio, layout=args.layout)
        res = {"compare_mp4": str(mp4)}
        if args.out_jpg and len(args.videos) >= 2:
            res["compare_jpg"] = str(build_compare_sheet(args.videos[0], args.videos[-1], args.out_jpg, fps=args.fps))
        print(json.dumps(res, ensure_ascii=False))
        return 0
    if args.cmd == "render":
        rep = render_mannequin_master(
            args.input, args.output,
            prompt_file=args.prompt_file, prompt_text=args.prompt,
            prompt_neg=args.prompt_neg, prompt_neg_file=args.prompt_neg_file,
            color_scheme=args.color_scheme, size=args.size,
            precolor_mode=args.precolor, auto_fix_red=args.auto_fix_red,
            fix_red_hue=args.fix_red_hue, fix_red_sat=args.fix_red_sat,
            swap_ranges=args.swap_ranges, seed=args.seed, steps=args.steps,
            shift=args.shift, cfg=args.cfg, keep_audio=args.keep_audio,
            work_dir=args.work_dir, dry_run=args.dry_run,
        )
        print(json.dumps(rep, indent=2, ensure_ascii=False))
        return 0
    if args.cmd == "to-previz":
        rep = render_mannequin_to_previz(
            args.mannequin, args.output,
            refs=args.ref, prompt_file=args.prompt_file,
            orig_audio_src=args.audio_source, size=args.size,
            ref_size_mode=args.ref_size, lms_preset=args.lms_preset,
            lms_prompt_preset=args.lms_prompt_preset, lms_prompt=args.lms_prompt,
            lms_audio_mode=args.lms_audio_mode,
            seed=args.seed, work_dir=args.work_dir, dry_run=args.dry_run,
        )
        print(json.dumps(rep, indent=2, ensure_ascii=False))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
