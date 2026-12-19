"""Shared helpers for Tela Flow node packs (paths, hashing, model discovery, CLI execution)."""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import struct
import subprocess
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = ROOT / "tools"
BIN_DIR = ROOT / "bin"

IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp"})
VIDEO_EXTENSIONS = frozenset({".mp4", ".mov", ".mkv", ".webm", ".avi"})
AUDIO_EXTENSIONS = frozenset({".wav", ".mp3", ".m4a", ".flac", ".ogg"})


def ensure_tools_on_path() -> None:
    s = str(TOOLS_DIR)
    if s not in sys.path:
        sys.path.insert(0, s)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _env_paths(*names: str) -> list[Path]:
    out: list[Path] = []
    for name in names:
        val = (os.getenv(name) or "").strip()
        if val and val.lower() != "off":
            out.append(Path(val))
    return out


def resolve_base_models_root() -> Path:
    candidates = [
        Path(r"M:\Models"),
        *_env_paths("COMFYUI_MODELS", "TELA_EXTRA_MODELS", "TELA_MODELS"),
        Path(r"V:\Tela_Models"),
    ]
    for p in candidates:
        if p.is_dir() and (p / "diffusion_models").is_dir():
            return p
    return Path(r"M:\Models")


def resolve_v_models_root() -> Path:
    candidates = [
        *_env_paths("TELA_MODELS"),
        Path(r"V:\Tela_Models"),
        ROOT / "models",
    ]
    for p in candidates:
        if p.is_dir():
            return p
    return Path(r"V:\Tela_Models")


def allowed_media_roots(session_dir: Path | None = None) -> list[Path]:
    roots: list[Path] = []
    if session_dir is not None and str(session_dir).strip():
        roots.append(Path(session_dir).resolve())
    for raw in (
        os.getenv("TELA_FLOW_SESSIONS_DIR") or r"V:\Tela_Output\Sessions",
        os.getenv("TELA_OUTPUT_DIR") or r"V:\Tela_Output",
        os.getenv("TELA_FLOW_CACHE_DIR") or r"V:\Tela_Cache\Flow",
    ):
        if str(raw).strip():
            roots.append(Path(raw).resolve())
    extra = (os.getenv("TELA_FLOW_ALLOWED_MEDIA_ROOTS") or "").strip()
    if extra:
        for seg in extra.split(os.pathsep):
            if seg.strip():
                roots.append(Path(seg.strip()).resolve())
    return roots


def is_authorized_media_path(path: Path, session_dir: Path | None = None) -> bool:
    try:
        resolved = Path(path).resolve()
    except OSError:
        return False
    for root in allowed_media_roots(session_dir):
        try:
            if resolved == root or resolved.is_relative_to(root):
                return True
        except (OSError, ValueError):
            continue
    return False


def is_valid_video_file(path: Path) -> bool:
    p = Path(path)
    if not p.is_file() or p.suffix.lower() not in VIDEO_EXTENSIONS:
        return False
    try:
        with p.open("rb") as fh:
            head = fh.read(64)
    except OSError:
        return False
    if len(head) < 12:
        return False
    suf = p.suffix.lower()
    if suf in (".mp4", ".mov") and head[4:8] != b"ftyp":
        return False
    if suf in (".mkv", ".webm") and not head.startswith(b"\x1a\x45\xdf\xa3"):
        return False
    if suf == ".avi" and (head[:4] != b"RIFF" or head[8:12] != b"AVI "):
        return False
    ffprobe = BIN_DIR / ("ffprobe.exe" if os.name == "nt" else "ffprobe")
    if ffprobe.is_file() and ffprobe.stat().st_size > 100_000:
        try:
            proc = subprocess.run(
                [str(ffprobe), "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_type", "-of", "json", str(p)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
            )
            if proc.returncode != 0:
                return False
            info = json.loads(proc.stdout or "{}")
            return bool(info.get("streams"))
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
            return False
    return True


def is_valid_audio_file(path: Path) -> bool:
    p = Path(path)
    if not p.is_file() or p.suffix.lower() not in AUDIO_EXTENSIONS:
        return False
    try:
        if p.stat().st_size < 16:
            return False
    except OSError:
        return False
    ffprobe = BIN_DIR / ("ffprobe.exe" if os.name == "nt" else "ffprobe")
    if ffprobe.is_file() and ffprobe.stat().st_size > 100_000:
        try:
            proc = subprocess.run(
                [str(ffprobe), "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_type", "-of", "json", str(p)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
            )
            if proc.returncode != 0:
                return False
            return bool(json.loads(proc.stdout or "{}").get("streams"))
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
            return False
    return True


def probe_image_dimensions(path: Path) -> tuple[int, int] | None:
    """Read `(width, height)` cheaply from PNG/JPEG/WEBP headers, with lazy PIL fallback."""
    p = Path(path)
    if not p.is_file():
        return None
    try:
        with p.open("rb") as f:
            head = f.read(32)
            # PNG
            if len(head) >= 24 and head.startswith(b"\x89PNG\r\n\x1a\n") and head[12:16] == b"IHDR":
                w, h = struct.unpack(">II", head[16:24])
                return (w, h) if w > 0 and h > 0 else None
            # BMP
            if len(head) >= 26 and head[:2] == b"BM":
                w, h = struct.unpack("<ii", head[18:26])
                return (w, abs(h)) if w > 0 and h != 0 else None
            # JPEG SOF scan
            if len(head) >= 4 and head[:2] == b"\xff\xd8":
                f.seek(2)
                while True:
                    marker_hdr = f.read(4)
                    if len(marker_hdr) < 4 or marker_hdr[0] != 0xFF:
                        break
                    marker = marker_hdr[1]
                    while marker == 0xFF:
                        b = f.read(1)
                        if not b:
                            marker = 0
                            break
                        marker = b[0]
                    if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                        sof = f.read(5)
                        if len(sof) == 5:
                            h, w = struct.unpack(">HH", sof[1:5])
                            return (w, h) if w > 0 and h > 0 else None
                        break
                    if marker in (0xD8, 0xD9) or (0xD0 <= marker <= 0xD7):
                        continue
                    seg_len = struct.unpack(">H", marker_hdr[2:4])[0]
                    if seg_len < 2:
                        break
                    f.seek(seg_len - 2, os.SEEK_CUR)
    except OSError:
        return None

    try:
        from PIL import Image, ImageOps

        with Image.open(p) as im:
            im = ImageOps.exif_transpose(im)
            return int(im.size[0]), int(im.size[1])
    except Exception:
        return None


def resolve_ref_image_spec_flow(
    file_path: str,
    mode: str,
    ref_img_count: int = 1,
    *,
    native_max_flag: bool = True,
) -> tuple[str, dict[str, Any]]:
    """Pure-Tela Flow mirror of Studio's `resolve_ref_image_spec()` supporting `comfy_max`, `hd_2mp`, `comfy_match`, `tela_eco`, `h3_1_5mp`, `previz_0_25mp`."""
    norm = str(mode or "h3_1_5mp").strip().lower()
    if norm in ("match", "comfy_match"):
        norm = "comfy_match"
    elif norm in ("max", "comfy_max"):
        norm = "comfy_max"
    elif norm in ("2.0mp", "2mp", "hd", "hd_2mp"):
        norm = "hd_2mp"
    elif norm in ("eco", "tela_eco"):
        norm = "tela_eco"
    elif norm in ("0.25mp", "0_25mp", "previz_0_25mp"):
        norm = "previz_0_25mp"
    else:
        norm = "h3_1_5mp"

    dims = probe_image_dimensions(Path(file_path)) if file_path else None
    src_w, src_h = dims if dims else (0, 0)
    high_vram_warn = False
    eff_mp = 1.5

    if norm == "h3_1_5mp":
        spec = f"{file_path}:1.5mp"
        eff_mp = 1.5
    elif norm == "previz_0_25mp":
        spec = f"{file_path}:0.25mp"
        eff_mp = 0.25
    elif norm == "comfy_match":
        spec = file_path if native_max_flag else file_path
        eff_mp = round((src_w * src_h) / 1_000_000, 3) if src_w and src_h else 1.5
    elif norm == "hd_2mp":
        spec = f"{file_path}:2.0mp"
        eff_mp = 2.0
    elif norm == "tela_eco":
        mp_val = 0.5 if int(ref_img_count) >= 3 else 0.92
        spec = f"{file_path}:{mp_val:g}mp"
        eff_mp = mp_val
    else:  # comfy_max
        if src_w > 0 and src_h > 0:
            short_side = min(src_w, src_h)
            scale = min(1.0, 2048.0 / float(short_side))
            tw = max(32, int(round((src_w * scale) / 32.0) * 32))
            th = max(32, int(round((src_h * scale) / 32.0) * 32))
            eff_mp = round((tw * th) / 1_048_576, 3)
            high_vram_warn = eff_mp > 3.5 or (max(tw, th) > 2560 and int(ref_img_count) >= 2)
        else:
            eff_mp = 4.0
        spec = f"{file_path}:max" if native_max_flag else f"{file_path}:{eff_mp:g}mp"

    return spec, {"mode": norm, "src_w": src_w, "src_h": src_h, "effective_mp": eff_mp, "high_vram_warn": high_vram_warn}


def resolve_regenerate_python() -> Path:
    override = (os.getenv("TELA_REGENERATE_PYTHON") or "").strip()
    if override:
        return Path(override).expanduser().resolve()
    embedded = ROOT / "work" / "regenerate" / "python" / "python.exe"
    return embedded if embedded.is_file() else Path(sys.executable)


def resolve_studio_python() -> Path:
    py310 = Path(r"C:\Python310\python.exe")
    return py310 if py310.is_file() else Path(sys.executable)


_PERF_RE = re.compile(r"\[tela:perf\].*?enc=([0-9.]+)s\s+dit=([0-9.]+)s\s+vae=([0-9.]+)s\s+total=([0-9.]+)s")
_PERF_KV_RE = re.compile(r"([A-Za-z0-9_]+)=([^\s]+)")
_MODEL_LINE_RE = re.compile(r"^model\s+\w+=(\S+)")

_PERF_FUSION_KEYS = frozenset({"qkv_chunk", "quant_norm", "attn_gate", "swiglu_quant", "mlp_gate", "cuda_graph", "pdl", "l2_pin", "overlap_encode"})
_PERF_RUNTIME_KEYS = frozenset({"ref_cache", "text_evictions", "heap_parks", "streamed_blocks", "vram_plan", "enc", "dit", "vae", "total"})


def parse_tela_log_metrics(lines: list[str]) -> tuple[list[str], dict[str, int]]:
    models: list[str] = []
    seen_models: set[str] = set()
    timings_ms: dict[str, int] = {}
    for line in lines:
        m_mod = _MODEL_LINE_RE.match(line.strip())
        if m_mod:
            p = m_mod.group(1)
            if p not in seen_models:
                seen_models.add(p)
                models.append(p)
        m_perf = _PERF_RE.search(line)
        if m_perf:
            timings_ms["encode_ms"] = int(round(float(m_perf.group(1)) * 1000))
            timings_ms["dit_ms"] = int(round(float(m_perf.group(2)) * 1000))
            timings_ms["vae_ms"] = int(round(float(m_perf.group(3)) * 1000))
            timings_ms["tela_total_ms"] = int(round(float(m_perf.group(4)) * 1000))
    return models, timings_ms


def parse_tela_telemetry(lines: list[str]) -> dict[str, Any]:
    """Extract structured `[tela:perf]` fusions, runtime counters, and `[tela:perf:warn]` alerts."""
    fusions: dict[str, str] = {}
    runtime: dict[str, str] = {}
    warnings_list: list[str] = []
    raw_perf = ""
    for line in lines:
        s = line.strip()
        if s.startswith("[tela:perf:warn]"):
            warnings_list.append(s[len("[tela:perf:warn]"):].strip() or s)
            continue
        if "[tela:perf]" in s and not s.startswith("[tela:perf:"):
            raw_perf = s
            tail = s.split("[tela:perf]", 1)[1].strip()
            for m in _PERF_KV_RE.finditer(tail):
                k, v = m.group(1), m.group(2)
                if k in _PERF_FUSION_KEYS:
                    fusions[k] = v
                elif k in _PERF_RUNTIME_KEYS:
                    runtime[k] = v
                else:
                    runtime[k] = v
    if not raw_perf and not warnings_list:
        return {}
    return {"fusions": fusions, "runtime": runtime, "warnings": warnings_list, "raw": raw_perf}


_RESERVED_WIN_NAMES = frozenset({
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
})
_SAFE_STEM_RE = re.compile(r"[^0-9A-Za-zА-Яа-яЁё_-]+")


def is_reparse_or_symlink(path: Path) -> bool:
    """Return True if `path` is a symlink or Windows reparse point (fail-closed on stat errors)."""
    try:
        if path.is_symlink():
            return True
        if not path.exists():
            return False
        st = path.lstat()
        if os.name == "nt" and getattr(st, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
            return True
        return False
    except OSError:
        return True


def has_reparse_ancestor(path: Path, stop_at: Path) -> bool:
    """Check `stop_at` and every intermediate segment down to `path` for symlinks/reparse points."""
    base = Path(os.path.abspath(str(stop_at)))
    target = Path(os.path.abspath(str(path)))
    if is_reparse_or_symlink(base):
        return True
    try:
        rel = target.relative_to(base)
    except ValueError:
        return True
    cur = base
    for part in rel.parts:
        cur = cur / part
        if is_reparse_or_symlink(cur):
            return True
    return False


def sanitize_filename_stem(raw: str, default: str = "output", max_len: int = 80) -> str:
    """Sanitize an untrusted output stem into a single safe path segment."""
    txt = str(raw or "").strip()
    if not txt or ".." in txt or ":" in txt or "/" in txt or "\\" in txt:
        txt = ""
    cleaned = _SAFE_STEM_RE.sub("_", txt).strip("._- ")
    if not cleaned or cleaned.upper() in _RESERVED_WIN_NAMES:
        cleaned = _SAFE_STEM_RE.sub("_", str(default or "output")).strip("._- ") or "output"
    return cleaned[:max(8, int(max_len))].rstrip("._- ") or "output"


def unique_target_path(directory: Path, stem: str, suffix: str = ".mp4") -> Path:
    if not suffix.startswith(".") or "/" in suffix or "\\" in suffix or ".." in suffix:
        raise ValueError(f"Invalid target suffix: {suffix!r}")
    if "/" in str(stem or "") or "\\" in str(stem or "") or ":" in str(stem or "") or ".." in str(stem or ""):
        raise ValueError(f"Unsafe target filename stem: {stem!r}")
    clean_stem = sanitize_filename_stem(stem, default="output")
    base_dir = Path(directory)
    base_dir.mkdir(parents=True, exist_ok=True)
    base_res = base_dir.resolve()
    if is_reparse_or_symlink(base_dir):
        raise ValueError(f"Target output directory must not be a symlink or junction: {base_dir}")
    candidate = base_res / f"{clean_stem}{suffix}"
    idx = 1
    while candidate.exists() or candidate.with_suffix(".regenerate").exists():
        idx += 1
        candidate = base_res / f"{clean_stem}_{idx}{suffix}"
    cand_res = candidate.resolve()
    if cand_res.parent != base_res:
        raise ValueError(f"Resolved output path escapes target directory: {cand_res}")
    return candidate


def resolve_media_items(
    raw_items: list[Any],
    session_dir: str = "",
    *,
    restrict_roots: bool = False,
    allowed_exts: frozenset[str] | None = None,
    require_video: bool = True,
    fast_preview: bool = False,
) -> tuple[list[dict[str, Any]], list[str]]:
    resolved: list[dict[str, Any]] = []
    errors: list[str] = []
    sdir = Path(session_dir) if session_dir else None
    for idx, item in enumerate(raw_items or [], start=1):
        abs_p = ""
        rel_p = ""
        display_name = ""
        meta_extra: dict[str, Any] = {}
        if isinstance(item, dict):
            abs_p = str(item.get("abs_path") or item.get("path") or "").strip()
            rel_p = str(item.get("rel_path") or "").strip()
            display_name = str(item.get("name") or "")
            for keep_k in ("slot_id", "prompt_only", "ref_size", "id", "origin_input_id", "origin_file"):
                if keep_k in item:
                    meta_extra[keep_k] = item[keep_k]
        elif isinstance(item, str) and item.strip():
            abs_p = item.strip()
        else:
            errors.append(f"Референс #{idx} задан в некорректном формате")
            continue

        cand = Path(abs_p) if abs_p else None
        if (cand is None or not cand.is_file()) and rel_p and sdir:
            rel_cand = sdir / rel_p
            if rel_cand.is_file():
                cand = rel_cand
        elif (cand is not None and not cand.is_file()) and abs_p and sdir and not cand.is_absolute():
            rel_cand = sdir / abs_p
            if rel_cand.is_file():
                cand = rel_cand

        if cand is None or not cand.is_file():
            errors.append(f"Референс #{idx} не найден: {display_name or abs_p or rel_p or '<пусто>'}")
            continue
        suf = cand.suffix.lower()
        if allowed_exts is not None and suf not in allowed_exts:
            errors.append(f"Референс #{idx} имеет неподдерживаемое расширение ({suf or '<без расширения>'}): {cand.name}")
            continue
        if restrict_roots and not is_authorized_media_path(cand, sdir):
            errors.append(f"Референс #{idx} находится вне разрешённых каталогов медиа: {cand}")
            continue

        st = cand.stat()
        digest = (f"stat:{st.st_size}:{st.st_mtime_ns}") if fast_preview else sha256_file(cand)
        entry: dict[str, Any] = {
            "name": display_name or cand.name,
            "abs_path": str(cand),
            "rel_path": rel_p,
            "sha256": digest,
            "bytes": st.st_size,
            **meta_extra,
        }
        if suf in IMAGE_EXTENSIONS:
            dims = probe_image_dimensions(cand)
            if dims:
                entry["width"], entry["height"] = dims
        elif suf in VIDEO_EXTENSIONS and require_video and not fast_preview:
            if not is_valid_video_file(cand):
                errors.append(f"Референс #{idx} ({cand.name}) не является валидным видео")
                continue
        elif suf in AUDIO_EXTENSIONS and not fast_preview:
            if not is_valid_audio_file(cand):
                errors.append(f"Референс #{idx} ({cand.name}) не является валидным аудио")
                continue
        resolved.append(entry)
    return resolved, errors


def read_bundle_info(bundle_path: Path, *, skip_hash: bool = False) -> dict[str, Any]:
    bp = Path(bundle_path)
    bp_res = bp.resolve()
    wf_file = bp / "workflow.json"
    draft_mp4 = bp / "draft.mp4"
    latent = bp / "draft.safetensors"

    manifest: dict[str, Any] = {}
    has_manifest = wf_file.is_file() and not is_reparse_or_symlink(wf_file)
    manifest_error = ""
    if has_manifest:
        try:
            parsed = json.loads(wf_file.read_text(encoding="utf-8-sig"))
            if isinstance(parsed, dict):
                manifest = parsed
            else:
                manifest_error = "workflow.json в бандле должен быть JSON-объектом"
        except (OSError, json.JSONDecodeError) as exc:
            manifest_error = f"Повреждённый workflow.json бандла: {exc}"
    else:
        manifest_error = "Отсутствует workflow.json внутри DraftBundle"

    inputs_raw = bp / "inputs"
    inputs_safe = (not is_reparse_or_symlink(bp)) and (not is_reparse_or_symlink(inputs_raw))
    inputs_dir = inputs_raw.resolve()
    if not inputs_dir.is_relative_to(bp_res):
        inputs_safe = False
    if not inputs_safe:
        manifest_error = manifest_error or "Каталог inputs внутри бандла выходит за пределы .regenerate"

    prompt_file = inputs_dir / "prompt.txt"
    prompt_available = inputs_safe and prompt_file.is_file() and not is_reparse_or_symlink(prompt_file)
    expected_prompt_sha = str(manifest.get("prompt_sha256") or "")
    actual_prompt_sha = ""
    prompt_sha_mismatch = False
    if prompt_available and not skip_hash:
        actual_prompt_sha = sha256_file(prompt_file)
        if expected_prompt_sha and actual_prompt_sha != expected_prompt_sha:
            prompt_sha_mismatch = True

    refs: list[str] = []
    ref_sizes: list[str] = []
    missing_refs: list[str] = []
    ref_hashes: list[dict[str, str]] = []
    for ref_meta in manifest.get("references") or []:
        fname = str(ref_meta.get("file") or "") if isinstance(ref_meta, dict) else str(ref_meta)
        try:
            cand_rf = inputs_dir / fname
            inside = (
                inputs_safe
                and bool(fname)
                and not has_reparse_ancestor(cand_rf, inputs_dir)
            )
            rf = cand_rf.resolve()
            inside = inside and rf.is_relative_to(inputs_dir) and not is_reparse_or_symlink(rf)
        except OSError:
            inside = False
            rf = inputs_dir / fname
        if not inside or not rf.is_file():
            missing_refs.append(fname or "<unknown>")
            continue
        expected_sha = str(ref_meta.get("sha256") or "") if isinstance(ref_meta, dict) else ""
        actual_sha = expected_sha
        if not skip_hash:
            actual_sha = sha256_file(rf)
            if expected_sha and actual_sha != expected_sha:
                missing_refs.append(f"{fname} (sha256 mismatch)")
                continue
        refs.append(str(rf))
        sz = str(ref_meta.get("size_mode") or ref_meta.get("ref_size") or "") if isinstance(ref_meta, dict) else ""
        ref_sizes.append(sz)
        ref_hashes.append({"file": fname, "sha256": actual_sha})

    latent_available = (not is_reparse_or_symlink(latent)) and latent.is_file() and latent.resolve().parent == bp_res
    declared_lat_sha = str(manifest.get("latent_sha256") or "")
    actual_lat_sha = declared_lat_sha
    latent_sha_mismatch = False
    if latent_available and not skip_hash:
        actual_lat_sha = sha256_file(latent)
        if declared_lat_sha and actual_lat_sha != declared_lat_sha:
            latent_sha_mismatch = True

    return {
        "bundle_path": str(bp),
        "draft_mp4": str(draft_mp4) if (draft_mp4.is_file() and not is_reparse_or_symlink(draft_mp4)) else "",
        "latent_path": str(latent),
        "latent_available": latent_available,
        "latent_sha256": actual_lat_sha,
        "latent_sha_mismatch": latent_sha_mismatch,
        "has_manifest": has_manifest,
        "manifest_error": manifest_error,
        "prompt_file": str(prompt_file) if prompt_available else "",
        "prompt_available": prompt_available,
        "prompt_sha256": actual_prompt_sha or expected_prompt_sha,
        "prompt_sha_mismatch": prompt_sha_mismatch,
        "refs": refs,
        "ref_image_size": str(manifest.get("ref_image_size") or ""),
        "ref_sizes": ref_sizes,
        "ref_hashes": ref_hashes,
        "missing_refs": missing_refs,
        "manifest": manifest,
        "draft_size": manifest.get("draft_size", ""),
        "output_size": manifest.get("output_size", ""),
        "frames": manifest.get("frames", 0),
        "fps": manifest.get("fps", 24),
        "draft_seed": manifest.get("draft_seed", ""),
    }
