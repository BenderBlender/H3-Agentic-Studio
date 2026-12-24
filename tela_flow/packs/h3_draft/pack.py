"""Open H3 Draft stage pack (`h3.draft`)."""

from __future__ import annotations

import os
from pathlib import Path
import re
import secrets
from typing import Any

from tela_flow.contracts import (
    NodeSpec,
    PORT_DRAFT_BUNDLE,
    PORT_IMAGES,
    PORT_PROMPT,
    PORT_VIDEO,
    PackManifest,
    PortSpec,
    WidgetSpec,
    normalize_seed_str,
)
from tela_flow.formats import ASPECT_CHOICES, DRAFT_MP_OPTIONS, resolve_draft_sizes
from tela_flow.pack_helpers import (
    BIN_DIR,
    ROOT,
    ensure_tools_on_path,
    parse_tela_log_metrics,
    parse_tela_telemetry,
    read_bundle_info,
    resolve_base_models_root,
    resolve_regenerate_python,
    resolve_v_models_root,
    sha256_file,
    unique_target_path,
)
from tela_flow.status import make_feature


ensure_tools_on_path()
import h3_lms_restore as lms_r  # noqa: E402
import h3_regenerate_workflow as wf  # noqa: E402


_DRAFT_STEP_RE = re.compile(r"\[open-h3\]\s+Draft step\s+(\d+)/(\d+)")
_STAGE2_2K_NODE_TYPES = frozenset({"h3.tessera_refine", "h3.regenerate_ic", "h3.regenerate_classic"})


def _health_check() -> dict[str, Any]:
    missing: list[str] = []
    base_models = resolve_base_models_root()
    v_models = resolve_v_models_root()
    py = resolve_regenerate_python()
    if not py.is_file():
        missing.append(str(py))
    for bin_name in ("h3.dll", "h3_draft_cfg.dll", "ffmpeg.exe", "ffprobe.exe"):
        if not (BIN_DIR / bin_name).is_file():
            missing.append(str(BIN_DIR / bin_name))
    for key in ("checkpoint", "text", "vae", "video_decoder", "audio_vae"):
        p = base_models / wf.MODEL_FILES[key]
        if not p.is_file():
            missing.append(str(p))
    t8 = base_models / wf.TURBO_8STEP_LORA
    if not t8.is_file():
        missing.append(str(t8))
    return {
        "ok": not missing,
        "missing": missing,
        "notes": [f"models={base_models}", f"v_models={v_models}"],
    }


def _compile_draft(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    raw_params = ctx.get("raw_params") if isinstance(ctx.get("raw_params"), dict) else params
    profile = str(params.get("profile") or wf.DEFAULT_DRAFT_PROFILE)
    aspect = str(params.get("aspect") or "21:9")
    size_mode = str(params.get("size_mode") or "legacy").strip().lower()
    frames = int(params.get("frames") or 240)
    seed_str = normalize_seed_str(params.get("seed"), "24107")

    raw_strength = params.get("lora_strength")
    is_auto_strength = raw_strength is None or raw_strength == "" or float(raw_strength) < 0
    strength = wf.STUDIO_DRAFT_STRENGTH.get(profile, 1.0) if is_auto_strength else float(raw_strength)
    raw_mr = params.get("motion_repair")
    is_auto_mr = raw_mr is None or raw_mr == "" or float(raw_mr) < 0
    mr_strength = wf.resolve_motion_repair_strength(profile, None if is_auto_mr else float(raw_mr))

    raw_steps = params.get("steps")
    steps_override = 0 if (raw_steps is None or raw_steps == "") else int(raw_steps)

    if "sigma_refiner" in raw_params and raw_params["sigma_refiner"] is not None:
        sigma_refiner = bool(params.get("sigma_refiner"))
    else:
        sigma_refiner = wf.DEFAULT_DRAFT_SIGMA_REFINER and profile != "pdd_8step"
    distance_attn = bool(params.get("distance_attention", wf.DEFAULT_DRAFT_DISTANCE_ATTENTION))
    lms_errs: list[str] = []
    try:
        lms_mode = wf.normalize_draft_lms_mode(params.get("lms_enhance"), default=wf.DEFAULT_DRAFT_LMS_ENHANCE)
    except ValueError as exc:
        lms_errs.append(str(exc))
        lms_mode = wf.DEFAULT_DRAFT_LMS_ENHANCE
    try:
        lms_preset = wf.normalize_draft_lms_preset(params.get("lms_preset"), default=wf.DEFAULT_DRAFT_LMS_PRESET)
    except ValueError as exc:
        lms_errs.append(str(exc))
        lms_preset = wf.DEFAULT_DRAFT_LMS_PRESET
    try:
        lms_prompt_preset = wf.normalize_draft_lms_prompt_preset(
            params.get("lms_prompt_preset"), default=wf.DEFAULT_DRAFT_LMS_PROMPT_PRESET,
        )
    except ValueError as exc:
        lms_errs.append(str(exc))
        lms_prompt_preset = wf.DEFAULT_DRAFT_LMS_PROMPT_PRESET
    lms_custom_prompt = str(params.get("lms_custom_prompt") or "").strip()
    if lms_prompt_preset == "custom" and lms_mode != "off" and not lms_custom_prompt:
        lms_errs.append("Для lms_prompt_preset='custom' заполните поле «Свой промпт LMS».")
    try:
        lms_audio_mode = wf.normalize_draft_lms_audio_mode(
            params.get("lms_audio_mode"), default=wf.DEFAULT_DRAFT_LMS_AUDIO_MODE,
        )
    except ValueError as exc:
        lms_errs.append(str(exc))
        lms_audio_mode = wf.DEFAULT_DRAFT_LMS_AUDIO_MODE
    downstream_types = set(ctx.get("downstream_types") or ())
    has_stage2_downstream = bool(downstream_types & _STAGE2_2K_NODE_TYPES)
    base_models = resolve_base_models_root()
    v_models = resolve_v_models_root()
    lms_assets = wf.find_lms_enhance_assets([base_models, v_models], preset=lms_preset)
    eff_lms = wf.resolve_draft_lms_enhance(
        lms_mode,
        draft_only=not has_stage2_downstream,
        has_assets=(lms_assets is not None),
    )
    prompt_by_window = bool(params.get("prompt_by_window", False))
    win_frames = int(params.get("window_frames") or 0)
    raw_overlap = params.get("window_overlap")
    win_overlap = 22 if (raw_overlap is None or raw_overlap == "") else int(raw_overlap)

    draft_size, output_size, errs = resolve_draft_sizes(params, raw_params)
    errs.extend(lms_errs)

    if profile not in wf.DRAFT_PROFILES:
        errs.append(f"Неизвестный профиль черновика: {profile}")
    if not 5 <= frames <= wf.MAX_FRAMES:
        errs.append(f"Число кадров должно быть от 5 до {wf.MAX_FRAMES}")
    if (prompt_by_window or win_frames > 0) and profile == wf.DYNAMIC_PROFILE:
        errs.append("Dynamic CFG (#10) не поддерживает оконный режим; выберите #09 turbo_8step.")
    if prompt_by_window and win_frames > 0:
        errs.append("Режим Prompt Relay по окнам (||) нельзя совмещать с явным window_frames — установите 0 (авто).")
    if win_frames and not 39 <= win_frames <= wf.MAX_FRAMES:
        errs.append(f"Размер окна (window_frames) должен быть 0 или от 39 до {wf.MAX_FRAMES} (указано {win_frames}).")
    if win_overlap < 0:
        errs.append("Перекрытие окон (window_overlap) не может быть отрицательным.")
    if win_frames > 0 and win_overlap >= win_frames:
        errs.append("Перекрытие окон должно быть меньше размера окна (window_frames).")
    if prompt_by_window:
        p_in = inputs.get("prompt") or {}
        if isinstance(p_in, dict) and p_in.get("text"):
            try:
                wf.relay_windows(str(p_in["text"]), frames)
            except ValueError as exc:
                errs.append(f"Prompt Relay: {exc}")
    if profile == "pdd_8step" and sigma_refiner:
        errs.append("PDD-Acc 8step использует фиксированную 8-шаговую кривую; выключите Draft Sigma Refiner.")
    if steps_override > 0:
        if profile not in wf.TURBO_8_PROFILES:
            errs.append("Явное число шагов (--draft-steps) поддерживается только для Turbo 8step (#10 / #09).")
        elif steps_override <= int(sigma_refiner):
            errs.append("Число шагов черновика при включённом Sigma Refiner должно быть больше 1.")
    if distance_attn and profile not in wf.STUDIO_DRAFT_STRENGTH:
        errs.append("Distance Attention доступен только для Turbo-профилей (#10, #09, turbo_v4).")

    windowed = bool(prompt_by_window or win_frames > 0)
    lib_name = wf.draft_library(profile, distance_attn, windowed)
    dll_path = BIN_DIR / lib_name
    if not dll_path.is_file():
        errs.append(f"Не найден DLL-воркер черновика: {dll_path}")

    refs = inputs.get("references") or []
    ref_hashes = [r.get("sha256", "") for r in refs if isinstance(r, dict)]
    ref_prompt_only = [bool(r.get("prompt_only", False)) for r in refs if isinstance(r, dict)]
    has_prompt_only = any(ref_prompt_only)
    if has_prompt_only:
        errs.append("H3 Draft (Stage 1) не поддерживает :prompt на картинках-референсах — снимите :prompt или используйте блок Tela 0.5.20 Native.")
    raw_node_ref_size = str(params.get("ref_image_size") or wf.DEFAULT_REF_IMAGE_SIZE)
    try:
        node_ref_size = wf.normalize_ref_size(raw_node_ref_size, default=wf.DEFAULT_REF_IMAGE_SIZE)
    except ValueError as exc:
        errs.append(str(exc))
        node_ref_size = wf.DEFAULT_REF_IMAGE_SIZE
    ref_sizes: list[str] = []
    custom_ref_size_count = 0
    for r in refs:
        if not isinstance(r, dict):
            continue
        item_size = str(r.get("ref_size") or "").strip()
        if item_size not in ("", "auto"):
            custom_ref_size_count += 1
            try:
                eff_rs = wf.normalize_ref_size(item_size, default=node_ref_size)
            except ValueError as exc:
                errs.append(str(exc))
                eff_rs = node_ref_size
        else:
            eff_rs = node_ref_size
        ref_sizes.append(eff_rs)
    legacy_compat = (
        size_mode in ("legacy", "legacy_aspect", "aspect_default", "")
        and aspect in wf.SIZES
        and draft_size == wf.SIZES[aspect][0]
        and output_size == wf.SIZES[aspect][1]
    )

    profile_label = "#10 DynCFG" if profile == wf.DYNAMIC_PROFILE else profile
    steps_label = f"Шаги: {steps_override}" if steps_override > 0 else "Шаги: авто"
    lora_chip_state = "auto" if is_auto_strength else ("off" if strength == 0.0 else "on")
    lora_chip_label = (
        f"LoRA: авто ({strength:g})"
        if is_auto_strength
        else ("LoRA: 0.0 (выкл.)" if strength == 0.0 else f"LoRA: {strength:g}")
    )
    warns: list[str] = []
    if mr_strength > 0.0:
        warns.append(
            f"Motion_Repair={mr_strength:g}:branch — повышает резкость (+47% lap_var), "
            "но слегка меняет траекторию камеры относительно загруженного видео-референса. "
            "Убедитесь, что пользователь согласен с этим компромиссом."
        )
    lms_extra_models: list[str] = []
    if lms_mode == "on" and lms_assets is None:
        for rel in (wf.MODEL_FILES["curve_base"], wf.TAOMATE_RESTORE_LORA, wf.LMS_RESTORE_LORA):
            if not any((r / rel).is_file() for r in (base_models, v_models)):
                errs.append(f"Не найден файл весов для LMS Enhance 1×: {base_models / rel}")
    if eff_lms:
        warns.append(lms_r.DRAFT_LMS_WARNING_RU)
        if lms_assets is not None:
            lms_extra_models = [str(p) for p in lms_assets.values()]
    lms_chip_label = (
        f"LMS 1×: ВКЛ ({lms_preset})"
        if eff_lms
        else ("LMS 1×: Выкл (нет весов)" if lms_mode == "auto" else "LMS 1×: Выкл")
    )
    lms_chip_state = "on" if eff_lms else "off"
    features = [
        make_feature("profile", profile_label, "on"),
        make_feature(
            "lms_enhance",
            lms_chip_label,
            lms_chip_state,
            reason=lms_r.DRAFT_LMS_WARNING_RU if eff_lms else (
                "Не найдены веса LMS Enhance 1× (Ref2VA/TaoMate/LMS)" if lms_mode == "auto" else "Отключено вручную"
            ),
        ),
        make_feature(
            "motion_repair",
            f"Motion_Repair: {mr_strength:g} (⚠ траектория)" if mr_strength > 0.0 else "Motion_Repair: OFF",
            "on" if mr_strength > 0.0 else "off",
            reason=wf.MOTION_REPAIR_WARNING if mr_strength > 0.0 else "Опциональная LoRA ремонта движения (0.5 по умолч. для turbo_v4_mr05)",
        ),
        make_feature("steps", steps_label, "on" if steps_override > 0 else "auto"),
        make_feature(
            "spark",
            "Spark: OFF (Draft)",
            "off",
            reason="По спецификации Open H3 черновик рендерится с выключенным Spark",
        ),
        make_feature(
            "vae_enc",
            f"FP16 Ref VAE ({len(refs)})" if refs else "FP16 Ref VAE (нет рефов)",
            "on" if refs else "off",
            reason="Референсные картинки кодируются в FP16" if refs else "Входных картинок нет — VAE-энкодер референсов не нужен",
        ),
        make_feature(
            "ref_size",
            f"Рефы: {node_ref_size}" + (f" (+{custom_ref_size_count} инд.)" if custom_ref_size_count else ""),
            "on" if refs else "off",
            reason="Режим разрешения референсов в Regenerate (для 0.5.18 пересчитывается в точные MP)",
        ),
        make_feature(
            "sigma_refiner",
            "Sigma Refiner: ON" if sigma_refiner else "Sigma Refiner: OFF",
            "incompatible" if (profile == "pdd_8step" and sigma_refiner) else ("on" if sigma_refiner else "off"),
        ),
        make_feature(
            "distance_attention",
            "Distance Attn ( шаги 1–2 )" if distance_attn else "Distance Attn: OFF",
            "incompatible"
            if (distance_attn and profile not in wf.STUDIO_DRAFT_STRENGTH)
            else ("on" if distance_attn else "off"),
        ),
        make_feature("lora_strength", lora_chip_label, lora_chip_state),
        make_feature(
            "size",
            f"{draft_size} → {output_size}",
            "incompatible" if errs and any("Размер" in e or "кратн" in e.lower() for e in errs) else "on",
        ),
        make_feature("x2", "X2 Detail: OFF", "off", reason="Сохраняется нативный 16x латент для Stage 2"),
    ]

    if has_prompt_only:
        features.append(make_feature(
            "prompt_only",
            ":prompt (не поддерживается в H3 Draft)",
            "incompatible",
            reason="Снимите флаг :prompt с картинок или переключитесь на Tela 0.5.20 Native",
        ))
    effective = {
        "profile": profile,
        "size_mode": size_mode,
        "aspect": aspect,
        "draft_size": draft_size,
        "output_size": output_size,
        "legacy_size_cli": legacy_compat,
        "frames": frames,
        "seed": seed_str,
        "steps": steps_override,
        "lora_strength": strength,
        "motion_repair": mr_strength,
        "sigma_refiner": sigma_refiner,
        "distance_attention": distance_attn,
        "lms_enhance_mode": lms_mode,
        "lms_preset": lms_preset,
        "lms_prompt_preset": "custom" if lms_custom_prompt else lms_prompt_preset,
        "lms_custom_prompt": lms_custom_prompt,
        "lms_audio_mode": lms_audio_mode,
        "draft_lms_enhance": eff_lms,
        "prompt_by_window": prompt_by_window,
        "window_frames": win_frames,
        "window_overlap": win_overlap,
        "draft_spark": wf.DRAFT_SPARK,
        "draft_vae_encode": wf.DRAFT_VAE_ENCODE if refs else None,
        "draft_library": lib_name,
        "workflow_version": wf.WORKFLOW_VERSION,
        "refs_count": len(refs),
        "ref_image_size": node_ref_size,
        "ref_sizes": ref_sizes,
        "ref_hashes": ref_hashes,
        "ref_prompt_only": ref_prompt_only,
    }
    models = [
        str(base_models / wf.MODEL_FILES["checkpoint"]),
        str(base_models / wf.MODEL_FILES["text"]),
        str(base_models / wf.MODEL_FILES["vae"]),
        str(base_models / wf.MODEL_FILES["video_decoder"]),
        str(base_models / wf.MODEL_FILES["audio_vae"]),
        *lms_extra_models,
    ]
    if strength != 0.0 and profile in wf.DRAFT_PROFILES:
        try:
            ds = wf.draft_settings(
                profile,
                sigma_refiner,
                base_models,
                v_models / "loras",
                total_steps=steps_override or None,
                motion_repair=mr_strength,
            )
            models.extend(str(p) for p, _ in ds.loras)
            models.extend(str(p) for p, _, _ in ds.extra_loras)
        except ValueError:
            pass
    wf_script = ROOT / "tools" / "h3_regenerate_workflow.py"
    script_fp = f"{wf_script.stat().st_size}:{wf_script.stat().st_mtime_ns}" if wf_script.is_file() else ""
    worker_fp = sha256_file(dll_path) if dll_path.is_file() else lib_name
    return {
        "effective": effective,
        "models": models,
        "worker_fingerprint": f"{lib_name}:{worker_fp}|wf:{script_fp}",
        "cacheable": seed_str != "-1",
        "outputs_preview": {
            "bundle": {
                "pending": True,
                "aspect": aspect,
                "draft_size": draft_size,
                "output_size": output_size,
                "frames": frames,
                "refs": [r.get("abs_path", "") for r in refs if isinstance(r, dict)],
                "refs_count": len(refs),
                "ref_image_size": node_ref_size,
                "ref_sizes": ref_sizes,
            },
            "video": {"pending": True, "size": draft_size},
        },
        "features": features,
        "warnings": warns,
        "errors": errs,
    }


def _execute_draft(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    compiled = ctx.plan_node["compiled"]
    eff = dict(compiled["effective"])
    if str(eff.get("seed", "")).strip() == "-1":
        eff["seed"] = str(secrets.randbelow(2_147_483_647))
    prompt_in = inputs.get("prompt") or {}
    prompt_path = Path(prompt_in.get("path") or "")
    if not prompt_path.is_file():
        prompt_text = str(prompt_in.get("text") or "").strip()
        if not prompt_text:
            raise ValueError("Не передан промт на вход H3 Draft")
        prompt_path = ctx.artifacts_dir / f"{ctx.node_id}_prompt.txt"
        prompt_path.write_text(prompt_text + "\n", encoding="utf-8")

    refs = inputs.get("references") or []
    eff_ref_default = str(eff.get("ref_image_size") or wf.DEFAULT_REF_IMAGE_SIZE)
    ref_entries = [
        (r["abs_path"], wf.normalize_ref_size(str(r.get("ref_size") or ""), default=eff_ref_default))
        for r in refs
        if isinstance(r, dict) and r.get("abs_path")
    ]

    base_models = resolve_base_models_root()
    v_models = resolve_v_models_root()
    py = resolve_regenerate_python()
    workflow_script = ROOT / "tools" / "h3_regenerate_workflow.py"

    out_stem = f"{ctx.node_id}_{ctx.plan_node['cache_key'][:10]}"
    out_mp4 = unique_target_path(ctx.artifacts_dir, out_stem, ".mp4")
    bundle_dir = out_mp4.with_suffix(".regenerate")
    preview_mp4 = out_mp4.with_name(f"{out_mp4.stem}_draft.mp4")

    cli_aspect = eff["aspect"] if eff.get("aspect") in wf.SIZES else "16:9"
    cmd = [
        str(py),
        "-B",
        "-u",
        str(workflow_script),
        "--models",
        str(base_models),
        "--bin",
        str(BIN_DIR),
        "--draft-lora-dir",
        str(v_models / "loras"),
        "--draft-only",
        "--draft-profile",
        eff["profile"],
        "--draft-lora-strength",
        f"{eff['lora_strength']:g}",
        *(["--draft-motion-repair", f"{float(eff.get('motion_repair') or 0.0):g}"] if float(eff.get("motion_repair") or 0.0) > 0.0 else []),
        "--prompt-file",
        str(prompt_path),
        "--aspect",
        cli_aspect,
        "--frames",
        str(eff["frames"]),
        "--seed",
        str(eff["seed"]),
        "--device",
        str(getattr(ctx, "gpu_device", 0)),
        "--draft-sigma-refiner" if eff["sigma_refiner"] else "--no-draft-sigma-refiner",
        "--draft-distance-attention" if eff["distance_attention"] else "--no-draft-distance-attention",
        "--draft-lms-enhance", "on" if eff.get("draft_lms_enhance") else "off",
        "--draft-lms-preset", str(eff.get("lms_preset") or wf.DEFAULT_DRAFT_LMS_PRESET),
        "--draft-lms-prompt-preset", str(eff.get("lms_prompt_preset") or wf.DEFAULT_DRAFT_LMS_PROMPT_PRESET),
        "--draft-lms-audio-mode", str(eff.get("lms_audio_mode") or wf.DEFAULT_DRAFT_LMS_AUDIO_MODE),
        *(["--draft-lms-prompt", str(eff["lms_custom_prompt"])] if str(eff.get("lms_custom_prompt") or "").strip() else []),
    ]
    if not eff.get("legacy_size_cli", True):
        cmd.extend(["--draft-size", eff["draft_size"], "--size", eff["output_size"]])
    if int(eff.get("steps") or 0) > 0:
        cmd.extend(["--draft-steps", str(int(eff["steps"]))])
    if eff["prompt_by_window"]:
        cmd.append("--prompt-by-window")
    elif eff["window_frames"] > 0:
        cmd.extend(["--draft-window-frames", str(eff["window_frames"]), "--draft-window-overlap", str(eff["window_overlap"])])
    if ref_entries:
        cmd.extend(["--ref-image-size", eff_ref_default])
        for rp, rs in ref_entries:
            cmd.extend(["--ref", rp, "--ref-size", rs])
    cmd.extend(["--output", str(out_mp4)])

    env = ctx.make_env(extra={
        "TELA_MODELS": str(v_models),
        "TELA_OUTPUT_DIR": str(ctx.artifacts_dir),
        "COMFYUI_MODELS": "off",
        "TELA_FLOW_EMBED_MP4": "0",
    })

    def on_line(line: str) -> None:
        m = _DRAFT_STEP_RE.search(line)
        if m:
            ctx.progress(int(m.group(1)), int(m.group(2)), f"Draft step {m.group(1)}/{m.group(2)}")

    rc, lines = ctx.run_subprocess(cmd, env=env, cwd=ROOT, on_line=on_line)
    if rc != 0 or not bundle_dir.is_dir() or not preview_mp4.is_file():
        raise RuntimeError(f"H3 Draft завершился с ошибкой (rc={rc})")

    binfo = read_bundle_info(bundle_dir)
    binfo["draft_size"] = eff["draft_size"]
    binfo["output_size"] = binfo.get("output_size") or eff["output_size"]
    models_used, timings_ms = parse_tela_log_metrics(lines)
    telemetry = parse_tela_telemetry(lines)
    dll_path = BIN_DIR / eff["draft_library"]
    return {
        "effective": {**eff, "latent_sha256": binfo["latent_sha256"]},
        "launch": {
            "backend": "native_dll",
            "worker": eff["draft_library"],
            "worker_sha256": sha256_file(dll_path) if dll_path.is_file() else "",
            "argv": cmd,
        },
        "models": models_used or compiled["models"],
        "timings_ms": timings_ms,
        "telemetry": telemetry,
        "outputs": {
            "bundle": binfo,
            "video": {
                "path": str(preview_mp4),
                "name": preview_mp4.name,
                "sha256": sha256_file(preview_mp4),
                "bytes": preview_mp4.stat().st_size,
                "stamp_mp4": True,
            },
        },
    }


PACK = PackManifest(
    pack_id="h3_draft",
    name="Open H3 Черновик (Stage 1)",
    version="1.1.0",
    description="Генерация нативного латента и чернового превью MiniMax H3 (Spark OFF, FP16 VAE-энкодер).",
    health_check=_health_check,
    nodes=(
        NodeSpec(
            type_id="h3.draft",
            version=1,
            pack_id="h3_draft",
            title="H3 Draft (Stage 1)",
            category="Генерация видео",
            description="Создаёт переиспользуемый DraftBundle (.regenerate) для ветвления в IC / Classic / X2.",
            inputs=(
                PortSpec("prompt", PORT_PROMPT, "Промт", required=True),
                PortSpec("references", PORT_IMAGES, "Референсы"),
            ),
            outputs=(
                PortSpec("bundle", PORT_DRAFT_BUNDLE, "DraftBundle"),
                PortSpec("video", PORT_VIDEO, "Превью черновика"),
            ),
            widgets=(
                WidgetSpec(
                    "profile",
                    "select",
                    "Профиль",
                    default=wf.DEFAULT_DRAFT_PROFILE,
                    options=(
                        {"value": "turbo_8step_dynamic_cfg", "label": "#10 Turbo 8step Dynamic CFG (по умолч.)"},
                        {"value": "turbo_8step", "label": "#09 Turbo 8step (CFG 1)"},
                        {"value": "turbo_v4", "label": "Turbo v4"},
                        {"value": "turbo_v4_mr05", "label": "Turbo v4 + Motion_Repair 0.5 (⚠ траектория камеры)"},
                        {"value": "pdd_8step", "label": "PDD-Acc 8step"},
                        {"value": "base_25", "label": "Base 25 step"},
                    ),
                ),
                WidgetSpec(
                    "size_mode",
                    "select",
                    "Режим размера",
                    default="legacy",
                    options=(
                        {"value": "legacy", "label": "Open H3 эталон (21:9 / 16:9)"},
                        {"value": "preset", "label": "Пресет пропорций + MP"},
                        {"value": "custom", "label": "Вручную W×H (кратно 32)"},
                    ),
                ),
                WidgetSpec("aspect", "select", "Пропорции", default="21:9", options=ASPECT_CHOICES),
                WidgetSpec("mp", "select", "Мегапиксели черновика", default="native", options=DRAFT_MP_OPTIONS),
                WidgetSpec(
                    "custom_size",
                    "size_picker",
                    "Размер черновика W×H",
                    default="1344x576",
                    placeholder="1344x576",
                    help="Кратность 32 px (решетка DiT 16 px); диапазон 256..4096.",
                ),
                WidgetSpec("frames", "int", "Кадры (24 fps)", default=240, min=5, max=360, step=1),
                WidgetSpec("seed", "seed", "Seed", default="24107"),
                WidgetSpec(
                    "steps",
                    "int",
                    "Шаги (0 = профиль)",
                    default=0,
                    min=0,
                    max=50,
                    step=1,
                    section="advanced",
                    help="0 берёт шаги профиля (#10/#09 = 8). >0 переопределяет --draft-steps для Turbo 8step.",
                ),
                WidgetSpec(
                    "lora_strength",
                    "slider",
                    "Сила LoRA (-1 = авто)",
                    default=-1.0,
                    min=-1.0,
                    max=2.0,
                    step=0.05,
                    section="advanced",
                    help="-1 берёт силу из профиля (0.8 для #09/#10, 1.0 для Turbo v4), 0 выключает LoRA.",
                ),
                WidgetSpec(
                    "motion_repair",
                    "slider",
                    "Motion_Repair LoRA (-1 = авто)",
                    default=-1.0,
                    min=-1.0,
                    max=1.5,
                    step=0.05,
                    section="advanced",
                    help="-1: авто (0.5 для turbo_v4_mr05, 0.0 для остальных). ⚠ ВНИМАНИЕ: Motion_Repair повышает резкость (+47% lap_var), но слегка меняет траекторию камеры относительно загруженного видео-референса — всегда уточняйте у пользователя!",
                ),
                WidgetSpec(
                    "ref_image_size",
                    "select",
                    "Качество реф-картинок",
                    default=wf.DEFAULT_REF_IMAGE_SIZE,
                    options=(
                        {"value": "comfy_max", "label": "Max (до 2048 px, по умолч.)"},
                        {"value": "hd_2mp", "label": "HD (2.0 MP)"},
                        {"value": "h3_1_5mp", "label": "H3 Стандарт (1.5 MP)"},
                        {"value": "comfy_match", "label": "Match (под размер кадра)"},
                        {"value": "tela_eco", "label": "Эко (0.92 / 0.5 MP)"},
                        {"value": "previz_0_25mp", "label": "Превиз (0.25 MP)"},
                    ),
                    section="advanced",
                    help="Размер реф-картинок (автоматически переводится в точные MP для бинарников 0.5.18; перекрывается выбором на карточках).",
                ),
                WidgetSpec(
                    "lms_enhance",
                    "select",
                    "LMS Enhance 1× (резкость черновика)",
                    default=wf.DEFAULT_DRAFT_LMS_ENHANCE,
                    options=(
                        {"value": "auto", "label": "Авто: ВКЛ всегда, включая перед 2K (по умолч.)"},
                        {"value": "on", "label": "ВКЛ (строго требовать веса LMS)"},
                        {"value": "off", "label": "Выкл: быстрый сырой черновик (без 2-го прохода)"},
                    ),
                    help="Второй проход 1:1 (Ref2VA + TaoMate 1.0 + LMS, H3-VAE-MT FP16). По умолчанию ВКЛ всегда, включая перед Tessera HQ6 / IC 2K / RelayVSR ×2 (+7..24% деталей в Tessera HQ6). ⚠ Учитывайте: (1) +4..12 мин рендера; (2) может сглаживать 1-кадровые VHS/глитч-вспышки — накладывайте их ПОСЛЕ LMS, выбирайте author_lms для сохранения цвета или отключайте (off).",
                ),
                WidgetSpec(
                    "lms_preset",
                    "select",
                    "Пресет LMS 1×",
                    default=wf.DEFAULT_DRAFT_LMS_PRESET,
                    options=(
                        {"value": "ours_taomate_ref", "label": "Ours · canvas+ref (TaoMate + LMS 0.85, по умолч.)"},
                        {"value": "author_lms", "label": "Author Fixed · AddGuide (LMS 1.0, цвет/флеши исходника, +38%)"},
                        {"value": "author_lms_13", "label": "Author Fixed · AddGuide (LMS 1.3, макс. резкость, +55%)"},
                    ),
                    section="advanced",
                    help="Выбор схемы LMS для черновика: author_lms / author_lms_13 (canvas+AddGuide, audio=generate, s0=0.85, shift=6/6) лучше сохраняют колористику и вспышки исходника.",
                ),
                WidgetSpec(
                    "lms_prompt_preset",
                    "select",
                    "Пресет промпта LMS",
                    default=wf.DEFAULT_DRAFT_LMS_PROMPT_PRESET,
                    options=tuple(
                        {"value": item["id"], "label": item["label"]}
                        for item in lms_r.list_prompt_presets()
                    ),
                    section="advanced",
                    help="Промпт для 1× прохода LMS (по умолч. точный авторский фотореализм). Выберите cartoon_2d/neutral_preserve для анимации или custom для своего текста.",
                ),
                WidgetSpec(
                    "lms_custom_prompt",
                    "multiline",
                    "Свой промпт LMS (необязательно)",
                    default="",
                    placeholder="Если заполнено — целиком перекрывает пресет промпта LMS...",
                    section="advanced",
                ),
                WidgetSpec(
                    "lms_audio_mode",
                    "select",
                    "Звук внутри LMS",
                    default=wf.DEFAULT_DRAFT_LMS_AUDIO_MODE,
                    options=(
                        {"value": "auto", "label": "Авто (из черновика для ours; generate для author)"},
                        {"value": "input", "label": "Из черновика MP4 (синхрон губ)"},
                        {"value": "none", "label": "Без звука во время сэмплинга"},
                        {"value": "generate", "label": "Совместная генерация звука (author)"},
                    ),
                    section="advanced",
                ),
                WidgetSpec("sigma_refiner", "bool", "Draft Sigma Refiner", default=wf.DEFAULT_DRAFT_SIGMA_REFINER, section="advanced"),
                WidgetSpec("distance_attention", "bool", "Distance Attention (Preset B)", default=False, section="advanced"),
                WidgetSpec("prompt_by_window", "bool", "Prompt Relay по окнам (||)", default=False, section="advanced"),
                WidgetSpec("window_frames", "int", "Окно кадров (0 = авто)", default=0, min=0, max=360, step=1, section="advanced"),
                WidgetSpec("window_overlap", "int", "Перекрытие окон", default=22, min=0, max=120, step=1, section="advanced"),
            ),
            resource="gpu",
            color="#5b21b6",
            compile=_compile_draft,
            execute=_execute_draft,
        ),
    ),
)
