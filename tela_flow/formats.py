"""Shared video format presets, custom WxH grid alignment (32 px / 16 px latent), and resolution helpers."""

from __future__ import annotations

import math
import re
from typing import Any


MIN_DIM = 256
MAX_DIM = 4096
GRID_STEP = 32
LATENT_CELL = 16

ASPECT_RATIOS = ("21:9", "16:9", "9:16", "4:3", "3:4", "1:1")
ASPECT_CHOICES = ASPECT_RATIOS

DRAFT_MP_OPTIONS = (
    {"value": "native", "label": "Стандарт H3"},
    {"value": "0.5", "label": "0.5 MP (быстрый)"},
    {"value": "0.7", "label": "0.7 MP"},
    {"value": "0.98", "label": "1.0 MP (HD)"},
    {"value": "1.5", "label": "1.5 MP"},
)

NATIVE_MP_OPTIONS = (
    {"value": "native", "label": "Стандарт Tela"},
    {"value": "0.5", "label": "0.5 MP"},
    {"value": "0.7", "label": "0.7 MP"},
    {"value": "0.98", "label": "1.0 MP (HD)"},
    {"value": "1.5", "label": "1.5 MP"},
    {"value": "2.0", "label": "2.0 MP"},
)

REFINE_MP_OPTIONS = (
    {"value": "auto", "label": "Эталон 2K"},
    {"value": "1.5", "label": "1.5 MP"},
    {"value": "2.0", "label": "2.0 MP"},
)

STILL_MP_OPTIONS = (
    {"value": "1mp", "label": "1 MP (быстро)"},
    {"value": "2mp", "label": "2 MP (HD)"},
    {"value": "4mp", "label": "4 MP (макс. деталь)"},
)

STILL_SIZE_MAP: dict[str, dict[str, str]] = {
    "1mp": {"21:9": "1536x640", "16:9": "1344x768",  "9:16": "768x1344",  "4:3": "1152x864",  "3:4": "864x1152",  "1:1": "1024x1024"},
    "2mp": {"21:9": "2176x928", "16:9": "1920x1088", "9:16": "1088x1920", "4:3": "1664x1248", "3:4": "1248x1664", "1:1": "1408x1408"},
    "4mp": {"21:9": "3072x1312","16:9": "2688x1536", "9:16": "1536x2688", "4:3": "2304x1728", "3:4": "1728x2304", "1:1": "2048x2048"},
}

# Official 32-multiple video resolution ladder extended deterministically with 21:9 cinema sizes
VIDEO_SIZE_MAP: dict[str, dict[str, str]] = {
    "0.38": {"21:9": "992x416",  "16:9": "832x480",  "9:16": "480x832",  "4:3": "704x544",  "3:4": "544x704",  "1:1": "608x608"},
    "0.4":  {"21:9": "992x448",  "16:9": "832x480",  "9:16": "480x832",  "4:3": "736x544",  "3:4": "544x736",  "1:1": "640x640"},
    "0.5":  {"21:9": "1088x480", "16:9": "928x544",  "9:16": "544x928",  "4:3": "832x608",  "3:4": "608x832",  "1:1": "704x704"},
    "0.57": {"21:9": "1152x512", "16:9": "1024x576", "9:16": "576x1024", "4:3": "864x640",  "3:4": "640x864",  "1:1": "768x768"},
    "0.7":  {"21:9": "1280x544", "16:9": "1120x640", "9:16": "640x1120", "4:3": "960x736",  "3:4": "736x960",  "1:1": "832x832"},
    "0.98": {"21:9": "1536x672", "16:9": "1312x736", "9:16": "736x1312", "4:3": "1152x864", "3:4": "864x1152", "1:1": "992x992"},
    "1.5":  {"21:9": "1888x800", "16:9": "1632x928", "9:16": "928x1632", "4:3": "1408x1056","3:4": "1056x1408","1:1": "1216x1216"},
    "2.0":  {"21:9": "2176x928", "16:9": "1888x1056","9:16": "1056x1888","4:3": "1632x1216","3:4": "1216x1632","1:1": "1408x1408"},
}

# Exact historical defaults preserved untouched for saved v1 workflows
LEGACY_H3_SIZES: dict[str, tuple[str, str]] = {
    "16:9": ("1344x768", "2560x1440"),
    "21:9": ("1344x576", "2688x1152"),
}

LEGACY_NATIVE_SIZES: dict[str, str] = {
    "16:9": "1344x768",
    "21:9": "1344x576",
    "9:16": "768x1344",
    "4:3": "1152x864",
    "3:4": "864x1152",
    "1:1": "960x960",
}

PRESET_DRAFT_PAIR_SIZES: dict[str, tuple[str, str]] = {
    "21:9": ("1344x576", "2688x1152"),
    "16:9": ("1344x768", "2560x1440"),
    "9:16": ("768x1344", "1440x2560"),
    "4:3":  ("1152x864", "2304x1728"),
    "3:4":  ("864x1152", "1728x2304"),
    "1:1":  ("960x960",  "1920x1920"),
}

_SIZE_RE = re.compile(r"^\s*(\d{2,4})\s*[xX×]\s*(\d{2,4})\s*$")


def align32(val: float | int) -> int:
    snapped = int(math.floor(float(val) / GRID_STEP + 0.5)) * GRID_STEP
    return max(MIN_DIM, min(MAX_DIM, snapped))


def parse_size(raw: Any) -> tuple[int, int] | None:
    if not raw or not isinstance(raw, str):
        return None
    m = _SIZE_RE.match(raw)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


def validate_grid_size(w: int, h: int) -> list[str]:
    errs: list[str] = []
    if w < MIN_DIM or h < MIN_DIM:
        errs.append(f"Минимальный размер видео {MIN_DIM}×{MIN_DIM} (получено {w}×{h})")
    if w > MAX_DIM or h > MAX_DIM:
        errs.append(f"Максимальный размер видео {MAX_DIM}×{MAX_DIM} (получено {w}×{h})")
    if w % GRID_STEP != 0 or h % GRID_STEP != 0:
        errs.append(
            f"Ширина и высота должны быть кратны {GRID_STEP} px для тайловой сетки H3 "
            f"(получено {w}×{h}, ближайшее: {align32(w)}×{align32(h)})"
        )
    return errs


def size_metrics(w: int, h: int) -> dict[str, Any]:
    lat_w = w // LATENT_CELL
    lat_h = h // LATENT_CELL
    aligned = (w >= MIN_DIM and h >= MIN_DIM and w <= MAX_DIM and h <= MAX_DIM and w % GRID_STEP == 0 and h % GRID_STEP == 0)
    tiles_ok = aligned and (max(lat_w, lat_h) // 4) * 2 >= 4
    return {
        "width": w,
        "height": h,
        "size": f"{w}x{h}",
        "mp": round((w * h) / 1_000_000, 3),
        "latent_w": lat_w,
        "latent_h": lat_h,
        "dit_w": lat_w // 2,
        "dit_h": lat_h // 2,
        "aligned32": aligned,
        "tiles_ok": tiles_ok,
    }


def suggest_2k_size(draft_w: int, draft_h: int) -> tuple[int, int]:
    """Propose a 2K 32-aligned target size matching the draft's orientation/aspect."""
    if draft_w * draft_h > 0:
        # Match Open H3 canonical targets for exact 16:9 / 21:9 drafts
        key = f"{draft_w}x{draft_h}"
        if key == "1344x768":
            return 2560, 1440
        if key == "1344x576":
            return 2688, 1152
    tw = min(MAX_DIM, max(draft_w, align32(draft_w * 2)))
    th = min(MAX_DIM, max(draft_h, align32(draft_h * 2)))
    return tw, th


def _norm_mp_key(raw: Any, default: str = "native") -> str:
    txt = str(raw if raw is not None else default).strip().lower()
    if txt.endswith("mp"):
        txt = txt[:-2].strip()
    if txt in ("1", "1.0", "0.8"):
        return "0.98" if txt in ("1", "1.0") else "native"
    return txt or default


def resolve_draft_sizes(params: dict[str, Any], raw_params: dict[str, Any] | None = None) -> tuple[str, str, list[str]]:
    """Resolve `(draft_size, default_2k_output_size, errors)` preserving legacy #10 exact behavior."""
    errs: list[str] = []
    aspect = str(params.get("aspect") or "21:9")
    size_mode = str(params.get("size_mode") or "legacy").strip().lower()
    raw = raw_params if raw_params is not None else params
    legacy_mode = size_mode in ("legacy", "legacy_aspect", "aspect_default", "")

    if legacy_mode or ("size_mode" not in raw and not params.get("custom_size")):
        pair = PRESET_DRAFT_PAIR_SIZES.get(aspect)
        if not pair:
            return "1344x576", "2688x1152", [f"Неподдерживаемый формат черновика: {aspect}"]
        return pair[0], pair[1], []

    if size_mode == "custom":
        raw_cs = str(params.get("custom_size") or "").strip()
        parsed = parse_size(raw_cs) if raw_cs else None
        if raw_cs and not parsed:
            errs.append(f"Некорректный формат custom_size: {raw_cs!r} (ожидается WxH, кратно 32)")
            return "1344x576", "2688x1152", errs
        if parsed:
            w, h = parsed
        else:
            w = int(params.get("width") or 1344)
            h = int(params.get("height") or 576)
        errs.extend(validate_grid_size(w, h))
        tw, th = suggest_2k_size(w, h)
        return f"{w}x{h}", f"{tw}x{th}", errs

    # size_mode == "preset"
    mp = _norm_mp_key(params.get("mp"), "native")
    if aspect in LEGACY_H3_SIZES and mp in ("native", "h3", "auto", ""):
        return LEGACY_H3_SIZES[aspect][0], LEGACY_H3_SIZES[aspect][1], []
    tier = VIDEO_SIZE_MAP.get(mp)
    if tier and aspect in tier:
        size_str = tier[aspect]
        w, h = parse_size(size_str) or (1344, 576)
        tw, th = suggest_2k_size(w, h)
        return size_str, f"{tw}x{th}", []
    pair = PRESET_DRAFT_PAIR_SIZES.get(aspect)
    if not pair:
        return "1344x576", "2688x1152", [f"Неподдерживаемое соотношение сторон: {aspect}"]
    return pair[0], pair[1], []


def resolve_native_size(params: dict[str, Any], raw_params: dict[str, Any] | None = None) -> tuple[str, list[str]]:
    """Resolve `(size_str, errors)` for `tela.video`, honoring legacy graphs verbatim."""
    errs: list[str] = []
    aspect = str(params.get("aspect") or "16:9")
    size_mode = str(params.get("size_mode") or "legacy").strip().lower()
    raw = raw_params if raw_params is not None else params
    legacy_mode = size_mode in ("legacy", "legacy_aspect", "aspect_default", "")

    if legacy_mode or ("size_mode" not in raw and not params.get("custom_size") and "mp" not in raw):
        return LEGACY_NATIVE_SIZES.get(aspect, "1344x768"), []

    if size_mode == "custom":
        raw_cs = str(params.get("custom_size") or "").strip()
        parsed = parse_size(raw_cs) if raw_cs else None
        if raw_cs and not parsed:
            errs.append(f"Некорректный формат custom_size: {raw_cs!r} (ожидается WxH, кратно 32)")
            return "1344x768", errs
        if parsed:
            w, h = parsed
        else:
            w = int(params.get("width") or 1344)
            h = int(params.get("height") or 768)
        errs.extend(validate_grid_size(w, h))
        return f"{w}x{h}", errs

    mp = _norm_mp_key(params.get("mp"), "native")
    if mp in ("native", "legacy", "auto", ""):
        return LEGACY_NATIVE_SIZES.get(aspect, "1344x768"), []
    tier = VIDEO_SIZE_MAP.get(mp)
    if not tier or aspect not in tier:
        return "1344x768", [f"Недопустимый пресет формата ({aspect} @ {mp} MP)"]
    return tier[aspect], []


def resolve_still_size(params: dict[str, Any]) -> tuple[str, list[str]]:
    """Resolve `(WxH, errors)` for H3 Image still generation on the 32px grid."""
    errs: list[str] = []
    size_mode = str(params.get("size_mode") or "preset").strip().lower()
    aspect = str(params.get("aspect") or "9:16")
    mp = str(params.get("mp") or "2mp").strip().lower()
    if size_mode == "custom":
        raw_cs = str(params.get("custom_size") or "").strip()
        parsed = parse_size(raw_cs) if raw_cs else None
        if raw_cs and not parsed:
            errs.append(f"Некорректный формат custom_size: {raw_cs!r} (ожидается WxH, кратно 32)")
            return "1088x1920", errs
        w, h = parsed if parsed else (1088, 1920)
        errs.extend(validate_grid_size(w, h))
        return f"{w}x{h}", errs
    tier = STILL_SIZE_MAP.get(mp) or STILL_SIZE_MAP["2mp"]
    if aspect not in tier:
        return "1088x1920", [f"Недопустимый формат фото ({aspect} @ {mp})"]
    return tier[aspect], []


def resolve_regenerate_target(
    params: dict[str, Any],
    *,
    bundle: dict[str, Any],
    fallback_size: str = "2688x1152",
) -> tuple[str, list[str], list[str]]:
    """Resolve `(target_size, errors, warnings)` for Stage 2 Regenerate, enforcing `target >= draft` and 32px grid."""
    errs: list[str] = []
    warns: list[str] = []

    raw_ts = str(params.get("target_size") or "auto").strip()
    mode = str(params.get("size_mode") or params.get("target_size_mode") or "auto").strip().lower()
    tw = th = 0
    chosen = ""

    if mode == "custom" or raw_ts.lower() == "custom":
        parsed = parse_size(params.get("custom_size")) or parse_size(raw_ts)
        if parsed:
            tw, th = parsed
            errs.extend(validate_grid_size(tw, th))
            chosen = f"{tw}x{th}"
        elif raw_ts.lower() == "auto" and not params.get("custom_size") and not params.get("width"):
            chosen = str(bundle.get("output_size") or "") if isinstance(bundle, dict) else ""
            if not chosen:
                dw, dh = parse_size(bundle.get("draft_size") if isinstance(bundle, dict) else "") or (0, 0)
                if dw and dh:
                    tw, th = suggest_2k_size(dw, dh)
                    chosen = f"{tw}x{th}"
                else:
                    asp_auto = str((bundle.get("aspect") if isinstance(bundle, dict) else "") or params.get("aspect") or "")
                    pair_auto = PRESET_DRAFT_PAIR_SIZES.get(asp_auto)
                    chosen = pair_auto[1] if pair_auto else fallback_size
            parsed_auto = parse_size(chosen)
            tw, th = parsed_auto if parsed_auto else (2688, 1152)
            errs.extend(validate_grid_size(tw, th))
        elif params.get("custom_size"):
            errs.append(f"Некорректный формат custom_size: {params.get('custom_size')!r} (ожидается WxH, кратно 32)")
            return fallback_size, errs, warns
        else:
            tw = int(params.get("width") or 2688)
            th = int(params.get("height") or 1152)
            errs.extend(validate_grid_size(tw, th))
            chosen = f"{tw}x{th}"
    elif mode == "preset":
        aspect = str(params.get("aspect") or (bundle.get("aspect") if isinstance(bundle, dict) else "") or "21:9")
        mp = _norm_mp_key(params.get("mp"), "auto")
        if mp in ("auto", "native", "legacy", ""):
            pair = PRESET_DRAFT_PAIR_SIZES.get(aspect)
            chosen = pair[1] if pair else fallback_size
        else:
            tier = VIDEO_SIZE_MAP.get(mp)
            if tier and aspect in tier:
                chosen = tier[aspect]
            else:
                errs.append(f"Недопустимый пресет Regenerate ({aspect} @ {mp} MP)")
                chosen = fallback_size
        parsed = parse_size(chosen)
        tw, th = parsed if parsed else (2688, 1152)
        errs.extend(validate_grid_size(tw, th))
    elif raw_ts and raw_ts.lower() != "auto":
        parsed = parse_size(raw_ts)
        if not parsed:
            errs.append(f"Некорректный формат target_size: {raw_ts!r}")
            return fallback_size, errs, warns
        tw, th = parsed
        errs.extend(validate_grid_size(tw, th))
        chosen = f"{tw}x{th}"
    else:
        if isinstance(bundle, dict) and bundle.get("output_size"):
            chosen = str(bundle["output_size"])
            parsed = parse_size(chosen)
            if not parsed:
                errs.append(f"Некорректный output_size в DraftBundle: {chosen!r}")
                return fallback_size, errs, warns
            tw, th = parsed
            errs.extend(validate_grid_size(tw, th))
        elif isinstance(bundle, dict) and bundle.get("draft_size"):
            dp = parse_size(str(bundle["draft_size"]))
            if dp:
                tw, th = suggest_2k_size(dp[0], dp[1])
                chosen = f"{tw}x{th}"
            else:
                chosen = fallback_size
        elif isinstance(bundle, dict) and bundle.get("aspect") in LEGACY_H3_SIZES:
            chosen = LEGACY_H3_SIZES[bundle["aspect"]][1]
        else:
            chosen = fallback_size
        parsed = parse_size(chosen)
        tw, th = parsed if parsed else (2688, 1152)

    draft_parsed = parse_size(str(bundle.get("draft_size") or "")) if isinstance(bundle, dict) else None
    if not draft_parsed and isinstance(bundle, dict) and bundle.get("aspect") in LEGACY_H3_SIZES:
        draft_parsed = parse_size(LEGACY_H3_SIZES[bundle["aspect"]][0])
    if draft_parsed:
        dw, dh = draft_parsed
        if tw < dw or th < dh:
            errs.append(f"Итоговое разрешение Regenerate ({tw}×{th}) не может быть меньше черновика ({dw}×{dh})")
        else:
            r_draft = dw / max(1, dh)
            r_out = tw / max(1, th)
            if abs(r_draft - r_out) / max(0.01, r_draft) > 0.12:
                warns.append(f"Соотношение сторон Regenerate ({tw}×{th}) заметно отличается от Draft ({dw}×{dh})")

    return chosen, errs, warns
