"""Thread-safe model, LoRA, VAE, ControlNet & capability discovery over authorized roots."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import threading
from typing import Any

from .engine_introspect import inspect_engine
from .pack_helpers import BIN_DIR, ROOT, has_reparse_ancestor, is_reparse_or_symlink, resolve_base_models_root, resolve_v_models_root

try:
    from studio.model_registry import (
        _read_safetensors_header,
        inspect_h3_lora_header,
        inspect_safetensors_header,
        inspect_text_encoder_header,
        inspect_video_vae_header,
    )
except Exception:  # pragma: no cover - defensive import fallback
    _read_safetensors_header = None  # type: ignore[assignment]
    inspect_h3_lora_header = None  # type: ignore[assignment]
    inspect_safetensors_header = None  # type: ignore[assignment]
    inspect_text_encoder_header = None  # type: ignore[assignment]
    inspect_video_vae_header = None  # type: ignore[assignment]


CONTROLNET_REL = Path("model_patches") / "minimax_h3_fun_controlnet_union_2.0_pruned_int8_convrot.safetensors"

_CACHE_LOCK = threading.Lock()
_STAT_CACHE: dict[tuple[str, int, int], dict[str, Any]] = {}
_CATALOG_SNAP: dict[str, Any] | None = None
_CATALOG_SIG: tuple[str, ...] = ()


def _make_model_id(kind: str, logical_root: str, rel_posix: str) -> str:
    prefix = {
        "checkpoint": "ckpt",
        "text_encoder": "txt",
        "lora": "lora",
        "vae": "vae",
        "controlnet": "cnet",
        "upscaler": "up",
        "latent_upscaler": "latup",
        "dial": "dial",
        "refmod": "rmod",
        "dwd": "dwd",
    }.get(kind, "mdl")
    digest = hashlib.sha256(f"{kind}:{logical_root}:{rel_posix}".encode("utf-8")).hexdigest()[:8]
    return f"{prefix}_{digest}"


def _infer_header_float_precision(path: Path, default: str = "fp16") -> str:
    if _read_safetensors_header is None:
        return default
    try:
        hdr, _ = _read_safetensors_header(path)
    except Exception:
        hdr = None
    if not isinstance(hdr, dict):
        return default
    for k, v in hdr.items():
        if k == "__metadata__" or not isinstance(v, dict):
            continue
        dt = str(v.get("dtype") or "").upper()
        if dt == "BF16":
            return "bf16"
        if dt in ("F32", "FLOAT32"):
            return "fp32"
        if dt in ("F16", "FLOAT16"):
            return "fp16"
        if dt == "I8":
            return "int8"
    return default


def _clean_roots() -> list[tuple[str, Path]]:
    roots: list[tuple[str, Path]] = []
    seen: set[Path] = set()
    for tag, cand in (("v_models", resolve_v_models_root()), ("base_models", resolve_base_models_root())):
        try:
            res = cand.resolve()
        except OSError:
            continue
        if res not in seen and cand.is_dir():
            seen.add(res)
            roots.append((tag, cand))
    return roots


def _is_reparse(path: Path) -> bool:
    return is_reparse_or_symlink(path)


def _verify_model_path_contained(path: Path, roots: list[tuple[str, Path]]) -> Path | None:
    """Verify `path` is a non-reparse regular file strictly inside an authorized model root."""
    for _, root_path in roots:
        if _is_reparse(root_path):
            continue
        try:
            root_res = root_path.resolve()
            cand = path if path.is_absolute() else (root_path / path)
            cand_abs = Path(os.path.abspath(str(cand)))
            resolved = cand.resolve()
            if not resolved.is_relative_to(root_res):
                continue
            # Also walk ancestors from root_path when cand sits lexically beneath root_path
            if cand_abs.is_relative_to(root_res) and has_reparse_ancestor(cand_abs, root_res):
                continue
            if _is_reparse(cand) or _is_reparse(resolved) or not resolved.is_file():
                continue
            return resolved
        except OSError:
            continue
    return None


def _iter_safetensors(folder: Path) -> list[Path]:
    if not folder.is_dir() or _is_reparse(folder):
        return []
    found: list[Path] = []
    for base, dirs, names in os.walk(folder, followlinks=False):
        dirs[:] = [
            d for d in sorted(dirs)
            if not d.startswith(".") and d != "__pycache__" and not _is_reparse(Path(base) / d)
        ]
        for name in sorted(names):
            if not name.lower().endswith(".safetensors") or name.startswith("."):
                continue
            p = Path(base) / name
            if _is_reparse(p) or not p.is_file():
                continue
            found.append(p)
    return found


def _inspect_cached(path: Path, kind: str, root_tag: str, root_path: Path) -> dict[str, Any]:
    st = path.stat()
    ck = (f"{kind}:{path}", int(st.st_size), int(st.st_mtime_ns))
    with _CACHE_LOCK:
        cached = _STAT_CACHE.get(ck)
        if cached is not None:
            return cached

    rel_posix = path.relative_to(root_path).as_posix()
    mid = _make_model_id(kind, root_tag, rel_posix)
    name_low = path.name.lower()
    entry: dict[str, Any] = {
        "id": mid,
        "kind": kind,
        "name": path.name,
        "label": path.stem,
        "filename": path.name,
        "rel_path": rel_posix,
        "abs_path": str(path),
        "fingerprint": f"{st.st_size}:{st.st_mtime_ns}",
        "root": root_tag,
        "role": "any",
        "precision": "fp16",
        "size_mb": round(st.st_size / (1024 * 1024), 1),
        "installed": True,
        "compatible": True,
        "experimental": False,
        "special_adapter": False,
        "b32": False,
        "modes": [],
        "companions": [],
        "requires_overlay_fold": False,
        "overlay_companion": "",
        "adaln_diff_companion": "",
        "reason": "",
    }

    if kind == "checkpoint":
        if "relayvsr" in name_low or "seedvr2" in name_low:
            entry["kind"] = "upscaler"
            entry["role"] = "relayvsr" if "relayvsr" in name_low else "seedvr2"
            entry["precision"] = "int8" if "int8" in name_low else "bf16"
            entry["compatible"] = True
            entry["reason"] = "Модель видео-апскейлера Tela (RelayVSR / SeedVR2)"
        else:
            info = inspect_safetensors_header(path, gpu_cc=89) if inspect_safetensors_header else {}
            is_h3 = bool(info.get("is_h3_family", True))
            entry["precision"] = str(info.get("precision") or "other")
            if info.get("is_pdd_image") or ("image" in name_low and "h3" in name_low):
                entry["role"] = "image"
                entry["compatible"] = bool(info.get("is_tela_compatible", True))
                entry["reason"] = str(info.get("reason") or "Чекпоинт H3 Image для генерации/редактирования фото")
            else:
                if not is_h3:
                    entry["compatible"] = bool(info.get("is_tela_compatible", False))
                    if not entry["compatible"]:
                        entry["reason"] = str(info.get("reason") or "Несовместим с видео-генерацией Tela H3")
                else:
                    entry["compatible"] = bool(info.get("is_tela_compatible", True))
                    entry["reason"] = str(info.get("reason") or "")
                if "remake_swap" in name_low or ("remake" in name_low and "swap" in name_low):
                    entry["role"] = "remake_swap"
                elif "remake_edit" in name_low or ("remake" in name_low and "edit" in name_low):
                    entry["role"] = "remake_edit"
                elif "ref2va" in name_low or "ref2v" in name_low:
                    entry["role"] = "ref2va"
                elif "fl2va" in name_low or "fl2v" in name_low:
                    entry["role"] = "fl2va"

    elif kind == "text_encoder":
        info = inspect_text_encoder_header(path, gpu_cc=89) if inspect_text_encoder_header else {}
        if not info.get("is_h3", False):
            entry["compatible"] = False
            entry["hidden"] = True
            entry["reason"] = "Текстовый энкодер не для MiniMax-H3"
        else:
            entry["role"] = "qwen3vl"
            entry["precision"] = str(info.get("precision") or "other")
            entry["compatible"] = bool(info.get("valid", False))
            entry["reason"] = str(info.get("reason") or f"Qwen3-VL 32B ({entry['precision'].upper()})")

    elif kind == "lora":
        info = inspect_h3_lora_header(path) if inspect_h3_lora_header else {}
        entry["precision"] = _infer_header_float_precision(path, "bf16" if "bf16" in name_low else "fp16")
        if info.get("is_overlay_companion"):
            entry["compatible"] = False
            entry["hidden"] = True
            entry["reason"] = "Сопроводительный companion-файл overlay/adaln"
        elif "open-h3-regenerate-ic" in rel_posix.lower() or path.name in ("sharp_curve_branches.safetensors", "open_h3_regenerate_2k_lora.safetensors"):
            entry["role"] = "regenerate_internal"
            entry["compatible"] = False
            entry["hidden"] = True
            entry["reason"] = "Системная LoRA конвейера Open H3 Regenerate"
        elif "dwd" in name_low or "pi_h3" in name_low:
            entry["kind"] = "dwd"
            entry["role"] = "dwd_adapter"
            entry["compatible"] = bool(info.get("valid_tela_lora", True))
            entry["reason"] = str(info.get("reason") or "pi-H3 DWD адаптер (PiFlow 4 шага)")
        elif not info.get("valid_tela_lora", False):
            entry["compatible"] = False
            entry["reason"] = str(info.get("reason") or "Несовместима с нативным движком Tela")
        else:
            entry["role"] = str(info.get("role") or "any")
            entry["requires_overlay_fold"] = bool(info.get("requires_overlay_fold", False))
            entry["split_branch_ready"] = bool(info.get("split_branch_ready", False))
            parent_res = path.parent.resolve()
            ov_name = str(info.get("overlay_companion") or "").strip()
            if ov_name:
                ov_cand = path.parent / ov_name
                if not _is_reparse(ov_cand) and ov_cand.resolve().parent == parent_res and ov_cand.is_file():
                    entry["overlay_companion"] = str(ov_cand.resolve())
                    entry["companions"].append(ov_name)
                else:
                    entry["compatible"] = False
                    entry["reason"] = f"Недоступный companion-файл overlay: {ov_name}"
            ad_name = str(info.get("adaln_diff_companion") or "").strip()
            if ad_name:
                ad_cand = path.parent / ad_name
                if not _is_reparse(ad_cand) and ad_cand.resolve().parent == parent_res and ad_cand.is_file():
                    entry["adaln_diff_companion"] = str(ad_cand.resolve())
                    entry["companions"].append(ad_name)
            if entry["role"] == "codecopsd":
                entry["compatible"] = False
                entry["special_adapter"] = True
                entry["modes"] = ["ref"]
                entry["reason"] = "Специализированный адаптер CodecOPSD (--ref-tokens codec), подключается через блок Адаптеры/Политика рефов"
            elif info.get("requires_overlay_fold") and info.get("split_branch_ready"):
                entry["modes"] = ["auto", "branch", "fold"]
            elif info.get("requires_overlay_fold"):
                entry["modes"] = ["fold"]
            else:
                entry["modes"] = ["auto", "branch", "fold"]

    elif kind == "vae":
        hdr_prec = _infer_header_float_precision(path, "fp16")
        if "audio_vae" in name_low:
            entry["role"] = "audio"
            entry["precision"] = "fp32" if "fp32" in name_low else hdr_prec
            entry["reason"] = "Аудио VAE MiniMax H3"
        elif "hypervae" in name_low:
            info = inspect_video_vae_header(path) if inspect_video_vae_header else {}
            entry["role"] = "x2"
            entry["experimental"] = True
            entry["b32"] = bool(info.get("has_detail_b32", False))
            entry["precision"] = str(info.get("precision") or hdr_prec)
            entry["compatible"] = True
            entry["reason"] = "Установлена · экспериментальная 2x · без B32"
        elif "x2-detail" in str(path).lower() or "x2_detail" in name_low:
            info = inspect_video_vae_header(path) if inspect_video_vae_header else {}
            entry["role"] = "x2"
            entry["precision"] = str(info.get("precision") or hdr_prec)
            entry["b32"] = bool(info.get("has_detail_b32", False))
            if entry["precision"] == "int8":
                entry["compatible"] = False
                entry["reason"] = "INT8 X2 decoder несовместим с текущим Python X2 воркером"
            else:
                entry["compatible"] = bool(info.get("valid", True))
                entry["reason"] = "X2 Detail VAE 2× декодер (FP16 + B32)"
        elif "ostris_h3_image" in name_low or "single_frame" in str(path).lower() or "t1_image_vae" in name_low:
            entry["role"] = "image"
            entry["precision"] = hdr_prec
            entry["compatible"] = True
            entry["reason"] = "H3 Image / Single-frame VAE (для Tela Image)"
        elif "video_vae" in name_low:
            info = inspect_video_vae_header(path) if inspect_video_vae_header else {}
            entry["role"] = "video"
            entry["precision"] = str(info.get("precision") or ("int8" if "int8" in name_low else hdr_prec))
            entry["compatible"] = bool(info.get("valid", True))
            if entry["precision"] == "fp16":
                if "vae_mt" in name_low or "_mt_" in name_low:
                    entry["reason"] = "H3-VAE-MT FP16 (4-round multi-turn видео VAE без 16×16 сетки)"
                else:
                    entry["reason"] = "Рекомендуемый FP16 VAE-энкодер для детерминизма"
            else:
                entry["reason"] = "Видео-декодер INT8 (быстрый)"
        elif "relayvsr" in name_low:
            entry["role"] = "upscaler_vae"
            entry["precision"] = hdr_prec
            entry["compatible"] = True
            entry["reason"] = "Служебный Flash VAE апскейлера RelayVSR"
        else:
            entry["role"] = "other"
            entry["precision"] = hdr_prec
            entry["compatible"] = False
            entry["reason"] = "Вспомогательный VAE другой модели"

    elif kind == "controlnet":
        if "minimax_h3_fun_controlnet" in name_low:
            entry["role"] = "controlnet_h3"
            entry["precision"] = "int8" if "int8" in name_low else _infer_header_float_precision(path, "bf16")
            entry["compatible"] = True
            entry["reason"] = "ControlNet Union 2.0 INT8 (требует INT8/BF16, 1 окно, Cache OFF)"
        else:
            entry["role"] = "other"
            entry["compatible"] = False
            entry["reason"] = "Контрольная модель не для MiniMax-H3"

    elif kind == "latent_upscaler":
        entry["precision"] = _infer_header_float_precision(path, "bf16")
        hdr: dict[str, Any] | None = None
        if _read_safetensors_header is not None:
            try:
                parsed, _ = _read_safetensors_header(path)
                if isinstance(parsed, dict):
                    hdr = parsed
            except Exception:
                hdr = None
        if (hdr is not None and any(k.startswith("resizer.") for k in hdr)) or "2d_conv" in name_low:
            entry["role"] = "tessera_2d"
            entry["special_adapter"] = True
            entry["compatible"] = False
            entry["reason"] = "LBH 2D_Conv_v1 латентный апскейлер для Tessera Stage 2 (--upscaler-checkpoint, не C++ SelfLift)"
        elif (hdr is not None and any(k.startswith("spatial_residual.") for k in hdr)) or "refvsr" in name_low:
            entry["role"] = "refvsr"
            entry["special_adapter"] = True
            entry["compatible"] = False
            entry["reason"] = "TaoMate-RefVSR апсемплер (Stage 2 RefVSR / Tessera, не split SelfLift)"
        elif (hdr is not None and "conv_in.weight" in hdr) or (
            hdr is None and ("h3" in name_low or "minimax" in name_low or "selflift" in name_low)
        ):
            entry["role"] = "selflift"
            entry["compatible"] = True
            entry["reason"] = "SelfLift 3D Латентный апскейлер для MiniMax H3"
        else:
            entry["role"] = "other"
            entry["compatible"] = False
            entry["reason"] = "Латентный апскейлер не для MiniMax H3"

    elif kind in ("dial", "refmod", "dwd"):
        entry["precision"] = _infer_header_float_precision(path, "bf16")
        entry["role"] = kind
        entry["compatible"] = True
        entry["reason"] = {
            "dial": "Steering Dial вектор направления",
            "refmod": "RefMod сохранённый модуль идентичности/сцены",
            "dwd": "pi-H3 DWD адаптер",
        }[kind]

    with _CACHE_LOCK:
        _STAT_CACHE[ck] = entry
    return entry


def scan_catalog(*, force_refresh: bool = False) -> dict[str, Any]:
    global _CATALOG_SNAP, _CATALOG_SIG
    roots = _clean_roots()
    sig = tuple(f"{t}={p}" for t, p in roots)
    with _CACHE_LOCK:
        if not force_refresh and _CATALOG_SNAP is not None and _CATALOG_SIG == sig:
            return _CATALOG_SNAP

    models: list[dict[str, Any]] = []
    seen_abs: set[str] = set()
    fps_list: list[str] = []
    category_dirs = {
        "checkpoint": ("diffusion_models",),
        "text_encoder": ("text_encoders",),
        "lora": ("loras",),
        "vae": ("vae",),
        "controlnet": ("model_patches",),
        "latent_upscaler": ("latent_upscale_models", "h3_latent_upscalers"),
        "dial": ("dials", os.path.join("loras", "dials")),
        "refmod": ("refmods",),
    }

    for kind, subdirs in category_dirs.items():
        for root_tag, root_path in roots:
            for sub in subdirs:
                for fpath in _iter_safetensors(root_path / sub):
                    if kind == "lora" and "dials" in fpath.relative_to(root_path).parts:
                        continue
                    key = str(fpath.resolve()).lower()
                    if key in seen_abs:
                        continue
                    seen_abs.add(key)
                    item = _inspect_cached(fpath, kind, root_tag, root_path)
                    if item.get("hidden"):
                        continue
                    models.append(item)
                    fps_list.append(f"{key}|{item.get('fingerprint', '')}")

    engine_info = inspect_engine(force_refresh=force_refresh)
    cnet_installed = any(m["kind"] == "controlnet" and m["compatible"] and m["installed"] for m in models)
    x2_fp16_installed = any(m["kind"] == "vae" and m["role"] == "x2" and m["precision"] == "fp16" and m["compatible"] for m in models)
    codecopsd_installed = any(m.get("role") == "codecopsd" and m["installed"] for m in models)
    image_ckpt_installed = any(m["kind"] == "checkpoint" and m.get("role") == "image" and m["compatible"] for m in models)
    text_enc_installed = any(m["kind"] == "text_encoder" and m["compatible"] for m in models)
    selflift_installed = any(m["kind"] == "latent_upscaler" and m["compatible"] for m in models)

    snap = {
        "revision": f"cat_{hashlib.sha256('|'.join(sorted(fps_list)).encode('utf-8')).hexdigest()[:8]}",
        "roots": {tag: str(p) for tag, p in roots},
        "models": models,
        "engine": engine_info,
        "workers": dict(engine_info.get("workers") or {}),
        "capabilities": {
            "controlnet_union_installed": cnet_installed,
            "x2_detail_fp16_installed": x2_fp16_installed,
            "codecopsd_installed": codecopsd_installed,
            "codec_gazer": bool((engine_info.get("capabilities") or {}).get("codec_gazer", False)),
            "image_ckpt_installed": image_ckpt_installed,
            "text_encoder_installed": text_enc_installed,
            "selflift_installed": selflift_installed,
            "ref_quality_modes": ["comfy_match", "hd_2mp", "comfy_max", "tela_eco", "h3_1_5mp", "previz_0_25mp"],
        },
    }
    with _CACHE_LOCK:
        _CATALOG_SNAP = snap
        _CATALOG_SIG = sig
    return snap


def _matches_requested_kind(item: dict[str, Any], kind: str) -> tuple[bool, str]:
    if kind in ("video_vae", "x2_vae", "image_vae", "audio_vae"):
        if item["kind"] != "vae":
            return False, ""
        role = item.get("role")
        if kind == "video_vae" and role not in ("video", "x2"):
            return False, "Выбранный VAE не является видео-декодером"
        if kind == "x2_vae" and role != "x2":
            return False, "Выбранный VAE не является X2/HyperVAE декодером"
        if kind == "image_vae" and role != "image":
            return False, "Выбранный VAE не предназначен для H3 Image"
        if kind == "audio_vae" and role != "audio":
            return False, "Выбранный VAE не является Audio VAE"
        return True, ""
    if kind == "image_checkpoint":
        if item["kind"] != "checkpoint":
            return False, ""
        if item.get("role") not in ("image", "ref2va", "fl2va", "any"):
            return False, "Выбранный чекпоинт не поддерживает H3 Image"
        return True, ""
    if kind == "checkpoint":
        if item["kind"] != "checkpoint":
            return False, ""
        if item.get("role") == "image":
            return False, "Чекпоинт предназначен только для статики (H3 Image), не для видео"
        return True, ""
    if kind == "codecopsd":
        return item.get("role") == "codecopsd", "Модель не является CodecOPSD адаптером"
    return item["kind"] == kind, ""


def resolve_catalog_model(value: str, kind: str, *, allow_auto: bool = True, allow_none: bool = True) -> tuple[Path | None, dict[str, Any] | None, str]:
    """Resolve a catalog ID, special token (`auto`/`none`), or verified path inside authorized roots."""
    raw = str(value or "").strip()
    low = raw.lower()
    if not raw or (allow_auto and low == "auto"):
        return None, None, ""
    if allow_none and low == "none":
        return None, {"id": "none", "kind": kind, "compatible": True, "label": "Выключено"}, ""

    cat = scan_catalog()
    roots = _clean_roots()
    for item in cat["models"]:
        ok_kind, kind_err = _matches_requested_kind(item, kind)
        if not ok_kind:
            continue
        if item["id"] == raw or item["abs_path"].lower() == low or item["rel_path"].lower() == low or item["filename"].lower() == low:
            verified = _verify_model_path_contained(Path(item["abs_path"]), roots)
            if verified is None:
                return None, item, f"Файл модели отсутствует или не прошёл проверку каталога: {item['abs_path']}"
            for comp_key in ("overlay_companion", "adaln_diff_companion"):
                comp_raw = str(item.get(comp_key) or "").strip()
                if comp_raw:
                    if _verify_model_path_contained(Path(comp_raw), roots) is None:
                        return None, item, f"Сопроводительный companion-файл отсутствует или вне каталога: {comp_raw}"
            if kind == "codecopsd" and item.get("role") == "codecopsd":
                return verified, item, ""
            if not item.get("compatible", True):
                return verified, item, str(item.get("reason") or f"Модель несовместима: {item['filename']}")
            return verified, item, ""

    # Legacy raw path validation: must stay strictly inside authorized model roots
    cand = Path(raw)
    inspect_kind = (
        "vae" if kind in ("video_vae", "x2_vae", "image_vae", "audio_vae")
        else ("checkpoint" if kind == "image_checkpoint" else ("lora" if kind == "codecopsd" else kind))
    )
    for root_tag, root_path in roots:
        verified = _verify_model_path_contained(cand, [(root_tag, root_path)])
        if verified is not None:
            item = _inspect_cached(verified, inspect_kind, root_tag, root_path)
            ok_kind, kind_err = _matches_requested_kind(item, kind)
            if not ok_kind:
                return verified, item, str(kind_err or item.get("reason") or f"Модель не подходит для {kind}")
            if kind == "codecopsd" and item.get("role") == "codecopsd":
                return verified, item, ""
            if not item.get("compatible", True):
                return verified, item, str(item.get("reason") or f"Модель несовместима: {verified.name}")
            return verified, item, ""
    return None, None, f"Модель '{raw}' не найдена в разрешённых каталогах ({kind})"
