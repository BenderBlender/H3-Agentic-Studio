"""astra_subagent.py — Reusable CLI runner for Astra 6.3 (Codex CLI `gpt-6.3-astra`).

Runs `codex.exe exec` / `codex.exe exec resume` in `M:\\Neyrosety\\Tela_MiniMax-H3`
with ChatGPT subscription auth (`~/.codex/auth.json`), full read/write support
across `M:` and `V:` (`danger-full-access` by default), and persistent run logs on
`V:\\Tela_Cache\\astra_subagent`.

Examples:
  python -B -X utf8 tools/astra_subagent.py status --json
  python -B -X utf8 tools/astra_subagent.py list --n 10
  python -B -X utf8 tools/astra_subagent.py run --task "..."
  python -B -X utf8 tools/astra_subagent.py resume last --task "..."
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any


PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)
DEFAULT_MODEL = "gpt-6.3-astra"
DEFAULT_EFFORT = "xhigh"
ALLOWED_EFFORTS = ("low", "medium", "high", "xhigh", "max")
DEFAULT_MODE = "danger-full-access"
ALLOWED_MODES = ("read-only", "workspace-write", "danger-full-access")
DEFAULT_ADD_DIRS = (r"V:\Tela_Output", r"V:\Tela_Cache")
STRIP_ENV = {"OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL"}
DEFAULT_TIMEOUT_S = 1200
SHUTDOWN_GRACE_S = 5.0


def _ensure_utf8_stdio() -> None:
    """Reconfigure stdout/stderr to UTF-8 to avoid CP1251/CP866 crashes on Windows."""
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _is_dir_writable(path: str) -> bool:
    """Check whether `path` exists as a directory and allows creating/deleting a file."""
    if not path or not os.path.isdir(path):
        return False
    probe = os.path.join(path, f".astra_probe_{os.getpid()}_{uuid.uuid4().hex[:8]}")
    try:
        with open(probe, "wb") as fh:
            fh.write(b"ok")
        os.remove(probe)
        return True
    except OSError:
        try:
            if os.path.exists(probe):
                os.remove(probe)
        except OSError:
            pass
        return False


def _resolve_base_storage() -> tuple[str, str]:
    """Resolve `(runs_dir, temp_dir)` preferring `V:\\Tela_Cache\\astra_subagent`."""
    v_cache = r"V:\Tela_Cache"
    if _is_dir_writable(v_cache):
        base = os.path.join(v_cache, "astra_subagent")
    else:
        base = os.path.join(PROJECT_ROOT, "_tmp", "astra_subagent")
    runs_dir = os.path.join(base, "runs")
    temp_dir = os.path.join(base, "tmp")
    os.makedirs(runs_dir, exist_ok=True)
    os.makedirs(temp_dir, exist_ok=True)
    return runs_dir, temp_dir


def resolve_codex() -> str | None:
    """Locate `codex.exe` (or `codex` / `codex.cmd`) on the local machine."""
    found = shutil.which("codex")
    if found and os.path.isfile(found):
        return found
    if os.name == "nt":
        npm_cmd = os.path.join(os.environ.get("APPDATA", ""), "npm", "codex.cmd")
        if os.path.isfile(npm_cmd):
            return npm_cmd
        local_app = os.environ.get("LOCALAPPDATA", "")
        if local_app:
            pattern = os.path.join(local_app, "OpenAI", "Codex", "bin", "**", "codex.exe")
            builds = [p for p in glob.glob(pattern, recursive=True) if os.path.isfile(p)]
            if builds:
                return max(builds, key=os.path.getmtime)
    return None


def _get_codex_version(exe: str | None) -> str:
    """Return `codex --version` output, or empty string if unavailable."""
    if not exe:
        return ""
    try:
        r = subprocess.run(
            [exe, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
        return (r.stdout or r.stderr or "").strip()
    except Exception:
        return ""


def _resolve_path(path_arg: str, base_dir: str) -> str:
    """Resolve a path argument relative to `base_dir` into an absolute normalized path."""
    if os.path.isabs(path_arg):
        return os.path.abspath(path_arg)
    return os.path.abspath(os.path.join(base_dir, path_arg))


def _dedupe_existing_dirs(paths: list[str]) -> list[str]:
    """Return unique existing directories preserving order (case-insensitive on Windows)."""
    seen: set[str] = set()
    result: list[str] = []
    for raw in paths:
        if not raw:
            continue
        norm = os.path.abspath(raw)
        key = os.path.normcase(norm)
        if key in seen:
            continue
        if os.path.isdir(norm):
            seen.add(key)
            result.append(norm)
    return result


def _slug(text: str) -> str:
    """Create a short filesystem-safe slug for run directories."""
    s = re.sub(r"[^\w\-]+", "_", (text or "").strip().lower(), flags=re.U).strip("_")
    return s[:40] or "task"


def _make_run_dir(runs_dir: str, role_or_task: str) -> tuple[str, str]:
    """Create a unique timestamped run directory inside `runs_dir`."""
    os.makedirs(runs_dir, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    base = f"{stamp}_{_slug(role_or_task)}"
    cand = os.path.join(runs_dir, base)
    n = 2
    while os.path.exists(cand):
        cand = os.path.join(runs_dir, f"{base}_{n}")
        n += 1
    os.makedirs(cand, exist_ok=True)
    return os.path.basename(cand), cand


def _read_task_text(task_arg: str, task_file_arg: str, base_dir: str) -> tuple[str | None, str | None]:
    """Read prompt text from `--task` or `--task-file`."""
    if task_arg and task_arg.strip():
        return task_arg.strip(), None
    if task_file_arg:
        p = _resolve_path(task_file_arg, base_dir)
        if not os.path.isfile(p):
            return None, f"Task file not found: {p}"
        txt = io.open(p, encoding="utf-8", errors="replace").read().strip()
        if not txt:
            return None, f"Task file is empty: {p}"
        return txt, None
    return None, "Provide task text via --task or --task-file."


def _build_wrapped_prompt(
    task_text: str,
    role: str,
    cwd: str,
    mode: str,
    temp_dir: str,
    out_file_raw: str,
) -> str:
    """Wrap the user's task with environment rules for Astra 6.3."""
    if mode == "read-only":
        mode_note = "Режим read-only: только чтение и анализ; изменения файлов запрещены."
    elif mode == "workspace-write":
        mode_note = (
            "Режим workspace-write: разрешены точечные правки в рабочем каталоге "
            "и переданных `--add-dir` путях; посторонние файлы не трогай."
        )
    else:
        mode_note = (
            "Режим danger-full-access: полный доступ к файлам проекта (`M:`) и рабочим "
            "каталогам на `V:`; изменяй только файлы, нужные для задачи."
        )
    lines = [
        f"# Задание субагенту Astra 6.3 ({role})",
        "",
        "## Ограничения среды",
        f"- Корень проекта: `{PROJECT_ROOT}`",
        f"- Рабочий каталог (`-C`): `{cwd}`",
        f"- {mode_note}",
        f"- Все временные файлы и кэши размещай только в `{temp_dir}` (не пиши на `C:`).",
        "- Отвечай на русском языке: что сделано/проверено, затронутые файлы, команды и точные наблюдаемые результаты.",
        "",
        "## Задача",
        task_text.strip(),
    ]
    if out_file_raw and "файл результата:" not in task_text.lower() and "output file:" not in task_text.lower():
        lines += ["", f"Файл результата: `{out_file_raw}`"]
    return "\n".join(lines).strip() + "\n"


def _kill_tree(proc: subprocess.Popen[bytes]) -> None:
    """Forcefully terminate the subprocess and any lingering child processes (e.g. MCP workers)."""
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                capture_output=True,
                timeout=20,
            )
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _extract_thread_id(events_path: str, stderr_text: str) -> str:
    """Extract the Codex session/thread UUID from JSONL events or stderr."""
    if os.path.isfile(events_path):
        for line in io.open(events_path, encoding="utf-8", errors="replace"):
            s = line.strip()
            if not s.startswith("{"):
                continue
            try:
                ev = json.loads(s)
            except Exception:
                continue
            for key in ("thread_id", "session_id", "conversation_id"):
                val = ev.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
            th = ev.get("thread")
            if isinstance(th, dict) and isinstance(th.get("id"), str) and th["id"].strip():
                return th["id"].strip()
    m = re.search(r"session id:\s*([0-9a-fA-F-]+)", stderr_text or "", re.I)
    return m.group(1).strip() if m else ""


def _extract_agent_message(raw_report_path: str, events_path: str) -> str:
    """Extract the assistant's final message from `--output-last-message` or `events.jsonl`."""
    if os.path.isfile(raw_report_path):
        txt = io.open(raw_report_path, encoding="utf-8", errors="replace").read().strip()
        if txt:
            return txt
    last_msg = ""
    if os.path.isfile(events_path):
        for line in io.open(events_path, encoding="utf-8", errors="replace"):
            s = line.strip()
            if not s.startswith("{"):
                continue
            try:
                ev = json.loads(s)
            except Exception:
                continue
            item = ev.get("item") if isinstance(ev.get("item"), dict) else None
            if item and item.get("type") == "agent_message":
                if isinstance(item.get("text"), str) and item["text"].strip():
                    last_msg = item["text"].strip()
                elif isinstance(item.get("content"), list):
                    parts = [
                        c.get("text", "")
                        for c in item["content"]
                        if isinstance(c, dict) and isinstance(c.get("text"), str)
                    ]
                    if parts:
                        last_msg = "\n".join(p for p in parts if p).strip()
            elif ev.get("type") == "agent_message":
                cand = ev.get("text") or ev.get("message")
                if isinstance(cand, str) and cand.strip():
                    last_msg = cand.strip()
    return last_msg


def _why_err(stderr_text: str, stdout_text: str) -> str:
    """Summarize concise error lines from stderr/stdout."""
    lines = [l.strip() for l in (stderr_text or stdout_text or "").splitlines() if l.strip()]
    errs = [l for l in lines if "error" in l.lower() and "transport" not in l.lower()]
    return " | ".join(dict.fromkeys(errs[-4:] or lines[-4:]))[:600]


def _check_out_file(out_file_abs: str | None) -> bool | None:
    """Return True/False if `out_file_abs` is set, else None."""
    if not out_file_abs:
        return None
    return os.path.isfile(out_file_abs) and os.path.getsize(out_file_abs) > 0


def spawn_codex(
    cmd: list[str],
    prompt_text: str,
    cwd: str,
    temp_dir: str,
    events_path: str,
    stderr_path: str,
    raw_report_path: str,
    timeout_s: int,
) -> tuple[int, float, str, str, bool]:
    """Run `codex.exe` with UTF-8 stdin, JSONL event monitoring, and Windows tree-kill guard."""
    env = {k: v for k, v in os.environ.items() if k not in STRIP_ENV}
    env["PYTHONIOENCODING"] = "utf-8"
    env["TEMP"] = temp_dir
    env["TMP"] = temp_dir
    env["TMPDIR"] = temp_dir

    t0 = time.time()
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=cwd,
        env=env,
        **({} if os.name == "nt" else {"start_new_session": True}),
    )

    def _feed_stdin() -> None:
        try:
            assert proc.stdin is not None
            proc.stdin.write(prompt_text.encode("utf-8"))
            proc.stdin.close()
        except Exception:
            pass

    out_lines: list[str] = []
    err_lines: list[str] = []
    turn_state: dict[str, Any] = {"completed": False, "failed": False, "ts": None}

    def _pump(stream: Any, sink: list[str], is_stdout: bool) -> None:
        try:
            for raw_b in iter(stream.readline, b""):
                line = raw_b.decode("utf-8", "replace")
                sink.append(line)
                if is_stdout:
                    s = line.strip()
                    if s.startswith("{"):
                        try:
                            ev = json.loads(s)
                            et = ev.get("type")
                            if et == "turn.completed":
                                turn_state["completed"] = True
                                turn_state["ts"] = turn_state["ts"] or time.time()
                            elif et == "turn.failed":
                                turn_state["failed"] = True
                                turn_state["ts"] = turn_state["ts"] or time.time()
                        except Exception:
                            pass
        finally:
            try:
                stream.close()
            except Exception:
                pass

    t_in = threading.Thread(target=_feed_stdin, daemon=True)
    t_out = threading.Thread(target=_pump, args=(proc.stdout, out_lines, True), daemon=True)
    t_err = threading.Thread(target=_pump, args=(proc.stderr, err_lines, False), daemon=True)
    t_in.start()
    t_out.start()
    t_err.start()

    timed_out = False
    forced_after_turn = False
    deadline = t0 + max(1, timeout_s)
    rc: int | None = None
    while True:
        rc = proc.poll()
        if rc is not None:
            break
        now = time.time()
        if turn_state["ts"] is not None and (now - turn_state["ts"]) >= SHUTDOWN_GRACE_S:
            if turn_state["completed"]:
                has_raw = os.path.isfile(raw_report_path) and os.path.getsize(raw_report_path) > 0
                if has_raw or (now - turn_state["ts"]) >= (SHUTDOWN_GRACE_S + 5.0):
                    forced_after_turn = True
                    _kill_tree(proc)
                    rc = 0
                    break
            elif turn_state["failed"]:
                forced_after_turn = True
                _kill_tree(proc)
                rc = 1
                break
        if now >= deadline:
            timed_out = True
            _kill_tree(proc)
            rc = -1
            break
        time.sleep(0.2)

    t_out.join(5)
    t_err.join(5)
    elapsed = time.time() - t0
    so = "".join(out_lines)
    se = "".join(err_lines)
    if forced_after_turn:
        se += (
            f"\n[astra_subagent] forced clean shutdown {SHUTDOWN_GRACE_S:.0f}s after "
            f"{'turn.completed' if rc == 0 else 'turn.failed'}\n"
        )
    io.open(events_path, "w", encoding="utf-8", newline="\n").write(so)
    io.open(stderr_path, "w", encoding="utf-8", newline="\n").write(se)
    assert rc is not None
    return rc, elapsed, so, se, timed_out


def _load_runs(runs_dir: str) -> list[dict[str, Any]]:
    """Load saved run metadata dicts sorted chronologically."""
    if not os.path.isdir(runs_dir):
        return []
    rows: list[dict[str, Any]] = []
    for meta_path in sorted(glob.glob(os.path.join(runs_dir, "*", "meta.json"))):
        try:
            with io.open(meta_path, encoding="utf-8") as fh:
                d = json.load(fh)
            if isinstance(d, dict):
                rows.append(d)
        except Exception:
            pass
    rows.sort(key=lambda r: (str(r.get("created_ts") or ""), str(r.get("run_id") or "")))
    return rows


def _build_exec_cmd(
    exe: str,
    cwd_abs: str,
    mode: str,
    model: str,
    effort: str,
    raw_report: str,
    add_dirs: list[str],
    images: list[str],
) -> list[str]:
    """Assemble `codex exec` argv for `run`."""
    cmd = [
        exe,
        "exec",
        "--skip-git-repo-check",
        "-C",
        cwd_abs,
        "-m",
        model,
        "-c",
        f"model_reasoning_effort={effort}",
    ]
    if mode == "danger-full-access":
        cmd.append("--dangerously-bypass-approvals-and-sandbox")
    else:
        cmd.extend(["-s", mode, "-c", "approval_policy=never"])
        if mode == "workspace-write":
            for d in add_dirs:
                cmd.extend(["--add-dir", d])
    for img in images:
        cmd.extend(["-i", img])
    cmd.extend(["--json", "-o", raw_report, "-"])
    return cmd


def _build_resume_cmd(
    exe: str,
    mode: str,
    model: str,
    effort: str,
    raw_report: str,
    thread_id: str,
    images: list[str],
) -> list[str]:
    """Assemble `codex exec resume` argv (omitting `-s`, which resume does not accept)."""
    cmd = [
        exe,
        "exec",
        "resume",
        "--skip-git-repo-check",
        "-m",
        model,
        "-c",
        f"model_reasoning_effort={effort}",
    ]
    if mode == "danger-full-access":
        cmd.append("--dangerously-bypass-approvals-and-sandbox")
    else:
        cmd.extend(["-c", "approval_policy=never"])
    for img in images:
        cmd.extend(["-i", img])
    cmd.extend(["--json", "-o", raw_report, thread_id, "-"])
    return cmd


def cmd_status(args: argparse.Namespace) -> int:
    """Report runner readiness, paths, V: writability, and recent runs."""
    runs_dir, temp_dir = _resolve_base_storage()
    exe = resolve_codex()
    runs = _load_runs(runs_dir)
    v_out_ok = _is_dir_writable(r"V:\Tela_Output")
    v_cache_ok = _is_dir_writable(r"V:\Tela_Cache")
    data = {
        "ready": bool(exe),
        "codex_exe": exe or "",
        "codex_version": _get_codex_version(exe),
        "model": DEFAULT_MODEL,
        "default_effort": DEFAULT_EFFORT,
        "default_mode": DEFAULT_MODE,
        "project_root": PROJECT_ROOT,
        "runs_dir": runs_dir,
        "temp_dir": temp_dir,
        "v_tela_output_writable": v_out_ok,
        "v_tela_cache_writable": v_cache_ok,
        "total_runs": len(runs),
        "recent_runs": [
            {
                "run_id": r.get("run_id"),
                "status": r.get("status"),
                "effort": r.get("effort"),
                "mode": r.get("mode"),
                "thread_id": r.get("thread_id"),
                "turns": len(r.get("turns") or []),
            }
            for r in runs[-5:]
        ],
    }
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    print(f"Astra 6.3 Subagent Runner (ready={data['ready']}):")
    print(f"  codex_exe={data['codex_exe'] or '-'} ({data['codex_version'] or '-'})")
    print(f"  model={data['model']}  default_effort={data['default_effort']}  default_mode={data['default_mode']}")
    print(f"  project_root={data['project_root']}")
    print(f"  runs_dir={data['runs_dir']}")
    print(f"  temp_dir={data['temp_dir']}")
    print(f"  V:\\Tela_Output writable={v_out_ok}  V:\\Tela_Cache writable={v_cache_ok}")
    if runs:
        print(f"  recent_runs ({len(runs)} total, last {min(5, len(runs))}):")
        for r in data["recent_runs"]:
            print(
                f"    {r['run_id']}  {r['status']}  effort={r['effort']}  "
                f"mode={r['mode']}  thread={r['thread_id'] or '-'}  turns={r['turns']}"
            )
    else:
        print("  recent_runs: none")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    """List recorded runs."""
    runs_dir, _ = _resolve_base_storage()
    runs = _load_runs(runs_dir)[-max(1, args.n):]
    if args.json:
        print(json.dumps(runs, ensure_ascii=False, indent=2))
        return 0
    if not runs:
        print("No runs recorded yet.")
        return 0
    for r in runs:
        print(
            f"{r.get('run_id')}  {r.get('status')}  {r.get('effort')}/{r.get('mode')}  "
            f"turns={len(r.get('turns') or [])}  thread={r.get('thread_id') or '-'}  "
            f"role={r.get('role') or '-'}"
        )
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    """Start a new Astra 6.3 subagent run."""
    runs_dir, temp_dir = _resolve_base_storage()
    if args.mode not in ALLOWED_MODES:
        print(f"ERROR: Invalid mode '{args.mode}'. Allowed: {', '.join(ALLOWED_MODES)}")
        return 1
    if args.effort not in ALLOWED_EFFORTS:
        print(f"ERROR: Invalid effort '{args.effort}'. Allowed: {', '.join(ALLOWED_EFFORTS)}")
        return 1

    cwd_abs = _resolve_path(args.cwd, PROJECT_ROOT)
    if not os.path.isdir(cwd_abs):
        print(f"ERROR: Working directory not found: {cwd_abs}")
        return 1

    task_text, err_t = _read_task_text(args.task, args.task_file, cwd_abs)
    if err_t:
        print(f"ERROR: {err_t}")
        return 1
    assert task_text is not None

    exe = resolve_codex()
    if not exe:
        print("ERROR: codex executable not found (PATH / npm / %LOCALAPPDATA%\\OpenAI\\Codex\\bin).")
        return 1

    images: list[str] = []
    for raw_img in args.image or []:
        img_abs = _resolve_path(raw_img, cwd_abs)
        if not os.path.isfile(img_abs):
            print(f"ERROR: Image file not found: {img_abs}")
            return 1
        images.append(img_abs)

    extra_dirs = [_resolve_path(d, cwd_abs) for d in (args.add_dir or [])]
    add_dirs = _dedupe_existing_dirs(list(DEFAULT_ADD_DIRS) + extra_dirs)
    out_abs = _resolve_path(args.out_file, cwd_abs) if args.out_file else None

    if args.dry_run:
        preview_cmd = _build_exec_cmd(
            exe=exe,
            cwd_abs=cwd_abs,
            mode=args.mode,
            model=DEFAULT_MODEL,
            effort=args.effort,
            raw_report="<run_dir>/raw_report.txt",
            add_dirs=add_dirs,
            images=images,
        )
        print(
            json.dumps(
                {
                    "dry_run": True,
                    "cmd": preview_cmd,
                    "cwd": cwd_abs,
                    "model": DEFAULT_MODEL,
                    "effort": args.effort,
                    "mode": args.mode,
                    "add_dirs": add_dirs if args.mode == "workspace-write" else [],
                    "images": images,
                    "out_file": out_abs or "",
                    "runs_dir": runs_dir,
                    "temp_dir": temp_dir,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    run_id, run_dir = _make_run_dir(runs_dir, args.role or task_text)
    task_md = _build_wrapped_prompt(task_text, args.role, cwd_abs, args.mode, temp_dir, args.out_file)
    io.open(os.path.join(run_dir, "TASK.md"), "w", encoding="utf-8", newline="\n").write(task_md)

    raw_report = os.path.join(run_dir, "raw_report.txt")
    events_path = os.path.join(run_dir, "events.jsonl")
    stderr_path = os.path.join(run_dir, "stderr.log")
    report_path = os.path.join(run_dir, "REPORT.md")

    cmd = _build_exec_cmd(
        exe=exe,
        cwd_abs=cwd_abs,
        mode=args.mode,
        model=DEFAULT_MODEL,
        effort=args.effort,
        raw_report=raw_report,
        add_dirs=add_dirs,
        images=images,
    )

    rc, elapsed, so, se, timed_out = spawn_codex(
        cmd=cmd,
        prompt_text=task_md,
        cwd=cwd_abs,
        temp_dir=temp_dir,
        events_path=events_path,
        stderr_path=stderr_path,
        raw_report_path=raw_report,
        timeout_s=max(1, args.timeout),
    )

    thread_id = _extract_thread_id(events_path, se)
    body = _extract_agent_message(raw_report, events_path)
    if timed_out and not body:
        body = "Таймаут выполнения субагента (процесс остановлен)."
    elif rc != 0 and not body:
        body = _why_err(se, so) or f"codex exited with code {rc}"

    ts = dt.datetime.now().isoformat(timespec="seconds")
    header = (
        f"<!-- subagent: run_id={run_id}; thread_id={thread_id or '-'}; model={DEFAULT_MODEL}; "
        f"effort={args.effort}; mode={args.mode}; rc={rc}; seconds={elapsed:.0f}; ts={ts} -->\n"
        f"# {args.role} ({DEFAULT_MODEL}, {args.effort}, {args.mode})\n\n"
    )
    io.open(report_path, "w", encoding="utf-8", newline="\n").write(header + (body or "") + "\n")

    out_ok = _check_out_file(out_abs)
    status = "timeout" if timed_out else ("failed" if rc != 0 else ("missing_out" if out_ok is False else "ok"))
    meta = {
        "run_id": run_id,
        "created_ts": ts,
        "role": args.role,
        "model": DEFAULT_MODEL,
        "effort": args.effort,
        "mode": args.mode,
        "cwd": cwd_abs,
        "out_file": args.out_file or "",
        "out_file_abs": out_abs or "",
        "out_file_ok": out_ok,
        "thread_id": thread_id,
        "rc": rc,
        "status": status,
        "turns": [
            {
                "turn": 1,
                "ts": ts,
                "effort": args.effort,
                "mode": args.mode,
                "rc": rc,
                "seconds": round(elapsed, 2),
                "report": "REPORT.md",
                "events": "events.jsonl",
                "stderr": "stderr.log",
            }
        ],
    }
    io.open(os.path.join(run_dir, "meta.json"), "w", encoding="utf-8", newline="\n").write(
        json.dumps(meta, ensure_ascii=False, indent=2)
    )

    print(f"RUN_ID: {run_id}")
    print(f"THREAD_ID: {thread_id or '-'}")
    print(f"MODE: {args.mode}")
    print(f"EFFORT: {args.effort}")
    print(f"STATUS: {status}")
    print(f"REPORT: {report_path}")
    if out_abs:
        print(f"OUT_FILE: {'OK' if out_ok else 'MISSING'} ({out_abs})")
    if rc != 0:
        print(f"ERROR (rc={rc}): {_why_err(se, so) or 'subagent failed'}")
    elif out_ok is False:
        print(f"MISSING_OUT: {out_abs}")
    if body:
        print("--- RESPONSE ---")
        print(body)

    if rc != 0:
        return 1
    if out_ok is False:
        return 3
    return 0


def cmd_resume(args: argparse.Namespace) -> int:
    """Resume an existing Astra 6.3 thread by `run_id`, `last`, or raw `thread_id`."""
    runs_dir, temp_dir = _resolve_base_storage()
    target = args.target
    if target.lower() == "last":
        runs = _load_runs(runs_dir)
        if not runs:
            print("ERROR: No recorded runs found to resume.")
            return 1
        target = str(runs[-1].get("run_id") or "")

    run_dir = os.path.join(runs_dir, target)
    meta_path = os.path.join(run_dir, "meta.json")
    meta: dict[str, Any] | None = None
    if os.path.isfile(meta_path):
        meta = json.load(io.open(meta_path, encoding="utf-8"))
        thread_id = str(meta.get("thread_id") or "").strip()
        if not thread_id:
            print(f"ERROR: Run {target} has no saved thread_id for resume.")
            return 1
        cwd_abs = str(meta.get("cwd") or PROJECT_ROOT)
        mode = args.mode or str(meta.get("mode") or DEFAULT_MODE)
        effort = args.effort or str(meta.get("effort") or DEFAULT_EFFORT)
        out_raw = args.out_file or str(meta.get("out_file") or "")
        run_id = str(meta.get("run_id") or target)
        role = str(meta.get("role") or "Astra 6.3 Xhigh")
    elif re.match(r"^[0-9a-fA-F-]{16,}$", target):
        thread_id = target
        cwd_abs = PROJECT_ROOT
        mode = args.mode or DEFAULT_MODE
        effort = args.effort or DEFAULT_EFFORT
        out_raw = args.out_file or ""
        run_id, run_dir = _make_run_dir(runs_dir, "resume")
        meta_path = os.path.join(run_dir, "meta.json")
        role = "Astra 6.3 Xhigh (resumed)"
    else:
        print(f"ERROR: Run not found or invalid target: {target}")
        return 1

    if mode not in ALLOWED_MODES:
        print(f"ERROR: Invalid mode '{mode}'. Allowed: {', '.join(ALLOWED_MODES)}")
        return 1
    if effort not in ALLOWED_EFFORTS:
        print(f"ERROR: Invalid effort '{effort}'. Allowed: {', '.join(ALLOWED_EFFORTS)}")
        return 1
    if not os.path.isdir(cwd_abs):
        print(f"ERROR: Working directory not found: {cwd_abs}")
        return 1

    task_text, err_t = _read_task_text(args.task, args.task_file, cwd_abs)
    if err_t:
        print(f"ERROR: {err_t}")
        return 1
    assert task_text is not None

    exe = resolve_codex()
    if not exe:
        print("ERROR: codex executable not found.")
        return 1

    images: list[str] = []
    for raw_img in args.image or []:
        img_abs = _resolve_path(raw_img, cwd_abs)
        if not os.path.isfile(img_abs):
            print(f"ERROR: Image file not found: {img_abs}")
            return 1
        images.append(img_abs)

    model = str((meta or {}).get("model") or DEFAULT_MODEL)
    turn_n = len((meta or {}).get("turns") or []) + 1
    raw_report = os.path.join(run_dir, f"raw_report_{turn_n}.txt")
    events_path = os.path.join(run_dir, f"events_{turn_n}.jsonl")
    stderr_path = os.path.join(run_dir, f"stderr_{turn_n}.log")
    report_path = os.path.join(run_dir, f"REPORT_{turn_n}.md")
    out_abs = _resolve_path(out_raw, cwd_abs) if out_raw else None

    cmd = _build_resume_cmd(
        exe=exe,
        mode=mode,
        model=model,
        effort=effort,
        raw_report=raw_report,
        thread_id=thread_id,
        images=images,
    )

    if args.dry_run:
        print(
            json.dumps(
                {
                    "dry_run": True,
                    "run_id": run_id,
                    "thread_id": thread_id,
                    "turn": turn_n,
                    "cmd": cmd,
                    "cwd": cwd_abs,
                    "model": model,
                    "effort": effort,
                    "mode": mode,
                    "out_file": out_abs or "",
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    prompt_text = task_text
    if out_raw and "файл результата:" not in task_text.lower() and "output file:" not in task_text.lower():
        prompt_text = f"{task_text}\n\nФайл результата: `{out_raw}`\n"
    io.open(os.path.join(run_dir, f"TASK_{turn_n}.md"), "w", encoding="utf-8", newline="\n").write(prompt_text)

    rc, elapsed, so, se, timed_out = spawn_codex(
        cmd=cmd,
        prompt_text=prompt_text,
        cwd=cwd_abs,
        temp_dir=temp_dir,
        events_path=events_path,
        stderr_path=stderr_path,
        raw_report_path=raw_report,
        timeout_s=max(1, args.timeout),
    )

    new_thread_id = _extract_thread_id(events_path, se) or thread_id
    body = _extract_agent_message(raw_report, events_path)
    if timed_out and not body:
        body = "Таймаут выполнения субагента (процесс остановлен)."
    elif rc != 0 and not body:
        body = _why_err(se, so) or f"codex exited with code {rc}"

    ts = dt.datetime.now().isoformat(timespec="seconds")
    header = (
        f"<!-- subagent: run_id={run_id}; turn={turn_n}; thread_id={new_thread_id}; model={model}; "
        f"effort={effort}; mode={mode}; rc={rc}; seconds={elapsed:.0f}; ts={ts} -->\n"
        f"# {role} — turn {turn_n} ({model}, {effort}, {mode})\n\n"
    )
    io.open(report_path, "w", encoding="utf-8", newline="\n").write(header + (body or "") + "\n")

    out_ok = _check_out_file(out_abs)
    status = "timeout" if timed_out else ("failed" if rc != 0 else ("missing_out" if out_ok is False else "ok"))
    if meta is None:
        meta = {
            "run_id": run_id,
            "created_ts": ts,
            "role": role,
            "model": model,
            "effort": effort,
            "mode": mode,
            "cwd": cwd_abs,
            "turns": [],
        }
    meta["thread_id"] = new_thread_id
    meta["effort"] = effort
    meta["mode"] = mode
    meta["out_file"] = out_raw
    meta["out_file_abs"] = out_abs or ""
    meta["out_file_ok"] = out_ok
    meta["rc"] = rc
    meta["status"] = status
    meta.setdefault("turns", []).append(
        {
            "turn": turn_n,
            "ts": ts,
            "effort": effort,
            "mode": mode,
            "rc": rc,
            "seconds": round(elapsed, 2),
            "report": f"REPORT_{turn_n}.md",
            "events": f"events_{turn_n}.jsonl",
            "stderr": f"stderr_{turn_n}.log",
        }
    )
    io.open(meta_path, "w", encoding="utf-8", newline="\n").write(json.dumps(meta, ensure_ascii=False, indent=2))

    print(f"RUN_ID: {run_id}")
    print(f"THREAD_ID: {new_thread_id}")
    print(f"MODE: {mode}")
    print(f"EFFORT: {effort}")
    print(f"STATUS: {status}")
    print(f"REPORT: {report_path}")
    if out_abs:
        print(f"OUT_FILE: {'OK' if out_ok else 'MISSING'} ({out_abs})")
    if rc != 0:
        print(f"ERROR (rc={rc}): {_why_err(se, so) or 'subagent failed'}")
    elif out_ok is False:
        print(f"MISSING_OUT: {out_abs}")
    if body:
        print("--- RESPONSE ---")
        print(body)

    if rc != 0:
        return 1
    if out_ok is False:
        return 3
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Construct the CLI argument parser."""
    parser = argparse.ArgumentParser(description="Astra 6.3 (Codex CLI) subagent runner")
    sub = parser.add_subparsers(dest="subcommand", required=True)

    p_status = sub.add_parser("status", help="Show runner status and V: drive availability")
    p_status.add_argument("--json", action="store_true", help="Output JSON")
    p_status.set_defaults(func=cmd_status)

    p_list = sub.add_parser("list", help="List recent Astra subagent runs")
    p_list.add_argument("--n", type=int, default=10, help="Number of recent runs to show")
    p_list.add_argument("--json", action="store_true", help="Output JSON")
    p_list.set_defaults(func=cmd_list)

    p_run = sub.add_parser("run", help="Start a new Astra 6.3 run")
    p_run.add_argument("--task", default="", help="Inline prompt text")
    p_run.add_argument("--task-file", default="", help="Path to UTF-8 prompt file")
    p_run.add_argument("--role", default="Astra 6.3 Xhigh", help="Role label for run logs")
    p_run.add_argument("--effort", default=DEFAULT_EFFORT, help="Reasoning effort (default: xhigh)")
    p_run.add_argument("--mode", default=DEFAULT_MODE, help="Sandbox mode (default: danger-full-access)")
    p_run.add_argument("--cwd", default=PROJECT_ROOT, help="Working directory (-C)")
    p_run.add_argument("--add-dir", action="append", default=[], help="Extra writable dir for workspace-write")
    p_run.add_argument("--image", action="append", default=[], help="Attach image file (-i)")
    p_run.add_argument("--out-file", default="", help="Optional required output file path")
    p_run.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_S, help="Timeout in seconds")
    p_run.add_argument("--dry-run", action="store_true", help="Print resolved command without spawning")
    p_run.set_defaults(func=cmd_run)

    p_resume = sub.add_parser("resume", help="Continue an existing Astra 6.3 thread")
    p_resume.add_argument("target", help="run_id, 'last', or thread UUID")
    p_resume.add_argument("--task", default="", help="Follow-up prompt text")
    p_resume.add_argument("--task-file", default="", help="Path to UTF-8 follow-up prompt file")
    p_resume.add_argument("--effort", default="", help="Optional reasoning effort override")
    p_resume.add_argument("--mode", default="", help="Optional mode override")
    p_resume.add_argument("--image", action="append", default=[], help="Attach image file (-i)")
    p_resume.add_argument("--out-file", default="", help="Optional required output file path")
    p_resume.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_S, help="Timeout in seconds")
    p_resume.add_argument("--dry-run", action="store_true", help="Print resolved command without spawning")
    p_resume.set_defaults(func=cmd_resume)

    return parser


def main(argv: list[str] | None = None) -> int:
    _ensure_utf8_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
