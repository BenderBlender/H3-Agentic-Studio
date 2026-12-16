"""Standalone CLI for Tela Flow (`python -m tela_flow`)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .executor import FlowExecutor
from .mp4 import build_mp4_payload, embed_workflow_metadata, extract_workflow_metadata
from .registry import FlowRegistry
from .sessions import create_session, finish_session, get_sessions_root, resolve_session_dir
from .storage import FlowStore


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tela-flow", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_run = sub.add_parser("run", help="Execute a workflow JSON graph inside a dated session")
    p_run.add_argument("workflow", type=Path)
    p_run.add_argument("--session", default="", help="Existing session_id (YYYY-MM-DD/NNN_slug)")
    p_run.add_argument("--title", default="")
    p_run.add_argument("--targets", nargs="*", default=[])
    p_run.add_argument("--force", nargs="*", default=[])
    p_run.add_argument("--discard-unpinned", action="store_true")

    p_inspect = sub.add_parser("inspect-mp4", help="Read embedded `tela_flow` metadata from an MP4")
    p_inspect.add_argument("mp4", type=Path)

    p_stamp = sub.add_parser("stamp-mp4", help="Losslessly embed workflow.json metadata into an MP4")
    p_stamp.add_argument("mp4", type=Path)
    p_stamp.add_argument("workflow", type=Path)
    p_stamp.add_argument("--run-json", type=Path)
    p_stamp.add_argument("--output-node", default="")
    p_stamp.add_argument("-o", "--output", type=Path)

    sub.add_parser("packs", help="List installed node packs and health status")
    sub.add_parser("rebuild-index", help="Rebuild SQLite index from V:\\Tela_Output\\Sessions")

    args = parser.parse_args(argv)

    if args.cmd == "inspect-mp4":
        doc = extract_workflow_metadata(args.mp4)
        print(json.dumps(doc or {"present": False}, indent=2, ensure_ascii=False))
        return 0 if doc else 2

    if args.cmd == "stamp-mp4":
        graph = json.loads(args.workflow.read_text(encoding="utf-8-sig"))
        run_doc = json.loads(args.run_json.read_text(encoding="utf-8-sig")) if args.run_json else None
        payload = build_mp4_payload(graph, run=run_doc, output_node=args.output_node)
        out = embed_workflow_metadata(args.mp4, payload, target_mp4=args.output)
        print(out)
        return 0

    if args.cmd == "packs":
        reg = FlowRegistry()
        print(json.dumps(reg.list_packs(), indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "rebuild-index":
        store = FlowStore()
        res = store.rebuild_from_sessions(get_sessions_root())
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "run":
        graph = json.loads(args.workflow.read_text(encoding="utf-8-sig"))
        reg = FlowRegistry()
        store = FlowStore()
        if args.session:
            sdir = resolve_session_dir(args.session)
            sdoc = json.loads((sdir / "session.json").read_text(encoding="utf-8"))
        else:
            title = args.title or str(graph.get("title") or args.workflow.stem)
            sdir, sdoc = create_session(title=title, slug=args.workflow.stem, source="cli", workflow=graph)
            store.upsert_session(sdoc)

        executor = FlowExecutor(registry=reg, store=store)
        run_doc = executor.execute_graph(
            session_dir=sdir,
            session_id=sdoc["session_id"],
            graph=graph,
            targets=args.targets or None,
            force_nodes=args.force or None,
            source="cli",
        )
        if args.discard_unpinned:
            finish_session(sdir, discard_unpinned_latents=True)
        print(json.dumps({"session_id": sdoc["session_id"], "run_id": run_doc["id"], "status": run_doc["status"]}, indent=2))
        return 0 if run_doc["status"] == "completed" else 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
