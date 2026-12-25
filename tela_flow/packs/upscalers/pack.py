"""Video super-resolution upscalers pack (`upscale.relayvsr`, `upscale.seedvr2`)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from tela_flow.contracts import (
    NodeSpec,
    PORT_VIDEO,
    PackManifest,
    PortSpec,
    WidgetSpec,
    normalize_seed_str,
)
from tela_flow.pack_helpers import (
    BIN_DIR,
    ROOT,
    ensure_tools_on_path,
    parse_tela_telemetry,
    resolve_base_models_root,
    resolve_studio_python,
    resolve_v_models_root,
    sha256_file,
    unique_target_path,
)
from tela_flow.status import make_feature


ensure_tools_on_path()
import h3_lms_restore as lms_r  # noqa: E402


def _upscaler_weights() -> dict[str, Path]:
    v_models = resolve_v_models_root()
    s_vae = v_models / "vae" / "seedvr2_ema_vae_fp16.safetensors"
    if not s_vae.is_file():
        s_vae = Path(r"M:\Models\SEEDVR2\ema_vae_fp16.safetensors")
    return {
        "relayvsr_x2": v_models / "diffusion_models" / "relayvsr_x2_lightx2v_int8_convrot.safetensors",
        "relayvsr_x2_vae": v_models / "vae" / "relayvsr_flash_vae_x2_fp32.safetensors",
        "relayvsr_x4": v_models / "diffusion_models" / "relayvsr_x4_int8_convrot.safetensors",
        "relayvsr_x4_vae": v_models / "vae" / "relayvsr_flash_vae_x4_fp32.safetensors",
        "seedvr2_3b": v_models / "diffusion_models" / "seedvr2_3b_int8_convrot.safetensors",
        "seedvr2_7b_sharp": v_models / "diffusion_models" / "seedvr2_ema_7b_sharp_fp16.safetensors",
        "seedvr2_vae": s_vae,
    }


def _lms_weights() -> dict[str, Path]:
    base = resolve_base_models_root()
    v_models = resolve_v_models_root()
    mt_path = v_models / lms_r.VIDEO_VAE_MT_FP16
    if not mt_path.is_file():
        mt_path = base / lms_r.VIDEO_VAE_MT_FP16
    return {
        "ref2va": base / lms_r.MODEL_FILES["curve_base"],
        "text": base / lms_r.MODEL_FILES["text"],
        "video_vae": base / lms_r.VIDEO_VAE_FP16,
        "audio_vae": base / lms_r.MODEL_FILES["audio_vae"],
        "turbo4_ref2v": base / lms_r.TURBO4_REF2V_LORA,
        "lms_lora": base / lms_r.LMS_LORA,
        "mt_vae_optional": mt_path,
    }


def _health_check() -> dict[str, Any]:
    weights = _upscaler_weights()
    lms_w = _lms_weights()
    missing = [str(p) for p in weights.values() if not p.is_file()]
    missing.extend(
        str(p) for k, p in lms_w.items() if k != "mt_vae_optional" and not p.is_file()
    )
    if not (BIN_DIR / "tela.exe").is_file():
        missing.append(str(BIN_DIR / "tela.exe"))
    return {"ok": not missing, "missing": missing, "notes": [f"v_models={resolve_v_models_root()}"]}


def _validate_video_input(inputs: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    v = inputs.get("video") or {}
    errs: list[str] = []
    if not isinstance(v, dict):
        return {}, ["Ожидается входное видео (MP4)"]
    if v.get("pending"):
        return v, []
    p = str(v.get("path") or "")
    if not p or not Path(p).is_file():
        errs.append(f"Входное видео не найдено: {p or '<пусто>'}")
    return v, errs


def _compile_relay(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    v, errs = _validate_video_input(inputs)
    scale = int(params.get("scale") or 2)
    raw_detail = params.get("detail")
    detail = 1.0 if (raw_detail is None or raw_detail == "") else float(raw_detail)
    budget = str(params.get("budget") or "18gb").strip()
    gpu_limit = int(params.get("gpu_limit") or 80)
    weights = _upscaler_weights()
    needed = [weights[f"relayvsr_x{scale}"], weights[f"relayvsr_x{scale}_vae"]]
    weights_ok = True
    for p in needed:
        if not p.is_file():
            weights_ok = False
            errs.append(f"Не найден файл весов RelayVSR: {p}")
    features = [
        make_feature("model", f"RelayVSR x{scale}", "on" if weights_ok else "missing"),
        make_feature("detail", f"Детал.: {detail:g}", "on"),
        make_feature("budget", f"VRAM: {budget}", "auto"),
    ]
    return {
        "effective": {
            "model": "RelayVSR",
            "scale": scale,
            "detail": detail,
            "budget": budget,
            "gpu_limit": gpu_limit,
            "input_sha256": v.get("sha256", ""),
        },
        "models": [str(p) for p in needed],
        "worker_fingerprint": "relay_video.py:RelayVSR",
        "outputs_preview": {"video": {"pending": True}},
        "features": features,
        "errors": errs,
    }


def _execute_relay(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    v, errs = _validate_video_input(inputs)
    if errs:
        raise FileNotFoundError(errs[0])
    eff = ctx.plan_node["compiled"]["effective"]
    py = resolve_studio_python()
    out_mp4 = unique_target_path(ctx.outputs_dir, f"{ctx.node_id}_relay_x{eff['scale']}_{ctx.plan_node['cache_key'][:8]}", ".mp4")
    cmd = [
        str(py),
        "-B",
        "-u",
        str(ROOT / "tools" / "relay_video.py"),
        str(v["path"]),
        "--scale",
        str(eff["scale"]),
        "--model",
        "RelayVSR",
        "--detail",
        f"{eff['detail']:g}",
        "--limit",
        str(eff["gpu_limit"]),
        "--budget",
        eff["budget"],
        "--cache",
        str(ctx.temp_dir.parent),
        "-o",
        str(out_mp4),
    ]
    env = ctx.make_env(extra={
        "TELA_MODELS": str(resolve_v_models_root()),
        "TELA_FLOW_EMBED_MP4": "0",
    })
    rc, _ = ctx.run_subprocess(cmd, env=env, cwd=ROOT)
    if rc != 0 or not out_mp4.is_file():
        raise RuntimeError(f"RelayVSR x{eff['scale']} завершился с ошибкой (rc={rc})")
    return {
        "effective": eff,
        "launch": {"backend": "tela_upscaler", "worker": "relay_video.py", "argv": cmd},
        "models": ctx.plan_node["compiled"]["models"],
        "outputs": {
            "video": {
                "path": str(out_mp4),
                "name": out_mp4.name,
                "sha256": sha256_file(out_mp4),
                "bytes": out_mp4.stat().st_size,
                "stamp_mp4": True,
            }
        },
    }


def _compile_seedvr2(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    v, errs = _validate_video_input(inputs)
    budget = str(params.get("budget") or "18gb").strip()
    gpu_limit = int(params.get("gpu_limit") or 80)
    variant = str(params.get("variant") or "3b_int8").strip().lower()
    if variant not in ("3b_int8", "7b_sharp"):
        variant = "3b_int8"
    color_fix = str(params.get("color_fix") or "lab").strip().lower()
    if color_fix not in ("lab", "wavelet", "adain", "off"):
        color_fix = "lab"
    weights = _upscaler_weights()
    model_key = "SeedVR2-7B-Sharp" if variant == "7b_sharp" else "SeedVR2"
    ckpt_key = "seedvr2_7b_sharp" if variant == "7b_sharp" else "seedvr2_3b"
    needed = [weights[ckpt_key], weights["seedvr2_vae"]]
    weights_ok = True
    for p in needed:
        if not p.is_file():
            weights_ok = False
            errs.append(f"Не найден файл весов SeedVR2: {p}")
    features = [
        make_feature("model", "SeedVR2 7B Sharp x2" if variant == "7b_sharp" else "SeedVR2 3B x2", "on" if weights_ok else "missing"),
        make_feature("color_fix", f"Color: {color_fix}", "on"),
        make_feature("budget", f"VRAM: {budget}", "auto"),
    ]
    return {
        "effective": {
            "model": model_key,
            "variant": variant,
            "color_fix": color_fix,
            "scale": 2,
            "budget": budget,
            "gpu_limit": gpu_limit,
            "input_sha256": v.get("sha256", ""),
        },
        "models": [str(p) for p in needed],
        "worker_fingerprint": f"relay_video.py:{model_key}",
        "outputs_preview": {"video": {"pending": True}},
        "features": features,
        "errors": errs,
    }


def _execute_seedvr2(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    v, errs = _validate_video_input(inputs)
    if errs:
        raise FileNotFoundError(errs[0])
    eff = ctx.plan_node["compiled"]["effective"]
    py = resolve_studio_python()
    out_mp4 = unique_target_path(ctx.outputs_dir, f"{ctx.node_id}_seedvr2_x2_{ctx.plan_node['cache_key'][:8]}", ".mp4")
    cmd = [
        str(py),
        "-B",
        "-u",
        str(ROOT / "tools" / "relay_video.py"),
        str(v["path"]),
        "--scale",
        "2",
        "--model",
        str(eff.get("model") or "SeedVR2"),
        "--color-fix",
        str(eff.get("color_fix") or "lab"),
        "--limit",
        str(eff["gpu_limit"]),
        "--budget",
        eff["budget"],
        "--cache",
        str(ctx.temp_dir.parent),
        "-o",
        str(out_mp4),
    ]
    env = ctx.make_env(extra={
        "TELA_MODELS": str(resolve_v_models_root()),
        "TELA_FLOW_EMBED_MP4": "0",
    })
    rc, _ = ctx.run_subprocess(cmd, env=env, cwd=ROOT)
    if rc != 0 or not out_mp4.is_file():
        raise RuntimeError(f"SeedVR2 x2 завершился с ошибкой (rc={rc})")
    return {
        "effective": eff,
        "launch": {"backend": "tela_upscaler", "worker": "relay_video.py", "argv": cmd},
        "models": ctx.plan_node["compiled"]["models"],
        "outputs": {
            "video": {
                "path": str(out_mp4),
                "name": out_mp4.name,
                "sha256": sha256_file(out_mp4),
                "bytes": out_mp4.stat().st_size,
                "stamp_mp4": True,
            }
        },
    }


def _compile_lms_restore(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    v, errs = _validate_video_input(inputs)
    preset = str(params.get("preset") or lms_r.DEFAULT_PRESET).strip()
    if preset not in lms_r.PRESETS:
        errs.append(f"Неизвестный пресет LMS: {preset!r}")
        preset = lms_r.DEFAULT_PRESET
    raw_strength = params.get("lms_strength")
    lms_strength = -1.0 if (raw_strength is None or raw_strength == "") else float(raw_strength)
    if lms_strength != -1.0 and lms_strength < 0.0:
        errs.append(f"lms_strength должен быть -1 (из пресета) или >= 0 (получено {lms_strength})")
    size_mode = str(params.get("size_mode") or "match_1x").strip().lower()
    if size_mode not in ("match_1x", "mp_059"):
        errs.append(f"Неизвестный режим размера size_mode: {size_mode!r}")
        size_mode = "match_1x"
    vae_decode = str(params.get("vae_decode") or "auto").strip().lower()
    if vae_decode not in ("auto", "mt_fp16", "stock_fp16", "int8"):
        errs.append(f"Неизвестный декодер vae_decode: {vae_decode!r}")
        vae_decode = "auto"
    raw_prompt_preset = str(params.get("prompt_preset") or lms_r.DEFAULT_PROMPT_PRESET).strip().lower()
    try:
        prompt_preset = lms_r.normalize_prompt_preset(raw_prompt_preset)
    except ValueError as exc:
        errs.append(str(exc))
        prompt_preset = lms_r.DEFAULT_PROMPT_PRESET
    custom_prompt = str(params.get("custom_prompt") or "").strip()
    if prompt_preset == "custom" and not custom_prompt:
        errs.append("Для режима prompt_preset='custom' заполните поле «Свой промпт LMS».")
    raw_audio_mode = str(params.get("audio_mode") or "auto").strip().lower()
    try:
        audio_mode = lms_r.normalize_audio_mode(raw_audio_mode, default="auto")
    except ValueError as exc:
        errs.append(str(exc))
        audio_mode = "auto"
    try:
        seed_str = normalize_seed_str(params.get("seed"), "42")
    except ValueError as exc:
        errs.append(str(exc))
        seed_str = "42"
    budget = str(params.get("budget") or "18gb").strip()
    gpu_limit = int(params.get("gpu_limit") or 80)

    lms_w = _lms_weights()
    preset_cfg = lms_r.PRESETS[preset]
    needed = [lms_w[k] for k in ("ref2va", "text", "video_vae", "audio_vae")]
    base_models = resolve_base_models_root()
    for rel, _, _ in preset_cfg["loras"]:
        if rel == lms_r.LMS_LORA:
            needed.append(lms_w["lms_lora"])
        elif rel == lms_r.TURBO4_REF2V_LORA:
            needed.append(lms_w["turbo4_ref2v"])
        else:
            needed.append(base_models / rel)
    weights_ok = True
    for p in needed:
        if not p.is_file():
            weights_ok = False
            errs.append(f"Не найден файл весов LMS Restore: {p}")
    if lms_w["mt_vae_optional"].is_file() and vae_decode in ("auto", "mt_fp16"):
        needed.append(lms_w["mt_vae_optional"])
    chrono_on = bool(params.get("chrono_trigger", False))
    if chrono_on:
        retime_lora_p = resolve_v_models_root() / lms_r.RETIME_LORA_REL
        for req_c in (lms_r.RETIME_TLA, retime_lora_p):
            if not req_c.is_file():
                errs.append(f"Не найден компонент Chrono Trigger для LMS Chrono: {req_c}")
            else:
                needed.append(req_c)

    gmode = preset_cfg["guide_mode"]
    if gmode == "inband_cond":
        eff_guide = "AddGuide (pure noise)"
    elif gmode == "canvas_and_inband_cond":
        eff_guide = "canvas+AddGuide"
    else:
        eff_guide = "canvas+ref"
    eff_prompt_preset = "custom" if custom_prompt else prompt_preset
    eff_audio_label = f"auto→{preset_cfg['audio_mode']}" if audio_mode == "auto" else audio_mode
    features = [
        make_feature("preset", f"LMS: {preset}", "on" if weights_ok else "missing"),
        make_feature("chrono", "Chrono 1×–4×" if chrono_on else "Chrono off", "on" if chrono_on else "off"),
        make_feature("guide", eff_guide, "on"),
        make_feature("prompt", f"Промпт: {eff_prompt_preset}", "on"),
        make_feature("audio", f"Звук: {eff_audio_label}", "on" if audio_mode != "none" else "off"),
        make_feature("size", "0.59 MP" if size_mode == "mp_059" else "1:1 Match", "on"),
        make_feature("vae", f"VAE: {vae_decode}", "auto" if vae_decode == "auto" else "on"),
        make_feature("budget", f"VRAM: {budget}", "auto"),
    ]
    warns: list[str] = [lms_r.DRAFT_LMS_WARNING_RU]
    if chrono_on:
        warns.append(
            "★ LMS Chrono включён (Skill #12 v2.1): растяжение 1×–4× + H3-Re-Time-v1 0.40 прямо внутри LMS "
            "(28.9 мин / 15 с вместо 40.4 мин, сохраняет резкость и тряску рампы)."
        )
    if preset in ("author_lms", "author_lms_13"):
        warns.append(
            "💡 Пресет author_lms* использует TaoMate 1.0 + AddGuide + Canvas + audio=generate (s0=0.85, shift=6/6): "
            "сохраняет 1:1 геометрию и колористику/вспышки исходника (в отличие от canvas+ref, который усредняет флеши)."
        )
    return {
        "effective": {
            "preset": preset,
            "chrono_trigger": chrono_on,
            "prompt_preset": eff_prompt_preset,
            "custom_prompt": custom_prompt,
            "audio_mode": audio_mode,
            "lms_strength": lms_strength,
            "size_mode": size_mode,
            "vae_decode": vae_decode,
            "seed": seed_str,
            "budget": budget,
            "gpu_limit": gpu_limit,
            "input_sha256": v.get("sha256", ""),
        },
        "models": [str(p) for p in needed],
        "worker_fingerprint": f"h3_lms_restore.py:{preset}",
        "outputs_preview": {"video": {"pending": True}},
        "features": features,
        "warnings": warns,
        "errors": errs,
    }


def _execute_lms_restore(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    v, errs = _validate_video_input(inputs)
    if errs:
        raise FileNotFoundError(errs[0])
    eff = ctx.plan_node["compiled"]["effective"]
    py = resolve_studio_python()
    out_mp4 = unique_target_path(
        ctx.outputs_dir,
        f"{ctx.node_id}_lms_{eff['preset']}_{ctx.plan_node['cache_key'][:8]}",
        ".mp4",
    )
    cmd = [
        str(py),
        "-B",
        "-u",
        str(ROOT / "tools" / "h3_lms_restore.py"),
        "--input",
        str(v["path"]),
        "--output",
        str(out_mp4),
        "--preset",
        str(eff["preset"]),
        "--audio-mode",
        str(eff.get("audio_mode") or "auto"),
        "--models",
        str(resolve_base_models_root()),
        "--bin",
        str(BIN_DIR),
        "--vae-decode",
        str(eff["vae_decode"]),
        "--seed",
        str(eff["seed"]),
        "--vram-budget",
        str(eff["budget"]),
        "--gpu-limit",
        str(eff["gpu_limit"]),
    ]
    if str(eff.get("custom_prompt") or "").strip():
        pf = ctx.temp_dir / f"{ctx.node_id}_lms_prompt.txt"
        pf.parent.mkdir(parents=True, exist_ok=True)
        pf.write_text(str(eff["custom_prompt"]).strip() + "\n", encoding="utf-8")
        cmd.extend(["--prompt-preset", "custom", "--prompt-file", str(pf)])
    else:
        cmd.extend(["--prompt-preset", str(eff.get("prompt_preset") or lms_r.DEFAULT_PROMPT_PRESET)])
    if float(eff["lms_strength"]) >= 0.0:
        cmd.extend(["--lms-strength", f"{float(eff['lms_strength']):g}"])
    if eff["size_mode"] == "mp_059":
        cmd.extend(["--megapixels", "0.59"])
    if eff.get("chrono_trigger"):
        cmd.append("--chrono-trigger")
    env = ctx.make_env(extra={
        "TELA_MODELS": str(resolve_v_models_root()),
        "TELA_FLOW_EMBED_MP4": "0",
    })
    rc, lines = ctx.run_subprocess(cmd, env=env, cwd=ROOT)
    if rc != 0 or not out_mp4.is_file():
        raise RuntimeError(f"LMS Restore ({eff['preset']}) завершился с ошибкой (rc={rc})")
    telemetry = parse_tela_telemetry(lines)
    return {
        "effective": eff,
        "telemetry": telemetry,
        "launch": {"backend": "tela_lms_restore", "worker": "h3_lms_restore.py", "argv": cmd},
        "models": ctx.plan_node["compiled"]["models"],
        "outputs": {
            "video": {
                "path": str(out_mp4),
                "name": out_mp4.name,
                "sha256": sha256_file(out_mp4),
                "bytes": out_mp4.stat().st_size,
                "stamp_mp4": True,
            }
        },
    }


PACK = PackManifest(
    pack_id="upscalers",
    name="Видео-апскейлеры (RelayVSR, SeedVR2 & LMS 1×)",
    version="1.2.0",
    description="Внешний апскейл готового видео через RelayVSR (x2/x4), SeedVR2 3B/7B (x2) и восстановление резкости LMS 1× (AddGuide автора) с сохранением аудиодорожки.",
    health_check=_health_check,
    nodes=(
        NodeSpec(
            type_id="upscale.relayvsr",
            version=1,
            pack_id="upscalers",
            title="RelayVSR Апскейл (4K Финал · по умолч.)",
            category="Апскейл",
            description="Быстрый видео-апскейл x2 или x4 поверх любого MP4 (рекомендуемый 4K пост-финишер: естественный цвет и фактура).",
            inputs=(PortSpec("video", PORT_VIDEO, "Видео", required=True),),
            outputs=(PortSpec("video", PORT_VIDEO, "Видео (апскейл)"),),
            widgets=(
                WidgetSpec("scale", "select", "Масштаб", default=2, options=(2, 4)),
                WidgetSpec("detail", "slider", "Детализация", default=1.0, min=0.0, max=1.0, step=0.05),
                WidgetSpec("budget", "text", "VRAM Budget", default="18gb", section="advanced"),
                WidgetSpec("gpu_limit", "int", "GPU Duty Limit %", default=80, min=10, max=100, step=5, section="advanced"),
            ),
            resource="gpu",
            is_output=True,
            color="#0f766e",
            compile=_compile_relay,
            execute=_execute_relay,
        ),
        NodeSpec(
            type_id="upscale.seedvr2",
            version=1,
            pack_id="upscalers",
            title="SeedVR2 Апскейл x2",
            category="Апскейл",
            description="Диффузионное повышение резкости x2 (SeedVR2 3B INT8 или 7B Sharp, по умолчанию color-fix=lab).",
            inputs=(PortSpec("video", PORT_VIDEO, "Видео", required=True),),
            outputs=(PortSpec("video", PORT_VIDEO, "Видео (SeedVR2 x2)"),),
            widgets=(
                WidgetSpec(
                    "variant",
                    "select",
                    "Модель SeedVR2",
                    default="3b_int8",
                    options=(
                        {"value": "3b_int8", "label": "SeedVR2 3B INT8 (быстрый)"},
                        {"value": "7b_sharp", "label": "SeedVR2 7B Sharp (опц. BF16/INT8)"},
                    ),
                ),
                WidgetSpec(
                    "color_fix",
                    "select",
                    "Коррекция цвета",
                    default="lab",
                    options=("lab", "wavelet", "adain", "off"),
                    section="advanced",
                ),
                WidgetSpec("budget", "text", "VRAM Budget", default="18gb", section="advanced"),
                WidgetSpec("gpu_limit", "int", "GPU Duty Limit %", default=80, min=10, max=100, step=5, section="advanced"),
            ),
            resource="gpu",
            is_output=True,
            color="#115e59",
            compile=_compile_seedvr2,
            execute=_execute_seedvr2,
        ),
        NodeSpec(
            type_id="upscale.lms_restore",
            version=1,
            pack_id="upscalers",
            title="LMS Sharpness 1× (TaoMate + LMS · по умолч.)",
            category="Апскейл",
            description="Восстановление резкости и детализации 1:1. По умолчанию ours_taomate_ref (canvas+ref, TaoMate 1.0 + LMS 0.85, σ=0.90→0). Пресеты author_lms / author_lms_13 (canvas+AddGuide, TaoMate 1.0 + LMS 1.0/1.3, audio=generate, σ=0.85→0, shift=6/6) сохраняют 1:1 геометрию, исходную колористику и цветовые вспышки (lap_var +38%/+55%). Включён по умолчанию и перед 2K-апскейлом (+7..24% деталей в Tessera HQ6). ⚠ Добавляет +4..12 мин и сглаживает 1-кадровые глитчи.",
            inputs=(PortSpec("video", PORT_VIDEO, "Видео", required=True),),
            outputs=(PortSpec("video", PORT_VIDEO, "Видео (LMS Sharp)"),),
            widgets=(
                WidgetSpec(
                    "preset",
                    "select",
                    "Пресет LMS",
                    default=lms_r.DEFAULT_PRESET,
                    options=(
                        {"value": "ours_taomate_ref", "label": "Ours · TaoMate + LMS 0.85 (по умолч., canvas+ref, 5 ш., 6/6)"},
                        {"value": "author_lms", "label": "Author Fixed · TaoMate + AddGuide + LMS 1.0 (1:1, цвет исходника, +38%)"},
                        {"value": "author_lms_13", "label": "Author Fixed · TaoMate + AddGuide + LMS 1.3 (1:1, макс. резкость, +55%)"},
                    ),
                    help=lms_r.DRAFT_LMS_WARNING_RU,
                ),
                WidgetSpec(
                    "prompt_preset",
                    "select",
                    "Пресет промпта LMS",
                    default=lms_r.DEFAULT_PROMPT_PRESET,
                    options=tuple(
                        {"value": item["id"], "label": item["label"]}
                        for item in lms_r.list_prompt_presets()
                    ),
                    help="Выберите стиль промпта для LMS (по умолчанию точный авторский фотореализм) или 'custom', чтобы написать свой.",
                ),
                WidgetSpec(
                    "custom_prompt",
                    "multiline",
                    "Свой промпт LMS (перекрывает пресет)",
                    default="",
                    placeholder="Оставьте пустым для выбранного пресета или введите свой текст (например, для агента/2D-мультика)...",
                    help="Если заполнено — передаётся в LMS целиком без добавления фотореалистичных фраз.",
                ),
                WidgetSpec(
                    "audio_mode",
                    "select",
                    "Звук внутри LMS",
                    default="auto",
                    options=(
                        {"value": "auto", "label": "Авто (из входного видео для ours; generate для author)"},
                        {"value": "input", "label": "Из входного видео (для липсинка)"},
                        {"value": "none", "label": "Без звука во время сэмплинга"},
                        {"value": "generate", "label": "Совместная генерация звука (author)"},
                    ),
                    help="В ours_taomate_ref звук теперь подаётся прямо из входного/чернового MP4 (если дорожка есть); при публикации исходная дорожка всегда возвращается без потерь.",
                ),
                WidgetSpec(
                    "lms_strength",
                    "float",
                    "Сила LMS (-1 = пресет)",
                    default=-1.0,
                    min=-1.0,
                    max=2.0,
                    step=0.05,
                ),
                WidgetSpec(
                    "size_mode",
                    "select",
                    "Разрешение",
                    default="match_1x",
                    options=(
                        {"value": "match_1x", "label": "1:1 (исходный размер, шаг 32 px)"},
                        {"value": "mp_059", "label": "0.59 MP (как в демо автора)"},
                    ),
                ),
                WidgetSpec(
                    "vae_decode",
                    "select",
                    "Декодер VAE",
                    default="auto",
                    options=(
                        {"value": "auto", "label": "Auto (H3-VAE-MT FP16)"},
                        {"value": "stock_fp16", "label": "Stock FP16"},
                        {"value": "int8", "label": "INT8 ConvRot"},
                    ),
                ),
                WidgetSpec("seed", "text", "Seed", default="42"),
                WidgetSpec(
                    "chrono_trigger",
                    "bool",
                    "Chrono Trigger внутри LMS (LMS Chrono · 1×–4×)",
                    default=False,
                    help="Skill #12 v2.1: адаптивное растяжение 1×–4× + H3-Re-Time-v1 0.40 внутри LMS (28.9 мин/15 с, для быстрого экшена).",
                ),
                WidgetSpec("budget", "text", "VRAM Budget", default="18gb", section="advanced"),
                WidgetSpec("gpu_limit", "int", "GPU Duty Limit %", default=80, min=10, max=100, step=5, section="advanced"),
            ),
            resource="gpu",
            is_output=True,
            color="#0e7490",
            compile=_compile_lms_restore,
            execute=_execute_lms_restore,
        ),
    ),
)
