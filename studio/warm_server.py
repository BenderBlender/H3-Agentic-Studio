"""Managed persistent `tela serve` lifecycle and HTTP render client for Tela Studio."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import shlex
import socket
import subprocess
import threading
import time
from typing import Any, Callable

import requests


DEFAULT_WARM_PORT = 8080
_LOG_TAIL_LIMIT = 400

_UNSUPPORTED_CLI_FLAGS = {
    "--shots": "multi-shot storyboard (--shots) uses the batch CLI runner",
    "--capture-hessians": "Hessian capture uses the CLI runner",
    "--hessians": "Hessian calibration uses the CLI runner",
    "--request": "raw --request payloads use the CLI runner",
    "--one-shot": "--one-shot requires single-process CLI lifecycle",
    "--oneshot": "--oneshot requires single-process CLI lifecycle",
    "--guide": "--guide uses explicit CLI ref routing",
    "--guides": "--guides list files use CLI",
    "--sheet": "--sheet uses explicit CLI ref routing",
}

_DIRECT_VALUE_OPTIONS = {
    "text-encoder",
    "cuda-graph",
    "swiglu-quant",
    "ref-vlm-drop",
    "qkv-chunk",
    "ref-tokens",
    "spark",
    "spark-tau",
    "spark-warmup",
    "spark-min-rows",
    "spark-topk",
    "step-cache",
    "step-cache-thresh",
    "video-vae",
    "video-vae-decode",
    "knots",
    "shift",
    "canvas",
    "mask",
    "denoise",
    "diff-diffusion",
    "diff_diffusion",
    "refmod",
    "residency",
    "encode-cache",
    "preload-codecs",
    "tokenizer",
    "act-scales",
    "format",
    "hadamard",
}

_TOGGLE_NO_VALUE_OPTIONS = {
    "facefix": "on",
}

_AUDIO_MODE_WORDS = {"forced", "generate", "none"}


class WarmServerError(RuntimeError):
    """Raised when the persistent Warm Server fails during startup or rendering."""


class WarmServerFallback(WarmServerError):
    """Raised when a job cannot execute on Warm Server and should fall back to CLI."""


@dataclass
class ServeTranslation:
    """Result of translating a compiled Studio `tela render` CLI command into a Warm Server request."""

    supported: bool
    reason: str = ""
    kind: str = ""  # "image" | "video"
    endpoint: str = ""  # "/render" | "/v1/videos"
    payload: dict[str, Any] = field(default_factory=dict)
    out_path: str = ""
    checkpoint: str = ""
    required_device: int = 0


def _read_prompt_arg(raw: str) -> str:
    if raw.startswith("@"):
        fpath = raw[1:].strip()
        if not fpath:
            raise WarmServerFallback("empty @prompt file reference")
        p = Path(fpath)
        if not p.is_file():
            raise WarmServerFallback(f"prompt file not found: {fpath}")
        return p.read_text(encoding="utf-8", errors="replace").rstrip(" \t\r\n")
    return raw


def _consume_opt_value(cmd: list[str], idx: int, eq_val: str | None) -> tuple[str, int]:
    if eq_val is not None:
        return eq_val, idx + 1
    if idx + 1 >= len(cmd):
        raise WarmServerFallback(f"missing value after {cmd[idx]}")
    return cmd[idx + 1], idx + 2


def cli_cmd_to_serve_request(cmd: list[str], *, active_device: int = 0) -> ServeTranslation:
    """Translate a Studio `tela render ...` CLI command into an HTTP `tela serve` request.

    Falls back cleanly (`supported=False`) for multi-shot storyboards, calibration flags,
    custom audio files (which use dedicated audio-stream routing in the CLI), or jobs
    targeting a different CUDA device than the resident Warm Server.
    """
    if len(cmd) < 2 or cmd[1] != "render":
        sub = cmd[1] if len(cmd) > 1 else ""
        return ServeTranslation(supported=False, reason=f"subcommand '{sub}' is not render")

    req_device = active_device
    out_path = ""
    checkpoint = ""
    prompt_raw: str | None = None
    prompt_neg_raw: str | None = None
    size_val = ""
    width = 0
    height = 0
    frames = 0
    seed: int | None = None
    cfg: float | None = None
    sampler = ""
    steps: int | None = None
    crf: int | None = None
    pix_fmt = ""
    audio_mode = ""
    dwd_adapter = ""
    image_vae = ""
    ref_mask = ""
    ref_cache = ""
    first_frame = ""
    last_frame = ""
    remake = ""
    pins = ""
    keyframe_until: float | None = None
    vram_budget = ""
    gpu_limit = ""
    window_frames: int | None = None
    window_overlap: int | None = None
    window_rope = ""
    window_blend = ""

    refs: list[str] = []
    quants: list[str] = []
    options: list[str] = []
    saw_lora = False

    i = 2
    try:
        while i < len(cmd):
            tok = cmd[i]
            if tok == "-o" or tok == "--output":
                val, i = _consume_opt_value(cmd, i, None)
                out_path = val
                continue

            if not tok.startswith("--"):
                return ServeTranslation(supported=False, reason=f"unexpected positional token '{tok}'")

            if "=" in tok:
                flag, eq_val = tok.split("=", 1)
            else:
                flag, eq_val = tok, None
            key = flag[2:].lower()
            norm_flag = f"--{key}"

            if norm_flag in _UNSUPPORTED_CLI_FLAGS:
                return ServeTranslation(supported=False, reason=_UNSUPPORTED_CLI_FLAGS[norm_flag])

            if key in ("models", "preview", "preset"):
                _, i = _consume_opt_value(cmd, i, eq_val)
                continue

            if key == "device":
                val, i = _consume_opt_value(cmd, i, eq_val)
                try:
                    req_device = int(val)
                except ValueError:
                    return ServeTranslation(supported=False, reason=f"invalid --device value '{val}'")
                if req_device != active_device:
                    return ServeTranslation(
                        supported=False,
                        reason=f"job targets GPU {req_device}, Warm Server is pinned to GPU {active_device}",
                        required_device=req_device,
                    )
                continue

            if key == "checkpoint":
                checkpoint, i = _consume_opt_value(cmd, i, eq_val)
                continue
            if key == "prompt":
                prompt_raw, i = _consume_opt_value(cmd, i, eq_val)
                continue
            if key == "prompt-neg":
                prompt_neg_raw, i = _consume_opt_value(cmd, i, eq_val)
                continue
            if key == "size":
                size_val, i = _consume_opt_value(cmd, i, eq_val)
                continue
            if key == "width":
                val, i = _consume_opt_value(cmd, i, eq_val)
                width = int(val)
                continue
            if key == "height":
                val, i = _consume_opt_value(cmd, i, eq_val)
                height = int(val)
                continue
            if key == "frames":
                val, i = _consume_opt_value(cmd, i, eq_val)
                frames = int(val)
                continue
            if key == "seed":
                val, i = _consume_opt_value(cmd, i, eq_val)
                seed = int(val)
                continue
            if key == "cfg":
                val, i = _consume_opt_value(cmd, i, eq_val)
                cfg = float(val)
                continue
            if key == "sampler":
                sampler, i = _consume_opt_value(cmd, i, eq_val)
                continue
            if key == "steps":
                val, i = _consume_opt_value(cmd, i, eq_val)
                steps = int(val)
                continue
            if key == "crf":
                val, i = _consume_opt_value(cmd, i, eq_val)
                crf = int(val)
                continue
            if key == "pix-fmt":
                pix_fmt, i = _consume_opt_value(cmd, i, eq_val)
                continue
            if key == "audio":
                val, i = _consume_opt_value(cmd, i, eq_val)
                low = val.strip().lower()
                if low in _AUDIO_MODE_WORDS:
                    audio_mode = low
                else:
                    return ServeTranslation(
                        supported=False,
                        reason="custom external/canvas audio path uses CLI soundtrack routing",
                    )
                continue
            if key == "ref":
                val, i = _consume_opt_value(cmd, i, eq_val)
                refs.append(val)
                continue
            if key == "quant":
                val, i = _consume_opt_value(cmd, i, eq_val)
                quants.append(val)
                continue
            if key == "lora":
                val, i = _consume_opt_value(cmd, i, eq_val)
                options.append(f"lora={val}")
                saw_lora = True
                continue
            if key == "dwd-adapter":
                dwd_adapter, i = _consume_opt_value(cmd, i, eq_val)
                continue
            if key == "image-vae":
                image_vae, i = _consume_opt_value(cmd, i, eq_val)
                continue
            if key == "ref-mask":
                ref_mask, i = _consume_opt_value(cmd, i, eq_val)
                continue
            if key == "ref-cache":
                ref_cache, i = _consume_opt_value(cmd, i, eq_val)
                continue
            if key == "first-frame":
                first_frame, i = _consume_opt_value(cmd, i, eq_val)
                continue
            if key == "last-frame":
                last_frame, i = _consume_opt_value(cmd, i, eq_val)
                continue
            if key == "remake":
                val, i = _consume_opt_value(cmd, i, eq_val)
                remake = val
                continue
            if key == "pins":
                pins, i = _consume_opt_value(cmd, i, eq_val)
                continue
            if key in ("keyframe-until", "keyframe_until"):
                val, i = _consume_opt_value(cmd, i, eq_val)
                keyframe_until = float(val)
                continue
            if key == "vram-budget":
                vram_budget, i = _consume_opt_value(cmd, i, eq_val)
                continue
            if key == "gpu-limit":
                gpu_limit, i = _consume_opt_value(cmd, i, eq_val)
                continue
            if key == "window-frames":
                val, i = _consume_opt_value(cmd, i, eq_val)
                window_frames = int(val)
                continue
            if key == "window-overlap":
                val, i = _consume_opt_value(cmd, i, eq_val)
                window_overlap = int(val)
                continue
            if key == "window-rope":
                window_rope, i = _consume_opt_value(cmd, i, eq_val)
                continue
            if key == "window-blend":
                window_blend, i = _consume_opt_value(cmd, i, eq_val)
                continue
            if key in _TOGGLE_NO_VALUE_OPTIONS:
                if eq_val is not None:
                    options.append(f"{key}={eq_val}")
                    i += 1
                elif i + 1 < len(cmd) and not cmd[i + 1].startswith("-"):
                    options.append(f"{key}={cmd[i + 1]}")
                    i += 2
                else:
                    options.append(f"{key}={_TOGGLE_NO_VALUE_OPTIONS[key]}")
                    i += 1
                continue
            if key in _DIRECT_VALUE_OPTIONS:
                val, i = _consume_opt_value(cmd, i, eq_val)
                norm_k = "diff-diffusion" if key == "diff_diffusion" else key
                options.append(f"{norm_k}={val}")
                continue

            return ServeTranslation(supported=False, reason=f"unrecognized flag '--{key}' uses CLI fallback")

        if prompt_raw is None:
            return ServeTranslation(supported=False, reason="missing --prompt argument")
        if not out_path:
            return ServeTranslation(supported=False, reason="missing output path (-o)")

        prompt_text = _read_prompt_arg(prompt_raw)
        if not prompt_text.strip():
            return ServeTranslation(supported=False, reason="resolved prompt is empty")
        neg_text = _read_prompt_arg(prompt_neg_raw) if prompt_neg_raw is not None else ""
    except WarmServerFallback as exc:
        return ServeTranslation(supported=False, reason=str(exc))
    except ValueError as exc:
        return ServeTranslation(supported=False, reason=f"invalid numeric flag: {exc}")

    # Prevent startup preset LoRA (e.g. default.txt Pika LoRA) from leaking into non-LoRA requests.
    if not saw_lora:
        options.append("lora=none")

    is_image = (frames == 1) or (
        frames == 0 and Path(out_path).suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp")
    )

    payload: dict[str, Any] = {
        "prompt": prompt_text,
    }
    if neg_text:
        payload["prompt_neg"] = neg_text
    if size_val:
        payload["size"] = size_val
    if width > 0 and height > 0:
        payload["width"] = width
        payload["height"] = height
    if seed is not None:
        payload["seed"] = seed
    if cfg is not None:
        payload["cfg"] = cfg
    if sampler:
        payload["sampler"] = sampler
    if steps is not None and steps > 0:
        payload["steps"] = steps
    if refs:
        payload["refs"] = refs
    if quants:
        payload["quant"] = quants
    if audio_mode:
        payload["audio"] = audio_mode
    if dwd_adapter:
        payload["dwd_adapter"] = dwd_adapter
    if image_vae:
        payload["image_vae"] = image_vae
    if ref_mask:
        payload["ref_mask"] = ref_mask
    if ref_cache:
        payload["ref_cache"] = ref_cache
    if first_frame:
        payload["first_frame"] = first_frame
    if last_frame:
        payload["last_frame"] = last_frame
    if remake:
        payload["remake"] = remake
    if pins:
        payload["pins"] = pins
    if keyframe_until is not None:
        payload["keyframe_until"] = keyframe_until
    if vram_budget:
        payload["vram_budget"] = vram_budget
    if gpu_limit:
        payload["gpu_limit"] = gpu_limit

    if is_image:
        payload["out"] = out_path
        payload["frames"] = 1
        if checkpoint:
            # /render uses parse_render_json which resolves checkpoint inside options[].
            options.append(f"checkpoint={checkpoint}")
        if options:
            payload["options"] = options
        return ServeTranslation(
            supported=True,
            kind="image",
            endpoint="/render",
            payload=payload,
            out_path=out_path,
            checkpoint=checkpoint,
            required_device=req_device,
        )

    # Video / Swap uses async /v1/videos for live progress reporting and cancellation cleanup.
    if frames >= 2:
        payload["frames"] = frames
    if crf is not None:
        payload["crf"] = crf
    if pix_fmt:
        payload["pix_fmt"] = pix_fmt
    if window_frames is not None and window_frames > 0:
        payload["window_frames"] = window_frames
    if window_overlap is not None and window_overlap > 0:
        payload["window_overlap"] = window_overlap
    if window_rope:
        payload["window_rope"] = window_rope
    if window_blend:
        payload["window_blend"] = window_blend
    if checkpoint:
        payload["model"] = checkpoint
    if options:
        payload["options"] = options

    return ServeTranslation(
        supported=True,
        kind="video",
        endpoint="/v1/videos",
        payload=payload,
        out_path=out_path,
        checkpoint=checkpoint,
        required_device=req_device,
    )


def _port_open(host: str, port: int, timeout: float = 0.25) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


class WarmServerManager:
    """Lifecycle manager and HTTP client for a local persistent `tela serve` instance."""

    def __init__(
        self,
        *,
        tela_exe: Path,
        root_dir: Path,
        presets_dir: Path,
        env_builder: Callable[[dict[str, Any]], dict[str, str]],
        log_cb: Callable[[str], None] | None = None,
    ) -> None:
        self.tela_exe = Path(tela_exe)
        self.root_dir = Path(root_dir)
        self.presets_dir = Path(presets_dir)
        self.env_builder = env_builder
        self.log_cb = log_cb

        self._lock = threading.RLock()
        self._proc: subprocess.Popen[str] | None = None
        self._host = "127.0.0.1"
        self._port = DEFAULT_WARM_PORT
        self._preset = "default"
        self._models_dir = ""
        self._device = 0
        self._state = "stopped"  # stopped | starting | ready | external | error
        self._last_error = ""
        self._startup_model = ""
        self._started_at = 0.0
        self._last_cmd = ""
        self._logs: deque[str] = deque(maxlen=_LOG_TAIL_LIMIT)

    def _append_log(self, line: str) -> None:
        clean = line.rstrip("\r\n")
        if not clean:
            return
        with self._lock:
            self._logs.append(clean)
            if "listening on" in clean and "model=" in clean:
                for tok in clean.split():
                    if tok.startswith("model="):
                        self._startup_model = tok.split("=", 1)[1]
                        break
        if self.log_cb:
            try:
                self.log_cb(f"[WarmServer] {clean}")
            except Exception:
                pass

    def _base_url(self, port: int | None = None) -> str:
        p = int(port or self._port or DEFAULT_WARM_PORT)
        return f"http://{self._host}:{p}"

    def _probe_health(self, port: int, timeout: float = 0.7) -> dict[str, Any] | None:
        try:
            resp = requests.get(f"http://{self._host}:{port}/health", timeout=timeout)
            if resp.status_code != 200:
                return None
            data = resp.json()
            if isinstance(data, dict) and ("ok" in data or "status" in data or "abi_version" in data):
                return data
        except Exception:
            return None
        return None

    def _probe_default_model(self, port: int, timeout: float = 0.7) -> str:
        try:
            resp = requests.get(f"http://{self._host}:{port}/v1/models", timeout=timeout)
            if resp.status_code == 200:
                data = resp.json()
                items = data.get("data") if isinstance(data, dict) else None
                if isinstance(items, list) and items:
                    first = items[0]
                    if isinstance(first, dict) and first.get("id"):
                        return str(first["id"])
        except Exception:
            pass
        return ""

    def _resolve_preset_arg(self, preset: str) -> str:
        raw = (preset or "").strip()
        if not raw or raw.lower() in ("none", "off", "auto"):
            return ""
        p = Path(raw)
        if p.is_file():
            return str(p)
        fname = raw if raw.lower().endswith(".txt") else f"{raw}.txt"
        cand = self.presets_dir / fname
        if cand.is_file():
            return str(cand)
        return raw

    def _reader_thread(self, proc: subprocess.Popen[str]) -> None:
        assert proc.stdout is not None
        try:
            for line in proc.stdout:
                self._append_log(line)
        except Exception:
            pass
        rc = proc.poll()
        with self._lock:
            if self._proc is proc:
                if rc is not None and rc != 0 and self._state in ("starting", "ready"):
                    self._state = "error"
                    tail = self._logs[-1] if self._logs else f"exit code {rc}"
                    self._last_error = f"tela serve exited unexpectedly ({rc}): {tail}"
                elif rc == 0 and self._state != "stopped":
                    self._state = "stopped"
                self._proc = None

    def status(self, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._lock:
            port = int((cfg or {}).get("warm_server_port") or self._port or DEFAULT_WARM_PORT)
            enabled = bool((cfg or {}).get("warm_server_enabled", True))
            auto_start = bool((cfg or {}).get("warm_server_auto_start", True))
            preset = str((cfg or {}).get("warm_server_preset") or self._preset or "default")
            proc = self._proc
            managed_alive = proc is not None and proc.poll() is None
            if proc is not None and not managed_alive:
                rc = proc.returncode
                self._proc = None
                if rc not in (0, None) and not self._last_error:
                    tail = self._logs[-1] if self._logs else f"exit code {rc}"
                    self._last_error = f"tela serve exited ({rc}): {tail}"
                    self._state = "error"
                elif self._state in ("starting", "ready"):
                    self._state = "stopped"

        health = self._probe_health(port, timeout=0.6)
        ready = bool(health and health.get("ready") and health.get("ok"))
        external = bool(ready and not managed_alive)

        with self._lock:
            if ready:
                self._state = "ready" if managed_alive else "external"
                self._last_error = ""
                self._port = port
            elif managed_alive:
                self._state = "starting"
            elif self._state not in ("error",):
                self._state = "stopped"

            active_model = self._startup_model
            state_val = self._state
            last_error = self._last_error
            started_at = self._started_at
            logs = list(self._logs)[-120:]
            device = self._device
            models_dir = self._models_dir or str((cfg or {}).get("models_dir") or "")

        if ready and not active_model:
            active_model = self._probe_default_model(port, timeout=0.5)
            if active_model:
                with self._lock:
                    self._startup_model = active_model

        uptime_s = round(max(0.0, time.monotonic() - started_at), 1) if (managed_alive and started_at > 0) else 0.0
        return {
            "enabled": enabled,
            "auto_start": auto_start,
            "state": state_val,
            "running": bool(managed_alive or ready),
            "ready": ready,
            "managed": bool(managed_alive),
            "external": external,
            "host": self._host,
            "port": port,
            "url": f"http://{self._host}:{port}",
            "preset": preset,
            "models_dir": models_dir,
            "device": device,
            "model": active_model,
            "version": (health or {}).get("version", ""),
            "abi_version": (health or {}).get("abi_version", 0),
            "gpu": (health or {}).get("gpu", ""),
            "vram_free_mb": (health or {}).get("vram_free_mb", 0),
            "vram_total_mb": (health or {}).get("vram_total_mb", 0),
            "preload_codecs": bool((health or {}).get("preload_codecs", False)),
            "renders": (health or {}).get("renders", 0),
            "jobs_queued": (health or {}).get("jobs_queued", 0),
            "jobs_in_progress": (health or {}).get("jobs_in_progress", 0),
            "uptime_s": uptime_s,
            "last_error": last_error,
            "logs": logs,
        }

    def start(
        self,
        cfg: dict[str, Any],
        *,
        device: int = 0,
        wait: bool = False,
        timeout: float = 480.0,
        is_canceled: Callable[[], bool] | None = None,
    ) -> dict[str, Any]:
        if not self.tela_exe.is_file():
            raise WarmServerError(f"tela binary not found: {self.tela_exe}")
        models_dir = str(cfg.get("models_dir") or "").strip()
        if not models_dir or not Path(models_dir).is_dir():
            raise WarmServerError("models directory is not configured or does not exist")

        port = int(cfg.get("warm_server_port") or DEFAULT_WARM_PORT)
        if not (1024 <= port <= 65535):
            raise WarmServerError(f"invalid Warm Server port: {port}")
        preset = str(cfg.get("warm_server_preset") or "default").strip()

        # If an identical managed instance is already running/starting, wait or return status.
        with self._lock:
            same_managed = (
                self._proc is not None
                and self._proc.poll() is None
                and self._port == port
                and self._device == int(device)
                and self._models_dir == models_dir
            )
        if same_managed:
            return self.wait_ready(timeout=timeout, is_canceled=is_canceled, cfg=cfg) if wait else self.status(cfg)

        # Restart managed process if configuration changed cleanly.
        self.stop(timeout=8.0)

        # Check whether another process is already bound to the target port.
        ext_health = self._probe_health(port, timeout=0.7)
        if ext_health and ext_health.get("ready"):
            self._append_log(f"Attached to existing live tela serve on http://{self._host}:{port}")
            return self.status(cfg)
        if _port_open(self._host, port, timeout=0.3):
            raise WarmServerError(
                f"Port {port} on 127.0.0.1 is already in use by another process that did not answer /health"
            )

        cmd = [
            str(self.tela_exe),
            "serve",
            "--listen",
            f"{self._host}:{port}",
            "--device",
            str(max(0, int(device))),
        ]
        if not bool(cfg.get("comfyui_fallback", True)):
            cmd += ["--models", models_dir]
        preset_arg = self._resolve_preset_arg(preset)
        if preset_arg:
            cmd += ["--preset", preset_arg]

        merged_env = dict(os.environ)
        # Per-request --gpu-limit is handled by serve. Do not cache a mutable
        # manual setting in a long-lived process. Keep any inherited ceiling.
        for k, v in (self.env_builder(dict(cfg, gpu_device=device, gpu_limit=0)) or {}).items():
            if v == "":
                merged_env.pop(k, None)
            else:
                merged_env[k] = v
        merged_env["TELA_MODELS"] = models_dir
        paced = self.tela_exe.with_name("tela_thermal.exe")
        if merged_env.get("TELA_STUDIO_DUTY_FILE") and paced.is_file():
            cmd[0] = str(paced)
        merged_env.pop("TELA_PREVIEW_PROTO", None)
        merged_env["PYTHONUNBUFFERED"] = "1"
        merged_env["NO_COLOR"] = "1"
        cache_root = merged_env.get("TELA_CACHE", "").strip()
        if cache_root:
            serve_tmp = Path(cache_root) / "tmp"
            serve_tmp.mkdir(parents=True, exist_ok=True)
            merged_env["TEMP"] = str(serve_tmp)
            merged_env["TMP"] = str(serve_tmp)
            merged_env["TMPDIR"] = str(serve_tmp)

        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        with self._lock:
            self._logs.clear()
            self._port = port
            self._preset = preset
            self._models_dir = models_dir
            self._device = max(0, int(device))
            self._startup_model = ""
            self._last_error = ""
            self._state = "starting"
            self._started_at = time.monotonic()
            self._last_cmd = " ".join(shlex.quote(c) if " " in c else c for c in cmd)
            self._logs.append(f"[CMD] {self._last_cmd}")

            proc = subprocess.Popen(
                cmd,
                cwd=str(self.tela_exe.parent),
                env=merged_env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=creationflags,
            )
            self._proc = proc

        threading.Thread(target=self._reader_thread, args=(proc,), daemon=True).start()
        if wait:
            return self.wait_ready(timeout=timeout, is_canceled=is_canceled, cfg=cfg)
        return self.status(cfg)

    def wait_ready(
        self,
        *,
        timeout: float = 480.0,
        is_canceled: Callable[[], bool] | None = None,
        cfg: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        deadline = time.monotonic() + max(5.0, float(timeout))
        port = int((cfg or {}).get("warm_server_port") or self._port or DEFAULT_WARM_PORT)
        while time.monotonic() < deadline:
            if is_canceled and is_canceled():
                raise WarmServerError("Canceled while waiting for Warm Server startup")
            st = self.status(cfg)
            if st["ready"]:
                return st
            if st["state"] == "error":
                raise WarmServerError(st["last_error"] or "Warm Server failed during startup")
            with self._lock:
                proc = self._proc
            if proc is None and not st["external"]:
                ext = self._probe_health(port, timeout=0.5)
                if not ext:
                    raise WarmServerError(st["last_error"] or "Warm Server stopped before becoming ready")
            time.sleep(0.5)
        raise WarmServerError(f"Timed out waiting {int(timeout)}s for Warm Server on 127.0.0.1:{port}")

    def stop(self, timeout: float = 8.0) -> dict[str, Any]:
        with self._lock:
            proc = self._proc
            self._proc = None
            self._state = "stopped"
            self._startup_model = ""
            self._started_at = 0.0
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=max(1.0, float(timeout)))
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                    proc.wait(timeout=3.0)
                except Exception:
                    pass
            except Exception:
                pass
            self._append_log("Warm Server process stopped.")
        return self.status()

    def free_vram(self, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
        port = int((cfg or {}).get("warm_server_port") or self._port or DEFAULT_WARM_PORT)
        url = f"http://{self._host}:{port}/free"
        try:
            resp = requests.post(url, timeout=30.0)
            data = resp.json() if resp.content else {}
            if resp.status_code != 200 or not data.get("ok"):
                err = (data.get("error") or {}).get("message") or data.get("error") or f"HTTP {resp.status_code}"
                raise WarmServerError(f"/free failed: {err}")
            self._append_log(
                f"Freed VRAM cache: {data.get('vram_free_mb', 0)} / {data.get('vram_total_mb', 0)} MB free"
            )
            return data
        except WarmServerError:
            raise
        except Exception as exc:
            raise WarmServerError(f"Failed to call {url}: {exc}") from exc

    def _run_cancellable_request(
        self,
        method: str,
        url: str,
        *,
        json_payload: dict[str, Any] | None = None,
        timeout: float = 900.0,
        is_canceled: Callable[[], bool] | None = None,
        heartbeat_cb: Callable[[float], None] | None = None,
    ) -> requests.Response:
        result_box: dict[str, Any] = {}
        done_ev = threading.Event()

        def _worker() -> None:
            try:
                result_box["resp"] = requests.request(method, url, json=json_payload, timeout=timeout)
            except Exception as exc:
                result_box["exc"] = exc
            finally:
                done_ev.set()

        t0 = time.monotonic()
        threading.Thread(target=_worker, daemon=True).start()
        last_hb = t0
        while not done_ev.wait(timeout=0.4):
            if is_canceled and is_canceled():
                raise WarmServerError("Render canceled by user")
            now = time.monotonic()
            if heartbeat_cb and (now - last_hb) >= 4.0:
                last_hb = now
                heartbeat_cb(now - t0)

        if "exc" in result_box:
            raise result_box["exc"]
        return result_box["resp"]

    @staticmethod
    def _extract_error_message(resp: requests.Response) -> str:
        try:
            body = resp.json()
        except Exception:
            return (resp.text or f"HTTP {resp.status_code}").strip()
        if isinstance(body, dict):
            err = body.get("error")
            if isinstance(err, dict):
                return str(err.get("message") or json.dumps(err))
            if err:
                return str(err)
            if body.get("message"):
                return str(body["message"])
        return f"HTTP {resp.status_code}"

    def execute_render(
        self,
        translation: ServeTranslation,
        cfg: dict[str, Any],
        *,
        on_log: Callable[[str], None] | None = None,
        on_progress_text: Callable[[str], None] | None = None,
        is_canceled: Callable[[], bool] | None = None,
    ) -> dict[str, Any]:
        """Execute a translated render request against the running or auto-started Warm Server."""
        if not translation.supported:
            raise WarmServerFallback(translation.reason or "unsupported request")

        port = int(cfg.get("warm_server_port") or self._port or DEFAULT_WARM_PORT)
        st = self.status(cfg)
        if not st["ready"]:
            if not st["running"] and not cfg.get("warm_server_auto_start", True):
                raise WarmServerFallback("Warm Server is stopped and auto-start is disabled")
            if not st["running"]:
                if on_log:
                    on_log(f"🔥 Warm Server not ready yet; starting persistent engine on 127.0.0.1:{port} ...")
                self.start(cfg, device=translation.required_device, wait=False)
            elif on_log:
                on_log(f"⏳ Waiting for Warm Server on 127.0.0.1:{port} to finish loading weights ...")
            try:
                st = self.wait_ready(timeout=480.0, is_canceled=is_canceled, cfg=cfg)
            except WarmServerError as exc:
                if is_canceled and is_canceled():
                    raise
                raise WarmServerFallback(str(exc)) from exc

        base_url = st["url"]
        out_path = Path(translation.out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        if on_log:
            ckpt_label = translation.checkpoint or st.get("model") or "preset default"
            on_log(f"⚡ Warm Server ({base_url}{translation.endpoint}) · model={ckpt_label}")

        if translation.endpoint == "/render":
            return self._execute_sync_render(
                base_url,
                translation,
                out_path,
                on_log=on_log,
                on_progress_text=on_progress_text,
                is_canceled=is_canceled,
            )

        return self._execute_async_video(
            base_url,
            translation,
            out_path,
            on_log=on_log,
            on_progress_text=on_progress_text,
            is_canceled=is_canceled,
        )

    def _execute_sync_render(
        self,
        base_url: str,
        translation: ServeTranslation,
        out_path: Path,
        *,
        on_log: Callable[[str], None] | None = None,
        on_progress_text: Callable[[str], None] | None = None,
        is_canceled: Callable[[], bool] | None = None,
    ) -> dict[str, Any]:
        def _hb(elapsed_s: float) -> None:
            if on_progress_text:
                on_progress_text(f"Warm Server · {elapsed_s:.0f}s")

        try:
            resp = self._run_cancellable_request(
                "POST",
                f"{base_url}/render",
                json_payload=translation.payload,
                timeout=900.0,
                is_canceled=is_canceled,
                heartbeat_cb=_hb,
            )
        except requests.RequestException as exc:
            raise WarmServerFallback(f"Warm Server connection error: {exc}") from exc

        if resp.status_code == 400:
            msg = self._extract_error_message(resp)
            if any(hint in msg.lower() for hint in ("unrecognized", "unknown", "cannot set", "no route")):
                raise WarmServerFallback(f"Warm Server rejected option: {msg}")
            raise WarmServerError(f"Warm Server /render rejected request: {msg}")
        if resp.status_code != 200:
            raise WarmServerError(f"Warm Server /render failed: {self._extract_error_message(resp)}")

        data = resp.json()
        if not out_path.is_file():
            raise WarmServerError(f"Warm Server returned ok but output file is missing: {out_path}")

        wall_s = float(data.get("wall_ms") or 0.0) / 1000.0
        dit_s = float(data.get("dit_ms") or 0.0) / 1000.0
        if on_log:
            on_log(
                f"⚡ Warm Server complete: {data.get('width', '?')}x{data.get('height', '?')} "
                f"wall={wall_s:.2f}s dit={dit_s:.2f}s cache_hit={bool(data.get('cache_hit'))}"
            )
        return data

    def _execute_async_video(
        self,
        base_url: str,
        translation: ServeTranslation,
        out_path: Path,
        *,
        on_log: Callable[[str], None] | None = None,
        on_progress_text: Callable[[str], None] | None = None,
        is_canceled: Callable[[], bool] | None = None,
    ) -> dict[str, Any]:
        try:
            submit = requests.post(f"{base_url}/v1/videos", json=translation.payload, timeout=30.0)
        except requests.RequestException as exc:
            raise WarmServerFallback(f"Warm Server connection error: {exc}") from exc

        if submit.status_code == 400:
            msg = self._extract_error_message(submit)
            if any(hint in msg.lower() for hint in ("unrecognized", "unknown", "cannot set", "no route")):
                raise WarmServerFallback(f"Warm Server rejected option: {msg}")
            raise WarmServerError(f"Warm Server /v1/videos rejected request: {msg}")
        if submit.status_code not in (200, 202):
            raise WarmServerError(f"Warm Server /v1/videos failed: {self._extract_error_message(submit)}")

        job = submit.json()
        job_id = str(job.get("id") or "").strip()
        if not job_id:
            raise WarmServerError("Warm Server /v1/videos response missing job id")

        last_status = ""
        last_pct = -1
        try:
            while job.get("status") in ("queued", "in_progress"):
                if is_canceled and is_canceled():
                    raise WarmServerError("Render canceled by user")
                cur_status = str(job.get("status") or "")
                cur_pct = int(job.get("progress") or 0)
                cur_elapsed = float(job.get("elapsed_s") or 0.0)
                if on_progress_text:
                    label = "Queued" if cur_status == "queued" else f"Rendering {cur_pct}%"
                    on_progress_text(f"Warm Server · {label} · {cur_elapsed:.0f}s")
                if on_log and (cur_status != last_status or cur_pct - last_pct >= 10 or (cur_pct == 99 and last_pct != 99)):
                    on_log(f"[Warm Server] {job_id}: {cur_status} {cur_pct}% ({cur_elapsed:.1f}s)")
                    last_status = cur_status
                    last_pct = cur_pct
                time.sleep(0.5)
                poll = requests.get(f"{base_url}/v1/videos/{job_id}", timeout=15.0)
                if poll.status_code != 200:
                    raise WarmServerError(f"Warm Server poll failed: {self._extract_error_message(poll)}")
                job = poll.json()

            if job.get("status") != "completed":
                raise WarmServerError(f"Warm Server video job {job_id} failed: {self._extract_error_message_from_job(job)}")

            tmp_part = out_path.with_name(f".{out_path.name}.{job_id}.part")
            with requests.get(f"{base_url}/v1/videos/{job_id}/content", stream=True, timeout=180.0) as dl:
                if dl.status_code != 200:
                    raise WarmServerError(f"Warm Server content download failed: HTTP {dl.status_code}")
                with tmp_part.open("wb") as fp:
                    for chunk in dl.iter_content(chunk_size=1024 * 1024):
                        if is_canceled and is_canceled():
                            raise WarmServerError("Render canceled by user")
                        if chunk:
                            fp.write(chunk)
            tmp_part.replace(out_path)

            tela_stats = job.get("tela") if isinstance(job.get("tela"), dict) else {}
            wall_s = float(tela_stats.get("wall_ms") or 0.0) / 1000.0
            dit_s = float(tela_stats.get("dit_ms") or 0.0) / 1000.0
            if on_log:
                on_log(
                    f"⚡ Warm Server video complete: {job.get('size', '?')} {job.get('frames', '?')}f "
                    f"wall={wall_s:.2f}s dit={dit_s:.2f}s cache_hit={bool(tela_stats.get('cache_hit'))}"
                )
            return job
        finally:
            try:
                requests.delete(f"{base_url}/v1/videos/{job_id}", timeout=5.0)
            except Exception:
                pass

    @staticmethod
    def _extract_error_message_from_job(job: dict[str, Any]) -> str:
        err = job.get("error")
        if isinstance(err, dict):
            return str(err.get("message") or err)
        return str(err or "unknown error")
