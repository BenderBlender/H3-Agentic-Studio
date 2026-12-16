"""Structured execution provenance & append-only event recording for Studio, CLI, MCP, and agents."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import threading
import time
from typing import Any
from uuid import uuid4

from .contracts import RUN_SCHEMA, TERMINAL_RUN_STATES
from .sessions import create_session, now_iso


ENV_RECORD = "TELA_FLOW_RECORD"
ENV_SESSION_DIR = "TELA_FLOW_SESSION_DIR"
ENV_RUN_ID = "TELA_FLOW_RUN_ID"
ENV_RUN_DIR = "TELA_FLOW_RUN_DIR"
ENV_NODE_ID = "TELA_FLOW_NODE_ID"
ENV_PARENT_RUN_ID = "TELA_FLOW_PARENT_RUN_ID"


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


def graph_sha256(graph: dict[str, Any]) -> str:
    raw = json.dumps(graph, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def recording_enabled() -> bool:
    return (os.getenv(ENV_RECORD) or "1").strip().lower() not in ("0", "false", "no", "off")


class RunRecorder:
    """Persist structured run state (`run.json`) and ordered events (`events.jsonl`) for SSE replay."""

    def __init__(
        self,
        *,
        session_dir: Path,
        session_id: str,
        graph: dict[str, Any],
        source: str = "flow",
        targets: list[str] | None = None,
        parent_run_id: str = "",
        studio_task_id: str = "",
        run_id: str = "",
        initial_status: str = "running",
        store: Any = None,
    ) -> None:
        self.session_dir = Path(session_dir)
        self.session_id = session_id
        self.store = store
        self._lock = threading.RLock()
        self.run_id = run_id or f"run_{time.strftime('%Y%m%d_%H%M%S')}_{uuid4().hex[:6]}"
        self.run_dir = self.session_dir / "runs" / self.run_id
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.events_file = self.run_dir / "events.jsonl"
        self.run_file = self.run_dir / "run.json"
        self._seq = 0
        self._started_perf = time.perf_counter()

        graph_snap = json.loads(json.dumps(graph, ensure_ascii=False))
        self.run: dict[str, Any] = {
            "schema": RUN_SCHEMA,
            "id": self.run_id,
            "session_id": session_id,
            "session_dir": str(self.session_dir),
            "run_dir": str(self.run_dir),
            "graph_id": str(graph_snap.get("id") or "workflow"),
            "graph_revision": int(graph_snap.get("revision") or 1),
            "graph_sha256": graph_sha256(graph_snap),
            "graph": graph_snap,
            "parent_run_id": parent_run_id,
            "source": source,
            "studio_task_id": studio_task_id,
            "targets": list(targets or graph_snap.get("targets") or []),
            "status": initial_status,
            "started_at": now_iso(),
            "finished_at": "",
            "nodes": {},
            "artifacts": {},
            "error": None,
        }
        for nid in (graph_snap.get("nodes") or {}):
            self.run["nodes"][nid] = {
                "status": "pending",
                "cache_key": "",
                "reused_from": None,
                "effective": {},
                "launch": {},
                "models": [],
                "timings_ms": {},
                "thermal": {},
                "telemetry": {},
                "outputs": {},
                "error": None,
            }
        self._persist()
        start_ev = "run_queued" if initial_status == "queued" else "run_started"
        self.emit(node_id="", event=start_ev, data={"targets": self.run["targets"], "source": source})

    def set_resolved_graph(self, graph: dict[str, Any]) -> None:
        """Update the persisted graph after dynamic seed resolution while keeping graph_sha256 consistent."""
        with self._lock:
            snap = json.loads(json.dumps(graph, ensure_ascii=False))
            self.run.setdefault("submitted_graph_sha256", self.run.get("graph_sha256", ""))
            self.run["graph"] = snap
            self.run["graph_sha256"] = graph_sha256(snap)
            self._persist()

    def mark_running(self) -> None:
        with self._lock:
            if self.run.get("status") in TERMINAL_RUN_STATES:
                return
            if self.run.get("status") != "running":
                self.run["status"] = "running"
                self.run["started_at"] = now_iso()
                self._started_perf = time.perf_counter()
                self._persist()
                self.emit(node_id="", event="run_started", data={"targets": self.run["targets"], "source": self.run.get("source", "flow")})

    @classmethod
    def attach_dir(cls, run_dir: Path, store: Any = None) -> "RunRecorder | None":
        rdir = Path(run_dir)
        rfile = rdir / "run.json"
        if not rfile.is_file():
            return None
        obj = cls.__new__(cls)
        obj._lock = threading.RLock()
        obj.store = store
        obj.run_dir = rdir
        obj.events_file = rdir / "events.jsonl"
        obj.run_file = rfile
        obj.run = json.loads(rfile.read_text(encoding="utf-8"))
        obj.run_id = obj.run["id"]
        obj.session_id = obj.run.get("session_id", "")
        obj.session_dir = Path(obj.run.get("session_dir") or rdir.parents[1])
        obj._started_perf = time.perf_counter()
        if obj.events_file.is_file():
            lines = obj.events_file.read_text(encoding="utf-8").splitlines()
            obj._seq = len(lines)
        else:
            obj._seq = 0
        return obj

    def child_env(self, node_id: str) -> dict[str, str]:
        return {
            ENV_SESSION_DIR: str(self.session_dir),
            ENV_RUN_ID: self.run_id,
            ENV_RUN_DIR: str(self.run_dir),
            ENV_NODE_ID: node_id,
            ENV_PARENT_RUN_ID: self.run_id,
        }

    def _persist(self) -> None:
        _atomic_write_json(self.run_file, self.run)
        if self.store is not None:
            try:
                self.store.upsert_run(self.run, run_dir=str(self.run_dir))
            except Exception:
                pass

    def emit(self, *, node_id: str, event: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._lock:
            self._seq += 1
            payload = {
                "seq": self._seq,
                "ts": now_iso(),
                "elapsed_ms": int(round((time.perf_counter() - self._started_perf) * 1000)),
                "run_id": self.run_id,
                "node_id": node_id,
                "event": event,
                **(data or {}),
            }
            with self.events_file.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(payload, ensure_ascii=False) + "\n")
            return payload

    def mark_node(
        self,
        node_id: str,
        *,
        status: str,
        cache_key: str | None = None,
        reused_from: str | None = None,
        effective: dict[str, Any] | None = None,
        launch: dict[str, Any] | None = None,
        models: list[str] | None = None,
        timings_ms: dict[str, Any] | None = None,
        thermal: dict[str, Any] | None = None,
        telemetry: dict[str, Any] | None = None,
        outputs: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        with self._lock:
            state = self.run["nodes"].setdefault(node_id, {})
            state["status"] = status
            if cache_key is not None:
                state["cache_key"] = cache_key
            if reused_from is not None:
                state["reused_from"] = reused_from
            if effective:
                merged_eff = dict(state.get("effective") or {})
                merged_eff.update(effective)
                state["effective"] = merged_eff
            if launch:
                merged_launch = dict(state.get("launch") or {})
                merged_launch.update(launch)
                state["launch"] = merged_launch
            if models is not None:
                state["models"] = list(models)
            if timings_ms:
                merged_t = dict(state.get("timings_ms") or {})
                merged_t.update(timings_ms)
                state["timings_ms"] = merged_t
            if thermal:
                merged_th = dict(state.get("thermal") or {})
                merged_th.update(thermal)
                state["thermal"] = merged_th
            if telemetry:
                merged_tel = dict(state.get("telemetry") or {})
                merged_tel.update(telemetry)
                state["telemetry"] = merged_tel
            if outputs:
                merged_out = dict(state.get("outputs") or {})
                merged_out.update(outputs)
                state["outputs"] = merged_out
            if error is not None:
                state["error"] = error
            self._persist()
            self.emit(node_id=node_id, event=f"node_{status}", data={"error": error, "outputs": state.get("outputs")})

    def register_artifact(self, artifact_id: str, info: dict[str, Any]) -> None:
        with self._lock:
            self.run.setdefault("artifacts", {})[artifact_id] = info
            self._persist()

    def finish(self, status: str, *, error: str | None = None) -> dict[str, Any]:
        with self._lock:
            if self.run.get("status") in TERMINAL_RUN_STATES:
                return dict(self.run)
            self.run["status"] = status
            self.run["finished_at"] = now_iso()
            self.run["error"] = error
            self._persist()
            self.emit(node_id="", event=f"run_{status}", data={"error": error})
            return dict(self.run)


def attach_active_recorder() -> tuple[RunRecorder | None, str]:
    """Return `(RunRecorder, node_id)` if running inside an instrumented Flow/CLI/Studio run."""
    rdir = (os.getenv(ENV_RUN_DIR) or "").strip()
    nid = (os.getenv(ENV_NODE_ID) or "").strip()
    if not rdir:
        return None, nid
    return RunRecorder.attach_dir(Path(rdir)), nid


def ensure_external_run(
    *,
    source: str,
    title: str,
    slug: str,
    graph: dict[str, Any],
    targets: list[str] | None = None,
    studio_task_id: str = "",
    store: Any = None,
) -> RunRecorder | None:
    """Create a dated numbered session + RunRecorder for external CLI / Studio / MCP runs."""
    if not recording_enabled():
        return None
    existing_dir = (os.getenv(ENV_RUN_DIR) or "").strip()
    if existing_dir:
        rec = RunRecorder.attach_dir(Path(existing_dir), store=store)
        if rec is not None:
            return rec

    sess_env = (os.getenv(ENV_SESSION_DIR) or "").strip()
    if sess_env and (Path(sess_env) / "session.json").is_file():
        sdir = Path(sess_env)
        sdoc = json.loads((sdir / "session.json").read_text(encoding="utf-8"))
        session_id = sdoc["session_id"]
    else:
        sdir, sdoc = create_session(title=title, slug=slug, source=source, workflow=graph)
        session_id = sdoc["session_id"]
        if store is not None:
            try:
                store.upsert_session(sdoc)
            except Exception:
                pass

    return RunRecorder(
        session_dir=sdir,
        session_id=session_id,
        graph=graph,
        source=source,
        targets=targets,
        studio_task_id=studio_task_id,
        store=store,
    )


def read_events_since(run_dir: Path, after_seq: int = 0) -> list[dict[str, Any]]:
    efile = Path(run_dir) / "events.jsonl"
    if not efile.is_file():
        return []
    out: list[dict[str, Any]] = []
    for line in efile.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if int(ev.get("seq") or 0) > after_seq:
            out.append(ev)
    return out
