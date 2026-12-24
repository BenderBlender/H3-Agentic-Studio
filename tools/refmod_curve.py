"""Inspect, set, clear, and preview per-frame curves inside RefMod .safetensors files.

Works immediately with live bin/tela.exe (v0.5.26+) without modifying tensor payloads
or re-encoding through the VAE. Follows the exact schema in native/src/models/h3/refmod.cpp:
  refmod_meta.refmod_config.curve = [direction, shape, value]
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import struct
import sys
import tempfile
from pathlib import Path

DIRECTIONS = ("constant", "concept_at_start", "concept_at_middle", "concept_at_end", "concept_at_ends")
DIR_ALIASES = {"decrease": "concept_at_start", "increase": "concept_at_end"}
SHAPES = (
    "linear",
    "ease",
    "sigmoid",
    "tanh",
    "quadratic",
    "cubic",
    "exponential",
    "stair",
    "elastic",
    "bump",
    "dip",
)
LEGACY = {
    "flat": ("constant", "linear", 1.0),
    "fade_in": ("concept_at_end", "linear", 1.0),
    "fade_out": ("concept_at_start", "linear", 1.0),
    "bump": ("concept_at_end", "bump", 1.0),
    "dip": ("constant", "dip", 1.0),
}
META_KEYS = ("refmod_meta", "audio_refmod_meta")


def parse_curve_spec(text: str) -> list:
    low = text.strip().lower()
    if low in LEGACY:
        d, s, v = LEGACY[low]
        return [d, s, v]
    parts = [p.strip() for p in text.split(":")]
    if len(parts) not in (2, 3):
        raise ValueError(f"Invalid curve '{text}': expected <direction>:<shape>[:<0..1>] or legacy preset")
    d = DIR_ALIASES.get(parts[0].lower(), parts[0].lower())
    s = parts[1].lower()
    if d not in DIRECTIONS:
        raise ValueError(f"Invalid direction '{parts[0]}' (valid: {', '.join(DIRECTIONS)}, increase, decrease)")
    if s not in SHAPES:
        raise ValueError(f"Invalid shape '{parts[1]}' (valid: {', '.join(SHAPES)})")
    v = 1.0
    if len(parts) == 3:
        if not parts[2]:
            raise ValueError(f"Empty curve value in '{text}'")
        v = float(parts[2])
        if not math.isfinite(v) or not (0.0 <= v <= 1.0):
            raise ValueError(f"Curve value must be finite in [0, 1], got {parts[2]}")
    return [d, s, v]


def ease(shape: str, x: float) -> float:
    if shape == "linear":
        return x
    if shape == "ease":
        return x * x * (3.0 - 2.0 * x)
    if shape == "sigmoid":
        return 1.0 / (1.0 + math.exp(-12.0 * (x - 0.5)))
    if shape == "tanh":
        return 0.5 * (math.tanh(8.0 * (x - 0.5)) + 1.0)
    if shape == "quadratic":
        return x * x
    if shape == "cubic":
        return x * x * x
    if shape == "exponential":
        return (2.0 ** x) - 1.0
    if shape == "stair":
        return min(1.0, math.floor(x * 4.0) / 3.0)
    if shape == "elastic":
        if x <= 0.0:
            return 0.0
        if x >= 1.0:
            return 1.0
        return (2.0 ** (-10.0 * x)) * math.sin((x * 10.0 - 0.75) * (2.0 * math.pi / 3.0)) + 1.0
    if shape == "bump":
        return 1.0 - abs(2.0 * x - 1.0)
    if shape == "dip":
        return abs(2.0 * x - 1.0)
    raise ValueError(shape)


def curve_weights(curve: list, t: int) -> list[float]:
    d, s, v = curve
    if t <= 1:
        return [max(0.0, min(1.0, v))]
    out = []
    for i in range(t):
        x = i / float(t - 1)
        if d == "constant":
            y = 1.0 if s == "linear" else ease(s, x)
        else:
            ey = ease(s, x)
            if d == "concept_at_end":
                y = ey
            elif d == "concept_at_start":
                y = 1.0 - ey
            elif d == "concept_at_middle":
                y = 1.0 - abs(2.0 * ey - 1.0)
            else:  # concept_at_ends
                y = abs(2.0 * ey - 1.0)
        out.append(round(max(0.0, min(1.0, v * y)), 4))
    return out


def read_header(path: Path) -> tuple[dict, int]:
    with path.open("rb") as f:
        raw_len = f.read(8)
        if len(raw_len) != 8:
            raise ValueError(f"Truncated safetensors header: {path}")
        (hlen,) = struct.unpack("<Q", raw_len)
        header_bytes = f.read(hlen)
        if len(header_bytes) != hlen:
            raise ValueError(f"Truncated safetensors metadata: {path}")
        return json.loads(header_bytes.decode("utf-8")), 8 + hlen


def write_header_copy_payload(src: Path, header: dict, payload_offset: int, dst: Path) -> None:
    enc = json.dumps(header, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    tmp_dir = Path(os.environ.get("TEMP") or dst.parent)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".refmod_curve_", suffix=".tmp", dir=str(dst.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as out_f, src.open("rb") as in_f:
            out_f.write(struct.pack("<Q", len(enc)))
            out_f.write(enc)
            in_f.seek(payload_offset)
            shutil.copyfileobj(in_f, out_f, length=4 * 1024 * 1024)
            out_f.flush()
            os.fsync(out_f.fileno())
        os.replace(tmp_path, dst)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def update_member_curve(header: dict, curve: list | None, member_index: int | None) -> tuple[str, dict]:
    md = header.get("__metadata__")
    if not isinstance(md, dict):
        raise ValueError("Missing __metadata__ in safetensors header")
    key = next((k for k in META_KEYS if k in md), None)
    if key is None:
        raise ValueError("Not a RefMod file (missing refmod_meta / audio_refmod_meta)")
    meta = json.loads(md[key])

    def apply_one(obj: dict) -> None:
        raw_cfg = obj.get("refmod_config")
        cfg = json.loads(raw_cfg) if isinstance(raw_cfg, str) else (dict(raw_cfg) if isinstance(raw_cfg, dict) else {})
        if curve is None:
            cfg.pop("curve", None)
        else:
            cfg["curve"] = curve
        if cfg:
            obj["refmod_config"] = json.dumps(cfg, ensure_ascii=False, separators=(",", ":"))
        else:
            obj.pop("refmod_config", None)

    if meta.get("kind") == "bundle":
        members = meta.get("members")
        if not isinstance(members, list) or not members:
            raise ValueError("Malformed RefMod v5 bundle")
        if member_index is None:
            for m in members:
                if isinstance(m, dict):
                    apply_one(m)
        else:
            if not (0 <= member_index < len(members)):
                raise IndexError(f"member index {member_index} out of range 0..{len(members) - 1}")
            apply_one(members[member_index])
    else:
        apply_one(meta)
    md[key] = json.dumps(meta, ensure_ascii=False, separators=(",", ":"))
    return key, meta


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Inspect/edit per-frame curve metadata in RefMod .safetensors files.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_show = sub.add_parser("show", help="Show RefMod metadata and curve.")
    p_show.add_argument("path", type=Path)

    p_prev = sub.add_parser("preview", help="Print per-frame weights for a curve spec and latent length T.")
    p_prev.add_argument("--curve", required=True)
    p_prev.add_argument("--frames-latent", type=int, default=9)

    p_set = sub.add_parser("set", help="Set refmod_config.curve without touching tensor bytes.")
    p_set.add_argument("path", type=Path)
    p_set.add_argument("--curve", required=True, help="<direction>:<shape>[:<0..1>] or flat|fade_in|fade_out|bump|dip")
    p_set.add_argument("--member", type=int, default=None, help="Optional bundle member index (0-based).")
    p_set.add_argument("-o", "--output", type=Path, default=None, help="Optional output path (defaults to in-place).")

    p_clr = sub.add_parser("clear", help="Remove refmod_config.curve.")
    p_clr.add_argument("path", type=Path)
    p_clr.add_argument("--member", type=int, default=None)
    p_clr.add_argument("-o", "--output", type=Path, default=None)

    args = ap.parse_args(argv)
    if args.cmd == "preview":
        c = parse_curve_spec(args.curve)
        ws = curve_weights(c, args.frames_latent)
        print(json.dumps({"curve": c, "latent_t": args.frames_latent, "weights": ws}, ensure_ascii=False))
        return 0

    header, offset = read_header(args.path)
    if args.cmd == "show":
        md = header.get("__metadata__") or {}
        key = next((k for k in META_KEYS if k in md), None)
        if key is None:
            print("Not a RefMod file", file=sys.stderr)
            return 1
        print(json.dumps(json.loads(md[key]), indent=2, ensure_ascii=False))
        return 0

    curve = None if args.cmd == "clear" else parse_curve_spec(args.curve)
    _, meta = update_member_curve(header, curve, args.member)
    dst = args.output or args.path
    write_header_copy_payload(args.path, header, offset, dst)
    print(json.dumps({"saved": str(dst), "curve": curve, "kind": meta.get("kind")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
