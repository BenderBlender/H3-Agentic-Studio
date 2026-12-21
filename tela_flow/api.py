"""FastAPI APIRouter for Tela Flow (`/api/flow/*`)."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import stat
import threading
import time
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Body, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from .adapters.studio import StudioServices
from .catalog import scan_catalog
from .compiler import compile_graph
from .contracts import GRAPH_SCHEMA, PORT_COLORS, TERMINAL_RUN_STATES, validate_graph_structure
from .crop import crop_image_file
from .executor import FlowExecutor
from .mp4 import extract_workflow_metadata
from .pack_helpers import IMAGE_EXTENSIONS, is_authorized_media_path, is_valid_video_file, probe_image_dimensions
from .provenance import RunRecorder, read_events_since
from .registry import FlowRegistry, get_external_packs_dir
from .sessions import (
    copy_file_verified,
    create_session,
    discard_latent,
    finish_session,
    get_cache_root,
    get_sessions_root,
    ingest_input_file,
    list_session_latents,
    list_sessions,
    load_session,
    resolve_session_dir,
    save_workflow,
    set_latent_pinned,
    validate_upload_params,
)
from .storage import FlowStore
from .templates import TEMPLATES, list_templates


class CreateSessionReq(BaseModel):
    title: str = ""
    slug: str = ""
    template_id: str = ""
    graph: dict[str, Any] | None = None


class SaveWorkflowReq(BaseModel):
    graph: dict[str, Any]


class PlanReq(BaseModel):
    graph: dict[str, Any]
    session_id: str = ""
    targets: list[str] | None = None
    force_nodes: list[str] | None = None
    scope: str = "targets"
    fast_preview: bool = False


class CropImageReq(BaseModel):
    source_input_id: str = ""
    source_rel_path: str = ""
    x: int
    y: int
    width: int
    height: int
    snap: int = 32
    role: str = "ref"


class RunReq(BaseModel):
    graph: dict[str, Any]
    session_id: str = ""
    title: str = ""
    targets: list[str] | None = None
    force_nodes: list[str] | None = None


class TogglePackReq(BaseModel):
    enabled: bool


class PinLatentReq(BaseModel):
    pinned: bool


class FinishSessionReq(BaseModel):
    discard_unpinned_latents: bool = False


class ImportMp4PathReq(BaseModel):
    path: str


class ImportGraphReq(BaseModel):
    graph: dict[str, Any]
    title: str = ""


class Sam3MaskPreviewReq(BaseModel):
    session_id: str
    graph: dict[str, Any]
    node_id: str


def create_flow_runtime(services: StudioServices | None = None) -> tuple[APIRouter, dict[str, Any]]:
    registry = FlowRegistry()
    store = FlowStore()
    store.rebuild_from_sessions(get_sessions_root())
    executor = FlowExecutor(registry=registry, store=store, studio_services=services)
    router = APIRouter(tags=["tela-flow"])

    def _session_dir_and_doc(day: str, folder: str) -> tuple[Path, dict[str, Any]]:
        sid = f"{day}/{folder}"
        try:
            sdir = resolve_session_dir(sid)
            return sdir, load_session(sdir)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    def _runtime_ctx(self_restrict: bool = True) -> dict[str, Any]:
        rt = services.runtime_context() if (services is not None and hasattr(services, "runtime_context")) else {}
        rt["use_thermal"] = executor._is_thermal_enabled()
        if self_restrict:
            rt["restrict_media_roots"] = True
        return rt
    def _is_reparse_or_symlink(path: Path) -> bool:
        try:
            if path.is_symlink():
                return True
            st = path.lstat()
            if os.name == "nt" and getattr(st, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
                return True
        except OSError:
            return True
        return False

    def _resolve_session_input_file(sdir: Path, sdoc: dict[str, Any], *, input_id: str = "", rel_path: str = "") -> tuple[Path, str, str]:
        from .pack_helpers import has_reparse_ancestor

        if _is_reparse_or_symlink(sdir):
            raise HTTPException(status_code=403, detail="Каталог сессии содержит запрещённую ссылку или junction")
        sdir_res = sdir.resolve()
        inputs_raw = sdir / "inputs"
        if inputs_raw.exists() and _is_reparse_or_symlink(inputs_raw):
            raise HTTPException(status_code=403, detail="Каталог inputs/ содержит запрещённую ссылку или junction")
        inputs_root = inputs_raw.resolve()
        if not inputs_root.is_relative_to(sdir_res):
            raise HTTPException(status_code=403, detail="Каталог inputs/ должен находиться внутри сессии")
        matched_id = ""
        raw_rel = rel_path.strip()
        if input_id:
            for item in sdoc.get("inputs") or []:
                if isinstance(item, dict) and item.get("id") == input_id:
                    matched_id = str(item["id"])
                    raw_rel = str(item.get("rel_path") or "")
                    break
            if not matched_id:
                raise HTTPException(status_code=404, detail=f"Входной файл не найден: {input_id}")
        if not raw_rel:
            raise HTTPException(status_code=400, detail="Не указан source_input_id или source_rel_path")
        cand = (sdir / raw_rel)
        if _is_reparse_or_symlink(cand) or has_reparse_ancestor(cand, sdir):
            raise HTTPException(status_code=403, detail="Запрещены символические ссылки и точки повторной обработки")
        try:
            resolved = cand.resolve()
        except OSError as exc:
            raise HTTPException(status_code=400, detail=f"Некорректный путь: {exc}") from exc
        if not resolved.is_relative_to(inputs_root) or not resolved.is_relative_to(sdir_res) or _is_reparse_or_symlink(resolved):
            raise HTTPException(status_code=403, detail="Файл должен находиться строго внутри inputs/ сессии")
        if not resolved.is_file():
            raise HTTPException(status_code=404, detail=f"Файл не найден: {raw_rel}")
        norm_rel = f"inputs/{resolved.relative_to(inputs_root).as_posix()}"
        if not matched_id:
            for item in sdoc.get("inputs") or []:
                if isinstance(item, dict) and item.get("rel_path") == norm_rel:
                    matched_id = str(item.get("id") or "")
                    break
        return resolved, norm_rel, matched_id

    @router.get("/nodes")
    def api_nodes() -> dict[str, Any]:
        return {"nodes": registry.list_nodes(), "port_colors": PORT_COLORS}

    @router.get("/templates")
    def api_templates() -> dict[str, Any]:
        return {"templates": list_templates(registry)}

    @router.get("/engine")
    def api_engine() -> dict[str, Any]:
        from .engine_introspect import inspect_engine

        return inspect_engine(force_refresh=False)

    @router.get("/catalog")
    def api_catalog() -> dict[str, Any]:
        return scan_catalog(force_refresh=False)

    @router.post("/catalog/refresh")
    def api_catalog_refresh() -> dict[str, Any]:
        return scan_catalog(force_refresh=True)

    @router.get("/packs")
    def api_packs() -> dict[str, Any]:
        return {"packs": registry.list_packs(), "external_dir": str(get_external_packs_dir())}

    @router.post("/packs/{pack_id}/toggle")
    def api_toggle_pack(pack_id: str, req: TogglePackReq) -> dict[str, Any]:
        try:
            pack = registry.set_pack_enabled(pack_id, req.enabled)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"pack": pack, "packs": registry.list_packs(), "nodes": registry.list_nodes()}

    @router.post("/packs/reload")
    def api_reload_packs() -> dict[str, Any]:
        registry.reload()
        return {"packs": registry.list_packs(), "nodes": registry.list_nodes()}

    @router.get("/sessions")
    def api_list_sessions() -> dict[str, Any]:
        return {"days": list_sessions(), "root": str(get_sessions_root())}

    @router.post("/sessions")
    def api_create_session(req: CreateSessionReq) -> dict[str, Any]:
        graph = req.graph
        title = req.title.strip()
        if graph is not None:
            struct_errs = validate_graph_structure(graph)
            if struct_errs:
                raise HTTPException(status_code=400, detail={"errors": struct_errs, "node_errors": {}})
        if graph is None and req.template_id:
            tpl = TEMPLATES.get(req.template_id)
            if tpl is None:
                raise HTTPException(status_code=404, detail=f"Template not found: {req.template_id}")
            graph = json.loads(json.dumps(tpl["graph"], ensure_ascii=False))
            if not title:
                title = tpl["title"]
        sdir, sdoc = create_session(title=title, slug=req.slug or title or "flow", source="flow", workflow=graph)
        store.upsert_session(sdoc)
        return {"session": load_session(sdir)}

    @router.get("/sessions/{day}/{folder}")
    def api_get_session(day: str, folder: str) -> dict[str, Any]:
        _, sdoc = _session_dir_and_doc(day, folder)
        return {"session": sdoc}

    @router.put("/sessions/{day}/{folder}/workflow")
    def api_save_workflow(day: str, folder: str, req: SaveWorkflowReq) -> dict[str, Any]:
        sdir, _ = _session_dir_and_doc(day, folder)
        struct_errs = validate_graph_structure(req.graph)
        if struct_errs:
            raise HTTPException(status_code=400, detail={"errors": struct_errs, "node_errors": {}})
        try:
            wf = save_workflow(sdir, req.graph, bump_revision=True)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"workflow": wf}

    @router.post("/sessions/{day}/{folder}/upload")
    async def api_upload_session_file(day: str, folder: str, file: UploadFile = File(...), role: str = "ref") -> dict[str, Any]:
        sdir, _ = _session_dir_and_doc(day, folder)
        raw_filename = file.filename or "upload.bin"
        try:
            clean_role, suffix = validate_upload_params(role, raw_filename)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        tmp_dir = get_cache_root() / "temp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        tmp_file = tmp_dir / f".upload_{uuid4().hex}{suffix}"
        try:
            with tmp_file.open("wb") as out:
                while True:
                    chunk = await file.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
            entry = ingest_input_file(sdir, tmp_file, role=clean_role, original_name=Path(raw_filename).name)
            entry_out = dict(entry)
            entry_out["url"] = f"/sessions/{day}/{folder}/{entry['rel_path']}"
            return {"file": entry_out}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            tmp_file.unlink(missing_ok=True)

    @router.get("/sessions/{day}/{folder}/inputs/{input_id}/media")
    def api_get_session_input_media(day: str, folder: str, input_id: str) -> FileResponse:
        sdir, sdoc = _session_dir_and_doc(day, folder)
        fpath, _, _ = _resolve_session_input_file(sdir, sdoc, input_id=input_id)
        return FileResponse(fpath)

    @router.post("/sessions/{day}/{folder}/crop")
    def api_crop_session_image(day: str, folder: str, req: CropImageReq) -> dict[str, Any]:
        sdir, sdoc = _session_dir_and_doc(day, folder)
        src, src_rel, src_id = _resolve_session_input_file(
            sdir,
            sdoc,
            input_id=req.source_input_id,
            rel_path=req.source_rel_path,
        )
        if src.suffix.lower() not in IMAGE_EXTENSIONS:
            raise HTTPException(status_code=400, detail=f"Кадрирование поддерживается только для изображений (получено {src.suffix})")
        if req.width <= 0 or req.height <= 0:
            raise HTTPException(status_code=400, detail="Ширина и высота выреза должны быть > 0")
        tmp_dir = get_cache_root() / "temp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        tmp_png = tmp_dir / f".crop_{uuid4().hex}.png"
        try:
            res = crop_image_file(
                src,
                tmp_png,
                x=req.x,
                y=req.y,
                width=req.width,
                height=req.height,
                snap=req.snap,
            )
            orig_name = f"{src.stem}_crop_{res['width']}x{res['height']}.png"
            entry = ingest_input_file(sdir, tmp_png, role=(req.role or "ref"), original_name=orig_name)
            return {
                "file": {
                    **entry,
                    "url": f"/sessions/{day}/{folder}/{entry['rel_path']}",
                    "width": res["width"],
                    "height": res["height"],
                    "origin_file": src_rel,
                    "origin_input_id": src_id,
                    "crop": res,
                }
            }
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            tmp_png.unlink(missing_ok=True)

    @router.get("/sessions/{day}/{folder}/latents")
    def api_list_latents(day: str, folder: str) -> dict[str, Any]:
        sdir, _ = _session_dir_and_doc(day, folder)
        return {"latents": list_session_latents(sdir)}

    @router.post("/sessions/{day}/{folder}/latents/{artifact_id}/pin")
    def api_pin_latent(day: str, folder: str, artifact_id: str, req: PinLatentReq) -> dict[str, Any]:
        sdir, _ = _session_dir_and_doc(day, folder)
        try:
            res = set_latent_pinned(sdir, artifact_id, req.pinned)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"latent": res, "latents": list_session_latents(sdir)}

    @router.post("/sessions/{day}/{folder}/latents/{artifact_id}/discard")
    def api_discard_latent(day: str, folder: str, artifact_id: str) -> dict[str, Any]:
        sdir, _ = _session_dir_and_doc(day, folder)
        try:
            res = discard_latent(sdir, artifact_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        store.rebuild_from_sessions(get_sessions_root())
        return {"result": res, "latents": list_session_latents(sdir)}

    @router.post("/sessions/{day}/{folder}/finish")
    def api_finish_session(day: str, folder: str, req: FinishSessionReq) -> dict[str, Any]:
        sdir, _ = _session_dir_and_doc(day, folder)
        res = finish_session(sdir, discard_unpinned_latents=req.discard_unpinned_latents)
        store.upsert_session(load_session(sdir))
        if req.discard_unpinned_latents:
            store.rebuild_from_sessions(get_sessions_root())
        return {"result": res, "session": load_session(sdir)}

    @router.post("/plan")
    def api_plan(req: PlanReq) -> dict[str, Any]:
        try:
            sdir = resolve_session_dir(req.session_id) if req.session_id else None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        plan = compile_graph(
            req.graph,
            registry,
            targets=req.targets,
            force_nodes=req.force_nodes,
            session_dir=sdir,
            store=store,
            runtime_ctx=_runtime_ctx(True),
            scope=("all" if req.scope == "all" else "targets"),
            fast_preview=bool(req.fast_preview),
        )
        return {"plan": plan}

    @router.post("/run")
    def api_run(req: RunReq) -> dict[str, Any]:
        struct_errs = validate_graph_structure(req.graph)
        if struct_errs:
            raise HTTPException(status_code=400, detail={"errors": struct_errs, "node_errors": {}})

        if req.session_id:
            try:
                sdir = resolve_session_dir(req.session_id)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            except FileNotFoundError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            sdoc = json.loads((sdir / "session.json").read_text(encoding="utf-8"))
        else:
            sdir, sdoc = create_session(
                title=req.title or str(req.graph.get("title") or "Flow Run"),
                slug=req.title or "flow_run",
                source="flow",
                workflow=req.graph,
            )
            store.upsert_session(sdoc)

        plan = compile_graph(
            req.graph,
            registry,
            targets=req.targets,
            force_nodes=req.force_nodes,
            session_dir=sdir,
            store=store,
            runtime_ctx=_runtime_ctx(True),
        )
        if not plan["ok"]:
            raise HTTPException(status_code=400, detail={"errors": plan["errors"], "node_errors": plan["node_errors"]})

        use_queue = services is not None and services.queue is not None
        recorder = RunRecorder(
            session_dir=sdir,
            session_id=sdoc["session_id"],
            graph=req.graph,
            source="flow",
            targets=plan["targets"],
            initial_status="queued" if use_queue else "running",
            store=store,
        )

        def _execute_target() -> dict[str, Any]:
            res = executor.execute_graph(
                session_dir=sdir,
                session_id=sdoc["session_id"],
                graph=req.graph,
                targets=req.targets,
                force_nodes=req.force_nodes,
                source="flow",
                precreated_recorder=recorder,
                restrict_media_roots=True,
            )
            store.upsert_session(load_session(sdir))
            return res

        if use_queue:
            try:
                task_entry = services.queue.enqueue_render(
                    kind="flow",
                    title=sdoc.get("title") or f"Flow: {', '.join(plan['targets'])}",
                    target_fn=_execute_target,
                    params={"session_id": sdoc["session_id"], "run_id": recorder.run_id, "targets": plan["targets"]},
                    prompt="",
                    source="webui",
                    on_cancel=lambda: recorder.finish("canceled", error="Удалено из очереди"),
                )
                recorder.run["studio_task_id"] = task_entry.get("id", "")
                recorder._persist()
            except RuntimeError as exc:
                recorder.finish("failed", error=str(exc))
                raise HTTPException(status_code=409, detail=str(exc)) from exc
        else:
            def _bg() -> None:
                try:
                    _execute_target()
                except Exception as exc:
                    try:
                        recorder.finish("failed", error=str(exc))
                    except Exception:
                        pass

            threading.Thread(target=_bg, name=f"tela-flow-{recorder.run_id}", daemon=True).start()

        return {
            "ok": True,
            "session_id": sdoc["session_id"],
            "run_id": recorder.run_id,
            "run": recorder.run,
        }

    @router.get("/runs")
    def api_list_runs(session_id: str = "", limit: int = 100) -> dict[str, Any]:
        return {"runs": store.list_runs(session_id=session_id, limit=min(max(1, limit), 500))}

    @router.get("/runs/{run_id}")
    def api_get_run(run_id: str) -> dict[str, Any]:
        run_doc = store.get_run(run_id)
        if run_doc is None:
            raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
        rdir = Path(str(run_doc.get("run_dir") or ""))
        rfile = rdir / "run.json"
        if rfile.is_file():
            run_doc = json.loads(rfile.read_text(encoding="utf-8"))
        sdir = Path(str(run_doc.get("session_dir") or ""))
        latents = list_session_latents(sdir) if sdir.is_dir() else []
        return {"run": run_doc, "latents": latents}

    @router.post("/runs/{run_id}/cancel")
    def api_cancel_run(run_id: str) -> dict[str, Any]:
        run_doc = store.get_run(run_id)
        if run_doc is None:
            raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
        rdir = Path(str(run_doc.get("run_dir") or ""))
        rfile = rdir / "run.json"
        if rfile.is_file():
            try:
                run_doc = json.loads(rfile.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                pass
        if run_doc.get("status") in TERMINAL_RUN_STATES:
            raise HTTPException(status_code=409, detail=f"Run already finished: {run_doc.get('status')}")

        canceled = executor.cancel_run(run_id)
        task_id = str(run_doc.get("studio_task_id") or "")
        removed_pending = False
        if services is not None and services.queue is not None and task_id:
            if not canceled:
                removed = services.queue.remove_pending(task_id)
                removed_pending = removed is not None
                if removed_pending:
                    rec = RunRecorder.attach_dir(rdir, store=store)
                    if rec is not None:
                        rec.finish("canceled", error="Удалено из очереди")
            elif services.tasks is not None and hasattr(services.queue, "is_active_task") and services.queue.is_active_task(task_id):
                try:
                    services.tasks.cancel()
                except Exception:
                    pass
        elif not canceled and run_doc.get("status") == "queued":
            rec = RunRecorder.attach_dir(rdir, store=store)
            if rec is not None:
                rec.finish("canceled", error="Отменено из очереди")
                removed_pending = True
        if not canceled and not removed_pending and run_doc.get("status") in ("queued", "running"):
            removed_pending = executor.request_early_cancel(run_id)
        return {"ok": True, "canceled": bool(canceled or removed_pending)}

    @router.get("/runs/{run_id}/events")
    async def api_run_events(run_id: str, request: Request, after_seq: int = 0) -> StreamingResponse:
        run_doc = store.get_run(run_id)
        if run_doc is None:
            raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
        rdir = Path(str(run_doc.get("run_dir") or ""))
        hdr_last = request.headers.get("last-event-id", "").strip()
        cursor = int(hdr_last) if hdr_last.isdigit() else int(after_seq)

        async def _stream():
            nonlocal cursor
            while True:
                if await request.is_disconnected():
                    break
                events = read_events_since(rdir, cursor)
                for ev in events:
                    seq = int(ev.get("seq") or 0)
                    cursor = max(cursor, seq)
                    yield f"id: {seq}\nevent: flow\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n"
                cur_doc = None
                rfile = rdir / "run.json"
                if rfile.is_file():
                    try:
                        cur_doc = json.loads(rfile.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        cur_doc = None
                if cur_doc and cur_doc.get("status") in TERMINAL_RUN_STATES:
                    # Flush any final events written right alongside status update
                    for ev in read_events_since(rdir, cursor):
                        seq = int(ev.get("seq") or 0)
                        cursor = max(cursor, seq)
                        yield f"id: {seq}\nevent: flow\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n"
                    yield f"event: done\ndata: {json.dumps({'status': cur_doc.get('status')})}\n\n"
                    break
                await asyncio.sleep(0.25)

        return StreamingResponse(_stream(), media_type="text/event-stream")

    def _create_imported_mp4_session(mp4_path: Path, display_name: str, *, copy_video: bool) -> dict[str, Any]:
        if not is_valid_video_file(mp4_path):
            raise ValueError("Файл не является корректным MP4 видео")
        meta = extract_workflow_metadata(mp4_path)
        if meta is None:
            raise HTTPException(status_code=404, detail="В этом MP4 нет встроенных метаданных tela_flow.")
        graph = meta.get("graph") if isinstance(meta.get("graph"), dict) else {"schema": GRAPH_SCHEMA, "nodes": {}, "targets": []}
        struct_errs = validate_graph_structure(graph)
        if struct_errs:
            raise ValueError("; ".join(struct_errs))
        title = str(graph.get("title") or f"Импорт: {Path(display_name).stem}")
        safe_name = Path(display_name).name
        if not safe_name.lower().endswith(".mp4"):
            safe_name = f"{Path(safe_name).stem or 'imported'}.mp4"
        sdir, sdoc = create_session(title=title, slug=f"import_{Path(safe_name).stem}", source="mp4_import", workflow=graph)
        imported_vid_url = ""
        if copy_video:
            outputs_root = (sdir / "outputs").resolve()
            dst = (outputs_root / safe_name).resolve()
            if not dst.is_relative_to(outputs_root) or dst.parent != outputs_root:
                raise ValueError("Некорректное имя файла MP4 для сохранения в outputs/")
            copy_file_verified(mp4_path, dst)
            imported_vid_url = f"/sessions/{sdoc['session_id']}/outputs/{dst.name}"
        if meta.get("run") and isinstance(meta.get("run"), dict):
            # Preserve historical imported run snapshot read-only in runs/ with a fresh local ID
            imp_run = json.loads(json.dumps(meta["run"], ensure_ascii=False))
            orig_id = str(imp_run.get("id") or "")
            imp_id = f"imp_{time.strftime('%Y%m%d_%H%M%S')}_{uuid4().hex[:6]}"
            runs_root = (sdir / "runs").resolve()
            rdir = (runs_root / imp_id).resolve()
            if not rdir.is_relative_to(runs_root) or rdir.parent != runs_root:
                raise ValueError("Resolved import run directory escapes session runs/")
            rdir.mkdir(parents=True, exist_ok=True)
            imp_run["id"] = imp_id
            imp_run["imported_original_run_id"] = orig_id
            imp_run["imported_snapshot"] = True
            imp_run["session_id"] = sdoc["session_id"]
            imp_run["session_dir"] = str(sdir)
            imp_run["run_dir"] = str(rdir)
            if imp_run.get("status") not in TERMINAL_RUN_STATES:
                imp_run["status"] = "completed"
            imp_run["graph"] = graph
            imp_run["imported_from_mp4"] = safe_name
            if imported_vid_url and meta.get("output_node") in (imp_run.get("nodes") or {}):
                n = imp_run["nodes"][meta["output_node"]]
                outs = n.setdefault("outputs", {})
                v_out = outs.get("video")
                if isinstance(v_out, dict):
                    v_out["url"] = imported_vid_url
                else:
                    outs["video"] = {"name": safe_name, "url": imported_vid_url}
            (rdir / "run.json").write_text(json.dumps(imp_run, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            store.upsert_run(imp_run, run_dir=str(rdir))
        store.upsert_session(sdoc)
        return {"ok": True, "metadata": meta, "session": load_session(sdir), "video_url": imported_vid_url}

    @router.post("/import-mp4")
    async def api_import_mp4(file: UploadFile = File(...)) -> dict[str, Any]:
        tmp_dir = get_cache_root() / "temp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        fname = Path(file.filename or "imported.mp4").name
        tmp_mp4 = tmp_dir / f".import_{uuid4().hex}.mp4"
        try:
            with tmp_mp4.open("wb") as out:
                while True:
                    chunk = await file.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
            return _create_imported_mp4_session(tmp_mp4, fname, copy_video=True)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Повреждённые или некорректные метаданные tela_flow: {exc}") from exc
        finally:
            tmp_mp4.unlink(missing_ok=True)

    @router.post("/import-mp4-local")
    def api_import_mp4_local(req: ImportMp4PathReq) -> dict[str, Any]:
        p = Path(req.path.strip())
        if not is_authorized_media_path(p):
            raise HTTPException(status_code=403, detail=f"Путь к MP4 вне разрешённых каталогов: {req.path}")
        if not p.is_file() or p.suffix.lower() != ".mp4":
            raise HTTPException(status_code=404, detail=f"MP4 не найден: {req.path}")
        try:
            return _create_imported_mp4_session(p, p.name, copy_video=True)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Повреждённые метаданные tela_flow: {exc}") from exc

    @router.post("/import-graph")
    def api_import_graph(req: ImportGraphReq) -> dict[str, Any]:
        struct_errs = validate_graph_structure(req.graph)
        if struct_errs:
            raise HTTPException(status_code=400, detail={"errors": struct_errs, "node_errors": {}})
        title = req.title.strip() or str(req.graph.get("title") or "Импорт графа")
        sdir, sdoc = create_session(title=title, slug="import_graph", source="graph_import", workflow=req.graph)
        store.upsert_session(sdoc)
        return {"ok": True, "session": load_session(sdir)}

    @router.post("/index/rebuild")
    def api_rebuild_index() -> dict[str, Any]:
        counts = store.rebuild_from_sessions(get_sessions_root())
        return {"ok": True, **counts}

    @router.post("/sam3/preview-mask")
    def api_sam3_preview_mask(req: Sam3MaskPreviewReq) -> dict[str, Any]:
        import subprocess
        import sys
        from .pack_helpers import BIN_DIR, ROOT as FLOW_ROOT
        from .packs.sam3_refine.pack import _resolve_sam3_python

        try:
            sdir = resolve_session_dir(req.session_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        node_raw = (req.graph.get("nodes") or {}).get(req.node_id)
        if not isinstance(node_raw, dict) or node_raw.get("type") != "h3.sam3_refine":
            raise HTTPException(status_code=400, detail=f"Узел {req.node_id!r} не является h3.sam3_refine")

        plan = compile_graph(
            req.graph,
            registry,
            targets=[req.node_id],
            session_dir=sdir,
            store=store,
            runtime_ctx=_runtime_ctx(True),
            fast_preview=True,
        )
        pnode = (plan.get("nodes") or {}).get(req.node_id)
        if pnode:
            eff = dict(pnode.get("effective") or {})
        else:
            # Allow previewing the working mask even before the prompt port is connected
            from .packs.sam3_refine.pack import _compile_sam3
            raw_params = dict(node_raw.get("params") or {})
            c_res = _compile_sam3(raw_params, {"video": {"pending": True}}, {"session_dir": str(sdir), "runtime": _runtime_ctx(True)})
            eff = dict(c_res.get("effective") or raw_params)

        # Resolve upstream connected video input path from cached outputs, compile preview, or raw node params
        video_path_str = ""
        raw_vid_ref = (node_raw.get("inputs") or {}).get("video")
        if isinstance(raw_vid_ref, str) and "." in raw_vid_ref:
            src_nid, src_port = raw_vid_ref.split(".", 1)
            src_plan = (plan.get("nodes") or {}).get(src_nid) or {}
            src_out = (src_plan.get("cached_outputs") or {}).get(src_port) or (
                ((src_plan.get("compiled") or {}).get("outputs_preview") or {}).get(src_port)
            )
            if isinstance(src_out, dict):
                video_path_str = str(src_out.get("path") or src_out.get("abs_path") or "")
            if not video_path_str:
                src_raw = (req.graph.get("nodes") or {}).get(src_nid) or {}
                video_path_str = str((src_raw.get("params") or {}).get("file") or "")
        if not video_path_str:
            raise HTTPException(status_code=400, detail="Подключите готовое исходное видео ко входу video ноды SAM3 Refine.")

        in_mp4 = Path(video_path_str)
        if not in_mp4.is_file() and (sdir / video_path_str).is_file():
            in_mp4 = sdir / video_path_str
        if not is_authorized_media_path(in_mp4, sdir):
            raise HTTPException(status_code=403, detail=f"Видео вне разрешённых каталогов медиа: {in_mp4}")
        if not in_mp4.is_file():
            raise HTTPException(status_code=404, detail=f"Исходное видео не найдено: {in_mp4}")

        explicit_masks = str(eff.get("masks_npz") or "").strip()
        if explicit_masks:
            mp = Path(explicit_masks)
            if not mp.is_file() and (sdir / explicit_masks).is_file():
                mp = sdir / explicit_masks
            if not is_authorized_media_path(mp, sdir):
                raise HTTPException(status_code=403, detail=f"Файл масок вне разрешённых каталогов: {mp}")
            if not mp.is_file():
                raise HTTPException(status_code=404, detail=f"Файл масок .npz не найден: {mp}")
            masks_arg = ["--masks", str(mp)]
            cached_masks_path = str(mp)
        else:
            track_text = str(eff.get("track_text") or "").strip()
            if not track_text:
                raise HTTPException(status_code=400, detail="Укажите track_text (напр. 'woman face') или путь к masks_npz.")
            prev_dir_tmp = sdir / "artifacts" / f"{req.node_id}_sam3_preview"
            prev_dir_tmp.mkdir(parents=True, exist_ok=True)
            # Reuse cached masks.npz when tracking text, video & threshold match
            import hashlib
            tkey = hashlib.sha256(
                f"{in_mp4.resolve()}|{in_mp4.stat().st_size}|{track_text}|{eff.get('score_threshold', 0.30)}".encode("utf-8")
            ).hexdigest()[:12]
            cached_npz = prev_dir_tmp / f"masks_{tkey}.npz"
            cached_masks_path = str(cached_npz)
            if cached_npz.is_file():
                masks_arg = ["--masks", str(cached_npz)]
            else:
                masks_arg = ["--text", track_text, "--work-dir", str(prev_dir_tmp)]
                # Pre-run track directly into cached_npz so subsequent tweaks are instant CPU-only
                py = _resolve_sam3_python()
                script = FLOW_ROOT / "tools" / "h3_sam3_crop_stitch.py"
                env = dict(os.environ)
                env["TEMP"] = str(get_cache_root() / "temp")
                env["TMP"] = str(get_cache_root() / "temp")
                env["TMPDIR"] = str(get_cache_root() / "temp")
                env["TELA_CACHE"] = str(get_cache_root())
                env["COMFYUI_MODELS"] = "off"
                tcmd = [
                    str(py), "-B", "-u", str(script), "track",
                    "--input", str(in_mp4),
                    "--text", track_text,
                    "--out-masks", str(cached_npz),
                    "--score-threshold", str(eff.get("score_threshold", 0.30)),
                    "--bin", str(BIN_DIR),
                ]
                tr = subprocess.run(tcmd, cwd=str(FLOW_ROOT), env=env, capture_output=True, text=True, timeout=600)
                if tr.returncode != 0 or not cached_npz.is_file():
                    raise HTTPException(
                        status_code=500,
                        detail=f"Ошибка трекинга SAM3 при превью: {(tr.stderr or tr.stdout)[-600:]}",
                    )
                masks_arg = ["--masks", str(cached_npz)]

        prev_dir = (sdir / "artifacts" / f"{req.node_id}_sam3_preview").resolve()
        sdir_res = sdir.resolve()
        if not prev_dir.is_relative_to(sdir_res):
            raise HTTPException(status_code=403, detail="Недопустимый каталог превью")
        prev_dir.mkdir(parents=True, exist_ok=True)
        stamp = f"{time.strftime('%Y%m%d_%H%M%S')}_{uuid4().hex[:6]}"
        out_jpg = prev_dir / f"mask_{stamp}.jpg"
        out_mp4 = prev_dir / f"mask_{stamp}.mp4"
        dummy_out = prev_dir / f"mask_{stamp}_target.mp4"
        dummy_prompt = prev_dir / "preview_prompt.txt"
        if not dummy_prompt.is_file():
            dummy_prompt.write_text("preview\n", encoding="utf-8")

        py_exe = _resolve_sam3_python()
        if not py_exe.is_file():
            py_exe = Path(sys.executable)
        script = FLOW_ROOT / "tools" / "h3_sam3_crop_stitch.py"
        cmd = [
            str(py_exe), "-B", "-u", str(script), "run",
            "--input", str(in_mp4),
            *masks_arg,
            "--mode", str(eff.get("mode") or "refine_face"),
            "--prompt-file", str(dummy_prompt),
            "--output", str(dummy_out),
            "--work-dir", str(prev_dir),
            "--crop-size", str(eff.get("crop_size") or "512x512"),
            "--pad-factor", str(eff.get("pad_factor") or 0.0),
            "--grow-px", str(eff.get("grow_px") if eff.get("grow_px") is not None else -1),
            "--feather-px", str(eff.get("feather_px") if eff.get("feather_px") is not None else -1),
            "--grow-shape", str(eff.get("grow_shape") or "round"),
            "--feather-mode", str(eff.get("feather_mode") or "outward"),
            "--stitch-grow-px", str(eff.get("stitch_grow_px") if eff.get("stitch_grow_px") is not None else -1),
            "--stitch-feather-px", str(eff.get("stitch_feather_px") if eff.get("stitch_feather_px") is not None else -1),
            "--mask-close-px", str(eff.get("mask_close_px") if eff.get("mask_close_px") is not None else -1),
            "--mask-smooth-frames", str(eff.get("mask_smooth_frames") if eff.get("mask_smooth_frames") is not None else 3),
            "--mask-cleanup-method", str(eff.get("mask_cleanup_method") or "shrink_grow"),
            "--mask-cleanup-min-area", str(eff.get("mask_cleanup_min_area") if eff.get("mask_cleanup_min_area") is not None else 500),
            "--mask-cleanup-shrink", str(eff.get("mask_cleanup_shrink") if eff.get("mask_cleanup_shrink") is not None else 0),
            "--mask-cleanup-min-frames", str(eff.get("mask_cleanup_min_frames") if eff.get("mask_cleanup_min_frames") is not None else 1),
            "--mask-cleanup-edge-grow", str(eff.get("mask_cleanup_edge_grow") if eff.get("mask_cleanup_edge_grow") is not None else 0),
            "--crop-planner", str(eff.get("crop_planner") or "ema"),
            "--crop-upscale-mp", str(eff.get("crop_upscale_mp") if eff.get("crop_upscale_mp") is not None else 0.0),
            "--crop-resize-method", str(eff.get("crop_resize_method") or "auto"),
            "--causal-overlap-frames", str(eff.get("causal_overlap_frames") if eff.get("causal_overlap_frames") is not None else 9),
            "--lp-movement-cost", str(eff.get("lp_movement_cost") if eff.get("lp_movement_cost") is not None else 1.0),
            "--lp-min-padding", str(eff.get("lp_min_padding") if eff.get("lp_min_padding") is not None else 0.7),
            "--lp-end-tightening", str(eff.get("lp_end_tightening") if eff.get("lp_end_tightening") is not None else 0.0),
            "--diff-diffusion", str(eff.get("diff_diffusion") or "on"),
            "--diff-diffusion-softness", str(eff.get("diff_diffusion_softness") if eff.get("diff_diffusion_softness") is not None else -1.0),
            "--mask-token-align", str(eff.get("mask_token_align") or "on"),
            "--lora-preset", str(eff.get("lora_preset") or "taomate_lms"),
            "--min-segment-frames", str(eff.get("min_segment_frames") if eff.get("min_segment_frames") is not None else 3),
            *(["--reverse-shot"] if eff.get("reverse_shot") else []),
            "--preview-only",
            "--preview-jpg", str(out_jpg),
            "--preview-mp4", str(out_mp4),
            "--bin", str(BIN_DIR),
        ]
        env = dict(os.environ)
        tmp_cache = get_cache_root() / "temp"
        tmp_cache.mkdir(parents=True, exist_ok=True)
        env["TEMP"] = str(tmp_cache)
        env["TMP"] = str(tmp_cache)
        env["TMPDIR"] = str(tmp_cache)
        env["TELA_CACHE"] = str(get_cache_root())
        env["COMFYUI_MODELS"] = "off"

        proc = subprocess.run(cmd, cwd=str(FLOW_ROOT), env=env, capture_output=True, text=True, timeout=300)
        if proc.returncode != 0 or not out_jpg.is_file() or not out_mp4.is_file():
            raise HTTPException(
                status_code=500,
                detail=f"Не удалось построить превью маски: {(proc.stderr or proc.stdout)[-800:]}",
            )
        rep_path = out_jpg.with_suffix(".report.json")
        rep_data = json.loads(rep_path.read_text(encoding="utf-8")) if rep_path.is_file() else {}
        rel_jpg = out_jpg.relative_to(sdir_res).as_posix()
        rel_mp4 = out_mp4.relative_to(sdir_res).as_posix()
        return {
            "ok": True,
            "node_id": req.node_id,
            "preview_jpg": str(out_jpg),
            "preview_mp4": str(out_mp4),
            "preview_jpg_url": f"/sessions/{req.session_id}/{rel_jpg}",
            "preview_mp4_url": f"/sessions/{req.session_id}/{rel_mp4}",
            "cached_masks_npz": cached_masks_path,
            "warnings": rep_data.get("warnings") or [],
            "filled_gap_frames": rep_data.get("filled_gap_frames") or [],
            "clipped_frames": (rep_data.get("mask_preview") or {}).get("clipped_frames") or [],
            "preview_size": (rep_data.get("mask_preview") or {}).get("preview_size") or "",
            "segments": [
                {
                    "index": s.get("index"),
                    "start_frame": s.get("start_frame"),
                    "end_frame": s.get("end_frame"),
                    "src_box_w": s.get("src_box_w"),
                    "src_box_h": s.get("src_box_h"),
                    "crop_w": s.get("crop_w"),
                    "crop_h": s.get("crop_h"),
                }
                for s in (rep_data.get("segments") or [])
            ],
        }

    runtime_refs = {
        "registry": registry,
        "store": store,
        "executor": executor,
    }
    return router, runtime_refs
