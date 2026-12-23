"""DAG validation, target branch slicing, canonical parameter resolution, and cache planning."""

from __future__ import annotations

from collections import deque
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from .contracts import (
    NodeSpec,
    PORT_CONTROLNET,
    PORT_DRAFT_BUNDLE,
    PORT_IMAGE,
    PORT_IMAGES,
    PORT_PROMPT,
    PORT_VIDEO,
    coerce_widget_value,
    parse_link_ref,
    ports_compatible,
    validate_graph_structure,
)
from .pack_helpers import sha256_file
from .registry import FlowRegistry, make_missing_node_spec


def _canonical_hash(obj: Any) -> str:
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _resolve_targets(graph: dict[str, Any], registry: FlowRegistry, explicit_targets: list[str] | None) -> list[str]:
    nodes = graph.get("nodes") or {}
    if explicit_targets:
        return [t for t in explicit_targets if t in nodes]
    graph_targets = graph.get("targets") or []
    if graph_targets:
        return [t for t in graph_targets if t in nodes]

    referenced_sources: set[str] = set()
    for node in nodes.values():
        for raw_link in (node.get("inputs") or {}).values():
            if not raw_link:
                continue
            links = raw_link if isinstance(raw_link, list) else [raw_link]
            for ref in links:
                try:
                    src_id, _ = parse_link_ref(ref)
                    referenced_sources.add(src_id)
                except ValueError:
                    pass

    leaves = [nid for nid in nodes if nid not in referenced_sources]
    if leaves:
        return leaves
    outputs = []
    for nid, node in nodes.items():
        spec = registry.get_node(str(node.get("type") or ""))
        if spec and spec.is_output:
            outputs.append(nid)
    return outputs or list(nodes.keys())


def _collect_ancestors(nodes: dict[str, Any], targets: list[str]) -> set[str]:
    visited: set[str] = set()
    stack = [t for t in targets if t in nodes]
    while stack:
        cur = stack.pop()
        if cur in visited:
            continue
        visited.add(cur)
        for raw_link in (nodes[cur].get("inputs") or {}).values():
            if not raw_link:
                continue
            links = raw_link if isinstance(raw_link, list) else [raw_link]
            for ref in links:
                try:
                    src_id, _ = parse_link_ref(ref)
                    if src_id in nodes and src_id not in visited:
                        stack.append(src_id)
                except ValueError:
                    pass
    return visited


def _fingerprint_model_list(models: list[Any]) -> list[str]:
    out: list[str] = []
    for raw in models or ():
        s = str(raw or "").strip()
        if not s:
            continue
        p = Path(s)
        try:
            if p.is_file():
                st = p.stat()
                out.append(f"{p.resolve()}|{st.st_size}|{st.st_mtime_ns}")
                continue
        except OSError:
            pass
        out.append(s)
    return out


def _verify_file_digest(path: Path, expected_sha: str, label: str) -> tuple[bool, str]:
    if not path.is_file():
        return False, f"Cached file missing ({label}): {path}"
    if expected_sha and sha256_file(path) != expected_sha:
        return False, f"Cached file checksum mismatch ({label}): {path}"
    return True, ""


def _verify_cached_outputs(
    node_type: str,
    outputs: dict[str, Any],
    *,
    spec: NodeSpec | None = None,
) -> tuple[bool, str]:
    """Ensure every declared cached output artifact still exists on disk with matching SHA-256."""
    if not isinstance(outputs, dict) or not outputs:
        return False, "No cached outputs recorded"

    out_ports = {p.name: p.type for p in spec.outputs} if spec is not None else {}
    for pname in out_ports:
        if pname not in outputs:
            return False, f"Cached output port missing: {pname}"

    for port_name, val in outputs.items():
        ptype = out_ports.get(port_name, "")
        if ptype in (PORT_VIDEO, PORT_IMAGE):
            if not isinstance(val, dict):
                return False, f"Cached media output ({port_name}) must be an object"
            if node_type == "media.compare" and val.get("layout") == "ui_only":
                for side in ("a", "b"):
                    side_val = val.get(side)
                    sp = side_val.get("path") or side_val.get("abs_path") if isinstance(side_val, dict) else ""
                    if not sp:
                        return False, f"Cached UI compare side '{side}' missing path"
                    ok, msg = _verify_file_digest(Path(sp), str(side_val.get("sha256") or ""), f"{port_name}.{side}")
                    if not ok:
                        return False, msg
                continue
            file_path = str(val.get("path") or val.get("abs_path") or "")
            if not file_path:
                return False, f"Cached media output ({port_name}) missing filesystem path"
            ok, msg = _verify_file_digest(Path(file_path), str(val.get("sha256") or ""), port_name)
            if not ok:
                return False, msg
        elif ptype == PORT_DRAFT_BUNDLE:
            from .pack_helpers import read_bundle_info

            if not isinstance(val, dict) or not val.get("bundle_path"):
                return False, "Cached DraftBundle missing bundle_path"
            bp = Path(str(val["bundle_path"]))
            if not bp.is_dir():
                return False, f"Cached bundle missing: {bp}"
            info = read_bundle_info(bp, skip_hash=False)
            if not info.get("has_manifest") or info.get("manifest_error"):
                return False, str(info.get("manifest_error") or f"Cached bundle missing workflow.json in {bp}")
            if not info.get("draft_mp4") or not Path(info["draft_mp4"]).is_file():
                return False, f"Cached draft.mp4 missing in {bp}"
            if not info.get("latent_available"):
                return False, f"Cached latent draft.safetensors was discarded in {bp}"
            if info.get("latent_sha_mismatch"):
                return False, f"Cached latent checksum mismatch against workflow.json in {bp}"
            lat_sha = str(val.get("latent_sha256") or "")
            if lat_sha and info.get("latent_sha256") != lat_sha:
                return False, f"Cached latent checksum mismatch in {bp}"
            require_prompt = (
                node_type == "h3.draft"
                or bool(val.get("prompt_file"))
                or bool(val.get("prompt_sha256"))
                or bool((info.get("manifest") or {}).get("prompt_sha256"))
                or (bp / "inputs").is_dir()
            )
            if require_prompt and not info.get("prompt_file"):
                return False, f"Cached prompt.txt missing in {bp}"
            if info.get("prompt_sha_mismatch"):
                return False, f"Cached prompt checksum mismatch in {bp}"
            p_sha = str(val.get("prompt_sha256") or "")
            if p_sha and info.get("prompt_sha256") != p_sha:
                return False, f"Cached prompt checksum mismatch against record in {bp}"
            if info.get("missing_refs"):
                return False, f"Cached bundle refs missing/mismatch in {bp}"
            cached_ref_hashes = val.get("ref_hashes")
            live_ref_hashes = info.get("ref_hashes") or []
            if isinstance(cached_ref_hashes, list):
                if [
                    (str(x.get("file") or ""), str(x.get("sha256") or ""))
                    for x in cached_ref_hashes if isinstance(x, dict)
                ] != [
                    (str(x.get("file") or ""), str(x.get("sha256") or ""))
                    for x in live_ref_hashes if isinstance(x, dict)
                ]:
                    return False, f"Cached ordered reference hashes mismatch in {bp}"
            elif isinstance(val.get("refs"), list):
                if [Path(str(x)).name for x in val["refs"]] != [Path(str(x)).name for x in (info.get("refs") or [])]:
                    return False, f"Cached ordered reference list mismatch in {bp}"
        elif ptype == PORT_IMAGES:
            if not isinstance(val, list):
                return False, f"Cached image list ({port_name}) must be a list"
            for idx, item in enumerate(val):
                p = str(item.get("abs_path") or item.get("path") or "") if isinstance(item, dict) else ""
                if not p:
                    return False, f"Cached image item #{idx + 1} missing path"
                ok, msg = _verify_file_digest(Path(p), str(item.get("sha256") or ""), f"{port_name}[{idx}]")
                if not ok:
                    return False, msg
        elif ptype == PORT_CONTROLNET:
            if not isinstance(val, dict):
                return False, f"Cached ControlNet output ({port_name}) must be an object"
            mp = str(val.get("model_path") or "")
            if not mp:
                return False, f"Cached ControlNet ({port_name}) missing model_path"
            ok, msg = _verify_file_digest(Path(mp), str(val.get("model_sha256") or ""), f"{port_name}.model")
            if not ok:
                return False, msg
            sp = str(val.get("media_path") or "")
            if sp:
                ok, msg = _verify_file_digest(Path(sp), str(val.get("media_sha256") or ""), f"{port_name}.media")
                if not ok:
                    return False, msg
        elif ptype == PORT_PROMPT:
            if isinstance(val, dict) and val.get("path"):
                ok, msg = _verify_file_digest(Path(str(val["path"])), str(val.get("file_sha256") or ""), port_name)
                if not ok:
                    return False, msg
        elif isinstance(val, dict):
            bundle_path = val.get("bundle_path")
            if bundle_path:
                bp = Path(str(bundle_path))
                if not bp.is_dir():
                    return False, f"Cached bundle missing: {bp}"
                if not (bp / "draft.mp4").is_file():
                    return False, f"Cached draft.mp4 missing in {bp}"
                lat = bp / "draft.safetensors"
                if not lat.is_file():
                    return False, f"Cached latent draft.safetensors was discarded in {bp}"
                lat_sha = str(val.get("latent_sha256") or "")
                if lat_sha and sha256_file(lat) != lat_sha:
                    return False, f"Cached latent checksum mismatch in {bp}"
            file_path = str(val.get("path") or val.get("abs_path") or "")
            if val.get("url") and not file_path and not bundle_path and not (val.get("layout") == "ui_only"):
                return False, f"Cached output ({port_name}) has URL without backing file path"
            if file_path:
                ok, msg = _verify_file_digest(Path(file_path), str(val.get("sha256") or ""), port_name)
                if not ok:
                    return False, msg
        elif isinstance(val, list):
            for idx, item in enumerate(val):
                if isinstance(item, dict):
                    p = str(item.get("abs_path") or item.get("path") or "")
                    if not p:
                        return False, f"Cached list item #{idx + 1} missing path"
                    ok, msg = _verify_file_digest(Path(p), str(item.get("sha256") or ""), f"{port_name}[{idx}]")
                    if not ok:
                        return False, msg
    return True, ""


def compile_graph(
    graph: dict[str, Any],
    registry: FlowRegistry,
    *,
    targets: list[str] | None = None,
    force_nodes: set[str] | list[str] | None = None,
    session_dir: Path | None = None,
    store: Any = None,
    runtime_ctx: dict[str, Any] | None = None,
    scope: str = "targets",
    fast_preview: bool = False,
) -> dict[str, Any]:
    """Validate graph, compute topological branch slice, resolve settings, and determine cache hits."""
    errors: list[str] = validate_graph_structure(graph)
    node_errors: dict[str, list[str]] = {}
    if errors:
        return {
            "ok": False,
            "errors": errors,
            "node_errors": node_errors,
            "targets": [],
            "order": [],
            "nodes": {},
        }
    nodes = graph["nodes"]

    chosen_targets = _resolve_targets(graph, registry, targets)
    target_active = _collect_ancestors(nodes, chosen_targets)
    if nodes and not chosen_targets:
        errors.append("Graph has no executable targets")
    active_ids = set(nodes.keys()) if scope == "all" else target_active

    def add_err(nid: str, msg: str) -> None:
        if nid and nid in target_active:
            errors.append(f"[{nid}] {msg}")
        elif not nid:
            errors.append(msg)
        if nid:
            node_errors.setdefault(nid, []).append(msg)
    forced = set(force_nodes or ())

    resolved_specs: dict[str, NodeSpec] = {}
    for nid in active_ids:
        node = nodes[nid]
        ntype = str(node.get("type") or "")
        nver = int(node.get("version") or 1)
        spec = registry.get_node(ntype, nver)
        if spec is None:
            spec = make_missing_node_spec(ntype, nver, reason=f"Узел '{ntype}' не установлен (пак удалён).")
        resolved_specs[nid] = spec
        if not spec.available:
            add_err(nid, spec.unavailable_reason)
        elif spec.version != nver:
            add_err(nid, f"Version mismatch: graph expects v{nver}, installed is v{spec.version}")

    # Edge verification & topological sort across active_ids
    deps: dict[str, set[str]] = {nid: set() for nid in active_ids}
    rev_deps: dict[str, set[str]] = {nid: set() for nid in active_ids}
    edge_links: dict[str, dict[str, list[tuple[str, str]]]] = {nid: {} for nid in active_ids}

    for nid in active_ids:
        node = nodes[nid]
        in_spec_map = resolved_specs[nid].input_map()
        raw_inputs = node.get("inputs") or {}

        for port_name, port_spec in in_spec_map.items():
            raw_link = raw_inputs.get(port_name)
            if not raw_link:
                if port_spec.required:
                    add_err(nid, f"Missing required input port '{port_name}' ({port_spec.type})")
                continue
            refs = raw_link if isinstance(raw_link, list) else [raw_link]
            if len(refs) > 1 and not port_spec.multiple:
                add_err(nid, f"Input port '{port_name}' accepts only one connection")
            for ref in refs:
                try:
                    src_id, src_port = parse_link_ref(ref)
                except ValueError as exc:
                    add_err(nid, str(exc))
                    continue
                if src_id not in active_ids:
                    add_err(nid, f"Upstream node '{src_id}' missing")
                    continue
                src_spec = resolved_specs[src_id]
                out_map = src_spec.output_map()
                if src_port not in out_map:
                    add_err(nid, f"Upstream '{src_id}' has no output port '{src_port}'")
                    continue
                out_port = out_map[src_port]
                if not ports_compatible(out_port.type, port_spec):
                    add_err(nid, f"Incompatible port type: {src_id}.{src_port} ({out_port.type}) -> {nid}.{port_name} ({port_spec.type})")
                    continue
                deps[nid].add(src_id)
                rev_deps[src_id].add(nid)
                edge_links[nid].setdefault(port_name, []).append((src_id, src_port))

        for extra_port in raw_inputs:
            if extra_port not in in_spec_map and resolved_specs[nid].available:
                add_err(nid, f"Unknown input port '{extra_port}'")

    in_deg = {nid: len(deps[nid]) for nid in active_ids}
    q = deque(sorted(nid for nid, deg in in_deg.items() if deg == 0))
    order: list[str] = []
    while q:
        cur = q.popleft()
        order.append(cur)
        for nxt in sorted(rev_deps[cur]):
            in_deg[nxt] -= 1
            if in_deg[nxt] == 0:
                q.append(nxt)

    if len(order) != len(active_ids):
        errors.append("Cycle detected in workflow graph")

    # Coerce params, compile effective node configs, and plan cache reuse
    node_plans: dict[str, dict[str, Any]] = {}
    upstream_key_outputs: dict[str, dict[str, Any]] = {}
    base_rt = dict(runtime_ctx or {})
    if fast_preview:
        base_rt["fast_preview"] = True
    ctx = {
        "session_dir": str(session_dir) if session_dir else "",
        "runtime": base_rt,
        "fast_preview": bool(fast_preview or base_rt.get("fast_preview")),
    }

    if len(order) == len(active_ids):
        for nid in order:
            node = nodes[nid]
            spec = resolved_specs[nid]
            raw_params = node.get("params") or {}
            coerced_params: dict[str, Any] = {}
            for w in spec.widgets:
                try:
                    coerced_params[w.name] = coerce_widget_value(w, raw_params.get(w.name, w.default))
                except ValueError as exc:
                    add_err(nid, str(exc))
                    coerced_params[w.name] = w.default
            for k, v in raw_params.items():
                if k not in coerced_params:
                    coerced_params[k] = v

            resolved_inputs: dict[str, Any] = {}
            input_fingerprints: dict[str, Any] = {}
            in_spec_map = spec.input_map()
            for port_name, links in edge_links[nid].items():
                vals = []
                keys = []
                for src_id, src_port in links:
                    src_plan = node_plans.get(src_id, {})
                    src_compiled_out = (src_plan.get("compiled") or {}).get("outputs_preview", {})
                    vals.append(src_compiled_out.get(src_port))
                    keys.append(f"{src_plan.get('cache_key', '')}:{src_port}")
                if in_spec_map[port_name].multiple:
                    resolved_inputs[port_name] = vals
                    input_fingerprints[port_name] = keys
                else:
                    resolved_inputs[port_name] = vals[0] if vals else None
                    input_fingerprints[port_name] = keys[0] if keys else None

            node_ctx = {
                **ctx,
                "raw_params": raw_params,
                "node_id": nid,
                "downstream_types": sorted({resolved_specs[d].type_id for d in rev_deps.get(nid, ()) if d in resolved_specs}),
            }
            compiled_info: dict[str, Any] = {"effective": dict(coerced_params), "models": [], "worker_fingerprint": ""}
            if spec.available and spec.compile is not None:
                try:
                    compiled_info = spec.compile(coerced_params, resolved_inputs, node_ctx) or compiled_info
                except Exception as exc:
                    add_err(nid, str(exc))

            for c_err in compiled_info.get("errors") or ():
                add_err(nid, str(c_err))

            if spec.cache_key is not None and spec.available:
                try:
                    custom_ck = spec.cache_key(coerced_params, resolved_inputs, compiled_info, node_ctx)
                    ckey = _canonical_hash(custom_ck) if not isinstance(custom_ck, str) else custom_ck
                except Exception as exc:
                    add_err(nid, f"cache_key failed: {exc}")
                    ckey = _canonical_hash({"nid": nid, "err": str(exc)})
            else:
                ckey = _canonical_hash({
                    "type": spec.type_id,
                    "version": spec.version,
                    "effective": compiled_info.get("effective", coerced_params),
                    "inputs": input_fingerprints,
                    "worker": compiled_info.get("worker_fingerprint", ""),
                    "models": _fingerprint_model_list(compiled_info.get("models", [])),
                })

            action = "execute"
            reused_from = None
            cached_outputs = None
            upstream_forced = any(node_plans.get(dep_id, {}).get("action") == "execute" for dep_id in deps[nid])

            if store is not None and nid not in forced and not upstream_forced and spec.available and compiled_info.get("cacheable", True):
                cached = store.get_cache_entry(ckey)
                if cached is not None:
                    if ctx["fast_preview"]:
                        valid_cache, reason = (True, "")
                    else:
                        valid_cache, reason = _verify_cached_outputs(spec.type_id, cached.get("outputs") or {}, spec=spec)
                    if valid_cache:
                        action = "cached"
                        reused_from = cached.get("run_id")
                        cached_outputs = cached.get("outputs")
                    elif "discarded" in reason:
                        # Only report if an explicit cached bundle node lost its latent; fresh re-run can regenerate if not load-only.
                        if spec.type_id == "input.load_draft_bundle":
                            add_err(nid, reason)

            raw_feats = compiled_info.get("features")
            feats_list = list(raw_feats.values()) if isinstance(raw_feats, dict) else list(raw_feats or ())
            node_plans[nid] = {
                "node_id": nid,
                "type_id": spec.type_id,
                "version": spec.version,
                "title": spec.title,
                "resource": spec.resource,
                "is_output": spec.is_output,
                "in_targets": nid in target_active,
                "params": coerced_params,
                "inputs": edge_links[nid],
                "compiled": compiled_info,
                "effective": compiled_info.get("effective", coerced_params),
                "features": feats_list,
                "warnings": list(compiled_info.get("warnings") or ()),
                "models": compiled_info.get("models", []),
                "cache_key": ckey,
                "action": action,
                "reused_from": reused_from,
                "cached_outputs": cached_outputs,
            }
            upstream_key_outputs[nid] = compiled_info

    return {
        "ok": not errors,
        "errors": errors,
        "node_errors": node_errors,
        "targets": chosen_targets,
        "order": [n for n in order if n in target_active],
        "all_order": order,
        "nodes": node_plans,
    }
