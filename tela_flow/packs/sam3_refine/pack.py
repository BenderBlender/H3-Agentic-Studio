"""SAM3 Floating-Mask Crop-and-Stitch pack (`h3.sam3_refine`)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from tela_flow.catalog import resolve_catalog_model
from tela_flow.contracts import (
    NodeSpec,
    PORT_ANY,
    PORT_IMAGES,
    PORT_PROMPT,
    PORT_VIDEO,
    PackManifest,
    PortSpec,
    WidgetSpec,
)
from tela_flow.pack_helpers import (
    BIN_DIR,
    ROOT,
    ensure_tools_on_path,
    parse_tela_telemetry,
    resolve_base_models_root,
    sha256_file,
    unique_target_path,
)
from tela_flow.status import make_feature


ensure_tools_on_path()
import h3_sam3_crop_stitch as scs  # noqa: E402


DEFAULT_COMFY_PY = Path(r"M:\ComfyUI-Easy-Install_9_work_1\ComfyUI-Easy-Install\python_embeded\python.exe")


def _resolve_sam3_python() -> Path:
    return DEFAULT_COMFY_PY if DEFAULT_COMFY_PY.is_file() else Path("python")


def _health_check() -> dict[str, Any]:
    missing: list[str] = []
    py = _resolve_sam3_python()
    if not py.is_file():
        missing.append(str(py))
    ckpt = scs.DEFAULT_SAM3_MODEL if scs.DEFAULT_SAM3_MODEL.is_file() else scs.DEFAULT_SAM3_FALLBACK
    if not ckpt.is_file():
        missing.append(str(scs.DEFAULT_SAM3_MODEL))
    for bin_name in ("tela.exe", "ffmpeg.exe", "ffprobe.exe"):
        if not (BIN_DIR / bin_name).is_file():
            missing.append(str(BIN_DIR / bin_name))
    base_models = resolve_base_models_root()
    for rel in (scs.REF2VA_CKPT, scs.TEXT_ENC, scs.VIDEO_VAE, scs.VIDEO_VAE_DEC, scs.AUDIO_VAE, scs.TAOMATE_LORA, scs.LMS_LORA):
        p = base_models / rel
        if not p.is_file():
            missing.append(str(p))
    return {"ok": not missing, "missing": missing, "notes": [f"sam3={ckpt}", f"py={py}"]}


def _compile_sam3(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    errs: list[str] = []
    warns: list[str] = []
    mode = str(params.get("mode") or "refine_face").strip()
    if mode not in scs.MODE_PRESETS:
        errs.append(f"Неизвестный режим SAM3: {mode!r}")
        mode = "refine_face"
    preset = scs.MODE_PRESETS[mode]

    track_text = str(params.get("track_text") or "").strip()
    masks_path = str(params.get("masks_npz") or "").strip()
    if not track_text and not masks_path:
        errs.append("Укажите track_text (напр. 'woman face') или путь к готовому файлу масок .npz.")

    crop_raw = str(params.get("crop_size") or "").strip()
    if crop_raw:
        parts = crop_raw.lower().replace("×", "x").split("x")
        if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
            errs.append(f"Неверный формат crop_size: {crop_raw!r} (ожидается WxH, кратно 32)")
            cw, ch = preset["crop_size"]
        else:
            cw, ch = int(parts[0]), int(parts[1])
            if cw < 256 or ch < 256 or cw % 32 or ch % 32:
                errs.append(f"crop_size должен быть кратен 32 и >= 256 (указано {cw}x{ch})")
    else:
        cw, ch = preset["crop_size"]

    lora_preset = str(params.get("lora_preset") or "taomate_lms").strip()
    if lora_preset not in scs.LORA_PRESETS:
        errs.append(f"Неизвестный LoRA-пресет SAM3: {lora_preset!r}")
        lora_preset = "taomate_lms"
    raw_ls = params.get("lora_strength")
    lora_strength = -1.0 if (raw_ls is None or raw_ls == "") else float(raw_ls)
    if not (-1.0 <= lora_strength <= 2.5):
        errs.append(f"Вес LoRA вне диапазона (-1..2.5): {lora_strength:g}")
        lora_strength = -1.0
    lora_file = str(params.get("lora_file") or "auto").strip()
    lora_mode = str(params.get("lora_mode") or "branch").strip().lower()
    if lora_mode not in ("branch", "fold"):
        lora_mode = "branch"
    lora_cli_specs: list[str] = []
    lora_file_resolved = ""
    lora_chip_label = f"LoRA: {lora_preset}"
    lora_chip_state = "on"
    if lora_file and lora_file.lower() != "auto":
        if lora_file.lower() == "none":
            lora_cli_specs = ["none"]
            lora_chip_label = "LoRA: выкл."
            lora_chip_state = "off"
        else:
            lp_path, lp_meta, lp_err = resolve_catalog_model(lora_file, "lora", allow_auto=False, allow_none=False)
            if lp_err or lp_path is None:
                errs.append(f"Своя LoRA не найдена/несовместима: {lp_err or lora_file}")
            elif lp_meta and str(lp_meta.get("role") or "").lower() == "codecopsd":
                errs.append("CodecOPSD не подключается как обычная LoRA в SAM3 Refine.")
            else:
                lora_file_resolved = str(lp_path)
                eff_w = 1.0 if lora_strength < 0.0 else lora_strength
                if eff_w == 0.0:
                    lora_cli_specs = ["none"]
                    lora_chip_label = "LoRA: выкл. (0)"
                    lora_chip_state = "off"
                else:
                    ov = str((lp_meta or {}).get("overlay_companion") or "").strip()
                    req_fold = bool((lp_meta or {}).get("requires_overlay_fold", False))
                    split_ready = bool((lp_meta or {}).get("split_branch_ready", False))
                    eff_mode = lora_mode
                    if req_fold and not split_ready and not ov:
                        eff_mode = "fold"
                        if lora_mode != "fold":
                            warns.append(f"LoRA {lp_path.name} требует режим :fold — переключено автоматически.")
                    if ov:
                        lora_cli_specs = [f"{ov}:1:fold", f"{lp_path}:{eff_w:g}:{eff_mode}"]
                    else:
                        lora_cli_specs = [f"{lp_path}:{eff_w:g}:{eff_mode}"]
                    lora_chip_label = f"LoRA: {lp_path.stem[:20]} ×{eff_w:g}"
    else:
        if lora_preset in ("base", "base_25") or lora_strength == 0.0:
            lora_chip_label = f"LoRA: выкл. ({lora_preset})" if lora_preset in ("base", "base_25") else "LoRA: выкл. (0)"
            lora_chip_state = "off"
        elif lora_strength < 0.0:
            lora_chip_label = f"LoRA: {lora_preset} (авто)"
        else:
            lora_chip_label = f"LoRA: {lora_preset} ×{lora_strength:g}"
    knots_raw = str(params.get("knots") or "").strip()
    lp_knots = scs.LORA_PRESETS[lora_preset]["default_knots"]
    knots = tuple(lp_knots if lp_knots is not None else preset["knots"])
    if knots_raw:
        try:
            knots = scs._parse_knots(knots_raw)
        except ValueError as exc:
            errs.append(f"Некорректная сетка σ (knots): {exc}")

    pad_factor = float(params.get("pad_factor") or 0.0)
    if pad_factor <= 0:
        pad_factor = float(preset["pad_factor"])
    grow_px = int(params.get("grow_px") if params.get("grow_px") is not None else -1)
    if grow_px < 0:
        grow_px = int(preset["grow_px"])
    feather_px = int(params.get("feather_px") if params.get("feather_px") is not None else -1)
    if feather_px < 0:
        feather_px = int(preset["feather_px"])
    stitch_grow_px = int(params.get("stitch_grow_px") if params.get("stitch_grow_px") is not None else -1)
    if stitch_grow_px < 0:
        stitch_grow_px = int(preset.get("stitch_grow_px", grow_px))
    stitch_feather_px = int(params.get("stitch_feather_px") if params.get("stitch_feather_px") is not None else -1)
    if stitch_feather_px < 0:
        stitch_feather_px = int(preset.get("stitch_feather_px", feather_px))
    mask_close_px = int(params.get("mask_close_px") if params.get("mask_close_px") is not None else -1)
    if mask_close_px < 0:
        mask_close_px = int(preset.get("mask_close_px", 0))
    mask_smooth_frames = max(1, int(params.get("mask_smooth_frames") if params.get("mask_smooth_frames") is not None else 3))
    color_smooth_alpha = float(params.get("color_smooth_alpha") if params.get("color_smooth_alpha") is not None else 0.25)
    color_smooth_alpha = max(0.01, min(1.0, color_smooth_alpha))
    fade_frames = max(0, int(params.get("fade_frames") if params.get("fade_frames") is not None else 0))
    grow_shape = str(params.get("grow_shape") or preset.get("grow_shape", "round")).strip().lower()
    if grow_shape not in ("round", "square"):
        grow_shape = "round"
    feather_mode = str(params.get("feather_mode") or preset.get("feather_mode", "outward")).strip().lower()
    if feather_mode not in ("outward", "symmetric"):
        feather_mode = "outward"
    diff_diffusion = str(params.get("diff_diffusion") or preset.get("diff_diffusion", "on")).strip().lower()
    if diff_diffusion not in ("on", "auto", "off"):
        diff_diffusion = "on"
    raw_dds = params.get("diff_diffusion_softness")
    diff_diffusion_softness = -1.0 if (raw_dds is None or raw_dds == "") else float(raw_dds)
    if diff_diffusion_softness < 0.0:
        diff_diffusion_softness = float(preset.get("diff_diffusion_softness", 0.2))
    diff_diffusion_softness = max(0.0, min(1.0, diff_diffusion_softness))
    mask_token_align = str(params.get("mask_token_align") or "on").strip().lower()
    if mask_token_align not in ("on", "off"):
        mask_token_align = "on"
    mask_cleanup_method = str(params.get("mask_cleanup_method") or "shrink_grow").strip().lower()
    if mask_cleanup_method not in ("shrink_grow", "components"):
        mask_cleanup_method = "shrink_grow"
    mask_cleanup_min_area = max(0, int(params.get("mask_cleanup_min_area") if params.get("mask_cleanup_min_area") is not None else 500))
    mask_cleanup_shrink = max(0, int(params.get("mask_cleanup_shrink") if params.get("mask_cleanup_shrink") is not None else 0))
    mask_cleanup_min_frames = max(1, int(params.get("mask_cleanup_min_frames") if params.get("mask_cleanup_min_frames") is not None else 1))
    mask_cleanup_edge_grow = max(0, int(params.get("mask_cleanup_edge_grow") if params.get("mask_cleanup_edge_grow") is not None else 0))
    crop_planner = str(params.get("crop_planner") or "ema").strip().lower()
    if crop_planner not in ("ema", "lp_tracked", "combined"):
        crop_planner = "ema"
    crop_upscale_mp = max(0.0, min(4.0, float(params.get("crop_upscale_mp") if params.get("crop_upscale_mp") is not None else 0.0)))
    crop_resize_method = str(params.get("crop_resize_method") or "auto").strip().lower()
    if crop_resize_method not in ("auto", "lanczos", "bicubic"):
        crop_resize_method = "auto"
    causal_overlap_frames = max(0, min(9, int(params.get("causal_overlap_frames") if params.get("causal_overlap_frames") is not None else 9)))
    lp_movement_cost = max(0.01, float(params.get("lp_movement_cost") if params.get("lp_movement_cost") is not None else 1.0))
    lp_min_padding = max(0.0, min(1.0, float(params.get("lp_min_padding") if params.get("lp_min_padding") is not None else 0.7)))
    lp_end_tightening = max(0.0, min(1.0, float(params.get("lp_end_tightening") if params.get("lp_end_tightening") is not None else 0.0)))
    reverse_shot = bool(params.get("reverse_shot", False))
    reverse_shot_auto = bool(params.get("reverse_shot_auto", False))
    replace_mode = str(params.get("replace_mode") or "standard").strip().lower()
    if replace_mode not in scs.REPLACE_MODES:
        replace_mode = "standard"
    full_frame = bool(params.get("full_frame", False))
    work_size = str(params.get("work_size") or "").strip().lower()
    upscale_composite = str(params.get("upscale_composite") or "off").strip().lower()
    if upscale_composite not in scs.UPSCALE_COMPOSITE_MODES:
        upscale_composite = "off"
    detail_contrast = max(-0.8, min(0.8, float(params.get("detail_contrast") if params.get("detail_contrast") is not None else 0.0)))
    detail_contrast_sigma = max(0.5, min(24.0, float(params.get("detail_contrast_sigma") if params.get("detail_contrast_sigma") is not None else 6.0)))
    cfg_val = max(1.0, min(8.0, float(params.get("cfg") if params.get("cfg") is not None else 1.0)))
    prompt_neg = str(params.get("prompt_neg") or "").strip()
    if cfg_val > 1.0 and not prompt_neg:
        errs.append("При CFG > 1.0 необходимо указать непустой негативный промпт (prompt_neg).")
    denoise = float(params.get("denoise") or 0.0)
    if denoise <= 0:
        denoise = float(preset["denoise"])
    min_seg = max(1, int(params.get("min_segment_frames") if params.get("min_segment_frames") is not None else 3))
    score_thr = float(params.get("score_threshold") or 0.30)
    spark = str(params.get("spark") or "off").strip().lower()
    if spark not in ("off", "on"):
        spark = "off"
    vae_decode = str(params.get("vae_decode") or "auto").strip().lower()
    if vae_decode not in ("auto", "fp16", "int8"):
        vae_decode = "auto"

    if mode == "refine_object" and cw < 768 and ch < 768:
        warns.append("Для крупных объектов ставьте crop_size >= исходному боксу (напр. 1024×1024), иначе детали замылятся при даунскейле.")

    if mode == "replace" and diff_diffusion != "off" and feather_px > 0 and feather_mode == "symmetric":
        warns.append("В режиме replace симметричное размытие + diff_diffusion может выбелить цвет исходного объекта. Используйте feather_mode=outward (по умолч.) + diff_diffusion_softness=0.2.")
    eff_sg_warn = stitch_grow_px if stitch_grow_px >= 0 else grow_px
    eff_sf_warn = stitch_feather_px if stitch_feather_px >= 0 else feather_px
    if mode == "replace" and diff_diffusion == "off" and grow_px >= 20 and (eff_sg_warn >= 10 or eff_sf_warn >= 12):
        warns.append(
            f"Широкая маска (grow_px={grow_px}, stitch_grow={eff_sg_warn}, stitch_feather={eff_sf_warn}) при diff_diffusion=off "
            "может дать тёплый жёлтый ореол над краями объекта (как на base_25 f210/f214 и pdd8 f109). "
            "Рекомендуемый стек: grow=6 round, feather=6 outward, dd=on (soft=0.2), stitch=0/5/0."
        )

    vin = inputs.get("video") or {}
    if not isinstance(vin, dict) or (not vin.get("path") and not vin.get("pending")):
        errs.append("Не подключено входное видео (video).")

    refs = inputs.get("references") or []
    features = [
        make_feature("mode", f"SAM3: {mode}", "on"),
        make_feature("lora", lora_chip_label, lora_chip_state),
        make_feature("edge", f"DD:{diff_diffusion}({diff_diffusion_softness:g}) {grow_shape}/{feather_mode}", "on" if diff_diffusion != "off" else "off"),
        make_feature("crop", f"{cw}×{ch} ({crop_planner})", "on"),
        make_feature("spark", f"Spark: {spark.upper()}", "on" if spark == "on" else "off"),
        make_feature("min_seg", f"Мин. сегмент: {min_seg} к.", "on"),
        make_feature("refs", f"Рефов: {len(refs)} (:max)" if refs else "Без фото-рефов", "on" if refs else "off"),
    ]
    if reverse_shot or reverse_shot_auto:
        features.append(make_feature("reverse", "Reverse Shot" if reverse_shot else "Reverse Auto", "on"))
    if replace_mode == "grey_mannequin":
        features.append(make_feature("replace_mode", "OpenJutsu GreyM", "on"))
    elif replace_mode == "flat_grey":
        features.append(make_feature("replace_mode", "FlatGrey Silhouette", "on"))
    if full_frame:
        features.append(make_feature("full_frame", f"Full-Frame ({work_size})" if work_size else "Full-Frame 1-Pass", "on"))
    if upscale_composite != "off":
        features.append(make_feature("up_comp", f"UpComp: {upscale_composite}", "on"))
    if abs(detail_contrast) > 1e-4:
        features.append(make_feature("dc", f"DetailContrast: {detail_contrast:g}", "on"))
    effective = {
        "mode": mode,
        "track_text": track_text,
        "masks_npz": masks_path,
        "crop_size": f"{cw}x{ch}",
        "pad_factor": pad_factor,
        "crop_planner": crop_planner,
        "crop_upscale_mp": crop_upscale_mp,
        "crop_resize_method": crop_resize_method,
        "causal_overlap_frames": causal_overlap_frames,
        "lp_movement_cost": lp_movement_cost,
        "lp_min_padding": lp_min_padding,
        "lp_end_tightening": lp_end_tightening,
        "reverse_shot": reverse_shot,
        "reverse_shot_auto": reverse_shot_auto,
        "replace_mode": replace_mode,
        "full_frame": full_frame,
        "work_size": work_size,
        "upscale_composite": upscale_composite,
        "detail_contrast": detail_contrast,
        "detail_contrast_sigma": detail_contrast_sigma,
        "cfg": cfg_val,
        "audio_mode": str(params.get("audio_mode") or "auto").strip().lower(),
        "prompt_neg": prompt_neg,
        "knots": ",".join(f"{k:g}" for k in knots),
        "grow_px": grow_px,
        "feather_px": feather_px,
        "grow_shape": grow_shape,
        "feather_mode": feather_mode,
        "stitch_grow_px": stitch_grow_px,
        "stitch_feather_px": stitch_feather_px,
        "mask_close_px": mask_close_px,
        "mask_smooth_frames": mask_smooth_frames,
        "mask_cleanup_method": mask_cleanup_method,
        "mask_cleanup_min_area": mask_cleanup_min_area,
        "mask_cleanup_shrink": mask_cleanup_shrink,
        "mask_cleanup_min_frames": mask_cleanup_min_frames,
        "mask_cleanup_edge_grow": mask_cleanup_edge_grow,
        "color_smooth_alpha": color_smooth_alpha,
        "fade_frames": fade_frames,
        "diff_diffusion": diff_diffusion,
        "diff_diffusion_softness": diff_diffusion_softness,
        "mask_token_align": mask_token_align,
        "lora_preset": lora_preset,
        "lora_strength": lora_strength,
        "lora_file": lora_file_resolved or (lora_file if lora_file.lower() in ("auto", "none") else ""),
        "lora_mode": lora_mode,
        "lora_cli_specs": lora_cli_specs,
        "denoise": denoise,
        "min_segment_frames": min_seg,
        "score_threshold": score_thr,
        "spark": spark,
        "vae_decode": vae_decode,
        "seed": str(params.get("seed") or "202620"),
    }
    script = ROOT / "tools" / "h3_sam3_crop_stitch.py"
    fp = f"{script.stat().st_size}:{script.stat().st_mtime_ns}" if script.is_file() else ""
    return {
        "effective": effective,
        "models": [str(scs.DEFAULT_SAM3_MODEL)],
        "worker_fingerprint": f"h3_sam3_crop_stitch:{fp}",
        "outputs_preview": {"video": {"pending": True}},
        "features": features,
        "warnings": warns,
        "errors": errs,
    }


def _execute_sam3(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    eff = dict(ctx.plan_node["compiled"]["effective"])

    vin = inputs.get("video") or {}
    in_mp4 = Path(str(vin.get("path") or ""))
    if not in_mp4.is_file():
        raise FileNotFoundError(f"Входное видео не найдено: {in_mp4}")

    prompt_in = inputs.get("prompt") or {}
    prompt_path = Path(str(prompt_in.get("path") or ""))
    if not prompt_path.is_file():
        pt = str(prompt_in.get("text") or "").strip()
        if not pt:
            raise ValueError("Не передан промт на вход SAM3 Refine")
        prompt_path = ctx.artifacts_dir / f"{ctx.node_id}_sam3_prompt.txt"
        prompt_path.write_text(pt + "\n", encoding="utf-8")

    out_mp4 = unique_target_path(ctx.outputs_dir, f"{ctx.node_id}_{eff['mode']}_{ctx.plan_node['cache_key'][:8]}", ".mp4")
    work_dir = ctx.artifacts_dir / f"{ctx.node_id}_sam3_work"
    py = _resolve_sam3_python()
    script = ROOT / "tools" / "h3_sam3_crop_stitch.py"
    cmd = [
        str(py), "-B", "-u", str(script), "run",
        "--input", str(in_mp4),
        "--mode", eff["mode"],
        "--prompt-file", str(prompt_path),
        "--output", str(out_mp4),
        "--work-dir", str(work_dir),
        "--crop-size", eff["crop_size"],
        "--pad-factor", str(eff["pad_factor"]),
        "--knots", eff["knots"],
        "--grow-px", str(eff["grow_px"]),
        "--feather-px", str(eff["feather_px"]),
        "--grow-shape", str(eff["grow_shape"]),
        "--feather-mode", str(eff["feather_mode"]),
        "--stitch-grow-px", str(eff["stitch_grow_px"]),
        "--stitch-feather-px", str(eff["stitch_feather_px"]),
        "--mask-close-px", str(eff["mask_close_px"]),
        "--mask-smooth-frames", str(eff["mask_smooth_frames"]),
        "--mask-cleanup-method", str(eff["mask_cleanup_method"]),
        "--mask-cleanup-min-area", str(eff["mask_cleanup_min_area"]),
        "--mask-cleanup-shrink", str(eff["mask_cleanup_shrink"]),
        "--mask-cleanup-min-frames", str(eff["mask_cleanup_min_frames"]),
        "--mask-cleanup-edge-grow", str(eff["mask_cleanup_edge_grow"]),
        "--color-smooth-alpha", str(eff["color_smooth_alpha"]),
        "--fade-frames", str(eff["fade_frames"]),
        "--diff-diffusion", str(eff["diff_diffusion"]),
        "--diff-diffusion-softness", f"{float(eff['diff_diffusion_softness']):g}",
        "--mask-token-align", str(eff["mask_token_align"]),
        "--crop-planner", str(eff["crop_planner"]),
        "--crop-upscale-mp", f"{float(eff['crop_upscale_mp']):g}",
        "--crop-resize-method", str(eff["crop_resize_method"]),
        "--causal-overlap-frames", str(eff["causal_overlap_frames"]),
        "--lp-movement-cost", f"{float(eff['lp_movement_cost']):g}",
        "--lp-min-padding", f"{float(eff['lp_min_padding']):g}",
        "--lp-end-tightening", f"{float(eff['lp_end_tightening']):g}",
        "--lora-preset", str(eff["lora_preset"]),
        "--lora-strength", f"{float(eff.get('lora_strength', -1.0)):g}",
        "--lora-mode", str(eff.get("lora_mode") or "branch"),
        "--denoise", str(eff["denoise"]),
        "--audio-mode", str(eff.get("audio_mode") or "auto"),
        "--min-segment-frames", str(eff["min_segment_frames"]),
        "--score-threshold", str(eff["score_threshold"]),
        "--seed", str(eff["seed"]),
        "--device", str(getattr(ctx, "gpu_device", 0)),
        "--spark", eff["spark"],
        "--vae-decode", str(eff.get("vae_decode") or "auto"),
        "--models", str(resolve_base_models_root()),
        "--bin", str(BIN_DIR),
    ]
    if eff.get("reverse_shot"):
        cmd.append("--reverse-shot")
    if eff.get("reverse_shot_auto"):
        cmd.append("--reverse-shot-auto")
    if str(eff.get("replace_mode") or "standard") != "standard":
        cmd.extend(["--replace-mode", str(eff["replace_mode"])])
    if eff.get("full_frame"):
        cmd.append("--full-frame")
    if str(eff.get("work_size") or "").strip():
        cmd.extend(["--work-size", str(eff["work_size"]).strip()])
    if str(eff.get("upscale_composite") or "off") != "off":
        cmd.extend(["--upscale-composite", str(eff["upscale_composite"])])
    if abs(float(eff.get("detail_contrast") or 0.0)) > 1e-4:
        cmd.extend(["--detail-contrast", f"{float(eff['detail_contrast']):g}", "--detail-contrast-sigma", f"{float(eff.get('detail_contrast_sigma') or 6.0):g}"])
    if float(eff.get("cfg") or 1.0) > 1.0:
        cmd.extend(["--cfg", f"{float(eff['cfg']):g}", "--prompt-neg", str(eff.get("prompt_neg") or "")])
    if eff.get("lora_cli_specs"):
        for lspec in eff["lora_cli_specs"]:
            cmd.extend(["--lora-spec", str(lspec)])
    elif eff.get("lora_file") and str(eff["lora_file"]).lower() not in ("auto", "none"):
        cmd.extend(["--lora-file", str(eff["lora_file"])])
    if eff["masks_npz"]:
        cmd.extend(["--masks", eff["masks_npz"]])
    else:
        cmd.extend(["--text", eff["track_text"]])
    for r in inputs.get("references") or []:
        if isinstance(r, dict) and r.get("abs_path"):
            cmd.extend(["--ref", str(r["abs_path"])])

    env = ctx.make_env(extra={"TELA_CACHE": r"V:\Tela_Cache", "COMFYUI_MODELS": "off"})
    rc, lines = ctx.run_subprocess(cmd, env=env, cwd=ROOT)
    if rc != 0 or not out_mp4.is_file():
        raise RuntimeError(f"SAM3 Refine завершился с ошибкой (rc={rc})")

    outputs: dict[str, Any] = {
        "video": {
            "path": str(out_mp4),
            "name": out_mp4.name,
            "sha256": sha256_file(out_mp4),
            "bytes": out_mp4.stat().st_size,
            "stamp_mp4": True,
        }
    }
    rep_file = out_mp4.with_suffix(".report.json")
    if rep_file.is_file():
        import json as _json
        try:
            rep_j = _json.loads(rep_file.read_text(encoding="utf-8"))
            for key in ("mask_preview_mp4", "mask_preview_jpg"):
                pval = Path(str(rep_j.get(key) or ""))
                if pval.is_file():
                    outputs[key] = {"path": str(pval), "name": pval.name, "bytes": pval.stat().st_size}
        except (OSError, ValueError):
            pass

    return {
        "effective": eff,
        "launch": {"backend": "native_cli", "worker": "h3_sam3_crop_stitch.py", "argv": cmd},
        "models": ctx.plan_node["compiled"]["models"],
        "telemetry": parse_tela_telemetry(lines),
        "outputs": outputs,
    }


def _compile_frame_range_mask(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    errs: list[str] = []
    w = max(2, int(params.get("width") or 1344))
    h = max(2, int(params.get("height") or 576))
    n = max(1, int(params.get("frames") or 124))
    fps = max(1.0, float(params.get("fps") or 24.0))
    ranges = str(params.get("ranges") or "0:24").strip()
    try:
        sel = scs.parse_frame_ranges(ranges, n)
    except ValueError as exc:
        errs.append(f"Некорректный диапазон кадров: {exc}")
        sel = []
    return {
        "effective": {"width": w, "height": h, "frames": n, "fps": fps, "ranges": ranges, "masked_frames": len(sel)},
        "models": [],
        "worker_fingerprint": "h3_frame_range_mask:v1",
        "outputs_preview": {"mask": {"pending": True}},
        "features": [make_feature("range", f"{len(sel)}/{n} к.", "on")],
        "warnings": [],
        "errors": errs,
    }


def _execute_frame_range_mask(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    eff = dict(ctx.plan_node["compiled"]["effective"])
    out_npz = unique_target_path(ctx.outputs_dir, f"{ctx.node_id}_range_mask_{ctx.plan_node['cache_key'][:8]}", ".npz")
    res = scs.build_frame_range_masks_npz(
        eff["width"], eff["height"], eff["frames"], eff["ranges"], out_npz, fps=eff["fps"],
    )
    return {
        "effective": eff,
        "launch": {"backend": "python_cpu", "worker": "build_frame_range_masks_npz", "argv": []},
        "models": [],
        "telemetry": {},
        "outputs": {"mask": {"path": str(out_npz), "name": out_npz.name, "bytes": out_npz.stat().st_size, "masked_frames": res["masked_frames"]}},
    }


def _compile_token_preview(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    errs: list[str] = []
    masks_npz = str(params.get("masks_npz") or "").strip()
    if not masks_npz:
        errs.append("Укажите путь к архиву масок .npz.")
    vin = inputs.get("video") or {}
    if not isinstance(vin, dict) or (not vin.get("path") and not vin.get("pending")):
        errs.append("Не подключено входное видео (video).")
    crop_size = str(params.get("crop_size") or "512x512").strip()
    planner = str(params.get("crop_planner") or "ema").strip().lower()
    if planner not in ("ema", "lp_tracked", "combined"):
        planner = "ema"
    return {
        "effective": {
            "masks_npz": masks_npz,
            "crop_size": crop_size,
            "crop_planner": planner,
            "grow_px": int(params.get("grow_px") if params.get("grow_px") is not None else 6),
            "feather_px": int(params.get("feather_px") if params.get("feather_px") is not None else 6),
            "grow_shape": str(params.get("grow_shape") or "round"),
            "feather_mode": str(params.get("feather_mode") or "outward"),
            "stitch_grow_px": int(params.get("stitch_grow_px") if params.get("stitch_grow_px") is not None else 0),
            "stitch_feather_px": int(params.get("stitch_feather_px") if params.get("stitch_feather_px") is not None else 5),
            "pad_factor": float(params.get("pad_factor") if params.get("pad_factor") is not None else 2.0),
        },
        "models": [],
        "worker_fingerprint": "h3_mask_token_preview:v1",
        "outputs_preview": {"video": {"pending": True}},
        "features": [make_feature("grid", "Сетка 32×32 DiT", "on")],
        "warnings": [],
        "errors": errs,
    }


def _execute_token_preview(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    eff = dict(ctx.plan_node["compiled"]["effective"])
    in_mp4 = Path(str((inputs.get("video") or {}).get("path") or ""))
    out_mp4 = unique_target_path(ctx.outputs_dir, f"{ctx.node_id}_tok32_{ctx.plan_node['cache_key'][:8]}", ".mp4")
    out_jpg = out_mp4.with_suffix(".jpg")
    py = _resolve_sam3_python()
    script = ROOT / "tools" / "h3_sam3_crop_stitch.py"
    cmd = [
        str(py), "-B", "-u", str(script), "token-preview",
        "--input", str(in_mp4), "--masks", eff["masks_npz"],
        "--crop-size", eff["crop_size"], "--crop-planner", eff["crop_planner"],
        "--pad-factor", str(eff["pad_factor"]),
        "--grow-px", str(eff["grow_px"]), "--feather-px", str(eff["feather_px"]),
        "--grow-shape", eff["grow_shape"], "--feather-mode", eff["feather_mode"],
        "--stitch-grow-px", str(eff["stitch_grow_px"]), "--stitch-feather-px", str(eff["stitch_feather_px"]),
        "--out-mp4", str(out_mp4), "--out-jpg", str(out_jpg), "--bin", str(BIN_DIR),
    ]
    rc, _ = ctx.run_subprocess(cmd, env=ctx.make_env(extra={"TELA_CACHE": r"V:\Tela_Cache"}), cwd=ROOT)
    if rc != 0 or not out_mp4.is_file():
        raise RuntimeError(f"Mask Token Preview завершился с ошибкой (rc={rc})")
    outs: dict[str, Any] = {
        "video": {"path": str(out_mp4), "name": out_mp4.name, "bytes": out_mp4.stat().st_size, "sha256": sha256_file(out_mp4)},
        "mask_preview_mp4": {"path": str(out_mp4), "name": out_mp4.name, "bytes": out_mp4.stat().st_size},
    }
    if out_jpg.is_file():
        outs["mask_preview_jpg"] = {"path": str(out_jpg), "name": out_jpg.name, "bytes": out_jpg.stat().st_size}
    return {"effective": eff, "launch": {"backend": "native_cli", "worker": "token-preview", "argv": cmd}, "models": [], "telemetry": {}, "outputs": outs}


def _compile_subject_uncrop(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    errs: list[str] = []
    masks_npz = str(params.get("masks_npz") or "").strip()
    if not masks_npz:
        errs.append("Укажите путь к архиву масок .npz.")
    for port in ("video", "crop_video"):
        v = inputs.get(port) or {}
        if not isinstance(v, dict) or (not v.get("path") and not v.get("pending")):
            errs.append(f"Не подключён обязательный вход {port}.")
    planner = str(params.get("crop_planner") or "ema").strip().lower()
    if planner not in ("ema", "lp_tracked", "combined"):
        planner = "ema"
    resize_m = str(params.get("resize_method") or "auto").strip().lower()
    if resize_m not in ("auto", "lanczos", "bicubic"):
        resize_m = "auto"
    return {
        "effective": {
            "masks_npz": masks_npz,
            "crop_planner": planner,
            "resize_method": resize_m,
            "pad_factor": float(params.get("pad_factor") if params.get("pad_factor") is not None else 2.0),
            "grow_px": int(params.get("grow_px") if params.get("grow_px") is not None else 6),
            "feather_px": int(params.get("feather_px") if params.get("feather_px") is not None else 6),
            "stitch_grow_px": int(params.get("stitch_grow_px") if params.get("stitch_grow_px") is not None else 0),
            "stitch_feather_px": int(params.get("stitch_feather_px") if params.get("stitch_feather_px") is not None else 5),
            "mask_close_px": int(params.get("mask_close_px") if params.get("mask_close_px") is not None else 0),
            "color_match": bool(params.get("color_match", True)),
        },
        "models": [],
        "worker_fingerprint": "h3_subject_uncrop:v1",
        "outputs_preview": {"video": {"pending": True}},
        "features": [make_feature("uncrop", f"Uncrop ({planner}/{resize_m})", "on")],
        "warnings": [],
        "errors": errs,
    }


def _execute_subject_uncrop(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    import json as _json

    eff = dict(ctx.plan_node["compiled"]["effective"])
    in_mp4 = Path(str((inputs.get("video") or {}).get("path") or ""))
    crop_mp4 = Path(str((inputs.get("crop_video") or {}).get("path") or ""))
    out_mp4 = unique_target_path(ctx.outputs_dir, f"{ctx.node_id}_uncrop_{ctx.plan_node['cache_key'][:8]}", ".mp4")
    py = _resolve_sam3_python()
    script = ROOT / "tools" / "h3_sam3_crop_stitch.py"
    cmd = [
        str(py), "-B", "-u", str(script), "uncrop",
        "--input", str(in_mp4), "--crop-video", str(crop_mp4), "--masks", eff["masks_npz"],
        "--output", str(out_mp4), "--crop-planner", eff["crop_planner"],
        "--resize-method", eff["resize_method"], "--pad-factor", str(eff["pad_factor"]),
        "--grow-px", str(eff["grow_px"]), "--feather-px", str(eff["feather_px"]),
        "--stitch-grow-px", str(eff["stitch_grow_px"]), "--stitch-feather-px", str(eff["stitch_feather_px"]),
        "--mask-close-px", str(eff["mask_close_px"]), "--bin", str(BIN_DIR),
    ]
    if not eff["color_match"]:
        cmd.append("--no-color-match")
    rc, _ = ctx.run_subprocess(cmd, env=ctx.make_env(extra={"TELA_CACHE": r"V:\Tela_Cache"}), cwd=ROOT)
    if rc != 0 or not out_mp4.is_file():
        raise RuntimeError(f"Subject Uncrop завершился с ошибкой (rc={rc})")
    outs: dict[str, Any] = {
        "video": {"path": str(out_mp4), "name": out_mp4.name, "bytes": out_mp4.stat().st_size, "sha256": sha256_file(out_mp4), "stamp_mp4": True},
    }
    rep_file = out_mp4.with_suffix(".report.json")
    if rep_file.is_file():
        try:
            rj = _json.loads(rep_file.read_text(encoding="utf-8"))
            for key in ("mask_preview_mp4", "mask_preview_jpg"):
                pv = Path(str(rj.get(key) or ""))
                if pv.is_file():
                    outs[key] = {"path": str(pv), "name": pv.name, "bytes": pv.stat().st_size}
        except (OSError, ValueError):
            pass
    return {"effective": eff, "launch": {"backend": "native_cli", "worker": "uncrop", "argv": cmd}, "models": [], "telemetry": {}, "outputs": outs}


PACK = PackManifest(
    pack_id="sam3_refine",
    name="SAM3 Плавающая маска (Crop & Stitch)",
    version="1.0.0",
    description="Покадровый трекинг SAM3 + плавающий кроп + Differential Diffusion в Tela 0.5.20 + мягкая вклейка обратно (рефайн лиц, объектов, замена и удаление).",
    health_check=_health_check,
    nodes=(
        NodeSpec(
            type_id="h3.sam3_refine",
            version=1,
            pack_id="sam3_refine",
            title="SAM3 Floating-Mask Refine",
            category="Постобработка",
            description="Отслеживает любой объект по тексту (SAM3), вырезает сглаженный кроп, перерисовывает через Ref2VA + LMS (Spark OFF) и бесшовно вклеивает обратно с сохранением звука.",
            inputs=(
                PortSpec("video", PORT_VIDEO, "Исходное видео", required=True),
                PortSpec("prompt", PORT_PROMPT, "Промт рефайна/замены", required=True),
                PortSpec("references", PORT_IMAGES, "Референсы (опц., :max)"),
            ),
            outputs=(PortSpec("video", PORT_VIDEO, "Готовое видео"),),
            widgets=(
                WidgetSpec(
                    "mode",
                    "select",
                    "Режим",
                    default="refine_face",
                    options=(
                        {"value": "refine_face", "label": "Рефайн лица (σ=0.75, 512×512)"},
                        {"value": "refine_object", "label": "Рефайн объекта (σ=0.60, 768×768)"},
                        {"value": "replace", "label": "Замена объекта (σ=0.95, 640×640)"},
                        {"value": "remove", "label": "Удаление объекта (σ=0.95, 640×640)"},
                    ),
                ),
                WidgetSpec("track_text", "text", "Что отследить (EN)", default="woman face", placeholder="woman face / silver robot / red car"),
                WidgetSpec(
                    "lora_preset",
                    "select",
                    "LoRA-пресет Ref2VA",
                    default="taomate_lms",
                    options=(
                        {"value": "taomate_lms", "label": "TaoMate-H3 + LMS (по умолч., 4–5 ш.)"},
                        {"value": "ref2v_turbo_v4", "label": "Ref2VA Turbo v4 step600 (6+1 ш., shift 12/3)"},
                        {"value": "ref2v_turbo8", "label": "Ref2VA Turbo 8-step v1.0 768p"},
                        {"value": "ref2v_pdd8", "label": "Ref2VA PDD-Acc 8-step"},
                        {"value": "base", "label": "Без LoRA (чистая база, 20 ш.)"},
                        {"value": "base_25", "label": "Без LoRA (чистая база, 25 ш.)"},
                        {"value": "akatz_v15", "label": "Akatz Swap v1.5 + Turbo8 (8 ш.)"},
                        {"value": "kobe_v1", "label": "Kobe202455 v1 (25 ш., мягкий свет)"},
                        {"value": "alisson_v11", "label": "Alissonerdx v1.1 FRO + Turbo8 (8 ш.)"},
                        {"value": "alisson_prep_map", "label": "Alissonerdx PrepMap v1.0 FRO + Turbo8 (8 ш.)"},
                    ),
                    help="По умолчанию taomate_lms. При проблемах/стирании: base_25 или ref2v_turbo_v4 -> ref2v_turbo8 и проверьте маску (👁 Превью маски).",
                ),
                WidgetSpec(
                    "lora_strength",
                    "slider",
                    "Вес LoRA (-1 = авто)",
                    default=-1.0,
                    min=-1.0,
                    max=2.0,
                    step=0.05,
                    help="-1 = веса пресета (напр. 1.0/0.85 для taomate_lms, 0.85 для turbo8), 0 = без LoRA, >0 = свой вес (для taomate_lms — общий множитель).",
                ),
                WidgetSpec("masks_npz", "text", "Готовые маски .npz (опц.)", default="", section="advanced"),
                WidgetSpec(
                    "lora_file",
                    "model_select",
                    "Своя LoRA (опц., перекрывает пресет)",
                    default="auto",
                    model_kind="lora",
                    section="advanced",
                    help="auto = LoRA-пресет выше; none = без LoRA; выбранный файл перекрывает LoRA пресета (shift/knots берутся из пресета).",
                ),
                WidgetSpec(
                    "lora_mode",
                    "select",
                    "Режим своей LoRA",
                    default="branch",
                    options=(
                        {"value": "branch", "label": "Branch (:branch)"},
                        {"value": "fold", "label": "Fold (:fold)"},
                    ),
                    section="advanced",
                ),
                WidgetSpec(
                    "audio_mode",
                    "select",
                    "Звук внутри DiT (SAM3)",
                    default="auto",
                    options=(
                        {"value": "auto", "label": "Авто (срез звука из исходника, fallback тишина)"},
                        {"value": "input", "label": "Из входного видео (синхрон губ)"},
                        {"value": "silence", "label": "Тишина (старое поведение)"},
                    ),
                    section="advanced",
                    help="Подаёт реальную аудиодорожку (и разворачивает при reverse_shot), чтобы сохранять форму ртов и липсинк при замене/рефайне лиц.",
                ),
                WidgetSpec("crop_size", "size_picker", "Размер кропа W×H (опц.)", default="", placeholder="512x512", section="advanced",
                           help="Для крупных объектов ставьте >= исходного бокса, чтобы не потерять мелкие детали."),
                WidgetSpec("knots", "text", "Сетка σ / knots (опц.)", default="", placeholder="0.75,0.50,0.25,0.0", section="advanced"),
                WidgetSpec("pad_factor", "slider", "Запас вокруг маски (0 = пресет)", default=0.0, min=0.0, max=4.0, step=0.1, section="advanced"),
                WidgetSpec("grow_px", "int", "Расширение маски px (-1 = пресет 6/18)", default=-1, min=-1, max=80, step=2, section="advanced"),
                WidgetSpec("feather_px", "int", "Размытие в tela.exe px (-1 = пресет 6/10)", default=-1, min=-1, max=80, step=2, section="advanced"),
                WidgetSpec("grow_shape", "select", "Форма дилатации маски", default="round", options=("round", "square"), section="advanced"),
                WidgetSpec("feather_mode", "select", "Режим размытия маски", default="outward", options=("outward", "symmetric"), section="advanced"),
                WidgetSpec("stitch_grow_px", "int", "Расширение при вклейке px (-1 = пресет 0/4)", default=-1, min=-1, max=120, step=2, section="advanced"),
                WidgetSpec("stitch_feather_px", "int", "Размытие при вклейке px (-1 = пресет 5/10)", default=-1, min=-1, max=120, step=2, section="advanced"),
                WidgetSpec("mask_close_px", "int", "Закрытие дырок в маске px (-1 = пресет 0/2)", default=-1, min=-1, max=24, step=1, section="advanced"),
                WidgetSpec("mask_smooth_frames", "int", "Временное сглаживание маски (кадры)", default=3, min=1, max=9, step=2, section="advanced"),
                WidgetSpec("mask_cleanup_method", "select", "Метод очистки маски", default="shrink_grow", options=("shrink_grow", "components"), section="advanced"),
                WidgetSpec("mask_cleanup_min_area", "int", "Мин. площадь пятна (components, px)", default=500, min=0, max=50000, step=50, section="advanced"),
                WidgetSpec("mask_cleanup_shrink", "int", "Очистка пылинок (shrink px, 0 = выкл.)", default=0, min=0, max=16, step=1, section="advanced"),
                WidgetSpec("mask_cleanup_min_frames", "int", "Мин. длительность объекта (очистка, к.)", default=1, min=1, max=24, step=1, section="advanced"),
                WidgetSpec("mask_cleanup_edge_grow", "int", "Доп. рост края после очистки px", default=0, min=0, max=12, step=1, section="advanced"),
                WidgetSpec("crop_planner", "select", "Планировщик кропа", default="ema", options=("ema", "lp_tracked", "combined"), section="advanced"),
                WidgetSpec("crop_upscale_mp", "slider", "Апскейл кропа до MP (0 = выкл.)", default=0.0, min=0.0, max=4.0, step=0.1, section="advanced"),
                WidgetSpec("crop_resize_method", "select", "Фильтр ресайза кропа", default="auto", options=("auto", "lanczos", "bicubic"), section="advanced"),
                WidgetSpec("causal_overlap_frames", "int", "Перекрытие смежных окон (кадры, 9 = 3 слота)", default=9, min=0, max=9, step=1, section="advanced"),
                WidgetSpec("lp_movement_cost", "slider", "LP штраф за движение", default=1.0, min=0.1, max=10.0, step=0.1, section="advanced"),
                WidgetSpec("lp_min_padding", "slider", "LP мин. запас padding", default=0.7, min=0.0, max=1.0, step=0.05, section="advanced"),
                WidgetSpec("lp_end_tightening", "slider", "LP сжатие на концах", default=0.0, min=0.0, max=1.0, step=0.05, section="advanced"),
                WidgetSpec("reverse_shot", "bool", "Обратный ход (Reverse Shot)", default=False, section="advanced"),
                WidgetSpec("reverse_shot_auto", "bool", "Авто-Reverse при перекрытии входа", default=False, section="advanced"),
                WidgetSpec(
                    "replace_mode",
                    "select",
                    "Режим замены (гид <Video 1>)",
                    default="standard",
                    options=(
                        {"value": "standard", "label": "Стандартный (без манекена)"},
                        {"value": "grey_mannequin", "label": "OpenJutsu Grey Mannequin (персонажи)"},
                        {"value": "flat_grey", "label": "Flat Grey Silhouette (авто/хром без засветки)"},
                    ),
                    section="advanced",
                ),
                WidgetSpec("full_frame", "bool", "Единый полнокадровый проход (15s без нарезки)", default=False, section="advanced"),
                WidgetSpec("work_size", "text", "Рабочий размер Full-Frame (напр. 1344x576)", default="", section="advanced"),
                WidgetSpec(
                    "upscale_composite",
                    "select",
                    "Апскейл + композит на нативный фон",
                    default="off",
                    options=(
                        {"value": "off", "label": "Выкл. (RAW выход)"},
                        {"value": "lanczos", "label": "Lanczos ×2 + композит"},
                        {"value": "relayvsr_x2", "label": "RelayVSR ×2 + композит (рекомендуем)"},
                        {"value": "seedvr2_3b", "label": "SeedVR2 3B ×2 + композит"},
                        {"value": "seedvr2_7b_sharp", "label": "SeedVR2 7B Sharp ×2 + композит"},
                    ),
                    section="advanced",
                ),
                WidgetSpec("detail_contrast", "slider", "ImageDetailContrast (-0.2 = VHS)", default=0.0, min=-0.5, max=0.5, step=0.05, section="advanced"),
                WidgetSpec("detail_contrast_sigma", "slider", "Сигма DetailContrast", default=6.0, min=1.0, max=16.0, step=0.5, section="advanced"),
                WidgetSpec("cfg", "slider", "CFG (1.0 = без негатива)", default=1.0, min=1.0, max=6.0, step=0.1, section="advanced"),
                WidgetSpec("prompt_neg", "text", "Негативный промпт (для CFG > 1.0)", default="", section="advanced"),
                WidgetSpec("color_smooth_alpha", "slider", "EMA сглаживания цвета (1 = без)", default=0.25, min=0.05, max=1.0, step=0.05, section="advanced"),
                WidgetSpec("fade_frames", "int", "Плавный вход/выход (кадры)", default=0, min=0, max=24, step=1, section="advanced"),
                WidgetSpec("diff_diffusion", "select", "Diff Diffusion (в tela.exe)", default="on", options=("on", "auto", "off"), section="advanced"),
                WidgetSpec("diff_diffusion_softness", "slider", "Мягкость DD (-1 = пресет 0.2)", default=-1.0, min=-1.0, max=1.0, step=0.05, section="advanced"),
                WidgetSpec("mask_token_align", "select", "Выравнивание 2×2 DiT токенов (PR #15375)", default="on", options=("on", "off"), section="advanced"),
                WidgetSpec("min_segment_frames", "int", "Мин. длина сегмента (к.)", default=3, min=1, max=30, step=1, section="advanced"),
                WidgetSpec("score_threshold", "slider", "Порог SAM3", default=0.30, min=0.05, max=0.9, step=0.05, section="advanced"),
                WidgetSpec("spark", "select", "Spark", default="off", options=("off", "on"), section="advanced"),
                WidgetSpec(
                    "vae_decode",
                    "select",
                    "Декодер Video VAE",
                    default="auto",
                    options=(
                        {"value": "auto", "label": "Авто (H3-VAE-MT FP16 по умолч.)"},
                        {"value": "fp16", "label": "FP16 (H3-VAE-MT / Stock FP16)"},
                        {"value": "int8", "label": "INT8 ConvRot (быстрее)"},
                    ),
                    section="advanced",
                ),
                WidgetSpec("seed", "seed", "Seed", default="202620", section="advanced"),
            ),
            resource="gpu",
            is_output=True,
            color="#be123c",
            compile=_compile_sam3,
            execute=_execute_sam3,
        ),
        NodeSpec(
            type_id="h3.frame_range_mask",
            version=1,
            pack_id="sam3_refine",
            title="Frame Range Mask (.npz)",
            category="Маски",
            description="Создаёт бинарный архив масок .npz по диапазонам кадров (синтаксис Python slice: 0:24, 40, 100:end, 0::2).",
            inputs=(),
            outputs=(PortSpec("mask", PORT_ANY, "Архив масок (.npz)"),),
            widgets=(
                WidgetSpec("width", "int", "Ширина px", default=1344, min=2, max=8192, step=2),
                WidgetSpec("height", "int", "Высота px", default=576, min=2, max=8192, step=2),
                WidgetSpec("frames", "int", "Всего кадров", default=124, min=1, max=16384, step=1),
                WidgetSpec("fps", "float", "FPS", default=24.0, min=1.0, max=120.0, step=1.0),
                WidgetSpec("ranges", "text", "Диапазоны (slice)", default="0:24", placeholder="0:24, 40, 100:end"),
            ),
            resource="cpu",
            color="#0f766e",
            compile=_compile_frame_range_mask,
            execute=_execute_frame_range_mask,
        ),
        NodeSpec(
            type_id="h3.mask_token_preview",
            version=1,
            pack_id="sam3_refine",
            title="Latent Mask Token Preview (32×32)",
            category="Маски",
            description="Визуализирует реальную сетку 32×32 DiT-токенов MiniMax-H3 поверх исходного видео из любого .npz (MP4 + JPG).",
            inputs=(PortSpec("video", PORT_VIDEO, "Исходное видео", required=True),),
            outputs=(PortSpec("video", PORT_VIDEO, "Видео с сеткой 32×32"),),
            widgets=(
                WidgetSpec("masks_npz", "text", "Архив масок .npz", default=""),
                WidgetSpec("crop_size", "size_picker", "Размер кропа W×H", default="512x512"),
                WidgetSpec("crop_planner", "select", "Планировщик", default="ema", options=("ema", "lp_tracked", "combined")),
                WidgetSpec("grow_px", "int", "Grow px", default=6, min=0, max=80, step=2),
                WidgetSpec("feather_px", "int", "Feather px", default=6, min=0, max=80, step=2),
                WidgetSpec("stitch_grow_px", "int", "Stitch Grow px", default=0, min=0, max=120, step=2),
                WidgetSpec("stitch_feather_px", "int", "Stitch Feather px", default=5, min=0, max=120, step=2),
                WidgetSpec("pad_factor", "slider", "Запас padding", default=2.0, min=0.5, max=4.0, step=0.1),
            ),
            resource="cpu",
            color="#7e22ce",
            compile=_compile_token_preview,
            execute=_execute_token_preview,
        ),
        NodeSpec(
            type_id="h3.subject_uncrop",
            version=1,
            pack_id="sam3_refine",
            title="Subject Uncrop (Stitch Back)",
            category="Маски",
            description="Вклеивает любой обработанный кроп обратно в исходное видео по архиву масок .npz с сохранением видео рабочей маски.",
            inputs=(
                PortSpec("video", PORT_VIDEO, "Исходное видео", required=True),
                PortSpec("crop_video", PORT_VIDEO, "Обработанный кроп", required=True),
            ),
            outputs=(PortSpec("video", PORT_VIDEO, "Склеенное видео"),),
            widgets=(
                WidgetSpec("masks_npz", "text", "Архив масок .npz", default=""),
                WidgetSpec("crop_planner", "select", "Планировщик", default="ema", options=("ema", "lp_tracked", "combined")),
                WidgetSpec("resize_method", "select", "Фильтр ресайза", default="auto", options=("auto", "lanczos", "bicubic")),
                WidgetSpec("pad_factor", "slider", "Запас padding", default=2.0, min=0.5, max=4.0, step=0.1),
                WidgetSpec("grow_px", "int", "Grow px", default=6, min=0, max=80, step=2),
                WidgetSpec("feather_px", "int", "Feather px", default=6, min=0, max=80, step=2),
                WidgetSpec("stitch_grow_px", "int", "Stitch Grow px", default=0, min=0, max=120, step=2),
                WidgetSpec("stitch_feather_px", "int", "Stitch Feather px", default=5, min=0, max=120, step=2),
                WidgetSpec("mask_close_px", "int", "Закрытие дырок px", default=0, min=0, max=24, step=1),
                WidgetSpec("color_match", "bool", "EMA сглаживание цвета", default=True),
            ),
            resource="cpu",
            color="#0284c7",
            compile=_compile_subject_uncrop,
            execute=_execute_subject_uncrop,
        ),
    ),
)
