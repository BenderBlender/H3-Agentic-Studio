"""Mannequin Master drop-in pack (`mannequin.master`, `mannequin.to_previz`).

Integrates DASungta/mannequin-master into Tela Flow:
  - `mannequin.master`: turns a source clip into a red/white(/blue) matte plaster
    mannequin master on a matte green screen using local MiniMax-H3 Ref2VA INT8,
    optional YOLO head blur, RVM red/white role swap fix, and BT.709 fix_red.
  - `mannequin.to_previz`: feeds a mannequin master into our v4fl_marked 1/4
    Ref-VAE previz pipeline (FL2VA INT8 + Turbo v4) + optional LMS Enhance 1x.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any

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
    sha256_file,
    unique_target_path,
)
from tela_flow.status import make_feature

ensure_tools_on_path()
import mannequin_master as mm  # noqa: E402


def _health_check() -> dict[str, Any]:
    h = mm.check_mannequin_master_health(bin_dir=BIN_DIR)
    notes = [
        f"core={'ok' if h['core_ready'] else 'missing'}",
        f"previz={'ok' if h['previz_ready'] else 'missing'}",
        f"yolo+rvm={'ok' if h['precolor_and_swap_ready'] else 'missing'}",
        f"mocap={'ok' if h['mocap_ready'] else 'pending_smplx'}",
    ]
    return {"ok": bool(h["core_ready"]), "missing": list(h["core_missing"]), "notes": notes}


def _compile_mannequin(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    errs: list[str] = []
    warns: list[str] = []
    h = mm.check_mannequin_master_health(bin_dir=BIN_DIR)
    if not h["core_ready"]:
        errs.append("Не готовы компоненты Mannequin Master: " + ", ".join(h["core_missing"]))
    vin = inputs.get("video") or {}
    if not isinstance(vin, dict) or (not vin.get("path") and not vin.get("pending")):
        errs.append("Не подключено входное видео (video).")
    precolor = str(params.get("precolor") or "off").strip()
    if precolor == "face" and not h["precolor_and_swap_ready"]:
        warns.append("precolor=face требует ultralytics + YOLO веса на V:\\Tela_Models\\mannequin_master\\.")
    eff = {
        "color_scheme": str(params.get("color_scheme") or "red_white_blue"),
        "size": str(params.get("size") or "auto").strip(),
        "precolor": precolor,
        "auto_fix_red": bool(params.get("auto_fix_red", False)),
        "fix_red_hue": float(params.get("fix_red_hue") if params.get("fix_red_hue") is not None else -12.0),
        "fix_red_sat": float(params.get("fix_red_sat") if params.get("fix_red_sat") is not None else 0.25),
        "swap_ranges": str(params.get("swap_ranges") or "").strip(),
        "steps": int(params.get("steps") or 25),
        "seed": str(params.get("seed") or "202623"),
        "keep_audio": bool(params.get("keep_audio", True)),
    }
    return {
        "effective": eff,
        "models": [mm.REF2VA_CKPT],
        "worker_fingerprint": f"mannequin_master:{eff['color_scheme']}:v1",
        "outputs_preview": {"video": {"pending": True}, "compare_video": {"pending": True}},
        "features": [
            make_feature("scheme", eff["color_scheme"], "on"),
            make_feature("fix_red", f"fix_red ({eff['fix_red_hue']:g})", "on" if eff["auto_fix_red"] else "off"),
            make_feature("precolor", "face blur" if precolor == "face" else "off", "on" if precolor == "face" else "off"),
            make_feature("spark", "Spark: OFF", "off"),
        ],
        "warnings": warns,
        "errors": errs,
    }


def _execute_mannequin(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    eff = dict(ctx.plan_node["compiled"]["effective"])
    in_mp4 = Path(str((inputs.get("video") or {}).get("path") or ""))
    if not in_mp4.is_file():
        raise FileNotFoundError(f"Входное видео не найдено: {in_mp4}")
    out_mp4 = unique_target_path(ctx.outputs_dir, f"{ctx.node_id}_mannequin_{ctx.plan_node['cache_key'][:8]}", ".mp4")
    work_dir = ctx.artifacts_dir / f"{ctx.node_id}_mannequin_work"
    work_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable, "-B", "-u", "-X", "utf8", str(ROOT / "tools" / "mannequin_master.py"), "render",
        "--input", str(in_mp4),
        "--output", str(out_mp4),
        "--color-scheme", eff["color_scheme"],
        "--size", eff["size"],
        "--precolor", eff["precolor"],
        "--fix-red-hue", str(eff["fix_red_hue"]),
        "--fix-red-sat", str(eff["fix_red_sat"]),
        "--steps", str(eff["steps"]),
        "--seed", str(eff["seed"]),
        "--work-dir", str(work_dir),
    ]
    if eff["auto_fix_red"]:
        cmd.append("--auto-fix-red")
    if not eff["keep_audio"]:
        cmd.append("--no-audio")
    if eff["swap_ranges"]:
        for rg in eff["swap_ranges"].split(","):
            if rg.strip():
                cmd.extend(["--swap-ranges", rg.strip()])
    pin = inputs.get("prompt") or {}
    pt = str(pin.get("text") or "").strip()
    if not pt and pin.get("path") and Path(str(pin["path"])).is_file():
        pt = Path(str(pin["path"])).read_text(encoding="utf-8").strip()
    if pt:
        pf = work_dir / "prompt.txt"
        pf.write_text(pt + "\n", encoding="utf-8")
        cmd.extend(["--prompt-file", str(pf)])

    env = ctx.make_env(extra={"TELA_CACHE": r"V:\Tela_Cache", "TELA_MODELS": r"V:\Tela_Models", "TELA_VRAM_BUDGET": "18gb", "TELA_GPU_LIMIT": "80"})
    rc, lines = ctx.run_subprocess(cmd, env=env, cwd=ROOT)
    if rc != 0 or not out_mp4.is_file():
        raise RuntimeError(f"Mannequin Master завершился с ошибкой (rc={rc})")

    outs: dict[str, Any] = {
        "video": {"path": str(out_mp4), "name": out_mp4.name, "sha256": sha256_file(out_mp4), "bytes": out_mp4.stat().st_size, "stamp_mp4": True},
    }
    rep_p = out_mp4.with_suffix(".report.json")
    if rep_p.is_file():
        rj = json.loads(rep_p.read_text(encoding="utf-8"))
        cp = Path(str(rj.get("compare_mp4") or ""))
        if cp.is_file():
            outs["compare_video"] = {"path": str(cp), "name": cp.name, "sha256": sha256_file(cp), "bytes": cp.stat().st_size, "stamp_mp4": True}
    return {
        "effective": eff,
        "launch": {"backend": "native_cli", "worker": "mannequin_master.py", "argv": cmd},
        "models": [mm.REF2VA_CKPT],
        "telemetry": parse_tela_telemetry(lines),
        "outputs": outs,
    }


def _compile_to_previz(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    errs: list[str] = []
    warns: list[str] = []
    h = mm.check_mannequin_master_health(bin_dir=BIN_DIR)
    if not h["previz_ready"]:
        errs.append("Не готовы компоненты v4fl_marked: " + ", ".join(h["core_missing"] + h["previz_missing"]))
    min_v = inputs.get("mannequin") or {}
    if not isinstance(min_v, dict) or (not min_v.get("path") and not min_v.get("pending")):
        errs.append("Не подключено видео-манекен (mannequin).")
    refs = inputs.get("references") or []
    if not refs:
        warns.append("Подключите одиночные чистые фото-референсы персонажей и локации (references).")
    lms = str(params.get("lms_preset") or "ours_taomate_ref")
    lms_prompt_preset = str(params.get("lms_prompt_preset") or "author_photo").strip().lower()
    lms_custom_prompt = str(params.get("lms_custom_prompt") or "").strip()
    lms_audio_mode = str(params.get("lms_audio_mode") or "auto").strip().lower()
    if lms != "off" and lms_prompt_preset == "custom" and not lms_custom_prompt:
        errs.append("Для lms_prompt_preset='custom' заполните поле «Свой промпт LMS».")
    if lms != "off":
        warns.append("LMS Enhance 1x добавляет +4..12 мин и сглаживает одиночные 1-кадровые VHS/глитч-вспышки.")
    eff = {
        "size": str(params.get("size") or "1344x768").strip(),
        "ref_size": str(params.get("ref_size") or "max").strip(),
        "lms_preset": lms,
        "lms_prompt_preset": "custom" if lms_custom_prompt else lms_prompt_preset,
        "lms_custom_prompt": lms_custom_prompt,
        "lms_audio_mode": lms_audio_mode,
        "seed": str(params.get("seed") or "202624"),
    }
    return {
        "effective": eff,
        "models": [mm.FL2VA_CKPT, mm.FL2VA_TURBO_V4_LORA],
        "worker_fingerprint": f"mannequin_to_previz:{lms}:v1",
        "outputs_preview": {"video": {"pending": True}, "draft_video": {"pending": True}},
        "features": [
            make_feature("guide", "1/4 Ref-VAE (v4fl)", "on"),
            make_feature("lms", f"LMS: {lms}", "on" if lms != "off" else "off"),
            make_feature("spark", "Spark: OFF", "off"),
        ],
        "warnings": warns,
        "errors": errs,
    }


def _execute_to_previz(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    eff = dict(ctx.plan_node["compiled"]["effective"])
    m_mp4 = Path(str((inputs.get("mannequin") or {}).get("path") or ""))
    if not m_mp4.is_file():
        raise FileNotFoundError(f"Видео манекен-мастера не найдено: {m_mp4}")
    pin = inputs.get("prompt") or {}
    pt = str(pin.get("text") or "").strip()
    if not pt and pin.get("path") and Path(str(pin["path"])).is_file():
        pt = Path(str(pin["path"])).read_text(encoding="utf-8").strip()
    if not pt:
        raise ValueError("Передайте промпт сцены на вход prompt.")
    work_dir = ctx.artifacts_dir / f"{ctx.node_id}_previz_work"
    work_dir.mkdir(parents=True, exist_ok=True)
    pf = work_dir / "scene_prompt.txt"
    pf.write_text(pt + "\n", encoding="utf-8")
    out_mp4 = unique_target_path(ctx.outputs_dir, f"{ctx.node_id}_previz_{ctx.plan_node['cache_key'][:8]}", ".mp4")
    cmd = [
        sys.executable, "-B", "-u", "-X", "utf8", str(ROOT / "tools" / "mannequin_master.py"), "to-previz",
        "--mannequin", str(m_mp4),
        "--output", str(out_mp4),
        "--prompt-file", str(pf),
        "--size", eff["size"],
        "--ref-size", eff["ref_size"],
        "--lms-preset", eff["lms_preset"],
        "--lms-prompt-preset", eff["lms_prompt_preset"],
        "--lms-audio-mode", eff["lms_audio_mode"],
        *(["--lms-prompt", eff["lms_custom_prompt"]] if eff.get("lms_custom_prompt") else []),
        "--seed", str(eff["seed"]),
        "--work-dir", str(work_dir),
    ]
    a_in = inputs.get("audio_video") or {}
    if isinstance(a_in, dict) and a_in.get("path") and Path(str(a_in["path"])).is_file():
        cmd.extend(["--audio-source", str(a_in["path"])])
    for r in inputs.get("references") or []:
        if isinstance(r, dict) and r.get("abs_path"):
            cmd.extend(["--ref", str(r["abs_path"])])
    env = ctx.make_env(extra={"TELA_CACHE": r"V:\Tela_Cache", "TELA_MODELS": r"V:\Tela_Models", "TELA_VRAM_BUDGET": "18gb", "TELA_GPU_LIMIT": "80"})
    rc, lines = ctx.run_subprocess(cmd, env=env, cwd=ROOT)
    if rc != 0 or not out_mp4.is_file():
        raise RuntimeError(f"Mannequin -> Previz завершился с ошибкой (rc={rc})")

    outs: dict[str, Any] = {
        "video": {"path": str(out_mp4), "name": out_mp4.name, "sha256": sha256_file(out_mp4), "bytes": out_mp4.stat().st_size, "stamp_mp4": True},
    }
    draft_mp4 = out_mp4.with_name(out_mp4.stem + "_draft.mp4")
    if draft_mp4.is_file():
        outs["draft_video"] = {"path": str(draft_mp4), "name": draft_mp4.name, "sha256": sha256_file(draft_mp4), "bytes": draft_mp4.stat().st_size, "stamp_mp4": True}
    return {
        "effective": eff,
        "launch": {"backend": "native_cli", "worker": "mannequin_master.py", "argv": cmd},
        "models": [mm.FL2VA_CKPT, mm.FL2VA_TURBO_V4_LORA],
        "telemetry": parse_tela_telemetry(lines),
        "outputs": outs,
    }


PACK = PackManifest(
    pack_id="mannequin_master",
    name="Mannequin Master (красно-бело-синий хромакей → превиз)",
    version="1.0.0",
    description="Адаптация DASungta/mannequin-master: перенос движений и склеек в гипсовых манекенов на зелёном хромакее (Ref2VA INT8 base_25) с BT.709 fix_red, YOLO precolor, RVM swap_matrix и выходом в v4fl_marked 1/4 Ref-VAE + LMS Enhance 1x.",
    health_check=_health_check,
    nodes=(
        NodeSpec(
            type_id="mannequin.master",
            version=1,
            pack_id="mannequin_master",
            title="Mannequin Master (Видео → Манекены)",
            category="Превиз и манекены",
            description="Перерендер любого видео в матовых гипсовых манекенов (red/white или red/white/blue) на зелёном хромакее (Ref2VA INT8 base_25, Spark OFF, исходный звук без -shortest).",
            inputs=(
                PortSpec("video", PORT_VIDEO, "Исходное видео", required=True),
                PortSpec("prompt", PORT_PROMPT, "Таймлайн/роли (опц.)", required=False),
            ),
            outputs=(
                PortSpec("video", PORT_VIDEO, "Манекен-мастер"),
                PortSpec("compare_video", PORT_VIDEO, "Сравнение с исходником"),
            ),
            widgets=(
                WidgetSpec(
                    "color_scheme",
                    "select",
                    "Схема цветов",
                    default="red_white_blue",
                    options=(
                        {"value": "red_white_blue", "label": "3 роли (Красный / Белый / Синий)"},
                        {"value": "red_white", "label": "2 роли (Красный / Белый)"},
                    ),
                ),
                WidgetSpec("size", "text", "Размер (WxH или auto)", default="auto"),
                WidgetSpec(
                    "precolor",
                    "select",
                    "Блюр голов (YOLO precolor)",
                    default="off",
                    options=(
                        {"value": "off", "label": "Выкл (сохранить мимику/липсинк)"},
                        {"value": "face", "label": "Вкл (только головы, де-ID)"},
                    ),
                    section="advanced",
                ),
                WidgetSpec("auto_fix_red", "bool", "Коррекция красного (BT.709 fix_red)", default=False, section="advanced"),
                WidgetSpec("fix_red_hue", "slider", "fix_red hue", default=-12.0, min=-25.0, max=5.0, step=1.0, section="advanced"),
                WidgetSpec("fix_red_sat", "slider", "fix_red sat", default=0.25, min=-0.2, max=0.6, step=0.05, section="advanced"),
                WidgetSpec("swap_ranges", "text", "swap_matrix кадры (напр. 90-170)", default="", section="advanced"),
                WidgetSpec("steps", "int", "Шаги (base_25=25)", default=25, min=4, max=40, step=1, section="advanced"),
                WidgetSpec("keep_audio", "bool", "Вернуть исходный звук (без -shortest)", default=True),
                WidgetSpec("seed", "seed", "Seed", default="202623", section="advanced"),
            ),
            resource="gpu",
            is_output=True,
            color="#047857",
            compile=_compile_mannequin,
            execute=_execute_mannequin,
        ),
        NodeSpec(
            type_id="mannequin.to_previz",
            version=1,
            pack_id="mannequin_master",
            title="Mannequin → v4fl_marked + LMS 1×",
            category="Превиз и манекены",
            description="Превращает манекен-мастер в новую сцену через систему превизов v4fl_marked (1/4 Ref-VAE, FL2VA INT8 + Turbo v4) и улучшение черновика LMS Enhance 1x (без 2K-апскейла).",
            inputs=(
                PortSpec("mannequin", PORT_VIDEO, "Видео-манекен", required=True),
                PortSpec("prompt", PORT_PROMPT, "Промпт сцены", required=True),
                PortSpec("references", PORT_IMAGES, "Референсы персонажей/локации", required=True),
                PortSpec("audio_video", PORT_VIDEO, "Источник звука (опц.)", required=False),
            ),
            outputs=(
                PortSpec("video", PORT_VIDEO, "Финальный черновик (+LMS)"),
                PortSpec("draft_video", PORT_VIDEO, "Сырой черновик v4fl"),
            ),
            widgets=(
                WidgetSpec("size", "text", "Размер черновика (WxH)", default="1344x768"),
                WidgetSpec(
                    "ref_size",
                    "select",
                    "Размер референсов",
                    default="max",
                    options=(
                        {"value": "max", "label": ":max (по умолчанию, максимум деталей)"},
                        {"value": "match", "label": ":match (подгонка площади, мягче стиль)"},
                        {"value": "0.25mp", "label": ":0.25mp (стандарт превиза)"},
                    ),
                ),
                WidgetSpec(
                    "lms_preset",
                    "select",
                    "LMS Enhance 1×",
                    default="ours_taomate_ref",
                    options=(
                        {"value": "ours_taomate_ref", "label": "ours_taomate_ref (LMS 0.85, дефолт)"},
                        {"value": "author_lms", "label": "author_lms (LMS 1.0, цвет исходника)"},
                        {"value": "author_lms_13", "label": "author_lms_13 (LMS 1.3, макс. резкость)"},
                        {"value": "off", "label": "Выкл (быстрый сырой черновик)"},
                    ),
                ),
                WidgetSpec(
                    "lms_prompt_preset",
                    "select",
                    "Пресет промпта LMS",
                    default="author_photo",
                    options=(
                        {"value": "author_photo", "label": "Авторский · Фотореализм (по умолч.)"},
                        {"value": "cartoon_2d", "label": "2D-мультфильм / Рисовка"},
                        {"value": "stylized_3d", "label": "Стилизованное 3D / CGI"},
                        {"value": "neutral_preserve", "label": "Нейтральный (сохранить исходный стиль)"},
                        {"value": "preserve_dialogue", "label": "Диалоги / Липсинк"},
                        {"value": "custom", "label": "Свой промпт (Custom)"},
                    ),
                    section="advanced",
                ),
                WidgetSpec(
                    "lms_custom_prompt",
                    "multiline",
                    "Свой промпт LMS (перекрывает пресет)",
                    default="",
                    placeholder="Оставьте пустым для выбранного пресета или введите свой текст...",
                    section="advanced",
                ),
                WidgetSpec(
                    "lms_audio_mode",
                    "select",
                    "Звук внутри LMS",
                    default="auto",
                    options=(
                        {"value": "auto", "label": "Авто (из черновика для ours; generate для author)"},
                        {"value": "input", "label": "Из черновика MP4"},
                        {"value": "none", "label": "Без звука во время сэмплинга"},
                        {"value": "generate", "label": "Совместная генерация звука (author)"},
                    ),
                    section="advanced",
                ),
                WidgetSpec("seed", "seed", "Seed", default="202624", section="advanced"),
            ),
            resource="gpu",
            is_output=True,
            color="#0f766e",
            compile=_compile_to_previz,
            execute=_execute_to_previz,
        ),
    ),
)
