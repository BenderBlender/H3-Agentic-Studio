"""Lossless MP4 workflow metadata embedding and extraction (`tela_flow` global atom)."""

from __future__ import annotations

import base64
import binascii
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
from typing import Any
from uuid import uuid4
import zlib

from .contracts import GRAPH_SCHEMA, MP4_META_FORMAT


ROOT = Path(__file__).resolve().parents[1]
TAG_KEY = "tela_flow"
TAG_PREFIX = "TELAFLOW1."
MAX_ENCODED_BYTES = 256 * 1024
MAX_DECOMPRESSED_BYTES = 2 * 1024 * 1024

_SECRET_SUBSTRINGS = ("key", "token", "secret", "password", "auth")


def resolve_ffmpeg_bins(bin_dir: Path | None = None) -> tuple[Path, Path]:
    base = Path(bin_dir) if bin_dir else (ROOT / "bin")
    ffmpeg = base / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    ffprobe = base / ("ffprobe.exe" if os.name == "nt" else "ffprobe")
    if not ffmpeg.is_file():
        raise FileNotFoundError(f"FFmpeg binary not found: {ffmpeg}")
    if not ffprobe.is_file():
        raise FileNotFoundError(f"FFprobe binary not found: {ffprobe}")
    return ffmpeg, ffprobe


def _flow_temp_dir(fallback_dir: Path) -> Path:
    custom = (os.getenv("TELA_FLOW_TEMP_DIR") or "").strip()
    if custom:
        p = Path(custom)
    else:
        cache_dir = Path(os.getenv("TELA_FLOW_CACHE_DIR") or r"V:\Tela_Cache\Flow")
        p = cache_dir / "temp" if cache_dir.drive and Path(cache_dir.drive + "\\").exists() else fallback_dir
    p.mkdir(parents=True, exist_ok=True)
    return p


def _escape_ffmetadata(value: str) -> str:
    out: list[str] = []
    for ch in str(value):
        if ch in ("\\", "=", ";", "#"):
            out.append("\\" + ch)
        elif ch == "\n":
            out.append("\\\n")
        elif ch == "\r":
            continue
        else:
            out.append(ch)
    return "".join(out)


def _canonical_json_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sanitize_mapping(data: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for k, v in data.items():
        low = str(k).lower()
        if any(tok in low for tok in _SECRET_SUBSTRINGS):
            continue
        if isinstance(v, dict):
            cleaned[k] = _sanitize_mapping(v)
        else:
            cleaned[k] = v
    return cleaned


def build_mp4_payload(
    graph: dict[str, Any],
    *,
    run: dict[str, Any] | None = None,
    output_node: str = "",
    assets: list[dict[str, Any]] | None = None,
    models: list[str] | None = None,
) -> dict[str, Any]:
    """Construct a portable, secret-free MP4 workflow payload."""
    graph_copy = json.loads(json.dumps(graph or {"schema": GRAPH_SCHEMA, "nodes": {}}, ensure_ascii=False))
    run_summary: dict[str, Any] = {}
    if run:
        nodes_summary: dict[str, Any] = {}
        for nid, nstate in (run.get("nodes") or {}).items():
            if not isinstance(nstate, dict):
                continue
            launch = nstate.get("launch") or {}
            worker_raw = str(launch.get("worker") or "")
            nodes_summary[nid] = {
                "status": nstate.get("status"),
                "reused_from": nstate.get("reused_from"),
                "cache_key": nstate.get("cache_key"),
                "effective": _sanitize_mapping(nstate.get("effective") or {}),
                "worker": Path(worker_raw).name if worker_raw else "",
                "worker_sha256": launch.get("worker_sha256", ""),
                "models": list(nstate.get("models") or []),
                "timings_ms": dict(nstate.get("timings_ms") or {}),
                "thermal": dict(nstate.get("thermal") or {}),
            }
        run_summary = {
            "id": run.get("id", ""),
            "source": run.get("source", ""),
            "status": run.get("status", ""),
            "targets": list(run.get("targets") or []),
            "started_at": run.get("started_at", ""),
            "finished_at": run.get("finished_at", ""),
            "nodes": nodes_summary,
        }

    sanitized_assets: list[dict[str, Any]] = []
    for item in assets or []:
        if not isinstance(item, dict):
            continue
        src = str(item.get("name") or item.get("file") or item.get("path") or "")
        sanitized_assets.append({
            "name": Path(src).name if src else "",
            "role": item.get("role", ""),
            "sha256": item.get("sha256", ""),
            "bytes": item.get("bytes"),
        })

    return {
        "format": MP4_META_FORMAT,
        "graph": graph_copy,
        "run": run_summary,
        "output_node": output_node,
        "assets": sanitized_assets,
        "models": list(models or []),
    }


def encode_mp4_tag(payload: dict[str, Any]) -> str:
    """Encode portable workflow payload as `TELAFLOW1.<sha256>.<base64url-gzip-json>`."""
    if not isinstance(payload, dict) or payload.get("format") != MP4_META_FORMAT:
        raise ValueError(f"Expected payload with format={MP4_META_FORMAT!r}")

    def _encode_bytes(raw: bytes) -> str:
        if len(raw) > MAX_DECOMPRESSED_BYTES:
            raise ValueError(f"Decompressed workflow payload exceeds {MAX_DECOMPRESSED_BYTES} bytes ({len(raw)})")
        digest = hashlib.sha256(raw).hexdigest()
        gz = gzip.compress(raw, compresslevel=9, mtime=0)
        b64 = base64.urlsafe_b64encode(gz).decode("ascii").rstrip("=")
        tag = f"{TAG_PREFIX}{digest}.{b64}"
        if len(tag.encode("ascii")) > MAX_ENCODED_BYTES:
            raise ValueError(f"Encoded MP4 tag exceeds {MAX_ENCODED_BYTES} bytes ({len(tag)})")
        return tag

    raw = _canonical_json_bytes(payload)
    try:
        return _encode_bytes(raw)
    except ValueError:
        # Compact optional verbose per-node model arrays if near limit while keeping graph intact.
        trimmed = json.loads(raw.decode("utf-8"))
        for nstate in ((trimmed.get("run") or {}).get("nodes") or {}).values():
            if isinstance(nstate, dict):
                nstate.pop("models", None)
        return _encode_bytes(_canonical_json_bytes(trimmed))


def decode_mp4_tag(raw_tag: str) -> dict[str, Any]:
    """Decode and strictly verify a `TELAFLOW1.<sha256>.<b64>` metadata string."""
    if not isinstance(raw_tag, str) or not raw_tag.startswith(TAG_PREFIX):
        raise ValueError("Invalid or missing TELAFLOW1 prefix")
    if len(raw_tag.encode("ascii", errors="strict")) > MAX_ENCODED_BYTES:
        raise ValueError("Encoded MP4 metadata tag exceeds safety limit")
    rest = raw_tag[len(TAG_PREFIX) :]
    if "." not in rest:
        raise ValueError("Malformed TELAFLOW1 tag (missing digest separator)")
    expected_sha, b64_part = rest.split(".", 1)
    if len(expected_sha) != 64 or any(c not in "0123456789abcdef" for c in expected_sha):
        raise ValueError("Malformed SHA-256 digest in TELAFLOW1 tag")

    pad = "=" * (-len(b64_part) % 4)
    try:
        compressed = base64.urlsafe_b64decode(b64_part + pad)
    except (binascii.Error, ValueError) as exc:
        raise ValueError(f"Corrupt base64url payload in TELAFLOW1 tag: {exc}") from exc
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as gz:
            raw = gz.read(MAX_DECOMPRESSED_BYTES + 1)
    except (gzip.BadGzipFile, EOFError, OSError, zlib.error) as exc:
        raise ValueError(f"Corrupt compressed TELAFLOW1 payload: {exc}") from exc
    if len(raw) > MAX_DECOMPRESSED_BYTES:
        raise ValueError("Decompressed MP4 workflow payload exceeds safety limit")
    actual_sha = hashlib.sha256(raw).hexdigest()
    if actual_sha != expected_sha:
        raise ValueError(f"TELAFLOW1 SHA-256 mismatch: expected {expected_sha}, got {actual_sha}")
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Malformed JSON in TELAFLOW1 payload: {exc}") from exc
    if not isinstance(doc, dict) or doc.get("format") != MP4_META_FORMAT:
        raise ValueError(f"Unsupported MP4 metadata format: {doc.get('format')!r}")
    if "graph" in doc and not isinstance(doc["graph"], dict):
        raise ValueError("TELAFLOW1 'graph' must be a JSON object")
    if doc.get("run") is not None and not isinstance(doc["run"], dict):
        raise ValueError("TELAFLOW1 'run' must be a JSON object")
    return doc


def _read_existing_tags(mp4_path: Path, ffprobe: Path) -> dict[str, str]:
    proc = subprocess.run(
        [str(ffprobe), "-v", "error", "-show_entries", "format_tags", "-of", "json", str(mp4_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    info = json.loads(proc.stdout or "{}")
    tags = ((info.get("format") or {}).get("tags")) or {}
    return {str(k): str(v) for k, v in tags.items() if k and v is not None}


def embed_workflow_metadata(
    source_mp4: Path,
    payload: dict[str, Any],
    *,
    target_mp4: Path | None = None,
    bin_dir: Path | None = None,
    extra_tags: dict[str, str] | None = None,
) -> Path:
    """Losslessly write `tela_flow` metadata into an MP4 container via `-c copy -movflags +faststart+use_metadata_tags`.

    If `target_mp4` is None or equals `source_mp4`, atomically replaces `source_mp4`.
    If `target_mp4` is a distinct new path, stages in `target_mp4.parent` so Windows NTFS ACLs inherit cleanly.
    """
    src = Path(source_mp4)
    if not src.is_file():
        raise FileNotFoundError(f"Source MP4 not found: {src}")
    dst = Path(target_mp4) if target_mp4 is not None else src
    dst.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg, ffprobe = resolve_ffmpeg_bins(bin_dir)

    tags = _read_existing_tags(src, ffprobe)
    tags.pop("encoder", None)
    if extra_tags:
        for k, v in extra_tags.items():
            tags[str(k)] = str(v)
    tags[TAG_KEY] = encode_mp4_tag(payload)

    tmp_dir = _flow_temp_dir(dst.parent)
    meta_file = tmp_dir / f".ffmeta_{uuid4().hex}.txt"
    staged = dst.with_name(f".{dst.name}.{uuid4().hex}.part.mp4")

    lines = [";FFMETADATA1"]
    for k, v in tags.items():
        lines.append(f"{_escape_ffmetadata(k)}={_escape_ffmetadata(v)}")

    try:
        meta_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        cmd = [
            str(ffmpeg),
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-i",
            str(src),
            "-f",
            "ffmetadata",
            "-i",
            str(meta_file),
            "-map",
            "0:v?",
            "-map",
            "0:a?",
            "-map",
            "0:s?",
            "-map_metadata",
            "1",
            "-c",
            "copy",
            "-movflags",
            "+faststart+use_metadata_tags",
            str(staged),
        ]
        subprocess.run(cmd, check=True)
        if dst.resolve() == src.resolve():
            os.replace(staged, dst)
        else:
            if dst.exists():
                raise FileExistsError(f"Refusing to overwrite existing target MP4: {dst}")
            staged.rename(dst)
        return dst
    finally:
        meta_file.unlink(missing_ok=True)
        staged.unlink(missing_ok=True)


def extract_workflow_metadata(mp4_path: Path, *, bin_dir: Path | None = None) -> dict[str, Any] | None:
    """Extract and validate embedded `tela_flow` metadata from an MP4 file, or return None if absent."""
    path = Path(mp4_path)
    if not path.is_file():
        raise FileNotFoundError(f"MP4 file not found: {path}")
    _, ffprobe = resolve_ffmpeg_bins(bin_dir)
    tags = _read_existing_tags(path, ffprobe)
    # Match case-insensitively because some muxers/containers normalize tag key case.
    raw_tag = tags.get(TAG_KEY)
    if raw_tag is None:
        for k, v in tags.items():
            if k.lower() == TAG_KEY:
                raw_tag = v
                break
    if not raw_tag:
        return None
    return decode_mp4_tag(raw_tag)
