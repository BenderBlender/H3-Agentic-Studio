"""SQLite metadata/cache index backed by disk truth in `V:\\Tela_Output\\Sessions`."""

from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import threading
from typing import Any

from .sessions import get_cache_root, get_sessions_root


class FlowStore:
    """Thread-safe SQLite index for sessions, runs, artifacts, and branch cache entries."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path else (get_cache_root() / "index.sqlite3")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _init_schema(self) -> None:
        with self._lock, closing(self._connect()) as conn, conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    date TEXT NOT NULL,
                    seq INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    source TEXT NOT NULL,
                    status TEXT NOT NULL,
                    path TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    graph_id TEXT NOT NULL,
                    graph_sha256 TEXT NOT NULL,
                    source TEXT NOT NULL,
                    status TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    finished_at TEXT NOT NULL,
                    run_dir TEXT NOT NULL,
                    summary_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS cache_entries (
                    cache_key TEXT PRIMARY KEY,
                    node_type TEXT NOT NULL,
                    node_version INTEGER NOT NULL,
                    run_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    outputs_json TEXT NOT NULL,
                    effective_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )

    @staticmethod
    def _upsert_session_sql(conn: sqlite3.Connection, doc: dict[str, Any]) -> None:
        conn.execute(
            """
            INSERT INTO sessions(session_id, date, seq, title, source, status, path, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
                title=excluded.title,
                status=excluded.status,
                updated_at=excluded.updated_at
            """,
            (
                doc["session_id"],
                doc["date"],
                int(doc.get("seq") or 0),
                doc.get("title", ""),
                doc.get("source", "flow"),
                doc.get("status", "active"),
                doc["path"],
                doc.get("created_at", ""),
                doc.get("updated_at", ""),
            ),
        )

    @staticmethod
    def _upsert_run_sql(conn: sqlite3.Connection, run: dict[str, Any], run_dir: str) -> None:
        conn.execute(
            """
            INSERT INTO runs(run_id, session_id, graph_id, graph_sha256, source, status, started_at, finished_at, run_dir, summary_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(run_id) DO UPDATE SET
                session_id=excluded.session_id,
                run_dir=excluded.run_dir,
                status=excluded.status,
                finished_at=excluded.finished_at,
                summary_json=excluded.summary_json
            """,
            (
                run["id"],
                run.get("session_id", ""),
                run.get("graph_id", ""),
                run.get("graph_sha256", ""),
                run.get("source", "flow"),
                run.get("status", "pending"),
                run.get("started_at", ""),
                run.get("finished_at", ""),
                run_dir or str(run.get("run_dir") or ""),
                json.dumps(run, ensure_ascii=False),
            ),
        )

    @staticmethod
    def _put_cache_entry_sql(
        conn: sqlite3.Connection,
        *,
        cache_key: str,
        node_type: str,
        node_version: int,
        run_id: str,
        session_id: str,
        outputs: dict[str, Any],
        effective: dict[str, Any],
        created_at: str,
    ) -> None:
        conn.execute(
            """
            INSERT INTO cache_entries(cache_key, node_type, node_version, run_id, session_id, outputs_json, effective_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                run_id=excluded.run_id,
                session_id=excluded.session_id,
                outputs_json=excluded.outputs_json,
                effective_json=excluded.effective_json,
                created_at=excluded.created_at
            """,
            (
                cache_key,
                node_type,
                int(node_version),
                run_id,
                session_id,
                json.dumps(outputs, ensure_ascii=False),
                json.dumps(effective, ensure_ascii=False),
                created_at,
            ),
        )

    def upsert_session(self, doc: dict[str, Any]) -> None:
        with self._lock, closing(self._connect()) as conn, conn:
            self._upsert_session_sql(conn, doc)

    def upsert_run(self, run: dict[str, Any], *, run_dir: str = "") -> None:
        with self._lock, closing(self._connect()) as conn, conn:
            self._upsert_run_sql(conn, run, run_dir)

    def put_cache_entry(
        self,
        *,
        cache_key: str,
        node_type: str,
        node_version: int,
        run_id: str,
        session_id: str,
        outputs: dict[str, Any],
        effective: dict[str, Any],
        created_at: str,
    ) -> None:
        with self._lock, closing(self._connect()) as conn, conn:
            self._put_cache_entry_sql(
                conn,
                cache_key=cache_key,
                node_type=node_type,
                node_version=node_version,
                run_id=run_id,
                session_id=session_id,
                outputs=outputs,
                effective=effective,
                created_at=created_at,
            )

    def get_cache_entry(self, cache_key: str) -> dict[str, Any] | None:
        with self._lock, closing(self._connect()) as conn:
            row = conn.execute("SELECT * FROM cache_entries WHERE cache_key = ?", (cache_key,)).fetchone()
            if row is None:
                return None
            return {
                "cache_key": row["cache_key"],
                "node_type": row["node_type"],
                "node_version": row["node_version"],
                "run_id": row["run_id"],
                "session_id": row["session_id"],
                "outputs": json.loads(row["outputs_json"]),
                "effective": json.loads(row["effective_json"]),
                "created_at": row["created_at"],
            }

    def list_runs(self, *, session_id: str = "", limit: int = 100) -> list[dict[str, Any]]:
        with self._lock, closing(self._connect()) as conn:
            if session_id:
                rows = conn.execute(
                    "SELECT summary_json FROM runs WHERE session_id = ? ORDER BY started_at DESC LIMIT ?",
                    (session_id, int(limit)),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT summary_json FROM runs ORDER BY started_at DESC LIMIT ?",
                    (int(limit),),
                ).fetchall()
            return [json.loads(r["summary_json"]) for r in rows]

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._lock, closing(self._connect()) as conn:
            row = conn.execute("SELECT summary_json FROM runs WHERE run_id = ?", (run_id,)).fetchone()
            return json.loads(row["summary_json"]) if row else None

    def rebuild_from_sessions(self, sessions_root: Path | None = None) -> dict[str, int]:
        root = Path(sessions_root) if sessions_root else get_sessions_root()
        sess_count = 0
        run_count = 0
        cache_count = 0
        with self._lock, closing(self._connect()) as conn, conn:
            conn.execute("DELETE FROM sessions")
            conn.execute("DELETE FROM runs")
            conn.execute("DELETE FROM cache_entries")
            if not root.is_dir():
                return {"sessions": 0, "runs": 0, "cache_entries": 0}
            for sfile in sorted(root.rglob("session.json")):
                try:
                    sdoc = json.loads(sfile.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                self._upsert_session_sql(conn, sdoc)
                sess_count += 1
                sdir = sfile.parent
                runs_dir = sdir / "runs"
                if runs_dir.is_dir():
                    for rfile in sorted(runs_dir.glob("*/run.json")):
                        try:
                            rdoc = json.loads(rfile.read_text(encoding="utf-8"))
                        except (OSError, json.JSONDecodeError):
                            continue
                        self._upsert_run_sql(conn, rdoc, str(rfile.parent))
                        run_count += 1
                        if rdoc.get("imported_snapshot") or rdoc.get("imported_from_mp4") or rdoc.get("status") != "completed":
                            continue
                        for nid, nstate in (rdoc.get("nodes") or {}).items():
                            if not isinstance(nstate, dict):
                                continue
                            ckey = str(nstate.get("cache_key") or "")
                            if ckey and nstate.get("status") == "completed" and nstate.get("outputs"):
                                nspec = ((rdoc.get("graph") or {}).get("nodes") or {}).get(nid) or {}
                                self._put_cache_entry_sql(
                                    conn,
                                    cache_key=ckey,
                                    node_type=str(nspec.get("type") or ""),
                                    node_version=int(nspec.get("version") or 1),
                                    run_id=rdoc["id"],
                                    session_id=sdoc["session_id"],
                                    outputs=nstate.get("outputs") or {},
                                    effective=nstate.get("effective") or {},
                                    created_at=str(rdoc.get("finished_at") or rdoc.get("started_at") or ""),
                                )
                                cache_count += 1
        return {"sessions": sess_count, "runs": run_count, "cache_entries": cache_count}
