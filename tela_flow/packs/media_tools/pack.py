"""Media preview, synchronized A/B compare, and clean export nodes pack (`media_tools`)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from tela_flow.contracts import (
    NodeSpec,
    PORT_ANY,
    PORT_IMAGE,
    PORT_VIDEO,
    PackManifest,
    PortSpec,
    WidgetSpec,
)
from tela_flow.pack_helpers import BIN_DIR, is_valid_video_file, sha256_file, unique_target_path
from tela_flow.sessions import copy_file_verified, sanitize_slug
from tela_flow.status import make_feature


def _compile_preview(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    media = inputs.get("media")
    has_media = isinstance(media, dict) and bool(media)
    return {
        "effective": {"mode": "passthrough"},
        "outputs_preview": {"media": media},
        "features": [
            make_feature("preview", "Превью готово" if has_media else "Нет входа", "on" if has_media else "off"),
        ],
        "errors": [],
    }


def _execute_preview(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    media = inputs.get("media") or {}
    if isinstance(media, dict) and media.get("draft_mp4") and not media.get("path"):
        media = {"path": media["draft_mp4"], "name": Path(media["draft_mp4"]).name}
    return {"effective": {"mode": "passthrough"}, "outputs": {"media": media}}


def _compile_compare(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    va = inputs.get("a") or {}
    vb = inputs.get("b") or {}
    layout = str(params.get("layout") or "ui_only")
    audio = str(params.get("audio") or "a")
    fast_preview = bool(ctx.get("fast_preview", False))
    errs: list[str] = []
    if not isinstance(va, dict) or not isinstance(vb, dict):
        errs.append("Compare требует два видеовхода (A и B)")
    elif not va.get("pending") and not vb.get("pending") and not fast_preview:
        if not va.get("path") or not Path(va["path"]).is_file():
            errs.append("Видео A отсутствует")
        if not vb.get("path") or not Path(vb["path"]).is_file():
            errs.append("Видео B отсутствует")
    mode_lbl = "Шторка UI" if layout == "ui_only" else f"MP4 ({layout})"
    return {
        "effective": {
            "layout": layout,
            "audio": audio,
            "a_sha256": va.get("sha256", "") if isinstance(va, dict) else "",
            "b_sha256": vb.get("sha256", "") if isinstance(vb, dict) else "",
        },
        "outputs_preview": {"video": {"pending": True, "ui_only": layout == "ui_only"}},
        "features": [make_feature("compare", mode_lbl, "on" if not errs else "missing")],
        "errors": errs,
    }


def _execute_compare(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    va = inputs.get("a") or {}
    vb = inputs.get("b") or {}
    layout = str(params.get("layout") or "ui_only")
    audio = str(params.get("audio") or "a")
    pa = Path(str(va.get("path") or ""))
    pb = Path(str(vb.get("path") or ""))
    if not pa.is_file() or not pb.is_file():
        raise FileNotFoundError("Compare требует оба существующих MP4 на входах A и B")

    compare_meta = {
        "layout": layout,
        "a": {"path": str(pa), "name": pa.name, "url": va.get("url", ""), "sha256": va.get("sha256") or sha256_file(pa)},
        "b": {"path": str(pb), "name": pb.name, "url": vb.get("url", ""), "sha256": vb.get("sha256") or sha256_file(pb)},
    }
    if layout == "ui_only":
        return {"effective": {"layout": layout, "audio": audio}, "outputs": {"video": compare_meta}}

    ffmpeg = BIN_DIR / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    out_mp4 = unique_target_path(ctx.outputs_dir, f"{ctx.node_id}_compare_{layout}", ".mp4")
    stack = "hstack=inputs=2" if layout == "hstack" else "vstack=inputs=2"
    amap = "1:a:0?" if audio == "b" else "0:a:0?"
    cmd = [
        str(ffmpeg),
        "-nostdin",
        "-v",
        "error",
        "-y",
        "-i",
        str(pa),
        "-i",
        str(pb),
        "-filter_complex",
        f"[0:v][1:v]scale2ref=iw:ih[va][vb];[va][vb]{stack}[v]",
        "-map",
        "[v]",
        "-map",
        amap,
        "-c:v",
        "libx264",
        "-crf",
        "16",
        "-preset",
        "fast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        "-movflags",
        "+faststart",
        str(out_mp4),
    ]
    rc, _ = ctx.run_subprocess(cmd, cwd=ctx.session_dir)
    if rc != 0 or not out_mp4.is_file():
        raise RuntimeError(f"FFmpeg compare render failed (rc={rc})")
    return {
        "effective": {"layout": layout, "audio": audio},
        "launch": {"backend": "ffmpeg", "worker": ffmpeg.name, "argv": cmd},
        "outputs": {
            "video": {
                **compare_meta,
                "path": str(out_mp4),
                "name": out_mp4.name,
                "sha256": sha256_file(out_mp4),
                "bytes": out_mp4.stat().st_size,
                "stamp_mp4": True,
            }
        },
    }


def _compile_export(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    v = inputs.get("video") or {}
    sub = sanitize_slug(str(params.get("subfolder") or "exports"), default="exports")
    fname = str(params.get("filename") or "").strip()
    fast_preview = bool(ctx.get("fast_preview", False))
    errs = []
    if not isinstance(v, dict):
        errs.append("Ожидается входное видео (VIDEO)")
    elif v.get("ui_only") or v.get("layout") == "ui_only":
        errs.append("Сравнение в режиме 'Шторка UI' не создаёт MP4-файл — выберите hstack или vstack для экспорта.")
    elif not v.get("pending") and not fast_preview:
        p_str = str(v.get("path") or "")
        if not p_str or not Path(p_str).is_file():
            errs.append("Входное видео для экспорта отсутствует")
        elif not is_valid_video_file(Path(p_str)):
            errs.append(f"Входной файл не является валидным видео: {Path(p_str).name}")
    return {
        "effective": {"subfolder": sub, "filename": fname, "src_sha256": v.get("sha256", "") if isinstance(v, dict) else ""},
        "outputs_preview": {"video": {"pending": True}},
        "features": [
            make_feature("embed", "MP4 Метаданные: ON", "on"),
            make_feature("dest", f"/{sub}/", "auto"),
        ],
        "errors": errs,
    }


def _execute_export(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    v = inputs.get("video") or {}
    src = Path(str(v.get("path") or ""))
    if not src.is_file():
        raise FileNotFoundError(f"Видео для экспорта не найдено: {src}")
    if not is_valid_video_file(src):
        raise ValueError(f"Файл не является корректным видео для экспорта: {src.name}")
    sub = sanitize_slug(str(params.get("subfolder") or "exports"), default="exports")
    raw_name = str(params.get("filename") or "").strip()
    stem = sanitize_slug(Path(raw_name).stem if raw_name else src.stem, default=src.stem)
    export_dir = ctx.outputs_dir / sub
    dst = unique_target_path(export_dir, stem, ".mp4")
    digest, size = copy_file_verified(src, dst)
    return {
        "effective": {"subfolder": sub, "filename": dst.name},
        "outputs": {"video": {"path": str(dst), "name": dst.name, "sha256": digest, "bytes": size, "stamp_mp4": True}},
    }


def _compile_frame_extract(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    v = inputs.get("video") or {}
    pos = str(params.get("position") or "last").strip().lower()
    t_sec = float(params.get("time_sec") or 0.0)
    fast_preview = bool(ctx.get("fast_preview", False))
    errs: list[str] = []
    if not isinstance(v, dict):
        errs.append("Ожидается входное видео (VIDEO)")
    elif v.get("ui_only") or v.get("layout") == "ui_only":
        errs.append("Нельзя извлечь кадр из режима 'Шторка UI' — подключите реальный MP4.")
    elif not v.get("pending") and not fast_preview:
        p_str = str(v.get("path") or v.get("abs_path") or "")
        if not p_str or not Path(p_str).is_file():
            errs.append("Входное видео отсутствует")
        elif not is_valid_video_file(Path(p_str)):
            errs.append(f"Входной файл не является валидным видео: {Path(p_str).name}")
    if pos not in ("first", "last", "time"):
        errs.append(f"Неизвестная позиция кадра: {pos}")
    if t_sec < 0:
        errs.append("Время кадра не может быть отрицательным")
    lbl = "Первый кадр" if pos == "first" else ("Последний кадр" if pos == "last" else f"Кадр @ {t_sec:g}с")
    return {
        "effective": {"position": pos, "time_sec": t_sec, "src_sha256": v.get("sha256", "") if isinstance(v, dict) else ""},
        "outputs_preview": {"image": {"pending": True}},
        "features": [make_feature("frame_pos", lbl, "on" if not errs else "incompatible")],
        "errors": errs,
    }


def _execute_frame_extract(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    import subprocess

    v = inputs.get("video") or {}
    src = Path(str(v.get("path") or v.get("abs_path") or ""))
    if not src.is_file():
        raise FileNotFoundError(f"Видео для извлечения кадра не найдено: {src}")
    pos = str(params.get("position") or "last").strip().lower()
    t_sec = float(params.get("time_sec") or 0.0)
    ffmpeg = BIN_DIR / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    if not ffmpeg.is_file():
        raise RuntimeError(f"Не найден ffmpeg.exe в {BIN_DIR}")
    dst = unique_target_path(ctx.artifacts_dir, f"{ctx.node_id}_frame_{pos}", ".png")
    cmd = [str(ffmpeg), "-nostdin", "-v", "error", "-y"]
    if pos == "last":
        cmd.extend(["-sseof", "-1", "-i", str(src), "-update", "1", str(dst)])
    elif pos == "time":
        cmd.extend(["-ss", f"{max(0.0, t_sec):g}", "-i", str(src), "-frames:v", "1", str(dst)])
    else:
        cmd.extend(["-i", str(src), "-frames:v", "1", str(dst)])
    rc, _ = ctx.run_subprocess(cmd, cwd=ctx.session_dir)
    if rc != 0 or not dst.is_file() or dst.stat().st_size == 0:
        raise RuntimeError(f"Не удалось извлечь кадр из {src.name} (rc={rc})")
    return {
        "effective": {"position": pos, "time_sec": t_sec},
        "launch": {"backend": "ffmpeg", "worker": ffmpeg.name, "argv": cmd},
        "outputs": {
            "image": {
                "path": str(dst),
                "abs_path": str(dst),
                "name": dst.name,
                "sha256": sha256_file(dst),
                "bytes": dst.stat().st_size,
            }
        },
    }


PACK = PackManifest(
    pack_id="media_tools",
    name="Превью, сравнение A/B и экспорт",
    version="1.1.0",
    description="Встроенные просмотрщики, синхронное сравнение A/B-шторкой и экспорт MP4 с метаданными.",
    nodes=(
        NodeSpec(
            type_id="media.preview",
            version=1,
            pack_id="media_tools",
            title="Превью",
            category="Медиа и вывод",
            description="Быстрый узел просмотра результата любой ветки.",
            inputs=(PortSpec("media", PORT_ANY, "Медиа", required=True, accepts=(PORT_VIDEO, PORT_IMAGE)),),
            outputs=(PortSpec("media", PORT_ANY, "Медиа"),),
            resource="cpu",
            is_output=True,
            color="#334155",
            compile=_compile_preview,
            execute=_execute_preview,
        ),
        NodeSpec(
            type_id="media.compare",
            version=1,
            pack_id="media_tools",
            title="Сравнение A / B",
            category="Медиа и вывод",
            description="Синхронный плеер со шторкой в UI или склейка side-by-side MP4.",
            inputs=(
                PortSpec("a", PORT_VIDEO, "Видео A", required=True),
                PortSpec("b", PORT_VIDEO, "Видео B", required=True),
            ),
            outputs=(PortSpec("video", PORT_VIDEO, "Сравнение"),),
            widgets=(
                WidgetSpec(
                    "layout",
                    "select",
                    "Режим",
                    default="ui_only",
                    options=(
                        {"value": "ui_only", "label": "Интерактивная шторка в UI (мгновенно)"},
                        {"value": "hstack", "label": "Рендер MP4 бок о бок (hstack)"},
                        {"value": "vstack", "label": "Рендер MP4 сверху-снизу (vstack)"},
                    ),
                ),
                WidgetSpec("audio", "select", "Звук (для рендера MP4)", default="a", options=("a", "b"), section="advanced"),
            ),
            resource="cpu",
            is_output=True,
            color="#4338ca",
            compile=_compile_compare,
            execute=_execute_compare,
        ),
        NodeSpec(
            type_id="media.export",
            version=1,
            pack_id="media_tools",
            title="Экспорт MP4",
            category="Медиа и вывод",
            description="Сохраняет итоговый MP4 с вшитым графом в подпапку exports/.",
            inputs=(PortSpec("video", PORT_VIDEO, "Видео", required=True),),
            outputs=(PortSpec("video", PORT_VIDEO, "Финальный MP4"),),
            widgets=(
                WidgetSpec("filename", "text", "Имя файла", default="", placeholder="например, sofia_final"),
                WidgetSpec("subfolder", "text", "Подпапка", default="exports", section="advanced"),
            ),
            resource="cpu",
            is_output=True,
            color="#1e40af",
            compile=_compile_export,
            execute=_execute_export,
        ),
        NodeSpec(
            type_id="media.frame_extract",
            version=1,
            pack_id="media_tools",
            title="Извлечь кадр (PNG)",
            category="Медиа и вывод",
            description="Достаёт первый, последний или произвольный кадр из видео (для FL2VA, Inpaint, ControlNet).",
            inputs=(PortSpec("video", PORT_VIDEO, "Видео", required=True),),
            outputs=(PortSpec("image", PORT_IMAGE, "Кадр (PNG)"),),
            widgets=(
                WidgetSpec(
                    "position",
                    "select",
                    "Позиция кадра",
                    default="last",
                    options=(
                        {"value": "first", "label": "Первый кадр (0.0 с)"},
                        {"value": "last", "label": "Последний кадр (для связки клипов)"},
                        {"value": "time", "label": "По времени (сек)"},
                    ),
                ),
                WidgetSpec("time_sec", "float", "Время (с)", default=0.0, min=0.0, max=600.0, step=0.1),
            ),
            resource="cpu",
            color="#0284c7",
            compile=_compile_frame_extract,
            execute=_execute_frame_extract,
        ),
    ),
)
