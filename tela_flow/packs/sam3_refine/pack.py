"""SAM3 Floating-Mask Crop-and-Stitch pack (`h3.sam3_refine`)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from tela_flow.catalog import resolve_catalog_model
from tela_flow.contracts import (
    NodeSpec,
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
    stitch_feather_px = int(params.get("stitch_feather_px") if params.get("stitch_feather_px") is not None else -1)
    mask_close_px = max(0, int(params.get("mask_close_px") if params.get("mask_close_px") is not None else 5))
    mask_smooth_frames = max(1, int(params.get("mask_smooth_frames") if params.get("mask_smooth_frames") is not None else 3))
    color_smooth_alpha = float(params.get("color_smooth_alpha") if params.get("color_smooth_alpha") is not None else 0.25)
    color_smooth_alpha = max(0.01, min(1.0, color_smooth_alpha))
    fade_frames = max(0, int(params.get("fade_frames") if params.get("fade_frames") is not None else 0))
    diff_diffusion = str(params.get("diff_diffusion") or "auto").strip().lower()
    if diff_diffusion not in ("auto", "off"):
        diff_diffusion = "auto"
    denoise = float(params.get("denoise") or 0.0)
    if denoise <= 0:
        denoise = float(preset["denoise"])
    min_seg = max(1, int(params.get("min_segment_frames") if params.get("min_segment_frames") is not None else 3))
    score_thr = float(params.get("score_threshold") or 0.30)
    spark = str(params.get("spark") or "off").strip().lower()
    if spark not in ("off", "on"):
        spark = "off"

    if mode == "refine_object" and cw < 768 and ch < 768:
        warns.append("Для крупных объектов ставьте crop_size >= исходному боксу (напр. 1024×1024), иначе детали замылятся при даунскейле.")

    if mode == "replace" and diff_diffusion == "auto" and feather_px > 0:
        warns.append("В режиме replace размытая маска + diff_diffusion=auto может выбелить цвет исходного объекта. Для жёсткой замены ставьте diff_diffusion=off, feather_px=0 и stitch_feather_px=5..6.")
    eff_sg_warn = stitch_grow_px if stitch_grow_px >= 0 else grow_px
    eff_sf_warn = stitch_feather_px if stitch_feather_px >= 0 else feather_px
    if mode == "replace" and diff_diffusion == "off" and grow_px >= 20 and (eff_sg_warn >= 10 or eff_sf_warn >= 12):
        warns.append(
            f"Широкая маска (grow_px={grow_px}, stitch_grow={eff_sg_warn}, stitch_feather={eff_sf_warn}) при diff_diffusion=off "
            "может дать тёплый жёлтый ореол над краями объекта (как на base_25 f210/f214 и pdd8 f109). "
            "Если маска уже закрывает объект и тень, снизьте grow_px до 6..8, stitch_grow_px до 0..2 и stitch_feather_px до 5..6."
        )

    vin = inputs.get("video") or {}
    if not isinstance(vin, dict) or (not vin.get("path") and not vin.get("pending")):
        errs.append("Не подключено входное видео (video).")

    refs = inputs.get("references") or []
    features = [
        make_feature("mode", f"SAM3: {mode}", "on"),
        make_feature("lora", lora_chip_label, lora_chip_state),
        make_feature("crop", f"{cw}×{ch} (pad {pad_factor:g})", "on"),
        make_feature("spark", f"Spark: {spark.upper()}", "on" if spark == "on" else "off"),
        make_feature("min_seg", f"Мин. сегмент: {min_seg} к.", "on"),
        make_feature("refs", f"Рефов: {len(refs)} (:max)" if refs else "Без фото-рефов", "on" if refs else "off"),
    ]
    effective = {
        "mode": mode,
        "track_text": track_text,
        "masks_npz": masks_path,
        "crop_size": f"{cw}x{ch}",
        "pad_factor": pad_factor,
        "knots": ",".join(f"{k:g}" for k in knots),
        "grow_px": grow_px,
        "feather_px": feather_px,
        "stitch_grow_px": stitch_grow_px,
        "stitch_feather_px": stitch_feather_px,
        "mask_close_px": mask_close_px,
        "mask_smooth_frames": mask_smooth_frames,
        "color_smooth_alpha": color_smooth_alpha,
        "fade_frames": fade_frames,
        "diff_diffusion": diff_diffusion,
        "lora_preset": lora_preset,
        "lora_strength": lora_strength,
        "lora_file": lora_file_resolved or (lora_file if lora_file.lower() in ("auto", "none") else ""),
        "lora_mode": lora_mode,
        "lora_cli_specs": lora_cli_specs,
        "denoise": denoise,
        "min_segment_frames": min_seg,
        "score_threshold": score_thr,
        "spark": spark,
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
        "--stitch-grow-px", str(eff["stitch_grow_px"]),
        "--stitch-feather-px", str(eff["stitch_feather_px"]),
        "--mask-close-px", str(eff["mask_close_px"]),
        "--mask-smooth-frames", str(eff["mask_smooth_frames"]),
        "--color-smooth-alpha", str(eff["color_smooth_alpha"]),
        "--fade-frames", str(eff["fade_frames"]),
        "--diff-diffusion", str(eff["diff_diffusion"]),
        "--lora-preset", str(eff["lora_preset"]),
        "--lora-strength", f"{float(eff.get('lora_strength', -1.0)):g}",
        "--lora-mode", str(eff.get("lora_mode") or "branch"),
        "--denoise", str(eff["denoise"]),
        "--min-segment-frames", str(eff["min_segment_frames"]),
        "--score-threshold", str(eff["score_threshold"]),
        "--seed", str(eff["seed"]),
        "--device", str(getattr(ctx, "gpu_device", 0)),
        "--spark", eff["spark"],
        "--models", str(resolve_base_models_root()),
        "--bin", str(BIN_DIR),
    ]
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
                WidgetSpec("crop_size", "size_picker", "Размер кропа W×H (опц.)", default="", placeholder="512x512", section="advanced",
                           help="Для крупных объектов ставьте >= исходного бокса, чтобы не потерять мелкие детали."),
                WidgetSpec("knots", "text", "Сетка σ / knots (опц.)", default="", placeholder="0.75,0.50,0.25,0.0", section="advanced"),
                WidgetSpec("pad_factor", "slider", "Запас вокруг маски (0 = пресет)", default=0.0, min=0.0, max=4.0, step=0.1, section="advanced"),
                WidgetSpec("grow_px", "int", "Расширение маски px (-1 = пресет)", default=-1, min=-1, max=80, step=2, section="advanced"),
                WidgetSpec("feather_px", "int", "Размытие в tela.exe px (0 = жёсткая)", default=-1, min=-1, max=80, step=2, section="advanced"),
                WidgetSpec("stitch_grow_px", "int", "Расширение при вклейке px (-1 = как grow)", default=-1, min=-1, max=120, step=2, section="advanced"),
                WidgetSpec("stitch_feather_px", "int", "Размытие при вклейке px (-1 = как feather)", default=-1, min=-1, max=120, step=2, section="advanced"),
                WidgetSpec("mask_close_px", "int", "Закрытие дырок в маске px", default=5, min=0, max=24, step=1, section="advanced"),
                WidgetSpec("mask_smooth_frames", "int", "Временное сглаживание маски (кадры)", default=3, min=1, max=9, step=2, section="advanced"),
                WidgetSpec("color_smooth_alpha", "slider", "EMA сглаживания цвета (1 = без)", default=0.25, min=0.05, max=1.0, step=0.05, section="advanced"),
                WidgetSpec("fade_frames", "int", "Плавный вход/выход (кадры)", default=0, min=0, max=24, step=1, section="advanced"),
                WidgetSpec("diff_diffusion", "select", "Diff Diffusion (в tela.exe)", default="auto", options=("auto", "off"), section="advanced"),
                WidgetSpec("min_segment_frames", "int", "Мин. длина сегмента (к.)", default=3, min=1, max=30, step=1, section="advanced"),
                WidgetSpec("score_threshold", "slider", "Порог SAM3", default=0.30, min=0.05, max=0.9, step=0.05, section="advanced"),
                WidgetSpec("spark", "select", "Spark", default="off", options=("off", "on"), section="advanced"),
                WidgetSpec("seed", "seed", "Seed", default="202620", section="advanced"),
            ),
            resource="gpu",
            is_output=True,
            color="#be123c",
            compile=_compile_sam3,
            execute=_execute_sam3,
        ),
    ),
)
