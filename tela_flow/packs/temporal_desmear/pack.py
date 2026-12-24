"""Temporal De-Smear drop-in pack (`desmear.hyro_v3`, `desmear.derope`, `desmear.retime`).

Implements Skill #12 standalone ports without ComfyUI, following the owner's
two-step escalation rule ("от быстрого к эталонному"):
  - Step 1 (fast, ~6–9 min / 5 s):
      * `desmear.hyro_v3` — HyRo34 V3 (`author_ultra_v2`, CC BY-NC 4.0 non-commercial)
      * `desmear.derope` — MAINodes De-RoPE (`author_pika`, commercial-ok / max sparks)
  - Step 2 (max quality, ~12–29 min / 5 s):
      * `desmear.retime` — Alex240z ReTime 1-1-1-1 + 3D Video-VAE roundtrip

Every node supports either a `DRAFT_BUNDLE` input (from `h3.draft`) or standalone
`video` + `prompt` + `references`, runs at 1x resolution (BEFORE 2K Tessera HQ6 /
RelayVSR x2), and optionally emits an updated `DRAFT_BUNDLE` for downstream 2K.
"""

from __future__ import annotations

from pathlib import Path
import sys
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
from tela_flow.pack_helpers import (
    ROOT,
    ensure_tools_on_path,
    parse_tela_telemetry,
    read_bundle_info,
    sha256_file,
    unique_target_path,
)
from tela_flow.status import make_feature

ensure_tools_on_path()
import temporal_desmear_runner as tdr  # noqa: E402


_CATEGORY = "Улучшение движения (De-Smear)"
_REF_SIZE_OPTIONS = (
    {"value": "comfy_max", "label": "Max (:max, до 2048 px, по умолч.)"},
    {"value": "h3_1_5mp", "label": "H3 Стандарт (1.5 MP — быстрее в ~2× на ReTime с 5–6 рефами)"},
    {"value": "hd_2mp", "label": "HD (2.0 MP)"},
    {"value": "comfy_match", "label": "Match (под размер кадра)"},
    {"value": "tela_eco", "label": "Эко (0.92 / 0.5 MP)"},
)


def _health_check() -> dict[str, Any]:
    h = tdr.check_temporal_desmear_health()
    notes = [
        f"hyro={'ok' if h['systems'][0]['ready'] else 'missing'}",
        f"derope={'ok' if h['systems'][1]['ready'] else 'missing'}",
        f"retime={'ok' if h['systems'][2]['ready'] else 'missing'}",
        f"demos={'ok' if h['kb_demos_ready'] else 'missing'}",
    ]
    return {"ok": bool(h["ok"]), "missing": list(h["missing"]), "notes": notes}


def _resolve_media_inputs(inputs: dict[str, Any], *, require_present: bool) -> dict[str, Any]:
    errs: list[str] = []
    bundle_in = inputs.get("bundle") or {}
    video_in = inputs.get("video") or {}
    prompt_in = inputs.get("prompt") or {}
    refs_in = inputs.get("references") or []

    has_bundle = isinstance(bundle_in, dict) and bool(bundle_in.get("bundle_path") or bundle_in.get("path") or bundle_in.get("pending"))
    has_video = isinstance(video_in, dict) and bool(video_in.get("path") or video_in.get("pending"))
    if not has_bundle and not has_video:
        errs.append("Подключите входной DraftBundle (bundle) от h3.draft или видео (video).")

    src_video = ""
    src_latent = ""
    prompt_txt = ""
    prompt_file = ""
    ref_paths: list[str] = []
    pending = False

    if has_bundle:
        if bundle_in.get("pending"):
            pending = True
        else:
            bpath = Path(str(bundle_in.get("bundle_path") or bundle_in.get("path") or ""))
            if bpath.is_dir():
                binfo = read_bundle_info(bpath, skip_hash=not require_present)
                src_video = str(binfo.get("draft_mp4") or "")
                src_latent = str(binfo.get("latent_path") or "") if binfo.get("latent_available") else ""
                prompt_file = str(binfo.get("prompt_file") or "")
                ref_paths = [str(r) for r in (binfo.get("refs") or [])]
            elif require_present:
                errs.append(f"Каталог DraftBundle не найден: {bpath}")

    if has_video:
        if video_in.get("pending"):
            pending = True
        else:
            src_video = str(video_in.get("path") or "")
            if require_present and (not src_video or not Path(src_video).is_file()):
                errs.append(f"Входное видео не найдено: {src_video or '<пусто>'}")

    if isinstance(prompt_in, dict):
        pt = str(prompt_in.get("text") or "").strip()
        if pt:
            prompt_txt = pt
        elif prompt_in.get("path") and Path(str(prompt_in["path"])).is_file():
            prompt_file = str(prompt_in["path"])

    if refs_in:
        explicit_refs = []
        for r in refs_in:
            if isinstance(r, dict):
                rp = str(r.get("abs_path") or r.get("path") or "")
                if rp:
                    explicit_refs.append(rp)
        if explicit_refs:
            ref_paths = explicit_refs

    if require_present and not pending and (not src_video or not Path(src_video).is_file()):
        errs.append("Не удалось определить исходный MP4 (подключите video или корректный bundle).")

    return {
        "pending": pending,
        "video": src_video,
        "latent": src_latent,
        "prompt_text": prompt_txt,
        "prompt_file": prompt_file,
        "refs": ref_paths,
        "errors": errs,
    }


def _check_system_ready(system_id: str) -> list[str]:
    h = tdr.check_temporal_desmear_health()
    sys_entry = next((s for s in h["systems"] if s["id"] == system_id), None)
    if sys_entry is None:
        return [f"Неизвестная система де-смира: {system_id}"]
    if not sys_entry["ready"]:
        return [f"Не готовы файлы для {system_id}: " + ", ".join(Path(m).name for m in sys_entry["missing"][:4])]
    return []


def _common_inputs() -> tuple[PortSpec, ...]:
    return (
        PortSpec("bundle", PORT_DRAFT_BUNDLE, "DraftBundle (опц.)", required=False),
        PortSpec("video", PORT_VIDEO, "Видео 1× (опц.)", required=False),
        PortSpec("prompt", PORT_PROMPT, "Промпт (опц.)", required=False),
        PortSpec("references", PORT_IMAGES, "Реф-картинки (опц.)", required=False),
    )


def _execute_runner(
    *,
    system_id: str,
    eff: dict[str, Any],
    inputs: dict[str, Any],
    ctx: Any,
    extra_cli: list[str],
    models: list[str],
    collect_retime_extras: bool = False,
) -> dict[str, Any]:
    media = _resolve_media_inputs(inputs, require_present=True)
    if media["errors"]:
        raise ValueError("; ".join(media["errors"]))

    out_mp4 = unique_target_path(ctx.outputs_dir, f"{ctx.node_id}_{system_id}_{ctx.plan_node['cache_key'][:8]}", ".mp4")
    work_dir = ctx.artifacts_dir / f"{ctx.node_id}_{system_id}_work"
    work_dir.mkdir(parents=True, exist_ok=True)
    bundle_dir = (ctx.outputs_dir / f"{out_mp4.stem}.regenerate") if eff.get("emit_bundle") else None

    cmd = [
        sys.executable, "-B", "-u", "-X", "utf8", str(ROOT / "tools" / "temporal_desmear_runner.py"), "run",
        "--system", system_id,
        "--input", str(media["video"]),
        "--output", str(out_mp4),
        "--ref-image-size", str(eff["ref_image_size"]),
        "--seed", str(eff["seed"]),
        "--work-dir", str(work_dir),
    ]
    if media["latent"]:
        cmd.extend(["--latent", str(media["latent"])])
    if media["prompt_text"]:
        pf = work_dir / "override_prompt.txt"
        pf.write_text(media["prompt_text"] + "\n", encoding="utf-8", newline="\n")
        cmd.extend(["--prompt-file", str(pf)])
    elif media["prompt_file"]:
        cmd.extend(["--prompt-file", str(media["prompt_file"])])
    for rp in media["refs"]:
        cmd.extend(["--ref", str(rp)])
    if eff.get("save_compare"):
        cmd.append("--save-compare")
    if bundle_dir is not None:
        cmd.extend(["--emit-bundle", str(bundle_dir)])
    cmd.extend(extra_cli)

    env = ctx.make_env(extra={
        "TELA_CACHE": r"V:\Tela_Cache",
        "TELA_MODELS": r"V:\Tela_Models",
        "TELA_VRAM_BUDGET": "18gb",
        "TELA_GPU_LIMIT": "80",
    })
    rc, lines = ctx.run_subprocess(cmd, env=env, cwd=ROOT)
    if rc != 0 or not out_mp4.is_file():
        raise RuntimeError(f"Temporal De-Smear ({system_id}) завершился с ошибкой (rc={rc})")

    outs: dict[str, Any] = {
        "video": {
            "path": str(out_mp4),
            "name": out_mp4.name,
            "sha256": sha256_file(out_mp4),
            "bytes": out_mp4.stat().st_size,
            "stamp_mp4": True,
        },
    }
    cmp_mp4 = out_mp4.with_name(f"{out_mp4.stem}_compare.mp4")
    if cmp_mp4.is_file():
        outs["compare_video"] = {
            "path": str(cmp_mp4),
            "name": cmp_mp4.name,
            "sha256": sha256_file(cmp_mp4),
            "bytes": cmp_mp4.stat().st_size,
            "stamp_mp4": True,
        }
    if bundle_dir is not None and (bundle_dir / "draft.safetensors").is_file():
        outs["bundle"] = read_bundle_info(bundle_dir, skip_hash=False)
    if collect_retime_extras:
        for port_key, suffix in (("raw_video", "raw_video"), ("flow_video", "flow_video")):
            p = out_mp4.with_name(f"{out_mp4.stem}_{suffix}.mp4")
            if p.is_file():
                outs[port_key] = {
                    "path": str(p),
                    "name": p.name,
                    "sha256": sha256_file(p),
                    "bytes": p.stat().st_size,
                    "stamp_mp4": True,
                }

    return {
        "effective": eff,
        "launch": {"backend": "native_cli", "worker": "temporal_desmear_runner.py", "argv": cmd},
        "models": models,
        "telemetry": parse_tela_telemetry(lines),
        "outputs": outs,
    }


# ------------------------------------------------------------------ HyRo34 V3
def _compile_hyro(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    media = _resolve_media_inputs(inputs, require_present=False)
    errs = [*_check_system_ready("hyro_v3_ultra"), *media["errors"]]
    warns = [
        "Лицензия базовых весов HyRo34 V3 — CC BY-NC 4.0 (только некоммерческое использование). "
        "Для коммерческих проектов выберите desmear.derope (Ступень 1) или desmear.retime (Ступень 2).",
        "Запускайте де-смир на 1× черновике ДО 2K-апскейла (Tessera HQ6 / RelayVSR ×2).",
    ]
    eff = {
        "preset": str(params.get("preset") or "author_ultra_v2"),
        "mode": str(params.get("mode") or "auto_adaptive_4x"),
        "pass2": str(params.get("pass2") or "distilled_2step"),
        "max_avg_dilation": float(params.get("max_avg_dilation") if params.get("max_avg_dilation") is not None else 2.4),
        "freeze_1x": bool(params.get("freeze_1x", True)),
        "ref_image_size": str(params.get("ref_image_size") or "comfy_max"),
        "emit_bundle": bool(params.get("emit_bundle", True)),
        "save_compare": bool(params.get("save_compare", False)),
        "seed": normalize_seed_str(params.get("seed"), "24124"),
    }
    return {
        "effective": eff,
        "models": [str(tdr.HYRO_V3_WEIGHTS), str(tdr.DOPEREF_CKPT), str(tdr.FLASHGEN_LORA)],
        "worker_fingerprint": f"desmear_hyro:{eff['preset']}:{eff['mode']}:{eff['pass2']}:v1",
        "outputs_preview": {"video": {"pending": True}, "bundle": {"pending": True}, "compare_video": {"pending": True}},
        "features": [
            make_feature("tier", "Ступень 1 (быстро)", "on"),
            make_feature("license", "CC BY-NC 4.0", "warn"),
            make_feature("mode", f"{eff['mode']} · {eff['pass2']}", "on"),
            make_feature("mask1x", "1x Freeze", "on" if eff["freeze_1x"] else "off"),
        ],
        "warnings": warns,
        "errors": errs,
    }


def _execute_hyro(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    eff = dict(ctx.plan_node["compiled"]["effective"])
    extra = [
        "--hyro-preset", eff["preset"],
        "--hyro-mode", eff["mode"],
        "--hyro-pass2", eff["pass2"],
        "--max-avg-dilation", f"{eff['max_avg_dilation']:.2f}",
        "--freeze-1x", "1" if eff["freeze_1x"] else "0",
    ]
    return _execute_runner(
        system_id="hyro_v3_ultra",
        eff=eff,
        inputs=inputs,
        ctx=ctx,
        extra_cli=extra,
        models=[str(tdr.HYRO_V3_WEIGHTS), str(tdr.DOPEREF_CKPT), str(tdr.FLASHGEN_LORA)],
    )


# ------------------------------------------------------------------ De-RoPE
def _compile_derope(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    media = _resolve_media_inputs(inputs, require_present=False)
    errs = [*_check_system_ready("derope_pika"), *media["errors"]]
    warns = [
        "MAINodes De-RoPE даёт максимальную резкость искр/брызг и коммерчески допустим по лицензии H3, "
        "но может давать тёплый сдвиг тона (ΔE ~10–12) и менять фоновые надписи/позы.",
        "Запускайте де-смир на 1× черновике ДО 2K-апскейла (Tessera HQ6 / RelayVSR ×2).",
    ]
    eff = {
        "profile": str(params.get("profile") or "author_pika"),
        "oracle_preset": str(params.get("oracle_preset") or "balanced"),
        "oracle_mode": str(params.get("oracle_mode") or "value_d3"),
        "inject": float(params.get("inject") if params.get("inject") is not None else 0.48),
        "d_max": int(params.get("d_max") or 4),
        "audio_output": str(params.get("audio_output") or "pass1"),
        "allow_long": bool(params.get("allow_long", True)),
        "ref_image_size": str(params.get("ref_image_size") or "comfy_max"),
        "emit_bundle": bool(params.get("emit_bundle", True)),
        "save_compare": bool(params.get("save_compare", False)),
        "seed": normalize_seed_str(params.get("seed"), "24124"),
    }
    return {
        "effective": eff,
        "models": [str(tdr.FL2VA_CKPT), str(tdr.PIKA_FL2VA_LORA)],
        "worker_fingerprint": f"desmear_derope:{eff['profile']}:{eff['oracle_preset']}:{eff['inject']:.2f}:v1",
        "outputs_preview": {"video": {"pending": True}, "bundle": {"pending": True}, "compare_video": {"pending": True}},
        "features": [
            make_feature("tier", "Ступень 1 (коммерч.)", "on"),
            make_feature("profile", eff["profile"], "on"),
            make_feature("inject", f"inject={eff['inject']:.2f}", "on"),
            make_feature("audio", eff["audio_output"], "auto"),
        ],
        "warnings": warns,
        "errors": errs,
    }


def _execute_derope(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    eff = dict(ctx.plan_node["compiled"]["effective"])
    extra = [
        "--derope-profile", eff["profile"],
        "--oracle-preset", eff["oracle_preset"],
        "--oracle-mode", eff["oracle_mode"],
        "--inject", f"{eff['inject']:.4f}",
        "--d-max", str(eff["d_max"]),
        "--audio-output", eff["audio_output"],
    ]
    if not eff["allow_long"]:
        extra.append("--no-allow-long")
    return _execute_runner(
        system_id="derope_pika",
        eff=eff,
        inputs=inputs,
        ctx=ctx,
        extra_cli=extra,
        models=[str(tdr.FL2VA_CKPT), str(tdr.PIKA_FL2VA_LORA)],
    )


# ------------------------------------------------------------------ ReTime 1-1-1-1
def _compile_retime(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    post_mode = str(params.get("post_mode") or "vae_roundtrip")
    sys_id = {
        "vae_roundtrip": "retime_pika_roundtrip",
        "flow_bilateral": "retime_pika_flow",
        "raw": "retime_pika_raw",
    }.get(post_mode, "retime_pika_roundtrip")
    media = _resolve_media_inputs(inputs, require_present=False)
    errs = [*_check_system_ready(sys_id), *media["errors"]]
    ref_sz = str(params.get("ref_image_size") or "comfy_max")
    warns = [
        "Ступень 2 (небыстро): на 5 с видео занимает ~12.5–13 мин (≤3 Мп рефов) или ~26.5–29 мин (6 рефов в :max). "
        + ("Сейчас выбран :max — при 5–6 фото-референсах переключение на h3_1_5mp ускоряет в ~2×." if ref_sz == "comfy_max" else ""),
        "Запускайте де-смир на 1× черновике ДО 2K-апскейла (Tessera HQ6 / RelayVSR ×2).",
    ]
    eff = {
        "system_id": sys_id,
        "preset": str(params.get("preset") or "author_pika"),
        "post_mode": post_mode,
        "denoise": float(params.get("denoise") if params.get("denoise") is not None else 0.60),
        "commit": int(params.get("commit") or 4),
        "before": int(params.get("before") or 2),
        "after": int(params.get("after") or 2),
        "preserve_first": bool(params.get("preserve_first", True)),
        "ref_image_size": ref_sz,
        "emit_bundle": bool(params.get("emit_bundle", True)),
        "save_compare": bool(params.get("save_compare", False)),
        "seed": normalize_seed_str(params.get("seed"), "24124"),
    }
    return {
        "effective": eff,
        "models": [str(tdr.FL2VA_CKPT), str(tdr.PIKA_FL2VA_LORA), str(tdr.RETIME_LORA)],
        "worker_fingerprint": f"desmear_retime:{eff['preset']}:{eff['post_mode']}:{eff['denoise']:.2f}:v1",
        "outputs_preview": {
            "video": {"pending": True},
            "bundle": {"pending": True},
            "compare_video": {"pending": True},
            "raw_video": {"pending": True},
            "flow_video": {"pending": True},
        },
        "features": [
            make_feature("tier", "Ступень 2 (макс. кач.)", "on"),
            make_feature("post", eff["post_mode"], "on"),
            make_feature("denoise", f"d={eff['denoise']:.2f}", "on"),
            make_feature("window", f"{eff['commit']}/{eff['before']}/{eff['after']}", "auto"),
        ],
        "warnings": [w.strip() for w in warns if w.strip()],
        "errors": errs,
    }


def _execute_retime(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    eff = dict(ctx.plan_node["compiled"]["effective"])
    extra = [
        "--retime-preset", eff["preset"],
        "--post-mode", eff["post_mode"],
        "--denoise", f"{eff['denoise']:.4f}",
        "--commit", str(eff["commit"]),
        "--before", str(eff["before"]),
        "--after", str(eff["after"]),
    ]
    if not eff["preserve_first"]:
        extra.append("--no-preserve-first")
    return _execute_runner(
        system_id=eff["system_id"],
        eff=eff,
        inputs=inputs,
        ctx=ctx,
        extra_cli=extra,
        models=[str(tdr.FL2VA_CKPT), str(tdr.PIKA_FL2VA_LORA), str(tdr.RETIME_LORA)],
        collect_retime_extras=True,
    )


PACK = PackManifest(
    pack_id="temporal_desmear",
    name="Temporal De-Smear (устранение смаза быстрых движений 1-4-4-4)",
    version="1.0.0",
    description=(
        "Навык #12 без ComfyUI: двухступенчатая лестница устранения смаза быстрых движений. "
        "Ступень 1 (быстро, ~6–9 мин): HyRo34 V3 (CC BY-NC 4.0) или MAINodes De-RoPE (коммерч./искры). "
        "Ступень 2 (макс. качество, ~12–29 мин): Alex240z ReTime 1-1-1-1 + 3D Video-VAE roundtrip."
    ),
    health_check=_health_check,
    nodes=(
        NodeSpec(
            type_id="desmear.hyro_v3",
            version=1,
            pack_id="temporal_desmear",
            title="HyRo34 V3 · Быстрый де-смир (Ступень 1, CC BY-NC 4.0)",
            category=_CATEGORY,
            description=(
                "Рекомендуемый первый шаг (некоммерч. CC BY-NC 4.0): ~7.2–8.9 мин на 5 с, "
                "максимальная верность цвета, поз и вывесок (psnr_static 50.6 дБ, ΔE 3.47)."
            ),
            inputs=_common_inputs(),
            outputs=(
                PortSpec("video", PORT_VIDEO, "Видео без смаза"),
                PortSpec("bundle", PORT_DRAFT_BUNDLE, "DraftBundle (для 2K)"),
                PortSpec("compare_video", PORT_VIDEO, "До | После"),
            ),
            widgets=(
                WidgetSpec(
                    "preset",
                    "select",
                    "Профиль",
                    default="author_ultra_v2",
                    options=(
                        {"value": "author_ultra_v2", "label": "Авторский Ultra V2 (DopeRef + FlashGen + mask1x)"},
                        {"value": "legacy_turbo8", "label": "Legacy Turbo 8step (быстрый fallback)"},
                    ),
                ),
                WidgetSpec(
                    "mode",
                    "select",
                    "Режим адаптивного растяжения",
                    default="auto_adaptive_4x",
                    options=(
                        {"value": "auto_adaptive_4x", "label": "auto_adaptive_4x (по умолч., макс. средн. 2.4×)"},
                        {"value": "auto_adaptive_4x_bursts", "label": "auto_adaptive_4x_bursts (всплески, 1.85×)"},
                        {"value": "full_2x", "label": "full_2x (весь клип 2×)"},
                        {"value": "full_3x", "label": "full_3x (весь клип 3×)"},
                        {"value": "full_4x", "label": "full_4x (весь клип 4×, медленнее)"},
                    ),
                ),
                WidgetSpec(
                    "pass2",
                    "select",
                    "Шаги Pass 2",
                    default="distilled_2step",
                    options=(
                        {"value": "distilled_2step", "label": "2 шага (0.80→0.42→0, по умолч.)"},
                        {"value": "distilled_1step_desmear", "label": "1 шаг (0.75→0, быстрее)"},
                    ),
                ),
                WidgetSpec("ref_image_size", "select", "Размер реф-картинок", default="comfy_max", options=_REF_SIZE_OPTIONS),
                WidgetSpec("max_avg_dilation", "slider", "Лимит средн. растяжения", default=2.4, min=1.2, max=3.0, step=0.1, section="advanced"),
                WidgetSpec("freeze_1x", "bool", "Заморозить 1× блоки (noise_mask)", default=True, section="advanced"),
                WidgetSpec("emit_bundle", "bool", "Собрать DraftBundle для 2K", default=True, section="advanced"),
                WidgetSpec("save_compare", "bool", "Сохранить До | После", default=False, section="advanced"),
                WidgetSpec("seed", "seed", "Seed", default="24124", section="advanced"),
            ),
            resource="gpu",
            is_output=True,
            color="#0284c7",
            compile=_compile_hyro,
            execute=_execute_hyro,
        ),
        NodeSpec(
            type_id="desmear.derope",
            version=1,
            pack_id="temporal_desmear",
            title="MAINodes De-RoPE · Быстрый де-смир / Искры (Ступень 1)",
            category=_CATEGORY,
            description=(
                "Коммерчески допустимый быстрый шаг (~5.8–8.0 мин на 5 с): "
                "максимальная резкость искр/брызг (+64% lap_motion). Возможен сдвиг тона (ΔE 10–12) и фона."
            ),
            inputs=_common_inputs(),
            outputs=(
                PortSpec("video", PORT_VIDEO, "Видео без смаза"),
                PortSpec("bundle", PORT_DRAFT_BUNDLE, "DraftBundle (для 2K)"),
                PortSpec("compare_video", PORT_VIDEO, "До | После"),
            ),
            widgets=(
                WidgetSpec(
                    "profile",
                    "select",
                    "Профиль",
                    default="author_pika",
                    options=(
                        {"value": "author_pika", "label": "author_pika (FL2VA + Pika Flex 3 шага, по умолч.)"},
                        {"value": "author_ref2va_turbo4", "label": "author_ref2va_turbo4 (Ref2VA + Turbo 4step)"},
                        {"value": "legacy_turbo8", "label": "legacy_turbo8 (FL2VA + Turbo 8step)"},
                    ),
                ),
                WidgetSpec(
                    "oracle_preset",
                    "select",
                    "Пресет оракула рывка",
                    default="balanced",
                    options=(
                        {"value": "balanced", "label": "balanced (по умолч.)"},
                        {"value": "max_quality", "label": "max_quality (плотнее удержание)"},
                        {"value": "economy", "label": "economy (быстрее)"},
                    ),
                ),
                WidgetSpec("inject", "slider", "Сила перегенерации (inject)", default=0.48, min=0.20, max=0.85, step=0.02),
                WidgetSpec("ref_image_size", "select", "Размер реф-картинок", default="comfy_max", options=_REF_SIZE_OPTIONS),
                WidgetSpec(
                    "oracle_mode",
                    "select",
                    "Метрика оракула",
                    default="value_d3",
                    options=(
                        {"value": "value_d3", "label": "value_d3 (по умолч.)"},
                        {"value": "camvalue_d3", "label": "camvalue_d3 (с учётом камеры)"},
                        {"value": "trajectory_d3", "label": "trajectory_d3 (по траектории)"},
                        {"value": "value_d1", "label": "value_d1"},
                    ),
                    section="advanced",
                ),
                WidgetSpec("d_max", "int", "Макс. удержание (d_max)", default=4, min=2, max=4, step=1, section="advanced"),
                WidgetSpec(
                    "audio_output",
                    "select",
                    "Аудиодорожка",
                    default="pass1",
                    options=(
                        {"value": "pass1", "label": "Исходный звук/речь (pass1, по умолч.)"},
                        {"value": "seeded_foley", "label": "Пересинтез фоли (seeded_foley)"},
                    ),
                    section="advanced",
                ),
                WidgetSpec("allow_long", "bool", "Разрешить >362f", default=True, section="advanced"),
                WidgetSpec("emit_bundle", "bool", "Собрать DraftBundle для 2K", default=True, section="advanced"),
                WidgetSpec("save_compare", "bool", "Сохранить До | После", default=False, section="advanced"),
                WidgetSpec("seed", "seed", "Seed", default="24124", section="advanced"),
            ),
            resource="gpu",
            is_output=True,
            color="#d97706",
            compile=_compile_derope,
            execute=_execute_derope,
        ),
        NodeSpec(
            type_id="desmear.retime",
            version=1,
            pack_id="temporal_desmear",
            title="Alex240z ReTime 1-1-1-1 · Макс. качество (Ступень 2, медленнее)",
            category=_CATEGORY,
            description=(
                "Эталон чистоты контуров для 2D-анимации и сложного боя (1-1-1-1 + 3D Video-VAE roundtrip). "
                "Небыстро: ~12.5–13 мин на ≤3 Мп рефов / ~26.5–29 мин на 6 рефах :max."
            ),
            inputs=_common_inputs(),
            outputs=(
                PortSpec("video", PORT_VIDEO, "Финальное видео"),
                PortSpec("bundle", PORT_DRAFT_BUNDLE, "DraftBundle (для 2K)"),
                PortSpec("compare_video", PORT_VIDEO, "До | После"),
                PortSpec("raw_video", PORT_VIDEO, "Сырой 1-1-1-1"),
                PortSpec("flow_video", PORT_VIDEO, "Flow Bilateral"),
            ),
            widgets=(
                WidgetSpec(
                    "preset",
                    "select",
                    "Профиль ReTime",
                    default="author_pika",
                    options=(
                        {"value": "author_pika", "label": "author_pika (FL2VA + Pika Flex + ReTime v1, 4 шага)"},
                        {"value": "non_lightning", "label": "non_lightning (базовый 20-шаговый)"},
                    ),
                ),
                WidgetSpec(
                    "post_mode",
                    "select",
                    "Пост-обработка мерцания",
                    default="vae_roundtrip",
                    options=(
                        {"value": "vae_roundtrip", "label": "vae_roundtrip (по умолч., №1 контуры без мерцания)"},
                        {"value": "flow_bilateral", "label": "flow_bilateral (гладкий фон DIS optical flow)"},
                        {"value": "raw", "label": "raw (сырой покадровый 1-1-1-1)"},
                    ),
                ),
                WidgetSpec("denoise", "slider", "Denoise (SplitSigmas)", default=0.60, min=0.25, max=1.00, step=0.05),
                WidgetSpec("ref_image_size", "select", "Размер реф-картинок", default="comfy_max", options=_REF_SIZE_OPTIONS),
                WidgetSpec("commit", "int", "Окно: commit", default=4, min=2, max=8, step=1, section="advanced"),
                WidgetSpec("before", "int", "Окно: before", default=2, min=1, max=4, step=1, section="advanced"),
                WidgetSpec("after", "int", "Окно: after", default=2, min=1, max=4, step=1, section="advanced"),
                WidgetSpec("preserve_first", "bool", "Сохранить 1-й кадр", default=True, section="advanced"),
                WidgetSpec("emit_bundle", "bool", "Собрать DraftBundle для 2K", default=True, section="advanced"),
                WidgetSpec("save_compare", "bool", "Сохранить До | После", default=False, section="advanced"),
                WidgetSpec("seed", "seed", "Seed", default="24124", section="advanced"),
            ),
            resource="gpu",
            is_output=True,
            color="#7c3aed",
            compile=_compile_retime,
            execute=_execute_retime,
        ),
    ),
)
