"""Dynamic Tela CLI / Engine capability discovery and safe expert-flag validation."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import threading
from typing import Any

from .pack_helpers import BIN_DIR, ROOT, resolve_v_models_root


_ENGINE_LOCK = threading.Lock()
_ENGINE_CACHE: dict[str, Any] = {}
_ENGINE_SIG: tuple[Any, ...] = ()

# All CLI flags explicitly surfaced by Tela Flow nodes / widgets (so newly added flags stand out automatically).
KNOWN_FLOW_FLAGS: frozenset[str] = frozenset({
    "--audio",
    "--canvas",
    "--cfg",
    "--checkpoint",
    "--control",
    "--controlnet",
    "--crf",
    "--cuda-graph",
    "--denoise",
    "--device",
    "--diff-diffusion",
    "--dial",
    "--dwd-adapter",
    "--facefix",
    "--first-frame",
    "--frames",
    "--gpu-limit",
    "--height",
    "--image-vae",
    "--keyframe-until",
    "--knots",
    "--last-frame",
    "--latent-upscaler",
    "--lora",
    "--mask",
    "--models",
    "--pins",
    "--pix-fmt",
    "--plato-key",
    "--preload-codecs",
    "--prompt",
    "--prompt-neg",
    "--qkv-chunk",
    "--quant",
    "--ram-budget",
    "--ref",
    "--ref-cache",
    "--ref-mask",
    "--ref-tokens",
    "--ref-vlm-drop",
    "--refmod",
    "--remake",
    "--reuse",
    "--sampler",
    "--seed",
    "--shift",
    "--shots",
    "--size",
    "--spark",
    "--spark-min-rows",
    "--spark-reblock-reuse",
    "--spark-tau",
    "--spark-topk",
    "--spark-warmup",
    "--step-cache",
    "--step-cache-thresh",
    "--steps",
    "--swiglu-quant",
    "--text-encoder",
    "--upscaler",
    "--video-vae",
    "--video-vae-decode",
    "--vram-budget",
    "--width",
    "--window-blend",
    "--window-frames",
    "--window-overlap",
    "--window-rope",
    "--concept",
    "--description",
    "--dtype",
    "--retention",
})

# Non-render subcommand flags (serve / doctor / quantize / meta) excluded from "unmapped render options"
NON_RENDER_SUBCOMMAND_FLAGS: frozenset[str] = frozenset({
    "--act-scales",
    "--format",
    "--hadamard",
    "--hessians",
    "--in",
    "--json",
    "--key",
    "--listen",
    "--port",
    "--request",
    "--version",
})

# Flags controlled strictly by FlowExecutor for sandbox, IO containment, and device ownership.
EXECUTOR_OWNED_FLAGS: frozenset[str] = frozenset({
    "-o",
    "--output",
    "-i",
    "--input",
    "--models",
    "--device",
    "--bin",
    "--api-key",
    "--api-key-file",
    "--spill-dir",
    "--capture-hessians",
    "--from",
    "--name",
    "--metadata",
    "--preview",
    "--preview-scale",
})

_FLAG_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_])(--[a-z][a-z0-9-]*)")


def _run_short_cli(argv: list[str], *, timeout: float = 10.0) -> tuple[int, str, str]:
    env = dict(os.environ)
    tmp_dir = Path(env.get("TELA_FLOW_TEMP_DIR") or r"V:\Tela_Cache\tmp")
    tmp_dir.mkdir(parents=True, exist_ok=True)
    env["TEMP"] = str(tmp_dir)
    env["TMP"] = str(tmp_dir)
    env["TMPDIR"] = str(tmp_dir)
    env["TELA_MODELS"] = str(resolve_v_models_root())
    try:
        proc = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
            cwd=str(ROOT),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
        )
        return int(proc.returncode), proc.stdout or "", proc.stderr or ""
    except (OSError, subprocess.SubprocessError) as exc:
        return -1, "", str(exc)


def _extract_flags_from_help(text: str) -> list[str]:
    flags: set[str] = set()
    for m in _FLAG_TOKEN_RE.finditer(text or ""):
        tok = m.group(1)
        if len(tok) >= 4:
            flags.add(tok)
    return sorted(flags)


def _extract_section_choices(help_text: str, flag: str, fallback: tuple[str, ...]) -> list[str]:
    pattern = re.compile(re.escape(flag) + r"\s+<([^>\n]+)>")
    m = pattern.search(help_text or "")
    if m and "|" in m.group(1):
        items = [x.split("[", 1)[0].split(":", 1)[0].strip() for x in m.group(1).split("|")]
        cleaned = [x for x in items if x and not x.startswith("<") and x != "..."]
        if cleaned:
            return cleaned
    return list(fallback)


def inspect_engine(*, force_refresh: bool = False) -> dict[str, Any]:
    """Probe `tela.exe doctor --json` and `--help`, caching until binary or model root changes."""
    global _ENGINE_CACHE, _ENGINE_SIG

    exe = BIN_DIR / "tela.exe"
    v_models = resolve_v_models_root()
    try:
        st = exe.stat() if exe.is_file() else None
        sig = (str(exe), int(st.st_size) if st else 0, int(st.st_mtime_ns) if st else 0, str(v_models))
    except OSError:
        sig = (str(exe), 0, 0, str(v_models))

    with _ENGINE_LOCK:
        if not force_refresh and _ENGINE_CACHE and _ENGINE_SIG == sig:
            return _ENGINE_CACHE

    doctor: dict[str, Any] = {}
    help_text = ""
    if exe.is_file():
        rc_doc, out_doc, _ = _run_short_cli([str(exe), "doctor", "--json", "--models", str(v_models)], timeout=10.0)
        if rc_doc == 0 and out_doc.strip():
            try:
                parsed = json.loads(out_doc)
                if isinstance(parsed, dict):
                    doctor = parsed
            except json.JSONDecodeError:
                doctor = {}
        _, out_help, err_help = _run_short_cli([str(exe), "render", "--help"], timeout=8.0)
        help_text = (out_help + "\n" + err_help).strip()

    discovered_flags = _extract_flags_from_help(help_text)
    mapped_flags = [f for f in discovered_flags if f in KNOWN_FLOW_FLAGS]
    unmapped_flags = [
        f for f in discovered_flags
        if f not in KNOWN_FLOW_FLAGS and f not in EXECUTOR_OWNED_FLAGS and f not in NON_RENDER_SUBCOMMAND_FLAGS
    ]

    samplers = _extract_section_choices(
        help_text,
        "--sampler",
        ("lcm", "euler", "piflow", "res_multistep", "res_2s", "er_sde", "euler_ancestral", "dpmpp_2m", "dpmpp_2m_sde", "dpmpp_3m_sde"),
    )
    workers_status = {
        "tela_exe": exe.is_file(),
        "tela_thermal": (BIN_DIR / "tela_thermal.exe").is_file(),
        "tela_0518": (BIN_DIR / "tela_0518.exe").is_file(),
        "tela_ic": (ROOT / "work" / "regenerate" / "ic" / "bin" / "tela_ic.exe").is_file(),
        "h3_dll": (BIN_DIR / "h3.dll").is_file(),
        "h3_draft_cfg": (BIN_DIR / "h3_draft_cfg.dll").is_file(),
        "h3_distance": (BIN_DIR / "h3_distance.dll").is_file(),
        "ffmpeg": (BIN_DIR / "ffmpeg.exe").is_file(),
    }

    gpu_info = doctor.get("gpu") if isinstance(doctor.get("gpu"), dict) else {}
    media_info = doctor.get("media") if isinstance(doctor.get("media"), dict) else {}
    assets_info = doctor.get("assets") if isinstance(doctor.get("assets"), dict) else {}
    build_info = doctor.get("build") if isinstance(doctor.get("build"), dict) else {}

    snapshot: dict[str, Any] = {
        "version": str(doctor.get("version") or ("0.5.20" if exe.is_file() else "missing")),
        "abi_version": doctor.get("abi_version", 5),
        "ok": bool(doctor.get("ok", exe.is_file())),
        "exe": str(exe),
        "gpu": gpu_info,
        "build": build_info,
        "media": media_info,
        "presets": list(assets_info.get("presets") or []),
        "workers": workers_status,
        "capabilities": {
            "codec_gazer": bool(media_info.get("codec_gazer", True if exe.is_file() else False)),
            "samplers": samplers,
            "step_caches": ["off", "tea", "taylor", "reuse", "reuse+tea"],
            "ref_tokens": ["full", "codec", "pcrg"],
            "ref_caches": ["off", "auto", "dna"],
            "dit_quants": ["auto", "bf16", "int8", "w4a4", "w4a8", "nvfp4", "nvfp4a8"],
            "attn_quants": ["auto", "f16", "fp8", "int8", "fp4"],
            "text_quants": ["auto", "int8", "int4", "w4a8", "nvfp4"],
            "vae_enc_quants": ["auto", "fp16", "int8"],
            "vae_dec_quants": ["auto", "int8", "int8:bf16", "int4"],
        },
        "discovered_flags": discovered_flags,
        "mapped_flags": mapped_flags,
        "unmapped_flags": unmapped_flags,
    }

    with _ENGINE_LOCK:
        _ENGINE_CACHE = snapshot
        _ENGINE_SIG = sig
    return snapshot


def validate_expert_args(
    raw_text: str,
    discovered_flags: list[str] | None = None,
) -> tuple[list[str], list[str], list[str]]:
    """Parse and validate optional expert CLI arguments for `tela.expert` without allowing shell/IO escape."""
    txt = str(raw_text or "").strip()
    if not txt:
        return [], [], []
    if "\x00" in txt or "\r" in txt:
        return [], [], ["Экспертные аргументы содержат недопустимые управляющие символы."]

    try:
        tokens = shlex.split(txt, posix=True)
    except ValueError as exc:
        return [], [], [f"Ошибка разбора экспертных аргументов: {exc}"]

    if not tokens:
        return [], [], []

    known_set = set(discovered_flags or ()) | KNOWN_FLOW_FLAGS
    warnings: list[str] = []
    errors: list[str] = []

    def _unsafe_arg_reason(val: str) -> str:
        s = val.strip()
        if not s:
            return ""
        if ".." in s or "file://" in s.lower():
            return f"Аргумент содержит запрещённый обход путей или file://: {val!r}"
        if s.startswith("@"):
            return f"Аргумент не может начинаться с '@' (чтение произвольных файлов запрещено): {val!r}"
        if re.match(r"^[A-Za-z]:", s) or s.startswith(("/", "\\")):
            return f"Аргумент содержит абсолютный/сетевой путь: {val!r}"
        return ""

    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        if idx == 0 and not tok.startswith("-"):
            errors.append(f"Экспертные аргументы должны начинаться с --флага, а не с '{tok}'.")
            break
        if tok.startswith("-"):
            if "=" in tok:
                flag_name, inline_val = tok.split("=", 1)
                bad_inline = _unsafe_arg_reason(inline_val)
                if bad_inline:
                    errors.append(bad_inline)
            else:
                flag_name = tok
            if flag_name in EXECUTOR_OWNED_FLAGS:
                errors.append(f"Флаг {flag_name} управляется Tela Flow напрямую (для безопасности путей и GPU) и запрещён в Expert.")
            elif not re.match(r"^--[a-z][a-z0-9-]*$", flag_name):
                errors.append(f"Некорректный формат флага: {tok!r}")
            elif known_set and flag_name not in known_set:
                warnings.append(f"Флаг {flag_name} не найден в текущей справке tela.exe (будет проверен при запуске).")
        else:
            bad_tok = _unsafe_arg_reason(tok)
            if bad_tok:
                errors.append(bad_tok)
        idx += 1

    if errors:
        return [], warnings, errors
    return tokens, warnings, []
