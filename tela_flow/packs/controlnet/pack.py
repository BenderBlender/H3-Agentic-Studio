"""ControlNet Union 2.0 spatial/motion guidance pack (`controlnet.union`)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from tela_flow.catalog import CONTROLNET_REL, resolve_catalog_model, scan_catalog
from tela_flow.contracts import (
    NodeSpec,
    PORT_CONTROLNET,
    PORT_IMAGE,
    PORT_VIDEO,
    PackManifest,
    PortSpec,
    WidgetSpec,
)
from tela_flow.pack_helpers import resolve_v_models_root, sha256_file
from tela_flow.status import make_feature


def _default_cnet_path() -> Path:
    cat = scan_catalog()
    for m in cat["models"]:
        if m["kind"] == "controlnet" and m["compatible"] and m["installed"]:
            return Path(m["abs_path"])
    return resolve_v_models_root() / CONTROLNET_REL


def _health_check() -> dict[str, Any]:
    p = _default_cnet_path()
    missing = [] if p.is_file() else [str(p)]
    return {"ok": not missing, "missing": missing, "notes": [f"controlnet={p.name}"]}


def _compile_controlnet(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    media = inputs.get("media") or {}
    model_val = str(params.get("model") or "auto").strip()
    strength = float(params.get("strength") if params.get("strength") is not None else 1.0)
    start = float(params.get("start") if params.get("start") is not None else 0.0)
    end = float(params.get("end") if params.get("end") is not None else 0.75)

    errs: list[str] = []
    if model_val in ("", "auto"):
        model_path = _default_cnet_path()
        if not model_path.is_file():
            errs.append(f"Не найдены веса ControlNet Union 2.0 INT8: {model_path}")
        model_item = None
    else:
        model_path_opt, model_item, m_err = resolve_catalog_model(model_val, "controlnet", allow_auto=False, allow_none=False)
        model_path = model_path_opt or _default_cnet_path()
        if m_err:
            errs.append(m_err)

    if strength < 0 or strength != strength:
        errs.append("Сила ControlNet должна быть >= 0")
    if not (0.0 <= start < end <= 1.0):
        errs.append(f"Диапазон ControlNet требует 0 ≤ start < end ≤ 1 (получено {start:g}..{end:g})")

    media_path = ""
    media_sha = ""
    if not isinstance(media, dict):
        errs.append("Подключите карту глубины / позы / краёв (IMAGE или VIDEO)")
    elif not media.get("pending"):
        media_path = str(media.get("path") or media.get("abs_path") or "")
        media_sha = str(media.get("sha256") or "")
        if not media_path or not Path(media_path).is_file():
            errs.append("Файл контрольной карты (depth/pose/edge) не подключён или отсутствует")

    installed = model_path.is_file()
    feats = [
        make_feature(
            "cnet_weights",
            "Union 2.0 INT8 ✓" if installed else "Union 2.0 отсутствует",
            "on" if installed else "missing",
            reason=str(model_path),
            available=installed,
        ),
        make_feature(
            "cnet_params",
            f"Вес {strength:g} · {start:g}–{end:g}",
            "on" if installed and not errs else "warn",
            reason="Требует Tela Native INT8/BF16, 1 окно, Cache OFF",
        ),
    ]
    payload = {
        "pending": bool(isinstance(media, dict) and media.get("pending")),
        "model_path": str(model_path),
        "model_name": model_path.name,
        "media_path": media_path,
        "media_sha256": media_sha,
        "strength": strength,
        "start": start,
        "end": end,
    }
    return {
        "effective": payload,
        "models": [str(model_path)] if installed else [],
        "worker_fingerprint": model_path.name,
        "features": feats,
        "outputs_preview": {"control": payload},
        "errors": errs,
    }


def _execute_controlnet(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    media = inputs.get("media") or {}
    eff = dict(ctx.plan_node["compiled"]["effective"])
    mpath = str(media.get("path") or media.get("abs_path") or eff.get("media_path") or "")
    if not mpath or not Path(mpath).is_file():
        raise FileNotFoundError(f"Контрольный файл для ControlNet не найден: {mpath}")
    cnet_p = Path(eff["model_path"])
    if not cnet_p.is_file():
        raise FileNotFoundError(f"Веса ControlNet не найдены: {cnet_p}")
    out_payload = {
        **eff,
        "media_path": mpath,
        "media_sha256": media.get("sha256") or sha256_file(Path(mpath)),
        "model_sha256": sha256_file(cnet_p),
    }
    return {"effective": out_payload, "models": [str(cnet_p)], "outputs": {"control": out_payload}}


PACK = PackManifest(
    pack_id="controlnet",
    name="ControlNet Union 2.0 (Структура и движение)",
    version="1.0.0",
    description="Управление структурой, позой или глубиной через MiniMax-H3 ControlNet Union 2.0 INT8.",
    health_check=_health_check,
    nodes=(
        NodeSpec(
            type_id="controlnet.union",
            version=1,
            pack_id="controlnet",
            title="ControlNet Union 2.0",
            category="Управление движением",
            description="Подключает карту depth/pose/edge в Tela 0.5.20 (INT8/BF16, 1 окно, Cache OFF).",
            inputs=(PortSpec("media", PORT_IMAGE, "Карта (Фото/Видео)", required=True, accepts=(PORT_VIDEO,)),),
            outputs=(PortSpec("control", PORT_CONTROLNET, "ControlNet"),),
            widgets=(
                WidgetSpec("model", "model_select", "Модель ControlNet", default="auto", model_kind="controlnet"),
                WidgetSpec("strength", "slider", "Сила влияния", default=1.0, min=0.0, max=2.0, step=0.05),
                WidgetSpec("start", "slider", "Старт (% шагов)", default=0.0, min=0.0, max=0.95, step=0.05),
                WidgetSpec("end", "slider", "Стоп (% шагов)", default=0.75, min=0.05, max=1.0, step=0.05),
            ),
            resource="cpu",
            color="#0e7490",
            compile=_compile_controlnet,
            execute=_execute_controlnet,
        ),
    ),
)
