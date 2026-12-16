"""Open H3 Regenerate 2K Stage 2 packs (`h3.regenerate_ic`, `h3.regenerate_classic`)."""

from __future__ import annotations

import os
from pathlib import Path
import re
from typing import Any

from tela_flow.contracts import (
    NodeSpec,
    PORT_DRAFT_BUNDLE,
    PORT_IMAGE,
    PORT_VIDEO,
    PackManifest,
    PortSpec,
    WidgetSpec,
)
from tela_flow.formats import ASPECT_CHOICES, REFINE_MP_OPTIONS, resolve_regenerate_target
from tela_flow.pack_helpers import (
    BIN_DIR,
    ROOT,
    ensure_tools_on_path,
    parse_tela_log_metrics,
    parse_tela_telemetry,
    resolve_base_models_root,
    resolve_regenerate_python,
    resolve_v_models_root,
    sha256_file,
    unique_target_path,
)
from tela_flow.status import make_feature


ensure_tools_on_path()
import h3_regenerate_workflow as wf  # noqa: E402


_WINDOW_STEP_RE = re.compile(r"window_step\s+phase=\w+\s+step=(\d+)/(\d+)")


def _health_check() -> dict[str, Any]:
    missing: list[str] = []
    base = resolve_base_models_root()
    py = resolve_regenerate_python()
    if not py.is_file():
        missing.append(str(py))
    for path in wf.recipe_paths(base, "hf8").values():
        if not Path(path).is_file():
            missing.append(str(path))
    for key in ("lora", "curves", "upscaler"):
        p = base / wf.MODEL_FILES[key]
        if not p.is_file():
            missing.append(str(p))
    return {"ok": not missing, "missing": missing, "notes": [f"ic_lora_root={wf.IC_LORA_ROOT}"]}


def _validate_bundle_input(inputs: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    b = inputs.get("bundle") or {}
    errs: list[str] = []
    if not isinstance(b, dict):
        return {}, ["Ожидается входной DraftBundle (.regenerate)"]
    if b.get("pending"):
        return b, []
    if not b.get("bundle_path"):
        errs.append("Не подключён DraftBundle")
    elif b.get("has_manifest") is False or b.get("manifest_error"):
        errs.append(str(b.get("manifest_error") or "В DraftBundle отсутствует workflow.json"))
    elif not b.get("latent_available", True):
        errs.append("Черновой латент (draft.safetensors) удалён; пересчитайте черновик или подключите другой бандл.")
    elif b.get("latent_sha_mismatch"):
        errs.append("Контрольная сумма draft.safetensors не совпадает с workflow.json бандла.")
    elif not b.get("prompt_file"):
        errs.append("В DraftBundle отсутствует inputs/prompt.txt.")
    elif b.get("prompt_sha_mismatch"):
        errs.append("Контрольная сумма inputs/prompt.txt не совпадает с workflow.json бандла.")
    elif b.get("missing_refs"):
        errs.append(f"Не найдены исходные референсы бандла: {', '.join(b['missing_refs'][:3])}")
    return b, errs


def _use_thermal_from_ctx(ctx: Any) -> bool:
    if isinstance(ctx, dict):
        rt = ctx.get("runtime") or {}
        if "use_thermal" in rt:
            return bool(rt["use_thermal"])
        return bool((os.getenv("TELA_STUDIO_DUTY_FILE") or "").strip())
    return bool(getattr(ctx, "use_thermal", False) or getattr(ctx, "thermal_env", {}).get("TELA_STUDIO_DUTY_FILE"))


def _resolve_ic_worker(sampler: str, use_thermal: bool) -> Path:
    base_models = resolve_base_models_root()
    base_worker = Path(wf.recipe_paths(base_models, sampler)["ic_worker"])
    if use_thermal:
        therm = base_worker.with_name(base_worker.stem + "_thermal.exe")
        if therm.is_file():
            return therm
    return base_worker


def _resolve_classic_worker(spatial_tiles: bool, use_thermal: bool) -> tuple[str, Path]:
    if spatial_tiles:
        return "native_dll", BIN_DIR / "h3.dll"
    legacy = BIN_DIR / "tela_0518.exe"
    base_worker = legacy if legacy.is_file() else (BIN_DIR / "tela.exe")
    if use_thermal:
        therm = base_worker.with_name(base_worker.stem + "_thermal.exe")
        if therm.is_file():
            return "native_cli", therm
    return "native_cli", base_worker


def _compile_ic(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    from tela_flow.pack_helpers import sanitize_filename_stem

    b, errs = _validate_bundle_input(inputs)
    sampler = str(params.get("sampler") or wf.DEFAULT_IC_SAMPLER)
    if sampler not in wf.IC_STEPS:
        errs.append(f"Неизвестный IC sampler: {sampler}")
    target_size, fmt_errs, fmt_warns = resolve_regenerate_target(params, bundle=b, fallback_size="2688x1152")
    errs.extend(fmt_errs)
    raw_out = str(params.get("out_name") or "").strip()
    if raw_out and any(ch in raw_out for ch in ("/", "\\", ":", "..")):
        errs.append(f"Недопустимое имя выходного файла out_name: {raw_out!r}")
        clean_out = ""
    elif raw_out:
        raw_stem = raw_out[:-4] if raw_out.lower().endswith(".mp4") else raw_out
        clean_out = sanitize_filename_stem(raw_stem, default="")
    else:
        clean_out = ""
    win_frames = int(params.get("window_frames") or wf.WINDOW_FRAMES)
    worker = _resolve_ic_worker(sampler, _use_thermal_from_ctx(ctx))
    ref_count = len(b.get("refs") or []) or int(b.get("refs_count") or 0) if isinstance(b, dict) else 0
    has_refs = ref_count > 0
    features = [
        make_feature("sampler", f"IC {sampler} ({wf.IC_STEPS.get(sampler, 8)} ш.)", "on"),
        make_feature("spark", "Spark: ON (2K)", "on", locked=True),
        make_feature(
            "vae_enc",
            f"FP16 Ref VAE ({ref_count} реф.)" if has_refs else "FP16 Ref VAE (нет рефов)",
            "on" if has_refs else "off",
        ),
        make_feature("cfg", "CFG 1 (Regenerate)", "on", locked=True),
        make_feature("size", target_size, "incompatible" if fmt_errs else "on"),
        make_feature("x2", "X2 / B32: OFF", "off"),
    ]
    effective = {
        "mode": "ic",
        "sampler": sampler,
        "steps": wf.IC_STEPS.get(sampler, 8),
        "size_mode": str(params.get("size_mode") or "auto"),
        "target_size": target_size,
        "window_frames": win_frames,
        "out_name": clean_out,
        "refine_spark": wf.REFINE_SPARK,
        "refine_vae_encode": wf.REFINE_VAE_ENCODE if has_refs else None,
        "cfg": 1,
        "seed": wf.REFINE_SEED,
        "latent_sha256": b.get("latent_sha256", ""),
        "prompt_sha256": b.get("prompt_sha256", ""),
        "ref_hashes": b.get("ref_hashes", []),
    }
    base_models = resolve_base_models_root()
    regen_script = ROOT / "tools" / "open_h3_regenerate.py"
    script_fp = f"{regen_script.stat().st_size}:{regen_script.stat().st_mtime_ns}" if regen_script.is_file() else ""
    worker_fp = f"{worker.parent.name}/{worker.name}:{sha256_file(worker)}" if worker.is_file() else worker.name
    ic_models = [
        *(str(base_models / wf.MODEL_FILES[k]) for k in ("curve_base", "text", "vae", "video_decoder", "audio_vae") if k in wf.MODEL_FILES),
        *(str(wf.IC_FILES[k]) for k in ("ic", "ic_time", "hyperflow", "sharp", "silence") if k in wf.IC_FILES),
    ]
    return {
        "effective": effective,
        "models": ic_models,
        "worker_fingerprint": f"{worker_fp}|script:{script_fp}",
        "outputs_preview": {"video": {"pending": True, "size": target_size}},
        "features": features,
        "warnings": fmt_warns,
        "errors": errs,
    }


def _execute_ic(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    b, errs = _validate_bundle_input(inputs)
    if errs:
        raise FileNotFoundError(errs[0])
    eff = dict(ctx.plan_node["compiled"]["effective"])
    base = resolve_base_models_root()
    v_models = resolve_v_models_root()
    py = resolve_regenerate_python()
    script = ROOT / "tools" / "open_h3_regenerate.py"

    stem = str(eff.get("out_name") or "").strip() or f"{ctx.node_id}_ic_{eff['sampler']}_{ctx.plan_node['cache_key'][:8]}"
    out_mp4 = unique_target_path(ctx.outputs_dir, stem, ".mp4")

    target_size, fmt_errs, _ = resolve_regenerate_target(params, bundle=b, fallback_size="2688x1152")
    if fmt_errs:
        raise ValueError("; ".join(fmt_errs))
    cmd = [
        str(py),
        "-B",
        "-u",
        str(script),
        "--models",
        str(base),
        "--bin",
        str(BIN_DIR),
        "--input",
        str(b["draft_mp4"]),
        "--latent",
        str(b["latent_path"]),
        "--prompt-file",
        str(b["prompt_file"]),
        "--output",
        str(out_mp4),
        "--size",
        target_size,
        "--device",
        str(getattr(ctx, "gpu_device", 0)),
        "--seed",
        str(eff["seed"]),
        "--window-frames",
        str(eff["window_frames"]),
        "--ic-sampler",
        eff["sampler"],
    ]
    for rp in b.get("refs") or []:
        cmd.extend(["--ref", str(rp)])

    env = ctx.make_env(extra={
        "TELA_MODELS": str(v_models),
        "COMFYUI_MODELS": "off",
        "TELA_FLOW_EMBED_MP4": "0",
    })

    def on_line(line: str) -> None:
        m = _WINDOW_STEP_RE.search(line)
        if m:
            ctx.progress(int(m.group(1)), int(m.group(2)), f"IC {eff['sampler']} step {m.group(1)}/{m.group(2)}")

    rc, lines = ctx.run_subprocess(cmd, env=env, cwd=ROOT, on_line=on_line)
    if rc != 0 or not out_mp4.is_file():
        raise RuntimeError(f"Regenerate IC завершился с ошибкой (rc={rc})")

    models_used, timings_ms = parse_tela_log_metrics(lines)
    telemetry = parse_tela_telemetry(lines)
    worker = _resolve_ic_worker(eff["sampler"], _use_thermal_from_ctx(ctx))
    actual_has_refs = bool(b.get("refs") or [])
    return {
        "effective": {
            **eff,
            "target_size": target_size,
            "refine_vae_encode": wf.REFINE_VAE_ENCODE if actual_has_refs else None,
        },
        "launch": {
            "backend": "native_cli",
            "worker": worker.name,
            "worker_sha256": sha256_file(worker) if worker.is_file() else "",
            "argv": cmd,
        },
        "models": models_used or ctx.plan_node["compiled"]["models"],
        "timings_ms": timings_ms,
        "telemetry": telemetry,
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


def _compile_classic(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    from tela_flow.pack_helpers import sanitize_filename_stem

    b, errs = _validate_bundle_input(inputs)
    steps = int(params.get("refine_steps") or wf.DEFAULT_REFINE_STEPS)
    start_sigma = float(params.get("start_sigma") or wf.START_SIGMA)
    spatial_tiles = bool(params.get("spatial_tiles", False))
    win_frames = int(params.get("window_frames") or wf.WINDOW_FRAMES)
    target_size, fmt_errs, fmt_warns = resolve_regenerate_target(params, bundle=b, fallback_size="2688x1152")
    errs.extend(fmt_errs)
    raw_out = str(params.get("out_name") or "").strip()
    if raw_out and any(ch in raw_out for ch in ("/", "\\", ":", "..")):
        errs.append(f"Недопустимое имя выходного файла out_name: {raw_out!r}")
        clean_out = ""
    elif raw_out:
        raw_stem = raw_out[:-4] if raw_out.lower().endswith(".mp4") else raw_out
        clean_out = sanitize_filename_stem(raw_stem, default="")
    else:
        clean_out = ""

    t_first = inputs.get("tail_first") or {}
    t_last = inputs.get("tail_last") or {}
    has_tail = bool(
        (isinstance(t_first, dict) and (t_first.get("path") or t_first.get("pending")))
        or (isinstance(t_last, dict) and (t_last.get("path") or t_last.get("pending")))
    )
    ref_count = len(b.get("refs") or []) or int(b.get("refs_count") or 0) if isinstance(b, dict) else 0
    has_refs = bool(ref_count > 0 or has_tail)
    _, worker = _resolve_classic_worker(spatial_tiles, _use_thermal_from_ctx(ctx))
    features = [
        make_feature("classic", f"Classic {steps} ш. (σ={start_sigma:g})", "on"),
        make_feature("spark", "Spark: ON (2K)", "on", locked=True),
        make_feature("vae_enc", "FP16 Ref VAE" if has_refs else "FP16 Ref VAE (нет рефов)", "on" if has_refs else "off"),
        make_feature("spatial_tiles", "Spatial Tiles: ON" if spatial_tiles else "Spatial Tiles: OFF", "on" if spatial_tiles else "off"),
        make_feature("tails", "Tail-якоря: ON" if has_tail else "Tail-якоря: OFF", "on" if has_tail else "off"),
        make_feature("cfg", "CFG 1 (Regenerate)", "on", locked=True),
        make_feature("size", target_size, "incompatible" if fmt_errs else "on"),
    ]
    effective = {
        "mode": "classic",
        "refine_steps": steps,
        "start_sigma": start_sigma,
        "spatial_tiles": spatial_tiles,
        "size_mode": str(params.get("size_mode") or "auto"),
        "target_size": target_size,
        "window_frames": win_frames,
        "out_name": clean_out,
        "refine_spark": wf.REFINE_SPARK,
        "refine_vae_encode": wf.REFINE_VAE_ENCODE if has_refs else None,
        "cfg": 1,
        "seed": wf.REFINE_SEED,
        "latent_sha256": b.get("latent_sha256", ""),
        "prompt_sha256": b.get("prompt_sha256", ""),
        "ref_hashes": b.get("ref_hashes", []),
        "tail_first_sha256": t_first.get("sha256", "") if isinstance(t_first, dict) else "",
        "tail_last_sha256": t_last.get("sha256", "") if isinstance(t_last, dict) else "",
    }
    base_models = resolve_base_models_root()
    regen_script = ROOT / "tools" / "open_h3_regenerate.py"
    script_fp = f"{regen_script.stat().st_size}:{regen_script.stat().st_mtime_ns}" if regen_script.is_file() else ""
    worker_fp = f"{worker.name}:{sha256_file(worker)}" if worker.is_file() else worker.name
    classic_models = [
        str(base_models / wf.MODEL_FILES[k])
        for k in ("checkpoint", "lora", "curves", "upscaler", "text", "vae", "video_decoder", "audio_vae")
        if k in wf.MODEL_FILES
    ]
    return {
        "effective": effective,
        "models": classic_models,
        "worker_fingerprint": f"{worker_fp}|script:{script_fp}",
        "outputs_preview": {"video": {"pending": True, "size": target_size}},
        "features": features,
        "warnings": fmt_warns,
        "errors": errs,
    }


def _execute_classic(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    b, errs = _validate_bundle_input(inputs)
    if errs:
        raise FileNotFoundError(errs[0])
    eff = dict(ctx.plan_node["compiled"]["effective"])
    base = resolve_base_models_root()
    v_models = resolve_v_models_root()
    py = resolve_regenerate_python()
    script = ROOT / "tools" / "open_h3_regenerate.py"

    stem = str(eff.get("out_name") or "").strip() or f"{ctx.node_id}_classic_{eff['refine_steps']}st_{ctx.plan_node['cache_key'][:8]}"
    out_mp4 = unique_target_path(ctx.outputs_dir, stem, ".mp4")

    target_size, fmt_errs, _ = resolve_regenerate_target(params, bundle=b, fallback_size="2688x1152")
    if fmt_errs:
        raise ValueError("; ".join(fmt_errs))
    cmd = [
        str(py),
        "-B",
        "-u",
        str(script),
        "--models",
        str(base),
        "--bin",
        str(BIN_DIR),
        "--input",
        str(b["draft_mp4"]),
        "--latent",
        str(b["latent_path"]),
        "--prompt-file",
        str(b["prompt_file"]),
        "--output",
        str(out_mp4),
        "--size",
        target_size,
        "--device",
        str(getattr(ctx, "gpu_device", 0)),
        "--seed",
        str(eff["seed"]),
        "--window-frames",
        str(eff["window_frames"]),
        "--start-sigma",
        str(eff["start_sigma"]),
        "--refine-steps",
        str(eff["refine_steps"]),
    ]
    if eff["spatial_tiles"]:
        cmd.append("--spatial-tiles")
    t_first = inputs.get("tail_first") or {}
    t_last = inputs.get("tail_last") or {}
    if isinstance(t_first, dict) and t_first.get("path"):
        cmd.extend(["--tail-first", str(t_first["path"])])
    if isinstance(t_last, dict) and t_last.get("path"):
        cmd.extend(["--tail-last", str(t_last["path"])])
    for rp in b.get("refs") or []:
        cmd.extend(["--ref", str(rp)])

    env = ctx.make_env(extra={
        "TELA_MODELS": str(v_models),
        "COMFYUI_MODELS": "off",
        "TELA_FLOW_EMBED_MP4": "0",
    })

    def on_line(line: str) -> None:
        m = _WINDOW_STEP_RE.search(line)
        if m:
            ctx.progress(int(m.group(1)), int(m.group(2)), f"Classic step {m.group(1)}/{m.group(2)}")

    rc, lines = ctx.run_subprocess(cmd, env=env, cwd=ROOT, on_line=on_line)
    if rc != 0 or not out_mp4.is_file():
        raise RuntimeError(f"Regenerate Classic завершился с ошибкой (rc={rc})")

    models_used, timings_ms = parse_tela_log_metrics(lines)
    telemetry = parse_tela_telemetry(lines)
    backend, worker = _resolve_classic_worker(bool(eff["spatial_tiles"]), _use_thermal_from_ctx(ctx))
    actual_has_refs = bool((b.get("refs") or []) or (isinstance(t_first, dict) and t_first.get("path")) or (isinstance(t_last, dict) and t_last.get("path")))
    return {
        "effective": {
            **eff,
            "target_size": target_size,
            "refine_vae_encode": wf.REFINE_VAE_ENCODE if actual_has_refs else None,
        },
        "launch": {
            "backend": backend,
            "worker": worker.name,
            "worker_sha256": sha256_file(worker) if worker.is_file() else "",
            "argv": cmd,
        },
        "models": models_used or ctx.plan_node["compiled"]["models"],
        "timings_ms": timings_ms,
        "telemetry": telemetry,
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
    pack_id="h3_regenerate",
    name="Open H3 Regenerate 2K (Stage 2)",
    version="1.1.0",
    description="Повышение детализации черновика до 2K через IC (hf8/up3/up4) или Classic (3/4/5 шагов + Tiles + Tail).",
    health_check=_health_check,
    nodes=(
        NodeSpec(
            type_id="h3.regenerate_ic",
            version=1,
            pack_id="h3_regenerate",
            title="Regenerate 2K (IC)",
            category="Генерация видео",
            description="In-Context 2K проход (hf8 по умолчанию, Spark ON, FP16 VAE-энкодер).",
            inputs=(PortSpec("bundle", PORT_DRAFT_BUNDLE, "DraftBundle", required=True),),
            outputs=(PortSpec("video", PORT_VIDEO, "Видео 2K"),),
            widgets=(
                WidgetSpec(
                    "sampler",
                    "select",
                    "IC Семплер",
                    default="hf8",
                    options=(
                        {"value": "hf8", "label": "IC hf8 (8 шагов с σ=1, по умолч.)"},
                        {"value": "up4", "label": "IC up4 (4 шага)"},
                        {"value": "up3", "label": "IC up3 (3 шага)"},
                        {"value": "up3_full", "label": "IC up3 Full"},
                    ),
                ),
                WidgetSpec(
                    "size_mode",
                    "select",
                    "Режим разрешения",
                    default="auto",
                    options=(
                        {"value": "auto", "label": "Авто из DraftBundle"},
                        {"value": "preset", "label": "Пресет пропорций + MP"},
                        {"value": "custom", "label": "Вручную W×H (кратно 32)"},
                    ),
                ),
                WidgetSpec("aspect", "select", "Пропорции (пресет)", default="21:9", options=ASPECT_CHOICES, section="advanced"),
                WidgetSpec("mp", "select", "Целевой мегапиксель", default="auto", options=REFINE_MP_OPTIONS, section="advanced"),
                WidgetSpec("target_size", "size_picker", "Разрешение W×H", default="auto", placeholder="2688x1152"),
                WidgetSpec("window_frames", "int", "Окно (кадров)", default=124, min=39, max=360, step=1, section="advanced"),
                WidgetSpec("out_name", "text", "Имя файла (опц.)", default="", section="advanced"),
            ),
            resource="gpu",
            is_output=True,
            color="#15803d",
            compile=_compile_ic,
            execute=_execute_ic,
        ),
        NodeSpec(
            type_id="h3.regenerate_classic",
            version=1,
            pack_id="h3_regenerate",
            title="Regenerate 2K (Classic)",
            category="Генерация видео",
            description="Классический 2K рефайн (3/4/5 шагов, старт σ, опционально тайлы и Tail-якоря).",
            inputs=(
                PortSpec("bundle", PORT_DRAFT_BUNDLE, "DraftBundle", required=True),
                PortSpec("tail_first", PORT_IMAGE, "Tail Первый кадр"),
                PortSpec("tail_last", PORT_IMAGE, "Tail Последний кадр"),
            ),
            outputs=(PortSpec("video", PORT_VIDEO, "Видео 2K"),),
            widgets=(
                WidgetSpec("refine_steps", "select", "Шаги", default=5, options=(5, 4, 3)),
                WidgetSpec("start_sigma", "select", "Start Sigma", default=0.48, options=(0.48, 0.32, 0.8, 0.909375)),
                WidgetSpec("spatial_tiles", "bool", "Spatial Tiles (меньше VRAM)", default=False),
                WidgetSpec(
                    "size_mode",
                    "select",
                    "Режим разрешения",
                    default="auto",
                    options=(
                        {"value": "auto", "label": "Авто из DraftBundle"},
                        {"value": "preset", "label": "Пресет пропорций + MP"},
                        {"value": "custom", "label": "Вручную W×H (кратно 32)"},
                    ),
                    section="advanced",
                ),
                WidgetSpec("aspect", "select", "Пропорции (пресет)", default="21:9", options=ASPECT_CHOICES, section="advanced"),
                WidgetSpec("mp", "select", "Целевой мегапиксель", default="auto", options=REFINE_MP_OPTIONS, section="advanced"),
                WidgetSpec("target_size", "size_picker", "Разрешение W×H", default="auto", placeholder="2688x1152", section="advanced"),
                WidgetSpec("window_frames", "int", "Окно (кадров)", default=124, min=39, max=360, step=1, section="advanced"),
                WidgetSpec("out_name", "text", "Имя файла (опц.)", default="", section="advanced"),
            ),
            resource="gpu",
            is_output=True,
            color="#047857",
            compile=_compile_classic,
            execute=_execute_classic,
        ),
    ),
)
