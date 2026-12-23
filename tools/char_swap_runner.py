"""Unified Character & Garment Swap registry and CLI runner (single source of truth for CLI, Tela Flow, and Studio).

Presets (9/9; char default = OpenJutsu Grey Mannequin + base_25; char fallback = Viggle Remake FRO 0.98; garment default = Universal Garment Try-On v3.2):
  - openjutsu_grey_mannequin  [PRIMARY CHARACTER DEFAULT]
  - viggle_remake_fro         [CHARACTER FALLBACK]
  - alisson_preprocessor_map  (red normal-map guide + --remake on)
  - akatz_v15                 (Ref2VA + turbo8, short clips <=124f)
  - kobe_v1                   (Ref2VA 25-step soft VHS light, <=124f)
  - alisson_v11               (Ref2VA + turbo8, body_swap:, --remake on, <=124f)
  - base_25_soft              (masked 1-pass CFG 2.5 + neg, no mannequin)
  - wearact_openjutsu_hybrid  [PRIMARY GARMENT DEFAULT — Universal Garment Try-On v3.2]
  - wearact_tryon             [FAST GARMENT PREVIEW — WearAct-480p, 58.8s / 362f]
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import h3_sam3_crop_stitch as scs  # noqa: E402
import wearact_tryon as wt  # noqa: E402

DEFAULT_TEMP_DIR = Path(r"V:\Tela_Cache\tmp")
DEFAULT_BIN_DIR = ROOT / "bin"
DEFAULT_MODELS_DIR = Path(r"M:\Models")
DEFAULT_TELA_MODELS = Path(r"V:\Tela_Models")
DEFAULT_COMFY_PY = Path(r"M:\ComfyUI-Easy-Install_9_work_1\ComfyUI-Easy-Install\python_embeded\python.exe")
DEFAULT_DA2_CKPT = Path(r"M:\Models\annotator\depth-anything\Depth-Anything-V2-Large\depth_anything_v2_vitl.pth")
DEFAULT_AUX_SRC = Path(r"M:\ComfyUI-Easy-Install_9_work_1\ComfyUI-Easy-Install\ComfyUI\custom_nodes\comfyui_controlnet_aux\src")

FL2VA_INT4_CKPT = r"diffusion_models\minimax-h3-fl2va-int4.safetensors"

SWAP_SYSTEMS: dict[str, dict[str, Any]] = {
    "openjutsu_grey_mannequin": {
        "id": "openjutsu_grey_mannequin",
        "title": "OpenJutsu Grey Mannequin + base_25 (основной)",
        "short_title": "OpenJutsu (осн.)",
        "role": "primary",
        "category": "character",
        "needs_mask": True,
        "recommended_max_frames": 362,
        "default_steps": 25,
        "default_shift": "6/6",
        "default_cfg": 1.0,
        "default_detail_contrast": -0.2,
        "default_full_frame": True,
        "best_for": "Многосклеечные клипы (до 15s / 362f), перекрытия, спина, крупные планы; 12/12 точных склеек без швов.",
        "flow_template_id": "char_swap_openjutsu_default",
        "lora_rel": "",
        "ckpt_rel": scs.REF2VA_CKPT,
        "benchmark_summary": "980.1 s (16.3 мин) · 18.64 GiB · 12/12 склеек · #1",
    },
    "viggle_remake_fro": {
        "id": "viggle_remake_fro",
        "title": "Viggle Remake FRO 0.98 (запасной, 6 ш.)",
        "short_title": "Viggle FRO (запас.)",
        "role": "fallback",
        "category": "character",
        "needs_mask": False,
        "recommended_max_frames": 124,
        "default_steps": 6,
        "default_shift": "12/3",
        "default_cfg": 1.0,
        "default_detail_contrast": 0.0,
        "default_full_frame": False,
        "best_for": "Короткие одиночные планы (≤124f, 1 герой), максимальная скорость (DiT 28.6s, 50/50 VRAM).",
        "flow_template_id": "char_swap_viggle_fallback",
        "lora_rel": scs.VIGGLE_SWAP_FRO_LORA,
        "ckpt_rel": FL2VA_INT4_CKPT,
        "benchmark_summary": "s1: DiT 28.6 s (50/50 VRAM) · 15s: 373.4 s (дрейф склеек с f139+)",
    },
    "alisson_preprocessor_map": {
        "id": "alisson_preprocessor_map",
        "title": "Alissonerdx Preprocessor Map v1.0 FRO 0.99 (normal-гид)",
        "short_title": "PrepMap v1.0",
        "role": "variant",
        "category": "character",
        "needs_mask": True,
        "recommended_max_frames": 124,
        "default_steps": 8,
        "default_shift": "12/3",
        "default_cfg": 1.0,
        "default_detail_contrast": 0.0,
        "default_full_frame": False,
        "best_for": "Короткие сцены с 2+ похожими людьми (≤124f): красный normal-гид на 100% точно выделяет нужного героя.",
        "flow_template_id": "char_swap_preprocessor_map_multi",
        "lora_rel": scs.ALISSON_PREP_MAP_LORA,
        "ckpt_rel": scs.REF2VA_CKPT,
        "benchmark_summary": "15s: 490.4 s · 19.07 GiB · 100% выбор цели (дрейф склеек с f139+)",
    },
    "akatz_v15": {
        "id": "akatz_v15",
        "title": "Akatz Character Swap v1.5 Pro (8 ш., ≤124f)",
        "short_title": "Akatz v1.5",
        "role": "variant",
        "category": "character",
        "needs_mask": False,
        "recommended_max_frames": 124,
        "default_steps": 8,
        "default_shift": "12/3",
        "default_cfg": 1.0,
        "default_detail_contrast": 0.0,
        "default_full_frame": False,
        "best_for": "Короткий одиночный план (≤124f, 1 герой), чёткая поза и вспышка.",
        "flow_template_id": "char_swap_viggle_fallback",
        "lora_rel": scs.AKATZ_V15_LORA,
        "ckpt_rel": scs.REF2VA_CKPT,
        "benchmark_summary": "s1: DiT 57.1 s · 15s: 428.4 s (подменил зомби без маски)",
    },
    "kobe_v1": {
        "id": "kobe_v1",
        "title": "Kobe202455 v1 (25 ш., мягкий VHS-свет, ≤124f)",
        "short_title": "Kobe v1",
        "role": "variant",
        "category": "character",
        "needs_mask": False,
        "recommended_max_frames": 124,
        "default_steps": 25,
        "default_shift": "6/6",
        "default_cfg": 1.0,
        "default_detail_contrast": 0.0,
        "default_full_frame": False,
        "best_for": "Короткий одиночный план (≤124f, 1 герой) с наиболее естественной кино/VHS цветопередачей.",
        "flow_template_id": "char_swap_viggle_fallback",
        "lora_rel": scs.KOBE_V1_LORA,
        "ckpt_rel": scs.REF2VA_CKPT,
        "benchmark_summary": "s1: DiT 160.3 s · 15s: 945.2 s (мягкий свет, дрейф с f139+)",
    },
    "alisson_v11": {
        "id": "alisson_v11",
        "title": "Alissonerdx v1.1 FRO (8 ш., body_swap, ≤124f)",
        "short_title": "Alisson v1.1",
        "role": "variant",
        "category": "character",
        "needs_mask": False,
        "recommended_max_frames": 124,
        "default_steps": 8,
        "default_shift": "12/3",
        "default_cfg": 1.0,
        "default_detail_contrast": 0.0,
        "default_full_frame": False,
        "best_for": "Короткий одиночный план (≤124f, 1 герой), выразительная мимика (--remake on).",
        "flow_template_id": "char_swap_viggle_fallback",
        "lora_rel": scs.ALISSON_V11_LORA,
        "ckpt_rel": scs.REF2VA_CKPT,
        "benchmark_summary": "s1: DiT 55.0 s · 15s: 546.4 s (перемешал планы с f139+)",
    },
    "base_25_soft": {
        "id": "base_25_soft",
        "title": "Base 25 soft (без манекена, CFG 2.5)",
        "short_title": "Base25 soft",
        "role": "variant",
        "category": "character",
        "needs_mask": True,
        "recommended_max_frames": 362,
        "default_steps": 25,
        "default_shift": "6/6",
        "default_cfg": 2.5,
        "default_detail_contrast": 0.0,
        "default_full_frame": True,
        "best_for": "Альтернатива OpenJutsu без серого манекена (мягкая маска 16r/18o, d=1.0, CFG 2.5 + негатив).",
        "flow_template_id": "char_swap_openjutsu_default",
        "lora_rel": "",
        "ckpt_rel": scs.REF2VA_CKPT,
        "benchmark_summary": "15s: 1137.8 s · 18.63 GiB · 12/12 склеек (слабее руки)",
    },
    "wearact_openjutsu_hybrid": {
        "id": "wearact_openjutsu_hybrid",
        "title": "Universal Garment Try-On v3.2: WearAct + OpenJutsu Collar & SubWindow",
        "short_title": "Hybrid (одежда v3.2)",
        "role": "garment",
        "category": "garment",
        "needs_mask": True,
        "recommended_max_frames": 1800,
        "default_steps": 25,
        "default_shift": "6/6",
        "default_cfg": 1.0,
        "default_detail_contrast": 0.0,
        "default_full_frame": True,
        "best_for": "Универсальная примерка одежды v3.2 (6 стадий + 2-проходный подоконный Stage 5.5): чистый L_bg реф, поплановый SAM3 с отсевом перебивок, криволинейная посадка воротника, бесшовный сглаженный серый манекен, авто-лечение серых/непереодетых/неверно окрашенных планов и подокон, авто-VHS.",
        "flow_template_id": "wearact_garment_tryon",
        "lora_rel": "",
        "ckpt_rel": scs.REF2VA_CKPT,
        "benchmark_summary": "15s (362f): v3.2 smooth GM + 2-pass sub-window Stage 5.5 · 0/305 low_sat · 0 subwin flags · f063 mad 15.67->21.69 · s4 shear 0.772 · f168 MAD=2.16 · s5 0 strap",
    },
    "wearact_tryon": {
        "id": "wearact_tryon",
        "title": "WearAct-480p · Замена одежды (только быстрый проход 59s)",
        "short_title": "WearAct (одежда, быстр.)",
        "role": "garment",
        "category": "garment",
        "needs_mask": False,
        "recommended_max_frames": 1800,
        "default_steps": 2,
        "default_shift": "—",
        "default_cfg": 1.0,
        "default_detail_contrast": 0.0,
        "default_full_frame": True,
        "best_for": "Виртуальная примерка сложного костюма с кружевом/вышивкой; лицо, руки, оружие и склейки не меняются.",
        "flow_template_id": "wearact_garment_tryon",
        "lora_rel": "",
        "ckpt_rel": str(wt.DEFAULT_CHECKPOINT),
        "benchmark_summary": "15s (362f): stream 58.8 s (6.16 fps) · 16.22 GiB alloc · 12/12 склеек",
    },
}

DEFAULT_SWAP_SYSTEM = "openjutsu_grey_mannequin"
FALLBACK_SWAP_SYSTEM = "viggle_remake_fro"


def _resolve_lora_path(rel_path: str, models_dir: Path = DEFAULT_MODELS_DIR, tela_models: Path = DEFAULT_TELA_MODELS) -> Path | None:
    if not rel_path:
        return None
    for root in (tela_models, models_dir):
        cand = root / rel_path
        if cand.is_file():
            return cand
    return None


def check_swap_systems_health(
    *,
    models_dir: Path = DEFAULT_MODELS_DIR,
    tela_models: Path = DEFAULT_TELA_MODELS,
    bin_dir: Path = DEFAULT_BIN_DIR,
) -> dict[str, Any]:
    """Return ready/missing diagnostics for every swap & garment-tryon system."""
    results: list[dict[str, Any]] = []
    tela_ok = (bin_dir / "tela.exe").is_file()
    for sid, spec in SWAP_SYSTEMS.items():
        missing: list[str] = []
        if sid in ("wearact_tryon", "wearact_openjutsu_hybrid"):
            wh = wt.check_wearact_health()
            missing.extend(wh["missing"])
            if not DEFAULT_COMFY_PY.is_file():
                missing.append(str(DEFAULT_COMFY_PY))
            if sid == "wearact_openjutsu_hybrid":
                if not tela_ok:
                    missing.append(str(bin_dir / "tela.exe"))
                ckpt_p = models_dir / spec["ckpt_rel"]
                if not ckpt_p.is_file() and not (tela_models / spec["ckpt_rel"]).is_file():
                    missing.append(str(ckpt_p))
        else:
            if not tela_ok:
                missing.append(str(bin_dir / "tela.exe"))
            ckpt_p = models_dir / spec["ckpt_rel"]
            if not ckpt_p.is_file():
                alt_ckpt_p = tela_models / spec["ckpt_rel"]
                if not alt_ckpt_p.is_file():
                    missing.append(str(ckpt_p))
            if spec["lora_rel"]:
                lp = _resolve_lora_path(spec["lora_rel"], models_dir, tela_models)
                if lp is None:
                    missing.append(str(tela_models / spec["lora_rel"]))
            if sid == "alisson_preprocessor_map":
                if not DEFAULT_DA2_CKPT.is_file():
                    missing.append(str(DEFAULT_DA2_CKPT))
                if not (models_dir / scs.REF2V_TURBO8_LORA).is_file():
                    missing.append(str(models_dir / scs.REF2V_TURBO8_LORA))
            if sid in ("akatz_v15", "alisson_v11") and not (models_dir / scs.REF2V_TURBO8_LORA).is_file():
                missing.append(str(models_dir / scs.REF2V_TURBO8_LORA))
            if spec["needs_mask"]:
                sam3_ok = scs.DEFAULT_SAM3_MODEL.is_file() or scs.DEFAULT_SAM3_FALLBACK.is_file()
                if not sam3_ok:
                    missing.append(str(scs.DEFAULT_SAM3_MODEL))
        results.append({
            **spec,
            "ready": not missing,
            "missing": missing,
        })
    return {
        "default_system": DEFAULT_SWAP_SYSTEM,
        "fallback_system": FALLBACK_SWAP_SYSTEM,
        "systems": results,
    }


def build_normal_map_guide_video(
    src_mp4: Path,
    masks_u8: Any,
    out_mp4: Path,
    *,
    strength: float = 6.0,
    alpha: float = 0.75,
    bin_dir: Path = DEFAULT_BIN_DIR,
) -> dict[str, Any]:
    """Generate Alissonerdx red normal-map guide using Depth-Anything-V2-Large -> Sobel normals -> BFSNodes hybrid_tint."""
    import cv2
    import numpy as np
    import torch

    if not DEFAULT_DA2_CKPT.is_file():
        raise FileNotFoundError(f"Missing Depth-Anything-V2-Large weights: {DEFAULT_DA2_CKPT}")
    if str(DEFAULT_AUX_SRC) not in sys.path:
        sys.path.insert(0, str(DEFAULT_AUX_SRC))
    from custom_controlnet_aux.depth_anything_v2.dpt import DepthAnythingV2

    info = scs.probe_video(src_mp4, bin_dir / "ffprobe.exe")
    w, h, total_f = info["width"], info["height"], info["frames"]
    fps_s = info["r_frame_rate"]
    red_rgb = np.array([235.0, 40.0, 40.0], dtype=np.float32) / 255.0

    model = DepthAnythingV2(encoder="vitl", features=256, out_channels=[256, 512, 1024, 1024])
    model.load_state_dict(torch.load(str(DEFAULT_DA2_CKPT), map_location="cpu"))
    model = model.to("cuda:0").eval()

    cap = cv2.VideoCapture(str(src_mp4))
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    enc = subprocess.Popen([
        str(bin_dir / "ffmpeg.exe"), "-y", "-nostdin", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", fps_s, "-i", "pipe:0",
        "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_mp4),
    ], stdin=subprocess.PIPE)
    assert enc.stdin
    marked = 0
    written = 0
    try:
        with torch.inference_mode():
            for fi in range(total_f):
                ok, bgr = cap.read()
                if not ok:
                    break
                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
                if fi < masks_u8.shape[0] and np.any(masks_u8[fi] > 127):
                    marked += 1
                    m = masks_u8[fi] > 127
                    if m.shape != (h, w):
                        m = cv2.resize(m.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST) > 0
                    depth = model.infer_image(bgr, input_size=518)
                    vals = depth[m]
                    d0, d1 = float(np.percentile(vals, 2)), float(np.percentile(vals, 98))
                    dn = cv2.GaussianBlur(np.clip((depth.astype(np.float32) - d0) / (d1 - d0 + 1e-6), 0.0, 1.0), (5, 5), 1.0)
                    gx = cv2.Sobel(dn, cv2.CV_32F, 1, 0, ksize=3) * float(strength)
                    gy = cv2.Sobel(dn, cv2.CV_32F, 0, 1, ksize=3) * float(strength)
                    nx, ny, nz = -gx, gy, np.ones_like(dn)
                    norm = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-6
                    n_rgb = np.clip(np.stack([nx / norm, ny / norm, nz / norm], axis=-1) * 0.5 + 0.5, 0.0, 1.0)
                    gray = n_rgb[..., 0] * 0.299 + n_rgb[..., 1] * 0.587 + n_rgb[..., 2] * 0.114
                    gv = gray[m]
                    g0, g1 = float(np.percentile(gv, 2)), float(np.percentile(gv, 98))
                    gn = np.clip((gray - g0) / (g1 - g0 + 1e-6), 0.0, 1.0)
                    detail = (0.18 + 0.82 * gn)[..., None]
                    tinted = np.clip(detail * red_rgb * float(alpha) + detail * (1.0 - float(alpha)), 0.0, 1.0)
                    m_soft = cv2.GaussianBlur(m.astype(np.float32), (3, 3), 0.7)[..., None]
                    comp = rgb * (1.0 - m_soft) + tinted * m_soft
                    rgb_out = np.clip(np.round(comp * 255.0), 0, 255).astype(np.uint8)
                else:
                    rgb_out = np.clip(np.round(rgb * 255.0), 0, 255).astype(np.uint8)
                enc.stdin.write(rgb_out.tobytes())
                written += 1
    finally:
        cap.release()
        enc.stdin.close()
        del model
        torch.cuda.empty_cache()
    if enc.wait():
        raise RuntimeError("FFmpeg error while encoding red normal-map guide")
    return {"guide_mp4": str(out_mp4), "frames": written, "marked_frames": marked}


def _mux_audio_no_shortest(bin_dir: Path, raw_mp4: Path, orig_mp4: Path, out_mp4: Path) -> None:
    info = scs.probe_video(orig_mp4, bin_dir / "ffprobe.exe")
    if not info["has_audio"]:
        out_mp4.write_bytes(raw_mp4.read_bytes())
        return
    subprocess.run([
        str(bin_dir / "ffmpeg.exe"), "-y", "-nostdin", "-v", "error",
        "-i", str(raw_mp4), "-i", str(orig_mp4),
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "copy", "-movflags", "+faststart",
        str(out_mp4),
    ], check=True)


def main(argv: list[str] | None = None) -> int:
    DEFAULT_TEMP_DIR.mkdir(parents=True, exist_ok=True)
    for k in ("TEMP", "TMP", "TMPDIR"):
        os.environ[k] = str(DEFAULT_TEMP_DIR)

    ap = argparse.ArgumentParser(description="Unified Character & Garment Swap runner.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="Print all swap/garment presets and health status as JSON.")

    p_run = sub.add_parser("run", help="Run any character-swap or WearAct garment preset.")
    p_run.add_argument("--system", choices=tuple(SWAP_SYSTEMS), default=DEFAULT_SWAP_SYSTEM)
    p_run.add_argument("--input", type=Path, required=True)
    p_run.add_argument("--ref", type=Path, action="append", default=[])
    p_run.add_argument("--prompt-file", type=Path, required=True)
    p_run.add_argument("--output", type=Path, required=True)
    p_run.add_argument("--work-dir", type=Path, default=None)
    p_run.add_argument("--masks", type=Path, default=None)
    p_run.add_argument("--text", default="", help="SAM3 track prompt when --masks is omitted.")
    p_run.add_argument("--detail-contrast", type=float, default=None)
    p_run.add_argument("--full-frame", action="store_true")
    p_run.add_argument("--no-full-frame", action="store_true")
    p_run.add_argument("--prompt-neg", default="blurry, deformed, duplicate head, original dark jacket, human face, harsh seam, floating halo")
    p_run.add_argument("--seed", type=int, default=202622)
    p_run.add_argument("--device", type=int, default=0)
    p_run.add_argument("--vae-decode", choices=("auto", "fp16", "int8"), default="auto")
    p_run.add_argument("--compare-video", type=Path, default=None)
    p_run.add_argument("--dry-run", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "list":
        print(json.dumps(check_swap_systems_health(), indent=2, ensure_ascii=False))
        return 0

    spec = SWAP_SYSTEMS[args.system]
    info = scs.probe_video(args.input, DEFAULT_BIN_DIR / "ffprobe.exe")
    w, h, n_f = info["width"], info["height"], info["frames"]
    work_dir = args.work_dir or (DEFAULT_TEMP_DIR / f"cswap_{args.system}_{args.output.stem}")
    work_dir.mkdir(parents=True, exist_ok=True)
    dc = float(args.detail_contrast) if args.detail_contrast is not None else float(spec["default_detail_contrast"])
    full_f = False if args.no_full_frame else (True if args.full_frame else bool(spec["default_full_frame"]))

    warnings: list[str] = []
    if not spec["needs_mask"] and spec["category"] == "character" and n_f > int(spec["recommended_max_frames"]):
        warnings.append(
            f"Безмасковый пресет {args.system} проверен на <= {spec['recommended_max_frames']}f; на {n_f}f с монтажными склейками возможен дрейф тайминга! Для длинных роликов используйте openjutsu_grey_mannequin."
        )

    print(f"========== PRE-FLIGHT SUMMARY ({spec['title']}) ==========", flush=True)
    print(f"  Input: {args.input.name} ({w}x{h}, {n_f}f) -> {args.output.name}", flush=True)
    print(f"  Refs: {len(args.ref)} | steps={spec['default_steps']} | shift={spec['default_shift']} | cfg={spec['default_cfg']} | dc={dc:g} | full_frame={full_f}", flush=True)
    print("  Spark: OFF | CodecOPSD: full | Ref size: :max | Audio: copy (no -shortest)", flush=True)
    for ww in warnings:
        print(f"  [!] {ww}", flush=True)
    print("=========================================================", flush=True)

    if args.dry_run:
        print(json.dumps({"system": args.system, "spec": spec, "frames": n_f, "size": f"{w}x{h}", "warnings": warnings, "full_frame": full_f, "detail_contrast": dc}, indent=2, ensure_ascii=False))
        return 0

    if not args.ref:
        raise ValueError("Provide at least one --ref image.")

    env = dict(os.environ)
    env.update({
        "TEMP": str(DEFAULT_TEMP_DIR), "TMP": str(DEFAULT_TEMP_DIR), "TMPDIR": str(DEFAULT_TEMP_DIR),
        "TELA_MODELS": str(DEFAULT_TELA_MODELS), "TELA_CACHE": r"V:\Tela_Cache",
        "TELA_VRAM_BUDGET": env.get("TELA_VRAM_BUDGET") or "18gb",
        "TELA_GPU_LIMIT": env.get("TELA_GPU_LIMIT") or "80",
    })
    env.pop("CUDA_VISIBLE_DEVICES", None)

    if args.system == "wearact_openjutsu_hybrid":
        py = str(DEFAULT_COMFY_PY if DEFAULT_COMFY_PY.is_file() else sys.executable)
        cmd = [
            py, "-B", "-u", "-X", "utf8", str(TOOLS_DIR / "garment_tryon_hybrid.py"),
            "--mode", "hybrid",
            "--input-video", str(args.input),
            "--reference-image", str(args.ref[0]),
            "--prompt", args.prompt_file.read_text(encoding="utf-8").strip(),
            "--output-video", str(args.output),
            "--work-dir", str(work_dir),
            "--detail-contrast", f"{dc:g}",
            "--seed", str(args.seed),
        ]
        if args.masks:
            cmd.extend(["--masks-npz", str(args.masks)])
        if args.text:
            cmd.extend(["--track-text", str(args.text)])
        if args.compare_video:
            cmd.extend(["--compare-video", str(args.compare_video)])
        subprocess.run(cmd, cwd=str(ROOT), env=env, check=True)
        return 0

    if args.system == "wearact_tryon":
        py = str(DEFAULT_COMFY_PY if DEFAULT_COMFY_PY.is_file() else sys.executable)
        cmd = [
            py, "-B", "-u", str(TOOLS_DIR / "wearact_tryon.py"),
            "--input-video", str(args.input),
            "--reference-image", str(args.ref[0]),
            "--prompt-file", str(args.prompt_file),
            "--output-video", str(args.output),
            "--height", str((h + 31) // 32 * 32),
            "--width", str((w + 31) // 32 * 32),
            "--seed", str(args.seed),
            "--device", f"cuda:{args.device}",
        ]
        if args.compare_video:
            cmd.extend(["--compare-video", str(args.compare_video)])
        subprocess.run(cmd, cwd=str(ROOT), env=env, check=True)
        return 0

    if args.system in ("openjutsu_grey_mannequin", "base_25_soft"):
        py = str(DEFAULT_COMFY_PY if DEFAULT_COMFY_PY.is_file() else sys.executable)
        cmd = [
            py, "-B", "-u", str(TOOLS_DIR / "h3_sam3_crop_stitch.py"), "run",
            "--input", str(args.input),
            "--mode", "replace",
            "--replace-mode", "grey_mannequin" if args.system == "openjutsu_grey_mannequin" else "standard",
            "--lora-preset", "base_25",
            "--prompt-file", str(args.prompt_file),
            "--output", str(args.output),
            "--work-dir", str(work_dir),
            "--denoise", "1.0",
            "--cfg", f"{spec['default_cfg']:g}",
            "--detail-contrast", f"{dc:g}",
            "--spark", "off",
            "--vae-decode", args.vae_decode,
            "--seed", str(args.seed),
            "--device", str(args.device),
            "--bin", str(DEFAULT_BIN_DIR),
            "--models", str(DEFAULT_MODELS_DIR),
        ]
        if full_f:
            cmd.append("--full-frame")
        if spec["default_cfg"] > 1.0:
            cmd.extend(["--prompt-neg", args.prompt_neg])
        if args.system == "base_25_soft":
            cmd.extend(["--grow-px", "16", "--feather-px", "18", "--diff-diffusion-softness", "0.55"])
        if args.masks:
            cmd.extend(["--masks", str(args.masks)])
        elif args.text:
            cmd.extend(["--text", args.text])
        else:
            raise ValueError(f"{args.system} requires --masks (.npz) or --text (SAM3 prompt).")
        for r in args.ref:
            cmd.extend(["--ref", str(r)])
        subprocess.run(cmd, cwd=str(ROOT), env=env, check=True)
        return 0

    # Direct tela.exe LoRA swap presets (viggle_remake_fro, akatz_v15, kobe_v1, alisson_v11, alisson_preprocessor_map)
    guide_mp4 = args.input
    if args.system == "alisson_preprocessor_map":
        import numpy as np

        masks_path = args.masks
        if masks_path is None:
            if not args.text:
                raise ValueError("alisson_preprocessor_map requires --masks (.npz) or --text (SAM3 prompt).")
            masks_path = work_dir / "masks.npz"
            scs.run_sam3_track(args.input, args.text, masks_path, bin_dir=DEFAULT_BIN_DIR)
        masks_u8 = np.load(str(masks_path))["masks"]
        guide_mp4 = work_dir / "guide_normal_map.mp4"
        gm_rep = build_normal_map_guide_video(args.input, masks_u8, guide_mp4, bin_dir=DEFAULT_BIN_DIR)
        print(f"[char_swap] Built red normal-map guide: {gm_rep}", flush=True)

    raw_mp4 = work_dir / f"{args.output.stem}_raw.mp4"
    if args.system == "viggle_remake_fro":
        knots_csv = "1.0,0.990476,0.965243,0.923077,0.8,0.631579,0.0"
    else:
        knots_csv = ",".join(f"{k:g}" for k in scs._shifted_knots(int(spec["default_steps"]), 12.0 if spec["default_shift"] == "12/3" else 6.0))
    dec_vae = DEFAULT_TELA_MODELS / scs.VIDEO_VAE_MT_FP16
    dec_quant = "fp16" if dec_vae.is_file() else "int8:bf16"
    if not dec_vae.is_file():
        dec_vae = DEFAULT_MODELS_DIR / scs.VIDEO_VAE_DEC

    ckpt_abs = DEFAULT_MODELS_DIR / spec["ckpt_rel"]
    if not ckpt_abs.is_file():
        ckpt_abs = DEFAULT_TELA_MODELS / spec["ckpt_rel"]
    dit_quant = "w4a8" if args.system == "viggle_remake_fro" else "int8"

    cmd = [
        str(DEFAULT_BIN_DIR / "tela.exe"), "render",
        *(["--preset", "viggle-remake"] if args.system == "viggle_remake_fro" else []),
        "--models", str(DEFAULT_MODELS_DIR),
        "--checkpoint", str(ckpt_abs),
        "--text-encoder", str(DEFAULT_MODELS_DIR / scs.TEXT_ENC),
        "--video-vae", str(DEFAULT_MODELS_DIR / scs.VIDEO_VAE),
        "--video-vae-decode", str(dec_vae),
        "--audio-vae", str(DEFAULT_MODELS_DIR / scs.AUDIO_VAE),
        "--device", str(args.device),
        "--quant", f"dit={dit_quant}", "--quant", "text=int8",
        "--quant", f"vae-video-dec={dec_quant}", "--quant", "vae-video-enc=fp16",
    ]
    if args.system == "viggle_remake_fro":
        cmd.extend(["--lora", f"{DEFAULT_TELA_MODELS / spec['lora_rel']}:1.0:branch"])
        cmd.extend(["--spark", "off", "--ref-tokens", "full"])
    else:
        cmd.extend(["--lora", f"{DEFAULT_TELA_MODELS / spec['lora_rel']}:1.0:branch"])
        if args.system in ("akatz_v15", "alisson_v11", "alisson_preprocessor_map"):
            cmd.extend(["--lora", f"{DEFAULT_MODELS_DIR / scs.REF2V_TURBO8_LORA}:1.0:branch"])
        if args.system in ("alisson_v11", "alisson_preprocessor_map"):
            cmd.extend(["--remake", "on"])
    if args.system == "viggle_remake_fro":
        cmd.extend([
            "--ref", str(guide_mp4),
            *[x for r in args.ref for x in ("--ref", f"{r}:max")],
            "--size", f"{w}x{h}", "--frames", str(n_f),
            "--window-frames", "0" if n_f <= 362 else "124",
            "--seed", str(args.seed),
            "--prompt", f"@{args.prompt_file}",
            "--preview", "off", "--metadata", "none",
            "-o", str(raw_mp4),
        ])
    else:
        cmd.extend([
            "--ref", str(guide_mp4),
            *[x for r in args.ref for x in ("--ref", f"{r}:max")],
            "--audio", "forced",
            "--size", f"{w}x{h}", "--frames", str(n_f),
            "--window-frames", "0" if n_f <= 362 else "124",
            "--sampler", "er_sde" if args.system == "akatz_v15" else "euler",
            "--knots", knots_csv,
            "--shift", str(spec["default_shift"]),
            "--cfg", "1", "--spark", "off", "--ref-tokens", "full",
            "--seed", str(args.seed),
            "--prompt", f"@{args.prompt_file}",
            "--preview", "off", "--metadata", "none",
            "-o", str(raw_mp4),
        ])
    subprocess.run(cmd, cwd=str(ROOT), env=env, check=True)
    _mux_audio_no_shortest(DEFAULT_BIN_DIR, raw_mp4, args.input, args.output)
    if abs(dc) > 1e-4:
        dc_in = work_dir / f"{args.output.stem}_pre_dc.mp4"
        dc_in.write_bytes(args.output.read_bytes())
        scs.apply_detail_contrast_video(dc_in, args.output, detail_contrast=dc, audio_source_mp4=args.input, bin_dir=DEFAULT_BIN_DIR)
    rep = {"system": args.system, "output": str(args.output), "guide_mp4": str(guide_mp4), "warnings": warnings, "frames": n_f, "size": f"{w}x{h}"}
    args.output.with_suffix(".report.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(rep, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
