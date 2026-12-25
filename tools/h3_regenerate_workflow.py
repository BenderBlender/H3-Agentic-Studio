"""Run the versioned Open H3 Regenerate workflow through Tela's native latent API."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Literal, get_args
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_VERSION = 10
DISTANCE_DLL = "h3_distance.dll"
FPS = 24
MAX_FRAMES = 360
REFINE_SEED = 1766580932
WINDOW_FRAMES = 124
START_SIGMA = 0.48
DEFAULT_REFINE_STEPS = 5
REFINE_LATE_POINTS = {3: (), 4: (0.5,), 5: (0.75, 0.25)}
# Float32 knots measured from the six-step Turbo v4 draft at shift 12/3.
# The tested primary Sigma Refiner preserves those knots and adds 0.5771114 before zero.
DRAFT_SIGMAS = (1.0, 0.9836066365242004, 0.9599999785423279, 0.9230769276618958,
                0.8571428060531616, 0.7058823704719543, 0.0)
DRAFT_REFINED_SIGMAS = (*DRAFT_SIGMAS[:-1], 0.5771114230155945, DRAFT_SIGMAS[-1])
SCHEDULES = {
    0.909375: (0.909375, 6 / 7, 2 / 3, 0.0),
    0.8: (0.8, 24 / 35, 0.48, 0.0),
    0.48: (0.48, 0.36, 0.12, 0.0),
    0.32: (0.32, 0.24, 0.08, 0.0),
}
SIZES = {"16:9": ("1344x768", "2560x1440"), "21:9": ("1344x576", "2688x1152")}
MODEL_FILES = {
    "checkpoint": "diffusion_models/H3/minimax_h3_fl2va_pruned_int8_convrot.safetensors",
    "curve_base": "diffusion_models/H3/minimax_h3_ref2va_pruned_int8_convrot.safetensors",
    "text": "text_encoders/H3/qwen3vl_32b_minimax_h3_int8_convrot.safetensors",
    "vae": "vae/H3/minimax_h3_video_vae_fp16.safetensors",
    "video_decoder": "vae/H3/int8/minimax_h3_video_vae_int8_convrot.safetensors",
    "audio_vae": "vae/H3/minimax_h3_audio_vae_fp32.safetensors",
    "lora": "loras/Open-H3-Regenerate/open_h3_regenerate_2k_lora.safetensors",
    "curves": "loras/Open-H3-Regenerate/sharp_curve_branches.safetensors",
    "upscaler": "latent_upscale_models/minimax_h3_latent_upscaler_3d_bf16.safetensors",
}
DRAFT_LORAS = (
    ("minimax_h3_turbo_v4_step600_ema_fl2va_tela_overlay.safetensors", "fold"),
    ("minimax_h3_turbo_v4_step600_ema_fl2va_tela.safetensors", "branch"),
)
PDD_LORAS = (
    ("minimax_h3_fl2va_pdd_acc_8step_tela_overlay.safetensors", "fold"),
    ("minimax_h3_fl2va_pdd_acc_8step_tela.safetensors", "branch"),
)
StudioDraft = Literal["turbo_8step_dynamic_cfg", "turbo_8step", "turbo_v4", "turbo_v4_mr05"]
DYNAMIC_PROFILE: StudioDraft = "turbo_8step_dynamic_cfg"
DEFAULT_DRAFT_PROFILE = DYNAMIC_PROFILE
TURBO_8_PROFILES = (DYNAMIC_PROFILE, "turbo_8step")
TURBO_V4_PROFILES = ("turbo_v4", "turbo_v4_mr05")
MOTION_REPAIR_LORA = "loras/H3/MiniMax-H3-General-Motion-Continuity-Repair/Motion_Repair.safetensors"
MOTION_REPAIR_DEFAULT_STRENGTH = 0.5
MOTION_REPAIR_WARNING = (
    "WARNING: Motion_Repair is ON — it improves sharpness/stability (lap_var +47%), "
    "but slightly alters camera trajectory vs the uploaded video reference. "
    "Confirm with the user whether Motion_Repair should stay ON or be turned OFF."
)
DraftLmsMode = Literal["auto", "on", "off"]
DraftTemporalUpscaleMode = Literal["off", "lms_chrono", "chrono_lms_chrono_hq", "chrono_trigger"]
DEFAULT_DRAFT_TEMPORAL_UPSCALE: DraftTemporalUpscaleMode = "off"
TEMPORAL_UPSCALE_WARNING = (
    "NOTE: Temporal Upscale (Skill #12 v2.1): default `lms_chrono` runs Chrono dilation 1x-4x + ReTime 0.40 "
    "INSIDE the LMS Enhance 1x pass (single pass, ~28.9 min / 15 s vs 40.4 min, commercial-clean, preserves "
    "sharpness + ramp vibration); `chrono_lms_chrono_hq` runs 2-pass Chrono v3 -> LMS Chrono (~56.5 min / 15 s, "
    "#1 sharpness & details); `chrono_trigger` runs raw Chrono v3 + optional standard LMS. "
    "Calm drafts stay on fast un-dilated LMS 1x (`off`, ~12.8 min / 15 s)."
)
DraftLmsPreset = Literal["ours_taomate_ref", "author_lms", "author_lms_13"]
DraftLmsPromptPreset = Literal["author_photo", "cartoon_2d", "stylized_3d", "neutral_preserve", "preserve_dialogue", "custom"]
DraftLmsAudioMode = Literal["auto", "input", "none", "generate"]
DEFAULT_DRAFT_LMS_ENHANCE: DraftLmsMode = "auto"
DEFAULT_DRAFT_LMS_PRESET: DraftLmsPreset = "ours_taomate_ref"
DEFAULT_DRAFT_LMS_PROMPT_PRESET: DraftLmsPromptPreset = "author_photo"
DEFAULT_DRAFT_LMS_AUDIO_MODE: DraftLmsAudioMode = "auto"
DRAFT_LMS_PRESETS: tuple[DraftLmsPreset, ...] = get_args(DraftLmsPreset)
DRAFT_LMS_PROMPT_PRESETS: tuple[DraftLmsPromptPreset, ...] = get_args(DraftLmsPromptPreset)
DRAFT_LMS_AUDIO_MODES: tuple[DraftLmsAudioMode, ...] = get_args(DraftLmsAudioMode)
LMS_RESTORE_LORA = "loras/H3/Minimax-H3-ComfyUI/loras/minimax_h3_lms_v1.0_r64.safetensors"
TAOMATE_RESTORE_LORA = "loras/H3/TaoMate-H3/KJ/minimax_h3_taomate_3step_lora_avg_rank_19_bf16.safetensors"
DRAFT_LMS_WARNING = (
    "NOTE: Draft LMS Enhance 1x (TaoMate 1.0 + LMS 0.85/1.0/1.3) is ON by default "
    "(including before 2K upscaling, +7..24% Tessera HQ6 detail): adds +4..12 min render time "
    "and temporally blends 1-frame VHS/glitch flashes (apply post-glitches AFTER LMS, pick "
    "author_lms to preserve source color flashes, or set off for fast raw drafts)."
)
DRAFT_CFG_DLL = "h3_draft_cfg.dll"
X2_FILENAME = "MiniMax-H3-X2-Detail-v1.safetensors"
X2_FAST_NODE = "custom_nodes/ComfyUI-MiniMaxH3_LatentUpscaler/vae_decode.py"
X2_SETTINGS = dict(tiling=True, tile_size=256, tile_overlap=64, output_device="cpu", temporal_tiling=False)
DYNAMIC_CFG_BASE = 1.1
DYNAMIC_CFG_SCHEDULE = "0.9 1.1 3.0 0.0"
DEFAULT_DRAFT_SIGMA_REFINER = True
DRAFT_SPARK = False
# INT8 accumulates reference normalization statistics in variable order on the GPU.
DRAFT_VAE_ENCODE = "fp16"
REFINE_VAE_ENCODE = "fp16"
DEFAULT_REF_IMAGE_SIZE = "comfy_max"
LEGACY_REF_IMAGE_MP = 1.5
REF_MAX_SHORT_EDGE = 2048
REFINE_SPARK = True
DEFAULT_DRAFT_DISTANCE_ATTENTION = False
DRAFT_PROFILES = (*get_args(StudioDraft), "base_25", "pdd_8step")
STUDIO_DRAFT_STRENGTH = {DYNAMIC_PROFILE: 0.8, "turbo_8step": 0.8, "turbo_v4": 1.0, "turbo_v4_mr05": 1.0}
TURBO_8STEP_LORA = "loras/H3/Minimax-h3-Turbo/minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors"
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".jfif", ".webp", ".bmp", ".tif", ".tiff"}
IC_ROOT = ROOT / "work/regenerate/ic"
IC_LORA_ROOT = Path(os.environ.get("TELA_MODELS") or r"V:\Tela_Models") / "loras" / "Open-H3-Regenerate-IC"
IC_FILES = {
    "ic_worker": IC_ROOT / "bin/tela_ic.exe",
    "ic": IC_LORA_ROOT / "open_h3_regenerate_2k_ic_lora.safetensors",
    "ic_time": IC_LORA_ROOT / "time.safetensors",
    "hyperflow": IC_LORA_ROOT / "hyperflow.safetensors",
    "sharp": IC_LORA_ROOT / "sharp.safetensors",
    "silence": IC_ROOT / "assets/silence_audio_124f.safetensors",
}
IC_GRID = (1.0, 0.9939097762107849, 0.9842875003814697, 0.9660636782646179,
           0.9230769276618958, 0.8349423408508301, 0.6968520283699036, 0.4687533378601074, 0.0)
IC_STEPS = {"up3": 3, "up3_full": 3, "up4": 4, "up4_nosharp": 4, "hf8": 8}
IC_NO_SHARP_SAMPLERS = frozenset({"up4_nosharp"})


def ic_uses_sharp(ic_sampler: str | None) -> bool:
    return bool(ic_sampler) and ic_sampler not in IC_NO_SHARP_SAMPLERS


DEFAULT_IC_SAMPLER = "up4_nosharp"
DEFAULT_VIDEO_PIPELINE = "open_h3_regenerate_ic_" + DEFAULT_IC_SAMPLER
IC_PIPELINES = {"open_h3_regenerate_ic_" + name: name for name in IC_STEPS}
IC_TASK = ("Enhance <Video 1> into a high-quality version of the same video. "
           "Preserve the scene, objects, camera motion, timing, and composition of every frame. "
           "Restore fine details and remove degradation. Do not continue or change the scene.")


def ic_prompt(text: str) -> str:
    return IC_TASK + "\n\nScene description: " + text.strip()


def recipe_paths(models: Path, ic_sampler: str | None) -> dict[str, Path]:
    paths = {key: models / value for key, value in MODEL_FILES.items()}
    if ic_sampler:
        paths.pop("lora")
        paths.pop("curves")
        if ic_sampler == "hf8":
            paths.pop("upscaler")
        paths.update(IC_FILES)
        if not ic_uses_sharp(ic_sampler):
            paths.pop("sharp", None)
        if ic_sampler == "up3_full":
            paths["ic_worker"] = IC_ROOT / "bin_full/tela_ic.exe"
    return paths


VideoPipeline = Literal["standard", "open_h3_regenerate", "open_h3_regenerate_3_steps",
                        "open_h3_regenerate_sigma", "open_h3_regenerate_relay",
                        "open_h3_regenerate_ic_up3", "open_h3_regenerate_ic_up3_full",
                        "open_h3_regenerate_ic_up4", "open_h3_regenerate_ic_up4_nosharp",
                        "open_h3_regenerate_ic_hf8"]
REFINE_STEPS_BY_PIPELINE = {
    "open_h3_regenerate": DEFAULT_REFINE_STEPS,
    "open_h3_regenerate_3_steps": 3,
    "open_h3_regenerate_sigma": 4,
    "open_h3_regenerate_relay": DEFAULT_REFINE_STEPS,
    **{key: IC_STEPS[value] for key, value in IC_PIPELINES.items()},
}


def default_video_pipeline(submode: str = "standard", *, classic: bool = False) -> str:
    if submode in ("fl2va", "inpaint", "shots"):
        return "standard"
    return "open_h3_regenerate" if classic else DEFAULT_VIDEO_PIPELINE


def relay_windows(prompt: str, frames: int) -> tuple[int, int]:
    """Choose an overlapping Tela window for each of two or three prompt segments."""
    parts = [part.strip() for part in prompt.split("||")]
    if len(parts) not in (2, 3) or not all(parts):
        raise ValueError("Enter two or three nonempty prompts separated by ||.")
    total = 2 + 5 * max(0, (frames - 5 + 16) // 17)
    for width in range(12, total, 5):
        # Tela rounds explicit overlap to at least five latent cells and uses a stride in groups of five.
        strides = [stride for stride in range(5, width - 4, 5)
                   if (total - width + stride - 1) // stride + 1 == len(parts)]
        if strides:
            stride = min(strides, key=lambda value: abs(total - width - (len(parts) - 1) * value))
            return (width - 2) // 5 * 17 + 5, round((width - stride) * 17 / 5)
    raise ValueError("Increase the duration to fit the selected prompt segments.")


def tail_inputs(first: Path | None, last: Path | None) -> list[tuple[str, Path]]:
    return [(end, path) for end, path in (("first", first), ("last", last)) if path is not None]


@dataclass(frozen=True)
class DraftSettings:
    sigmas: tuple[float, ...]
    loras: tuple[tuple[Path, str], ...]
    native_steps: int | None = None
    spark: bool = DRAFT_SPARK
    extra_loras: tuple[tuple[Path, float, str], ...] = ()


def resolve_motion_repair_strength(profile: str, raw: float | None = None) -> float:
    if raw is None:
        return MOTION_REPAIR_DEFAULT_STRENGTH if profile == "turbo_v4_mr05" else 0.0
    val = float(raw)
    if not math.isfinite(val) or val < 0.0 or val > 2.0:
        raise ValueError(f"--draft-motion-repair must be between 0.0 and 2.0 (got {raw!r})")
    return val


def normalize_draft_temporal_upscale(
    raw: str | bool | None, default: str = DEFAULT_DRAFT_TEMPORAL_UPSCALE,
) -> DraftTemporalUpscaleMode:
    if isinstance(raw, bool):
        return "lms_chrono" if raw else "off"
    text = str(raw if raw is not None else "").strip().lower()
    if not text:
        text = str(default).strip().lower()
    if text in ("off", "none", "0", "false"):
        return "off"
    if text in ("lms_chrono", "on", "auto", "default", "1", "true"):
        return "lms_chrono"
    if text in ("chrono_lms_chrono_hq", "chrono_hq", "hq"):
        return "chrono_lms_chrono_hq"
    if text in ("chrono_trigger", "chrono", "chrono_raw"):
        return "chrono_trigger"
    raise ValueError(
        f"Unsupported draft temporal upscale mode: {raw!r} "
        "(expected off, lms_chrono, chrono_lms_chrono_hq, or chrono_trigger)"
    )


def normalize_draft_lms_mode(raw: str | bool | None, default: str = DEFAULT_DRAFT_LMS_ENHANCE) -> DraftLmsMode:
    if isinstance(raw, bool):
        return "on" if raw else "off"
    text = str(raw if raw is not None else "").strip().lower()
    if not text:
        text = str(default).strip().lower()
    if text not in ("auto", "on", "off"):
        raise ValueError(f"Unsupported draft LMS enhance mode: {raw!r} (expected auto, on, or off)")
    return text  # type: ignore[return-value]


def normalize_draft_lms_preset(raw: str | None, default: str = DEFAULT_DRAFT_LMS_PRESET) -> DraftLmsPreset:
    text = str(raw if raw is not None else "").strip().lower()
    if not text:
        text = str(default).strip().lower()
    if text not in DRAFT_LMS_PRESETS:
        raise ValueError(
            f"Unsupported draft LMS preset: {raw!r} (expected {', '.join(DRAFT_LMS_PRESETS)})"
        )
    return text  # type: ignore[return-value]


def normalize_draft_lms_prompt_preset(
    raw: str | None, default: str = DEFAULT_DRAFT_LMS_PROMPT_PRESET,
) -> DraftLmsPromptPreset:
    text = str(raw if raw is not None else "").strip().lower()
    if not text:
        text = str(default).strip().lower()
    if text not in DRAFT_LMS_PROMPT_PRESETS:
        raise ValueError(
            f"Unsupported draft LMS prompt preset: {raw!r} (expected {', '.join(DRAFT_LMS_PROMPT_PRESETS)})"
        )
    return text  # type: ignore[return-value]


def normalize_draft_lms_audio_mode(
    raw: str | None, default: str = DEFAULT_DRAFT_LMS_AUDIO_MODE,
) -> DraftLmsAudioMode:
    text = str(raw if raw is not None else "").strip().lower()
    if not text:
        text = str(default).strip().lower()
    if text == "draft":
        text = "input"
    if text not in DRAFT_LMS_AUDIO_MODES:
        raise ValueError(
            f"Unsupported draft LMS audio mode: {raw!r} (expected {', '.join(DRAFT_LMS_AUDIO_MODES)})"
        )
    return text  # type: ignore[return-value]


def resolve_draft_lms_enhance(mode: str | bool | None, *, draft_only: bool = False, has_assets: bool = True) -> bool:
    eff = normalize_draft_lms_mode(mode)
    if eff == "on":
        return True
    if eff == "off":
        return False
    return bool(has_assets)


def _expand_lms_model_roots(roots: list[Path]) -> list[Path]:
    out: list[Path] = []
    seen: set[Path] = set()
    host_roots = {Path(r"M:\Models").resolve(), Path(r"V:\Tela_Models").resolve()}
    add_host_alts = False
    for r in roots:
        try:
            rr = r.resolve()
        except OSError:
            rr = r
        if rr not in seen:
            seen.add(rr)
            out.append(r)
        if rr in host_roots:
            add_host_alts = True
    if add_host_alts:
        for alt in (Path(r"M:\Models"), Path(r"V:\Tela_Models")):
            try:
                ar = alt.resolve()
            except OSError:
                ar = alt
            if ar not in seen:
                seen.add(ar)
                out.append(alt)
    return out


def find_lms_enhance_assets(roots: list[Path], preset: str = DEFAULT_DRAFT_LMS_PRESET) -> dict[str, Path] | None:
    _ = normalize_draft_lms_preset(preset)
    search_roots = _expand_lms_model_roots([r for r in roots if r])
    rels = {
        "curve_base": MODEL_FILES["curve_base"],
        "taomate": TAOMATE_RESTORE_LORA,
        "lms": LMS_RESTORE_LORA,
    }
    found: dict[str, Path] = {}
    for key, rel in rels.items():
        for root in search_roots:
            cand = root / rel
            if cand.is_file():
                found[key] = cand
                break
        if key not in found:
            return None
    return found


def format_preflight_summary(
    *,
    stage: str,
    size: str,
    frames: int | None = None,
    seed: int | str | None = None,
    draft_profile: str | None = None,
    lora_summary: str | None = None,
    motion_repair: float = 0.0,
    sigma_refiner: bool | None = None,
    distance_attention: str | bool | None = None,
    draft_lms_enhance: str | None = None,
    spark: str | None = None,
    ref_tokens: str = "full",
    ref_sizes: str | None = None,
    stage2_summary: str | None = None,
    warnings: list[str] | tuple[str, ...] = (),
) -> str:
    """Format a concise, readable pre-flight summary of active enhancers and parameters."""
    lines = [
        f"========== PRE-FLIGHT ENHANCERS ({stage}) ==========",
        f"  Target: {size}" + (f" | {frames}f" if frames is not None else "") + (f" | seed={seed}" if seed is not None else ""),
    ]
    if draft_profile:
        lines.append(f"  Draft profile: {draft_profile}")
    if lora_summary:
        lines.append(f"  LoRAs: {lora_summary}")
    lines.append(f"  Motion_Repair: {'ON (' + f'{motion_repair:g}' + ':branch)' if motion_repair > 0 else 'OFF'}")
    if sigma_refiner is not None:
        lines.append(f"  Draft Sigma Refiner: {'ON (+1 final step)' if sigma_refiner else 'OFF'}")
    if distance_attention is not None:
        da_txt = ("OFF" if not distance_attention else (str(distance_attention) if isinstance(distance_attention, str) else "ON"))
        lines.append(f"  Distance Attention: {da_txt}")
    if draft_lms_enhance is not None:
        lines.append(f"  Draft LMS Enhance 1x: {draft_lms_enhance}")
    if spark is not None:
        lines.append(f"  Spark: {spark}")
    lines.append(f"  CodecOPSD (--ref-tokens): {ref_tokens}")
    if ref_sizes:
        lines.append(f"  Refs: {ref_sizes}")
    if stage2_summary:
        lines.append(f"  Stage 2: {stage2_summary}")
    all_warnings = list(warnings)
    if motion_repair > 0 and not any("Motion_Repair" in w for w in all_warnings):
        all_warnings.insert(0, MOTION_REPAIR_WARNING)
    for w in all_warnings:
        lines.append(f"  [!] {w}")
    lines.append("====================================================")
    return "\n".join(lines)


def spark_mode(enabled: bool) -> str:
    return "on" if enabled else "off"


def workflow_python() -> Path:
    override = os.environ.get("TELA_REGENERATE_PYTHON")
    if override:
        return Path(override).expanduser().resolve()
    installed = ROOT / "work" / "regenerate" / "python" / "python.exe"
    return installed if installed.is_file() else Path(sys.executable)


def x2_model(roots: list[Path]) -> Path | None:
    for root in roots:
        for folder in ("vae/H3/04_MiniMax-H3-X2-Detail-v1", "vae/H3", "vae"):
            candidate = root / folder / X2_FILENAME
            if candidate.is_file():
                return candidate
    return None


def x2_runtime() -> tuple[Path, Path]:
    if __package__:
        from .tela_x2_runner import DEFAULT_COMFYUI_DIR, DEFAULT_X2_PYTHON
    else:
        from tela_x2_runner import DEFAULT_COMFYUI_DIR, DEFAULT_X2_PYTHON
    return (Path(os.getenv("TELA_X2_PYTHON") or DEFAULT_X2_PYTHON),
            Path(os.getenv("TELA_COMFYUI_DIR") or DEFAULT_COMFYUI_DIR))


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def publish_video(source: Path, output: Path) -> None:
    # Stage outside the private work directory so the final file inherits the output folder's ACL.
    staged = output.with_name(f".{output.name}.{uuid4().hex}.part")
    stream = staged.open("xb")
    try:
        with stream, source.open("rb") as source_stream:
            shutil.copyfileobj(source_stream, stream)
        if os.name == "nt":
            # Same directory, atomic publication. Windows refuses an existing target.
            staged.rename(output)
        else:
            with staged.open("rb") as src, output.open("xb") as dst:
                shutil.copyfileobj(src, dst)
    finally:
        staged.unlink(missing_ok=True)


def publish_bundle(source: Path, destination: Path) -> None:
    # Stage outside the private TemporaryDirectory so the published bundle and all
    # nested files inherit the output folder's ACL instead of a private 0700 DACL.
    staged = destination.with_name(f".{destination.name}.{uuid4().hex}.part")
    staged.mkdir()
    try:
        for root, dirs, files in os.walk(source):
            rel = Path(root).relative_to(source)
            for dirname in dirs:
                (staged / rel / dirname).mkdir(exist_ok=True)
            for filename in files:
                src_file = Path(root) / filename
                dst_file = staged / rel / filename
                with src_file.open("rb") as src_stream, dst_file.open("xb") as dst_stream:
                    shutil.copyfileobj(src_stream, dst_stream)
        staged.rename(destination)
    except BaseException:
        shutil.rmtree(staged, ignore_errors=True)
        raise


def refine_sigmas(start: float, add_low_noise_step: bool | None = None, *,
                  steps: int | None = None) -> tuple[float, ...]:
    if steps is None:
        steps = DEFAULT_REFINE_STEPS if add_low_noise_step is None else 3 + int(add_low_noise_step)
    sigmas = SCHEDULES[start]
    if start in (0.48, 0.32):
        # Keep the three tested low-noise intervals. Subdivide the widest ones first.
        a, b, c, end = sigmas
        return {3: sigmas, 4: (a, b, round((b+c)/2, 8), c, end),
                5: (a, round((a+b)/2, 8), b, round((b+c)/2, 8), c, end)}[steps]
    return (*sigmas[:-1], *(sigmas[-2] * fraction for fraction in REFINE_LATE_POINTS[steps]), sigmas[-1])


def add_refine_step_options(parser: argparse.ArgumentParser) -> None:
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--ic-sampler", choices=IC_STEPS,
                         help=f"Ref2VA IC with the original draft as video context (default: {DEFAULT_IC_SAMPLER})")
    options.add_argument("--refine-steps", type=int, choices=tuple(REFINE_LATE_POINTS),
                         help=f"Select standard Regenerate with 3, 4 or 5 steps (standard default: {DEFAULT_REFINE_STEPS})")
    options.add_argument("--sigma-refiner", dest="refine_steps", action="store_const", const=4,
                         help="Alias for --refine-steps 4")
    parser.add_argument("--start-sigma", type=float, choices=SCHEDULES,
                        help=f"Select standard Regenerate and set its starting noise (standard default: {START_SIGMA})")


_REF_MP_RE = re.compile(r"^(\d+(?:\.\d+)?)mp$")
_REF_SIZE_ALIASES = {
    "max": "comfy_max",
    "comfy_max": "comfy_max",
    "comfyui_max": "comfy_max",
    "match": "comfy_match",
    "comfy_match": "comfy_match",
    "comfyui_match": "comfy_match",
    "hd": "hd_2mp",
    "hd_2mp": "hd_2mp",
    "2mp": "hd_2mp",
    "2.0mp": "hd_2mp",
    "h3_1_5mp": "h3_1_5mp",
    "1.5mp": "h3_1_5mp",
    "eco": "tela_eco",
    "tela_eco": "tela_eco",
    "tela": "tela_eco",
    "previz_0_25mp": "previz_0_25mp",
    "0_25mp": "previz_0_25mp",
    "0.25mp": "previz_0_25mp",
}


def normalize_ref_size(mode: str | None, default: str = DEFAULT_REF_IMAGE_SIZE) -> str:
    """Normalize a reference image size preset or explicit `<N>mp` value."""
    raw = str(mode or "").strip().lower().replace("-", "_").replace(" ", "_")
    if raw in ("", "auto"):
        clean_default = str(default or "").strip().lower().replace("-", "_").replace(" ", "_")
        if clean_default in ("", "auto"):
            return DEFAULT_REF_IMAGE_SIZE
        return normalize_ref_size(default, default=DEFAULT_REF_IMAGE_SIZE)
    if raw in _REF_SIZE_ALIASES:
        return _REF_SIZE_ALIASES[raw]
    m = _REF_MP_RE.match(raw)
    if m:
        val = float(m.group(1))
        if math.isfinite(val) and val > 0:
            return f"{val:.9g}mp"
    raise ValueError(f"Unsupported reference image size mode: {mode!r}")


def parse_ref_spec(raw: str | Path) -> tuple[Path, str | None]:
    """Split an optional trailing `:size` suffix without breaking Windows drive letters."""
    text = str(raw)
    sep = max(text.rfind("/"), text.rfind("\\"))
    colon = text.rfind(":")
    if colon > sep and colon > 1:
        path_part, tag = text[:colon], text[colon + 1:]
        return Path(path_part).expanduser().resolve(), normalize_ref_size(tag)
    return Path(text).expanduser().resolve(), None


def resolve_ref_megapixels(
    mode: str | None,
    width: int,
    height: int,
    *,
    total_refs: int = 1,
    target_size: tuple[int, int] | None = None,
    default: str = DEFAULT_REF_IMAGE_SIZE,
) -> tuple[str, float]:
    """Convert a ref size preset or `<N>mp` string into exact `H3Picture.megapixels` for 0.5.18."""
    canonical = normalize_ref_size(mode, default=default)
    if canonical == "comfy_max":
        if width <= 0 or height <= 0:
            raise ValueError(f"Positive dimensions required for comfy_max, got {width}x{height}")
        short_edge = min(width, height)
        if short_edge <= REF_MAX_SHORT_EDGE:
            mp = (width * height + 1) / 1_048_576.0
        else:
            scale = REF_MAX_SHORT_EDGE / float(short_edge)
            tw = max(32, int(round((width * scale) / 32.0)) * 32)
            th = max(32, int(round((height * scale) / 32.0)) * 32)
            mp = (tw * th + 1) / 1_048_576.0
    elif canonical == "comfy_match":
        if target_size and target_size[0] > 0 and target_size[1] > 0:
            mp = (target_size[0] * target_size[1] + 1) / 1_048_576.0
        else:
            mp = 0.0
    elif canonical == "hd_2mp":
        mp = 2.0
    elif canonical == "h3_1_5mp":
        mp = LEGACY_REF_IMAGE_MP
    elif canonical == "tela_eco":
        mp = 0.5 if int(total_refs) >= 3 else 0.92
    elif canonical == "previz_0_25mp":
        mp = 0.25
    else:
        mp = float(canonical[:-2])
    return canonical, mp


def add_ref_size_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--ref-image-size",
        default=DEFAULT_REF_IMAGE_SIZE,
        help="Default reference image size mode: comfy_max (default, short edge <= 2048px), "
             "hd_2mp, h3_1_5mp, comfy_match, tela_eco, previz_0_25mp, or <N>mp",
    )
    parser.add_argument(
        "--ref-size",
        action="append",
        default=[],
        help="Optional per-reference size mode matching --ref order (auto inherits --ref-image-size)",
    )


def resolve_ref_size_options(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    try:
        args.ref_image_size = normalize_ref_size(getattr(args, "ref_image_size", DEFAULT_REF_IMAGE_SIZE))
        parsed = [parse_ref_spec(raw) for raw in (getattr(args, "ref", None) or [])]
    except ValueError as exc:
        parser.error(str(exc))
    has_suffix = any(sz is not None for _, sz in parsed)
    explicit_sizes = list(getattr(args, "ref_size", None) or [])
    if has_suffix and explicit_sizes:
        parser.error("Use either a :size suffix on --ref or --ref-size, not both.")
    args.ref = [p for p, _ in parsed]
    if explicit_sizes:
        if len(explicit_sizes) != len(args.ref):
            parser.error("--ref-size must be omitted or match the number of --ref arguments")
        try:
            args.ref_size = [normalize_ref_size(s, default=args.ref_image_size) for s in explicit_sizes]
        except ValueError as exc:
            parser.error(str(exc))
    elif has_suffix:
        args.ref_size = [sz or args.ref_image_size for _, sz in parsed]
    else:
        args.ref_size = []


def _probe_image_dims(path: Path, ffprobe: Path) -> tuple[int, int] | None:
    if not ffprobe.is_file() or ffprobe.stat().st_size <= 100_000:
        return None
    try:
        info = json.loads(subprocess.check_output([
            str(ffprobe), "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height", "-of", "json", str(path),
        ]))
        st = info["streams"][0]
        w, h = int(st["width"]), int(st["height"])
        return (w, h) if w > 0 and h > 0 else None
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError):
        return None


def resolve_refine_options(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Resolve both CLIs after parsing so explicit legacy options still select standard Regenerate."""
    classic = (args.refine_steps is not None or args.start_sigma is not None or args.spatial_tiles
               or args.tail_first or args.tail_last or getattr(args, "prompt_by_window", False))
    if args.ic_sampler and classic:
        parser.error("IC uses fixed sigma and steps, full frames, a single prompt and no Tail anchors.")
    if classic:
        args.refine_steps = args.refine_steps or DEFAULT_REFINE_STEPS
        if args.start_sigma is None:
            args.start_sigma = START_SIGMA
    else:
        args.ic_sampler = args.ic_sampler or DEFAULT_IC_SAMPLER
        args.refine_steps = IC_STEPS[args.ic_sampler]
        args.start_sigma = IC_GRID[-args.refine_steps - 1]


def draft_library(profile: str, distance: bool, windowed: bool = False) -> str:
    if profile == DYNAMIC_PROFILE and windowed:
        raise ValueError("Dynamic CFG requires a single draft window. Select #09 (turbo_8step) for Prompt Relay.")
    if profile in TURBO_8_PROFILES and not windowed:
        return DRAFT_CFG_DLL
    return DISTANCE_DLL if distance else "h3.dll"


def draft_cfg(profile: str) -> dict:
    dynamic = profile == DYNAMIC_PROFILE
    return {"draft_dynamic_cfg": dynamic, "draft_cfg_base": DYNAMIC_CFG_BASE if dynamic else 1.0,
            "draft_cfg_schedule": DYNAMIC_CFG_SCHEDULE if dynamic else None, "refine_dynamic_cfg": False}


def draft_settings(profile: str, sigma_refiner: bool, models: Path, lora_dir: Path, *,
                   total_steps: int | None = None, motion_repair: float | None = None) -> DraftSettings:
    if total_steps is not None:
        if profile not in TURBO_8_PROFILES:
            raise ValueError("The draft step override is supported for turbo_8step.")
        if total_steps <= int(sigma_refiner):
            raise ValueError("The draft needs at least one base Euler step.")
    mr = resolve_motion_repair_strength(profile, motion_repair)
    extra_loras: tuple[tuple[Path, float, str], ...] = (
        ((models / MOTION_REPAIR_LORA, mr, "branch"),) if mr > 0.0 else ()
    )
    if profile in TURBO_V4_PROFILES:
        sigmas = DRAFT_REFINED_SIGMAS if sigma_refiner else DRAFT_SIGMAS
        return DraftSettings(sigmas, tuple((lora_dir / name, mode) for name, mode in DRAFT_LORAS),
                             extra_loras=extra_loras)
    if profile in TURBO_8_PROFILES:
        steps = 8 if total_steps is None else total_steps - int(sigma_refiner)
        loras = ((models / TURBO_8STEP_LORA, "branch"),)
    elif profile == "pdd_8step":
        if sigma_refiner:
            raise ValueError("PDD-Acc uses the native eight-step schedule. Pass --no-draft-sigma-refiner.")
        steps = 8
        loras = tuple((lora_dir / name, mode) for name, mode in PDD_LORAS)
    elif profile == "base_25":
        steps = 24 if sigma_refiner else 25
        loras = ()
    else:
        raise ValueError(f"Unknown draft profile: {profile}")
    # Match the tested draft's shift and placement of the additional step.
    sigmas = tuple(12 * i / (steps + 11 * i) for i in range(steps, -1, -1))
    if sigma_refiner:
        fraction = DRAFT_REFINED_SIGMAS[-2] / DRAFT_SIGMAS[-2]
        sigmas = (*sigmas[:-1], sigmas[-2] * fraction, sigmas[-1])
    if profile == "pdd_8step":
        return DraftSettings(sigmas, loras, native_steps=steps, extra_loras=extra_loras)
    return DraftSettings(sigmas, loras, extra_loras=extra_loras)


def draft_distance_profile(args: argparse.Namespace, settings: DraftSettings) -> str | None:
    """Preset B. Constrain the first two full-attention evaluations of a Turbo draft."""
    if not args.draft_distance_attention:
        return None
    # The tested cutoff covers both ordinary Turbo schedules. A custom step
    # count may put the third step above it, so split that gap instead.
    grid = settings.sigmas
    cutoff = 0.98
    if len(grid) > 3 and not grid[1] >= cutoff > grid[2]:
        cutoff = (grid[1] + grid[2]) / 2
    if len(grid) == 3:
        cutoff = grid[1] / 2
    return f"15 2 1 {cutoff:.9g}"


def run(args: argparse.Namespace) -> None:
    for package in ("numpy", "torch", "safetensors"):
        if importlib.util.find_spec(package) is None:
            raise RuntimeError(f"Install {package} in the Open H3 Regenerate Python runtime")
    ic = getattr(args, "ic_sampler", None)
    models = recipe_paths(args.models, ic)
    start = getattr(args, "start_sigma", START_SIGMA)
    sigmas = IC_GRID[-IC_STEPS[ic]-1:] if ic else refine_sigmas(start, steps=args.refine_steps)
    lora_dir = args.draft_lora_dir or args.models / "loras"
    mr_strength = resolve_motion_repair_strength(args.draft_profile, getattr(args, "draft_motion_repair", None))
    settings = draft_settings(args.draft_profile, args.draft_sigma_refiner, args.models, lora_dir,
                              total_steps=args.draft_steps, motion_repair=mr_strength)
    distance = draft_distance_profile(args, settings)
    active_loras = () if float(args.draft_lora_strength) == 0.0 else settings.loras
    active_extra_loras = settings.extra_loras
    ref_default = normalize_ref_size(getattr(args, "ref_image_size", DEFAULT_REF_IMAGE_SIZE))
    raw_ref_sizes = list(getattr(args, "ref_size", None) or [])
    if raw_ref_sizes and len(raw_ref_sizes) != len(args.ref):
        raise ValueError("--ref-size must match the number of --ref arguments")
    ref_sizes = (
        [normalize_ref_size(s, default=ref_default) for s in raw_ref_sizes]
        if raw_ref_sizes
        else [ref_default] * len(args.ref)
    )
    anchors = tail_inputs(args.tail_first, args.tail_last)
    # Backward-compatibility: raw argparse.Namespace fixtures in legacy unit tests omit draft_lms_enhance.
    if "draft_lms_enhance" in vars(args):
        lms_mode = normalize_draft_lms_mode(getattr(args, "draft_lms_enhance", DEFAULT_DRAFT_LMS_ENHANCE))
    else:
        lms_mode = "off"
    lms_preset = normalize_draft_lms_preset(getattr(args, "draft_lms_preset", DEFAULT_DRAFT_LMS_PRESET))
    lms_prompt_preset = normalize_draft_lms_prompt_preset(
        getattr(args, "draft_lms_prompt_preset", DEFAULT_DRAFT_LMS_PROMPT_PRESET)
    )
    lms_prompt_text = str(getattr(args, "draft_lms_prompt", "") or "").strip()
    if lms_prompt_preset == "custom" and lms_mode != "off" and not lms_prompt_text:
        raise ValueError("--draft-lms-prompt is required when --draft-lms-prompt-preset is 'custom'")
    lms_audio_mode = normalize_draft_lms_audio_mode(
        getattr(args, "draft_lms_audio_mode", DEFAULT_DRAFT_LMS_AUDIO_MODE)
    )
    lms_roots = [args.models, *((args.draft_lora_dir.parent,) if args.draft_lora_dir else ())]
    lms_assets = find_lms_enhance_assets(lms_roots, preset=lms_preset)
    lms_active = resolve_draft_lms_enhance(lms_mode, draft_only=bool(args.draft_only), has_assets=(lms_assets is not None))
    lms_script = ROOT / "tools" / "h3_lms_restore.py"
    required = [args.prompt_file, *args.ref, *(path for _, path in anchors),
                *models.values(), *(p for p, _ in active_loras), *(p for p, _, _ in active_extra_loras),
                *(args.bin / name for name in ("h3.dll", "tela.exe", "ffmpeg.exe", "ffprobe.exe"))]
    if lms_mode == "on" and lms_assets is None:
        for rel in (MODEL_FILES["curve_base"], TAOMATE_RESTORE_LORA, LMS_RESTORE_LORA):
            if not any((r / rel).is_file() for r in _expand_lms_model_roots(lms_roots)):
                required.append(args.models / rel)
    temporal_upscale = normalize_draft_temporal_upscale(getattr(args, "draft_temporal_upscale", DEFAULT_DRAFT_TEMPORAL_UPSCALE))
    desmear_script = ROOT / "tools" / "temporal_desmear_runner.py"
    if temporal_upscale in ("chrono_trigger", "chrono_lms_chrono_hq"):
        required.append(desmear_script)
    if lms_active or temporal_upscale in ("lms_chrono", "chrono_lms_chrono_hq"):
        required.append(lms_script)
    windowed = bool(args.prompt_by_window or args.draft_window_frames)
    library = draft_library(args.draft_profile, bool(distance), windowed)
    if library != "h3.dll":
        required.append(args.bin / library)
    x2 = getattr(args, "draft_x2", None)
    if x2:
        x2_vae = x2_model([args.models]) if x2 == "auto" else Path(x2).expanduser().resolve()
        if x2_vae is None:
            raise FileNotFoundError(f"Supply --draft-x2 with the full path to {X2_FILENAME}")
        x2_python, x2_comfy = x2_runtime()
        x2_script = ROOT / "tools/h3_draft_x2.py"
        x2_output = args.output.with_name(f"{args.output.stem}_draft_x2.mp4")
        if x2_output.exists():
            raise FileExistsError(x2_output)
        required.extend([x2_vae, x2_python, x2_script, x2_comfy / X2_FAST_NODE])
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise FileNotFoundError("Missing Open H3 workflow input or model:\n" + "\n".join(missing))
    text = args.prompt_file.read_text(encoding="utf-8-sig").strip()
    if not text:
        raise ValueError("The text prompt is empty")
    window = (args.draft_window_frames, args.draft_window_overlap)
    if args.prompt_by_window:
        window = relay_windows(text, args.frames)

    bundle = args.output.with_suffix(".regenerate")
    draft_preview = args.output.with_name(f"{args.output.stem}_draft.mp4")
    if any(path.exists() for path in (args.output, bundle, draft_preview)):
        raise FileExistsError(f"Choose a new output name: {args.output}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    cache = args.output.parent / ".regenerate-cache"
    cache.mkdir(exist_ok=True)
    env = dict(os.environ, TELA_CACHE=str(cache / "tela"), TELA_OUTPUT_DIR=str(args.output.parent),
               COMFYUI_MODELS="off", CUDA_CACHE_PATH=str(cache / "cuda"), TORCH_HOME=str(cache / "torch"),
               TRITON_CACHE_DIR=str(cache / "triton"), PYTHONIOENCODING="utf-8")
    env["PATH"] = os.pathsep.join((str(args.bin), env.get("PATH", "")))
    # A caller's experimental settings must never leak into a standard render.
    env.pop("TELA_H3_DISTANCE", None)
    env.pop("TELA_IC_DISTANCE", None)
    env.pop("TELA_TEST_DYNAMIC_CFG", None)
    env.pop("TELA_TEST_BASE_CFG", None)
    raw_draft_size = str(getattr(args, "draft_size", "") or "").strip()
    raw_target_size = str(getattr(args, "size", "") or "").strip()
    if raw_draft_size or raw_target_size:
        def _parse_wh(val: str, flag: str) -> tuple[int, int]:
            parts = str(val).lower().replace("×", "x").split("x")
            if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
                raise ValueError(f"{flag} must use WxH format (got {val!r})")
            w, h = int(parts[0]), int(parts[1])
            if w < 256 or h < 256 or w % 32 or h % 32:
                raise ValueError(f"{flag} dimensions must be multiples of 32 and >= 256 (got {w}x{h})")
            return w, h

        if raw_draft_size:
            dw, dh = _parse_wh(raw_draft_size, "--draft-size")
            draft_size = f"{dw}x{dh}"
        else:
            draft_size = SIZES[args.aspect][0]
            dw, dh = map(int, draft_size.split("x"))
        if raw_target_size:
            tw, th = _parse_wh(raw_target_size, "--size")
            if tw < dw or th < dh:
                raise ValueError(f"--size ({tw}x{th}) cannot be smaller than draft ({dw}x{dh})")
            target_size = f"{tw}x{th}"
        elif raw_draft_size:
            legacy_target = {d: t for d, t in SIZES.values()}.get(draft_size)
            target_size = legacy_target or f"{min(4096, ((dw * 2 + 16) // 32) * 32)}x{min(4096, ((dh * 2 + 16) // 32) * 32)}"
        else:
            target_size = SIZES[args.aspect][1]
    else:
        draft_size, target_size = SIZES[args.aspect]
    width, height = draft_size.split("x")
    runtime = [sys.executable, "-B", "-u"]
    common = ["--bin", str(args.bin), "--models", str(args.models)]

    with tempfile.TemporaryDirectory(prefix="regenerate-", dir=args.output.parent) as temporary:
        work = Path(temporary)
        env.update(TEMP=str(work), TMP=str(work), TMPDIR=str(work))
        inputs = work / "inputs"
        inputs.mkdir()
        prompt = inputs / "prompt.txt"
        shutil.copyfile(args.prompt_file, prompt)
        draft_prompt = prompt
        if args.prompt_by_window:
            draft_prompt = inputs / "prompt_by_window.txt"
            parts = [part.strip() for part in text.split("||")]
            draft_prompt.write_text(" || ".join(parts), encoding="utf-8")
            prompt.write_text("\n\n".join(parts), encoding="utf-8")
        refs = []
        for index, source in enumerate(args.ref, 1):
            path = inputs / f"reference_{index:02d}{source.suffix.lower()}"
            shutil.copyfile(source, path)
            refs.append(path)
        saved_anchors = []
        for end, source in anchors:
            path = inputs / f"tail_{end}{source.suffix.lower()}"
            shutil.copyfile(source, path)
            saved_anchors.append((end, path))
        ref_args = [item for path in refs for item in ("--ref", str(path))]
        ref_size_args = (
            ["--ref-image-size", ref_default, *(item for rs in ref_sizes for item in ("--ref-size", rs))]
            if refs
            else []
        )
        draft = work / "draft"
        options = [f"device={args.device}", f"checkpoint={models['checkpoint']}",
                   f"text-encoder={models['text']}", f"video-vae={models['vae']}",
                   f"video-vae-decode={models['video_decoder']}", f"audio-vae={models['audio_vae']}"]
        vae_encode = DRAFT_VAE_ENCODE if refs else None
        if vae_encode:
            options.append(f"quant=vae-video-enc={vae_encode}")
        if active_loras or active_extra_loras:
            options.extend(f"lora={path}:{args.draft_lora_strength if mode == 'branch' else 1:g}:{mode}"
                           for path, mode in active_loras)
            options.extend(f"lora={path}:{strength:g}:{mode}"
                           for path, strength, mode in active_extra_loras)
        else:
            options.append("lora=none")
        if settings.native_steps is not None:
            options.append(f"steps={settings.native_steps}")
        elif args.draft_profile not in TURBO_V4_PROFILES or args.draft_sigma_refiner:
            options.append("knots=" + ",".join(map(str, settings.sigmas)))
        options.append(f"spark={spark_mode(settings.spark)}")
        if window[0]:
            options.extend((f"window-frames={window[0]}", f"window-overlap={window[1]}", "window-blend=average"))
        draft_cmd = runtime + [str(ROOT / "tools" / "h3_generate_latent.py"), *common,
                               "--output", str(draft), "--prompt-file", str(draft_prompt),
                               "--width", width, "--height", height, "--frames", str(args.frames),
                               "--seed", str(args.seed), *ref_args, *ref_size_args]
        draft_cmd.extend(item for opt in options for item in ("--option", opt))
        if library == DRAFT_CFG_DLL:
            draft_cmd.extend(("--turbo-8-profile", args.draft_profile))
        if distance:
            draft_cmd.extend(("--distance-attention", distance))
        lora_parts = [f"{p.name}:{args.draft_lora_strength if mode == 'branch' else 1:g}:{mode}" for p, mode in active_loras]
        lora_parts.extend(f"{p.name}:{strength:g}:{mode}" for p, strength, mode in active_extra_loras)
        stage2_desc = (
            "draft-only"
            if args.draft_only
            else (f"IC {ic} ({IC_STEPS[ic]} steps, σ={sigmas[0]:g}→0, spark={spark_mode(REFINE_SPARK)})"
                  if ic else f"Classic ({args.refine_steps} steps, σ={start:g}→0, spark={spark_mode(REFINE_SPARK)})")
        )
        lms_label = (
            f"ON ({lms_preset}, prompt={lms_prompt_preset}, audio={lms_audio_mode}, mode={lms_mode})"
            if lms_active
            else ("OFF (auto: LMS weights not installed)" if lms_mode == "auto" else "OFF (mode=off)")
        )
        lms_warnings: list[str] = [DRAFT_LMS_WARNING] if (lms_active or temporal_upscale in ("lms_chrono", "chrono_lms_chrono_hq")) else []
        if temporal_upscale != "off":
            lms_warnings.append(TEMPORAL_UPSCALE_WARNING)
        print(format_preflight_summary(
            stage="Open H3 Workflow",
            size=f"{draft_size}" if args.draft_only else f"{draft_size} -> {target_size}",
            frames=args.frames,
            seed=args.seed,
            draft_profile=f"{args.draft_profile} (library={library}, dyn_cfg={draft_cfg(args.draft_profile)['draft_cfg_schedule'] or 'off'})",
            lora_summary=", ".join(lora_parts) or "none",
            motion_repair=mr_strength,
            sigma_refiner=bool(args.draft_sigma_refiner),
            distance_attention=distance or False,
            draft_lms_enhance=(
                f"{lms_label} | temporal_upscale={temporal_upscale}"
                if temporal_upscale != "off"
                else lms_label
            ),
            spark=f"draft={spark_mode(settings.spark)}, refine={spark_mode(REFINE_SPARK)}",
            ref_sizes=f"count={len(refs)}, default={ref_default}, per_ref={ref_sizes}, vae_enc={vae_encode or 'n/a'}",
            stage2_summary=stage2_desc,
            warnings=lms_warnings,
        ), flush=True)
        if vae_encode:
            print(f"[open-h3] Reference VAE encoder={vae_encode}", flush=True)
        print(f"[open-h3] Draft profile={args.draft_profile} library={library} "
              f"Dynamic CFG={draft_cfg(args.draft_profile)['draft_cfg_schedule'] or 'off'}", flush=True)
        print(f"[open-h3] Spark: draft={spark_mode(settings.spark)}, Regenerate={spark_mode(REFINE_SPARK)}", flush=True)
        print(f"[open-h3] Distance Attention: draft={distance or 'off'}, Regenerate=off", flush=True)
        if refs:
            print(f"[open-h3] Reference image size: default={ref_default}, per_ref={ref_sizes}", flush=True)
        print(f"[open-h3] Draft {draft_size}, {args.frames} frames, {len(refs)} original image references")
        ext_rec = None
        flow_refine_nid = "ic" if ic else "classic"
        real_ffmpeg = (args.bin / "ffmpeg.exe").is_file() and (args.bin / "ffmpeg.exe").stat().st_size > 100_000
        if real_ffmpeg and os.getenv("TELA_FLOW_RECORD", "1") != "0" and not os.getenv("TELA_FLOW_RUN_DIR"):
            try:
                if str(ROOT) not in sys.path:
                    sys.path.insert(0, str(ROOT))
                from tela_flow.contracts import GRAPH_SCHEMA, normalize_seed_str
                from tela_flow.provenance import ensure_external_run

                source_tag = os.getenv("TELA_FLOW_SOURCE") or ("studio" if os.getenv("TELA_STUDIO_DUTY_FILE") else "cli")
                is_legacy_draft = draft_size == SIZES.get(args.aspect, ("", ""))[0]
                nodes_map: dict[str, dict] = {
                    "prompt": {"type": "input.prompt", "version": 1, "xy": [40, 80], "params": {"text": text}, "inputs": {}},
                    "refs": {"type": "input.references", "version": 1, "xy": [40, 320], "params": {"files": [str(p) for p in args.ref]}, "inputs": {}},
                    "draft": {
                        "type": "h3.draft",
                        "version": 1,
                        "xy": [400, 140],
                        "params": {
                            "profile": args.draft_profile,
                            "size_mode": "legacy" if is_legacy_draft else "custom",
                            "aspect": args.aspect,
                            "custom_size": draft_size,
                            "frames": args.frames,
                            "seed": normalize_seed_str(args.seed),
                            "lora_strength": args.draft_lora_strength if args.draft_lora_strength is not None else STUDIO_DRAFT_STRENGTH.get(args.draft_profile, 1.0),
                            "motion_repair": mr_strength,
                            "sigma_refiner": bool(args.draft_sigma_refiner),
                            "distance_attention": bool(distance),
                            "lms_enhance": lms_mode,
                            "lms_preset": lms_preset,
                            "lms_prompt_preset": lms_prompt_preset,
                            "lms_custom_prompt": lms_prompt_text,
                            "lms_audio_mode": lms_audio_mode,
                            "ref_image_size": ref_default,
                            "prompt_by_window": bool(args.prompt_by_window),
                            "window_frames": 0 if args.prompt_by_window else int(window[0]),
                            "window_overlap": 22 if args.prompt_by_window else int(window[1]),
                        },
                        "inputs": {"prompt": "prompt.text", **({"references": "refs.images"} if refs else {})},
                    },
                }
                for end, anchor_path in saved_anchors:
                    nid = f"tail_{end}"
                    y_pos = 340 if end == "first" else 480
                    nodes_map[nid] = {
                        "type": "input.image",
                        "version": 1,
                        "xy": [420, y_pos],
                        "params": {"file": str(anchor_path)},
                        "inputs": {},
                    }
                targets_list: list[str] = ["draft"]
                if not args.draft_only:
                    ref_inputs = {"bundle": "draft.bundle"}
                    if not ic:
                        for end, _ in saved_anchors:
                            ref_inputs[f"tail_{end}"] = f"tail_{end}.image"
                    nodes_map[flow_refine_nid] = {
                        "type": "h3.regenerate_ic" if ic else "h3.regenerate_classic",
                        "version": 1,
                        "xy": [790, 140],
                        "params": (
                            {"sampler": ic, "target_size": target_size, "window_frames": WINDOW_FRAMES}
                            if ic
                            else {
                                "refine_steps": args.refine_steps,
                                "start_sigma": start,
                                "spatial_tiles": bool(args.spatial_tiles),
                                "target_size": target_size,
                                "window_frames": WINDOW_FRAMES,
                            }
                        ),
                        "inputs": ref_inputs,
                    }
                    targets_list = [flow_refine_nid]
                flow_graph = {
                    "schema": GRAPH_SCHEMA,
                    "id": f"h3_{args.output.stem}",
                    "title": args.output.stem,
                    "revision": 1,
                    "nodes": nodes_map,
                    "targets": targets_list,
                }
                ext_rec = ensure_external_run(source=source_tag, title=args.output.stem, slug=args.output.stem, graph=flow_graph, targets=targets_list)
                if ext_rec is not None:
                    ext_rec.mark_node("prompt", status="completed", outputs={"text": {"text": text}})
                    ext_rec.mark_node("refs", status="completed", outputs={"images": [{"name": r.name, "sha256": file_hash(r)} for r in refs]})
                    for end, anchor_path in saved_anchors:
                        ext_rec.mark_node(f"tail_{end}", status="completed", outputs={"image": {"path": str(anchor_path), "name": anchor_path.name, "sha256": file_hash(anchor_path)}})
                    ext_rec.mark_node("draft", status="running", effective={"profile": args.draft_profile, "seed": str(args.seed), "frames": args.frames, "prompt_by_window": bool(args.prompt_by_window), "window_frames": int(window[0]), "window_overlap": int(window[1])})
                    env.update(ext_rec.child_env("draft"))
            except Exception:
                ext_rec = None
        draft_lms_chrono = False
        eff_draft_lms_enhance = lms_active

        def _make_lms_cmd(src_mp4: Path, *, chrono_flag: bool) -> list[str]:
            lms_prompt_args: list[str] = []
            if lms_prompt_text:
                lms_prompt_file = work / "lms_prompt.txt"
                lms_prompt_file.write_text(lms_prompt_text + "\n", encoding="utf-8")
                lms_prompt_args = ["--prompt-preset", "custom", "--prompt-file", str(lms_prompt_file)]
            else:
                lms_prompt_args = ["--prompt-preset", lms_prompt_preset]
                if lms_preset == "ours_taomate_ref":
                    lms_prompt_args.extend(["--scene-prompt-file", str(prompt)])
            return runtime + [
                str(lms_script), *common,
                "--preset", lms_preset,
                "--audio-mode", lms_audio_mode,
                *lms_prompt_args,
                "--input", str(src_mp4),
                "--output", str(draft / "draft.mp4"),
                "--save-latent", str(draft / "draft.safetensors"),
                "--seed", str(args.seed),
                "--device", str(args.device),
                "--export-crf", "16",
                *(["--chrono-trigger"] if chrono_flag else []),
                *([*ref_args, *ref_size_args] if lms_preset == "ours_taomate_ref" else []),
            ]

        try:
            subprocess.run(draft_cmd, check=True, env=env)
            if temporal_upscale == "lms_chrono":
                raw_stage1_mp4 = work / "draft_raw_stage1.mp4"
                raw_stage1_latent = work / "draft_raw_stage1.safetensors"
                (draft / "draft.mp4").replace(raw_stage1_mp4)
                (draft / "draft.safetensors").replace(raw_stage1_latent)
                print(
                    f"[open-h3] Running single-pass LMS Chrono ({lms_preset}, prompt={lms_prompt_preset}, "
                    f"audio={lms_audio_mode}) directly on raw Stage 1 draft...",
                    flush=True,
                )
                subprocess.run(_make_lms_cmd(raw_stage1_mp4, chrono_flag=True), check=True, env=env)
                draft_lms_chrono = True
                eff_draft_lms_enhance = True
            elif temporal_upscale == "chrono_lms_chrono_hq":
                raw_stage1_mp4 = work / "draft_raw_stage1.mp4"
                raw_stage1_latent = work / "draft_raw_stage1.safetensors"
                chrono_mid_mp4 = work / "draft_chrono_hq_mid.mp4"
                (draft / "draft.mp4").replace(raw_stage1_mp4)
                (draft / "draft.safetensors").replace(raw_stage1_latent)
                tu_cmd = runtime + [
                    str(desmear_script), "run",
                    "--system", "chrono_trigger",
                    "--post-lms", "off",
                    "--input", str(raw_stage1_mp4),
                    "--latent", str(raw_stage1_latent),
                    "--output", str(chrono_mid_mp4),
                    "--prompt-file", str(prompt),
                    "--ref-image-size", ref_default,
                    "--seed", str(args.seed),
                    "--device", str(args.device),
                    *(item for path in refs for item in ("--ref", str(path))),
                ]
                print(
                    "[open-h3] Running HQ pass 1/2: Chrono Trigger v3 on raw Stage 1 draft...",
                    flush=True,
                )
                subprocess.run(tu_cmd, check=True, env=env)
                print(
                    f"[open-h3] Running HQ pass 2/2: LMS Chrono ({lms_preset}) on Chrono draft...",
                    flush=True,
                )
                subprocess.run(_make_lms_cmd(chrono_mid_mp4, chrono_flag=True), check=True, env=env)
                draft_lms_chrono = True
                eff_draft_lms_enhance = True
            elif temporal_upscale == "chrono_trigger":
                raw_stage1_mp4 = work / "draft_raw_stage1.mp4"
                raw_stage1_latent = work / "draft_raw_stage1.safetensors"
                (draft / "draft.mp4").replace(raw_stage1_mp4)
                (draft / "draft.safetensors").replace(raw_stage1_latent)
                tu_cmd = runtime + [
                    str(desmear_script), "run",
                    "--system", "chrono_trigger",
                    "--post-lms", "off",
                    "--input", str(raw_stage1_mp4),
                    "--latent", str(raw_stage1_latent),
                    "--output", str(draft / "draft.mp4"),
                    "--save-latent", str(draft / "draft.safetensors"),
                    "--prompt-file", str(prompt),
                    "--ref-image-size", ref_default,
                    "--seed", str(args.seed),
                    "--device", str(args.device),
                    *(item for path in refs for item in ("--ref", str(path))),
                ]
                print(
                    "[open-h3] Running Temporal Upscale (Chrono Trigger v3) on raw Stage 1 draft...",
                    flush=True,
                )
                subprocess.run(tu_cmd, check=True, env=env)
            if lms_active and not draft_lms_chrono:
                raw_draft_mp4 = work / "draft_raw.mp4"
                raw_draft_latent = work / "draft_raw.safetensors"
                (draft / "draft.mp4").replace(raw_draft_mp4)
                (draft / "draft.safetensors").replace(raw_draft_latent)
                print(
                    f"[open-h3] Enhancing draft 1x via {lms_preset} "
                    f"(prompt={lms_prompt_preset}, audio={lms_audio_mode})...",
                    flush=True,
                )
                subprocess.run(_make_lms_cmd(raw_draft_mp4, chrono_flag=False), check=True, env=env)
        except Exception as exc:
            if ext_rec is not None:
                ext_rec.mark_node("draft", status="failed", error=str(exc))
                ext_rec.finish("failed", error=str(exc))
            raise

        inputs.rename(draft / "inputs")
        prompt = bundle / "inputs" / prompt.name
        refine_vae_encode = REFINE_VAE_ENCODE if (refs or saved_anchors) else None
        manifest = {
            "workflow_version": WORKFLOW_VERSION,
            "draft_size": draft_size,
            "output_size": target_size,
            "fps": FPS,
            "frames": args.frames,
            "draft_seed": args.seed,
            "draft_vae_encode": vae_encode,
            "refine_vae_encode": refine_vae_encode,
            "draft_profile": args.draft_profile,
            "draft_library": library,
            **draft_cfg(args.draft_profile),
            "draft_lora_strength": args.draft_lora_strength,
            "draft_motion_repair": mr_strength,
            "draft_sigma_refiner": args.draft_sigma_refiner,
            "draft_steps": len(settings.sigmas) - 1,
            "draft_sigmas": settings.sigmas,
            "draft_spark": settings.spark,
            "refine_spark": REFINE_SPARK,
            "draft_distance_attention": bool(distance),
            "draft_distance_params": distance,
            "draft_lms_mode": lms_mode,
            "draft_lms_preset": lms_preset,
            "draft_lms_prompt_preset": "custom" if lms_prompt_text else lms_prompt_preset,
            "draft_lms_prompt": lms_prompt_text,
            "draft_lms_audio_mode": lms_audio_mode,
            "draft_lms_enhance": eff_draft_lms_enhance,
            "draft_lms_chrono": draft_lms_chrono,
            "draft_temporal_upscale": temporal_upscale,
            "refine_distance_attention": False,
            "prompt_by_window": args.prompt_by_window,
            "draft_window_frames": window[0],
            "draft_window_overlap": window[1],
            "draft_prompt_sha256": file_hash(draft / "inputs" / draft_prompt.name),
            "draft_preview": draft_preview.name,
            "refine_seed": REFINE_SEED,
            "start_sigma": sigmas[0],
            "refine_steps": len(sigmas) - 1,
            "sigmas": sigmas,
            "sigma_refiner": not ic and args.refine_steps > 3,
            "spatial_tiles": args.spatial_tiles,
            "tail": {end: {"file": path.name, "sha256": file_hash(draft / "inputs" / path.name)}
                     for end, path in saved_anchors},
            "refine_window_frames": WINDOW_FRAMES,
            "prompt_sha256": file_hash(draft / "inputs" / prompt.name),
            "latent_sha256": file_hash(draft / "draft.safetensors"),
            "ref_image_size": ref_default,
            "references": [],
            "models": {key: str(path) for key, path in models.items()},
            "draft_loras": [*(str(path) for path, _ in active_loras), *(str(path) for path, _, _ in active_extra_loras)],
        }
        draft_wh = (int(width), int(height))
        refine_wh = tuple(map(int, target_size.split("x")))
        ffprobe = args.bin / "ffprobe.exe"
        for path, rs in zip(refs, ref_sizes):
            entry: dict[str, Any] = {
                "file": path.name,
                "sha256": file_hash(draft / "inputs" / path.name),
                "size_mode": rs,
            }
            dims = _probe_image_dims(draft / "inputs" / path.name, ffprobe)
            if dims:
                rw, rh = dims
                _, d_mp = resolve_ref_megapixels(rs, rw, rh, total_refs=len(refs), target_size=draft_wh, default=ref_default)
                _, r_mp = resolve_ref_megapixels(rs, rw, rh, total_refs=len(refs), target_size=refine_wh, default=ref_default)
                entry.update(width=rw, height=rh, draft_mp=round(d_mp, 9), refine_mp=round(r_mp, 9))
            manifest["references"].append(entry)
        if x2:
            manifest["draft_x2"] = dict(vae=str(x2_vae), node="MiniMaxH3VAEDecodeFast",
                                        settings=X2_SETTINGS, preview=x2_output.name, detail_ref=False)
        if ic:
            refined_prompt = draft / "inputs" / "ic_prompt.txt"
            refined_prompt.write_bytes(ic_prompt(text).encode("utf-8"))
            manifest.update(ic_sampler=ic, ic_sharp=ic_uses_sharp(ic),
                            ic_prompt_sha256=file_hash(refined_prompt), video_reference="draft.safetensors",
                            refine_checkpoint=str(models["curve_base"]), reference_noise=0.001, cfg=1,
                            init="noise" if ic == "hf8" else "upscaled_latent")
        (draft / "workflow.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        publish_bundle(draft, bundle)
        draft_stamped = False
        if real_ffmpeg and os.getenv("TELA_FLOW_EMBED_MP4", "1") != "0" and (bundle / "draft.mp4").stat().st_size > 1024:
            try:
                if str(ROOT) not in sys.path:
                    sys.path.insert(0, str(ROOT))
                from tela_flow.contracts import GRAPH_SCHEMA, normalize_seed_str
                from tela_flow.mp4 import build_mp4_payload, embed_workflow_metadata

                if ext_rec is not None:
                    ext_rec.mark_node("draft", status="completed", outputs={"bundle": {"bundle_path": str(bundle), "latent_sha256": manifest["latent_sha256"]}, "video": {"path": str(draft_preview), "name": draft_preview.name}})
                    payload = build_mp4_payload(ext_rec.run.get("graph") or {}, run=ext_rec.run, output_node="draft")
                else:
                    payload = build_mp4_payload({
                        "schema": GRAPH_SCHEMA, "id": draft_preview.stem, "title": draft_preview.stem, "revision": 1,
                        "nodes": {"draft": {"type": "h3.draft", "version": 1, "xy": [400, 140], "params": {"profile": args.draft_profile, "size_mode": "legacy" if draft_size == SIZES.get(args.aspect, ("", ""))[0] else "custom", "aspect": args.aspect, "custom_size": draft_size, "frames": args.frames, "seed": normalize_seed_str(args.seed)}, "inputs": {}}},
                        "targets": ["draft"],
                    }, output_node="draft")
                embed_workflow_metadata(bundle / "draft.mp4", payload, target_mp4=draft_preview, bin_dir=args.bin)
                draft_stamped = True
            except Exception:
                draft_stamped = False
        if not draft_stamped:
            publish_video(bundle / "draft.mp4", draft_preview)
        print(f"[open-h3] Saved draft preview {draft_preview}", flush=True)
        if x2:
            # Main preview and latent stay on the native grid required by the IC and standard passes.
            x2_cmd = [str(x2_python), "-B", "-u", str(x2_script), "--bundle", str(bundle),
                      "--vae", str(x2_vae), "--comfyui-dir", str(x2_comfy), "--bin", str(args.bin),
                      "--device", str(args.device), "--output", str(x2_output)]
            subprocess.run(x2_cmd, check=True, env=env)
        if args.draft_only:
            if ext_rec is not None:
                ext_rec.mark_node("draft", status="completed", outputs={"bundle": {"bundle_path": str(bundle), "latent_sha256": manifest["latent_sha256"]}, "video": {"path": str(draft_preview), "name": draft_preview.name}})
                ext_rec.finish("completed")
            return

        ref_args = [item for path in refs for item in ("--ref", str(bundle / "inputs" / path.name))]
        refine_cmd = runtime + [str(ROOT / "tools" / "open_h3_regenerate.py"), *common,
                               "--input", str(bundle / "draft.mp4"), "--latent", str(bundle / "draft.safetensors"),
                               "--prompt-file", str(prompt), "--output", str(args.output), "--size", target_size,
                               "--device", str(args.device), "--seed", str(REFINE_SEED),
                               "--window-frames", str(WINDOW_FRAMES),
                               *(["--ic-sampler", ic] if ic else ["--start-sigma", str(start),
                                  "--refine-steps", str(args.refine_steps)]), *ref_args, *ref_size_args]
        if args.spatial_tiles:
            refine_cmd.append("--spatial-tiles")
        for end, path in saved_anchors:
            refine_cmd.extend((f"--tail-{end}", str(bundle / "inputs" / path.name)))
        if ext_rec is not None:
            ext_rec.mark_node(flow_refine_nid, status="running", effective={"ic_sampler": ic, "refine_steps": len(sigmas) - 1, "target_size": target_size})
            env.update(ext_rec.child_env(flow_refine_nid))
        try:
            subprocess.run(refine_cmd, check=True, env=env)
        except Exception as exc:
            if ext_rec is not None:
                ext_rec.mark_node(flow_refine_nid, status="failed", error=str(exc))
                ext_rec.finish("failed", error=str(exc))
            raise
        if ext_rec is not None:
            ext_rec.mark_node(flow_refine_nid, status="completed", outputs={"video": {"path": str(args.output), "name": args.output.name, "sha256": file_hash(args.output) if args.output.is_file() else ""}})
            ext_rec.finish("completed")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    path = lambda value: Path(value).expanduser().resolve()
    for name in ("prompt-file", "models", "output"):
        parser.add_argument(f"--{name}", type=path, required=True)
    parser.add_argument("--draft-lora-dir", type=path)
    parser.add_argument("--draft-lora-strength", type=float,
                        help="Override the draft preset strength (Turbo v4 1.0, Turbo 8step 0.8)")
    parser.add_argument("--draft-motion-repair", type=float, default=None,
                        help="Strength of Motion_Repair.safetensors:branch (default 0.5 for turbo_v4_mr05, 0.0 otherwise). "
                             "WARNING: slightly alters camera trajectory vs uploaded video reference.")
    parser.add_argument("--bin", type=path, default=ROOT / "bin")
    parser.add_argument("--ref", type=str, action="append", default=[])
    add_ref_size_options(parser)
    parser.add_argument("--aspect", choices=SIZES, default="16:9")
    parser.add_argument("--draft-size", default="", help="Optional custom 32px-aligned WxH size for the Stage 1 draft")
    parser.add_argument("--size", default="", help="Optional custom 32px-aligned WxH target size for Stage 2 Regenerate")
    parser.add_argument("--frames", type=int, default=120)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--device", type=int, default=0)
    parser.add_argument("--draft-sigma-refiner", action=argparse.BooleanOptionalAction,
                        default=None,
                        help="Add one final-interval Euler step in the draft (on by default, except pdd_8step)")
    parser.add_argument("--draft-distance-attention", action=argparse.BooleanOptionalAction,
                        default=DEFAULT_DRAFT_DISTANCE_ATTENTION,
                        help="Apply Distance Attention to the first two Turbo draft steps only (off by default)")
    parser.add_argument("--draft-lms-enhance", choices=get_args(DraftLmsMode),
                        default=DEFAULT_DRAFT_LMS_ENHANCE,
                        help="1x draft sharpness pass via h3_lms_restore.py (default preset: ours_taomate_ref). "
                             "auto (default): ON for all drafts and before 2K upscaling when LMS weights are installed. "
                             "Set off for fast raw drafts or pre-glitched 1-frame VHS footage (+4..12 min runtime).")
    parser.add_argument("--draft-lms-preset", choices=DRAFT_LMS_PRESETS,
                        default=DEFAULT_DRAFT_LMS_PRESET,
                        help="1x draft LMS preset: ours_taomate_ref (default, canvas+ref), "
                             "author_lms (canvas+AddGuide, TaoMate 1.0 + LMS 1.0, best color/flash fidelity, +38%% lap_var), "
                             "author_lms_13 (canvas+AddGuide, TaoMate 1.0 + LMS 1.3, max sharpness +55%% lap_var).")
    parser.add_argument("--draft-lms-prompt-preset", choices=DRAFT_LMS_PROMPT_PRESETS,
                        default=DEFAULT_DRAFT_LMS_PROMPT_PRESET,
                        help="1x draft LMS prompt preset (default: author_photo). "
                             "Choices: author_photo, cartoon_2d, stylized_3d, neutral_preserve, preserve_dialogue, custom.")
    parser.add_argument("--draft-lms-prompt", type=str, default="",
                        help="Optional full custom prompt override for 1x draft LMS (replaces preset text verbatim).")
    parser.add_argument("--draft-lms-audio-mode", choices=(*DRAFT_LMS_AUDIO_MODES, "draft"),
                        default=DEFAULT_DRAFT_LMS_AUDIO_MODE,
                        help="1x draft LMS audio mode: auto (preset default: input for ours_taomate_ref, generate for author_lms*), "
                             "input/draft (feed audio directly from the generated draft MP4), none, or generate.")
    parser.add_argument("--draft-temporal-upscale", choices=("off", "lms_chrono", "chrono_lms_chrono_hq", "chrono_trigger", "on", "hq"),
                        default=DEFAULT_DRAFT_TEMPORAL_UPSCALE,
                        help="Temporal Upscale mode (Skill #12 v2.1): off (default for calm drafts, fast LMS 1x ~12.8 min / 15 s), "
                             "lms_chrono (default for fast motion: single-pass Chrono dilation inside LMS, ~28.9 min / 15 s), "
                             "chrono_lms_chrono_hq (HQ backup: Chrono v3 -> LMS Chrono, ~56.5 min / 15 s), "
                             "chrono_trigger (raw Chrono v3 + optional standard LMS). Aliases: on=lms_chrono, hq=chrono_lms_chrono_hq.")
    add_refine_step_options(parser)
    parser.add_argument("--draft-x2", nargs="?", const="auto", metavar="VAE",
                        help="Also decode the native draft with MiniMax H3 X2 Detail v1 (optional checkpoint path)")
    parser.add_argument("--draft-only", action="store_true", help="Publish the native draft and preview for review")
    parser.add_argument("--prompt-by-window", action="store_true",
                        help="Give each draft window a prompt. Enter two or three prompts separated by ||.")
    parser.add_argument("--draft-window-frames", type=int, default=0,
                        help="Apply the same explicit windows to a plain-text draft for comparison")
    parser.add_argument("--draft-window-overlap", type=int, default=22)
    parser.add_argument("--spatial-tiles", action="store_true", help="Split the Regenerate pass spatially to reduce working memory")
    parser.add_argument("--tail-first", type=path, help="Optional first-frame image for the Regenerate pass")
    parser.add_argument("--tail-last", type=path, help="Optional last-frame image for the Regenerate pass")
    parser.add_argument("--draft-steps", type=int, help="Total Euler steps for turbo_8step, including draft Sigma if enabled")
    parser.add_argument("--draft-profile", choices=DRAFT_PROFILES,
                        help="Default #10 turbo_8step_dynamic_cfg, #09 turbo_8step for windowed drafts. "
                             "Both use Turbo 8step at 80%%. Spark is off for drafts and on for Regenerate 2K.")
    args = parser.parse_args()
    resolve_refine_options(parser, args)
    resolve_ref_size_options(parser, args)
    windowed = bool(args.prompt_by_window or args.draft_window_frames)
    if args.draft_profile is None:
        args.draft_profile = "turbo_8step" if windowed else DEFAULT_DRAFT_PROFILE
    if args.draft_sigma_refiner is None:
        args.draft_sigma_refiner = DEFAULT_DRAFT_SIGMA_REFINER and args.draft_profile != "pdd_8step"
    if windowed and args.draft_profile == DYNAMIC_PROFILE:
        parser.error("Dynamic CFG requires a single draft window. Use --draft-profile turbo_8step.")
    if args.draft_distance_attention and args.draft_profile not in STUDIO_DRAFT_STRENGTH:
        parser.error("Draft Distance Attention requires a Turbo draft profile.")
    if args.draft_lora_strength is None:
        args.draft_lora_strength = STUDIO_DRAFT_STRENGTH.get(args.draft_profile, 1.0)
    try:
        args.draft_motion_repair = resolve_motion_repair_strength(args.draft_profile, args.draft_motion_repair)
    except ValueError as exc:
        parser.error(str(exc))
    if not math.isfinite(args.draft_lora_strength):
        parser.error("--draft-lora-strength must be finite")
    if not 5 <= args.frames <= MAX_FRAMES or not 0 <= args.seed < 2**63 or args.device < 0:
        parser.error(f"Expected 5 to {MAX_FRAMES} frames, a nonnegative signed 64-bit seed and a nonnegative device")
    if args.output.suffix.lower() != ".mp4":
        parser.error("--output must be an MP4 path")
    if len(args.ref) > 9 or any(ref.suffix.lower() not in IMAGE_SUFFIXES for ref in args.ref):
        parser.error("Supply up to nine ordered image references with --ref")
    if any(path.suffix.lower() not in IMAGE_SUFFIXES for _, path in tail_inputs(args.tail_first, args.tail_last)):
        parser.error("Tail requires image files")
    if args.draft_window_frames and not 39 <= args.draft_window_frames <= MAX_FRAMES:
        parser.error(f"--draft-window-frames must be 0 or 39 through {MAX_FRAMES}")
    if args.draft_window_overlap < 0 or (args.prompt_by_window and args.draft_window_frames):
        parser.error("Use automatic draft windows for --prompt-by-window, or an explicit window and overlap for a plain prompt")
    return args


if __name__ == "__main__":
    run(parse_args())
