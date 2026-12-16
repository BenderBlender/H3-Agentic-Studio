"""Dated, sequentially numbered session management (`V:\\Tela_Output\\Sessions\\YYYY-MM-DD\\NNN_<slug>`)."""

from __future__ import annotations

import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import threading
from typing import Any

from .contracts import GRAPH_SCHEMA, SESSION_SCHEMA


_SESSION_LOCK = threading.RLock()
_DATE_DIR_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SEQ_DIR_RE = re.compile(r"^(\d{3,})_(.*)$")

ALLOWED_UPLOAD_ROLES = frozenset({"ref", "image", "video", "audio", "tail", "media"})
ALLOWED_UPLOAD_EXTENSIONS = frozenset({
    ".png", ".jpg", ".jpeg", ".webp", ".bmp",
    ".mp4", ".mov", ".mkv", ".webm", ".avi",
    ".wav", ".mp3", ".m4a", ".flac", ".ogg",
})

_TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "zh",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "shch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu",
    "я": "ya",
}


def get_sessions_root() -> Path:
    return Path(os.getenv("TELA_FLOW_SESSIONS_DIR") or r"V:\Tela_Output\Sessions")


def get_cache_root() -> Path:
    return Path(os.getenv("TELA_FLOW_CACHE_DIR") or r"V:\Tela_Cache\Flow")


def now_iso() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def sanitize_slug(raw: str, default: str = "task") -> str:
    text = (raw or "").strip().lower()
    if not text:
        return default
    buf: list[str] = []
    for ch in text:
        if ch in _TRANSLIT:
            buf.append(_TRANSLIT[ch])
        elif ("a" <= ch <= "z") or ("0" <= ch <= "9"):
            buf.append(ch)
        else:
            buf.append("_")
    cleaned = re.sub(r"_+", "_", "".join(buf)).strip("_-")
    if len(cleaned) > 40:
        cleaned = cleaned[:40].rstrip("_-")
    return cleaned or default


def copy_file_verified(src: Path, dst: Path) -> tuple[str, int]:
    """Copy a file via regular byte streaming (no hardlinks/symlinks) and return `(sha256, bytes)`."""
    src_p = Path(src)
    dst_p = Path(dst)
    dst_p.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    size = 0
    with src_p.open("rb") as fin, dst_p.open("xb") as fout:
        for chunk in iter(lambda: fin.read(1024 * 1024), b""):
            digest.update(chunk)
            fout.write(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


import time


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        for attempt in range(12):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt >= 11:
                    raise
                time.sleep(0.005 * (attempt + 1))
    finally:
        tmp.unlink(missing_ok=True)


def _blank_workflow(session_id: str, title: str) -> dict[str, Any]:
    return {
        "schema": GRAPH_SCHEMA,
        "id": f"graph_{sanitize_slug(session_id, 'flow')}",
        "title": title or session_id,
        "revision": 1,
        "nodes": {},
        "targets": [],
    }


def create_session(
    *,
    title: str = "",
    slug: str = "",
    date_str: str | None = None,
    source: str = "flow",
    workflow: dict[str, Any] | None = None,
    sessions_root: Path | None = None,
) -> tuple[Path, dict[str, Any]]:
    """Create `V:\\Tela_Output\\Sessions\\YYYY-MM-DD\\NNN_<slug>` atomically and return `(path, session_doc)`."""
    root = Path(sessions_root) if sessions_root else get_sessions_root()
    day = date_str or datetime.date.today().strftime("%Y-%m-%d")
    if not _DATE_DIR_RE.match(day):
        raise ValueError(f"Expected YYYY-MM-DD date string, got {day!r}")
    clean_slug = sanitize_slug(slug or title or source or "task", default="task")

    with _SESSION_LOCK:
        day_dir = root / day
        day_dir.mkdir(parents=True, exist_ok=True)
        max_seq = 0
        for child in day_dir.iterdir():
            if child.is_dir():
                m = _SEQ_DIR_RE.match(child.name)
                if m:
                    max_seq = max(max_seq, int(m.group(1)))
        seq = max_seq + 1
        while True:
            folder_name = f"{seq:03d}_{clean_slug}"
            session_dir = day_dir / folder_name
            try:
                session_dir.mkdir(exist_ok=False)
                break
            except FileExistsError:
                seq += 1

        for sub in ("inputs", "runs", "artifacts", "outputs"):
            (session_dir / sub).mkdir(exist_ok=True)

        session_id = f"{day}/{folder_name}"
        ts = now_iso()
        doc: dict[str, Any] = {
            "schema": SESSION_SCHEMA,
            "session_id": session_id,
            "date": day,
            "seq": seq,
            "slug": clean_slug,
            "folder": folder_name,
            "title": title.strip() or f"#{seq:03d} {clean_slug}",
            "source": source,
            "path": str(session_dir),
            "created_at": ts,
            "updated_at": ts,
            "status": "active",
            "inputs": [],
            "latents": {},
        }
        _atomic_write_json(session_dir / "session.json", doc)
        wf_doc = workflow if isinstance(workflow, dict) else _blank_workflow(session_id, doc["title"])
        _atomic_write_json(session_dir / "workflow.json", wf_doc)
        return session_dir, doc


def resolve_session_dir(session_id: str, sessions_root: Path | None = None) -> Path:
    root = (Path(sessions_root) if sessions_root else get_sessions_root()).resolve()
    rel = Path(session_id.strip().replace("\\", "/").lstrip("/"))
    target = (root / rel).resolve()
    if not target.is_relative_to(root) or target == root:
        raise ValueError(f"Session path outside sessions root: {session_id!r}")
    if not target.is_dir() or not (target / "session.json").is_file():
        raise FileNotFoundError(f"Session not found: {session_id!r}")
    return target


def load_session(session_dir: Path) -> dict[str, Any]:
    sdir = Path(session_dir)
    doc = json.loads((sdir / "session.json").read_text(encoding="utf-8"))
    wf_file = sdir / "workflow.json"
    workflow = json.loads(wf_file.read_text(encoding="utf-8")) if wf_file.is_file() else _blank_workflow(doc["session_id"], doc.get("title", ""))
    latents = list_session_latents(sdir)
    runs = list_session_runs(sdir)
    doc["latents_summary"] = latents
    doc["runs"] = runs
    doc["workflow"] = workflow
    return doc


def save_workflow(session_dir: Path, workflow: dict[str, Any], *, bump_revision: bool = True) -> dict[str, Any]:
    sdir = Path(session_dir)
    if not isinstance(workflow, dict):
        raise ValueError("Workflow must be a JSON object")
    with _SESSION_LOCK:
        wf = json.loads(json.dumps(workflow, ensure_ascii=False))
        wf["schema"] = GRAPH_SCHEMA
        wf_file = sdir / "workflow.json"
        disk_rev = 0
        if wf_file.is_file():
            try:
                disk_rev = int(json.loads(wf_file.read_text(encoding="utf-8")).get("revision") or 0)
            except (OSError, json.JSONDecodeError, TypeError, ValueError):
                disk_rev = 0
        raw_rev = wf.get("revision")
        if raw_rev is None or raw_rev == "":
            req_rev = 0
        elif isinstance(raw_rev, bool):
            req_rev = 0
        else:
            try:
                req_rev = max(0, int(raw_rev))
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Некорректный номер ревизии графа: {raw_rev!r}") from exc
        base_rev = max(disk_rev, req_rev)
        wf["revision"] = (base_rev + 1) if bump_revision else max(1, disk_rev or req_rev or 1)
        _atomic_write_json(wf_file, wf)
        sfile = sdir / "session.json"
        if sfile.is_file():
            sdoc = json.loads(sfile.read_text(encoding="utf-8"))
            sdoc["updated_at"] = now_iso()
            if wf.get("title"):
                sdoc["title"] = str(wf["title"])
            _atomic_write_json(sfile, sdoc)
        return wf


def validate_upload_params(role: str, filename: str) -> tuple[str, str]:
    """Validate upload `role` and filename extension before writing to disk."""
    clean_role = str(role or "ref").strip().lower()
    if clean_role not in ALLOWED_UPLOAD_ROLES:
        raise ValueError(f"Unsupported upload role: {role!r}")
    suffix = Path(filename or "").suffix.lower()
    if suffix not in ALLOWED_UPLOAD_EXTENSIONS:
        raise ValueError(f"Unsupported upload file extension: {suffix or '<none>'}")
    return clean_role, suffix


def ingest_input_file(session_dir: Path, src_path: Path, *, role: str = "ref", original_name: str = "") -> dict[str, Any]:
    """Copy a reference/media file into `session_dir/inputs/` cleanly and record its SHA-256."""
    sdir = Path(session_dir)
    src = Path(src_path)
    if not src.is_file():
        raise FileNotFoundError(f"Input file not found: {src}")

    raw_name = original_name or src.name
    clean_role, suffix = validate_upload_params(role, raw_name)

    h = hashlib.sha256()
    with src.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    digest = h.hexdigest()

    from .pack_helpers import has_reparse_ancestor, is_reparse_or_symlink

    if is_reparse_or_symlink(sdir):
        raise ValueError(f"Каталог сессии является запрещённой ссылкой: {sdir}")
    sdir_res = sdir.resolve()
    inputs_raw = sdir / "inputs"
    if inputs_raw.exists() and is_reparse_or_symlink(inputs_raw):
        raise ValueError(f"Каталог inputs/ является запрещённой ссылкой или junction: {inputs_raw}")
    inputs_dir = inputs_raw.resolve()
    if not inputs_dir.is_relative_to(sdir_res):
        raise ValueError(f"Каталог inputs/ выходит за пределы сессии: {inputs_dir}")
    inputs_dir.mkdir(parents=True, exist_ok=True)
    probe_dims = None
    if suffix in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}:
        from .pack_helpers import probe_image_dimensions as _probe_dims

        probe_dims = _probe_dims

    with _SESSION_LOCK:
        sfile = sdir / "session.json"
        sdoc = json.loads(sfile.read_text(encoding="utf-8")) if sfile.is_file() else {"inputs": []}
        for existing in sdoc.get("inputs") or []:
            ex_rel = str(existing.get("rel_path") or "")
            ex_file = sdir / ex_rel
            if (
                existing.get("sha256") == digest
                and ex_rel
                and not has_reparse_ancestor(ex_file, sdir)
                and ex_file.resolve().is_relative_to(inputs_dir)
                and ex_file.is_file()
            ):
                if probe_dims and (not existing.get("width") or not existing.get("height")):
                    dims = probe_dims(ex_file)
                    if dims:
                        existing["width"], existing["height"] = dims
                        if sfile.is_file():
                            _atomic_write_json(sfile, sdoc)
                return existing

        stem = sanitize_slug(Path(raw_name).stem, default="media")
        idx = len(sdoc.get("inputs") or []) + 1
        dst_name = f"{clean_role}_{idx:02d}_{stem}_{digest[:8]}{suffix}"
        dst_raw = inputs_raw / dst_name
        dst = dst_raw.resolve()
        while dst.exists() or is_reparse_or_symlink(dst_raw):
            idx += 1
            dst_name = f"{clean_role}_{idx:02d}_{stem}_{digest[:8]}{suffix}"
            dst_raw = inputs_raw / dst_name
            dst = dst_raw.resolve()
        if not dst.is_relative_to(inputs_dir) or not dst.is_relative_to(sdir_res) or dst.parent != inputs_dir:
            raise ValueError(f"Resolved upload destination escapes inputs/: {dst}")
        _, size = copy_file_verified(src, dst)
        entry: dict[str, Any] = {
            "id": f"in_{digest[:12]}",
            "name": raw_name,
            "role": clean_role,
            "rel_path": f"inputs/{dst.name}",
            "abs_path": str(dst),
            "sha256": digest,
            "bytes": size,
            "added_at": now_iso(),
        }
        if probe_dims:
            dims = probe_dims(dst)
            if dims:
                entry["width"], entry["height"] = dims
        sdoc.setdefault("inputs", []).append(entry)
        sdoc["updated_at"] = now_iso()
        if sfile.is_file():
            _atomic_write_json(sfile, sdoc)
        return entry


def list_session_runs(session_dir: Path) -> list[dict[str, Any]]:
    runs_dir = Path(session_dir) / "runs"
    if not runs_dir.is_dir():
        return []
    items: list[dict[str, Any]] = []
    for rdir in sorted(runs_dir.iterdir(), key=lambda p: p.name, reverse=True):
        rfile = rdir / "run.json"
        if rdir.is_dir() and rfile.is_file():
            try:
                items.append(json.loads(rfile.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                continue
    items.sort(key=lambda x: str(x.get("started_at") or ""), reverse=True)
    return items


def _scan_dir_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    if path.is_file():
        return path.stat().st_size
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def list_session_latents(session_dir: Path) -> list[dict[str, Any]]:
    """Inspect all `*.regenerate` bundles inside a session (`artifacts/` and `outputs/`)."""
    from .pack_helpers import has_reparse_ancestor, is_reparse_or_symlink

    sdir = Path(session_dir)
    if is_reparse_or_symlink(sdir):
        return []
    sdir_res = sdir.resolve()
    sfile = sdir / "session.json"
    saved_meta: dict[str, dict[str, Any]] = {}
    if sfile.is_file():
        saved_meta = (json.loads(sfile.read_text(encoding="utf-8"))).get("latents") or {}

    def _collect_safe_bundles(root_dir: Path) -> list[Path]:
        found: list[Path] = []
        if not root_dir.is_dir() or is_reparse_or_symlink(root_dir):
            return found
        stack = [root_dir]
        while stack:
            cur = stack.pop()
            if has_reparse_ancestor(cur, sdir):
                continue
            try:
                children = sorted(cur.iterdir(), key=lambda p: p.name)
            except OSError:
                continue
            for child in children:
                if is_reparse_or_symlink(child) or not child.is_dir():
                    continue
                try:
                    c_res = child.resolve()
                except OSError:
                    continue
                if not c_res.is_relative_to(sdir_res):
                    continue
                if child.name.endswith(".regenerate"):
                    found.append(child)
                else:
                    stack.append(child)
        found.sort()
        return found

    bundles: list[Path] = []
    for sub in ("artifacts", "outputs"):
        bundles.extend(_collect_safe_bundles(sdir / sub))

    results: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for bundle in bundles:
        if not bundle.is_dir() or has_reparse_ancestor(bundle, sdir):
            continue
        rel = bundle.relative_to(sdir).as_posix()
        artifact_id = f"lat_{hashlib.sha256(rel.encode('utf-8')).hexdigest()[:12]}"
        seen_ids.add(artifact_id)
        latent_file = bundle / "draft.safetensors"
        draft_mp4 = bundle / "draft.mp4"
        wf_file = bundle / "workflow.json"
        meta_entry = saved_meta.get(artifact_id) or {}
        cache_dir = bundle.parent / ".regenerate-cache"
        latent_safe = latent_file.is_file() and not is_reparse_or_symlink(latent_file) and latent_file.resolve().is_relative_to(bundle.resolve())
        latent_bytes = latent_file.stat().st_size if latent_safe else 0
        cache_safe = (
            cache_dir.is_dir()
            and not has_reparse_ancestor(cache_dir, sdir)
            and cache_dir.resolve().is_relative_to(sdir_res)
        )
        results.append({
            "artifact_id": artifact_id,
            "name": bundle.name,
            "bundle_rel": rel,
            "bundle_path": str(bundle),
            "latent_available": latent_safe,
            "latent_bytes": latent_bytes,
            "cache_bytes": _scan_dir_bytes(cache_dir) if cache_safe else 0,
            "has_draft_mp4": draft_mp4.is_file() and not is_reparse_or_symlink(draft_mp4),
            "has_manifest": wf_file.is_file() and not is_reparse_or_symlink(wf_file),
            "pinned": bool(meta_entry.get("pinned", False)),
            "discarded": not latent_safe,
            "discarded_at": meta_entry.get("discarded_at"),
        })

    for aid, entry in saved_meta.items():
        if aid not in seen_ids:
            results.append({
                "artifact_id": aid,
                "name": entry.get("name", aid),
                "bundle_rel": entry.get("bundle_rel", ""),
                "bundle_path": entry.get("bundle_path", ""),
                "latent_available": False,
                "latent_bytes": 0,
                "cache_bytes": 0,
                "has_draft_mp4": False,
                "has_manifest": False,
                "pinned": bool(entry.get("pinned", False)),
                "discarded": True,
                "discarded_at": entry.get("discarded_at"),
            })
    return results


def set_latent_pinned(session_dir: Path, artifact_id: str, pinned: bool) -> dict[str, Any]:
    sdir = Path(session_dir)
    with _SESSION_LOCK:
        latents = {item["artifact_id"]: item for item in list_session_latents(sdir)}
        if artifact_id not in latents:
            raise FileNotFoundError(f"Latent artifact not found in session: {artifact_id}")
        sfile = sdir / "session.json"
        sdoc = json.loads(sfile.read_text(encoding="utf-8"))
        store_map = sdoc.setdefault("latents", {})
        cur = dict(store_map.get(artifact_id) or latents[artifact_id])
        cur["pinned"] = bool(pinned)
        store_map[artifact_id] = cur
        sdoc["updated_at"] = now_iso()
        _atomic_write_json(sfile, sdoc)
        return cur


def discard_latent(session_dir: Path, artifact_id: str, *, include_caches: bool = True) -> dict[str, Any]:
    """Delete heavy `draft.safetensors` (and sibling caches only when unused) strictly inside session_dir."""
    from .pack_helpers import has_reparse_ancestor, is_reparse_or_symlink

    sdir = Path(session_dir)
    if is_reparse_or_symlink(sdir):
        raise ValueError(f"Каталог сессии является запрещённой ссылкой: {sdir}")
    sdir_res = sdir.resolve()
    with _SESSION_LOCK:
        latents = {item["artifact_id"]: item for item in list_session_latents(sdir)}
        if artifact_id not in latents:
            raise FileNotFoundError(f"Latent artifact not found in session: {artifact_id}")
        info = latents[artifact_id]
        bundle_rel = str(info.get("bundle_rel") or "").strip()
        if not bundle_rel:
            raise ValueError(f"Латентный бандл не содержит безопасный bundle_rel: {artifact_id}")
        bundle = sdir / bundle_rel
        if has_reparse_ancestor(bundle, sdir):
            raise ValueError(f"Путь к бандлу содержит запрещённую ссылку: {bundle}")
        bundle_res = bundle.resolve()
        if not bundle_res.is_relative_to(sdir_res):
            raise ValueError(f"Путь к бандлу выходит за пределы сессии: {bundle_res}")

        freed = 0
        if bundle.is_dir():
            lat = bundle / "draft.safetensors"
            if lat.is_file() and not is_reparse_or_symlink(lat) and lat.resolve().parent == bundle_res:
                freed += lat.stat().st_size
                lat.unlink()
            if include_caches:
                cache_dir = bundle.parent / ".regenerate-cache"
                has_live_sibling = any(
                    sib != bundle
                    and sib.is_dir()
                    and not has_reparse_ancestor(sib, sdir)
                    and (sib / "draft.safetensors").is_file()
                    and not is_reparse_or_symlink(sib / "draft.safetensors")
                    for sib in bundle.parent.glob("*.regenerate")
                )
                if (
                    not has_live_sibling
                    and cache_dir.is_dir()
                    and not has_reparse_ancestor(cache_dir, sdir)
                    and cache_dir.resolve().is_relative_to(sdir_res)
                ):
                    freed += _scan_dir_bytes(cache_dir)
                    shutil.rmtree(cache_dir, ignore_errors=True)
        sfile = sdir / "session.json"
        sdoc = json.loads(sfile.read_text(encoding="utf-8"))
        store_map = sdoc.setdefault("latents", {})
        entry = dict(store_map.get(artifact_id) or info)
        entry.update({"latent_available": False, "latent_bytes": 0, "discarded": True, "discarded_at": now_iso()})
        store_map[artifact_id] = entry
        sdoc["updated_at"] = now_iso()
        _atomic_write_json(sfile, sdoc)
        return {"artifact_id": artifact_id, "freed_bytes": freed, "bundle_rel": info["bundle_rel"]}


def finish_session(session_dir: Path, *, discard_unpinned_latents: bool = False) -> dict[str, Any]:
    sdir = Path(session_dir)
    freed = 0
    discarded_ids: list[str] = []
    if discard_unpinned_latents:
        for item in list_session_latents(sdir):
            if item.get("latent_available") and not item.get("pinned"):
                res = discard_latent(sdir, item["artifact_id"])
                freed += int(res.get("freed_bytes") or 0)
                discarded_ids.append(item["artifact_id"])
    with _SESSION_LOCK:
        sfile = sdir / "session.json"
        sdoc = json.loads(sfile.read_text(encoding="utf-8"))
        sdoc["status"] = "finished"
        sdoc["finished_at"] = now_iso()
        sdoc["updated_at"] = sdoc["finished_at"]
        _atomic_write_json(sfile, sdoc)
    return {"session_id": sdoc["session_id"], "status": "finished", "freed_bytes": freed, "discarded_ids": discarded_ids}


def list_sessions(sessions_root: Path | None = None) -> list[dict[str, Any]]:
    root = Path(sessions_root) if sessions_root else get_sessions_root()
    if not root.is_dir():
        return []
    days: list[dict[str, Any]] = []
    for day_dir in sorted(root.iterdir(), key=lambda p: p.name, reverse=True):
        if not day_dir.is_dir() or not _DATE_DIR_RE.match(day_dir.name):
            continue
        day_sessions: list[dict[str, Any]] = []
        for sdir in sorted(day_dir.iterdir(), key=lambda p: p.name, reverse=True):
            sfile = sdir / "session.json"
            if not sdir.is_dir() or not sfile.is_file():
                continue
            try:
                sdoc = json.loads(sfile.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            latents = list_session_latents(sdir)
            runs = list_session_runs(sdir)
            unpinned_bytes = sum(x["latent_bytes"] + x["cache_bytes"] for x in latents if x["latent_available"] and not x["pinned"])
            pinned_bytes = sum(x["latent_bytes"] for x in latents if x["latent_available"] and x["pinned"])
            day_sessions.append({
                "session_id": sdoc.get("session_id", f"{day_dir.name}/{sdir.name}"),
                "date": sdoc.get("date", day_dir.name),
                "seq": int(sdoc.get("seq") or 0),
                "slug": sdoc.get("slug", sdir.name),
                "folder": sdir.name,
                "title": sdoc.get("title", sdir.name),
                "source": sdoc.get("source", "flow"),
                "status": sdoc.get("status", "active"),
                "created_at": sdoc.get("created_at", ""),
                "updated_at": sdoc.get("updated_at", ""),
                "run_count": len(runs),
                "latest_run": runs[0] if runs else None,
                "unpinned_latent_bytes": unpinned_bytes,
                "pinned_latent_bytes": pinned_bytes,
                "latents_count": sum(1 for x in latents if x["latent_available"]),
            })
        if day_sessions:
            day_sessions.sort(key=lambda x: (x["seq"], x["created_at"]), reverse=True)
            days.append({"date": day_dir.name, "sessions": day_sessions})
    return days
