"""Open H3 Regenerate 2K Stage 2 packs (`h3.regenerate_ic`, `h3.regenerate_classic`)."""

from __future__ import annotations

import os
from pathlib import Path
import re
from types import SimpleNamespace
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
import h3_tessera_refine as tess  # noqa: E402


_WINDOW_STEP_RE = re.compile(r"window_step\s+phase=\w+\s+step=(\d+)/(\d+)")
_TILE_PROGRESS_RE = re.compile(r"\[tessera\]\s+tile\s+(\d+)/(\d+)")
_REF_SIZE_OPTIONS = (
    {"value": "auto", "label": "Из черновика / Max (по умолч.)"},
    {"value": "comfy_max", "label": "Max (до 2048 px)"},
    {"value": "hd_2mp", "label": "HD (2.0 MP)"},
    {"value": "h3_1_5mp", "label": "H3 Стандарт (1.5 MP)"},
    {"value": "comfy_match", "label": "Match (под размер кадра)"},
    {"value": "tela_eco", "label": "Эко (0.92 / 0.5 MP)"},
    {"value": "previz_0_25mp", "label": "Превиз (0.25 MP)"},
)


def _resolve_stage2_ref_sizes(
    params: dict[str, Any], bundle: dict[str, Any], ref_count: int,
) -> tuple[str, str, list[str], list[str]]:
    node_mode = str(params.get("ref_image_size") or "auto").strip().lower() or "auto"
    errs: list[str] = []
    bundle_default = str(bundle.get("ref_image_size") or "").strip() if isinstance(bundle, dict) else ""
    if node_mode == "auto":
        try:
            eff_default = wf.normalize_ref_size(bundle_default, default=wf.DEFAULT_REF_IMAGE_SIZE)
        except ValueError as exc:
            errs.append(str(exc))
            eff_default = wf.DEFAULT_REF_IMAGE_SIZE
        raw_bundle_sizes = list(bundle.get("ref_sizes") or []) if isinstance(bundle, dict) else []
        if ref_count > 0 and len(raw_bundle_sizes) == ref_count:
            eff_sizes: list[str] = []
            for s in raw_bundle_sizes:
                try:
                    eff_sizes.append(wf.normalize_ref_size(s, default=eff_default))
                except ValueError as exc:
                    errs.append(str(exc))
                    eff_sizes.append(eff_default)
        else:
            eff_sizes = [eff_default] * max(0, ref_count)
    else:
        try:
            eff_default = wf.normalize_ref_size(node_mode, default=wf.DEFAULT_REF_IMAGE_SIZE)
        except ValueError as exc:
            errs.append(str(exc))
            eff_default = wf.DEFAULT_REF_IMAGE_SIZE
        eff_sizes = [eff_default] * max(0, ref_count)
    return node_mode, eff_default, eff_sizes, errs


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


def _resolve_tessera_worker(use_thermal: bool) -> Path:
    return tess.resolve_tela_binary(BIN_DIR, use_thermal=use_thermal)


def _validate_out_name(raw_out: Any, errs: list[str]) -> str:
    from tela_flow.pack_helpers import sanitize_filename_stem

    text = str(raw_out or "").strip()
    if not text:
        return ""
    if any(ch in text for ch in ("/", "\\", ":", "..")):
        errs.append(f"Недопустимое имя выходного файла out_name: {text!r}")
        return ""
    stem = text[:-4] if text.lower().endswith(".mp4") else text
    return sanitize_filename_stem(stem, default="")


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
    ref_size_mode, eff_ref_default, eff_ref_sizes, rs_errs = _resolve_stage2_ref_sizes(params, b, ref_count)
    errs.extend(rs_errs)
    features = [
        make_feature("sampler", f"IC {sampler} ({wf.IC_STEPS.get(sampler, 4)} ш.)", "on"),
        make_feature("sharp", f"Sharp LoRA: {'ON' if wf.ic_uses_sharp(sampler) else 'OFF'}", "on" if wf.ic_uses_sharp(sampler) else "off"),
        make_feature("spark", "Spark: ON (2K)", "on", locked=True),
        make_feature(
            "vae_enc",
            f"FP16 Ref VAE ({ref_count} реф.)" if has_refs else "FP16 Ref VAE (нет рефов)",
            "on" if has_refs else "off",
        ),
        make_feature(
            "ref_size",
            f"Рефы: {eff_ref_default}" + (f" (инд.)" if len(set(eff_ref_sizes)) > 1 else ""),
            "on" if has_refs else "off",
        ),
        make_feature("cfg", "CFG 1 (Regenerate)", "on", locked=True),
        make_feature("size", target_size, "incompatible" if fmt_errs else "on"),
        make_feature("x2", "X2 / B32: OFF", "off"),
    ]
    effective = {
        "mode": "ic",
        "sampler": sampler,
        "steps": wf.IC_STEPS.get(sampler, 4),
        "ic_sharp": wf.ic_uses_sharp(sampler),
        "size_mode": str(params.get("size_mode") or "auto"),
        "target_size": target_size,
        "window_frames": win_frames,
        "out_name": clean_out,
        "refine_spark": wf.REFINE_SPARK,
        "refine_vae_encode": wf.REFINE_VAE_ENCODE if has_refs else None,
        "ref_image_size_mode": ref_size_mode,
        "ref_image_size": eff_ref_default,
        "ref_sizes": eff_ref_sizes,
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
    ic_keys = ("curve_base", "text", "vae", "video_decoder", "audio_vae") if sampler == "hf8" else ("upscaler", "curve_base", "text", "vae", "video_decoder", "audio_vae")
    ic_lora_keys = ("ic", "ic_time", "hyperflow", "sharp", "silence") if wf.ic_uses_sharp(sampler) else ("ic", "ic_time", "hyperflow", "silence")
    ic_models = [
        *(str(base_models / wf.MODEL_FILES[k]) for k in ic_keys if k in wf.MODEL_FILES),
        *(str(wf.IC_FILES[k]) for k in ic_lora_keys if k in wf.IC_FILES),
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
    actual_refs = b.get("refs") or []
    _, actual_ref_default, actual_ref_sizes, rs_errs = _resolve_stage2_ref_sizes(params, b, len(actual_refs))
    if rs_errs:
        raise ValueError(rs_errs[0])
    if actual_refs:
        cmd.extend(["--ref-image-size", actual_ref_default])
        for rp, rs in zip(actual_refs, actual_ref_sizes):
            cmd.extend(["--ref", str(rp), "--ref-size", rs])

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
            "ref_image_size": actual_ref_default,
            "ref_sizes": actual_ref_sizes,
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
    ref_size_mode, eff_ref_default, eff_ref_sizes, rs_errs = _resolve_stage2_ref_sizes(params, b, ref_count)
    errs.extend(rs_errs)
    _, worker = _resolve_classic_worker(spatial_tiles, _use_thermal_from_ctx(ctx))
    features = [
        make_feature("classic", f"Classic {steps} ш. (σ={start_sigma:g})", "on"),
        make_feature("spark", "Spark: ON (2K)", "on", locked=True),
        make_feature("vae_enc", "FP16 Ref VAE" if has_refs else "FP16 Ref VAE (нет рефов)", "on" if has_refs else "off"),
        make_feature(
            "ref_size",
            f"Рефы: {eff_ref_default}" + (f" (инд.)" if len(set(eff_ref_sizes)) > 1 else ""),
            "on" if ref_count > 0 else "off",
        ),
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
        "ref_image_size_mode": ref_size_mode,
        "ref_image_size": eff_ref_default,
        "ref_sizes": eff_ref_sizes,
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
    actual_refs = b.get("refs") or []
    _, actual_ref_default, actual_ref_sizes, rs_errs = _resolve_stage2_ref_sizes(params, b, len(actual_refs))
    if rs_errs:
        raise ValueError(rs_errs[0])
    if actual_refs:
        cmd.extend(["--ref-image-size", actual_ref_default])
        for rp, rs in zip(actual_refs, actual_ref_sizes):
            cmd.extend(["--ref", str(rp), "--ref-size", rs])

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
            "ref_image_size": actual_ref_default,
            "ref_sizes": actual_ref_sizes,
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


_TESSERA_RECIPES = (
    "tessera_lms_hq6",
    "tessera_lms",
    "tessera_lms_hq5",
    "taomate_refvsr",
    "tessera_refvsr_hq",
    "tessera_split",
    "regen_std_nosharp",
    "turbo8_nosharp",
)


def _compile_tessera(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    b, errs = _validate_bundle_input(inputs)
    recipe = str(params.get("recipe") or "tessera_lms_hq6").strip()
    if recipe not in _TESSERA_RECIPES:
        errs.append(f"Неизвестный рецепт Tessera: {recipe!r}")
    spatial_tile = str(params.get("spatial_tile") or "high_vram").strip().lower()
    if spatial_tile not in ("high_vram", "low_vram", "custom", "off"):
        errs.append(f"Неизвестный режим spatial_tile: {spatial_tile!r}")
    video_ref_crop = str(params.get("video_ref_crop") or "auto").strip().lower()
    if video_ref_crop not in ("auto", "per_tile", "global", "off"):
        errs.append(f"Неизвестный режим video_ref_crop: {video_ref_crop!r}")
    order = str(params.get("order") or "serpentine").strip().lower()
    if order not in ("serpentine", "raster", "anchor_out"):
        errs.append(f"Неизвестный порядок обхода тайлов order: {order!r}")
    dc_match = str(params.get("dc_match") or "frame").strip().lower()
    if dc_match not in ("frame", "off"):
        errs.append(f"Неизвестный режим dc_match: {dc_match!r}")
    frame_match = str(params.get("frame_match") or "dc_transient").strip().lower()
    if frame_match not in ("dc_transient", "off"):
        errs.append(f"Неизвестный режим frame_match: {frame_match!r}")
    seed_mode = str(params.get("seed_mode") or "global").strip().lower()
    if seed_mode not in ("global", "per_tile"):
        errs.append(f"Неизвестный режим seed_mode: {seed_mode!r}")
    prompt_mode = str(params.get("prompt_mode") or "auto").strip().lower()
    if prompt_mode not in ("auto", "tessera_minimal", "scene", "tile_safe"):
        errs.append(f"Неизвестный режим prompt_mode: {prompt_mode!r}")
    enhance_style = str(params.get("enhance_style") or "author_photo").strip().lower()
    if enhance_style not in tess.ENHANCE_STYLE_PHRASES:
        errs.append(f"Неизвестный стиль enhance_style: {enhance_style!r}")
    audio_mode = str(params.get("audio_mode") or "auto").strip().lower()
    if audio_mode not in tess.AUDIO_MODES:
        errs.append(f"Неизвестный режим audio_mode: {audio_mode!r}")
    tile_ref_filter = str(params.get("tile_ref_filter") or "auto").strip().lower()
    if tile_ref_filter not in ("auto", "on", "off"):
        errs.append(f"Неизвестный режим tile_ref_filter: {tile_ref_filter!r}")
    raw_input_grain = params.get("input_grain")
    input_grain = int(raw_input_grain) if raw_input_grain not in (None, "") else 0
    if not (0 <= input_grain <= 25):
        errs.append(f"input_grain должен быть в диапазоне 0..25: {input_grain}")
    raw_guide_soften = params.get("guide_soften")
    guide_soften = float(raw_guide_soften) if raw_guide_soften not in (None, "") else 0.0
    if not (0.0 <= guide_soften <= 1.0):
        errs.append(f"guide_soften должен быть в диапазоне 0..1: {guide_soften}")
    decode_mode = str(params.get("decode_mode") or "single").strip().lower()
    if decode_mode not in ("single", "tiled"):
        errs.append(f"Неизвестный режим decode_mode: {decode_mode!r}")
    vae_decode = str(params.get("vae_decode") or "auto").strip().lower()
    if vae_decode not in ("auto", "fp16", "int8"):
        errs.append(f"Неизвестный режим vae_decode: {vae_decode!r}")

    context_border = int(params.get("context_border") if params.get("context_border") is not None else 96)
    seam_overlap = int(params.get("seam_overlap") if params.get("seam_overlap") is not None else 96)
    tile_width = int(params.get("tile_width") if params.get("tile_width") is not None else 1024)
    tile_height = int(params.get("tile_height") if params.get("tile_height") is not None else 672)
    hero_min = int(params.get("hero_min") if params.get("hero_min") is not None else 896)
    if hero_min < 0:
        errs.append(f"hero_min не может быть отрицательным: {hero_min}")
    win_frames = int(params.get("window_frames") or wf.WINDOW_FRAMES)
    knots_raw = str(params.get("knots") or "").strip()
    knots_valid = True
    if knots_raw:
        try:
            tess.parse_knots_csv(knots_raw)
        except ValueError as exc:
            errs.append(f"Некорректная сетка σ (knots): {exc}")
            knots_valid = False

    target_size, fmt_errs, fmt_warns = resolve_regenerate_target(params, bundle=b, fallback_size="2688x1152")
    errs.extend(fmt_errs)
    warns = list(fmt_warns)
    clean_out = _validate_out_name(params.get("out_name"), errs)

    tw, th = 2688, 1152
    if not fmt_errs:
        tw, th = map(int, target_size.split("x"))

    hero_rect_raw = str(params.get("hero_rect") or "").strip()
    hero_rect_px: tuple[int, int, int, int] | None = None
    if hero_rect_raw and not fmt_errs:
        try:
            hero_rect_px = tess.hero_floor(tess.parse_hero_rect(hero_rect_raw, tw, th), max(0, hero_min), tw, th)
        except tess.GeometryError as exc:
            errs.append(str(exc))

    hero_mask_in = inputs.get("hero_mask") or {}
    has_hero_mask = bool(isinstance(hero_mask_in, dict) and (hero_mask_in.get("path") or hero_mask_in.get("pending")))
    if isinstance(hero_mask_in, dict) and hero_mask_in.get("path") and not hero_mask_in.get("pending"):
        hm_path = Path(str(hero_mask_in["path"]))
        if not hm_path.is_file():
            errs.append(f"Файл hero_mask не найден: {hm_path}")

    draft_size_str = str((b.get("draft_size") or b.get("size") or "") if isinstance(b, dict) else "").strip()
    try:
        dw, dh = map(int, draft_size_str.lower().split("x")) if "x" in draft_size_str.lower() else (1344, 576)
    except ValueError:
        dw, dh = 1344, 576

    plan: dict[str, Any] | None = None
    if not fmt_errs and spatial_tile in ("high_vram", "low_vram", "custom", "off"):
        try:
            plan = tess.resolve_and_build_plan(
                target_w=tw,
                target_h=th,
                draft_w=dw,
                draft_h=dh,
                spatial_tile=spatial_tile,
                tile_w_px=tile_width,
                tile_h_px=tile_height,
                context_border_px=context_border,
                seam_overlap_px=seam_overlap,
                order=order,
                hero_rect_px=hero_rect_px,
            )
            warns.extend(plan.get("warnings", []))
        except tess.GeometryError as exc:
            errs.append(str(exc))

    ref_count = len(b.get("refs") or []) or int(b.get("refs_count") or 0) if isinstance(b, dict) else 0
    has_refs = ref_count > 0
    ref_size_mode, eff_ref_default, eff_ref_sizes, rs_errs = _resolve_stage2_ref_sizes(params, b, ref_count)
    errs.extend(rs_errs)

    base_models = resolve_base_models_root()
    worker = _resolve_tessera_worker(_use_thermal_from_ctx(ctx))
    tessera_models: list[str] = []
    recipe_label = f"Tessera {recipe}"
    recipe_reason = ""
    vae_dec_label = "VAE: auto"
    is_standalone_refvsr = False
    vlm_ok = tess._has_vlm_grounding_runtime(base_models)
    eff_ref_filter = False
    if recipe in _TESSERA_RECIPES and knots_valid:
        rcfg = tess.resolve_recipe_config(SimpleNamespace(
            recipe=recipe,
            video_ref_crop=video_ref_crop if video_ref_crop in ("auto", "per_tile", "global", "off") else "auto",
            hero_knots="",
            hero_lora=[],
            hero_sampler="",
            model=None,
            sampler=None,
            knots=(knots_raw or None),
            shift=None,
            lora=[],
            spark="auto",
        ))
        is_standalone_refvsr = bool(rcfg.get("standalone_refvsr", False))
        head_k, tail_k = tess.split_knots_head_tail(rcfg["knots"], rcfg["fine_below_sigma"])
        if is_standalone_refvsr:
            recipe_label = f"1 ст. · RefVSR #452 ({rcfg['refvsr_steps']} ш.)"
            recipe_reason = f"Автономный TaoMate-RefVSR r128 FP32 (denoise={rcfg['refvsr_denoise']:g}, Spark OFF, 0 тайловых швов)"
            if tw != 2 * dw or th != 2 * dh:
                warns.append(
                    "TaoMate-RefVSR (#452) может центр-кропить неточные 2× масштабы (~5% на 1344×768→2560×1440); "
                    "для точного 1:1 кадрирования выберите tessera_lms_hq6."
                )
        elif tail_k is not None:
            recipe_label = f"2 ст. · {rcfg['head_sampler']}→{rcfg['sampler']}"
            head_s = ", ".join(f"{x:g}" for x in head_k)
            tail_s = ", ".join(f"{x:g}" for x in tail_k)
            recipe_reason = f"Голова ({head_s}) → хвост ({tail_s}); Spark {'ON' if rcfg['spark'] else 'OFF'}; на окнах >124 к. голова берёт pin"
        else:
            recipe_label = f"1 ст. · {recipe} ({len(rcfg['knots']) - 1} ш.)"
            knot_s = ", ".join(f"{x:g}" for x in rcfg["knots"])
            recipe_reason = f"{rcfg['sampler']}: {knot_s}; Spark {'ON' if rcfg['spark'] else 'OFF'}"
        if not is_standalone_refvsr and rcfg["knots"][0] >= 1.0 - 1e-4 and seed_mode == "global" and (plan is None or plan["count"] > 1):
            warns.append(
                "При старте с σ=1.0 общий шум между тайлами отключается "
                "(чтобы сохранить синхронный шум, задайте knots со стартом < 1, напр. 0.85,0.65,0.4,0.0)."
            )
        tile_cnt_eff = 1 if is_standalone_refvsr else (plan["count"] if plan is not None else 6)
        eff_ref_filter = (
            tess.resolve_tile_ref_filter_active(
                tile_ref_filter, has_runtime=vlm_ok, ref_count=ref_count, tile_count=tile_cnt_eff,
            )
            if tile_ref_filter in ("auto", "on", "off")
            else False
        )
        if tile_ref_filter == "on" and not vlm_ok:
            errs.append("Для tile_ref_filter='on' требуется локальный Qwen3-VL-8B и ComfyUI CUDA Python.")
        if not is_standalone_refvsr and rcfg["knots"][0] >= 0.85 and prompt_mode in ("auto", "scene") and recipe != "tessera_split" and not eff_ref_filter and ref_count > 0 and (plan is None or plan["count"] > 1):
            warns.append(
                "Риск дубликатов (урок 001_robbie_dream): полный промпт сцены на σ≥0.85 с <Picture N> "
                "в пустых тайлах неба/воды может клонировать лишних персонажей/котов. Для общих планов выберите tile_ref_filter='auto'/'on' (и/или prompt_mode='tile_safe')."
            )
        rpaths = tess.resolve_recipe_paths(base_models, rcfg, vae_decode=vae_decode if vae_decode in ("auto", "fp16", "int8") else "auto")
        dec_name = rpaths["video_decoder"].name.lower()
        vae_dec_label = "H3-VAE-MT FP16" if "mt_fp16" in dec_name else ("VAE FP16" if rpaths.get("video_decode_quant") == "fp16" else "VAE INT8")
        req_files: list[Path] = [
            worker,
            rpaths["checkpoint"],
            rpaths["text"],
            rpaths["vae"],
            rpaths["video_decoder"],
            rpaths["audio_vae"],
            rpaths["upscaler"],
            *(lp for lp, _, _ in rpaths["loras"]),
            *(lp for lp, _, _ in rpaths["head_loras"]),
        ]
        for p in dict.fromkeys(req_files):
            tessera_models.append(str(p))
            if not p.is_file():
                errs.append(f"Отсутствует вес/воркер Tessera: {p}")

    plan_label = (
        "1×1 (RefVSR #452)"
        if is_standalone_refvsr
        else (
            f"{plan['cols']}×{plan['rows']} ({plan['count']}t, {plan['tile_w_px']}×{plan['tile_h_px']})"
            if plan is not None else "ошибка сетки"
        )
    )
    eff_vref = video_ref_crop
    if video_ref_crop == "auto" and recipe in _TESSERA_RECIPES:
        eff_vref = str(tess.RECIPES[recipe]["default_video_ref_crop"])

    features = [
        make_feature("recipe", recipe_label, "incompatible" if not knots_valid else "on", reason=recipe_reason),
        make_feature("tile_plan", plan_label, "on" if (is_standalone_refvsr or plan is not None) else "incompatible"),
        make_feature("vae_dec", vae_dec_label, "on"),
        make_feature("vae_enc", f"FP16 Ref VAE ({ref_count} реф.)" if has_refs else "FP16 Ref VAE (нет рефов)", "on" if has_refs else "off"),
        make_feature(
            "ref_size",
            f"Рефы: {eff_ref_default}" + (" (инд.)" if len(set(eff_ref_sizes)) > 1 else ""),
            "on" if has_refs else "off",
        ),
        make_feature("video_ref", f"Видео-реф: {eff_vref}", "on" if eff_vref != "off" else "off"),
        make_feature(
            "tile_ref_filter",
            "Авто-фильтр рефов: ON" if eff_ref_filter else "Авто-фильтр рефов: OFF",
            "missing" if (tile_ref_filter == "on" and not vlm_ok) else ("on" if eff_ref_filter else "off"),
        ),
        make_feature("hero", "Hero: ON" if (hero_rect_px is not None or has_hero_mask) else "Hero: OFF",
                     "on" if (hero_rect_px is not None or has_hero_mask) else "off"),
        make_feature("cfg", "CFG 1 (Regenerate)", "on", locked=True),
        make_feature("size", target_size, "incompatible" if fmt_errs else "on"),
    ]

    effective = {
        "mode": "tessera",
        "recipe": recipe,
        "knots": knots_raw,
        "spatial_tile": spatial_tile,
        "tile_width": tile_width,
        "tile_height": tile_height,
        "context_border": context_border,
        "seam_overlap": seam_overlap,
        "order": order,
        "video_ref_crop": video_ref_crop,
        "hero_rect": hero_rect_raw,
        "hero_min": hero_min,
        "dc_match": dc_match,
        "frame_match": frame_match,
        "seed_mode": seed_mode,
        "prompt_mode": prompt_mode,
        "enhance_style": enhance_style,
        "audio_mode": audio_mode,
        "tile_ref_filter": tile_ref_filter,
        "tile_ref_filter_active": eff_ref_filter,
        "input_grain": input_grain,
        "guide_soften": guide_soften,
        "decode_mode": decode_mode,
        "vae_decode": vae_decode,
        "size_mode": str(params.get("size_mode") or "auto"),
        "target_size": target_size,
        "plan_summary": plan_label,
        "window_frames": win_frames,
        "out_name": clean_out,
        "refine_spark": wf.REFINE_SPARK,
        "refine_vae_encode": wf.REFINE_VAE_ENCODE if has_refs else None,
        "ref_image_size_mode": ref_size_mode,
        "ref_image_size": eff_ref_default,
        "ref_sizes": eff_ref_sizes,
        "cfg": 1,
        "seed": wf.REFINE_SEED,
        "latent_sha256": b.get("latent_sha256", ""),
        "prompt_sha256": b.get("prompt_sha256", ""),
        "ref_hashes": b.get("ref_hashes", []),
        "hero_mask_sha256": hero_mask_in.get("sha256", "") if isinstance(hero_mask_in, dict) else "",
    }
    tess_script = ROOT / "tools" / "h3_tessera_refine.py"
    script_fp = f"{tess_script.stat().st_size}:{tess_script.stat().st_mtime_ns}" if tess_script.is_file() else ""
    worker_fp = f"{worker.name}:{sha256_file(worker)}" if worker.is_file() else worker.name
    return {
        "effective": effective,
        "models": tessera_models,
        "worker_fingerprint": f"{worker_fp}|script:{script_fp}",
        "outputs_preview": {"video": {"pending": True, "size": target_size}},
        "features": features,
        "warnings": warns,
        "errors": errs,
    }


def _execute_tessera(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    b, errs = _validate_bundle_input(inputs)
    if errs:
        raise FileNotFoundError(errs[0])
    eff = dict(ctx.plan_node["compiled"]["effective"])
    base = resolve_base_models_root()
    v_models = resolve_v_models_root()
    py = resolve_regenerate_python()
    script = ROOT / "tools" / "h3_tessera_refine.py"

    stem = str(eff.get("out_name") or "").strip() or f"{ctx.node_id}_{eff['recipe']}_{ctx.plan_node['cache_key'][:8]}"
    out_mp4 = unique_target_path(ctx.outputs_dir, stem, ".mp4")

    target_size, fmt_errs, _ = resolve_regenerate_target(params, bundle=b, fallback_size="2688x1152")
    if fmt_errs:
        raise ValueError("; ".join(fmt_errs))

    cmd = [
        str(py), "-B", "-u", str(script),
        "--models", str(base),
        "--bin", str(BIN_DIR),
        "--input", str(b["draft_mp4"]),
        "--latent", str(b["latent_path"]),
        "--prompt-file", str(b["prompt_file"]),
        "--output", str(out_mp4),
        "--size", target_size,
        "--device", str(getattr(ctx, "gpu_device", 0)),
        "--seed", str(eff["seed"]),
        "--recipe", eff["recipe"],
        "--spatial-tile", eff["spatial_tile"],
        "--tile-width", str(eff["tile_width"]),
        "--tile-height", str(eff["tile_height"]),
        "--context-border", str(eff["context_border"]),
        "--seam-overlap", str(eff["seam_overlap"]),
        "--order", eff["order"],
        "--video-ref-crop", eff["video_ref_crop"],
        "--hero-min", str(eff["hero_min"]),
        "--dc-match", eff["dc_match"],
        "--frame-match", eff["frame_match"],
        "--seed-mode", eff["seed_mode"],
        "--prompt-mode", eff.get("prompt_mode", "auto"),
        "--enhance-style", eff.get("enhance_style", "author_photo"),
        "--audio-mode", eff.get("audio_mode", "auto"),
        "--tile-ref-filter", eff.get("tile_ref_filter", "auto"),
        "--input-grain", str(eff.get("input_grain", 0)),
        "--guide-soften", f"{float(eff.get('guide_soften', 0.0)):g}",
        "--window-frames", str(eff["window_frames"]),
        "--decode-mode", eff["decode_mode"],
        "--vae-decode", eff.get("vae_decode", "auto"),
    ]
    if eff.get("knots"):
        cmd.extend(["--knots", str(eff["knots"])])
    if eff.get("hero_rect"):
        cmd.extend(["--hero-rect", str(eff["hero_rect"])])
    hero_mask = inputs.get("hero_mask") or {}
    if isinstance(hero_mask, dict) and hero_mask.get("path"):
        cmd.extend(["--hero-mask", str(hero_mask["path"])])

    actual_refs = b.get("refs") or []
    _, actual_ref_default, actual_ref_sizes, rs_errs = _resolve_stage2_ref_sizes(params, b, len(actual_refs))
    if rs_errs:
        raise ValueError(rs_errs[0])
    if actual_refs:
        cmd.extend(["--ref-image-size", actual_ref_default])
        for rp, rs in zip(actual_refs, actual_ref_sizes):
            cmd.extend(["--ref", str(rp), "--ref-size", rs])

    env = ctx.make_env(extra={
        "TELA_MODELS": str(v_models),
        "COMFYUI_MODELS": "off",
        "TELA_FLOW_EMBED_MP4": "0",
    })

    def on_line(line: str) -> None:
        mt = _TILE_PROGRESS_RE.search(line)
        if mt:
            ctx.progress(int(mt.group(1)), int(mt.group(2)), f"Tessera tile {mt.group(1)}/{mt.group(2)}")
            return
        mw = _WINDOW_STEP_RE.search(line)
        if mw:
            ctx.progress(int(mw.group(1)), int(mw.group(2)), f"Tessera step {mw.group(1)}/{mw.group(2)}")

    rc, lines = ctx.run_subprocess(cmd, env=env, cwd=ROOT, on_line=on_line)
    if rc != 0 or not out_mp4.is_file():
        raise RuntimeError(f"Tessera Refine завершился с ошибкой (rc={rc})")

    models_used, timings_ms = parse_tela_log_metrics(lines)
    telemetry = parse_tela_telemetry(lines)
    worker = _resolve_tessera_worker(_use_thermal_from_ctx(ctx))
    actual_has_refs = bool(actual_refs or eff.get("video_ref_crop") != "off")
    return {
        "effective": {
            **eff,
            "target_size": target_size,
            "refine_vae_encode": wf.REFINE_VAE_ENCODE if actual_has_refs else None,
            "ref_image_size": actual_ref_default,
            "ref_sizes": actual_ref_sizes,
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


PACK = PackManifest(
    pack_id="h3_regenerate",
    name="Open H3 Regenerate 2K (Stage 2)",
    version="1.2.0",
    description="Повышение детализации черновика до 2K/4K через IC (hf8/up3/up4), Classic или Tessera 2D Tiles.",
    health_check=_health_check,
    nodes=(
        NodeSpec(
            type_id="h3.regenerate_ic",
            version=1,
            pack_id="h3_regenerate",
            title="Regenerate 2K (IC)",
            category="Генерация видео",
            description="In-Context 2K проход (up4 без Sharp по умолчанию, Spark ON, FP16 VAE-энкодер).",
            inputs=(PortSpec("bundle", PORT_DRAFT_BUNDLE, "DraftBundle", required=True),),
            outputs=(PortSpec("video", PORT_VIDEO, "Видео 2K"),),
            widgets=(
                WidgetSpec(
                    "sampler",
                    "select",
                    "IC Семплер",
                    default=wf.DEFAULT_IC_SAMPLER,
                    options=(
                        {"value": "up4_nosharp", "label": "IC up4 без Sharp (4 шага, B2, прежний дефолт)"},
                        {"value": "hf8", "label": "IC hf8 (8 шагов с σ=1)"},
                        {"value": "up4", "label": "IC up4 (4 шага, с Sharp)"},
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
                WidgetSpec(
                    "ref_image_size",
                    "select",
                    "Качество реф-картинок",
                    default="auto",
                    options=_REF_SIZE_OPTIONS,
                    section="advanced",
                    help="auto наследует настройки из DraftBundle или использует Max (до 2048 px).",
                ),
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
                WidgetSpec(
                    "ref_image_size",
                    "select",
                    "Качество реф-картинок",
                    default="auto",
                    options=_REF_SIZE_OPTIONS,
                    section="advanced",
                    help="auto наследует настройки из DraftBundle или использует Max (до 2048 px).",
                ),
                WidgetSpec("out_name", "text", "Имя файла (опц.)", default="", section="advanced"),
            ),
            resource="gpu",
            is_output=True,
            color="#047857",
            compile=_compile_classic,
            execute=_execute_classic,
        ),
        NodeSpec(
            type_id="h3.tessera_refine",
            version=1,
            pack_id="h3_regenerate",
            title="Regenerate 2K/4K (Tessera Tiles)",
            category="Генерация видео",
            description="2D-тайловый рефайн 2K/4K нативного латента через Tela 0.5.20 (без ComfyUI). Переключается между 1-ступенчатым режимом (спокойный, ближе к черновику) и 2-ступенчатым Split (свободный старт ER-SDE + доводка деталей Euler), поддерживает кропы видео-рефа и Hero-окно для лиц.",
            inputs=(
                PortSpec("bundle", PORT_DRAFT_BUNDLE, "DraftBundle", required=True),
                PortSpec("hero_mask", PORT_IMAGE, "Hero Mask (опц.)", accepts=(PORT_VIDEO,)),
            ),
            outputs=(PortSpec("video", PORT_VIDEO, "Видео 2K/4K"),),
            widgets=(
                WidgetSpec(
                    "recipe",
                    "select",
                    "Режим / рецепт Tessera",
                    default="tessera_lms_hq6",
                    options=(
                        {"value": "tessera_lms_hq6", "label": "HQ 5-step · Tessera HQ6 (Euler, 5 ш., σ=0.90→0, seam=96, Spark OFF · по умолч.)"},
                        {"value": "tessera_lms", "label": "1 ступень · Tessera LMS (Euler, 3 ш., σ=0.90→0, Spark OFF, B4p)"},
                        {"value": "taomate_refvsr", "label": "Fast Seamless 2× · TaoMate-RefVSR r128 (#452, 2 ш., без тайлов, 2.5× быстрее)"},
                        {"value": "tessera_lms_hq5", "label": "HQ 5-step · Tessera LMS (Euler, 5 ш., σ=0.75→0, Spark OFF, B4m)"},
                        {"value": "tessera_refvsr_hq", "label": "1 ступень · Tessera RefVSR r128 (тайлы, 3 ш., σ=0.50→0)"},
                        {"value": "tessera_split", "label": "2 ступени · Tessera Split (ER-SDE σ=1→0.7 → Euler σ=0.7→0)"},
                        {"value": "regen_std_nosharp", "label": "1 ступень · Regenerate Std no-sharp (FL2VA, 5 шагов)"},
                        {"value": "turbo8_nosharp", "label": "1 ступень · Turbo 8-step no-sharp (FL2VA, 5 шагов)"},
                    ),
                    help=(
                        "Выбор стратегии рефайна Stage 2:\n"
                        "• HQ 5-step · Tessera HQ6 (по умолчанию, Spark OFF, H3-VAE-MT FP16, seam=96) — 5 шагов Euler (0.90→0.74→0.58→0.40→0.20→0.0): "
                        "лидер качества (реализм +91.5% lap_var, −51.7% сетки 16×16, −45% межсегментного шва; 2D +36.6% lap_var, 0 дубликатов).\n"
                        "• 1 ступень · Tessera LMS (B4p, 3 ш., 0.90→0.65→0.35→0.0) — более быстрый 3-шаговый вариант (fallback B4o: 0.75,0.50,0.25,0.0).\n"
                        "• Fast Seamless 2× · TaoMate-RefVSR r128 (#452, 2 ш., Spark OFF) — в 2.5× быстрее (~20 мин на 360f), 0 тайловых швов; "
                        "для неточных 2× масштабов (1344×768→2560×1440) даёт центр-кроп ~5%, на точном 2.0× — 1:1.\n"
                        "• HQ 5-step · Tessera LMS (B4m, σ=0.75→0) и 2 ступени · Tessera Split (ER-SDE σ=1→0.7 → Euler σ=0.7→0).\n"
                        "• Regenerate Std / Turbo 8-step no-sharp — 5-шаговые рецепты FL2VA без Sharp LoRA поверх 2D-тайлов."
                    ),
                ),
                WidgetSpec(
                    "spatial_tile",
                    "select",
                    "Сетка тайлов",
                    default="high_vram",
                    options=(
                        {"value": "high_vram", "label": "High VRAM (до 1024 px)"},
                        {"value": "low_vram", "label": "Low VRAM (до 768 px)"},
                        {"value": "custom", "label": "Вручную (tile_width × tile_height)"},
                        {"value": "off", "label": "Один тайл (весь кадр)"},
                    ),
                    help="Ограничение размера одного тайла на сетке 32 px. High VRAM (≤1024 px) даёт оптимальную сетку 3×2 на 2K; Low VRAM дробит мельче; Off отключает пространственное деление.",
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
                WidgetSpec(
                    "video_ref_crop",
                    "select",
                    "Видео-реф по тайлам",
                    default="auto",
                    options=(
                        {"value": "auto", "label": "Авто (per_tile для Ref2VA)"},
                        {"value": "per_tile", "label": "Кроп под каждый тайл"},
                        {"value": "global", "label": "Целый черновик для всех тайлов"},
                        {"value": "off", "label": "Без видео-рефа"},
                    ),
                    help="Как передавать исходное черновиковое видео: Авто (включает точный покадровый кроп под каждый тайл для Ref2VA), целый кадр или отключить.",
                ),
                WidgetSpec(
                    "knots",
                    "text",
                    "Сетка σ / knots (опц.)",
                    default="",
                    placeholder="0.85,0.65,0.4,0.0",
                    section="advanced",
                    help="Необязательное переопределение шагов σ через запятую по убыванию (в пределах 0..1). Пусто = график выбранного рецепта. Для Tessera Split старт < 1.0 (напр. 0.85,0.65,0.4,0.0) сохраняет разбиение на 2 фазы (переключение на первом σ ≤ 0.75) и включает общий синхронный шум между тайлами.",
                ),
                WidgetSpec(
                    "context_border",
                    "int",
                    "Контекстный бордюр (px, ×32)",
                    default=96,
                    min=0,
                    max=512,
                    step=32,
                    section="advanced",
                    help="Ширина захвата соседнего контекста вокруг каждого тайла (кратно 32 px). Больше — плавнее стыки, но больше пересечение.",
                ),
                WidgetSpec(
                    "seam_overlap",
                    "int",
                    "Шов overlap-blend (px, ×32)",
                    default=96,
                    min=0,
                    max=256,
                    step=32,
                    section="advanced",
                    help="Ширина полосы взаимного линейного кроссфейда между соседними тайлами в латентном пространстве (кратно 32 px).",
                ),
                WidgetSpec("tile_width", "int", "Ширина тайла (custom, ×32)", default=1024, min=256, max=2048, step=32, section="advanced"),
                WidgetSpec("tile_height", "int", "Высота тайла (custom, ×32)", default=672, min=256, max=2048, step=32, section="advanced"),
                WidgetSpec(
                    "order",
                    "select",
                    "Порядок обхода",
                    default="serpentine",
                    options=(
                        {"value": "serpentine", "label": "Змейка (serpentine)"},
                        {"value": "raster", "label": "Построчно (raster)"},
                        {"value": "anchor_out", "label": "От героя наружу (anchor_out)"},
                    ),
                    section="advanced",
                    help="Порядок обработки тайлов по сетке. «От героя наружу» начинает от центра Hero-области (или центра кадра).",
                ),
                WidgetSpec(
                    "hero_rect",
                    "text",
                    "Hero Rect x0,y0,x1,y1 (опц.)",
                    default="",
                    section="advanced",
                    help="Ручной прямоугольник приоритетного объекта в пикселях целевого кадра (x0,y0,x1,y1). Считается отдельным тайлом без швов на лице.",
                ),
                WidgetSpec(
                    "hero_min",
                    "int",
                    "Мин. сторона Hero (px)",
                    default=896,
                    min=0,
                    max=1536,
                    step=32,
                    section="advanced",
                    help="Минимальный размер стороны Hero-окна (расширяет тесный кроп вокруг лица до рабочей шкалы модели; 0 — отключить).",
                ),
                WidgetSpec(
                    "dc_match",
                    "select",
                    "DC-матчинг тайла",
                    default="frame",
                    options=("frame", "off"),
                    section="advanced",
                    help="Выравнивает среднюю яркость/цвет каждого кадра внутри тайла к апскейл-основе до склейки, убирая ступеньки экспозиции на стыках.",
                ),
                WidgetSpec(
                    "frame_match",
                    "select",
                    "Якорь экспозиции",
                    default="dc_transient",
                    options=("dc_transient", "off"),
                    section="advanced",
                    help="Стабилизирует покадровые скачки яркости (мерцание на длинных окнах), не затирая общий контраст после рефайна.",
                ),
                WidgetSpec(
                    "prompt_mode",
                    "select",
                    "Режим промпта",
                    default="auto",
                    options=(
                        {"value": "auto", "label": "Авто (сцена для LMS / нейтральный для Split)"},
                        {"value": "tile_safe", "label": "Tile-Safe (без клонирования <Picture N> в пустые тайлы)"},
                        {"value": "tessera_minimal", "label": "Нейтральный Tessera (без сюжета)"},
                        {"value": "scene", "label": "Полный промпт сцены (из бандла)"},
                    ),
                    section="advanced",
                    help="Как передавать текст в каждый тайл. Полный сюжетный промпт сцены на высокой σ может рисовать «мини-героев» в пустых углах (коллаж). Нейтральный промпт Tessera просит лишь резко восстановить <Video 1> без добавления лишних объектов (и автоматически убирает <Video 1>, если видео-реф выключен).",
                ),
                WidgetSpec(
                    "enhance_style",
                    "select",
                    "Стиль нейтрального промпта",
                    default="author_photo",
                    options=(
                        {"value": "author_photo", "label": "Авторский · Фотореализм (по умолч.)"},
                        {"value": "cartoon_2d", "label": "2D-мультфильм / Рисовка (без ухода в фото)"},
                        {"value": "stylized_3d", "label": "Стилизованное 3D / CGI"},
                        {"value": "neutral_preserve", "label": "Нейтральный (сохранить исходный стиль)"},
                        {"value": "preserve_dialogue", "label": "Диалоги / Липсинк (беречь закрытые рты)"},
                    ),
                    section="advanced",
                    help="Используется в режиме tessera_minimal вместо жёсткого фотореализма.",
                ),
                WidgetSpec(
                    "audio_mode",
                    "select",
                    "Звук внутри DiT (Tessera/RefVSR)",
                    default="auto",
                    options=(
                        {"value": "auto", "label": "Авто (из черновика, fallback в тишину)"},
                        {"value": "input", "label": "Из входного черновика MP4 (липсинк)"},
                        {"value": "silence", "label": "Тишина (старое поведение)"},
                    ),
                    section="advanced",
                    help="Подаёт реальную аудиодорожку черновика внутрь сэмплинга, чтобы не искажались рты и мимика.",
                ),
                WidgetSpec(
                    "tile_ref_filter",
                    "select",
                    "Фильтр <Picture N> по тайлам",
                    default="auto",
                    options=(
                        {"value": "auto", "label": "Авто — вкл при наличии Qwen3-VL-8B (по умолч.)"},
                        {"value": "on", "label": "Вкл (строгая проверка Qwen3-VL-8B)"},
                        {"value": "off", "label": "Выкл (все <Picture N> в каждый тайл)"},
                    ),
                    section="advanced",
                    help="На старте 2-го прохода Qwen3-VL-8B находит 2D-боксы героев на черновике и не передаёт отсутствующие <Picture N> и их предложения в чужие/фоновые тайлы (защита от клонирования на σ=0.90 и ~5 мин быстрее). Выкл — отправляет все рефы в каждый тайл.",
                ),
                WidgetSpec(
                    "input_grain",
                    "int",
                    "Входной микро-шум (luma)",
                    default=0,
                    min=0,
                    max=25,
                    step=1,
                    section="advanced",
                    help="Лёгкий яркостной (Y) шум перед кропом тайлов (FFmpeg noise c0s; 0=выкл, 6≈std 1.9/255) для стимуляции микрофактуры металла/камня.",
                ),
                WidgetSpec(
                    "guide_soften",
                    "float",
                    "Смягчение ВЧ гида <Video 1> (OpenJutsu Soft)",
                    default=0.0,
                    min=0.0,
                    max=1.0,
                    step=0.05,
                    section="advanced",
                    help="Ослабляет попиксельную привязку к ВЧ-контурам 1× черновика в <Video 1> с сохранением 100% цветов и чёрного неба (0=выкл, 0.75=свобода 2K микродетализации без серой пелены).",
                ),
                WidgetSpec(
                    "seed_mode",
                    "select",
                    "Режим сида",
                    default="global",
                    options=("global", "per_tile"),
                    section="advanced",
                    help="global — единое поле шума на весь кадр (при σ0 < 1, снижает видимость швов); per_tile — независимый сид на каждый тайл.",
                ),
                WidgetSpec("window_frames", "int", "Окно (кадров)", default=124, min=39, max=360, step=1, section="advanced"),
                WidgetSpec(
                    "decode_mode",
                    "select",
                    "Декодер финала",
                    default="single",
                    options=("single", "tiled"),
                    section="advanced",
                    help="single — декодирует собранный 2K-латент за 1 проход; tiled — режет декод на 2 полосы с мягкой сшивкой для 4K или экономии VRAM.",
                ),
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
                    help="H3-VAE-MT FP16 устраняет сетку 16×16 и цветной рингинг (2D: −80.5%, реализм: −58%).",
                ),
                WidgetSpec(
                    "ref_image_size",
                    "select",
                    "Качество реф-картинок",
                    default="auto",
                    options=_REF_SIZE_OPTIONS,
                    section="advanced",
                    help="auto наследует настройки из DraftBundle или использует Max (до 2048 px).",
                ),
                WidgetSpec("out_name", "text", "Имя файла (опц.)", default="", section="advanced"),
            ),
            resource="gpu",
            is_output=True,
            color="#0f766e",
            compile=_compile_tessera,
            execute=_execute_tessera,
        ),
    ),
)
