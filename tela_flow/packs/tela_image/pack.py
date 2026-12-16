"""Native Tela 0.5.20 H3 Image (`tela.image`) and RefMod Builder (`tela.refmod_build`) packs."""

from __future__ import annotations

import os
from pathlib import Path
import secrets
from typing import Any

from tela_flow.catalog import resolve_catalog_model, scan_catalog
from tela_flow.contracts import (
    NodeSpec,
    PORT_ADAPTERS,
    PORT_ENGINE_CFG,
    PORT_EXPERT,
    PORT_IMAGE,
    PORT_IMAGES,
    PORT_INPAINT,
    PORT_PROMPT,
    PORT_REFMOD,
    PORT_SAMPLER_CFG,
    PackManifest,
    PortSpec,
    WidgetSpec,
    normalize_seed_str,
)
from tela_flow.formats import ASPECT_CHOICES, STILL_MP_OPTIONS, resolve_still_size
from tela_flow.pack_helpers import (
    BIN_DIR,
    ROOT,
    parse_tela_log_metrics,
    parse_tela_telemetry,
    resolve_base_models_root,
    resolve_ref_image_spec_flow,
    resolve_v_models_root,
    sanitize_filename_stem,
    sha256_file,
    unique_target_path,
)
from tela_flow.status import make_feature
from tela_flow.tela_cli_builder import append_subsystem_cli_flags, collect_subsystem_features_and_validate


def _health_check() -> dict[str, Any]:
    missing: list[str] = []
    if not (BIN_DIR / "tela.exe").is_file():
        missing.append(str(BIN_DIR / "tela.exe"))
    cat = scan_catalog()
    has_img_ckpt = any(m["kind"] == "checkpoint" and m.get("role") == "image" and m.get("compatible", True) for m in cat["models"])
    if not has_img_ckpt:
        missing.append("H3 Image checkpoint (minimax-h3-image-int4.safetensors)")
    return {"ok": not missing, "missing": missing, "notes": [f"models={resolve_v_models_root()}"]}


def _resolve_tela_exe(use_thermal: bool) -> Path:
    if use_thermal:
        therm = BIN_DIR / "tela_thermal.exe"
        if therm.is_file():
            return therm
    return BIN_DIR / "tela.exe"


def _resolve_auto_image_ckpt() -> tuple[Path | None, dict[str, Any] | None]:
    cat = scan_catalog()
    cands = [
        m for m in cat["models"]
        if m["kind"] == "checkpoint" and m.get("compatible", True) and m.get("role") in ("image", "ref2va", "any")
    ]
    if not cands:
        return None, None
    best = min(
        cands,
        key=lambda m: (
            0 if m.get("role") == "image" else 1,
            0 if m.get("root") == "v_models" else 1,
            str(m.get("name") or "").lower(),
        ),
    )
    p, meta, err = resolve_catalog_model(best["id"], "image_checkpoint", allow_auto=False, allow_none=False)
    return (p, meta or best) if not err and p else (None, None)


def _compile_image(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    size, errs = resolve_still_size(params)
    steps = int(params.get("steps") or 0)
    raw_cfg = params.get("cfg")
    cfg = 1.0 if raw_cfg is None or raw_cfg == "" else float(raw_cfg)
    seed_str = normalize_seed_str(params.get("seed"), "24107")
    ckpt_arg = str(params.get("checkpoint") or "auto").strip()
    ivae_arg = str(params.get("image_vae") or "auto").strip()
    lora_arg = str(params.get("lora") or "none").strip()
    lora_str = float(params.get("lora_strength") if params.get("lora_strength") is not None else 1.0)
    ref_image_size = str(params.get("ref_image_size") or "comfy_match").strip().lower()

    refs = inputs.get("references") or []
    engine_cfg = inputs.get("engine_cfg")
    sampler_cfg = inputs.get("sampler_cfg")
    adapters = inputs.get("adapters")
    inpaint = inputs.get("inpaint")
    expert = inputs.get("expert")

    if len(refs) > 9:
        errs.append("H3 Image поддерживает не более 9 картинок-референсов (<Picture 1..9>)")
    if steps < 0 or steps > 50:
        errs.append("Шаги для H3 Image должны быть 0..50 (0 = авто/6 шагов PDD)")
    if cfg < 1.0:
        errs.append("CFG должен быть >= 1.0")

    ckpt_path: Path | None = None
    ckpt_meta: dict[str, Any] | None = None
    if ckpt_arg.lower() == "auto":
        ckpt_path, ckpt_meta = _resolve_auto_image_ckpt()
        if ckpt_path is None:
            errs.append("Не найден чекпоинт для H3 Image (minimax-h3-image-int4.safetensors)")
    else:
        ckpt_path, ckpt_meta, ckpt_err = resolve_catalog_model(ckpt_arg, "image_checkpoint", allow_auto=False, allow_none=False)
        if ckpt_err:
            errs.append(ckpt_err)

    ckpt_prec = str((ckpt_meta or {}).get("precision") or "int4").lower()
    ckpt_role = str((ckpt_meta or {}).get("role") or "image").lower()

    ivae_path: Path | None = None
    ivae_meta: dict[str, Any] | None = None
    if ivae_arg.lower() not in ("", "auto", "off"):
        ivae_path, ivae_meta, ivae_err = resolve_catalog_model(ivae_arg, "image_vae", allow_auto=False, allow_none=False)
        if ivae_err:
            errs.append(ivae_err)

    lora_path: Path | None = None
    if lora_arg.lower() not in ("", "none", "auto") and lora_str != 0.0:
        lora_path, l_meta, l_err = resolve_catalog_model(lora_arg, "lora", allow_auto=False, allow_none=True)
        if l_err:
            errs.append(l_err)
        elif ckpt_role == "image" and l_meta and any(tok in str(lora_path or "").lower() for tok in ("fl2v", "ref2v", "pdd_acc", "turbo_v4")):
            errs.append("Нативный чекпоинт H3 Image уже содержит 6-шаговый PDD — нельзя подключать видео-ускоряющую LoRA.")

    has_active_lora = lora_path is not None and lora_str > 0.0
    sub_feats, sub_warns, sub_errs = collect_subsystem_features_and_validate(
        is_image=True,
        ckpt_prec=ckpt_prec,
        use_x2_runner=False,
        has_cnet=False,
        engine_cfg=engine_cfg,
        sampler_cfg=sampler_cfg,
        adapters=adapters,
        inpaint=inpaint,
        expert=expert,
        has_other_loras=has_active_lora,
        total_steps=steps or 6,
        has_fl_frames=False,
    )
    errs.extend(sub_errs)

    eff_refs = []
    for r in refs:
        if isinstance(r, dict) and r.get("abs_path"):
            item_size = str(r.get("ref_size") or "").strip()
            eff_mode = ref_image_size if item_size in ("", "auto") else item_size
            spec, _ = resolve_ref_image_spec_flow(r["abs_path"], eff_mode, len(refs), native_max_flag=True)
            if r.get("prompt_only"):
                spec = f"{spec}:prompt"
            eff_refs.append({"abs_path": r["abs_path"], "sha256": r.get("sha256", ""), "spec": spec})

    vae_visual_refs = any(isinstance(r, dict) and not r.get("prompt_only") for r in refs)
    ckpt_lbl = (ckpt_meta or {}).get("name") or "H3 Image"
    feats = [
        make_feature("checkpoint", f"Image: {Path(str(ckpt_lbl)).stem[:22]}", "auto" if ckpt_arg.lower() == "auto" else "on"),
        make_feature("image_vae", f"ImgVAE: {Path(str(ivae_path)).stem[:16]}" if ivae_path else f"ImgVAE: {ivae_arg}", "on" if ivae_path else ("off" if ivae_arg == "off" else "auto")),
        make_feature("size", size, "incompatible" if any("размер" in e.lower() or "формат" in e.lower() for e in errs) else "on"),
        *sub_feats,
    ]
    exe = _resolve_tela_exe(bool((ctx.get("runtime") or {}).get("use_thermal")))
    effective = {
        "size": size,
        "steps": steps,
        "cfg": cfg,
        "seed": seed_str,
        "checkpoint": str(ckpt_path) if ckpt_path else ckpt_arg,
        "image_vae": str(ivae_path) if ivae_path else ivae_arg,
        "lora": str(lora_path) if has_active_lora else "none",
        "lora_strength": lora_str,
        "ref_specs": eff_refs,
        "vae_enc_fp16": vae_visual_refs,
        "engine_cfg": engine_cfg if isinstance(engine_cfg, dict) else {},
        "sampler_cfg": sampler_cfg if isinstance(sampler_cfg, dict) else {},
        "adapters": adapters if isinstance(adapters, dict) else {},
        "inpaint": inpaint if isinstance(inpaint, dict) else {},
        "expert": expert if isinstance(expert, dict) else {},
    }
    models: list[str] = []
    seen_models: set[str] = set()

    def _add_model(m_val: Any) -> None:
        ms = str(m_val or "").strip()
        if ms and ms.lower() not in ("auto", "off", "none") and ms not in seen_models:
            seen_models.add(ms)
            models.append(ms)

    for m_val in (effective["checkpoint"], effective["image_vae"], effective["lora"]):
        _add_model(m_val)
    ec_d = effective["engine_cfg"]
    ad_d = effective["adapters"]
    _add_model(ec_d.get("text_encoder"))
    for ak in ("codec_path", "dial_path", "dwd_path"):
        _add_model(ad_d.get(ak))
    for rm in ad_d.get("refmods") or ():
        if isinstance(rm, dict):
            _add_model(rm.get("path"))
    return {
        "effective": effective,
        "models": models,
        "worker_fingerprint": f"{exe.name}:{sha256_file(exe)}" if exe.is_file() else exe.name,
        "cacheable": seed_str not in ("-1", "0"),
        "outputs_preview": {"image": {"pending": True, "size": size}},
        "features": feats,
        "warnings": sub_warns,
        "errors": errs,
    }


def _execute_image(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    eff = dict(ctx.plan_node["compiled"]["effective"])
    if str(eff.get("seed", "")).strip() in ("-1", "0"):
        eff["seed"] = str(secrets.randbelow(2_147_483_646) + 1)

    prompt_in = inputs.get("prompt") or {}
    prompt_path = Path(prompt_in.get("path") or "")
    if not prompt_path.is_file():
        prompt_text = str(prompt_in.get("text") or "").strip()
        if not prompt_text:
            raise ValueError("Не передан промт на вход Tela Image")
        prompt_path = ctx.artifacts_dir / f"{ctx.node_id}_prompt.txt"
        prompt_path.write_text(prompt_text + "\n", encoding="utf-8")

    use_thermal = bool(getattr(ctx, "use_thermal", False) or ctx.thermal_env.get("TELA_STUDIO_DUTY_FILE"))
    exe = _resolve_tela_exe(use_thermal)
    v_models = resolve_v_models_root()
    base_models = resolve_base_models_root()
    out_png = unique_target_path(ctx.outputs_dir, f"{ctx.node_id}_img_{eff['size']}_{ctx.plan_node['cache_key'][:8]}", ".png")

    cmd = [
        str(exe),
        "render",
        "--device", str(getattr(ctx, "gpu_device", 0)),
        "--models", str(v_models),
        "--checkpoint", eff["checkpoint"],
        "--size", eff["size"],
        "--frames", "1",
        "--cfg", f"{eff['cfg']:g}",
        "--seed", str(eff["seed"]),
    ]
    if int(eff.get("steps") or 0) > 0:
        cmd.extend(["--steps", str(int(eff["steps"]))])
    if eff.get("image_vae") and str(eff["image_vae"]).lower() != "auto":
        cmd.extend(["--image-vae", eff["image_vae"]])
    if eff.get("lora") and eff["lora"].lower() != "none":
        cmd.extend(["--lora", f"{eff['lora']}:{float(eff.get('lora_strength') or 1.0):g}:branch"])
    else:
        cmd.extend(["--lora", "none"])
    if eff.get("vae_enc_fp16"):
        cmd.extend(["--quant", "vae-video-enc=fp16"])
    for r in eff.get("ref_specs") or []:
        cmd.extend(["--ref", r["spec"]])

    rt_engine_cfg = inputs.get("engine_cfg") if isinstance(inputs.get("engine_cfg"), dict) else eff.get("engine_cfg")
    rt_sampler_cfg = inputs.get("sampler_cfg") if isinstance(inputs.get("sampler_cfg"), dict) else eff.get("sampler_cfg")
    rt_adapters = inputs.get("adapters") if isinstance(inputs.get("adapters"), dict) else eff.get("adapters")
    rt_inpaint = inputs.get("inpaint") if isinstance(inputs.get("inpaint"), dict) else eff.get("inpaint")
    rt_expert = inputs.get("expert") if isinstance(inputs.get("expert"), dict) else eff.get("expert")

    append_subsystem_cli_flags(
        cmd,
        is_image=True,
        has_cnet=False,
        engine_cfg=rt_engine_cfg,
        sampler_cfg=rt_sampler_cfg,
        adapters=rt_adapters,
        inpaint=rt_inpaint,
        expert=rt_expert,
        has_lora_none=(eff.get("lora", "none").lower() == "none"),
        total_steps=int(eff.get("steps") or 6),
    )
    cmd.extend(["--prompt", f"@{prompt_path}", "-o", str(out_png)])

    env = ctx.make_env(extra={
        "TELA_MODELS": str(v_models),
        "COMFYUI_MODELS": str(base_models) if base_models.is_dir() else "off",
        "TELA_OVERWRITE": "0",
    })
    rc, lines = ctx.run_subprocess(cmd, env=env, cwd=ROOT)
    if rc != 0 or not out_png.is_file():
        raise RuntimeError(f"Tela H3 Image завершился с ошибкой (rc={rc})")

    models_used, timings_ms = parse_tela_log_metrics(lines)
    telemetry = parse_tela_telemetry(lines)
    return {
        "effective": eff,
        "launch": {"backend": "tela_0520_image", "worker": exe.name, "worker_sha256": sha256_file(exe) if exe.is_file() else "", "argv": cmd},
        "models": models_used or ctx.plan_node["compiled"]["models"],
        "timings_ms": timings_ms,
        "telemetry": telemetry,
        "outputs": {
            "image": {
                "path": str(out_png),
                "abs_path": str(out_png),
                "name": out_png.name,
                "sha256": sha256_file(out_png),
                "bytes": out_png.stat().st_size,
            }
        },
    }


def _compile_refmod_build(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    refs = inputs.get("references") or []
    mask_in = inputs.get("mask") or {}
    raw_name = str(params.get("name") or "custom_refmod").strip()
    clean_name = sanitize_filename_stem(raw_name, default="custom_refmod")
    concept = str(params.get("concept") or "character").strip().lower()
    desc = str(params.get("description") or "").strip()
    retention = float(params.get("retention") if params.get("retention") is not None else 0.75)
    dtype = str(params.get("dtype") or "bf16").strip().lower()

    errs: list[str] = []
    if not refs:
        errs.append("Подключите минимум 1 картинку-референс (REFERENCES) для сборки RefMod.")
    if concept not in ("character", "object", "scene", "motion", "audio"):
        errs.append(f"Неизвестный concept: {concept}")
    if dtype not in ("bf16", "f16", "f32"):
        errs.append(f"Неподдерживаемый dtype для RefMod: {dtype}")

    out_file = resolve_v_models_root() / "refmods" / f"{clean_name}.safetensors"
    payload = {
        "name": clean_name,
        "path": str(out_file),
        "concept": concept,
        "description": desc,
        "retention": retention,
        "dtype": dtype,
        "strength": 1.0,
        "copies": 1,
        "ref_hashes": [r.get("sha256", "") for r in refs if isinstance(r, dict)],
        "mask_sha256": mask_in.get("sha256", "") if isinstance(mask_in, dict) else "",
    }
    return {
        "effective": payload,
        "outputs_preview": {"refmod": {**payload, "path": "", "predicted_path": str(out_file), "pending": True}},
        "features": [
            make_feature("refmod", f"RefMod: {clean_name}", "on" if not errs else "missing"),
            make_feature("concept", f"{concept} · {dtype.upper()}", "on"),
        ],
        "errors": errs,
    }


def _execute_refmod_build(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    eff = dict(ctx.plan_node["compiled"]["effective"])
    refs = inputs.get("references") or []
    if not refs:
        raise ValueError("Нет референсов для сборки RefMod")
    exe = BIN_DIR / "tela.exe"
    v_models = resolve_v_models_root()
    out_dir = v_models / "refmods"
    out_dir.mkdir(parents=True, exist_ok=True)
    dst = unique_target_path(out_dir, eff["name"], ".safetensors")

    cmd = [
        str(exe),
        "refmod",
        "--models", str(v_models),
        "--device", str(getattr(ctx, "gpu_device", 0)),
        "--name", eff["name"],
        "--concept", eff["concept"],
        "--retention", f"{float(eff['retention']):g}",
        "--dtype", eff["dtype"],
    ]
    if eff.get("description"):
        cmd.extend(["--description", eff["description"]])
    for r in refs:
        if isinstance(r, dict) and r.get("abs_path"):
            cmd.extend(["--ref", r["abs_path"]])
    mask_in = inputs.get("mask") or {}
    if isinstance(mask_in, dict) and (mask_in.get("path") or mask_in.get("abs_path")):
        cmd.extend(["--mask", str(mask_in.get("path") or mask_in.get("abs_path"))])
    cmd.extend(["-o", str(dst)])

    env = ctx.make_env(extra={"TELA_MODELS": str(v_models)})
    rc, _ = ctx.run_subprocess(cmd, env=env, cwd=ROOT)
    if rc != 0 or not dst.is_file():
        raise RuntimeError(f"Сборка RefMod завершилась с ошибкой (rc={rc})")

    scan_catalog(force_refresh=True)
    out_payload = {
        "name": dst.stem,
        "path": str(dst),
        "abs_path": str(dst),
        "sha256": sha256_file(dst),
        "strength": 1.0,
        "copies": 1,
    }
    return {
        "effective": {**eff, "path": str(dst)},
        "launch": {"backend": "tela_0520_refmod", "worker": exe.name, "argv": cmd},
        "outputs": {"refmod": out_payload},
    }


PACK = PackManifest(
    pack_id="tela_image",
    name="Tela H3 Image и RefMod Сборщик",
    version="1.0.0",
    description="Нативная генерация/редактирование изображений (T2I, Inpaint, FaceFix, Ostris/Single-frame VAE) и сборка .safetensors RefMod.",
    health_check=_health_check,
    nodes=(
        NodeSpec(
            type_id="tela.image",
            version=1,
            pack_id="tela_image",
            title="Tela H3 Image (Фото / Inpaint)",
            category="Генерация фото",
            description="Статическая генерация и редактирование через H3 Image / Image VAE (6 шагов PDD по умолчанию).",
            inputs=(
                PortSpec("prompt", PORT_PROMPT, "Промт", required=True),
                PortSpec("references", PORT_IMAGES, "Референсы (<Picture N>)"),
                PortSpec("inpaint", PORT_INPAINT, "Inpaint / FaceFix"),
                PortSpec("engine_cfg", PORT_ENGINE_CFG, "Конфиг движка"),
                PortSpec("sampler_cfg", PORT_SAMPLER_CFG, "Сэмплер / Neg"),
                PortSpec("adapters", PORT_ADAPTERS, "RefMod / Dial / Политика"),
                PortSpec("expert", PORT_EXPERT, "Expert CLI"),
            ),
            outputs=(PortSpec("image", PORT_IMAGE, "Изображение (PNG)"),),
            widgets=(
                WidgetSpec("size_mode", "select", "Режим размера", default="preset", options=(
                    {"value": "preset", "label": "Пресет пропорций + MP"},
                    {"value": "custom", "label": "Вручную W×H (кратно 32)"},
                )),
                WidgetSpec("aspect", "select", "Пропорции", default="9:16", options=ASPECT_CHOICES),
                WidgetSpec("mp", "select", "Мегапиксели", default="2mp", options=STILL_MP_OPTIONS),
                WidgetSpec("custom_size", "size_picker", "Размер W×H", default="1088x1920"),
                WidgetSpec("steps", "int", "Шаги (0 = авто/PDD 6)", default=0, min=0, max=50, step=1),
                WidgetSpec("seed", "seed", "Seed", default="24107"),
                WidgetSpec("checkpoint", "model_select", "Image Checkpoint", default="auto", model_kind="image_checkpoint", section="advanced"),
                WidgetSpec("image_vae", "model_select", "Image VAE", default="auto", model_kind="image_vae", section="advanced"),
                WidgetSpec("cfg", "slider", "CFG", default=1.0, min=1.0, max=10.0, step=0.1, section="advanced"),
                WidgetSpec("lora", "model_select", "Стиль-LoRA (опц.)", default="none", model_kind="lora", section="advanced"),
                WidgetSpec("lora_strength", "slider", "Сила LoRA", default=1.0, min=0.0, max=2.0, step=0.05, section="advanced"),
                WidgetSpec("ref_image_size", "select", "Качество реф-картинок", default="comfy_match", options=(
                    {"value": "comfy_match", "label": "ComfyUI Match (оригинал)"},
                    {"value": "hd_2mp", "label": "HD (2.0 MP)"},
                    {"value": "h3_1_5mp", "label": "H3 1.5 MP"},
                    {"value": "comfy_max", "label": "Max (:max)"},
                ), section="advanced"),
            ),
            resource="gpu",
            is_output=True,
            color="#0284c7",
            compile=_compile_image,
            execute=_execute_image,
        ),
        NodeSpec(
            type_id="tela.refmod_build",
            version=1,
            pack_id="tela_image",
            title="RefMod Builder (Персонаж/Сцена)",
            category="Системы Tela",
            description="Собирает переиспользуемый .safetensors модуль идентичности через `tela refmod`.",
            inputs=(
                PortSpec("references", PORT_IMAGES, "Референсы", required=True),
                PortSpec("mask", PORT_IMAGE, "Маска выделения (опц.)"),
            ),
            outputs=(PortSpec("refmod", PORT_REFMOD, "RefMod модуль"),),
            widgets=(
                WidgetSpec("name", "text", "Имя RefMod", default="character_mod"),
                WidgetSpec("concept", "select", "Тип концепта", default="character", options=("character", "object", "scene", "motion", "audio")),
                WidgetSpec("description", "text", "Описание концепта", default="", placeholder="девушка в куртке..."),
                WidgetSpec("retention", "slider", "Retention (точность)", default=0.75, min=0.1, max=1.0, step=0.05, section="advanced"),
                WidgetSpec("dtype", "select", "Dtype", default="f16", options=("bf16", "f16", "f32"), section="advanced"),
            ),
            resource="gpu",
            color="#0d9488",
            compile=_compile_refmod_build,
            execute=_execute_refmod_build,
        ),
    ),
)
