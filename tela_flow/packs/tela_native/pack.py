"""Native Tela 0.5.20 single-pass video generation pack (`tela.video`)."""

from __future__ import annotations

import os
from pathlib import Path
import secrets
import subprocess
from typing import Any

from tela_flow.catalog import resolve_catalog_model, scan_catalog
from tela_flow.contracts import (
    NodeSpec,
    PORT_ADAPTERS,
    PORT_AUDIO,
    PORT_CONTROLNET,
    PORT_ENGINE_CFG,
    PORT_EXPERT,
    PORT_IMAGE,
    PORT_IMAGES,
    PORT_INPAINT,
    PORT_PROMPT,
    PORT_SAMPLER_CFG,
    PORT_VIDEO,
    PORT_VIDEOS,
    PackManifest,
    PortSpec,
    WidgetSpec,
    normalize_seed_str,
)
from tela_flow.formats import ASPECT_CHOICES, NATIVE_MP_OPTIONS, resolve_native_size
from tela_flow.pack_helpers import (
    BIN_DIR,
    ROOT,
    ensure_tools_on_path,
    parse_tela_log_metrics,
    parse_tela_telemetry,
    resolve_base_models_root,
    resolve_ref_image_spec_flow,
    resolve_studio_python,
    resolve_v_models_root,
    sha256_file,
    unique_target_path,
)
from tela_flow.status import make_feature
from tela_flow.tela_cli_builder import append_subsystem_cli_flags, collect_subsystem_features_and_validate


ensure_tools_on_path()


_REF_SIZE_LABELS = {
    "h3_1_5mp": "1.5 MP",
    "comfy_match": "Match",
    "hd_2mp": "2.0 MP",
    "comfy_max": ":max",
    "tela_eco": "0.8 MP",
    "previz_0_25mp": "0.25 MP",
}


def _health_check() -> dict[str, Any]:
    missing = []
    exe = BIN_DIR / "tela.exe"
    if not exe.is_file():
        missing.append(str(exe))
    try:
        cat_models = list((scan_catalog() or {}).get("models") or [])
    except Exception:
        cat_models = []
    has_ckpt = any(m.get("kind") == "checkpoint" and m.get("compatible", True) for m in cat_models)
    if not has_ckpt:
        missing.append("H3 checkpoint (INT8/INT4/BF16 safetensors)")
    return {"ok": not missing, "missing": missing, "notes": [f"models={resolve_v_models_root()}"]}


def _resolve_tela_exe(use_thermal: bool) -> Path:
    if use_thermal:
        therm = BIN_DIR / "tela_thermal.exe"
        if therm.is_file():
            return therm
    return BIN_DIR / "tela.exe"


def _infer_ckpt_precision(path_or_name: str, meta: dict[str, Any] | None) -> str:
    if meta and meta.get("precision") and str(meta["precision"]).lower() != "unknown":
        return str(meta["precision"]).lower()
    low = path_or_name.lower()
    for prec in ("nvfp4", "int4", "fp8", "int8", "bf16", "fp16"):
        if prec in low:
            return prec
    return "auto"


def _format_lora_cli(path_str: str, strength: float, mode: str) -> str:
    mode_l = (mode or "auto").strip().lower()
    if mode_l in ("branch", "fold"):
        return f"{path_str}:{strength:g}:{mode_l}"
    return f"{path_str}:{strength:g}"


def _resolve_auto_checkpoint(*, need_fl2va: bool, need_int8_or_bf16: bool) -> tuple[Path | None, dict[str, Any] | None]:
    cat = scan_catalog()
    candidates = [
        m for m in (cat.get("models") or [])
        if m.get("kind") == "checkpoint" and m.get("compatible", True) and m.get("role") != "image"
    ]
    if need_int8_or_bf16:
        int8_bf16 = [m for m in candidates if str(m.get("precision") or "").lower() in ("int8", "bf16")]
        if int8_bf16:
            candidates = int8_bf16
    if not candidates:
        return None, None
    pref_role = "fl2va" if need_fl2va else "ref2va"
    prec_rank = {"int8": 0, "bf16": 1, "int4": 2, "nvfp4": 3}

    def _score(m: dict[str, Any]) -> tuple[int, int, int, int, str]:
        name_l = str(m.get("name") or m.get("filename") or "").lower()
        is_official = 0 if (name_l.startswith("minimax_h3_") or name_l.startswith("minimax-h3-")) else 1
        role_score = 0 if m.get("role") == pref_role else (1 if m.get("role") in ("ref2va", "fl2va", "any") else 2)
        p_score = prec_rank.get(str(m.get("precision") or "").lower(), 4)
        root_score = 0 if m.get("root") == "v_models" else 1
        return (is_official, role_score, p_score, root_score, name_l)

    best = min(candidates, key=_score)
    p, meta, err = resolve_catalog_model(best["id"], "checkpoint", allow_auto=False, allow_none=False)
    if err or p is None:
        return None, None
    return p, meta or best


def _resolve_auto_lora(ckpt_role: str) -> tuple[Path | None, dict[str, Any] | None]:
    cat = scan_catalog()
    pref_names = (
        ("minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors", "minimax_h3_turbo_v4_step600_ema_fl2va_tela.safetensors")
        if ckpt_role == "fl2va"
        else ("pika_h3_flex_ref2va_v1_bf16.safetensors", "minimax_h3_ref2va_pdd_acc_8step_tela.safetensors")
    )
    loras = [
        m for m in (cat.get("models") or [])
        if m.get("kind") == "lora" and m.get("compatible", True) and m.get("role") not in ("codecopsd", "regenerate_internal")
    ]
    for target_name in pref_names:
        for m in loras:
            if str(m.get("name") or "").lower() == target_name.lower():
                p, meta, err = resolve_catalog_model(m["id"], "lora", allow_auto=False, allow_none=False)
                if not err and p is not None:
                    return p, meta or m
    for m in loras:
        if m.get("role") in (ckpt_role, "any"):
            p, meta, err = resolve_catalog_model(m["id"], "lora", allow_auto=False, allow_none=False)
            if not err and p is not None:
                return p, meta or m
    return None, None


def _expand_lora_cli_specs(
    path: Path | None,
    meta: dict[str, Any] | None,
    strength: float,
    mode: str,
    ckpt_prec: str,
    slot_label: str,
) -> tuple[list[str], list[str], list[str]]:
    """Expand a resolved LoRA (including split overlay / adaln_diff companions) into CLI `--lora` specs."""
    if path is None:
        return [], [], []
    if meta and str(meta.get("role") or "").lower() == "codecopsd":
        return [], [], [f"{slot_label}: CodecOPSD не подключается как обычная LoRA — используйте режим --ref-tokens codec."]
    if strength < 0:
        return [], [], [f"{slot_label}: сила LoRA не может быть отрицательной ({strength:g})."]
    if strength == 0.0:
        return [], [], []

    ov = str((meta or {}).get("overlay_companion") or "").strip()
    ad = str((meta or {}).get("adaln_diff_companion") or "").strip()
    req_fold = bool((meta or {}).get("requires_overlay_fold", False))
    split_ready = bool((meta or {}).get("split_branch_ready", False))
    is_lowbit = ckpt_prec in ("int4", "nvfp4")

    if (ov or req_fold) and is_lowbit:
        if ov and ad:
            return [f"{ad}:1:branch", _format_lora_cli(str(path), strength, "branch")], [ad, str(path)], []
        return [], [], [
            f"{slot_label}: чекпоинт {ckpt_prec.upper()} не поддерживает overlay (:fold) без *_adaln_diff.safetensors — выберите INT8/BF16 чекпоинт."
        ]

    if ov:
        backbone_mode = "fold" if mode == "fold" else "branch"
        return [f"{ov}:1:fold", _format_lora_cli(str(path), strength, backbone_mode)], [ov, str(path)], []

    if req_fold and not split_ready:
        if mode == "branch":
            return [], [], [f"{slot_label}: адаптер {path.name} содержит не-разделённый overlay и работает только в режиме :fold."]
        return [_format_lora_cli(str(path), strength, "fold")], [str(path)], []

    return [_format_lora_cli(str(path), strength, mode)], [str(path)], []


def _strip_video_audio(src: Path, dst: Path) -> Path:
    ffmpeg = BIN_DIR / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    if not ffmpeg.is_file():
        raise RuntimeError(f"Для удаления звука из видео-рефа не найден ffmpeg: {ffmpeg}")
    cmd = [
        str(ffmpeg),
        "-nostdin",
        "-v",
        "error",
        "-n",
        "-i",
        str(src),
        "-an",
        "-c:v",
        "copy",
        str(dst),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0 or not dst.is_file() or dst.stat().st_size == 0:
        raise RuntimeError(f"Не удалось убрать аудио из видео {src.name}: {proc.stderr.strip()}")
    return dst


def _prepare_quarter_guide_video(
    src: Path,
    dst: Path,
    width: int,
    height: int,
    *,
    strip_audio: bool = True,
) -> Path:
    """Scale a previz guide video to W/4 x H/4 (`yuv420p`) for direct 1/4-scale Ref-VAE conditioning."""
    ffmpeg = BIN_DIR / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    if not ffmpeg.is_file():
        raise RuntimeError(f"Для масштабирования 1/4 видео-гайда не найден ffmpeg: {ffmpeg}")
    cmd = [
        str(ffmpeg),
        "-nostdin",
        "-v",
        "error",
        "-n",
        "-i",
        str(src),
        "-vf",
        f"scale={int(width)}:{int(height)}:flags=lanczos",
        "-c:v",
        "libx264",
        "-crf",
        "14",
        "-pix_fmt",
        "yuv420p",
    ]
    if strip_audio:
        cmd.append("-an")
    else:
        cmd.extend(["-c:a", "copy"])
    cmd.append(str(dst))
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0 or not dst.is_file() or dst.stat().st_size == 0:
        raise RuntimeError(f"Не удалось подготовить 1/4 видео-гайд {src.name} ({width}x{height}): {proc.stderr.strip()}")
    return dst


def _compile_native(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    raw_params = ctx.get("raw_params") if isinstance(ctx.get("raw_params"), dict) else params
    aspect = str(params.get("aspect") or "16:9")
    size_mode = str(params.get("size_mode") or "legacy").strip().lower()
    size, errs = resolve_native_size(params, raw_params)

    seconds = float(params.get("seconds") or 5.0)
    frames = max(5, min(362, round(seconds * 24)))
    seed_str = normalize_seed_str(params.get("seed"), "24107")
    steps = int(params.get("steps") or 8)
    raw_cfg = params.get("cfg")
    cfg = 1.0 if raw_cfg is None or raw_cfg == "" else float(raw_cfg)
    spark = str(params.get("spark") or "auto").strip().lower()

    checkpoint = str(params.get("checkpoint") or "auto").strip()
    lora = str(params.get("lora") or "auto").strip()
    raw_ls = params.get("lora_strength")
    lora_strength = 1.0 if (raw_ls is None or raw_ls == "") else float(raw_ls)
    lora_mode = str(params.get("lora_mode") or "auto").strip().lower()

    lora2 = str(params.get("lora2") or "none").strip()
    raw_ls2 = params.get("lora2_strength")
    lora2_strength = 1.0 if (raw_ls2 is None or raw_ls2 == "") else float(raw_ls2)
    lora2_mode = str(params.get("lora2_mode") or "auto").strip().lower()

    video_vae = str(params.get("video_vae") or "native").strip()
    x2_detail_ref = bool(params.get("x2_detail_ref", False))
    ref_image_size = str(params.get("ref_image_size") or "comfy_match").strip().lower()
    ref_video_scale = str(params.get("ref_video_scale") or "auto").strip().lower()
    if ref_video_scale not in ("auto", "quarter_guide"):
        ref_video_scale = "auto"
    use_video_audio = bool(params.get("use_video_audio", True))

    guide_size = ""
    guide_mp_str = ""
    if ref_video_scale == "quarter_guide" and "x" in size.lower():
        sw, sh = (int(p) for p in size.lower().split("x", 1))
        gw = max(16, (sw // 4) // 16 * 16)
        gh = max(16, (sh // 4) // 16 * 16)
        guide_size = f"{gw}x{gh}"
        guide_mp_str = f"{(gw * gh) / 1_048_576:.12g}mp"

    refs = inputs.get("references") or []
    videos = inputs.get("videos") or []
    audio_in = inputs.get("audio")
    control_in = inputs.get("control")
    first_frame = inputs.get("first_frame")
    last_frame = inputs.get("last_frame")
    engine_cfg = inputs.get("engine_cfg")
    sampler_cfg = inputs.get("sampler_cfg")
    adapters = inputs.get("adapters")
    inpaint = inputs.get("inpaint")
    expert = inputs.get("expert")

    if len(refs) > 9:
        errs.append("Tela 0.5.20 поддерживает не более 9 картинок-референсов (<Picture 1..9>)")
    if len(videos) > 16:
        errs.append("Tela 0.5.20 поддерживает не более 16 видео-референсов (<Video 1..16>)")
    if not 1 <= steps <= 50:
        errs.append("Шаги (steps) должны быть от 1 до 50")
    if cfg < 1.0:
        errs.append("CFG должен быть >= 1.0")

    rt = ctx.get("runtime") or {}
    use_thermal = bool(rt["use_thermal"]) if "use_thermal" in rt else bool((os.getenv("TELA_STUDIO_DUTY_FILE") or "").strip())
    exe = _resolve_tela_exe(use_thermal)
    if not exe.is_file():
        errs.append(f"Не найден бинарник tela.exe в {BIN_DIR}")

    warnings: list[str] = []

    cnet_active = isinstance(control_in, dict) and bool(control_in)
    need_fl2va = bool(first_frame or last_frame) and not (refs or videos)

    lora1_active_want = not (lora_mode == "none" or lora.lower() == "none" or lora_strength == 0.0)
    lora2_active_want = not (lora2_mode == "none" or lora2.lower() in ("none", "") or lora2_strength == 0.0)

    ckpt_path: Path | None = None
    ckpt_meta: dict[str, Any] | None = None
    if checkpoint.lower() == "auto":
        need_int8 = (
            cnet_active
            or (lora1_active_want and lora_mode == "fold")
            or (lora2_active_want and lora2_mode == "fold")
            or bool(isinstance(adapters, dict) and adapters.get("dwd_path"))
        )
        ckpt_path, ckpt_meta = _resolve_auto_checkpoint(
            need_fl2va=need_fl2va,
            need_int8_or_bf16=need_int8,
        )
        if ckpt_path is None:
            errs.append("Не найден совместимый чекпоинт MiniMax H3 для автовыбора (checkpoint=auto).")
    else:
        ckpt_path, ckpt_meta, ckpt_err = resolve_catalog_model(checkpoint, "checkpoint", allow_auto=False, allow_none=False)
        if ckpt_err:
            errs.append(ckpt_err)
    ckpt_prec = _infer_ckpt_precision(str(ckpt_path or checkpoint), ckpt_meta)
    ckpt_role = str((ckpt_meta or {}).get("role") or ("fl2va" if need_fl2va else "ref2va")).lower()

    lora1_path: Path | None = None
    lora1_meta: dict[str, Any] | None = None
    lora1_eff_token = lora
    if lora_mode == "none" or lora.lower() == "none" or lora_strength == 0.0:
        lora1_eff_token = "none"
    elif lora.lower() == "auto":
        lora1_path, lora1_meta = _resolve_auto_lora(ckpt_role)
        lora1_eff_token = str(lora1_path) if lora1_path is not None else "auto"
    else:
        lora1_path, lora1_meta, lora1_err = resolve_catalog_model(lora, "lora", allow_auto=False, allow_none=True)
        if lora1_err:
            errs.append(lora1_err)

    lora2_path: Path | None = None
    lora2_meta: dict[str, Any] | None = None
    lora2_eff_token = lora2
    if lora2_mode == "none" or lora2.lower() == "none" or lora2_strength == 0.0:
        lora2_eff_token = "none"
    elif lora2.lower() == "auto":
        lora2_path, lora2_meta = _resolve_auto_lora(ckpt_role)
        lora2_eff_token = str(lora2_path) if lora2_path is not None else "none"
    else:
        lora2_path, lora2_meta, lora2_err = resolve_catalog_model(lora2, "lora", allow_auto=False, allow_none=True)
        if lora2_err:
            errs.append(lora2_err)

    lora_cli_specs: list[str] = []
    lora_used_models: list[str] = []
    if lora1_path is not None:
        s1, m1, e1 = _expand_lora_cli_specs(lora1_path, lora1_meta, lora_strength, lora_mode, ckpt_prec, "LoRA 1")
        lora_cli_specs.extend(s1)
        lora_used_models.extend(m1)
        errs.extend(e1)
        l1_role = str((lora1_meta or {}).get("role") or "any").lower()
        if l1_role in ("fl2va", "ref2va") and ckpt_role in ("fl2va", "ref2va") and l1_role != ckpt_role:
            warnings.append(f"LoRA 1 ({l1_role.upper()}) не совпадает с типом чекпоинта ({ckpt_role.upper()}).")
    elif lora1_eff_token == "none":
        pass
    elif lora_strength < 0:
        errs.append(f"LoRA 1: сила LoRA не может быть отрицательной ({lora_strength:g}).")

    if lora2_path is not None:
        s2, m2, e2 = _expand_lora_cli_specs(lora2_path, lora2_meta, lora2_strength, lora2_mode, ckpt_prec, "LoRA 2")
        lora_cli_specs.extend(s2)
        lora_used_models.extend(m2)
        errs.extend(e2)
        l2_role = str((lora2_meta or {}).get("role") or "any").lower()
        if l2_role in ("fl2va", "ref2va") and ckpt_role in ("fl2va", "ref2va") and l2_role != ckpt_role:
            warnings.append(f"LoRA 2 ({l2_role.upper()}) не совпадает с типом чекпоинта ({ckpt_role.upper()}).")
    elif lora2_strength < 0:
        errs.append(f"LoRA 2: сила LoRA не может быть отрицательной ({lora2_strength:g}).")

    if ckpt_prec in ("int4", "nvfp4") and (
        (lora1_path is not None and lora1_eff_token != "none" and lora_mode == "fold")
        or (lora2_path is not None and lora2_eff_token != "none" and lora2_mode == "fold")
    ):
        msg = f"Чекпоинт {ckpt_prec.upper()} не поддерживает режим :fold для LoRA (выберите :branch или :auto)"
        if msg not in errs:
            errs.append(msg)
    lora_disabled = (lora1_eff_token == "none" and not lora_cli_specs)

    # Video VAE / X2 Detail / HyperVAE vs Native 1x Video VAE
    vae_low = video_vae.lower()
    vae_path: Path | None = None
    vae_meta: dict[str, Any] | None = None
    use_x2_runner = False
    video_vae_decode = ""
    x2_py_ok = True
    b32_unsupported = False
    if vae_low not in ("", "native", "auto"):
        vae_path, vae_meta, vae_err = resolve_catalog_model(video_vae, "video_vae", allow_auto=False, allow_none=False)
        if vae_err:
            errs.append(vae_err)
        elif vae_meta and not vae_meta.get("compatible", True):
            errs.append(str(vae_meta.get("reason") or "Выбранный Video VAE несовместим с воркером"))
        elif vae_meta and vae_meta.get("role") == "x2":
            use_x2_runner = True
            if x2_detail_ref and not vae_meta.get("b32", False):
                b32_unsupported = True
                errs.append(
                    f"Выбранный {vae_meta.get('label') or vae_meta.get('name') or 'X2 VAE'} не содержит тензоры detail_b32 — выключите X2 B32 Ref или выберите MiniMax-H3-X2-Detail-v1.safetensors"
                )
            import h3_regenerate_workflow as wf

            x2_py, x2_comfy = wf.x2_runtime()
            if not x2_py.is_file() or not (x2_comfy / wf.X2_FAST_NODE).is_file():
                x2_py_ok = False
                errs.append(f"Не найдено окружение ComfyUI / X2 runtime: {x2_py}")
        elif vae_path is not None:
            video_vae_decode = str(vae_path)

    if use_x2_runner and (
        any(isinstance(r, dict) and r.get("prompt_only") for r in refs)
        or any(isinstance(v, dict) and v.get("prompt_only") for v in videos)
    ):
        errs.append("Режим X2 / HyperVAE не поддерживает :prompt на референсах (используйте Native VAE)")
    if x2_detail_ref and not use_x2_runner:
        warnings.append("B32 Усиление референсов (X2) игнорируется при выбранном Native 1x VAE — выберите X2 Detail VAE для 2x.")

    # ControlNet Union 2.0 validation
    cnet_pending = bool(cnet_active and control_in.get("pending"))
    cnet_ok = False
    if cnet_active:
        if control_in.get("error"):
            errs.append(str(control_in["error"]))
        if use_x2_runner:
            errs.append("ControlNet Union 2.0 несовместим с X2 Detail / HyperVAE (переключите Video VAE на Native)")
        if ckpt_prec not in ("auto", "int8", "bf16"):
            errs.append(f"ControlNet Union 2.0 требует INT8 или BF16 чекпоинт (текущий: {ckpt_prec.upper()})")
        if not cnet_pending:
            mp = str(control_in.get("model_path") or "")
            sp = str(control_in.get("media_path") or "")
            if not mp or not Path(mp).is_file():
                errs.append(f"Не найден файл ControlNet: {mp or '<пусто>'}")
            if not sp or not Path(sp).is_file():
                errs.append(f"Не найден медиафайл для ControlNet: {sp or '<пусто>'}")
            c_strength = float(control_in.get("strength", 0.0))
            c_start = float(control_in.get("start", control_in.get("start_percent", 0.0)))
            c_end = float(control_in.get("end", control_in.get("end_percent", 0.75)))
            if c_strength < 0 or not (0.0 <= c_start < c_end <= 1.0):
                errs.append("ControlNet требует strength >= 0 и 0 <= start < end <= 1")
            cnet_ok = not any("ControlNet" in e for e in errs)
        else:
            cnet_ok = not use_x2_runner and ckpt_prec in ("auto", "int8", "bf16")

    has_visual_refs = (
        any(isinstance(r, dict) and not r.get("prompt_only") for r in refs)
        or any(isinstance(v, dict) and not v.get("prompt_only") for v in videos)
        or bool(first_frame or last_frame or cnet_active)
    )
    sub_feats, sub_warns, sub_errs = collect_subsystem_features_and_validate(
        is_image=False,
        ckpt_prec=ckpt_prec,
        use_x2_runner=use_x2_runner,
        has_cnet=cnet_active,
        engine_cfg=engine_cfg,
        sampler_cfg=sampler_cfg,
        adapters=adapters,
        inpaint=inpaint,
        expert=expert,
        has_other_loras=bool(lora_cli_specs),
        total_steps=steps,
        has_fl_frames=bool(first_frame or last_frame),
    )
    warnings.extend(sub_warns)
    errs.extend(sub_errs)

    # Feature chips
    ckpt_label = (ckpt_meta.get("label") or ckpt_meta.get("name") or ckpt_meta.get("filename")) if ckpt_meta else ("Авто (нет)" if checkpoint.lower() == "auto" else Path(checkpoint).name)
    features_list: list[dict[str, Any]] = [
        make_feature("checkpoint", f"Ckpt: {ckpt_label}", "auto" if checkpoint.lower() == "auto" else "on"),
        make_feature(
            "spark",
            f"Spark: {spark.upper()}",
            "on" if spark == "on" else ("off" if spark == "off" else "auto"),
        ),
        make_feature(
            "vae_enc",
            "FP16 Ref VAE" if has_visual_refs else "FP16 Ref VAE (нет рефов)",
            "on" if has_visual_refs else "off",
        ),
        make_feature("size", size, "incompatible" if any("размер" in e.lower() or "кратно" in e.lower() for e in errs) else "on"),
    ]

    if lora1_eff_token == "none":
        features_list.append(make_feature("lora", "LoRA 1: OFF", "off"))
    elif lora.lower() == "auto" and lora1_path is None:
        features_list.append(make_feature("lora", f"LoRA 1: авто · {lora_strength:g}", "auto"))
    else:
        l_name = Path(str(lora1_path or lora)).stem[:24]
        l1_bad = bool(
            (lora1_meta and str(lora1_meta.get("role") or "").lower() == "codecopsd")
            or (ckpt_prec in ("int4", "nvfp4") and lora_mode == "fold" and not (lora1_meta or {}).get("adaln_diff_companion"))
        )
        features_list.append(make_feature(
            "lora",
            f"LoRA 1: {l_name} · {lora_strength:g} ({lora_mode})",
            "incompatible" if l1_bad else ("auto" if lora.lower() == "auto" else "on"),
            reason=" + ".join(Path(x).name for x in lora_used_models) if lora_used_models else "",
        ))

    if lora2_eff_token not in ("", "none", "auto") and lora2_strength > 0.0:
        l2_name = Path(str(lora2_path or lora2)).stem[:20]
        l2_bad = bool(
            (lora2_meta and str(lora2_meta.get("role") or "").lower() == "codecopsd")
            or (ckpt_prec in ("int4", "nvfp4") and lora2_mode == "fold" and not (lora2_meta or {}).get("adaln_diff_companion"))
        )
        features_list.append(make_feature(
            "lora2",
            f"LoRA 2: {l2_name} · {lora2_strength:g} ({lora2_mode})",
            "incompatible" if l2_bad else "on",
        ))

    if vae_low in ("", "native", "auto"):
        features_list.append(make_feature("video_vae", "VAE: Native", "off"))
    elif vae_meta and not vae_meta.get("compatible", True):
        features_list.append(make_feature("video_vae", "VAE: несовм.", "incompatible", reason=str(vae_meta.get("reason") or "")))
    elif vae_meta and vae_meta.get("role") == "video":
        features_list.append(make_feature("video_vae", f"VAE: {vae_meta.get('label') or vae_meta.get('name')}", "on"))
    elif vae_meta and vae_meta.get("experimental"):
        features_list.append(make_feature(
            "video_vae",
            f"HyperVAE (экспер.{' + B32' if x2_detail_ref else ''})",
            "incompatible" if b32_unsupported else ("auto" if x2_py_ok else "missing"),
            reason="Выбранный HyperVAE не содержит detail_b32 — выключите X2 B32 Ref" if b32_unsupported else "Экспериментальный 2x декодер HyperVAE (без B32)",
        ))
    else:
        features_list.append(make_feature(
            "video_vae",
            f"X2 Detail{' + B32' if x2_detail_ref else ''}",
            "incompatible" if b32_unsupported else ("on" if x2_py_ok else "missing"),
        ))

    if cnet_active:
        raw_c_name = str(control_in.get("model_name") or "Union 2.0")
        c_label = "Union 2.0 INT8" if "controlnet_union_2.0" in raw_c_name.lower() else raw_c_name.replace(".safetensors", "")[:24]
        features_list.append(make_feature(
            "controlnet",
            f"ControlNet: {c_label} · {float(control_in.get('strength', 0.8)):g}",
            "on" if cnet_ok else "incompatible",
            reason=f"{raw_c_name} — автоматически ставятся --step-cache off --ref-cache off --reuse off",
        ))
    else:
        features_list.append(make_feature("controlnet", "ControlNet: OFF", "off"))

    features_list.extend(sub_feats)

    ref_mode_label = _REF_SIZE_LABELS.get(ref_image_size, ref_image_size)
    parts_summary = []
    if refs:
        parts_summary.append(f"{len(refs)} рис. ({ref_mode_label})")
    if videos:
        parts_summary.append(f"{len(videos)} вид.")
    if audio_in:
        parts_summary.append("1 ауд.")
    features_list.append(make_feature(
        "refs",
        "Рефы: " + ", ".join(parts_summary) if parts_summary else "Рефы: нет (T2VA)",
        "on" if parts_summary else "off",
    ))
    n_vid_po = sum(1 for v in videos if isinstance(v, dict) and v.get("prompt_only"))
    has_direct_videos = any(isinstance(v, dict) and not v.get("prompt_only") for v in videos)
    if n_vid_po:
        features_list.append(make_feature(
            "video_prompt_only",
            f"Видео :prompt ({n_vid_po})",
            "on",
            reason="Видео-референс поступает только в энкодер Qwen3-VL без переноса геометрии",
        ))
    if ref_video_scale == "quarter_guide" and guide_size:
        features_list.append(make_feature(
            "video_guide",
            f"Гайд 1/4: {guide_size}",
            "on" if has_direct_videos else "auto",
            reason=f"Прямой Ref-VAE видео-гайд (:{guide_mp_str}) без ControlNet",
        ))

    if ref_image_size == "comfy_match" and refs:
        warnings.append("Режим ComfyUI Match передаёт исходные картинки без ресайза — на 4K+ изображениях растёт VRAM.")

    # Resolve reference CLI preview specs & cache hashes
    eff_refs = []
    for r in refs:
        if isinstance(r, dict) and r.get("abs_path"):
            item_size = str(r.get("ref_size") or "").strip()
            eff_mode = ref_image_size if item_size in ("", "auto") else item_size
            spec, _ = resolve_ref_image_spec_flow(
                r["abs_path"],
                eff_mode,
                len(refs),
                native_max_flag=not use_x2_runner,
            )
            if r.get("prompt_only"):
                spec = f"{spec}:prompt"
            eff_refs.append({
                "abs_path": r["abs_path"],
                "sha256": r.get("sha256", ""),
                "spec": spec,
                "ref_size": item_size or "auto",
                "prompt_only": bool(r.get("prompt_only", False)),
            })

    effective = {
        "size_mode": size_mode,
        "aspect": aspect,
        "size": size,
        "output_size": (
            f"{int(size.split('x')[0]) * 2}x{int(size.split('x')[1]) * 2}"
            if use_x2_runner and "x" in size
            else size
        ),
        "frames": frames,
        "seed": seed_str,
        "steps": steps,
        "cfg": cfg,
        "spark": spark,
        "checkpoint": str(ckpt_path) if ckpt_path else checkpoint,
        "checkpoint_precision": ckpt_prec,
        "lora": str(lora1_path) if lora1_path else lora1_eff_token,
        "lora_strength": lora_strength,
        "lora_mode": lora_mode,
        "lora2": str(lora2_path) if lora2_path else lora2_eff_token,
        "lora2_strength": lora2_strength,
        "lora2_mode": lora2_mode,
        "lora_cli_specs": lora_cli_specs,
        "lora_disabled": lora_disabled,
        "video_vae": str(vae_path) if vae_path else video_vae,
        "video_vae_decode": video_vae_decode,
        "use_x2_runner": use_x2_runner,
        "x2_detail_ref": x2_detail_ref,
        "ref_image_size": ref_image_size,
        "ref_video_scale": ref_video_scale,
        "ref_video_guide_size": guide_size,
        "ref_video_guide_mp": guide_mp_str,
        "use_video_audio": use_video_audio,
        "vae_enc_quant": "fp16" if has_visual_refs else "auto",
        "ref_specs": eff_refs,
        "video_hashes": [v.get("sha256", "") for v in videos if isinstance(v, dict)],
        "video_prompt_only": [bool(v.get("prompt_only", False)) for v in videos if isinstance(v, dict)],
        "audio_sha256": audio_in.get("sha256", "") if isinstance(audio_in, dict) else "",
        "first_frame_sha256": first_frame.get("sha256", "") if isinstance(first_frame, dict) else "",
        "last_frame_sha256": last_frame.get("sha256", "") if isinstance(last_frame, dict) else "",
        "controlnet": {
            "model_path": str(control_in.get("model_path") or ""),
            "media_path": str(control_in.get("media_path") or ""),
            "media_sha256": str(control_in.get("media_sha256") or ""),
            "strength": float(control_in.get("strength", 0.8)),
            "start": float(control_in.get("start", control_in.get("start_percent", 0.0))),
            "end": float(control_in.get("end", control_in.get("end_percent", 0.75))),
        } if cnet_active else None,
        "engine_cfg": engine_cfg if isinstance(engine_cfg, dict) else {},
        "sampler_cfg": sampler_cfg if isinstance(sampler_cfg, dict) else {},
        "adapters": adapters if isinstance(adapters, dict) else {},
        "inpaint": inpaint if isinstance(inpaint, dict) else {},
        "expert": expert if isinstance(expert, dict) else {},
    }
    sub_models: list[str] = []
    if isinstance(engine_cfg, dict):
        for k in ("text_encoder", "audio_vae"):
            if engine_cfg.get(k) and str(engine_cfg[k]).lower() != "auto":
                sub_models.append(str(engine_cfg[k]))
    if isinstance(adapters, dict):
        for k in ("codec_path", "selflift_path", "dial_path", "dwd_path"):
            if adapters.get(k):
                sub_models.append(str(adapters[k]))
        for rm in adapters.get("refmods") or ():
            if isinstance(rm, dict) and rm.get("path"):
                sub_models.append(str(rm["path"]))
    used_models = list(dict.fromkeys(
        m for m in (
            effective["checkpoint"],
            *lora_used_models,
            effective["video_vae"],
            (control_in.get("model_path") if cnet_active else ""),
            *sub_models,
        )
        if m and m.lower() not in ("auto", "none", "native")
    ))
    return {
        "effective": effective,
        "models": used_models,
        "worker_fingerprint": (
            f"{exe.name}:{sha256_file(exe)}" + (f"|x2:{effective['video_vae']}" if use_x2_runner else "")
            if exe.is_file()
            else exe.name
        ),
        "cacheable": seed_str not in ("-1", "0"),
        "outputs_preview": {"video": {"pending": True, "size": effective["output_size"]}},
        "features": features_list,
        "warnings": warnings,
        "errors": errs,
    }


def _execute_native(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    eff = dict(ctx.plan_node["compiled"]["effective"])
    if str(eff.get("seed", "")).strip() in ("-1", "0"):
        eff["seed"] = str(secrets.randbelow(2_147_483_646) + 1)

    prompt_in = inputs.get("prompt") or {}
    prompt_path = Path(prompt_in.get("path") or "")
    if not prompt_path.is_file():
        prompt_text = str(prompt_in.get("text") or "").strip()
        if not prompt_text:
            raise ValueError("Не передан промт на вход Tela Native")
        prompt_path = ctx.artifacts_dir / f"{ctx.node_id}_prompt.txt"
        prompt_path.write_text(prompt_text + "\n", encoding="utf-8")

    use_thermal = bool(getattr(ctx, "use_thermal", False) or ctx.thermal_env.get("TELA_STUDIO_DUTY_FILE"))
    exe = _resolve_tela_exe(use_thermal)
    v_models = resolve_v_models_root()
    base_models = resolve_base_models_root()
    out_mp4 = unique_target_path(
        ctx.outputs_dir,
        f"{ctx.node_id}_tela_{eff['output_size']}_{ctx.plan_node['cache_key'][:8]}",
        ".mp4",
    )

    rt_engine_cfg = inputs.get("engine_cfg") if isinstance(inputs.get("engine_cfg"), dict) else eff.get("engine_cfg")
    rt_sampler_cfg = inputs.get("sampler_cfg") if isinstance(inputs.get("sampler_cfg"), dict) else eff.get("sampler_cfg")
    rt_adapters = inputs.get("adapters") if isinstance(inputs.get("adapters"), dict) else eff.get("adapters")
    rt_inpaint = inputs.get("inpaint") if isinstance(inputs.get("inpaint"), dict) else eff.get("inpaint")
    rt_expert = inputs.get("expert") if isinstance(inputs.get("expert"), dict) else eff.get("expert")

    sc_eff = rt_sampler_cfg or {}
    audio_flag_val = str(sc_eff.get("audio_mode") or "generate").strip().lower()
    if audio_flag_val not in ("generate", "forced", "none"):
        audio_flag_val = "generate"
    has_prompt_only_video = any(isinstance(v, dict) and v.get("prompt_only") for v in (inputs.get("videos") or []))
    if audio_flag_val == "forced" and (not eff.get("use_video_audio", True) or has_prompt_only_video):
        audio_flag_val = "generate"

    cmd = [
        str(exe),
        "render",
        "--device",
        str(getattr(ctx, "gpu_device", 0)),
        "--models",
        str(v_models),
        "--size",
        eff["size"],
        "--frames",
        str(eff["frames"]),
        "--steps",
        str(eff["steps"]),
        "--cfg",
        f"{eff['cfg']:g}",
        "--seed",
        str(eff["seed"]),
        "--audio",
        audio_flag_val,
    ]
    ckpt = str(eff.get("checkpoint") or "auto")
    if ckpt.lower() != "auto":
        cmd.extend(["--checkpoint", ckpt])

    # Repeatable --lora entries (expanded companions + custom auto strength)
    lora_specs = list(eff.get("lora_cli_specs") or [])
    if lora_specs:
        for spec in lora_specs:
            cmd.extend(["--lora", spec])
    elif eff.get("lora_disabled"):
        cmd.extend(["--lora", "none"])

    if eff["spark"] in ("on", "off"):
        cmd.extend(["--spark", eff["spark"]])
    if eff["vae_enc_quant"] == "fp16":
        cmd.extend(["--quant", "vae-video-enc=fp16"])
    if eff.get("video_vae_decode"):
        cmd.extend(["--video-vae-decode", eff["video_vae_decode"]])

    # Multimodal references: images -> videos -> audio
    for r in eff.get("ref_specs") or []:
        cmd.extend(["--ref", r["spec"]])

    use_video_audio = bool(eff.get("use_video_audio", True))
    ref_video_scale = str(eff.get("ref_video_scale") or "auto").strip().lower()
    guide_size = str(eff.get("ref_video_guide_size") or "").strip()
    guide_mp_str = str(eff.get("ref_video_guide_mp") or "").strip()

    videos = inputs.get("videos") or []
    for idx, v in enumerate(videos):
        if not isinstance(v, dict):
            continue
        vp = Path(str(v.get("abs_path") or v.get("path") or ""))
        if not vp.is_file():
            raise FileNotFoundError(f"Видео-референс не найден: {vp}")
        if v.get("prompt_only"):
            if not use_video_audio:
                muted = unique_target_path(ctx.temp_dir, f"{ctx.node_id}_muted_{idx}_{vp.stem}_{secrets.token_hex(4)}", ".mp4")
                vp = _strip_video_audio(vp, muted)
            spec = f"{vp}:prompt"
        elif ref_video_scale == "quarter_guide" and guide_size and guide_mp_str and "x" in guide_size:
            gw, gh = (int(p) for p in guide_size.lower().split("x", 1))
            scaled = unique_target_path(ctx.temp_dir, f"{ctx.node_id}_q4_{idx}_{gw}x{gh}_{vp.stem}_{secrets.token_hex(4)}", ".mp4")
            vp = _prepare_quarter_guide_video(vp, scaled, gw, gh, strip_audio=not use_video_audio)
            spec = f"{vp}:{guide_mp_str}"
        else:
            if not use_video_audio:
                muted = unique_target_path(ctx.temp_dir, f"{ctx.node_id}_muted_{idx}_{vp.stem}_{secrets.token_hex(4)}", ".mp4")
                vp = _strip_video_audio(vp, muted)
            spec = str(vp)
        cmd.extend(["--ref", spec])

    audio_in = inputs.get("audio")
    if isinstance(audio_in, dict) and (audio_in.get("abs_path") or audio_in.get("path")):
        ap = Path(str(audio_in.get("abs_path") or audio_in.get("path")))
        if not ap.is_file():
            raise FileNotFoundError(f"Аудио-референс не найден: {ap}")
        a_rng = str(sc_eff.get("audio_range") or "").strip()
        audio_arg = f"{ap}:{a_rng}" if a_rng else str(ap)
        if "--audio" in cmd:
            a_idx = cmd.index("--audio")
            if a_idx + 1 < len(cmd):
                cmd[a_idx + 1] = audio_arg
        else:
            cmd.extend(["--audio", audio_arg])

    first_frame = inputs.get("first_frame")
    last_frame = inputs.get("last_frame")
    if isinstance(first_frame, dict) and (first_frame.get("abs_path") or first_frame.get("path")):
        cmd.extend(["--first-frame", str(first_frame.get("abs_path") or first_frame.get("path"))])
    if isinstance(last_frame, dict) and (last_frame.get("abs_path") or last_frame.get("path")):
        cmd.extend(["--last-frame", str(last_frame.get("abs_path") or last_frame.get("path"))])

    control_in = inputs.get("control")
    if isinstance(control_in, dict) and control_in:
        cnet_mp = str(control_in.get("model_path") or "")
        cnet_media = str(control_in.get("media_path") or "")
        c_str = float(control_in.get("strength", 0.8))
        c_st = float(control_in.get("start", control_in.get("start_percent", 0.0)))
        c_en = float(control_in.get("end", control_in.get("end_percent", 0.75)))
        cmd.extend([
            "--window-frames", "0",
            "--step-cache", "off",
            "--ref-cache", "off",
            "--reuse", "off",
            "--controlnet", f"{cnet_mp}:{c_str:g}:{c_st:g}:{c_en:g}",
            "--control", cnet_media,
        ])

    append_subsystem_cli_flags(
        cmd,
        is_image=False,
        has_cnet=bool(isinstance(control_in, dict) and control_in),
        engine_cfg=rt_engine_cfg,
        sampler_cfg=rt_sampler_cfg,
        adapters=rt_adapters,
        inpaint=rt_inpaint,
        expert=rt_expert,
        has_lora_none=bool(eff.get("lora_disabled") and not eff.get("lora_cli_specs")),
        total_steps=int(eff.get("steps") or 8),
    )

    cmd.extend(["--prompt", f"@{prompt_path}", "-o", str(out_mp4)])

    backend_name = "tela_0520"
    worker_name = exe.name
    worker_sha = sha256_file(exe) if exe.is_file() else ""

    if eff.get("use_x2_runner"):
        import h3_regenerate_workflow as wf

        x2_py, x2_comfy = wf.x2_runtime()
        studio_py = resolve_studio_python()
        render_args = cmd[2:] if (len(cmd) >= 2 and cmd[1] == "render") else cmd
        cmd = [
            str(studio_py),
            "-B",
            "-u",
            str(ROOT / "tools" / "tela_x2_runner.py"),
            "--x2-vae",
            str(eff["video_vae"]),
            "--x2-detail-ref",
            "1" if eff.get("x2_detail_ref") else "0",
            "--x2-detail-strength",
            "1.0",
            "--x2-python",
            str(x2_py),
            "--comfyui-dir",
            str(x2_comfy),
            "--",
            *render_args,
        ]
        backend_name = "tela_0520_x2"
        worker_name = f"tela_x2_runner.py:{Path(eff['video_vae']).name}"

    env = ctx.make_env(extra={
        "TELA_MODELS": str(v_models),
        "COMFYUI_MODELS": str(base_models) if base_models.is_dir() else "off",
        "TELA_OVERWRITE": "0",
    })
    rc, lines = ctx.run_subprocess(cmd, env=env, cwd=ROOT)
    if rc != 0 or not out_mp4.is_file():
        raise RuntimeError(f"Tela 0.5.20 render завершился с ошибкой (rc={rc})")
    models_used, timings_ms = parse_tela_log_metrics(lines)
    telemetry = parse_tela_telemetry(lines)
    return {
        "effective": eff,
        "launch": {"backend": backend_name, "worker": worker_name, "worker_sha256": worker_sha, "argv": cmd},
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
    pack_id="tela_native",
    name="Tela 0.5.20 Нативный рендер",
    version="1.2.0",
    description="Прямой однопроходный рендер движком bin/tela.exe 0.5.20 (T2VA / Ref2VA / FL2VA / ControlNet / X2).",
    health_check=_health_check,
    nodes=(
        NodeSpec(
            type_id="tela.video",
            version=1,
            pack_id="tela_native",
            title="Tela 0.5.20 Video",
            category="Генерация видео",
            description="Однопроходный нативный рендер (картинки <Picture N>, видео <Video N>, аудио <Audio 1>, 2 LoRA, ControlNet, VAE).",
            inputs=(
                PortSpec("prompt", PORT_PROMPT, "Промт", required=True),
                PortSpec("references", PORT_IMAGES, "Картинки (<Picture N>)"),
                PortSpec("videos", PORT_VIDEOS, "Видео-рефы (<Video N>)"),
                PortSpec("audio", PORT_AUDIO, "Аудио (<Audio 1>)"),
                PortSpec("control", PORT_CONTROLNET, "ControlNet Union 2.0"),
                PortSpec("first_frame", PORT_IMAGE, "Первый кадр (FL2VA)"),
                PortSpec("last_frame", PORT_IMAGE, "Последний кадр (FL2VA)"),
                PortSpec("engine_cfg", PORT_ENGINE_CFG, "Конфиг движка / Кванты"),
                PortSpec("sampler_cfg", PORT_SAMPLER_CFG, "Сэмплер / Окна / Neg"),
                PortSpec("adapters", PORT_ADAPTERS, "CodecOPSD / DnA / SelfLift"),
                PortSpec("inpaint", PORT_INPAINT, "Inpaint / Маска / FaceFix"),
                PortSpec("expert", PORT_EXPERT, "Expert CLI Флаги"),
            ),
            outputs=(PortSpec("video", PORT_VIDEO, "Видео"),),
            widgets=(
                WidgetSpec(
                    "size_mode",
                    "select",
                    "Режим размера",
                    default="legacy",
                    options=(
                        {"value": "legacy", "label": "По пропорциям (стандарт)"},
                        {"value": "preset", "label": "Пресет пропорций + MP"},
                        {"value": "custom", "label": "Вручную W×H (кратно 32)"},
                    ),
                ),
                WidgetSpec("aspect", "select", "Пропорции", default="16:9", options=ASPECT_CHOICES),
                WidgetSpec("mp", "select", "Мегапиксели", default="native", options=NATIVE_MP_OPTIONS, section="advanced"),
                WidgetSpec("custom_size", "size_picker", "Размер W×H", default="1344x768", placeholder="1344x768"),
                WidgetSpec("seconds", "float", "Длительность (с)", default=5.0, min=1.0, max=15.0, step=0.5),
                WidgetSpec("steps", "int", "Шаги", default=8, min=1, max=50, step=1),
                WidgetSpec("seed", "seed", "Seed", default="24107"),
                WidgetSpec("cfg", "slider", "CFG", default=1.0, min=1.0, max=10.0, step=0.1, section="advanced"),
                WidgetSpec("spark", "select", "Spark Attention", default="auto", options=("auto", "on", "off"), section="advanced"),
                WidgetSpec("checkpoint", "model_select", "Checkpoint (Модель)", default="auto", model_kind="checkpoint", section="advanced"),
                WidgetSpec("lora", "model_select", "LoRA 1", default="auto", model_kind="lora", section="advanced"),
                WidgetSpec("lora_strength", "slider", "Сила LoRA 1", default=1.0, min=0.0, max=2.0, step=0.05, section="advanced"),
                WidgetSpec(
                    "lora_mode",
                    "select",
                    "Режим LoRA 1",
                    default="auto",
                    options=(
                        {"value": "auto", "label": "Авто (пресет)"},
                        {"value": "branch", "label": "Branch (:branch — совместим с INT4/NVFP4)"},
                        {"value": "fold", "label": "Fold (:fold — быстрее, только INT8/BF16)"},
                        {"value": "none", "label": "Отключено (:none)"},
                    ),
                    section="advanced",
                ),
                WidgetSpec("lora2", "model_select", "LoRA 2 (опц.)", default="none", model_kind="lora", section="advanced"),
                WidgetSpec("lora2_strength", "slider", "Сила LoRA 2", default=1.0, min=0.0, max=2.0, step=0.05, section="advanced"),
                WidgetSpec(
                    "lora2_mode",
                    "select",
                    "Режим LoRA 2",
                    default="auto",
                    options=(
                        {"value": "auto", "label": "Авто"},
                        {"value": "branch", "label": "Branch (:branch)"},
                        {"value": "fold", "label": "Fold (:fold)"},
                        {"value": "none", "label": "Отключено (:none)"},
                    ),
                    section="advanced",
                ),
                WidgetSpec("video_vae", "model_select", "Video VAE (декодер 2x)", default="native", model_kind="video_vae", section="advanced"),
                WidgetSpec("x2_detail_ref", "bool", "B32 Усиление реф-картинок (опц.)", default=False, section="advanced"),
                WidgetSpec(
                    "ref_image_size",
                    "select",
                    "Качество реф-картинок",
                    default="comfy_match",
                    options=(
                        {"value": "h3_1_5mp", "label": "H3 Стандарт (1.5 MP)"},
                        {"value": "comfy_match", "label": "ComfyUI Match (оригинальный размер)"},
                        {"value": "hd_2mp", "label": "HD (2.0 MP)"},
                        {"value": "comfy_max", "label": "Max (до 2048 px :max)"},
                        {"value": "tela_eco", "label": "Эко (0.8 MP)"},
                        {"value": "previz_0_25mp", "label": "Превиз / Эко (0.25 MP)"},
                    ),
                    section="advanced",
                ),
                WidgetSpec(
                    "ref_video_scale",
                    "select",
                    "Масштаб видео-рефов (Ref-VAE)",
                    default="auto",
                    options=(
                        {"value": "auto", "label": "Авто (исходный масштаб / :prompt)"},
                        {"value": "quarter_guide", "label": "1/4 масштаб (превиз-гайд W/4 × H/4)"},
                    ),
                    section="advanced",
                ),
                WidgetSpec("use_video_audio", "bool", "Использовать звук видео-рефов", default=True, section="advanced"),
            ),
            resource="gpu",
            is_output=True,
            color="#b45309",
            compile=_compile_native,
            execute=_execute_native,
        ),
    ),
)
