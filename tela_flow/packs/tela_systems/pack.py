"""Modular Tela 0.5.20 engine configuration, sampler, adapter, inpaint & expert nodes pack (`tela_systems`)."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from tela_flow.catalog import resolve_catalog_model, scan_catalog
from tela_flow.contracts import (
    NodeSpec,
    PORT_ADAPTERS,
    PORT_ENGINE_CFG,
    PORT_EXPERT,
    PORT_IMAGE,
    PORT_INPAINT,
    PORT_REFMOD,
    PORT_SAMPLER_CFG,
    PORT_VIDEO,
    PackManifest,
    PortSpec,
    WidgetSpec,
)
from tela_flow.engine_introspect import inspect_engine, validate_expert_args
from tela_flow.pack_helpers import sha256_file
from tela_flow.status import make_feature


_BUDGET_RE = re.compile(r"^(auto|\d+(?:mb|gb))$", re.IGNORECASE)


def _health_check() -> dict[str, Any]:
    eng = inspect_engine()
    missing = [] if eng.get("workers", {}).get("tela_exe") else ["bin/tela.exe"]
    return {
        "ok": not missing,
        "missing": missing,
        "notes": [f"tela={eng.get('version')} ({len(eng.get('discovered_flags') or [])} flags)"],
    }


def _compile_engine_config(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    errs: list[str] = []
    warnings: list[str] = []

    te_raw = str(params.get("text_encoder") or "auto").strip()
    te_path, te_meta, te_err = resolve_catalog_model(te_raw, "text_encoder", allow_auto=True, allow_none=False)
    if te_err:
        errs.append(te_err)

    avae_raw = str(params.get("audio_vae") or "auto").strip()
    avae_path, _, avae_err = resolve_catalog_model(avae_raw, "audio_vae", allow_auto=True, allow_none=False)
    if avae_err:
        errs.append(avae_err)

    vram_b = str(params.get("vram_budget") or "auto").strip()
    if not _BUDGET_RE.match(vram_b):
        errs.append(f"Некорректный формат vram_budget: {vram_b!r} (ожидается auto, 16gb или 15872mb)")

    sc_mode = str(params.get("step_cache") or "off").strip().lower()
    dit_q = str(params.get("dit_quant") or "auto").strip().lower()
    attn_q = str(params.get("attn_quant") or "auto").strip().lower()
    cg = str(params.get("cuda_graph") or "auto").strip().lower()
    stau = float(params.get("spark_tau")) if params.get("spark_tau") is not None else -1.0
    stopk = float(params.get("spark_topk") or 0.0)
    glim = int(params.get("gpu_limit") or 0)
    if stau != -1.0 and stau <= 0.0:
        errs.append("Spark Tau должен быть > 0 (либо -1 для авто).")
    if stopk >= 1.0:
        errs.append("Spark Top-K должен быть < 1.0 (либо 0 для авто).")
    if 0 < glim < 10 or glim > 100:
        errs.append("GPU Duty % должен быть от 10 до 100 (либо 0 по политике Studio).")

    feats = [
        make_feature(
            "text_enc",
            f"Text: {Path(te_path).stem[:16]}" if te_path else "Text: авто",
            "on" if te_path else "auto",
            reason=str((te_meta or {}).get("reason") or ""),
        ),
        make_feature("step_cache", f"StepCache: {sc_mode}" if sc_mode != "off" else "StepCache: OFF", "on" if sc_mode != "off" else "off"),
        make_feature("quant", f"DiT:{dit_q} Attn:{attn_q}", "on" if (dit_q != "auto" or attn_q != "auto") else "auto"),
        make_feature("cuda_graph", f"CUDA Graph: {cg.upper()}", "on" if cg == "on" else ("off" if cg == "off" else "auto")),
    ]

    cfg = {
        "text_encoder": str(te_path) if te_path else "auto",
        "text_encoder_sha256": sha256_file(te_path) if (te_path and not ctx.get("fast_preview")) else (te_meta or {}).get("fingerprint", ""),
        "audio_vae": str(avae_path) if avae_path else "auto",
        "dit_quant": dit_q,
        "attn_quant": attn_q,
        "text_quant": str(params.get("text_quant") or "auto").lower(),
        "vae_enc_quant": str(params.get("vae_enc_quant") or "auto").lower(),
        "vae_dec_quant": str(params.get("vae_dec_quant") or "auto").lower(),
        "step_cache": sc_mode,
        "step_cache_thresh": float(params.get("step_cache_thresh") or 0.0),
        "cuda_graph": cg,
        "swiglu_quant": str(params.get("swiglu_quant") or "auto").lower(),
        "qkv_chunk": str(params.get("qkv_chunk") or "auto").lower(),
        "preload_codecs": str(params.get("preload_codecs") or "auto").lower(),
        "spark_reblock_reuse": str(params.get("spark_reblock_reuse") or "auto").lower(),
        "spark_tau": float(params.get("spark_tau") if params.get("spark_tau") is not None else -1.0),
        "spark_warmup": float(params.get("spark_warmup") if params.get("spark_warmup") is not None else -1.0),
        "spark_min_rows": int(params.get("spark_min_rows") or 0),
        "spark_topk": float(params.get("spark_topk") or 0.0),
        "vram_budget": vram_b,
        "gpu_limit": int(params.get("gpu_limit") or 0),
        "crf": int(params.get("crf") if params.get("crf") is not None else 16),
        "pix_fmt": str(params.get("pix_fmt") or "yuv420p"),
    }
    return {
        "effective": cfg,
        "models": [m for m in (cfg["text_encoder"], cfg["audio_vae"]) if m != "auto"],
        "outputs_preview": {"engine_cfg": cfg},
        "features": feats,
        "warnings": warnings,
        "errors": errs,
    }


def _exec_engine_config(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    cfg = dict(ctx.plan_node["compiled"]["effective"])
    return {"effective": cfg, "outputs": {"engine_cfg": cfg}}


def _compile_sampler_config(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    errs: list[str] = []
    samp = str(params.get("sampler") or "auto").strip().lower()
    neg = str(params.get("prompt_neg") or "").strip()
    knots = str(params.get("knots") or "").strip()
    shift = str(params.get("shift") or "").strip()
    wf_n = int(params.get("window_frames") or 0)
    wo_n = int(params["window_overlap"]) if params.get("window_overlap") is not None else 39
    blend = str(params.get("window_blend") or "auto").strip().lower()
    rope = str(params.get("window_rope") or "local").strip().lower()
    amode = str(params.get("audio_mode") or "generate").strip().lower()
    arange = str(params.get("audio_range") or "").strip()
    amask = str(params.get("audio_mask") or "").strip()
    pins = str(params.get("pins") or "").strip()
    kf_until = float(params.get("keyframe_until") if params.get("keyframe_until") is not None else 0.9)
    remake = str(params.get("remake") or "off").strip().lower()

    if neg.startswith("@"):
        errs.append("Негативный промт не может начинаться с '@' (локальные пути запрещены).")
    if knots and not re.match(r"^[0-9.,\s]+$", knots):
        errs.append("Knots должен быть CSV из чисел (например, 1.0,0.9,0.5,0.0)")
    if shift and not re.match(r"^\d+(?:\.\d+)?(?:/\d+(?:\.\d+)?)?$", shift):
        errs.append("Shift должен иметь вид `12/3` или числа")
    if arange and not re.match(r"^\d+(?:\.\d+)?(?:s|ms)-\d+(?:\.\d+)?(?:s|ms)$", arange, re.IGNORECASE):
        errs.append("Диапазон аудио должен иметь формат `0.4s-2.8s` или `400ms-2800ms`.")
    if amask and amask.lower() not in ("off", "none") and not re.match(
        r"^\d+(?:\.\d+)?(?:s|ms)-\d+(?:\.\d+)?(?:s|ms)(?:\s*,\s*\d+(?:\.\d+)?(?:s|ms)-\d+(?:\.\d+)?(?:s|ms))*(?::invert)?$",
        amask,
        re.IGNORECASE,
    ):
        errs.append("Маска аудио должна иметь формат `0.4s-1.0s,2.2s-3.0s[:invert]` или `off`.")
    if arange and amask and amask.lower() not in ("off", "none"):
        errs.append("Нельзя одновременно задать диапазон аудио (lock) и маску аудио (`--audio-mask`).")
    if amask and amask.lower() not in ("off", "none") and amode != "forced":
        errs.append("Маска аудио (`--audio-mask`) требует `audio_mode=forced` и входную аудиодорожку.")
    if pins:
        pin_toks = [t.strip().lower() for t in pins.split(",") if t.strip()]
        if not pin_toks or any((t != "none" and not re.match(r"^\d+$", t)) for t in pin_toks):
            errs.append("Keyframe Pins должны содержать целые индексы >= 0 или 'none' (например: 0,none,24).")
    if wf_n > 0 and wo_n >= wf_n:
        errs.append("window_overlap должен быть меньше window_frames")

    feats = [
        make_feature("sampler", f"Sampler: {samp}" if samp != "auto" else "Sampler: авто", "on" if samp != "auto" else "auto"),
        make_feature("neg", "Neg-промт: ON" if neg else "Neg-промт: OFF", "on" if neg else "off"),
        make_feature("windows", f"Окна: {wf_n}f ({rope})" if wf_n > 0 else "1 окно (авто)", "on" if wf_n > 0 else "auto"),
        make_feature("audio", f"Audio: {amode}", "off" if amode == "none" else "on"),
        make_feature("audio_mask", f"AudioMask: {amask}" if amask and amask.lower() not in ("off", "none") else "AudioMask: OFF", "on" if amask and amask.lower() not in ("off", "none") else "off"),
    ]
    cfg = {
        "sampler": samp,
        "prompt_neg": neg,
        "knots": knots,
        "shift": shift,
        "window_frames": wf_n,
        "window_overlap": wo_n,
        "window_blend": blend,
        "window_rope": rope,
        "audio_mode": amode,
        "audio_range": arange,
        "audio_mask": amask,
        "pins": pins,
        "keyframe_until": kf_until,
        "remake": remake,
    }
    return {"effective": cfg, "outputs_preview": {"sampler_cfg": cfg}, "features": feats, "errors": errs}


def _exec_sampler_config(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    cfg = dict(ctx.plan_node["compiled"]["effective"])
    return {"effective": cfg, "outputs": {"sampler_cfg": cfg}}


def _compile_adapters(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    errs: list[str] = []
    warnings: list[str] = []
    eng = inspect_engine()

    rtok = str(params.get("ref_tokens") or "full").strip().lower()
    rdrop = float(params.get("ref_drop") or 0.0)
    pcrg_sig = float(params.get("ref_pcrg_sigma") or 0.0)
    rvlm = str(params.get("ref_vlm_drop") or "auto").strip().lower()
    rcache = str(params.get("ref_cache") or "off").strip().lower()

    codec_path = ""
    codec_error = ""
    if rtok == "codec":
        if not (eng.get("capabilities") or {}).get("codec_gazer", False):
            codec_error = "Движок собран без codec_gazer — режим CodecOPSD недоступен."
        else:
            cp, _, cerr = resolve_catalog_model("codecopsd_minimax_h3_ref2va.safetensors", "codecopsd", allow_auto=False, allow_none=False)
            if cerr or cp is None:
                codec_error = cerr or "Не установлен адаптер codecopsd_minimax_h3_ref2va.safetensors"
            else:
                codec_path = str(cp)
        if codec_error:
            errs.append(codec_error)

    # SelfLift 3D
    sl_on = bool(params.get("selflift_enabled", False))
    sl_val = str(params.get("latent_upscaler") or "auto").strip()
    sl_path = ""
    sl_error = ""
    if sl_on:
        if sl_val.lower() == "auto":
            cat = scan_catalog()
            cands = [m for m in cat["models"] if m["kind"] == "latent_upscaler" and m.get("compatible", True)]
            if cands:
                p, _, e = resolve_catalog_model(cands[0]["id"], "latent_upscaler", allow_auto=False, allow_none=False)
                if e or p is None:
                    sl_error = e or "Не найден файл SelfLift"
                else:
                    sl_path = str(p)
            else:
                sl_error = "Не найден совместимый 3D латентный апскейлер SelfLift в latent_upscale_models/"
        else:
            p, _, e = resolve_catalog_model(sl_val, "latent_upscaler", allow_auto=False, allow_none=False)
            if e or p is None:
                sl_error = e or "Не найден выбранный SelfLift апскейлер"
            else:
                sl_path = str(p)
        if sl_error:
            errs.append(sl_error)

    # RefMod (from widget + multi upstream ports)
    refmods: list[dict[str, Any]] = []
    pending_refmods = 0
    raw_rms = inputs.get("refmod")
    rm_inputs = raw_rms if isinstance(raw_rms, list) else ([raw_rms] if raw_rms else [])
    for upstream_rm in rm_inputs:
        if isinstance(upstream_rm, dict):
            if upstream_rm.get("pending"):
                pending_refmods += 1
            elif upstream_rm.get("path"):
                refmods.append(upstream_rm)
    rm_raw = str(params.get("refmod_model") or "none").strip()
    if rm_raw.lower() not in ("", "none"):
        rm_p, _, rm_err = resolve_catalog_model(rm_raw, "refmod", allow_auto=False, allow_none=True)
        if rm_err:
            errs.append(rm_err)
        elif rm_p is not None:
            refmods.append({
                "source": "widget",
                "path": str(rm_p),
                "strength": float(params["refmod_strength"]) if params.get("refmod_strength") is not None else 1.0,
                "copies": int(params.get("refmod_copies") or 1),
            })

    # Steering Dial
    dial_raw = str(params.get("dial_model") or "none").strip()
    dial_path = ""
    if dial_raw.lower() not in ("", "none"):
        dp, _, derr = resolve_catalog_model(dial_raw, "dial", allow_auto=False, allow_none=True)
        if derr:
            errs.append(derr)
        elif dp is not None:
            dial_path = str(dp)

    # pi-H3 DWD
    dwd_raw = str(params.get("dwd_adapter") or "none").strip()
    dwd_path = ""
    if dwd_raw.lower() not in ("", "none"):
        wp, _, werr = resolve_catalog_model(dwd_raw, "dwd", allow_auto=False, allow_none=True)
        if werr:
            errs.append(werr)
        elif wp is not None:
            dwd_path = str(wp)

    ref_mask = inputs.get("ref_mask") or {}
    ref_mask_path = ""
    ref_mask_pending = bool(isinstance(ref_mask, dict) and ref_mask.get("pending"))
    if isinstance(ref_mask, dict) and not ref_mask_pending:
        ref_mask_path = str(ref_mask.get("path") or ref_mask.get("abs_path") or "")

    feats = [
        make_feature("ref_tokens", f"Ref: {rtok.upper()}", "incompatible" if codec_error else ("on" if rtok != "full" else "off")),
        make_feature("ref_cache", f"DnA: {rcache.upper()}" if rcache != "off" else "DnA: OFF", "on" if rcache != "off" else "off"),
        make_feature("selflift", f"SelfLift ×{float(params['selflift_scale'] if params.get('selflift_scale') is not None else 2.0):g}" if sl_on else "SelfLift: OFF", "incompatible" if (sl_on and sl_error) else ("on" if sl_on else "off")),
    ]
    total_rms = len(refmods) + pending_refmods
    if total_rms:
        feats.append(make_feature("refmod", f"RefMod ({total_rms})", "on"))
    if dial_path:
        feats.append(make_feature("dial", "Dial: ON", "on"))
    if dwd_path:
        feats.append(make_feature("dwd", "pi-H3 DWD: ON", "on"))

    payload = {
        "ref_tokens": rtok,
        "ref_drop": rdrop,
        "ref_pcrg_sigma": pcrg_sig,
        "ref_vlm_drop": rvlm,
        "ref_cache": rcache,
        "ref_mask_path": ref_mask_path,
        "ref_mask_pending": ref_mask_pending,
        "codec_path": codec_path,
        "codec_error": codec_error,
        "selflift_enabled": sl_on,
        "selflift_path": sl_path,
        "selflift_error": sl_error,
        "selflift_split_step": int(params["selflift_split_step"]) if params.get("selflift_split_step") is not None else 6,
        "selflift_scale": float(params["selflift_scale"]) if params.get("selflift_scale") is not None else 2.0,
        "selflift_denoise": float(params["selflift_denoise"]) if params.get("selflift_denoise") is not None else 0.6,
        "refmods": refmods,
        "refmod_pending_count": pending_refmods,
        "dial_path": dial_path,
        "dial_strength": float(params["dial_strength"]) if params.get("dial_strength") is not None else 1.0,
        "dial_hold": bool(params.get("dial_hold", False)),
        "dwd_path": dwd_path,
    }
    used = [m for m in (codec_path, sl_path, dial_path, dwd_path, *(x["path"] for x in refmods)) if m]
    return {"effective": payload, "models": used, "outputs_preview": {"adapters": payload}, "features": feats, "warnings": warnings, "errors": errs}


def _exec_adapters(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    ad = dict(ctx.plan_node["compiled"]["effective"])
    ref_mask = inputs.get("ref_mask")
    if isinstance(ref_mask, dict):
        rm_p = str(ref_mask.get("path") or ref_mask.get("abs_path") or "")
        if not rm_p or not Path(rm_p).is_file():
            raise FileNotFoundError(f"Файл Ref Mask не найден: {rm_p or '<пусто>'}")
        ad["ref_mask_path"] = rm_p
        ad["ref_mask_pending"] = False
    elif ad.get("ref_mask_pending") and not ad.get("ref_mask_path"):
        raise FileNotFoundError("Ref Mask ожидалась от предыдущей ноды, но файл не создан")
    raw_rms = inputs.get("refmod")
    rm_inputs = raw_rms if isinstance(raw_rms, list) else ([raw_rms] if raw_rms else [])
    widget_rms = [r for r in (ad.get("refmods") or []) if isinstance(r, dict) and r.get("source") == "widget"]
    resolved_up: list[dict[str, Any]] = []
    for u_rm in rm_inputs:
        if isinstance(u_rm, dict):
            u_path = str(u_rm.get("path") or u_rm.get("abs_path") or "")
            if not u_path or not Path(u_path).is_file():
                raise FileNotFoundError(f"Файл RefMod не найден: {u_path or '<пусто>'}")
            resolved_up.append({**u_rm, "path": u_path})
    pending_rm_cnt = int(ad.get("refmod_pending_count") or 0)
    if pending_rm_cnt > 0 and len(resolved_up) < pending_rm_cnt:
        raise FileNotFoundError("RefMod ожидался от предыдущей ноды, но файл не создан")
    if resolved_up:
        up_paths = {r["path"] for r in resolved_up}
        ad["refmods"] = [*resolved_up, *(r for r in widget_rms if r.get("path") not in up_paths)]
    ad["refmod_pending_count"] = 0
    return {"effective": ad, "outputs": {"adapters": ad}}


def _compile_inpaint(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    canvas_in = inputs.get("canvas")
    mask_in = inputs.get("mask")
    denoise = float(params["denoise"]) if params.get("denoise") is not None else 0.85
    diff_diff = str(params.get("diff_diffusion") or "auto").strip().lower()
    facefix = bool(params.get("facefix", False))
    errs: list[str] = []

    if not canvas_in:
        errs.append("Подключите Canvas (фото/видео) — Inpaint, Mask и FaceFix требуют Canvas.")
    if mask_in is not None and canvas_in is None:
        errs.append("Маска (--mask) требует подключённый Canvas (--canvas).")
    if facefix and (canvas_in is None or mask_in is None):
        errs.append("FaceFix в Tela 0.5.20 требует одновременного подключения Canvas И Mask.")
    canvas_path = ""
    canvas_pending = False
    if isinstance(canvas_in, dict):
        if canvas_in.get("pending"):
            canvas_pending = True
        else:
            canvas_path = str(canvas_in.get("path") or canvas_in.get("abs_path") or "")
            if not canvas_path or not Path(canvas_path).is_file():
                errs.append("Файл Canvas не найден на диске")
    mask_path = ""
    mask_pending = False
    if isinstance(mask_in, dict):
        if mask_in.get("pending"):
            mask_pending = True
        else:
            mask_path = str(mask_in.get("path") or mask_in.get("abs_path") or "")
            if not mask_path or not Path(mask_path).is_file():
                errs.append("Файл маски не найден на диске")

    feats = [
        make_feature("denoise", f"Denoise: {denoise:g}", "on"),
        make_feature("facefix", "FaceFix: ON" if facefix else "FaceFix: OFF", "incompatible" if (facefix and errs) else ("on" if facefix else "off")),
        make_feature("mask", "Маска: ON" if (mask_in is not None) else "Маска: нет", "on" if (mask_in is not None) else "off"),
    ]
    payload = {
        "pending": canvas_pending,
        "canvas_pending": canvas_pending,
        "mask_pending": mask_pending,
        "canvas_path": canvas_path,
        "mask_path": mask_path,
        "denoise": denoise,
        "diff_diffusion": diff_diff,
        "facefix": facefix,
        "mask_invert": bool(params.get("mask_invert", False)),
        "mask_grow": int(params.get("mask_grow") or 0),
        "mask_feather": int(params.get("mask_feather") or 0),
    }
    return {"effective": payload, "outputs_preview": {"inpaint": payload}, "features": feats, "errors": errs}


def _exec_inpaint(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    inp = dict(ctx.plan_node["compiled"]["effective"])
    c = inputs.get("canvas")
    m = inputs.get("mask")
    if isinstance(c, dict):
        cp = str(c.get("path") or c.get("abs_path") or "")
        if not cp or not Path(cp).is_file():
            raise FileNotFoundError(f"Файл Canvas не найден на диске: {cp or '<пусто>'}")
        inp["canvas_path"] = cp
        inp["canvas_pending"] = False
        inp["pending"] = False
    elif inp.get("canvas_pending") and not inp.get("canvas_path"):
        raise FileNotFoundError("Canvas ожидался от предыдущей ноды, но файл не создан")
    if isinstance(m, dict):
        mp = str(m.get("path") or m.get("abs_path") or "")
        if not mp or not Path(mp).is_file():
            raise FileNotFoundError(f"Файл Mask не найден на диске: {mp or '<пусто>'}")
        inp["mask_path"] = mp
        inp["mask_pending"] = False
    elif inp.get("mask_pending") and not inp.get("mask_path"):
        raise FileNotFoundError("Mask ожидалась от предыдущей ноды, но файл не создан")
    return {"effective": inp, "outputs": {"inpaint": inp}}


def _compile_expert(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    eng = inspect_engine()
    raw = str(params.get("extra_args") or "")
    tokens, warnings, errs = validate_expert_args(raw, discovered_flags=eng.get("discovered_flags") or [])
    unmapped = eng.get("unmapped_flags") or []
    feats = [
        make_feature("engine_ver", f"Tela {eng.get('version')}", "on"),
        make_feature("tokens", f"Флаги: {len(tokens)}" if tokens else "Флаги: пусто", "incompatible" if errs else ("on" if tokens else "off")),
    ]
    if unmapped:
        feats.append(make_feature("future", f"Новых флагов CLI: {len(unmapped)}", "auto", reason=", ".join(unmapped[:8])))
    payload = {"tokens": tokens, "warnings": warnings, "errors": errs, "engine_version": eng.get("version")}
    return {"effective": payload, "outputs_preview": {"expert": payload}, "features": feats, "warnings": warnings, "errors": errs}


def _exec_expert(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    exp = dict(ctx.plan_node["compiled"]["effective"])
    if exp.get("errors"):
        raise ValueError("; ".join(exp["errors"]))
    return {"effective": exp, "outputs": {"expert": exp}}


PACK = PackManifest(
    pack_id="tela_systems",
    name="Подсистемы движка Tela (Engine / Sampler / Adapters / Inpaint)",
    version="1.0.0",
    description="Модульные ноды настройки всех внутренних систем Tela 0.5.20 и автообнаружения новых возможностей движка.",
    health_check=_health_check,
    nodes=(
        NodeSpec(
            type_id="tela.engine_config",
            version=1,
            pack_id="tela_systems",
            title="Движок, Квантизация и Кэш",
            category="Системы Tela",
            description="Text Encoder Qwen3-VL, точность DiT/Attn/VAE, Step Cache (Tea/Taylor/Reuse), Spark tuning, CUDA Graph и VRAM/CRF.",
            inputs=(),
            outputs=(PortSpec("engine_cfg", PORT_ENGINE_CFG, "Конфиг движка"),),
            widgets=(
                WidgetSpec("text_encoder", "model_select", "Text Encoder (Qwen3-VL)", default="auto", model_kind="text_encoder"),
                WidgetSpec("step_cache", "select", "Step Cache (ускорение шагов)", default="off", options=("off", "tea", "taylor", "reuse", "reuse+tea")),
                WidgetSpec("dit_quant", "select", "DiT Quant", default="auto", options=("auto", "int8", "w4a8", "w4a4", "bf16", "nvfp4")),
                WidgetSpec("attn_quant", "select", "Attention Quant", default="auto", options=("auto", "fp8", "int8", "f16", "fp4")),
                WidgetSpec("text_quant", "select", "Text Encoder Quant", default="auto", options=("auto", "int8", "int4", "w4a8", "nvfp4"), section="advanced"),
                WidgetSpec("vae_enc_quant", "select", "VAE Encoder Quant", default="auto", options=("auto", "fp16", "int8"), section="advanced"),
                WidgetSpec("vae_dec_quant", "select", "VAE Decoder Quant", default="auto", options=("auto", "int8", "int8:bf16", "int4"), section="advanced"),
                WidgetSpec("audio_vae", "model_select", "Audio VAE", default="auto", model_kind="audio_vae", section="advanced"),
                WidgetSpec("step_cache_thresh", "float", "Step Cache Порог (0=авто)", default=0.0, min=0.0, max=1.0, step=0.02, section="advanced"),
                WidgetSpec("cuda_graph", "select", "CUDA Graph", default="auto", options=("auto", "on", "off"), section="advanced"),
                WidgetSpec("swiglu_quant", "select", "SwiGLU Quant", default="auto", options=("auto", "on", "off"), section="advanced"),
                WidgetSpec("qkv_chunk", "select", "QKV Chunk", default="auto", options=("auto", "off"), section="advanced"),
                WidgetSpec("preload_codecs", "select", "Preload Codecs", default="auto", options=("auto", "on", "off"), section="advanced"),
                WidgetSpec("spark_tau", "float", "Spark Tau (-1=авто)", default=-1.0, min=-1.0, max=2.0, step=0.05, section="advanced"),
                WidgetSpec("spark_warmup", "float", "Spark Warmup (-1=авто)", default=-1.0, min=-1.0, max=1.0, step=0.05, section="advanced"),
                WidgetSpec("spark_min_rows", "int", "Spark Min Rows (0=авто)", default=0, min=0, max=8192, step=128, section="advanced"),
                WidgetSpec("spark_topk", "float", "Spark Top-K (0=авто, <1)", default=0.0, min=0.0, max=0.99, step=0.05, section="advanced"),
                WidgetSpec("spark_reblock_reuse", "select", "Spark Reblock Reuse", default="auto", options=("auto", "on", "off"), section="advanced"),
                WidgetSpec("vram_budget", "text", "VRAM Budget", default="auto", placeholder="auto / 16gb / 15872mb", section="advanced"),
                WidgetSpec("gpu_limit", "int", "GPU Duty % (0=авто, 10..100)", default=0, min=0, max=100, step=5, section="advanced"),
                WidgetSpec("crf", "int", "H.264 CRF", default=16, min=0, max=51, step=1, section="advanced"),
                WidgetSpec("pix_fmt", "select", "Pixel Format", default="yuv420p", options=("yuv420p", "yuv444p"), section="advanced"),
            ),
            resource="cpu",
            color="#4338ca",
            compile=_compile_engine_config,
            execute=_exec_engine_config,
        ),
        NodeSpec(
            type_id="tela.sampler_config",
            version=1,
            pack_id="tela_systems",
            title="Сэмплер, Окна и Аудио",
            category="Системы Tela",
            description="Выбор любого из 10 сэмплеров Tela, negative prompt, knots/shift, MultiDiffusion окна, аудио-режимы и keyframe pins.",
            inputs=(),
            outputs=(PortSpec("sampler_cfg", PORT_SAMPLER_CFG, "Настройки сэмплера"),),
            widgets=(
                WidgetSpec("sampler", "select", "Sampler", default="auto", options=("auto", "euler", "lcm", "piflow", "res_multistep", "res_2s", "er_sde", "euler_ancestral", "dpmpp_2m", "dpmpp_2m_sde", "dpmpp_3m_sde")),
                WidgetSpec("prompt_neg", "multiline", "Негативный промт", default="", placeholder="Что исключить (опционально)"),
                WidgetSpec("knots", "text", "Sigma Knots (CSV)", default="", placeholder="1.0,0.9,0.5,0.0", section="advanced"),
                WidgetSpec("shift", "text", "Shift (vid/aud)", default="", placeholder="12/3 или 6/6", section="advanced"),
                WidgetSpec("window_frames", "int", "Окно кадров (0=одно окно)", default=0, min=0, max=360, step=1),
                WidgetSpec("window_overlap", "int", "Перекрытие окон", default=39, min=0, max=120, step=1, section="advanced"),
                WidgetSpec("window_blend", "select", "Window Blend", default="auto", options=("auto", "average", "pin", "warmup"), section="advanced"),
                WidgetSpec("window_rope", "select", "Window RoPE", default="local", options=("local", "global"), section="advanced"),
                WidgetSpec("audio_mode", "select", "Аудио режим", default="generate", options=("generate", "forced", "none")),
                WidgetSpec("audio_range", "text", "Диапазон аудио", default="", placeholder="0.4s-2.8s", section="advanced"),
                WidgetSpec("audio_mask", "text", "Маска аудио (перегенерация)", default="", placeholder="0.4s-1.0s,2.2s-3.0s[:invert]", section="advanced"),
                WidgetSpec("pins", "text", "Keyframe Pins", default="", placeholder="0,none,24", section="advanced"),
                WidgetSpec("keyframe_until", "slider", "Keyframe Until", default=0.9, min=0.0, max=1.0, step=0.05, section="advanced"),
                WidgetSpec("remake", "select", "Viggle Remake режим", default="off", options=("off", "on"), section="advanced"),
            ),
            resource="cpu",
            color="#c2410c",
            compile=_compile_sampler_config,
            execute=_exec_sampler_config,
        ),
        NodeSpec(
            type_id="tela.adapters",
            version=1,
            pack_id="tela_systems",
            title="Адаптеры и Политика Рефов (CodecOPSD / DnA / SelfLift)",
            category="Системы Tela",
            description="Подключает CodecOPSD, PCRG, DnA Reference Cache, SelfLift 3D латентный апскейл, RefMod, Steering Dial и pi-H3 DWD.",
            inputs=(
                PortSpec("refmod", PORT_REFMOD, "RefMod (опц.)", multiple=True),
                PortSpec("ref_mask", PORT_IMAGE, "Ref Mask (опц.)"),
            ),
            outputs=(PortSpec("adapters", PORT_ADAPTERS, "Адаптеры и политика"),),
            widgets=(
                WidgetSpec("ref_tokens", "select", "Токены референсов", default="full", options=(
                    {"value": "full", "label": "Full (все токены)"},
                    {"value": "codec", "label": "CodecOPSD (--ref-tokens codec + adapter)"},
                    {"value": "pcrg", "label": "PCRG (адаптивный прунинг)"},
                )),
                WidgetSpec("ref_cache", "select", "DnA Кэш рефов", default="off", options=("off", "auto", "dna")),
                WidgetSpec("selflift_enabled", "bool", "SelfLift 3D латентный апскейл", default=False),
                WidgetSpec("latent_upscaler", "model_select", "Модель SelfLift", default="auto", model_kind="latent_upscaler"),
                WidgetSpec("ref_drop", "slider", "Drop доля (Codec/PCRG)", default=0.0, min=0.0, max=0.9, step=0.05, section="advanced"),
                WidgetSpec("ref_pcrg_sigma", "float", "PCRG Sigma (0=авто)", default=0.0, min=0.0, max=1.0, step=0.05, section="advanced"),
                WidgetSpec("ref_vlm_drop", "select", "VLM Drop", default="auto", options=("auto", "on", "off"), section="advanced"),
                WidgetSpec("selflift_split_step", "int", "SelfLift Split Step (0=xScale+denoise)", default=6, min=0, max=49, step=1, section="advanced"),
                WidgetSpec("selflift_scale", "float", "SelfLift Масштаб", default=2.0, min=1.25, max=4.0, step=0.25, section="advanced"),
                WidgetSpec("selflift_denoise", "slider", "SelfLift Denoise", default=0.6, min=0.05, max=1.0, step=0.05, section="advanced"),
                WidgetSpec("refmod_model", "model_select", "RefMod (файл)", default="none", model_kind="refmod", section="advanced"),
                WidgetSpec("refmod_strength", "slider", "Сила RefMod", default=1.0, min=0.0, max=2.0, step=0.05, section="advanced"),
                WidgetSpec("refmod_copies", "int", "Копии RefMod", default=1, min=1, max=4, step=1, section="advanced"),
                WidgetSpec("dial_model", "model_select", "Steering Dial", default="none", model_kind="dial", section="advanced"),
                WidgetSpec("dial_strength", "slider", "Сила Dial", default=1.0, min=0.0, max=2.0, step=0.05, section="advanced"),
                WidgetSpec("dial_hold", "bool", "Dial :hold", default=False, section="advanced"),
                WidgetSpec("dwd_adapter", "model_select", "pi-H3 DWD адаптер", default="none", model_kind="dwd", section="advanced"),
            ),
            resource="cpu",
            color="#a21caf",
            compile=_compile_adapters,
            execute=_exec_adapters,
        ),
        NodeSpec(
            type_id="tela.inpaint",
            version=1,
            pack_id="tela_systems",
            title="Inpaint, Маска и FaceFix",
            category="Системы Tela",
            description="Редактирование по Canvas+Mask (фото/видео), дифференциальная диффузия и восстановление лиц FaceFix.",
            inputs=(
                PortSpec("canvas", PORT_IMAGE, "Canvas (Фото/Видео)", accepts=(PORT_VIDEO,)),
                PortSpec("mask", PORT_IMAGE, "Маска"),
            ),
            outputs=(PortSpec("inpaint", PORT_INPAINT, "Редактирование / FaceFix"),),
            widgets=(
                WidgetSpec("denoise", "slider", "Denoise", default=0.85, min=0.05, max=1.0, step=0.05),
                WidgetSpec("facefix", "bool", "FaceFix (улучшение лиц)", default=False),
                WidgetSpec("diff_diffusion", "select", "Differential Diffusion", default="auto", options=("auto", "on", "off"), section="advanced"),
                WidgetSpec("mask_invert", "bool", "Инверсия маски", default=False, section="advanced"),
                WidgetSpec("mask_grow", "int", "Расширение маски (px)", default=0, min=0, max=128, step=2, section="advanced"),
                WidgetSpec("mask_feather", "int", "Размытие края (px)", default=0, min=0, max=128, step=2, section="advanced"),
            ),
            resource="cpu",
            color="#be185d",
            compile=_compile_inpaint,
            execute=_exec_inpaint,
        ),
        NodeSpec(
            type_id="tela.expert",
            version=1,
            pack_id="tela_systems",
            title="Expert CLI Флаги (Новые опции)",
            category="Системы Tela",
            description="Безопасная передача новых флагов tela.exe, обнаруженных в системе (с проверкой по --help и без обхода путей).",
            inputs=(),
            outputs=(PortSpec("expert", PORT_EXPERT, "Эксперт-флаги"),),
            widgets=(
                WidgetSpec("extra_args", "multiline", "Доп. аргументы --flag value", default="", placeholder="например, --l2-pin on"),
            ),
            resource="cpu",
            color="#475569",
            compile=_compile_expert,
            execute=_exec_expert,
        ),
    ),
)
