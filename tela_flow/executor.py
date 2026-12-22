"""DAG branch executor with shared GPU lock, thermal controller, provenance, and MP4 metadata embedding."""

from __future__ import annotations

from contextlib import contextmanager
import ctypes
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import threading
import time
from typing import Any, Callable

from .compiler import compile_graph
from .contracts import PORT_VIDEO, normalize_seed_str
from .mp4 import build_mp4_payload, embed_workflow_metadata
from .provenance import RunRecorder
from .registry import FlowRegistry
from .sessions import get_cache_root, now_iso, sanitize_slug
from .storage import FlowStore


ROOT = Path(__file__).resolve().parents[1]
_LOCAL_GPU_LOCK = threading.Lock()


@contextmanager
def _windows_gpu_mutex(name: str = "Local\\TelaFlowGPU0"):
    """Coordinate GPU ownership across standalone CLI processes and Studio on Windows."""
    if os.name != "nt":
        yield
        return
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = kernel32.CreateMutexW(None, False, name)
    if not handle:
        yield
        return
    try:
        # Wait forever (0xFFFFFFFF) — handles abandoned mutex (0x80) safely too.
        res = kernel32.WaitForSingleObject(handle, 0xFFFFFFFF)
        if res not in (0, 0x80):
            raise RuntimeError(f"Failed to acquire GPU mutex {name}: status={res}")
        yield
    finally:
        try:
            kernel32.ReleaseMutex(handle)
        finally:
            kernel32.CloseHandle(handle)


def _artifact_rel(path_str: str, session_dir: Path) -> str:
    try:
        return Path(path_str).resolve().relative_to(session_dir.resolve()).as_posix()
    except (ValueError, OSError):
        return ""


def _resolve_random_seeds_in_graph(graph: dict[str, Any]) -> dict[str, Any]:
    """Resolve `-1` random seeds (and `0` on `tela.video`, where CLI treats 0 as random)."""
    copy_g = json.loads(json.dumps(graph, ensure_ascii=False))
    for node in (copy_g.get("nodes") or {}).values():
        if not isinstance(node, dict):
            continue
        params = node.get("params")
        if not isinstance(params, dict):
            continue
        seed_raw = str(params.get("seed", "")).strip()
        try:
            seed_norm = normalize_seed_str(seed_raw, seed_raw or "24107")
        except ValueError:
            seed_norm = seed_raw
        if node.get("type") in ("tela.video", "tela.image"):
            if seed_norm in ("-1", "0"):
                params["seed"] = str(secrets.randbelow(2_147_483_646) + 1)
        elif seed_norm == "-1":
            params["seed"] = str(secrets.randbelow(2_147_483_647))
    return copy_g


class ExecutionContext:
    """Runtime services passed to each node's `execute(params, inputs, ctx)` function."""

    def __init__(
        self,
        *,
        executor: "FlowExecutor",
        session_dir: Path,
        session_id: str,
        node_id: str,
        plan_node: dict[str, Any],
        recorder: RunRecorder,
        thermal_env: dict[str, str],
        cancel_event: threading.Event,
        gpu_device: int = 0,
        use_thermal: bool = False,
        restrict_media_roots: bool = False,
    ) -> None:
        self.executor = executor
        self.session_dir = Path(session_dir)
        self.session_id = session_id
        self.node_id = node_id
        self.plan_node = plan_node
        self.recorder = recorder
        self.thermal_env = dict(thermal_env)
        self.cancel_event = cancel_event
        self.gpu_device = int(gpu_device)
        self.use_thermal = bool(use_thermal)
        self.restrict_media_roots = bool(restrict_media_roots)
        self.artifacts_dir = self.session_dir / "artifacts"
        self.outputs_dir = self.session_dir / "outputs"
        self.temp_dir = get_cache_root() / "temp"
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        self.outputs_dir.mkdir(parents=True, exist_ok=True)
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self._active_procs: list[subprocess.Popen[Any]] = []
        self._proc_lock = threading.Lock()

    def is_canceled(self) -> bool:
        return self.cancel_event.is_set()

    def log(self, message: str) -> None:
        self.recorder.emit(node_id=self.node_id, event="log", data={"message": message})

    def progress(self, step: int, steps: int, message: str = "") -> None:
        self.recorder.emit(
            node_id=self.node_id,
            event="progress",
            data={"step": int(step), "steps": int(steps), "message": message},
        )

    def make_env(self, *, extra: dict[str, str] | None = None) -> dict[str, str]:
        env = dict(os.environ)
        for key in ("TELA_H3_DISTANCE", "TELA_IC_DISTANCE", "TELA_TEST_DYNAMIC_CFG", "TELA_TEST_BASE_CFG"):
            env.pop(key, None)
        cache_base = get_cache_root()
        env.update(
            TEMP=str(self.temp_dir),
            TMP=str(self.temp_dir),
            TMPDIR=str(self.temp_dir),
            CUDA_CACHE_PATH=str(cache_base / "cuda"),
            TORCH_HOME=str(cache_base / "torch"),
            TRITON_CACHE_DIR=str(cache_base / "triton"),
            PYTHONIOENCODING="utf-8",
            TELA_FLOW_RECORD="1",
            TELA_OUTPUT_DIR=str(self.outputs_dir),
        )
        if not str(env.get("TELA_VRAM_BUDGET") or "").strip():
            env["TELA_VRAM_BUDGET"] = "18gb"
        if not str(env.get("TELA_GPU_LIMIT") or "").strip():
            env["TELA_GPU_LIMIT"] = "80"
        env.update(self.recorder.child_env(self.node_id))
        env.update(self.thermal_env)
        if extra:
            env.update(extra)
        return env

    def run_subprocess(
        self,
        cmd: list[str],
        *,
        env: dict[str, str] | None = None,
        cwd: Path | None = None,
        on_line: Callable[[str], None] | None = None,
    ) -> tuple[int, list[str]]:
        if self.is_canceled():
            raise RuntimeError("Выполнение отменено пользователем")
        lines: list[str] = []
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        proc = subprocess.Popen(
            [str(x) for x in cmd],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            cwd=str(cwd or ROOT),
            env=env or self.make_env(),
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
        )
        with self._proc_lock:
            self._active_procs.append(proc)
        try:
            assert proc.stdout is not None
            for raw_line in proc.stdout:
                line = raw_line.rstrip("\r\n")
                if line:
                    lines.append(line)
                    if len(lines) > 1200:
                        lines = lines[-800:]
                    self.log(line)
                    if on_line is not None:
                        on_line(line)
                if self.is_canceled():
                    self.terminate_active_procs()
                    break
            rc = proc.wait()
            return rc, lines
        finally:
            with self._proc_lock:
                if proc in self._active_procs:
                    self._active_procs.remove(proc)

    def terminate_active_procs(self) -> None:
        with self._proc_lock:
            procs = list(self._active_procs)
        for proc in procs:
            if proc.poll() is not None:
                continue
            try:
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill.exe", "/pid", str(proc.pid), "/t", "/f"],
                        capture_output=True,
                        timeout=8,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                if proc.poll() is None:
                    proc.terminate()
            except Exception:
                pass


class FlowExecutor:
    """Executes compiled Tela Flow DAG slices sequentially on GPU while preserving thermal & provenance invariants."""

    def __init__(
        self,
        *,
        registry: FlowRegistry,
        store: FlowStore,
        studio_services: Any = None,
    ) -> None:
        self.registry = registry
        self.store = store
        self.studio = studio_services
        self._active_lock = threading.RLock()
        self._cancel_events: dict[str, threading.Event] = {}
        self._active_contexts: dict[str, list[ExecutionContext]] = {}
        self._early_canceled: set[str] = set()

    def request_early_cancel(self, run_id: str) -> bool:
        with self._active_lock:
            ev = self._cancel_events.get(run_id)
            if ev is not None:
                ev.set()
                contexts = list(self._active_contexts.get(run_id) or ())
            else:
                self._early_canceled.add(run_id)
                contexts = []
        for ctx in contexts:
            ctx.terminate_active_procs()
        return True

    def cancel_run(self, run_id: str) -> bool:
        with self._active_lock:
            ev = self._cancel_events.get(run_id)
            if ev is None:
                return False
            ev.set()
            contexts = list(self._active_contexts.get(run_id) or ())
        for ctx in contexts:
            ctx.terminate_active_procs()
        return True

    def _resolve_gpu_device(self) -> int:
        if self.studio is not None and self.studio.load_config is not None:
            try:
                cfg = self.studio.load_config() or {}
                return max(0, int(cfg.get("gpu_device", 0) or 0))
            except (OSError, TypeError, ValueError):
                return 0
        cfg_path = ROOT / "studio_config.json"
        if cfg_path.is_file():
            try:
                cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
                return max(0, int(os.getenv("TELA_GPU_DEVICE") or cfg.get("gpu_device", 0) or 0))
            except (OSError, json.JSONDecodeError, TypeError, ValueError):
                pass
        try:
            return max(0, int(os.getenv("TELA_GPU_DEVICE") or 0))
        except ValueError:
            return 0

    def _is_thermal_enabled(self) -> bool:
        if self.studio is not None and self.studio.thermal is not None:
            return True
        if (os.getenv("TELA_STUDIO_DUTY_FILE") or "").strip():
            return True
        return os.getenv("TELA_FLOW_CLI_THERMAL", "0").strip().lower() in ("1", "true", "yes", "on")

    def _prepare_thermal_and_gpu(self, dev: int) -> tuple[dict[str, str], Callable[[], dict[str, Any]], Callable[[], None]]:
        if self.studio is not None and self.studio.thermal is not None:
            cfg = self.studio.load_config()
            if self.studio.warm_server is not None and self.studio.warm_server.status(cfg).get("running"):
                self.studio.warm_server.free_vram(cfg)
            env = dict(self.studio.thermal_env(cfg, dev, cfg.get("gpu_limit")))
            manual_limit = int(cfg.get("gpu_limit") or 100) or 100
            snap_fn = lambda: self.studio.thermal.snapshot(dev, manual_limit)
            return env, snap_fn, (lambda: None)

        inherited = (os.getenv("TELA_STUDIO_DUTY_FILE") or "").strip()
        if inherited:
            return {"TELA_STUDIO_DUTY_FILE": inherited}, (lambda: {"enabled": True, "inherited": True, "device": dev}), (lambda: None)

        if os.getenv("TELA_FLOW_CLI_THERMAL", "0").strip().lower() not in ("1", "true", "yes", "on"):
            return {}, (lambda: {}), (lambda: None)

        # Explicit standalone CLI thermal pacing fallback (tolerates absent studio_config.json)
        sys.path.insert(0, str(ROOT / "studio"))
        from thermal import ThermalController, temperatures  # noqa: E402

        cfg_path = ROOT / "studio_config.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig")) if cfg_path.is_file() else {}
        smi = shutil.which("nvidia-smi")
        ctrl = ThermalController(lambda: temperatures(smi))
        ctrl.start(bool(cfg.get("gpu_auto_thermal", True)))
        therm_dir = get_cache_root() / "thermal"
        env = ctrl.connect(dev, therm_dir) or {}
        return env, (lambda: ctrl.snapshot(dev, int(cfg.get("gpu_limit") or 100) or 100)), ctrl.close

    def _stamp_node_mp4s(
        self,
        *,
        spec: Any,
        node_id: str,
        outputs: dict[str, Any],
        graph: dict[str, Any],
        recorder: RunRecorder,
        session_dir: Path,
        session_id: str,
    ) -> None:
        embed_enabled = os.getenv("TELA_FLOW_EMBED_MP4", "1") != "0"
        sdir_resolved = session_dir.resolve()
        assets = []
        for nid, nstate in (recorder.run.get("nodes") or {}).items():
            for out_val in (nstate.get("outputs") or {}).values():
                if isinstance(out_val, list):
                    for item in out_val:
                        if isinstance(item, dict) and item.get("sha256"):
                            assets.append(item)
                elif isinstance(out_val, dict) and out_val.get("sha256"):
                    assets.append(out_val)
        payload = build_mp4_payload(
            graph,
            run=recorder.run,
            output_node=node_id,
            assets=assets,
            models=recorder.run["nodes"].get(node_id, {}).get("models") or [],
        ) if embed_enabled else None

        for port_spec in spec.outputs:
            if port_spec.type != PORT_VIDEO:
                continue
            val = outputs.get(port_spec.name)
            if not isinstance(val, dict):
                continue
            should_stamp = bool(val.pop("stamp_mp4", False))
            if not should_stamp or not embed_enabled or payload is None or not val.get("path"):
                continue
            p = Path(val["path"])
            try:
                p_res = p.resolve()
                inside_session = p_res.is_relative_to(sdir_resolved)
            except OSError:
                inside_session = False
            if not inside_session or not p.is_file() or p.suffix.lower() != ".mp4":
                continue
            try:
                embed_workflow_metadata(p, payload)
            except Exception:
                # Never leave an unstamped freshly created export/output file accessible in session dir on failure
                p.unlink(missing_ok=True)
                raise
            h = hashlib.sha256()
            with p.open("rb") as f:
                for chunk in iter(lambda: f.read(1048576), b""):
                    h.update(chunk)
            val["sha256"] = h.hexdigest()
            val["bytes"] = p.stat().st_size
            val["has_embedded_workflow"] = True
            val["mp4_stampable"] = True
            rel = _artifact_rel(str(p), session_dir)
            if rel:
                val["rel_path"] = rel
                val["url"] = f"/sessions/{session_id}/{rel}"

    def execute_graph(
        self,
        *,
        session_dir: Path,
        session_id: str,
        graph: dict[str, Any],
        targets: list[str] | None = None,
        force_nodes: set[str] | list[str] | None = None,
        source: str = "flow",
        parent_run_id: str = "",
        studio_task_id: str = "",
        precreated_recorder: RunRecorder | None = None,
        restrict_media_roots: bool = False,
    ) -> dict[str, Any]:
        sdir = Path(session_dir)
        recorder = precreated_recorder
        run_id = recorder.run_id if recorder is not None else ""
        cancel_event = threading.Event()
        if run_id:
            with self._active_lock:
                if run_id in self._early_canceled or (recorder is not None and recorder.run.get("status") == "canceled"):
                    cancel_event.set()
                self._cancel_events[run_id] = cancel_event
                self._active_contexts[run_id] = []
        gpu_dev = self._resolve_gpu_device()
        use_thermal = self._is_thermal_enabled()
        thermal_env: dict[str, str] = {}
        snap_fn: Callable[[], dict[str, Any]] = lambda: {}
        close_thermal: Callable[[], None] = lambda: None

        try:
            if cancel_event.is_set():
                if recorder is not None:
                    recorder.finish("canceled", error="Отменено пользователем")
                    return recorder.run
                raise RuntimeError("Выполнение отменено до старта")

            graph_exec = _resolve_random_seeds_in_graph(graph)
            runtime_ctx = self.studio.runtime_context() if (self.studio is not None and hasattr(self.studio, "runtime_context")) else {}
            runtime_ctx["gpu_device"] = gpu_dev
            runtime_ctx["use_thermal"] = use_thermal
            if restrict_media_roots:
                runtime_ctx["restrict_media_roots"] = True

            plan = compile_graph(
                graph_exec,
                self.registry,
                targets=targets,
                force_nodes=force_nodes,
                session_dir=sdir,
                store=self.store,
                runtime_ctx=runtime_ctx,
                scope="targets",
                fast_preview=False,
            )
            if cancel_event.is_set():
                if recorder is not None:
                    recorder.finish("canceled", error="Отменено пользователем")
                    return recorder.run
                raise RuntimeError("Выполнение отменено пользователем")
            if not plan["ok"]:
                raise ValueError("Ошибка компиляции графа:\n" + "\n".join(plan["errors"]))

            if recorder is None:
                recorder = RunRecorder(
                    session_dir=sdir,
                    session_id=session_id,
                    graph=graph_exec,
                    source=source,
                    targets=plan["targets"],
                    parent_run_id=parent_run_id,
                    studio_task_id=studio_task_id,
                    store=self.store,
                )
            else:
                recorder.set_resolved_graph(graph_exec)
                recorder.mark_running()

            run_id = recorder.run_id
            with self._active_lock:
                self._cancel_events[run_id] = cancel_event
                self._active_contexts.setdefault(run_id, [])

            needs_gpu = any(plan["nodes"][nid]["resource"] == "gpu" and plan["nodes"][nid]["action"] == "execute" for nid in plan["order"])
            with _LOCAL_GPU_LOCK, _windows_gpu_mutex(f"Local\\TelaFlowGPU{gpu_dev}"):
                if needs_gpu:
                    thermal_env, snap_fn, close_thermal = self._prepare_thermal_and_gpu(gpu_dev)
                node_outputs: dict[str, dict[str, Any]] = {}

                # Mark non-target nodes explicitly as skipped in run record
                active_set = set(plan["order"])
                for nid in (graph_exec.get("nodes") or {}):
                    if nid not in active_set:
                        recorder.mark_node(nid, status="skipped")

                for nid in plan["order"]:
                    if cancel_event.is_set():
                        recorder.mark_node(nid, status="canceled")
                        continue

                    pnode = plan["nodes"][nid]
                    spec = self.registry.get_node(pnode["type_id"], pnode["version"])
                    if spec is None or not spec.available:
                        raise RuntimeError(f"Узел '{pnode['type_id']}' недоступен")

                    if pnode["action"] == "cached" and pnode["cached_outputs"] is not None:
                        from .mp4 import build_mp4_payload, embed_workflow_metadata
                        from .pack_helpers import sha256_file, unique_target_path
                        from .sessions import copy_file_verified

                        outs = json.loads(json.dumps(pnode["cached_outputs"], ensure_ascii=False))
                        eff_map = pnode.get("effective") or {}
                        out_types = {p.name: p.type for p in spec.outputs}
                        mp4_node_types = {
                            "h3.draft", "h3.regenerate_ic", "h3.regenerate_classic", "tela.video",
                            "media.export", "media.compare", "upscale.relayvsr", "upscale.seedvr2", "h3.x2_detail",
                        }
                        recorder.run["nodes"][nid] = {
                            **recorder.run["nodes"].get(nid, {}),
                            "status": "cached",
                            "cache_key": pnode["cache_key"],
                            "reused_from": pnode["reused_from"],
                            "effective": pnode["effective"],
                            "models": pnode["models"],
                        }
                        embed_enabled = os.getenv("TELA_FLOW_EMBED_MP4", "1") != "0"
                        for ok_name, ov in outs.items():
                            if not isinstance(ov, dict):
                                continue
                            otype = out_types.get(ok_name, "")
                            if otype == "PROMPT" and ov.get("path"):
                                src_pr = Path(str(ov["path"]))
                                if not _artifact_rel(str(src_pr), sdir) and src_pr.is_file():
                                    dst_pr = unique_target_path(sdir / "artifacts", f"{nid}_prompt", src_pr.suffix or ".txt")
                                    copy_file_verified(src_pr, dst_pr)
                                    ov["path"] = str(dst_pr)
                                    rel = _artifact_rel(str(dst_pr), sdir)
                                    if rel:
                                        ov["rel_path"] = rel
                                        ov["url"] = f"/sessions/{session_id}/{rel}"
                                continue
                            if otype == "DRAFT_BUNDLE" and ov.get("bundle_path"):
                                bp = Path(str(ov["bundle_path"]))
                                if not _artifact_rel(str(bp), sdir):
                                    ov["shared_from_session"] = True
                                dmp4 = Path(str(ov.get("draft_mp4") or (bp / "draft.mp4")))
                                if dmp4.is_file():
                                    drel = _artifact_rel(str(dmp4), sdir)
                                    if not drel:
                                        dst_dm = unique_target_path(sdir / "artifacts", f"{nid}_draft_preview", ".mp4")
                                        copy_file_verified(dmp4, dst_dm)
                                        if embed_enabled:
                                            try:
                                                payload = build_mp4_payload(recorder.run["graph"], run=recorder.run, output_node=nid)
                                                embed_workflow_metadata(dst_dm, payload, target_mp4=dst_dm, bin_dir=ROOT / "bin")
                                            except Exception:
                                                dst_dm.unlink(missing_ok=True)
                                                raise
                                        ov["draft_mp4"] = str(dst_dm)
                                        drel = _artifact_rel(str(dst_dm), sdir)
                                    if drel:
                                        ov["draft_url"] = f"/sessions/{session_id}/{drel}"
                                continue
                            if spec.type_id == "media.compare" and ov.get("layout") == "ui_only":
                                for side in ("a", "b"):
                                    sv = ov.get(side)
                                    if isinstance(sv, dict) and sv.get("path"):
                                        sp = Path(str(sv["path"]))
                                        srel = _artifact_rel(str(sp), sdir)
                                        if not srel and sp.is_file():
                                            dst_s = unique_target_path(sdir / "artifacts", f"{nid}_{side}_{sp.stem}", sp.suffix or ".mp4")
                                            copy_file_verified(sp, dst_s)
                                            srel = _artifact_rel(str(dst_s), sdir)
                                            sv["path"] = str(dst_s)
                                            sv["name"] = dst_s.name
                                        if srel:
                                            sv["url"] = f"/sessions/{session_id}/{srel}"
                                continue
                            if not ov.get("path"):
                                continue
                            src_p = Path(str(ov["path"]))
                            rel = _artifact_rel(str(src_p), sdir)
                            if not rel and src_p.is_file() and otype in ("VIDEO", "IMAGE", "ANY"):
                                if pnode.get("is_output") or spec.type_id in mp4_node_types - {"h3.draft"}:
                                    sub_slug = sanitize_slug(str(eff_map.get("subfolder") or ""), default="") if spec.type_id == "media.export" else ""
                                    target_base = (sdir / "outputs" / sub_slug) if sub_slug else (sdir / "outputs")
                                else:
                                    target_base = sdir / "artifacts"
                                custom_stem = str(eff_map.get("out_name") or "").strip() if target_base.name == "outputs" or target_base.parent.name == "outputs" else ""
                                dst_p = unique_target_path(target_base, custom_stem or src_p.stem, src_p.suffix or ".mp4")
                                copy_file_verified(src_p, dst_p)
                                should_restamp = dst_p.suffix.lower() == ".mp4" and embed_enabled and (
                                    ov.get("has_embedded_workflow") or ov.get("mp4_stampable") or ov.get("stamp_mp4") or spec.type_id in mp4_node_types
                                )
                                if should_restamp:
                                    try:
                                        payload = build_mp4_payload(recorder.run["graph"], run=recorder.run, output_node=nid)
                                        embed_workflow_metadata(dst_p, payload, target_mp4=dst_p, bin_dir=ROOT / "bin")
                                        ov["has_embedded_workflow"] = True
                                        ov["mp4_stampable"] = True
                                    except Exception:
                                        dst_p.unlink(missing_ok=True)
                                        raise
                                rel = _artifact_rel(str(dst_p), sdir)
                                ov["path"] = str(dst_p)
                                ov["name"] = dst_p.name
                                ov["sha256"] = sha256_file(dst_p)
                                ov["bytes"] = dst_p.stat().st_size
                            if rel:
                                ov["rel_path"] = rel
                                ov["url"] = f"/sessions/{session_id}/{rel}"
                        node_outputs[nid] = outs
                        recorder.mark_node(
                            nid,
                            status="cached",
                            cache_key=pnode["cache_key"],
                            reused_from=pnode["reused_from"],
                            effective=pnode["effective"],
                            models=pnode["models"],
                            outputs=outs,
                        )
                        continue

                    in_spec_map = spec.input_map()
                    concrete_inputs: dict[str, Any] = {}
                    for port_name, links in pnode["inputs"].items():
                        vals = [node_outputs[src_id].get(src_port) for src_id, src_port in links]
                        concrete_inputs[port_name] = vals if in_spec_map[port_name].multiple else (vals[0] if vals else None)

                    recorder.mark_node(
                        nid,
                        status="running",
                        cache_key=pnode["cache_key"],
                        effective=pnode["effective"],
                        models=pnode["models"],
                    )

                    ctx = ExecutionContext(
                        executor=self,
                        session_dir=sdir,
                        session_id=session_id,
                        node_id=nid,
                        plan_node=pnode,
                        recorder=recorder,
                        thermal_env=thermal_env if spec.resource == "gpu" else {},
                        cancel_event=cancel_event,
                        gpu_device=gpu_dev,
                        use_thermal=use_thermal,
                        restrict_media_roots=restrict_media_roots,
                    )
                    with self._active_lock:
                        self._active_contexts[run_id].append(ctx)

                    t0 = time.perf_counter()
                    therm_start = snap_fn() if spec.resource == "gpu" else {}
                    try:
                        if spec.execute is None:
                            result = {"outputs": {}}
                        else:
                            result = spec.execute(pnode["params"], concrete_inputs, ctx) or {}
                    except Exception as exc:
                        elapsed_ms = int(round((time.perf_counter() - t0) * 1000))
                        status = "canceled" if cancel_event.is_set() else "failed"
                        recorder.mark_node(
                            nid,
                            status=status,
                            timings_ms={"total": elapsed_ms},
                            error=str(exc),
                        )
                        raise

                    elapsed_ms = int(round((time.perf_counter() - t0) * 1000))
                    therm_end = snap_fn() if spec.resource == "gpu" else {}
                    thermal_summary = {}
                    if therm_start or therm_end:
                        thermal_summary = {
                            "enabled": therm_end.get("enabled", therm_start.get("enabled")),
                            "available": therm_end.get("available", therm_start.get("available")),
                            "start_c": therm_start.get("temperature"),
                            "end_c": therm_end.get("temperature"),
                            "effective_limit": therm_end.get("effective_limit"),
                        }

                    outs = dict(result.get("outputs") or {})
                    for ov in outs.values():
                        if isinstance(ov, dict) and ov.get("path"):
                            rel = _artifact_rel(ov["path"], sdir)
                            if rel:
                                ov["rel_path"] = rel
                                ov["url"] = f"/sessions/{session_id}/{rel}"
                        elif isinstance(ov, dict) and ov.get("draft_mp4"):
                            rel = _artifact_rel(ov["draft_mp4"], sdir)
                            if rel:
                                ov["draft_url"] = f"/sessions/{session_id}/{rel}"

                    # Strip internal stamp flag cleanly for non-stamping snapshot before _stamp_node_mp4s
                    recorder.mark_node(
                        nid,
                        status="completed",
                        cache_key=pnode["cache_key"],
                        effective={**pnode["effective"], **(result.get("effective") or {})},
                        launch=result.get("launch") or {},
                        models=result.get("models") if result.get("models") is not None else pnode["models"],
                        timings_ms={**(result.get("timings_ms") or {}), "total": elapsed_ms},
                        thermal=thermal_summary,
                        telemetry=result.get("telemetry") or {},
                        outputs={k: ({kk: vv for kk, vv in v.items() if kk != "stamp_mp4"} if isinstance(v, dict) else v) for k, v in outs.items()},
                    )
                    self._stamp_node_mp4s(
                        spec=spec,
                        node_id=nid,
                        outputs=outs,
                        graph=graph_exec,
                        recorder=recorder,
                        session_dir=sdir,
                        session_id=session_id,
                    )
                    recorder.mark_node(nid, status="completed", outputs=outs)
                    node_outputs[nid] = outs

                    self.store.put_cache_entry(
                        cache_key=pnode["cache_key"],
                        node_type=spec.type_id,
                        node_version=spec.version,
                        run_id=run_id,
                        session_id=session_id,
                        outputs=outs,
                        effective=recorder.run["nodes"][nid]["effective"],
                        created_at=now_iso(),
                    )

                final_status = "canceled" if cancel_event.is_set() else "completed"
                return recorder.finish(final_status)
        except Exception as exc:
            if recorder is not None:
                final_status = "canceled" if cancel_event.is_set() else "failed"
                recorder.finish(final_status, error=str(exc))
            raise
        finally:
            try:
                close_thermal()
            except Exception:
                pass
            if run_id:
                with self._active_lock:
                    self._cancel_events.pop(run_id, None)
                    self._active_contexts.pop(run_id, None)
                    self._early_canceled.discard(run_id)
