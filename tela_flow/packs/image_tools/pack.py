"""Image manipulation nodes pack (`image.crop`)."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from tela_flow.contracts import (
    NodeSpec,
    PORT_IMAGE,
    PackManifest,
    PortSpec,
    WidgetSpec,
)
from tela_flow.crop import crop_image_file
from tela_flow.pack_helpers import probe_image_dimensions, sha256_file, unique_target_path
from tela_flow.status import make_feature


def _compile_crop(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    img = inputs.get("image") or {}
    x = int(params.get("x") or 0)
    y = int(params.get("y") or 0)
    w = int(params.get("width") or 1344)
    h = int(params.get("height") or 576)
    snap32 = bool(params.get("snap_32", True))
    eff_w = max(32, (w // 32) * 32) if snap32 else w
    eff_h = max(32, (h // 32) * 32) if snap32 else h

    errs: list[str] = []
    if not isinstance(img, dict):
        errs.append("Ожидается входное изображение (IMAGE)")
    elif not img.get("pending"):
        p_str = str(img.get("path") or img.get("abs_path") or "")
        if not p_str or not Path(p_str).is_file():
            errs.append("Входное изображение отсутствует")
        else:
            dims = probe_image_dimensions(Path(p_str))
            if dims:
                sw, sh = dims
                if x < 0 or y < 0 or x + eff_w > sw or y + eff_h > sh:
                    errs.append(f"Область выреза ({x},{y} {eff_w}×{eff_h}) выходит за пределы {sw}×{sh}")

    feats = [
        make_feature("crop_box", f"Вырез {eff_w}×{eff_h}", "on", reason=f"x={x}, y={y}"),
        make_feature("snap32", "Сетка 32 px" if snap32 else "Свободный вырез", "on" if snap32 else "auto"),
    ]
    return {
        "effective": {
            "x": x,
            "y": y,
            "width": eff_w,
            "height": eff_h,
            "snap_32": snap32,
            "src_sha256": img.get("sha256", "") if isinstance(img, dict) else "",
        },
        "features": feats,
        "outputs_preview": {"image": {"pending": True, "width": eff_w, "height": eff_h}},
        "errors": errs,
    }


def _execute_crop(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    img = inputs.get("image") or {}
    src = Path(str(img.get("path") or img.get("abs_path") or ""))
    if not src.is_file():
        raise FileNotFoundError(f"Изображение для кадрирования не найдено: {src}")
    eff = ctx.plan_node["compiled"]["effective"]
    snap = 32 if eff["snap_32"] else 0
    stem = f"{ctx.node_id}_{src.stem}_{eff['width']}x{eff['height']}_{ctx.plan_node['cache_key'][:6]}"
    dst = unique_target_path(ctx.artifacts_dir, stem, ".png")
    res = crop_image_file(src, dst, x=eff["x"], y=eff["y"], width=eff["width"], height=eff["height"], snap=snap)
    digest = sha256_file(dst)
    out = {
        "path": str(dst),
        "abs_path": str(dst),
        "name": dst.name,
        "sha256": digest,
        "bytes": dst.stat().st_size,
        "width": res["width"],
        "height": res["height"],
    }
    return {"effective": {**eff, **res}, "outputs": {"image": out}}


PACK = PackManifest(
    pack_id="image_tools",
    name="Обработка и кадрирование изображений",
    version="1.0.0",
    description="Неразрушающее кадрирование изображений в графе с привязкой к 32 px сетке.",
    nodes=(
        NodeSpec(
            type_id="image.crop",
            version=1,
            pack_id="image_tools",
            title="Кадрирование (Crop)",
            category="Изображения",
            description="Неразрушающий вырез области изображения (x, y, W×H) для подачи в Draft / Tail / Ref.",
            inputs=(PortSpec("image", PORT_IMAGE, "Изображение", required=True),),
            outputs=(PortSpec("image", PORT_IMAGE, "Вырезанный кадр"),),
            widgets=(
                WidgetSpec("x", "int", "Смещение X (px)", default=0, min=0, max=8192, step=1),
                WidgetSpec("y", "int", "Смещение Y (px)", default=0, min=0, max=8192, step=1),
                WidgetSpec("width", "int", "Ширина (px)", default=1344, min=32, max=4096, step=32),
                WidgetSpec("height", "int", "Высота (px)", default=576, min=32, max=4096, step=32),
                WidgetSpec("snap_32", "bool", "Выравнивать на сетку 32 px", default=True),
            ),
            resource="cpu",
            color="#0284c7",
            compile=_compile_crop,
            execute=_execute_crop,
        ),
    ),
)
