"""1x / target-MP second-pass video sharpness restoration via Tela `bin/tela.exe`.

Supports both:
  - Fixed Alissonerdx `LMS` workflow (`author_lms`, `author_lms_13`):
    anchored RoPE-aligned `Kind::cond` guide via `--canvas <guide> --extend <guide>:at=0:no-audio:soft`
    with joint AV layout (`--audio generate`), `TaoMate-H3:1:branch + minimax_h3_lms_v1.0_r64:{1.0|1.3}:branch`,
    `euler`, `knots=0.85,0.70,0.54,0.38,0.20,0.0`, `shift=6/6`, `cfg=1`, `spark=off`, and the author trigger prompt.
    (Legacy pure-noise ComfyUI mode with `Turbo4` remains testable via `--guide-mode inband_cond --lora-backbone turbo4 --audio-mode none`.)
  - Current Tela Tessera-style baseline (`ours_taomate_ref`):
    `--canvas <guide> --ref <guide>`, `TaoMate-H3:1:branch + LMS:0.85:branch`,
    `euler`, `knots=0.90,0.74,0.58,0.40,0.20,0.0`, `shift=6/6`, `--audio <input_wav>` (falls back to `none` if silent),
    `cfg=1`, `spark=off`.
  - Prompt selection is interactive via `--prompt-preset` (default `author_photo`, plus `cartoon_2d`,
    `stylized_3d`, `neutral_preserve`, `preserve_dialogue`, `custom`) or full override via `--prompt` / `--prompt-file`.
"""

from __future__ import annotations

import argparse
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any
from uuid import uuid4

_TOOLS_DIR = Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from h3_regenerate_workflow import (  # noqa: E402
    DEFAULT_REF_IMAGE_SIZE,
    FPS,
    MODEL_FILES,
    REFINE_VAE_ENCODE,
    ROOT,
    WINDOW_FRAMES,
    add_ref_size_options,
    format_preflight_summary,
    normalize_ref_size,
    parse_ref_spec,
    publish_video,
    resolve_ref_megapixels,
    resolve_ref_size_options,
    spark_mode,
)


AUTHOR_PROMPT = (
    "Enhance this video with sharp, crisp details while preserving a natural photorealistic appearance."
)
OURS_REF_PROMPT = (
    "Enhance <Video 1> into a high-quality version of the same video. "
    "Enhance this video with sharp, crisp details while preserving a natural photorealistic appearance."
)

DEFAULT_PROMPT_PRESET = "author_photo"
LMS_PROMPT_PRESETS: dict[str, dict[str, str]] = {
    "author_photo": {
        "label": "Авторский · Фотореализм (по умолч.)",
        "description": "Точный авторский промпт: чёткие детали с сохранением естественного фотореалистичного вида.",
        "inband": AUTHOR_PROMPT,
        "ref": OURS_REF_PROMPT,
    },
    "cartoon_2d": {
        "label": "2D-мультфильм / Рисовка",
        "description": "Усиливает контуры, мазки и глаза без ухода в фотореализм; бережёт закрытые рты.",
        "inband": (
            "Enhance this 2D hand-painted animated video with sharp ink outlines, crisp brushstrokes, clear eyes, "
            "and rich painted textures while preserving the exact stylized cartoon look, colors, lighting, framing, "
            "and exact mouth shapes synchronized to the audio. Do not make it photorealistic. "
            "Do not open closed mouths or invent unprompted facial expressions."
        ),
        "ref": (
            "Enhance <Video 1> into a high-quality version of the same 2D hand-painted animated video. "
            "Sharpen clean ink outlines, painted brushstrokes, clear eyes, and fabric textures while preserving "
            "the exact stylized cartoon look, colors, lighting, framing, and exact mouth shapes synchronized to the audio. "
            "Do not make it photorealistic. Do not open closed mouths or invent unprompted facial expressions."
        ),
    },
    "stylized_3d": {
        "label": "Стилизованное 3D / CGI",
        "description": "Чёткие материалы, блики и силуэты 3D-анимации без превращения в живое кино.",
        "inband": (
            "Enhance this stylized 3D animated video with crisp surface details, clean specular highlights, "
            "sharp character silhouettes, and rich materials while preserving the exact CGI art direction, colors, "
            "lighting, and exact mouth shapes synchronized to the audio. Do not convert to photorealistic live action. "
            "Do not open closed mouths or invent facial expressions."
        ),
        "ref": (
            "Enhance <Video 1> into a high-quality version of the same stylized 3D animated video. "
            "Sharpen surface details, clean specular highlights, silhouettes, and materials while preserving "
            "the exact CGI art direction, colors, lighting, and exact mouth shapes synchronized to the audio. "
            "Do not convert to photorealistic live action. Do not open closed mouths or invent facial expressions."
        ),
    },
    "neutral_preserve": {
        "label": "Нейтральный (сохранить исходный стиль)",
        "description": "Без привязки к фотореализму: чистит сжатие и повышает резкость с сохранением стиля и мимики.",
        "inband": (
            "Enhance this video with sharper, cleaner details and reduced compression artifacts while faithfully "
            "preserving the exact visual style, art medium, color palette, framing, facial expressions, "
            "and exact lip movements of the original video. Do not invent new expressions or open closed mouths."
        ),
        "ref": (
            "Enhance <Video 1> into a high-quality version of the same video. "
            "Sharpen details and clean compression artifacts while faithfully preserving the exact visual style, "
            "art medium, color palette, framing, facial expressions, and exact lip movements of the original video. "
            "Do not invent new expressions or open closed mouths."
        ),
    },
    "preserve_dialogue": {
        "label": "Диалоги / Липсинк (строго беречь рты)",
        "description": "Акцент на точном попадании губ в звук; закрытые рты остаются закрытыми в тишине.",
        "inband": (
            "Enhance this video with crisp, clean details while strictly preserving the original visual style, "
            "colors, lighting, character identity, and exact mouth shapes and lip-sync timing from the audio track. "
            "Keep closed mouths closed during silence."
        ),
        "ref": (
            "Enhance <Video 1> into a high-quality version of the same video. "
            "Sharpen details while strictly preserving the original visual style, colors, lighting, character identity, "
            "and exact mouth shapes and lip-sync timing from the audio track. Keep closed mouths closed during silence."
        ),
    },
    "custom": {
        "label": "Свой промпт (Custom)",
        "description": "Полностью свой текст промпта (для агентов, Студии и Flow).",
        "inband": "",
        "ref": "",
    },
}
PROMPT_PRESET_CHOICES: tuple[str, ...] = tuple(LMS_PROMPT_PRESETS.keys())

TURBO4_REF2V_LORA = "loras/H3/Minimax-h3-Turbo/minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors"
LMS_LORA = "loras/H3/Minimax-H3-ComfyUI/loras/minimax_h3_lms_v1.0_r64.safetensors"
TAOMATE_LORA = "loras/H3/TaoMate-H3/KJ/minimax_h3_taomate_3step_lora_avg_rank_19_bf16.safetensors"

VIDEO_VAE_FP16 = MODEL_FILES["vae"]
VIDEO_VAE_INT8 = MODEL_FILES["video_decoder"]
VIDEO_VAE_MT_FP16 = "vae/minimax_h3_video_vae_mt_fp16.safetensors"
VIDEO_VAE_MT_ALT = "vae/H3/minimax_h3_video_vae_mt_fp16.safetensors"
RETIME_LORA_REL = "temporal_desmear/weights/H3-Re-Time-v1.safetensors"

RETIME_TLA = ROOT / "bin_retime" / "tela_retime.exe"
REGEN_PYTHON = ROOT / "work" / "regenerate" / "python" / "python.exe"
STUDIO_PYTHON = Path(r"C:\Python310\python.exe")
CHRONO_ORACLE = _TOOLS_DIR / "temporal_desmear" / "chrono_oracle.py"
DEFAULT_CHRONO_RETIME_BOOST = 0.40

DEFAULT_TEMP_ROOT = Path(r"V:\Tela_Cache\tmp")
UNIT = 32
DEFAULT_VRAM_BUDGET = "18gb"
DEFAULT_GPU_LIMIT = 80
DEFAULT_EXPORT_CRF = 14
BT709_ARGS = ("-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709")

DEFAULT_PRESET = "ours_taomate_ref"
DRAFT_LMS_WARNING = (
    "NOTE: Draft LMS Enhance 1x (TaoMate 1.0 + LMS 0.85/1.0/1.3) is ON by default "
    "(including before 2K upscaling, +7..24% Tessera HQ6 detail): adds +4..12 min render time "
    "and temporally blends 1-frame VHS/glitch flashes (apply post-glitches AFTER LMS, pick "
    "author_lms to preserve source color flashes, or set off for fast raw drafts)."
)
DRAFT_LMS_WARNING_RU = (
    "⚠ ВНИМАНИЕ: LMS Enhance 1× (TaoMate 1.0 + LMS 0.85/1.0/1.3) включён по умолчанию "
    "(в том числе перед 2K-апскейлом, +7..24% деталей в Tessera HQ6): добавляет +4..12 мин "
    "рендера и сглаживает одиночные 1-кадровые VHS/глитч-вспышки (накладывайте глитчи ПОСЛЕ LMS, "
    "выбирайте author_lms для сохранения цветовых флешей или выключайте в off для быстрых черновиков)."
)

GUIDE_MODES = ("canvas_and_ref", "canvas_and_inband_cond", "inband_cond")
AUDIO_MODES = ("input", "none", "generate")
AUDIO_MODE_ALIASES = {"draft": "input"}
LORA_BACKBONES = ("preset", "taomate", "turbo4", "none")

PRESETS: dict[str, dict[str, Any]] = {
    "ours_taomate_ref": {
        "guide_mode": "canvas_and_ref",
        "loras": (
            (TAOMATE_LORA, 1.0, "branch"),
            (LMS_LORA, 0.85, "branch"),
        ),
        "sampler": "euler",
        "steps": None,
        "knots": (0.90, 0.74, 0.58, 0.40, 0.20, 0.0),
        "shift": "6/6",
        "audio_mode": "input",
        "prompt_preset": DEFAULT_PROMPT_PRESET,
        "prompt": OURS_REF_PROMPT,
        "spark": False,
    },
    "author_lms": {
        "guide_mode": "canvas_and_inband_cond",
        "loras": (
            (TAOMATE_LORA, 1.0, "branch"),
            (LMS_LORA, 1.0, "branch"),
        ),
        "sampler": "euler",
        "steps": None,
        "knots": (0.85, 0.70, 0.54, 0.38, 0.20, 0.0),
        "shift": "6/6",
        "audio_mode": "generate",
        "prompt_preset": DEFAULT_PROMPT_PRESET,
        "prompt": AUTHOR_PROMPT,
        "spark": False,
    },
    "author_lms_13": {
        "guide_mode": "canvas_and_inband_cond",
        "loras": (
            (TAOMATE_LORA, 1.0, "branch"),
            (LMS_LORA, 1.3, "branch"),
        ),
        "sampler": "euler",
        "steps": None,
        "knots": (0.85, 0.70, 0.54, 0.38, 0.20, 0.0),
        "shift": "6/6",
        "audio_mode": "generate",
        "prompt_preset": DEFAULT_PROMPT_PRESET,
        "prompt": AUTHOR_PROMPT,
        "spark": False,
    },
}


def normalize_prompt_preset(raw: str | None, default: str = DEFAULT_PROMPT_PRESET) -> str:
    text = str(raw if raw is not None else "").strip().lower()
    if not text:
        text = str(default).strip().lower()
    if text not in LMS_PROMPT_PRESETS:
        raise ValueError(
            f"Unsupported --prompt-preset: {raw!r} (choices: {', '.join(PROMPT_PRESET_CHOICES)})"
        )
    return text


def normalize_audio_mode(raw: str | None, default: str = "auto") -> str:
    text = str(raw if raw is not None else "").strip().lower()
    if not text:
        text = str(default).strip().lower()
    text = AUDIO_MODE_ALIASES.get(text, text)
    if text == "auto" or text in AUDIO_MODES:
        return text
    raise ValueError(
        f"Unsupported --audio-mode: {raw!r} (choices: auto, {', '.join(AUDIO_MODES)}, draft)"
    )


def list_prompt_presets() -> list[dict[str, str]]:
    """Return UI/API-friendly prompt preset metadata."""
    return [
        {
            "id": pid,
            "label": meta["label"],
            "description": meta["description"],
            "inband_prompt": meta["inband"],
            "ref_prompt": meta["ref"],
        }
        for pid, meta in LMS_PROMPT_PRESETS.items()
    ]


def resolve_prompt_text(
    *,
    guide_mode: str,
    prompt_preset: str,
    prompt_arg: str | None = None,
    prompt_file: Path | str | None = None,
    scene_prompt_arg: str | None = None,
    scene_prompt_file: Path | str | None = None,
) -> tuple[str, str]:
    """Return `(effective_prompt_preset, prompt_text)`.

    Explicit `--prompt` / `--prompt-file` always overrides the preset text verbatim
    (never re-injects photorealistic phrasing).
    """
    eff_preset = normalize_prompt_preset(prompt_preset)
    if prompt_file is not None:
        pf = Path(prompt_file)
        if not pf.is_file():
            raise FileNotFoundError(f"Prompt file not found: {pf}")
        text = pf.read_text(encoding="utf-8-sig").strip()
        if not text:
            raise ValueError("Prompt text cannot be empty")
        return ("custom", text)
    if prompt_arg is not None and str(prompt_arg).strip():
        return ("custom", str(prompt_arg).strip())
    if eff_preset == "custom":
        raise ValueError("Prompt preset 'custom' requires non-empty --prompt or --prompt-file")

    preset_entry = LMS_PROMPT_PRESETS[eff_preset]
    key = "ref" if guide_mode == "canvas_and_ref" else "inband"
    text = str(preset_entry[key]).strip()
    if guide_mode == "canvas_and_ref":
        scene_text = ""
        if scene_prompt_file is not None:
            spf = Path(scene_prompt_file)
            if not spf.is_file():
                raise FileNotFoundError(f"Scene prompt file not found: {spf}")
            scene_text = spf.read_text(encoding="utf-8-sig").strip()
        elif scene_prompt_arg is not None and str(scene_prompt_arg).strip():
            scene_text = str(scene_prompt_arg).strip()
        if scene_text:
            text = f"{text}\n\nScene description: {scene_text}"
    if not text:
        raise ValueError("Prompt text cannot be empty")
    return (eff_preset, text)


def padded_frames(count: int) -> int:
    """Round pixel frame count up to the causal H3 VAE 5 + 17*k grid."""
    n = int(count)
    if n < 5:
        raise ValueError(f"Input video must have at least 5 frames (got {n})")
    if n == 5:
        return 5
    return 5 + 17 * ((n - 5 + 16) // 17)


def chrono_legal_ceil(count: int) -> int:
    """Round frame count up to legal 17*k + 5 >= 39 matching `chrono_oracle.legal_ceil`."""
    k = max(2, -(-(int(count) - 5) // 17))
    return 17 * k + 5


def chrono_latent_t(frames: int) -> int:
    """Convert legal 17*k + 5 pixel frame count to H3 latent token count."""
    if frames == 1:
        return 1
    if frames < 5 or (frames - 5) % 17 != 0:
        raise ValueError(f"Frame count {frames} is not on the 17*k + 5 grid")
    return ((frames - 5) // 17) * 5 + 2


def chrono_frames_for_latent_t(t_lat: int) -> int:
    """Convert H3 latent token count (5*k + 2) back to pixel frames."""
    if t_lat <= 2:
        return 5
    return ((t_lat - 2) // 5) * 17 + 5


def _snap_window_tokens(window_frames: int) -> int:
    j = max(2, (int(window_frames) - 5 + 8) // 17)
    return 5 * j + 2


def _choose_window_stride(win_t: int, window_overlap: int) -> int:
    if window_overlap > 0:
        want_o = max(5, min(win_t - 5, int(round(float(window_overlap) * 5.0 / 17.0))))
        return max(5, min(win_t - 5, ((win_t - want_o + 2) // 5) * 5))
    if win_t >= 27:
        return win_t - 12
    if win_t == 22:
        return 15
    return max(5, ((win_t - 7) // 5) * 5)


def resolve_chrono_dilated_cap(
    n_frames: int,
    user_max: int = 0,
    window_frames: int = WINDOW_FRAMES,
    window_overlap: int = 22,
) -> int:
    """Resolve dilated frame cap (~2.92x), snapping >124f down to avoid thin window spillovers."""
    if int(user_max) > 0:
        return int(user_max)
    raw = chrono_legal_ceil(int(round(float(n_frames) * (362.0 / 124.0))))
    if n_frames <= 124:
        return min(362, raw)
    t_lat = chrono_latent_t(raw)
    if int(window_frames) > 0:
        win_t = _snap_window_tokens(int(window_frames))
        stride_t = _choose_window_stride(win_t, int(window_overlap))
        if t_lat > win_t:
            rem = (t_lat - win_t) % stride_t
            if 0 < rem <= max(5, stride_t // 6):
                t_lat -= rem
    return chrono_frames_for_latent_t(t_lat)


def recover_chrono_indices(
    holds_used: list[int],
    n_frames: int,
    pos: str = "center",
    holds_orig: list[int] | None = None,
) -> list[int]:
    """Return frame indices into the dilated clip for each original frame ('center' or 'first')."""
    out: list[int] = []
    cur = 0
    for i, h in enumerate(holds_used[:n_frames]):
        hi = int(h)
        hi_off = int(holds_orig[i]) if holds_orig is not None else hi
        off = 0 if pos == "first" else (hi_off - 1) // 2
        out.append(cur + min(off, max(0, hi - 1)))
        cur += hi
    return out


def parse_size_arg(raw: str) -> tuple[int, int]:
    """Parse WxH validating positive multiples of 32."""
    text = str(raw).strip().lower()
    if "x" not in text:
        raise ValueError(f"--size must be WIDTHxHEIGHT (got {raw!r})")
    parts = text.split("x")
    if len(parts) != 2:
        raise ValueError(f"--size must be WIDTHxHEIGHT (got {raw!r})")
    try:
        w, h = int(parts[0]), int(parts[1])
    except ValueError as exc:
        raise ValueError(f"--size must contain integers (got {raw!r})") from exc
    if w <= 0 or h <= 0 or w % UNIT != 0 or h % UNIT != 0:
        raise ValueError(f"--size {w}x{h} must be positive multiples of {UNIT}")
    return w, h


def resolve_target_size(
    src_w: int,
    src_h: int,
    size_arg: str | None = None,
    megapixels: float | None = None,
) -> tuple[int, int]:
    """Resolve output dimensions aligned to 32 px grid."""
    if src_w <= 0 or src_h <= 0:
        raise ValueError(f"Invalid source video size: {src_w}x{src_h}")
    if size_arg and str(size_arg).strip():
        return parse_size_arg(size_arg)
    if megapixels is not None:
        mp = float(megapixels)
        if not math.isfinite(mp) or mp <= 0.0:
            raise ValueError(f"--megapixels must be positive and finite (got {megapixels!r})")
        scale = math.sqrt((mp * 1024.0 * 1024.0) / (float(src_w) * float(src_h)))
        tw = max(UNIT, int(round((src_w * scale) / UNIT)) * UNIT)
        th = max(UNIT, int(round((src_h * scale) / UNIT)) * UNIT)
        return tw, th
    tw = max(UNIT, int(round(src_w / UNIT)) * UNIT)
    th = max(UNIT, int(round(src_h / UNIT)) * UNIT)
    return tw, th


def parse_frame_rate(raw: str | None) -> float:
    """Parse ffprobe r_frame_rate fraction (e.g. '24/1' or '24000/1001')."""
    if not raw or raw == "0/0":
        return 0.0
    try:
        return float(Fraction(raw))
    except (ValueError, ZeroDivisionError):
        try:
            return float(raw)
        except ValueError:
            return 0.0


def parse_knots_csv(raw: str) -> tuple[float, ...]:
    """Parse comma-separated strictly decreasing sigma knots ending at 0."""
    vals = [float(tok.strip()) for tok in raw.split(",") if tok.strip()]
    if len(vals) < 2:
        raise ValueError(f"--knots needs at least 2 values (got {raw!r})")
    for idx in range(1, len(vals)):
        if not (vals[idx] < vals[idx - 1]):
            raise ValueError(f"--knots must be strictly decreasing (got {raw!r})")
    if not math.isclose(vals[-1], 0.0, abs_tol=1e-9):
        raise ValueError(f"--knots must end with 0.0 (got {raw!r})")
    return tuple(vals)


def resolve_tela_binary(bin_dir: Path) -> Path:
    """Resolve `tela_thermal.exe` when Studio duty channel is active, else `tela.exe`."""
    if os.environ.get("TELA_STUDIO_DUTY_FILE"):
        therm = bin_dir / "tela_thermal.exe"
        if therm.is_file():
            return therm
    return bin_dir / "tela.exe"


def _resolve_ffmpeg_tools(bin_dir: Path) -> tuple[Path, Path]:
    ffmpeg = bin_dir / "ffmpeg.exe"
    ffprobe = bin_dir / "ffprobe.exe"
    if not ffmpeg.is_file():
        found = shutil.which("ffmpeg")
        if found:
            ffmpeg = Path(found)
    if not ffprobe.is_file():
        found = shutil.which("ffprobe")
        if found:
            ffprobe = Path(found)
    return ffmpeg, ffprobe


def _resolve_asset(models: Path, v_models: Path | None, rel_path: str) -> Path:
    primary = models / rel_path
    if primary.is_file():
        return primary
    candidates: list[Path] = []
    if v_models is not None:
        candidates.append(v_models / rel_path)
    if models.resolve() in {Path(r"M:\Models").resolve(), Path(r"V:\Tela_Models").resolve()}:
        for alt_root in (Path(r"V:\Tela_Models"), Path(r"M:\Models")):
            if alt_root.resolve() != models.resolve():
                candidates.append(alt_root / rel_path)
    for cand in candidates:
        if cand.is_file():
            return cand
    return primary


def resolve_vae_decoder(
    models: Path,
    v_models: Path | None,
    mode: str = "auto",
) -> tuple[str, Path]:
    """Return `(vae_decode_quant, decoder_path)`."""
    eff = str(mode or "auto").strip().lower()
    if eff == "int8":
        return "int8:bf16", _resolve_asset(models, v_models, VIDEO_VAE_INT8)
    if eff == "stock_fp16":
        return "fp16", _resolve_asset(models, v_models, VIDEO_VAE_FP16)
    if eff in ("mt_fp16", "auto"):
        mt_roots: list[Path] = []
        if v_models is not None:
            mt_roots.append(v_models)
        mt_roots.append(models)
        if models.resolve() in {Path(r"M:\Models").resolve(), Path(r"V:\Tela_Models").resolve()}:
            alt_v = Path(r"V:\Tela_Models")
            if alt_v not in mt_roots:
                mt_roots.append(alt_v)
        for root in mt_roots:
            for rel in (VIDEO_VAE_MT_FP16, VIDEO_VAE_MT_ALT):
                cand = root / rel
                if cand.is_file():
                    return "fp16", cand
        if eff == "mt_fp16":
            target = (v_models or models) / VIDEO_VAE_MT_FP16
            raise FileNotFoundError(f"Requested H3-VAE-MT FP16 decoder not found: {target}")
        return "fp16", _resolve_asset(models, v_models, VIDEO_VAE_FP16)
    raise ValueError(f"Unsupported --vae-decode mode: {mode!r}")


def probe_video(path: Path, ffprobe: Path, *, force_24fps: bool = False) -> dict[str, Any]:
    """Probe input MP4 stream metadata and validate frame count and frame rate."""
    if not path.is_file():
        raise FileNotFoundError(f"Input video not found: {path}")
    raw = subprocess.check_output([
        str(ffprobe), "-v", "error", "-show_streams", "-of", "json", str(path),
    ])
    info = json.loads(raw)
    streams = info.get("streams", [])
    vstream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if vstream is None:
        raise ValueError(f"Input has no video stream: {path}")
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    width = int(vstream["width"])
    height = int(vstream["height"])
    fps = parse_frame_rate(vstream.get("r_frame_rate") or vstream.get("avg_frame_rate"))
    nb_raw = vstream.get("nb_frames")
    if nb_raw is None or str(nb_raw).upper() == "N/A":
        raw_cnt = subprocess.check_output([
            str(ffprobe), "-v", "error", "-select_streams", "v:0",
            "-count_frames", "-show_entries", "stream=nb_read_frames",
            "-of", "csv=p=0", str(path),
        ]).decode("utf-8", errors="ignore").strip()
        nb_frames = int(raw_cnt) if raw_cnt.isdigit() else 0
    else:
        nb_frames = int(nb_raw)
    if nb_frames < 5:
        raise ValueError(f"Input video must have at least 5 frames (got {nb_frames}): {path}")
    if not force_24fps and abs(fps - float(FPS)) >= 0.05:
        raise ValueError(
            f"Input video must be ~{FPS} fps (got {fps:.3f} fps). "
            "Pass --force-24fps to resample explicitly."
        )
    return {
        "width": width,
        "height": height,
        "nb_frames": nb_frames,
        "fps": fps,
        "r_frame_rate": vstream.get("r_frame_rate", ""),
        "has_audio": has_audio,
    }


def resolve_run_config(args: argparse.Namespace) -> dict[str, Any]:
    """Resolve preset + CLI overrides into a validated execution spec."""
    preset_name = str(getattr(args, "preset", DEFAULT_PRESET) or DEFAULT_PRESET).strip()
    if preset_name not in PRESETS:
        raise ValueError(f"Unsupported --preset: {preset_name!r} (choices: {', '.join(PRESETS)})")
    base = PRESETS[preset_name]

    lms_override = getattr(args, "lms_strength", None)
    backbone_mode = str(getattr(args, "lora_backbone", None) or "preset").strip().lower()
    if backbone_mode not in LORA_BACKBONES:
        raise ValueError(f"Unsupported --lora-backbone: {backbone_mode!r} (choices: {', '.join(LORA_BACKBONES)})")
    loras: list[tuple[str, float, str]] = []
    if backbone_mode == "preset":
        src_loras = base["loras"]
    else:
        lms_strength_base = next((float(s) for r, s, _ in base["loras"] if r == LMS_LORA), 1.0)
        lms_mode_base = next((str(m) for r, _, m in base["loras"] if r == LMS_LORA), "branch")
        if backbone_mode == "taomate":
            src_loras = ((TAOMATE_LORA, 1.0, "branch"), (LMS_LORA, lms_strength_base, lms_mode_base))
        elif backbone_mode == "turbo4":
            src_loras = ((TURBO4_REF2V_LORA, 1.0, "branch"), (LMS_LORA, lms_strength_base, lms_mode_base))
        else:
            src_loras = ((LMS_LORA, lms_strength_base, lms_mode_base),)
    for rel, strength, mode in src_loras:
        if rel == LMS_LORA and lms_override is not None:
            val = float(lms_override)
            if not math.isfinite(val) or val < 0.0:
                raise ValueError(f"--lms-strength must be finite and >= 0 (got {lms_override!r})")
            if val == 0.0:
                continue
            loras.append((rel, val, mode))
        else:
            loras.append((rel, float(strength), mode))

    raw_knots = getattr(args, "knots", None)
    raw_steps = getattr(args, "steps", None)
    if raw_knots:
        knots: tuple[float, ...] | None = parse_knots_csv(str(raw_knots))
        steps: int | None = None
    elif raw_steps is not None:
        st = int(raw_steps)
        if st <= 0:
            raise ValueError(f"--steps must be > 0 (got {raw_steps!r})")
        steps = st
        knots = None
    else:
        knots = base["knots"]
        steps = base["steps"]

    shift = str(getattr(args, "shift", None) or base["shift"]).strip()
    if "/" not in shift:
        raise ValueError(f"--shift must be vid/aud (got {shift!r})")

    raw_guide_mode = str(getattr(args, "guide_mode", None) or "auto").strip().lower()
    if raw_guide_mode == "auto":
        guide_mode = str(base["guide_mode"])
    elif raw_guide_mode in GUIDE_MODES:
        guide_mode = raw_guide_mode
    else:
        raise ValueError(f"Unsupported --guide-mode: {raw_guide_mode!r} (choices: auto, {', '.join(GUIDE_MODES)})")

    raw_audio_mode = normalize_audio_mode(getattr(args, "audio_mode", None), default="auto")
    if raw_audio_mode == "auto":
        audio_mode = str(base.get("audio_mode", "input"))
    else:
        audio_mode = raw_audio_mode

    raw_prompt_preset = getattr(args, "prompt_preset", None) or base.get("prompt_preset", DEFAULT_PROMPT_PRESET)
    prompt_preset, prompt_text = resolve_prompt_text(
        guide_mode=guide_mode,
        prompt_preset=str(raw_prompt_preset),
        prompt_arg=getattr(args, "prompt", None),
        prompt_file=getattr(args, "prompt_file", None),
        scene_prompt_arg=getattr(args, "scene_prompt", None),
        scene_prompt_file=getattr(args, "scene_prompt_file", None),
    )

    return {
        "preset": preset_name,
        "guide_mode": guide_mode,
        "audio_mode": audio_mode,
        "prompt_preset": prompt_preset,
        "loras": tuple(loras),
        "sampler": str(base["sampler"]),
        "steps": steps,
        "knots": knots,
        "shift": shift,
        "prompt": prompt_text,
        "spark": bool(base["spark"]),
    }


def build_stage_guide_cmd(
    ffmpeg: Path,
    src_mp4: Path,
    dst_mp4: Path,
    *,
    src_w: int,
    src_h: int,
    target_w: int,
    target_h: int,
    count: int,
    padded: int,
    force_24fps: bool,
) -> list[str]:
    """Build ffmpeg command to stage a video-only guide MP4 on the 32 px / 17k+5 grid."""
    needs_reencode = (
        padded > count
        or (target_w, target_h) != (src_w, src_h)
        or force_24fps
    )
    if not needs_reencode:
        return [
            str(ffmpeg), "-nostdin", "-v", "error", "-y",
            "-i", str(src_mp4),
            "-an", "-c:v", "copy",
            str(dst_mp4),
        ]
    filters: list[str] = []
    if force_24fps:
        filters.append(f"fps={FPS}")
    if (target_w, target_h) != (src_w, src_h):
        filters.append(f"scale={target_w}:{target_h}:flags=lanczos")
    if padded > count:
        filters.append(f"tpad=stop_mode=clone:stop={padded - count}")
    cmd = [
        str(ffmpeg), "-nostdin", "-v", "error", "-y",
        "-i", str(src_mp4),
        "-an",
    ]
    if filters:
        cmd.extend(["-vf", ",".join(filters)])
    cmd.extend([
        "-c:v", "libx264",
        "-crf", "0",
        "-preset", "ultrafast",
        "-pix_fmt", "yuv420p",
        str(dst_mp4),
    ])
    return cmd


def build_extract_audio_cmd(
    ffmpeg: Path,
    src_mp4: Path,
    dst_wav: Path,
    *,
    padded: int,
) -> list[str]:
    """Extract the input/draft audio track as PCM WAV padded with trailing silence to `padded/FPS`."""
    target_dur = padded / float(FPS)
    return [
        str(ffmpeg), "-nostdin", "-v", "error", "-y",
        "-i", str(src_mp4),
        "-map", "0:a:0",
        "-vn",
        "-af", f"apad=whole_dur={target_dur:.6f}",
        "-t", f"{target_dur:.6f}",
        "-c:a", "pcm_s16le",
        str(dst_wav),
    ]


def _probe_ref_dims(path: Path, ffprobe: Path) -> tuple[int, int] | None:
    if not ffprobe.is_file() or ffprobe.stat().st_size <= 100_000:
        return None
    try:
        raw = subprocess.check_output([
            str(ffprobe), "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height", "-of", "json", str(path),
        ])
        st = json.loads(raw)["streams"][0]
        w, h = int(st["width"]), int(st["height"])
        return (w, h) if w > 0 and h > 0 else None
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError):
        return None


def _build_extra_ref_args(
    raw_refs: list[Any],
    raw_ref_sizes: list[str],
    ref_image_size: str,
    ffprobe: Path,
    target_size: tuple[int, int],
) -> tuple[list[str], list[Path]]:
    if not raw_refs:
        return [], []
    ref_default = normalize_ref_size(ref_image_size or DEFAULT_REF_IMAGE_SIZE)
    parsed = [parse_ref_spec(r) for r in raw_refs]
    paths = [p for p, _ in parsed]
    if raw_ref_sizes and len(raw_ref_sizes) != len(paths):
        raise ValueError("--ref-size must match the number of --ref arguments")
    eff_sizes = (
        [normalize_ref_size(s, default=ref_default) for s in raw_ref_sizes]
        if raw_ref_sizes
        else [normalize_ref_size(sz, default=ref_default) if sz else ref_default for _, sz in parsed]
    )
    args_out: list[str] = []
    for path, raw_mode in zip(paths, eff_sizes):
        dims = _probe_ref_dims(path, ffprobe)
        if dims is not None:
            rw, rh = dims
            _, mp = resolve_ref_megapixels(
                raw_mode, rw, rh, total_refs=len(paths), target_size=target_size, default=ref_default,
            )
            args_out.extend(["--ref", f"{path}:{mp:.9f}mp" if mp > 0 else str(path)])
        else:
            args_out.extend(["--ref", str(path)])
    return args_out, paths


def build_tela_restore_cmd(
    *,
    tla: Path,
    models: Path,
    checkpoint: Path,
    text_encoder: Path,
    video_vae: Path,
    video_decoder: Path,
    video_decode_quant: str,
    audio_vae: Path,
    device: int,
    loras: list[tuple[Path, float, str]] | tuple[tuple[Path, float, str], ...],
    guide_mode: str,
    guide_mp4: Path,
    target_w: int,
    target_h: int,
    padded: int,
    sampler: str,
    steps: int | None,
    knots: tuple[float, ...] | None,
    shift: str,
    spark_on: bool,
    seed: int,
    prompt_file: Path,
    output_mp4: Path,
    audio_mode: str = "none",
    audio_path: Path | None = None,
    extra_ref_args: list[str] | tuple[str, ...] = (),
    window_args: list[str] | tuple[str, ...] = (),
) -> list[str]:
    """Build native `tela.exe render` command for LMS sharpness restoration."""
    is_latent_out = output_mp4.suffix.lower() == ".safetensors"
    cmd = [
        str(tla), "render",
        "--models", str(models),
        "--checkpoint", str(checkpoint),
        "--text-encoder", str(text_encoder),
        "--video-vae", str(video_vae),
        "--video-vae-decode", str(video_decoder),
        "--audio-vae", str(audio_vae),
        "--device", str(device),
        "--quant", "dit=int8",
        "--quant", "text=int8",
        "--quant", f"vae-video-enc={REFINE_VAE_ENCODE}",
        "--quant", f"vae-video-dec={video_decode_quant}",
    ]
    if loras:
        for lp, strength, mode in loras:
            cmd.extend(["--lora", f"{lp}:{strength:g}:{mode}"])
    else:
        cmd.extend(["--lora", "none"])

    if guide_mode == "inband_cond":
        cmd.extend(["--extend", f"{guide_mp4}:at=0:no-audio:soft"])
    elif guide_mode == "canvas_and_inband_cond":
        cmd.extend(["--canvas", str(guide_mp4), "--extend", f"{guide_mp4}:at=0:no-audio:soft"])
    elif guide_mode == "canvas_and_ref":
        cmd.extend(["--canvas", str(guide_mp4), "--ref", str(guide_mp4), *extra_ref_args])
    else:
        raise ValueError(f"Unsupported guide_mode: {guide_mode!r}")

    cmd.extend([
        "--width", str(target_w),
        "--height", str(target_h),
        "--frames", str(padded),
        *window_args,
        "--sampler", sampler,
    ])
    if knots is not None:
        cmd.extend(["--knots", ",".join(f"{k:g}" for k in knots)])
    elif steps is not None:
        cmd.extend(["--steps", str(steps)])
    else:
        raise ValueError("Either knots or steps must be specified")

    if audio_mode not in AUDIO_MODES:
        raise ValueError(f"Unsupported audio_mode: {audio_mode!r}")
    if audio_mode == "input":
        if audio_path is None:
            raise ValueError("audio_path is required when audio_mode='input'")
        audio_arg = str(audio_path)
    else:
        audio_arg = audio_mode

    cmd.extend([
        "--shift", shift,
        "--cfg", "1",
        "--spark", spark_mode(spark_on),
        "--audio", audio_arg,
        "--ref-tokens", "full",
        "--seed", str(seed),
        "--prompt", "@" + str(prompt_file),
        "--preview", "off",
        "--metadata", "none",
    ])
    if not is_latent_out:
        cmd.extend(["--crf", "0", "--pix-fmt", "yuv444p"])
    cmd.extend(["-o", str(output_mp4)])
    return cmd


def build_tela_decode_cmd(
    *,
    tla: Path,
    models: Path,
    video_decoder: Path,
    video_decode_quant: str,
    device: int,
    latent_path: Path,
    output_mp4: Path,
) -> list[str]:
    """Build native `tela.exe decode` command for an exported H3 video latent."""
    return [
        str(tla), "decode", str(latent_path),
        "--models", str(models),
        "--video-vae-decode", str(video_decoder),
        "--device", str(device),
        "--quant", f"vae-video-dec={video_decode_quant}",
        "--crf", "0",
        "--pix-fmt", "yuv444p",
        "-o", str(output_mp4),
    ]


def _save_normalized_latent(src_latent: Path, dst_latent: Path, *, target_w: int, target_h: int) -> None:
    """Validate `[1, 24, T, H/16, W/16]` float32 video latent and publish atomically."""
    import numpy as np
    from safetensors.numpy import load_file as load_np, save_file as save_np

    tensors = load_np(str(src_latent))
    key = next((k for k in ("video", "latent", "samples") if k in tensors), None)
    if key is None:
        raise KeyError(f"Missing 'video' latent tensor in {src_latent}; keys={sorted(tensors)}")
    arr = np.asarray(tensors[key], dtype=np.float32)
    if arr.ndim == 4:
        arr = arr[np.newaxis, ...]
    if arr.ndim != 5 or arr.shape[0] != 1 or arr.shape[1] != 24:
        raise ValueError(f"Invalid H3 video latent shape: {tuple(arr.shape)}")
    if tuple(arr.shape[-2:]) != (target_h // 16, target_w // 16):
        raise ValueError(
            f"Enhanced latent spatial shape {tuple(arr.shape[-2:])} does not match "
            f"{target_h // 16}x{target_w // 16}"
        )
    if not np.isfinite(arr).all():
        raise ValueError(f"Non-finite values in enhanced video latent: {src_latent}")
    dst_latent.parent.mkdir(parents=True, exist_ok=True)
    staged = dst_latent.with_name(f".{dst_latent.name}.{uuid4().hex}.part")
    try:
        save_np({"video": np.ascontiguousarray(arr, dtype=np.float32)}, str(staged))
        staged.replace(dst_latent)
    except BaseException:
        staged.unlink(missing_ok=True)
        raise


def build_publish_cmd(
    ffmpeg: Path,
    raw_tela_mp4: Path,
    src_mp4: Path,
    out_mp4: Path,
    *,
    count: int,
    has_audio: bool,
    export_crf: int = DEFAULT_EXPORT_CRF,
    export_preset: str = "fast",
) -> list[str]:
    """Trim padded output back to exact `count` frames and remux original audio losslessly."""
    cmd = [
        str(ffmpeg), "-nostdin", "-v", "error", "-y",
        "-i", str(raw_tela_mp4),
    ]
    if has_audio:
        cmd.extend(["-i", str(src_mp4), "-map", "0:v:0", "-map", "1:a:0"])
    else:
        cmd.extend(["-map", "0:v:0"])
    cmd.extend([
        "-r", str(FPS),
        "-frames:v", str(count),
        "-c:v", "libx264",
        "-crf", str(export_crf),
        "-preset", str(export_preset),
        "-pix_fmt", "yuv420p",
        *BT709_ARGS,
        "-movflags", "+faststart",
    ])
    if has_audio:
        cmd.extend(["-c:a", "copy"])
    else:
        cmd.append("-an")
    cmd.append(str(out_mp4))
    return cmd


def _build_env(work_dir: Path, vram_budget: str, gpu_limit: int) -> dict[str, str]:
    cache_dir = Path(os.environ.get("TELA_CACHE") or str(work_dir))
    return dict(
        os.environ,
        TELA_CACHE=str(cache_dir),
        TELA_OVERWRITE="0",
        COMFYUI_MODELS="off",
        TELA_VRAM_BUDGET=str(vram_budget),
        TELA_GPU_LIMIT=str(gpu_limit),
        TEMP=str(work_dir),
        TMP=str(work_dir),
        TMPDIR=str(work_dir),
    )


def _run_py_helper(python_exe: Path, code: str, args_list: list[str], env: dict[str, str]) -> str:
    proc = subprocess.run(
        [str(python_exe), "-B", "-c", code, *args_list],
        env=env,
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Python helper failed ({proc.returncode}):\n{proc.stdout}")
    return proc.stdout


def _stream_ffmpeg_frames(
    ffmpeg: Path,
    src_mp4: Path,
    dst_mp4: Path,
    *,
    width: int,
    height: int,
    write_fn: Any,
    err_log: Path,
    env: dict[str, str],
    max_input_frames: int | None = None,
) -> None:
    """Stream raw rgb24 frames from `ffmpeg` decode to `ffmpeg` lossless encode (<10 MB RAM)."""
    dec_cmd = [
        str(ffmpeg), "-nostdin", "-v", "error",
        "-i", str(src_mp4),
        *([ "-frames:v", str(int(max_input_frames)) ] if max_input_frames is not None else []),
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ]
    enc_cmd = [
        str(ffmpeg), "-nostdin", "-v", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{width}x{height}", "-r", str(FPS), "-i", "-",
        "-c:v", "libx264", "-crf", "0", "-preset", "veryfast", "-pix_fmt", "yuv444p",
        "-movflags", "+faststart", str(dst_mp4),
    ]
    frame_bytes = width * height * 3
    with err_log.open("wb") as efh:
        dec = subprocess.Popen(dec_cmd, stdout=subprocess.PIPE, stderr=efh, env=env)
        enc = subprocess.Popen(enc_cmd, stdin=subprocess.PIPE, stderr=efh, env=env)
        assert dec.stdout is not None and enc.stdin is not None
        try:
            write_fn(dec.stdout, enc.stdin, frame_bytes)
        finally:
            try:
                enc.stdin.close()
            except OSError:
                pass
            dec.stdout.close()
        dec_rc = dec.wait()
        enc_rc = enc.wait()
    if dec_rc != 0 or enc_rc != 0:
        tail = err_log.read_text(encoding="utf-8", errors="replace")[-2000:] if err_log.is_file() else ""
        raise RuntimeError(f"ffmpeg frame stream failed (dec={dec_rc}, enc={enc_rc}): {tail}")


def _read_exact(stream: Any, size: int) -> bytes:
    chunks: list[bytes] = []
    got = 0
    while got < size:
        part = stream.read(size - got)
        if not part:
            break
        chunks.append(part)
        got += len(part)
    return b"".join(chunks) if len(chunks) != 1 else chunks[0]


def _stream_dilate_video(
    ffmpeg: Path,
    src_mp4: Path,
    dst_mp4: Path,
    *,
    width: int,
    height: int,
    holds_used: list[int],
    err_log: Path,
    env: dict[str, str],
) -> None:
    def _pipe(dec_out: Any, enc_in: Any, frame_bytes: int) -> None:
        written = 0
        for i, h in enumerate(holds_used):
            buf = _read_exact(dec_out, frame_bytes)
            if len(buf) != frame_bytes:
                raise RuntimeError(f"Short frame read while dilating at frame {i}/{len(holds_used)}")
            for _ in range(int(h)):
                enc_in.write(buf)
                written += 1
    _stream_ffmpeg_frames(
        ffmpeg, src_mp4, dst_mp4, width=width, height=height, write_fn=_pipe,
        err_log=err_log, env=env, max_input_frames=len(holds_used),
    )


def _stream_recover_video(
    ffmpeg: Path,
    src_mp4: Path,
    dst_mp4: Path,
    *,
    width: int,
    height: int,
    target_indices: list[int],
    err_log: Path,
    env: dict[str, str],
) -> None:
    needed_map: dict[int, int] = {}
    for idx in target_indices:
        needed_map[int(idx)] = needed_map.get(int(idx), 0) + 1
    max_idx = max(needed_map)

    def _pipe(dec_out: Any, enc_in: Any, frame_bytes: int) -> None:
        written = 0
        for d in range(max_idx + 1):
            buf = _read_exact(dec_out, frame_bytes)
            if len(buf) != frame_bytes:
                raise RuntimeError(f"Short frame read while recovering dilated frame {d}/{max_idx}")
            copies = needed_map.get(d, 0)
            for _ in range(copies):
                enc_in.write(buf)
                written += 1
        if written != len(target_indices):
            raise RuntimeError(f"Recovered frame count mismatch: {written} != {len(target_indices)}")

    _stream_ffmpeg_frames(
        ffmpeg, src_mp4, dst_mp4, width=width, height=height, write_fn=_pipe,
        err_log=err_log, env=env, max_input_frames=max_idx + 1,
    )


def _normalize_4d_latent_file(
    src_latent: Path,
    dst_latent: Path,
    *,
    env: dict[str, str],
) -> None:
    """Save `[24, T, H/16, W/16]` float32 latent with `family=h3, fps=24` for `bin/tela.exe decode`."""
    code = (
        "import sys, torch\n"
        "from safetensors.torch import load_file, save_file\n"
        "src, dst = sys.argv[1], sys.argv[2]\n"
        "t = load_file(src)\n"
        "k = next(x for x in ('video', 'latent', 'samples') if x in t)\n"
        "v = t[k].float()\n"
        "if v.ndim == 5 and v.shape[0] == 1:\n"
        "    v = v[0]\n"
        "if not torch.isfinite(v).all():\n"
        "    raise ValueError(f'Non-finite values in dilated latent {src}')\n"
        "save_file({'video': v.contiguous()}, dst, metadata={'family': 'h3', 'fps': '24'})\n"
        "print(f'shape={tuple(v.shape)}')\n"
    )
    _run_py_helper(REGEN_PYTHON, code, [str(src_latent), str(dst_latent)], env)


def _build_chrono_dilate_plan(
    oracle_npz: Path,
    plan_json: Path,
    *,
    n_frames: int,
    max_dilated: int,
    env: dict[str, str],
) -> dict[str, Any]:
    code = (
        "import json, sys, numpy as np\n"
        f"sys.path.insert(0, {str(_TOOLS_DIR / 'temporal_desmear')!r})\n"
        "import chrono_oracle\n"
        "npz_p, out_p, n_f, max_d = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])\n"
        "data = np.load(npz_p)\n"
        "dplan = chrono_oracle.plan_dilate_holds(\n"
        "    data['slot_scores'], n_f, max_dilated_frames=max_d, ramp=True, bridge=2, pin_first=True\n"
        ")\n"
        "with open(out_p, 'w', encoding='utf-8') as fh:\n"
        "    json.dump(dplan, fh)\n"
    )
    _run_py_helper(STUDIO_PYTHON, code, [str(oracle_npz), str(plan_json), str(n_frames), str(max_dilated)], env)
    return json.loads(plan_json.read_text(encoding="utf-8"))


def _dilate_audio_chrono(
    src_wav: Path,
    dst_wav: Path,
    *,
    holds_used: list[int],
    n_dil: int,
    env: dict[str, str],
) -> None:
    holds_json = json.dumps([int(h) for h in holds_used])
    code = (
        "import json, sys\n"
        f"sys.path.insert(0, {str(_TOOLS_DIR / 'temporal_desmear')!r})\n"
        "import derope_port\n"
        "src, dst, holds_j, n_d, fps = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5])\n"
        "holds = json.loads(holds_j)\n"
        "aud_x, aud_sr = derope_port.wav_to_tensor(src)\n"
        "aud_y = derope_port.audio_smear(aud_x, aud_sr, holds, fps)\n"
        "derope_port.tensor_to_wav(dst, aud_y, aud_sr, int(round(n_d / float(fps) * aud_sr)))\n"
    )
    _run_py_helper(REGEN_PYTHON, code, [str(src_wav), str(dst_wav), holds_json, str(n_dil), str(FPS)], env)


def restore_video(args: argparse.Namespace) -> dict[str, Any]:
    """Plan, dry-run, or execute LMS sharpness restoration."""
    cfg = resolve_run_config(args)
    models = Path(args.models)
    v_models_raw = os.environ.get("TELA_MODELS") or r"V:\Tela_Models"
    v_models = Path(v_models_raw) if v_models_raw else None
    bin_dir = Path(args.bin)
    tla = resolve_tela_binary(bin_dir)
    ffmpeg, ffprobe = _resolve_ffmpeg_tools(bin_dir)

    chrono_on = bool(getattr(args, "chrono_trigger", False))
    chrono_retime_boost = float(getattr(args, "chrono_retime_boost", DEFAULT_CHRONO_RETIME_BOOST))
    if not math.isfinite(chrono_retime_boost) or chrono_retime_boost < 0.0:
        raise ValueError(f"--chrono-retime-boost must be finite and >= 0 (got {chrono_retime_boost!r})")
    chrono_max_dilated = int(getattr(args, "chrono_max_dilated_frames", 0) or 0)
    chrono_recover_pos = str(getattr(args, "chrono_recover_pos", "center") or "center").strip().lower()
    if chrono_recover_pos not in ("center", "first"):
        raise ValueError(f"--chrono-recover-pos must be 'center' or 'first' (got {chrono_recover_pos!r})")
    render_tla = RETIME_TLA if (chrono_on and chrono_retime_boost > 0.0) else tla

    src_mp4 = Path(args.input)
    out_mp4 = Path(args.output)
    if out_mp4.suffix.lower() != ".mp4":
        raise ValueError(f"--output must be a .mp4 path (got {out_mp4})")
    save_latent_raw = getattr(args, "save_latent", None)
    save_latent = Path(save_latent_raw) if save_latent_raw is not None else None
    if save_latent is not None and save_latent.suffix.lower() != ".safetensors":
        raise ValueError(f"--save-latent must be a .safetensors path (got {save_latent})")
    plan_only = bool(getattr(args, "plan_only", False))
    dry_run = bool(getattr(args, "dry_run", False))
    if not (plan_only or dry_run):
        if out_mp4.exists():
            raise FileExistsError(f"Output file already exists (refusing to overwrite): {out_mp4}")
        if save_latent is not None and save_latent.exists():
            raise FileExistsError(f"Latent output already exists (refusing to overwrite): {save_latent}")

    stream_info = probe_video(src_mp4, ffprobe, force_24fps=bool(getattr(args, "force_24fps", False)))
    src_w, src_h = stream_info["width"], stream_info["height"]
    count = stream_info["nb_frames"]
    has_audio = bool(stream_info["has_audio"])
    padded = padded_frames(count)
    target_w, target_h = resolve_target_size(
        src_w,
        src_h,
        size_arg=getattr(args, "size", None),
        megapixels=getattr(args, "megapixels", None),
    )

    raw_refs = list(getattr(args, "ref", None) or [])
    raw_ref_sizes = list(getattr(args, "ref_size", None) or [])
    ref_image_size = str(getattr(args, "ref_image_size", DEFAULT_REF_IMAGE_SIZE) or DEFAULT_REF_IMAGE_SIZE)
    extra_ref_args, ref_paths = (
        _build_extra_ref_args(raw_refs, raw_ref_sizes, ref_image_size, ffprobe, (target_w, target_h))
        if cfg["guide_mode"] == "canvas_and_ref" and raw_refs
        else ([], [])
    )

    window_frames = int(getattr(args, "window_frames", WINDOW_FRAMES) or 0)
    window_overlap = int(getattr(args, "window_overlap", 22) or 0)
    window_args = (
        ["--window-frames", str(window_frames), "--window-overlap", str(window_overlap), "--window-blend", "average"]
        if (window_frames > 0 and padded > window_frames)
        else []
    )
    chrono_dilated_cap = (
        resolve_chrono_dilated_cap(count, chrono_max_dilated, window_frames, window_overlap)
        if chrono_on
        else 0
    )
    chrono_window_args = (
        ["--window-frames", str(window_frames), "--window-overlap", str(window_overlap), "--window-blend", "average"]
        if (chrono_on and window_frames > 0 and chrono_dilated_cap > window_frames)
        else []
    )

    checkpoint = _resolve_asset(models, v_models, MODEL_FILES["curve_base"])
    text_encoder = _resolve_asset(models, v_models, MODEL_FILES["text"])
    video_vae = _resolve_asset(models, v_models, VIDEO_VAE_FP16)
    audio_vae = _resolve_asset(models, v_models, MODEL_FILES["audio_vae"])
    dec_quant, video_decoder = resolve_vae_decoder(models, v_models, getattr(args, "vae_decode", "auto"))
    # `tela_retime.exe` only renders latents in Chrono mode (decoded via `bin/tela.exe decode`),
    # and accepts int8/int8:bf16/int4 for --quant vae-video-dec.
    if chrono_on and chrono_retime_boost > 0.0 and dec_quant == "fp16":
        render_dec_quant, render_video_decoder = resolve_vae_decoder(models, v_models, "int8")
    else:
        render_dec_quant, render_video_decoder = dec_quant, video_decoder
    resolved_loras = [(_resolve_asset(models, v_models, rel), s, m) for rel, s, m in cfg["loras"]]
    if chrono_on and chrono_retime_boost > 0.0:
        resolved_loras.append((_resolve_asset(models, v_models, RETIME_LORA_REL), chrono_retime_boost, "branch"))

    required_files = [
        src_mp4, *ref_paths, tla, ffmpeg, ffprobe,
        checkpoint, text_encoder, video_vae, video_decoder, render_video_decoder, audio_vae,
        *(lp for lp, _, _ in resolved_loras),
    ]
    if chrono_on:
        required_files.extend([render_tla, CHRONO_ORACLE, STUDIO_PYTHON, REGEN_PYTHON])
    missing = [str(p) for p in dict.fromkeys(required_files) if not p.is_file()]
    if missing:
        raise FileNotFoundError("Missing required file(s):\n" + "\n".join(missing))

    temp_root = Path(os.environ.get("TEMP") or DEFAULT_TEMP_ROOT)
    if temp_root.drive.upper() == "C:":
        temp_root = DEFAULT_TEMP_ROOT
    work_dir = temp_root / f"lms_restore_{uuid4().hex[:10]}"
    src_norm_mp4 = work_dir / "src_norm.mp4"
    guide_mp4 = work_dir / "guide_staged.mp4"
    src_audio_wav = work_dir / "src_audio_exact.wav"
    input_audio_wav = work_dir / "input_audio.wav"
    prompt_file = work_dir / "prompt.txt"
    raw_latent_path = work_dir / "enhanced_latent.safetensors"
    clean_dilated_latent_path = work_dir / "enhanced_dilated_4d.safetensors"
    raw_dilated_mp4 = work_dir / "raw_dilated_out.mp4"
    raw_tela_mp4 = work_dir / "raw_tela_out.mp4"
    staged_pub_mp4 = work_dir / "published_out.mp4"
    oracle_npz = work_dir / "oracle.npz"
    dilate_plan_json = work_dir / "dilate_plan.json"
    ffmpeg_err_log = work_dir / "ffmpeg_stream_err.log"

    requested_audio_mode = str(cfg["audio_mode"])
    effective_audio_mode = requested_audio_mode
    audio_fallback_reason: str | None = None
    audio_extract_cmd: list[str] | None = None
    if requested_audio_mode == "input":
        if has_audio:
            audio_extract_cmd = build_extract_audio_cmd(
                ffmpeg, src_mp4, input_audio_wav, padded=padded,
            )
        else:
            effective_audio_mode = "none"
            audio_fallback_reason = "input has no audio stream"

    stage_cmd = build_stage_guide_cmd(
        ffmpeg, src_mp4, guide_mp4,
        src_w=src_w, src_h=src_h,
        target_w=target_w, target_h=target_h,
        count=count, padded=padded,
        force_24fps=bool(getattr(args, "force_24fps", False)),
    )
    tela_cmd = build_tela_restore_cmd(
        tla=render_tla,
        models=models,
        checkpoint=checkpoint,
        text_encoder=text_encoder,
        video_vae=video_vae,
        video_decoder=render_video_decoder,
        video_decode_quant=render_dec_quant,
        audio_vae=audio_vae,
        device=int(args.device),
        loras=resolved_loras,
        guide_mode=cfg["guide_mode"],
        guide_mp4=guide_mp4,
        target_w=target_w,
        target_h=target_h,
        padded=chrono_dilated_cap if chrono_on else padded,
        sampler=cfg["sampler"],
        steps=cfg["steps"],
        knots=cfg["knots"],
        shift=cfg["shift"],
        spark_on=cfg["spark"],
        seed=int(args.seed),
        prompt_file=prompt_file,
        output_mp4=raw_latent_path if (chrono_on or save_latent is not None) else raw_tela_mp4,
        audio_mode=effective_audio_mode,
        audio_path=input_audio_wav if effective_audio_mode == "input" else None,
        extra_ref_args=extra_ref_args,
        window_args=chrono_window_args if chrono_on else window_args,
    )
    decode_cmd = (
        build_tela_decode_cmd(
            tla=tla,
            models=models,
            video_decoder=video_decoder,
            video_decode_quant=dec_quant,
            device=int(args.device),
            latent_path=clean_dilated_latent_path if chrono_on else raw_latent_path,
            output_mp4=raw_dilated_mp4 if chrono_on else raw_tela_mp4,
        )
        if (chrono_on or save_latent is not None)
        else None
    )
    publish_cmd = build_publish_cmd(
        ffmpeg, raw_tela_mp4, src_mp4, staged_pub_mp4,
        count=count,
        has_audio=has_audio,
        export_crf=int(args.export_crf),
        export_preset=str(args.export_preset),
    )

    lora_desc = ", ".join(f"{lp.name}:{s:g}:{m}" for lp, s, m in resolved_loras) or "none"
    if cfg["guide_mode"] == "inband_cond":
        guide_desc = "AddGuide (--extend :at=0:no-audio:soft, denoise=1.0 pure noise, no --ref)"
    elif cfg["guide_mode"] == "canvas_and_inband_cond":
        guide_desc = "canvas+AddGuide (--canvas + --extend :at=0:no-audio:soft)"
    else:
        guide_desc = f"canvas+ref (--canvas + --ref{f' + {len(ref_paths)} img refs' if ref_paths else ''}, no --extend)"
    sched_desc = (
        f"knots={','.join(f'{k:g}' for k in cfg['knots'])}"
        if cfg["knots"] is not None
        else f"steps={cfg['steps']}"
    )

    plan: dict[str, Any] = {
        "preset": cfg["preset"],
        "input": str(src_mp4),
        "output": str(out_mp4),
        "save_latent": str(save_latent) if save_latent is not None else None,
        "input_size": f"{src_w}x{src_h}",
        "target_size": f"{target_w}x{target_h}",
        "frames": count,
        "padded_frames": padded,
        "window_args": chrono_window_args if chrono_on else window_args,
        "chrono_trigger": chrono_on,
        "chrono_retime_boost": chrono_retime_boost if chrono_on else 0.0,
        "chrono_recover_pos": chrono_recover_pos if chrono_on else None,
        "chrono_max_dilated_frames": chrono_max_dilated if chrono_on else 0,
        "chrono_dilated_cap": chrono_dilated_cap if chrono_on else None,
        "has_audio": has_audio,
        "audio_mode": effective_audio_mode,
        "audio_mode_requested": requested_audio_mode,
        "audio_fallback_reason": audio_fallback_reason,
        "input_audio_wav": str(input_audio_wav) if audio_extract_cmd is not None else None,
        "guide_mode": cfg["guide_mode"],
        "guide_description": guide_desc,
        "extra_refs": [str(p) for p in ref_paths],
        "loras": [{"path": str(lp), "strength": s, "mode": m} for lp, s, m in resolved_loras],
        "sampler": cfg["sampler"],
        "steps": cfg["steps"],
        "knots": list(cfg["knots"]) if cfg["knots"] is not None else None,
        "shift": cfg["shift"],
        "spark": cfg["spark"],
        "seed": int(args.seed),
        "prompt_preset": cfg["prompt_preset"],
        "prompt": cfg["prompt"],
        "vae_decoder": str(video_decoder),
        "vae_decode_quant": dec_quant,
        "vram_budget": str(args.vram_budget),
        "gpu_limit": int(args.gpu_limit),
        "binary": str(render_tla),
        "decode_binary": str(tla),
        "tela_cmd": tela_cmd,
        "decode_cmd": decode_cmd,
        "ffmpeg_cmds": [stage_cmd, *([audio_extract_cmd] if audio_extract_cmd is not None else []), publish_cmd],
        "warnings": [DRAFT_LMS_WARNING],
    }

    audio_desc = effective_audio_mode + (f" (fallback from {requested_audio_mode}: {audio_fallback_reason})" if audio_fallback_reason else "")
    chrono_desc = f" | chrono=ON(rt={chrono_retime_boost:g}, cap={chrono_dilated_cap}f, rec={chrono_recover_pos})" if chrono_on else ""
    preflight = format_preflight_summary(
        stage=f"LMS Restore 1x · {cfg['preset']}{' + Chrono Trigger' if chrono_on else ''}",
        size=f"{target_w}x{target_h}",
        frames=count,
        seed=int(args.seed),
        lora_summary=lora_desc,
        motion_repair=0.0,
        spark=spark_mode(cfg["spark"]).upper(),
        ref_tokens="full",
        ref_sizes=(f"count={len(ref_paths)}, default={ref_image_size}" if ref_paths else None),
        stage2_summary=f"{guide_desc} | prompt={cfg['prompt_preset']} | audio={audio_desc} | {cfg['sampler']} {sched_desc} | shift={cfg['shift']} | dec={video_decoder.name} ({dec_quant}) | padded={padded}f{chrono_desc}"
        + (f" | window={window_frames}/{window_overlap}" if (chrono_window_args if chrono_on else window_args) else ""),
        warnings=[DRAFT_LMS_WARNING],
    )
    print(preflight, flush=True)

    if plan_only or dry_run:
        if getattr(args, "save_plan", None):
            sp = Path(args.save_plan)
            sp.parent.mkdir(parents=True, exist_ok=True)
            sp.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(plan, indent=2, ensure_ascii=False), flush=True)
        return plan

    work_dir.mkdir(parents=True, exist_ok=True)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    env = _build_env(work_dir, str(args.vram_budget), int(args.gpu_limit))
    t0 = time.perf_counter()
    try:
        prompt_file.write_text(cfg["prompt"] + "\n", encoding="utf-8")
        used_chrono_dilation = False
        if chrono_on:
            t_c0 = time.perf_counter()
            need_norm = (target_w, target_h) != (src_w, src_h) or bool(getattr(args, "force_24fps", False))
            if need_norm:
                norm_cmd = build_stage_guide_cmd(
                    ffmpeg, src_mp4, src_norm_mp4,
                    src_w=src_w, src_h=src_h, target_w=target_w, target_h=target_h,
                    count=count, padded=count, force_24fps=bool(getattr(args, "force_24fps", False)),
                )
                subprocess.run(norm_cmd, check=True, env=env)
                oracle_src = src_norm_mp4
            else:
                oracle_src = src_mp4

            print(f"[lms_restore:chrono] analyzing optical flow ({count}f @ {target_w}x{target_h})...", flush=True)
            subprocess.run(
                [str(STUDIO_PYTHON), "-B", str(CHRONO_ORACLE), "analyze", "--video", str(oracle_src), "--out-npz", str(oracle_npz)],
                check=True,
                env=env,
            )
            dplan = _build_chrono_dilate_plan(
                oracle_npz, dilate_plan_json, n_frames=count, max_dilated=chrono_dilated_cap, env=env,
            )
            oracle_s = round(time.perf_counter() - t_c0, 2)
            holds_orig = [int(x) for x in dplan["holds_orig"]]
            holds_used = [int(x) for x in dplan["holds_used"]]
            n_dil = int(dplan["n_dilated"])
            print(
                f"[lms_restore:chrono] plan: {count}f -> {n_dil}f "
                f"(avg={dplan['avg_dilation']}x, held={dplan['held_frames']}/{count}, tail_pad={dplan['tail_pad']}, oracle={oracle_s:.1f}s)",
                flush=True,
            )
            if any(h > 1 for h in holds_orig):
                used_chrono_dilation = True
                t_prep = time.perf_counter()
                print(f"[lms_restore:chrono] streaming dilated guide ({count}f -> {n_dil}f, lossless)...", flush=True)
                _stream_dilate_video(
                    ffmpeg, oracle_src, guide_mp4,
                    width=target_w, height=target_h, holds_used=holds_used,
                    err_log=ffmpeg_err_log, env=env,
                )
                if effective_audio_mode == "input" and has_audio:
                    exact_aud_cmd = build_extract_audio_cmd(ffmpeg, src_mp4, src_audio_wav, padded=count)
                    subprocess.run(exact_aud_cmd, check=True, env=env)
                    print(f"[lms_restore:chrono] dilating audio track -> {n_dil}f duration", flush=True)
                    _dilate_audio_chrono(src_audio_wav, input_audio_wav, holds_used=holds_used, n_dil=n_dil, env=env)
                elif audio_fallback_reason:
                    print(f"[lms_restore:chrono] {audio_fallback_reason}; falling back to --audio none", flush=True)
                dilate_prep_s = round(time.perf_counter() - t_prep, 2)

                eff_win_args = (
                    ["--window-frames", str(window_frames), "--window-overlap", str(window_overlap), "--window-blend", "average"]
                    if (window_frames > 0 and n_dil > window_frames)
                    else []
                )
                tela_cmd = build_tela_restore_cmd(
                    tla=render_tla,
                    models=models,
                    checkpoint=checkpoint,
                    text_encoder=text_encoder,
                    video_vae=video_vae,
                    video_decoder=render_video_decoder,
                    video_decode_quant=render_dec_quant,
                    audio_vae=audio_vae,
                    device=int(args.device),
                    loras=resolved_loras,
                    guide_mode=cfg["guide_mode"],
                    guide_mp4=guide_mp4,
                    target_w=target_w,
                    target_h=target_h,
                    padded=n_dil,
                    sampler=cfg["sampler"],
                    steps=cfg["steps"],
                    knots=cfg["knots"],
                    shift=cfg["shift"],
                    spark_on=cfg["spark"],
                    seed=int(args.seed),
                    prompt_file=prompt_file,
                    output_mp4=raw_latent_path,
                    audio_mode=effective_audio_mode,
                    audio_path=input_audio_wav if effective_audio_mode == "input" else None,
                    extra_ref_args=extra_ref_args,
                    window_args=eff_win_args,
                )
                decode_cmd = build_tela_decode_cmd(
                    tla=tla,
                    models=models,
                    video_decoder=video_decoder,
                    video_decode_quant=dec_quant,
                    device=int(args.device),
                    latent_path=clean_dilated_latent_path,
                    output_mp4=raw_dilated_mp4,
                )
                plan["tela_cmd"] = tela_cmd
                plan["decode_cmd"] = decode_cmd
                plan["window_args"] = eff_win_args

                t_dit = time.perf_counter()
                print(f"[lms_restore:chrono] running {render_tla.name} ({cfg['preset']}, {n_dil}f, prompt={cfg['prompt_preset']}, audio={effective_audio_mode})...", flush=True)
                proc = subprocess.run(
                    tela_cmd, env=env, cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding="utf-8", errors="replace",
                )
                if proc.stdout:
                    print(proc.stdout, end="" if proc.stdout.endswith("\n") else "\n", flush=True)
                if proc.returncode != 0:
                    raise RuntimeError(f"{render_tla.name} render failed with exit code {proc.returncode}")
                dit_s = round(time.perf_counter() - t_dit, 2)
                if not raw_latent_path.is_file():
                    raise RuntimeError(f"{render_tla.name} did not produce expected latent: {raw_latent_path}")

                t_dec = time.perf_counter()
                _normalize_4d_latent_file(raw_latent_path, clean_dilated_latent_path, env=env)
                print(f"[lms_restore:chrono] decoding {n_dil}f latent with {tla.name} ({video_decoder.name}, {dec_quant})...", flush=True)
                dproc = subprocess.run(
                    decode_cmd, env=env, cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding="utf-8", errors="replace",
                )
                if dproc.stdout:
                    print(dproc.stdout, end="" if dproc.stdout.endswith("\n") else "\n", flush=True)
                if dproc.returncode != 0:
                    raise RuntimeError(f"{tla.name} decode failed with exit code {dproc.returncode}")
                mt_decode_s = round(time.perf_counter() - t_dec, 2)

                t_rec = time.perf_counter()
                r_idx = recover_chrono_indices(holds_used, count, pos=chrono_recover_pos, holds_orig=holds_orig)
                print(f"[lms_restore:chrono] recovering all {count}f ({chrono_recover_pos} of hold, full-frame LMS)...", flush=True)
                _stream_recover_video(
                    ffmpeg, raw_dilated_mp4, raw_tela_mp4,
                    width=target_w, height=target_h, target_indices=r_idx,
                    err_log=ffmpeg_err_log, env=env,
                )
                if save_latent is not None:
                    enc_src = raw_tela_mp4
                    if padded > count:
                        enc_src = work_dir / "rec_padded_for_enc.mp4"
                        pad_cmd = build_stage_guide_cmd(
                            ffmpeg, raw_tela_mp4, enc_src,
                            src_w=target_w, src_h=target_h, target_w=target_w, target_h=target_h,
                            count=count, padded=padded, force_24fps=False,
                        )
                        subprocess.run(pad_cmd, check=True, env=env)
                    rec_lat_tmp = work_dir / "rec_encoded_latent.safetensors"
                    enc_cmd = [
                        str(RETIME_TLA), "encode", str(enc_src), "-o", str(rec_lat_tmp),
                        "--video-vae", str(video_vae), "--models", str(models),
                        "--device", str(args.device), "--vram-budget", str(args.vram_budget),
                    ]
                    eproc = subprocess.run(
                        enc_cmd, env=env, cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                        text=True, encoding="utf-8", errors="replace",
                    )
                    if eproc.returncode != 0:
                        raise RuntimeError(f"Re-encode for --save-latent failed ({eproc.returncode}): {eproc.stdout}")
                    _save_normalized_latent(rec_lat_tmp, save_latent, target_w=target_w, target_h=target_h)
                recover_s = round(time.perf_counter() - t_rec, 2)
                plan["chrono_stats"] = {
                    "passthrough_undilated": False,
                    "n_dilated": n_dil,
                    "avg_dilation": dplan["avg_dilation"],
                    "held_frames": dplan["held_frames"],
                    "tail_pad": dplan["tail_pad"],
                    "recover_pos": chrono_recover_pos,
                    "stages_s": {
                        "oracle_s": oracle_s,
                        "dilate_prep_s": dilate_prep_s,
                        "dit_s": dit_s,
                        "mt_decode_s": mt_decode_s,
                        "recover_s": recover_s,
                    },
                }
            else:
                print("[lms_restore:chrono] calm clip detected -> standard un-dilated LMS pass", flush=True)
                plan["chrono_stats"] = {
                    "passthrough_undilated": True,
                    "n_dilated": padded,
                    "oracle_s": oracle_s,
                }
                tela_cmd = build_tela_restore_cmd(
                    tla=tla, models=models, checkpoint=checkpoint, text_encoder=text_encoder,
                    video_vae=video_vae, video_decoder=video_decoder, video_decode_quant=dec_quant,
                    audio_vae=audio_vae, device=int(args.device),
                    loras=[(_resolve_asset(models, v_models, rel), s, m) for rel, s, m in cfg["loras"]],
                    guide_mode=cfg["guide_mode"], guide_mp4=guide_mp4,
                    target_w=target_w, target_h=target_h, padded=padded,
                    sampler=cfg["sampler"], steps=cfg["steps"], knots=cfg["knots"], shift=cfg["shift"],
                    spark_on=cfg["spark"], seed=int(args.seed), prompt_file=prompt_file,
                    output_mp4=raw_latent_path if save_latent is not None else raw_tela_mp4,
                    audio_mode=effective_audio_mode,
                    audio_path=input_audio_wav if effective_audio_mode == "input" else None,
                    extra_ref_args=extra_ref_args, window_args=window_args,
                )
                decode_cmd = (
                    build_tela_decode_cmd(
                        tla=tla, models=models, video_decoder=video_decoder, video_decode_quant=dec_quant,
                        device=int(args.device), latent_path=raw_latent_path, output_mp4=raw_tela_mp4,
                    )
                    if save_latent is not None
                    else None
                )
                plan["tela_cmd"] = tela_cmd
                plan["decode_cmd"] = decode_cmd

        if not used_chrono_dilation:
            print(f"[lms_restore] staging guide: {src_w}x{src_h}x{count}f -> {target_w}x{target_h}x{padded}f", flush=True)
            subprocess.run(stage_cmd, check=True, env=env)
            if audio_extract_cmd is not None:
                print(f"[lms_restore] extracting input/draft audio -> {input_audio_wav.name} (padded to {padded / float(FPS):.3f}s)", flush=True)
                subprocess.run(audio_extract_cmd, check=True, env=env)
            elif audio_fallback_reason:
                print(f"[lms_restore] {audio_fallback_reason}; falling back to --audio none", flush=True)

            print(f"[lms_restore] running {Path(tela_cmd[0]).name} ({cfg['preset']}, prompt={cfg['prompt_preset']}, audio={effective_audio_mode})...", flush=True)
            proc = subprocess.run(
                tela_cmd,
                env=env,
                cwd=str(ROOT),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if proc.stdout:
                print(proc.stdout, end="" if proc.stdout.endswith("\n") else "\n", flush=True)
            if proc.returncode != 0:
                raise RuntimeError(f"tela render failed with exit code {proc.returncode}")
            if decode_cmd is not None and save_latent is not None:
                if not raw_latent_path.is_file():
                    raise RuntimeError(f"tela render did not produce expected latent: {raw_latent_path}")
                print(f"[lms_restore] decoding enhanced latent -> {raw_tela_mp4.name}", flush=True)
                dproc = subprocess.run(
                    decode_cmd,
                    env=env,
                    cwd=str(ROOT),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                if dproc.stdout:
                    print(dproc.stdout, end="" if dproc.stdout.endswith("\n") else "\n", flush=True)
                if dproc.returncode != 0:
                    raise RuntimeError(f"tela decode failed with exit code {dproc.returncode}")
                _save_normalized_latent(raw_latent_path, save_latent, target_w=target_w, target_h=target_h)
        if not raw_tela_mp4.is_file():
            raise RuntimeError(f"tela render did not produce expected output: {raw_tela_mp4}")

        print(f"[lms_restore] publishing exact {count}f (audio={'copy' if has_audio else 'none'}) -> {out_mp4}", flush=True)
        subprocess.run(publish_cmd, check=True, env=env)
        publish_video(staged_pub_mp4, out_mp4)
        elapsed = time.perf_counter() - t0
        print(f"[lms_restore] done in {elapsed:.1f}s -> {out_mp4}", flush=True)

        plan["elapsed_s"] = round(elapsed, 2)
        plan["output_bytes"] = out_mp4.stat().st_size
        if getattr(args, "save_plan", None):
            sp = Path(args.save_plan)
            sp.parent.mkdir(parents=True, exist_ok=True)
            sp.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")
        return plan
    finally:
        if not bool(getattr(args, "keep_temp", False)):
            shutil.rmtree(work_dir, ignore_errors=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Second-pass video sharpness restoration using MiniMax H3 LMS LoRA."
    )
    parser.add_argument("--input", "-i", required=True, type=Path, help="Input 24 fps MP4 video.")
    parser.add_argument("--output", "-o", required=True, type=Path, help="Output MP4 path (must not exist).")
    parser.add_argument(
        "--preset",
        choices=tuple(PRESETS),
        default=DEFAULT_PRESET,
        help=f"Restoration preset (default: {DEFAULT_PRESET}).",
    )
    parser.add_argument("--models", type=Path, default=Path(r"M:\Models"), help="Base models root.")
    parser.add_argument("--bin", type=Path, default=ROOT / "bin", help="Directory containing tela.exe / ffmpeg.")
    parser.add_argument("--size", type=str, default=None, help="Explicit WIDTHxHEIGHT output (multiple of 32).")
    parser.add_argument("--megapixels", type=float, default=None, help="Target megapixels (e.g. 0.59).")
    parser.add_argument("--ref", action="append", type=str, default=[], help="Optional ordered <Picture N> image refs for canvas_and_ref preset.")
    add_ref_size_options(parser)
    parser.add_argument("--lms-strength", type=float, default=None, help="Override LMS LoRA weight (>= 0).")
    parser.add_argument(
        "--lora-backbone",
        choices=LORA_BACKBONES,
        default="preset",
        help="Override turbo backbone LoRA paired with LMS (default: preset).",
    )
    parser.add_argument("--steps", type=int, default=None, help="Override Euler step count (when not using knots).")
    parser.add_argument("--knots", type=str, default=None, help="Explicit comma-separated sigma knots ending at 0.")
    parser.add_argument("--shift", type=str, default=None, help="Override video/audio sigma shift (e.g. 12/3 or 6/6).")
    parser.add_argument(
        "--guide-mode",
        choices=("auto", *GUIDE_MODES),
        default="auto",
        help="Override guide conditioning mode (default: auto from preset).",
    )
    parser.add_argument(
        "--audio-mode",
        choices=("auto", *AUDIO_MODES, *sorted(AUDIO_MODE_ALIASES)),
        default="auto",
        help="Tela --audio modality during DiT sampling: auto (preset default: 'input' for ours_taomate_ref, "
             "'generate' for author_lms*), input/draft (feed audio directly from --input MP4, falls back to none if silent), "
             "none, or generate. Original audio is always remuxed on publish.",
    )
    parser.add_argument(
        "--prompt-preset",
        choices=PROMPT_PRESET_CHOICES,
        default=DEFAULT_PROMPT_PRESET,
        help="Interactive LMS prompt preset (default: author_photo). Choices: "
             + ", ".join(PROMPT_PRESET_CHOICES)
             + ". Overridden verbatim by --prompt / --prompt-file.",
    )
    parser.add_argument("--prompt", type=str, default=None, help="Full prompt override (replaces preset text verbatim).")
    parser.add_argument("--prompt-file", type=Path, default=None, help="Full prompt override from UTF-8 file (replaces preset text verbatim).")
    parser.add_argument("--scene-prompt", type=str, default=None, help="Optional scene description appended to the selected --prompt-preset.")
    parser.add_argument("--scene-prompt-file", type=Path, default=None, help="Optional UTF-8 file appended to the selected --prompt-preset.")
    parser.add_argument("--save-latent", type=Path, default=None, help="Optional .safetensors path to save the enhanced video latent.")
    parser.add_argument("--window-frames", type=int, default=WINDOW_FRAMES, help=f"Temporal window width for long clips (default: {WINDOW_FRAMES}).")
    parser.add_argument("--window-overlap", type=int, default=22, help="Temporal window overlap frames (default: 22).")
    parser.add_argument(
        "--chrono-trigger",
        action="store_true",
        help="Run adaptive 1x-4x Chrono Trigger temporal dilation + H3-Re-Time-v1 inside the LMS pass.",
    )
    parser.add_argument(
        "--chrono-retime-boost",
        type=float,
        default=DEFAULT_CHRONO_RETIME_BOOST,
        help=f"H3-Re-Time-v1 :branch strength when --chrono-trigger is enabled (default: {DEFAULT_CHRONO_RETIME_BOOST}).",
    )
    parser.add_argument(
        "--chrono-max-dilated-frames",
        type=int,
        default=0,
        help="Optional dilated frame cap for --chrono-trigger (0 = auto ~2.92x window-snapped).",
    )
    parser.add_argument(
        "--chrono-recover-pos",
        choices=("center", "first"),
        default="center",
        help="Sub-frame position recovered from each dilated hold (default: center).",
    )
    parser.add_argument(
        "--vae-decode",
        choices=("auto", "mt_fp16", "stock_fp16", "int8"),
        default="auto",
        help="Video VAE decoder selection (default: auto -> H3-VAE-MT FP16 if installed).",
    )
    parser.add_argument("--seed", type=int, default=42, help="Random seed (default: 42).")
    parser.add_argument("--device", type=int, default=0, help="CUDA device index.")
    parser.add_argument("--vram-budget", type=str, default=DEFAULT_VRAM_BUDGET, help="Tela VRAM budget (default: 18gb).")
    parser.add_argument("--gpu-limit", type=int, default=DEFAULT_GPU_LIMIT, help="Tela GPU duty limit %% (default: 80).")
    parser.add_argument("--export-crf", type=int, default=DEFAULT_EXPORT_CRF, help="Final H.264 CRF (default: 14).")
    parser.add_argument("--export-preset", type=str, default="fast", help="Final H.264 preset (default: fast).")
    parser.add_argument("--force-24fps", action="store_true", help="Resample non-24fps input to 24 fps.")
    parser.add_argument("--plan-only", action="store_true", help="Print plan JSON without running ffmpeg or tela.")
    parser.add_argument("--dry-run", action="store_true", help="Alias for --plan-only.")
    parser.add_argument("--save-plan", type=Path, default=None, help="Save plan/report JSON to path.")
    parser.add_argument("--keep-temp", action="store_true", help="Keep temporary work directory on V:.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.ref or args.ref_size:
        resolve_ref_size_options(parser, args)
    restore_video(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
