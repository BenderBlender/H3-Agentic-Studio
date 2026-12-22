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
)
from tela_flow.pack_helpers import (
    BIN_DIR,
    ROOT,
    resolve_studio_python,
    resolve_v_models_root,
    sha256_file,
    unique_target_path,
)
from tela_flow.status import make_feature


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


def _health_check() -> dict[str, Any]:
    weights = _upscaler_weights()
    missing = [str(p) for p in weights.values() if not p.is_file()]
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


PACK = PackManifest(
    pack_id="upscalers",
    name="Видео-апскейлеры (RelayVSR & SeedVR2)",
    version="1.1.0",
    description="Внешний апскейл готового видео через RelayVSR (x2/x4) и SeedVR2 3B (x2) с сохранением аудиодорожки.",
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
    ),
)
