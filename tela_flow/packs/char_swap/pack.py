"""Character & Garment Swap Suite pack (`char.swap`, `wearact.tryon`).

Exposes all benchmarked systems from knowledge_base/09_character_and_garment_swap:
  - Primary default: OpenJutsu Grey Mannequin + base_25 (12/12 cuts locked on 15s/362f)
  - Fallback: Viggle Remake FRO 0.98 (6-step FL2VA, DiT 28.6s on s1)
  - Variants: Alissonerdx Preprocessor Map v1.0, Akatz v1.5, Kobe v1, Alissonerdx v1.1, Base25 soft
  - Clothing preset: WearAct-480p (Wan2.2-5B + T5 offload, 58.8s / 6.16 fps on 362f)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from tela_flow.contracts import (
    NodeSpec,
    PORT_IMAGE,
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
import char_swap_runner as csr  # noqa: E402
import wearact_tryon as wt  # noqa: E402


def _health_check() -> dict[str, Any]:
    h = csr.check_swap_systems_health(bin_dir=BIN_DIR)
    ready_n = sum(1 for s in h["systems"] if s["ready"])
    missing: list[str] = []
    for s in h["systems"]:
        if s["id"] in (csr.DEFAULT_SWAP_SYSTEM, csr.FALLBACK_SWAP_SYSTEM) and not s["ready"]:
            missing.extend(s["missing"])
    return {
        "ok": not missing,
        "missing": sorted(set(missing)),
        "notes": [f"{ready_n}/{len(h['systems'])} swap/garment systems ready (default={csr.DEFAULT_SWAP_SYSTEM})"],
    }


def _compile_char_swap(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    errs: list[str] = []
    warns: list[str] = []
    engine = str(params.get("engine") or csr.DEFAULT_SWAP_SYSTEM).strip()
    if engine not in csr.SWAP_SYSTEMS or engine == "wearact_tryon":
        errs.append(f"Неизвестный движок замены персонажа: {engine!r}")
        engine = csr.DEFAULT_SWAP_SYSTEM
    spec = csr.SWAP_SYSTEMS[engine]
    masks_npz = str(params.get("masks_npz") or "").strip()
    track_text = str(params.get("track_text") or "").strip()
    if spec["needs_mask"] and not masks_npz and not track_text:
        errs.append(f"Пресет {engine} требует маску: укажите masks_npz или track_text (напр. 'man holding gun').")
    vin = inputs.get("video") or {}
    if not isinstance(vin, dict) or (not vin.get("path") and not vin.get("pending")):
        errs.append("Не подключено входное видео (video).")
    refs = inputs.get("references") or []
    if not refs:
        warns.append("Подключите минимум 1 фото персонажа (references, :max).")
    raw_dc = params.get("detail_contrast")
    dc = float(spec["default_detail_contrast"]) if (raw_dc is None or raw_dc == "") else float(raw_dc)
    full_frame = bool(params.get("full_frame", spec["default_full_frame"]))
    vae_decode = str(params.get("vae_decode") or "auto").strip().lower()
    if vae_decode not in ("auto", "fp16", "int8"):
        vae_decode = "auto"

    if not spec["needs_mask"]:
        warns.append(
            f"Безмасковый пресет {engine}: лучше всего работает на одиночных планах <= {spec['recommended_max_frames']}f. "
            "На длинных многосклеечных видео (>124f) используйте OpenJutsu Grey Mannequin."
        )

    eff = {
        "engine": engine,
        "masks_npz": masks_npz,
        "track_text": track_text,
        "full_frame": full_frame,
        "detail_contrast": dc,
        "prompt_neg": str(params.get("prompt_neg") or "blurry, deformed, duplicate head, original dark jacket, human face, harsh seam, floating halo").strip(),
        "vae_decode": vae_decode,
        "seed": str(params.get("seed") or "202622"),
    }
    feats = [
        make_feature("engine", spec["short_title"], "on"),
        make_feature("mask", "Маска SAM3" if spec["needs_mask"] else "Без маски", "on" if spec["needs_mask"] else "off"),
        make_feature("dc", f"VHS DC: {dc:g}", "on" if abs(dc) > 1e-4 else "off"),
        make_feature("spark", "Spark: OFF", "off"),
    ]
    return {
        "effective": eff,
        "models": [spec["ckpt_rel"]] + ([spec["lora_rel"]] if spec["lora_rel"] else []),
        "worker_fingerprint": f"char_swap_runner:{engine}:v1",
        "outputs_preview": {"video": {"pending": True}},
        "features": feats,
        "warnings": warns,
        "errors": errs,
    }


def _execute_char_swap(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    eff = dict(ctx.plan_node["compiled"]["effective"])
    in_mp4 = Path(str((inputs.get("video") or {}).get("path") or ""))
    if not in_mp4.is_file():
        raise FileNotFoundError(f"Входное видео не найдено: {in_mp4}")

    prompt_in = inputs.get("prompt") or {}
    prompt_path = Path(str(prompt_in.get("path") or ""))
    if not prompt_path.is_file():
        pt = str(prompt_in.get("text") or "").strip()
        if not pt:
            raise ValueError("Не передан промт на вход Character Swap")
        prompt_path = ctx.artifacts_dir / f"{ctx.node_id}_swap_prompt.txt"
        prompt_path.write_text(pt + "\n", encoding="utf-8")

    out_mp4 = unique_target_path(ctx.outputs_dir, f"{ctx.node_id}_{eff['engine']}_{ctx.plan_node['cache_key'][:8]}", ".mp4")
    work_dir = ctx.artifacts_dir / f"{ctx.node_id}_swap_work"
    py = str(csr.DEFAULT_COMFY_PY if csr.DEFAULT_COMFY_PY.is_file() else "python")
    cmd = [
        py, "-B", "-u", str(ROOT / "tools" / "char_swap_runner.py"), "run",
        "--system", eff["engine"],
        "--input", str(in_mp4),
        "--prompt-file", str(prompt_path),
        "--output", str(out_mp4),
        "--work-dir", str(work_dir),
        "--detail-contrast", f"{float(eff['detail_contrast']):g}",
        "--prompt-neg", eff["prompt_neg"],
        "--vae-decode", eff["vae_decode"],
        "--seed", str(eff["seed"]),
        "--device", str(getattr(ctx, "gpu_device", 0)),
    ]
    cmd.append("--full-frame" if eff["full_frame"] else "--no-full-frame")
    if eff["masks_npz"]:
        cmd.extend(["--masks", eff["masks_npz"]])
    elif eff["track_text"]:
        cmd.extend(["--text", eff["track_text"]])
    for r in inputs.get("references") or []:
        if isinstance(r, dict) and r.get("abs_path"):
            cmd.extend(["--ref", str(r["abs_path"])])

    env = ctx.make_env(extra={"TELA_CACHE": r"V:\Tela_Cache", "TELA_VRAM_BUDGET": "18gb", "TELA_GPU_LIMIT": "80"})
    rc, lines = ctx.run_subprocess(cmd, env=env, cwd=ROOT)
    if rc != 0 or not out_mp4.is_file():
        raise RuntimeError(f"Character Swap ({eff['engine']}) завершился с ошибкой (rc={rc})")

    outs: dict[str, Any] = {
        "video": {"path": str(out_mp4), "name": out_mp4.name, "sha256": sha256_file(out_mp4), "bytes": out_mp4.stat().st_size, "stamp_mp4": True}
    }
    rep_file = out_mp4.with_suffix(".report.json")
    if rep_file.is_file():
        import json as _json
        try:
            rj = _json.loads(rep_file.read_text(encoding="utf-8"))
            for key in ("mask_preview_mp4", "mask_preview_jpg"):
                pv = Path(str(rj.get(key) or ""))
                if pv.is_file():
                    outs[key] = {"path": str(pv), "name": pv.name, "bytes": pv.stat().st_size}
        except (OSError, ValueError):
            pass
    return {"effective": eff, "launch": {"backend": "native_cli", "worker": "char_swap_runner.py", "argv": cmd}, "models": ctx.plan_node["compiled"]["models"], "telemetry": parse_tela_telemetry(lines), "outputs": outs}


def _compile_wearact(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    errs: list[str] = []
    warns: list[str] = []
    wh = wt.check_wearact_health()
    if not wh["ok"]:
        errs.append("Не установлены веса/код WearAct-480p: " + ", ".join(wh["missing"]))
    vin = inputs.get("video") or {}
    if not isinstance(vin, dict) or (not vin.get("path") and not vin.get("pending")):
        errs.append("Не подключено входное видео (video).")
    gin = inputs.get("garment") or {}
    if not isinstance(gin, dict) or (not gin.get("abs_path") and not gin.get("path") and not gin.get("pending")):
        errs.append("Не подключено фото одежды (garment).")
    eff = {
        "width": int(params.get("width") or 0),
        "height": int(params.get("height") or 0),
        "seed": str(params.get("seed") or "202622"),
        "save_compare": bool(params.get("save_compare", True)),
        "keep_audio": bool(params.get("keep_audio", True)),
    }
    return {
        "effective": eff,
        "models": [str(wt.DEFAULT_CHECKPOINT)],
        "worker_fingerprint": "wearact_tryon:v1",
        "outputs_preview": {"video": {"pending": True}, "compare_video": {"pending": True}},
        "features": [
            make_feature("engine", "WearAct-480p (4→2 ш.)", "on"),
            make_feature("t5", "T5 Offload (24GB OK)", "on"),
            make_feature("audio", "Audio: copy" if eff["keep_audio"] else "Audio: off", "on" if eff["keep_audio"] else "off"),
        ],
        "warnings": warns,
        "errors": errs,
    }


def _execute_wearact(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    eff = dict(ctx.plan_node["compiled"]["effective"])
    in_mp4 = Path(str((inputs.get("video") or {}).get("path") or ""))
    gin = inputs.get("garment") or {}
    garment_path = Path(str(gin.get("abs_path") or gin.get("path") or ""))
    prompt_in = inputs.get("prompt") or {}
    pt = str(prompt_in.get("text") or "").strip()
    if not pt and prompt_in.get("path"):
        pp = Path(str(prompt_in["path"]))
        if pp.is_file():
            pt = pp.read_text(encoding="utf-8").strip()
    prompt_file = ctx.artifacts_dir / f"{ctx.node_id}_wearact_prompt.txt"
    prompt_file.write_text((pt or "Replace the person's outfit with the garment in [image1].") + "\n", encoding="utf-8")

    out_mp4 = unique_target_path(ctx.outputs_dir, f"{ctx.node_id}_wearact_{ctx.plan_node['cache_key'][:8]}", ".mp4")
    cmp_mp4 = unique_target_path(ctx.outputs_dir, f"{ctx.node_id}_wearact_cmp_{ctx.plan_node['cache_key'][:8]}", ".mp4") if eff["save_compare"] else None
    py = str(csr.DEFAULT_COMFY_PY if csr.DEFAULT_COMFY_PY.is_file() else "python")
    cmd = [
        py, "-B", "-u", str(ROOT / "tools" / "wearact_tryon.py"),
        "--input-video", str(in_mp4),
        "--reference-image", str(garment_path),
        "--prompt-file", str(prompt_file),
        "--output-video", str(out_mp4),
        "--width", str(eff["width"]),
        "--height", str(eff["height"]),
        "--seed", str(eff["seed"]),
        "--device", f"cuda:{getattr(ctx, 'gpu_device', 0)}",
    ]
    if cmp_mp4 is not None:
        cmd.extend(["--compare-video", str(cmp_mp4)])
    if not eff["keep_audio"]:
        cmd.append("--no-audio")

    env = ctx.make_env(extra={"TELA_CACHE": r"V:\Tela_Cache"})
    rc, lines = ctx.run_subprocess(cmd, env=env, cwd=ROOT)
    if rc != 0 or not out_mp4.is_file():
        raise RuntimeError(f"WearAct-480p завершился с ошибкой (rc={rc})")

    outs: dict[str, Any] = {
        "video": {"path": str(out_mp4), "name": out_mp4.name, "sha256": sha256_file(out_mp4), "bytes": out_mp4.stat().st_size, "stamp_mp4": True},
    }
    if cmp_mp4 is not None and cmp_mp4.is_file():
        outs["compare_video"] = {"path": str(cmp_mp4), "name": cmp_mp4.name, "sha256": sha256_file(cmp_mp4), "bytes": cmp_mp4.stat().st_size, "stamp_mp4": True}
    return {"effective": eff, "launch": {"backend": "native_cli", "worker": "wearact_tryon.py", "argv": cmd}, "models": [str(wt.DEFAULT_CHECKPOINT)], "telemetry": parse_tela_telemetry(lines), "outputs": outs}


PACK = PackManifest(
    pack_id="char_swap",
    name="Замена персонажа и одежды (OpenJutsu / Viggle / WearAct)",
    version="1.0.0",
    description="Единый набор проверенных систем замены персонажа (основной: OpenJutsu Grey Mannequin, запасной: Viggle FRO, варианты: PrepMap/Akatz/Kobe/Alisson/Base25) и пресет одежды WearAct-480p.",
    health_check=_health_check,
    nodes=(
        NodeSpec(
            type_id="char.swap",
            version=1,
            pack_id="char_swap",
            title="Character Swap Suite",
            category="Замена персонажа",
            description="Основной пресет — OpenJutsu Grey Mannequin + base_25 (12/12 склеек на 15s). Запасной — Viggle Remake FRO 0.98 (6 ш., быстрый). Варианты: Preprocessor Map v1.0, Akatz v1.5, Kobe v1, Alissonerdx v1.1, Base25 soft.",
            inputs=(
                PortSpec("video", PORT_VIDEO, "Исходное видео", required=True),
                PortSpec("prompt", PORT_PROMPT, "Промпт замены", required=True),
                PortSpec("references", PORT_IMAGES, "Фото персонажа (:max)", required=True),
            ),
            outputs=(PortSpec("video", PORT_VIDEO, "Готовое видео"),),
            widgets=(
                WidgetSpec(
                    "engine",
                    "select",
                    "Система замены",
                    default=csr.DEFAULT_SWAP_SYSTEM,
                    options=tuple(
                        {"value": sid, "label": s["title"]}
                        for sid, s in csr.SWAP_SYSTEMS.items()
                        if sid != "wearact_tryon"
                    ),
                ),
                WidgetSpec("track_text", "text", "Кого отследить (EN, SAM3)", default="man holding gun", placeholder="man holding gun / person"),
                WidgetSpec("masks_npz", "text", "Готовая маска .npz (опц.)", default="", section="advanced"),
                WidgetSpec("full_frame", "bool", "1-проходный полный кадр (15s без швов)", default=True, section="advanced"),
                WidgetSpec("detail_contrast", "slider", "ImageDetailContrast (-0.2 = VHS)", default=-0.2, min=-0.5, max=0.5, step=0.05, section="advanced"),
                WidgetSpec("prompt_neg", "text", "Негативный промпт (CFG > 1)", default="blurry, deformed, duplicate head, original dark jacket, human face, harsh seam, floating halo", section="advanced"),
                WidgetSpec(
                    "vae_decode",
                    "select",
                    "Декодер Video VAE",
                    default="auto",
                    options=(
                        {"value": "auto", "label": "Авто (H3-VAE-MT FP16)"},
                        {"value": "fp16", "label": "FP16"},
                        {"value": "int8", "label": "INT8 ConvRot"},
                    ),
                    section="advanced",
                ),
                WidgetSpec("seed", "seed", "Seed", default="202622", section="advanced"),
            ),
            resource="gpu",
            is_output=True,
            color="#15803d",
            compile=_compile_char_swap,
            execute=_execute_char_swap,
        ),
        NodeSpec(
            type_id="wearact.tryon",
            version=1,
            pack_id="char_swap",
            title="WearAct-480p · Замена одежды",
            category="Замена персонажа",
            description="Виртуальная примерка сложной одежды (Wan2.2-5B каузальный 4→2 ш., T5 offload): меняет только костюм с сохранением лица, рук, оружия и склеек (58.8s / 362f).",
            inputs=(
                PortSpec("video", PORT_VIDEO, "Исходное видео", required=True),
                PortSpec("garment", PORT_IMAGE, "Фото одежды", required=True),
                PortSpec("prompt", PORT_PROMPT, "Описание костюма ([image1])", required=False),
            ),
            outputs=(
                PortSpec("video", PORT_VIDEO, "Видео с новой одеждой"),
                PortSpec("compare_video", PORT_VIDEO, "Сравнение 3 панели"),
            ),
            widgets=(
                WidgetSpec("width", "int", "Ширина px (0 = авто 480p)", default=0, min=0, max=1280, step=32, section="advanced"),
                WidgetSpec("height", "int", "Высота px (0 = авто 480p)", default=0, min=0, max=1280, step=32, section="advanced"),
                WidgetSpec("save_compare", "bool", "Сохранить 3-панельное сравнение", default=True),
                WidgetSpec("keep_audio", "bool", "Сохранить исходный звук AAC", default=True),
                WidgetSpec("seed", "seed", "Seed", default="202622", section="advanced"),
            ),
            resource="gpu",
            is_output=True,
            color="#0369a1",
            compile=_compile_wearact,
            execute=_execute_wearact,
        ),
    ),
)
