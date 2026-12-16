"""Pure-stdlib contracts, schemas, ports, widgets, and node/pack specs for Tela Flow."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import math
import re
from typing import Any, Callable


GRAPH_SCHEMA = "tela.flow.graph/1"
RUN_SCHEMA = "tela.flow.run/1"
MP4_META_FORMAT = "tela.flow.mp4/1"
SESSION_SCHEMA = "tela.flow.session/1"

PORT_PROMPT = "PROMPT"
PORT_IMAGES = "IMAGES"
PORT_IMAGE = "IMAGE"
PORT_VIDEOS = "VIDEOS"
PORT_DRAFT_BUNDLE = "DRAFT_BUNDLE"
PORT_VIDEO = "VIDEO"
PORT_AUDIO = "AUDIO"
PORT_CONTROLNET = "CONTROLNET"
PORT_ENGINE_CFG = "ENGINE_CONFIG"
PORT_SAMPLER_CFG = "SAMPLER_CONFIG"
PORT_ADAPTERS = "ADAPTER_STACK"
PORT_INPAINT = "INPAINT_CONFIG"
PORT_REFMOD = "REFMOD"
PORT_EXPERT = "ENGINE_OPTIONS"
PORT_ANY = "ANY"

PORT_COLORS: dict[str, str] = {
    PORT_PROMPT: "#f59e0b",
    PORT_IMAGES: "#38bdf8",
    PORT_IMAGE: "#0ea5e9",
    PORT_VIDEOS: "#10b981",
    PORT_DRAFT_BUNDLE: "#a855f7",
    PORT_VIDEO: "#22c55e",
    PORT_AUDIO: "#ec4899",
    PORT_CONTROLNET: "#06b6d4",
    PORT_ENGINE_CFG: "#6366f1",
    PORT_SAMPLER_CFG: "#f97316",
    PORT_ADAPTERS: "#d946ef",
    PORT_INPAINT: "#db2777",
    PORT_REFMOD: "#14b8a6",
    PORT_EXPERT: "#64748b",
    PORT_ANY: "#94a3b8",
}

WIDGET_KINDS = frozenset({
    "text",
    "multiline",
    "int",
    "float",
    "slider",
    "seed",
    "bool",
    "select",
    "model_select",
    "size_picker",
    "file",
    "file_list",
    "readonly_info",
})

NODE_STATES = frozenset({
    "queued",
    "pending",
    "running",
    "cached",
    "completed",
    "failed",
    "canceled",
    "blocked",
    "skipped",
})

TERMINAL_RUN_STATES = frozenset({"completed", "failed", "canceled"})

_INT_SEED_RE = re.compile(r"^-?\d+$")
_NODE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def normalize_seed_str(value: Any, default: str = "24107") -> str:
    """Keep seeds as decimal strings to preserve full signed 64-bit precision across JS and Python."""
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        raise ValueError("Seed must be an integer or decimal string")
    if isinstance(value, int):
        if not -1 <= value < 2**63:
            raise ValueError(f"Seed out of signed 64-bit range: {value}")
        return str(value)
    text = str(value).strip()
    if not text:
        return default
    if not _INT_SEED_RE.match(text):
        raise ValueError(f"Invalid seed format: {value!r}")
    num = int(text)
    if not -1 <= num < 2**63:
        raise ValueError(f"Seed out of signed 64-bit range: {num}")
    return str(num)


@dataclass(frozen=True)
class PortSpec:
    name: str
    type: str
    label: str = ""
    required: bool = False
    multiple: bool = False
    accepts: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "type": self.type,
            "label": self.label or self.name,
            "required": self.required,
            "multiple": self.multiple,
            "accepts": list(self.accepts),
            "color": PORT_COLORS.get(self.type, PORT_COLORS[PORT_ANY]),
        }


def ports_compatible(output_type: str, input_spec: PortSpec) -> bool:
    """Check whether an output port type can feed an input socket."""
    if input_spec.type == PORT_ANY or output_type == PORT_ANY:
        return True
    if output_type == input_spec.type:
        return True
    return output_type in input_spec.accepts


@dataclass(frozen=True)
class WidgetSpec:
    name: str
    kind: str
    label: str = ""
    default: Any = None
    options: tuple[Any, ...] = ()
    min: float | None = None
    max: float | None = None
    step: float | None = None
    placeholder: str = ""
    help: str = ""
    section: str = "basic"
    accept: str = ""
    model_kind: str = ""
    media_kind: str = ""
    upload_role: str = "ref"
    max_items: int = 0
    allow_crop: bool = False
    allow_prompt_only: bool = False
    allow_ref_size: bool = False

    def __post_init__(self) -> None:
        if self.kind not in WIDGET_KINDS:
            raise ValueError(f"Unsupported widget kind: {self.kind}")

    def to_dict(self) -> dict[str, Any]:
        opts: list[dict[str, Any]] = []
        for item in self.options:
            if isinstance(item, dict):
                opts.append({"value": item["value"], "label": str(item.get("label", item["value"]))})
            else:
                opts.append({"value": item, "label": str(item)})
        return {
            "name": self.name,
            "kind": self.kind,
            "label": self.label or self.name,
            "default": self.default,
            "options": opts,
            "min": self.min,
            "max": self.max,
            "step": self.step,
            "placeholder": self.placeholder,
            "help": self.help,
            "section": self.section,
            "accept": self.accept,
            "model_kind": self.model_kind,
            "media_kind": self.media_kind,
            "upload_role": self.upload_role,
            "max_items": self.max_items,
            "allow_crop": self.allow_crop,
            "allow_prompt_only": self.allow_prompt_only,
            "allow_ref_size": self.allow_ref_size,
        }


@dataclass(frozen=True)
class NodeSpec:
    type_id: str
    version: int
    pack_id: str
    title: str
    category: str
    description: str = ""
    inputs: tuple[PortSpec, ...] = ()
    outputs: tuple[PortSpec, ...] = ()
    widgets: tuple[WidgetSpec, ...] = ()
    resource: str = "cpu"
    is_output: bool = False
    color: str = "#334155"
    compile: Callable[..., dict[str, Any]] | None = None
    execute: Callable[..., dict[str, Any]] | None = None
    cache_key: Callable[..., Any] | None = None
    available: bool = True
    unavailable_reason: str = ""

    def input_map(self) -> dict[str, PortSpec]:
        return {p.name: p for p in self.inputs}

    def output_map(self) -> dict[str, PortSpec]:
        return {p.name: p for p in self.outputs}

    def default_params(self) -> dict[str, Any]:
        return {w.name: w.default for w in self.widgets}

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "type_id": self.type_id,
            "version": self.version,
            "pack_id": self.pack_id,
            "title": self.title,
            "category": self.category,
            "description": self.description,
            "inputs": [p.to_dict() for p in self.inputs],
            "outputs": [p.to_dict() for p in self.outputs],
            "widgets": [w.to_dict() for w in self.widgets],
            "resource": self.resource,
            "is_output": self.is_output,
            "color": self.color,
            "available": self.available,
            "unavailable_reason": self.unavailable_reason,
            "defaults": self.default_params(),
        }


@dataclass(frozen=True)
class PackManifest:
    pack_id: str
    name: str
    version: str
    description: str
    nodes: tuple[NodeSpec, ...]
    health_check: Callable[[], dict[str, Any]] | None = None
    source: str = "builtin"
    origin_path: str = ""

    def to_public_dict(self, *, enabled: bool = True, load_error: str = "") -> dict[str, Any]:
        health: dict[str, Any] = {"ok": True, "missing": [], "notes": []}
        if load_error:
            health = {"ok": False, "missing": [], "notes": [load_error]}
        elif self.health_check is not None:
            try:
                raw = self.health_check() or {}
                health = {
                    "ok": bool(raw.get("ok", True)),
                    "missing": list(raw.get("missing") or []),
                    "notes": list(raw.get("notes") or []),
                }
            except Exception as exc:  # pragma: no cover - defensive
                health = {"ok": False, "missing": [], "notes": [f"health_check error: {exc}"]}
        return {
            "pack_id": self.pack_id,
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "enabled": enabled,
            "source": self.source,
            "origin_path": self.origin_path,
            "health": health,
            "node_types": [n.type_id for n in self.nodes],
            "load_error": load_error,
        }


@dataclass
class SessionInfo:
    session_id: str
    date: str
    seq: int
    slug: str
    title: str
    path: str
    created_at: str
    updated_at: str
    status: str = "active"
    unpinned_latent_bytes: int = 0
    pinned_latent_bytes: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def parse_link_ref(raw: Any) -> tuple[str, str]:
    """Parse `'node_id.output_port'` connection string."""
    if not isinstance(raw, str) or "." not in raw:
        raise ValueError(f"Expected 'node_id.output_port' link reference, got {raw!r}")
    node_id, port = raw.split(".", 1)
    if not node_id or not port:
        raise ValueError(f"Invalid empty node/port in link reference: {raw!r}")
    return node_id, port


def coerce_widget_value(spec: WidgetSpec, raw: Any) -> Any:
    """Validate and coerce a raw JSON parameter value according to a WidgetSpec."""
    if spec.kind in ("text", "multiline", "file", "model_select"):
        return "" if raw is None else str(raw)
    if spec.kind == "size_picker":
        return str(spec.default if raw is None or raw == "" else raw)
    if spec.kind == "file_list":
        if raw is None:
            return []
        if not isinstance(raw, list):
            raise ValueError(f"{spec.name} must be a list of files")
        return [item if isinstance(item, dict) else str(item) for item in raw if item]
    if spec.kind == "seed":
        return normalize_seed_str(raw, str(spec.default or "24107"))
    if spec.kind == "bool":
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, str):
            low = raw.strip().lower()
            if low in ("true", "1", "yes", "on"):
                return True
            if low in ("false", "0", "no", "off", ""):
                return False
        return bool(raw)
    if spec.kind == "int":
        if isinstance(raw, bool):
            raise ValueError(f"{spec.name} must be an integer, got boolean")
        try:
            val = int(spec.default if raw is None or raw == "" else raw)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"{spec.name} must be an integer, got {raw!r}") from exc
        if spec.min is not None and val < int(spec.min):
            raise ValueError(f"{spec.name} must be >= {int(spec.min)}, got {val}")
        if spec.max is not None and val > int(spec.max):
            raise ValueError(f"{spec.name} must be <= {int(spec.max)}, got {val}")
        return val
    if spec.kind in ("float", "slider"):
        if isinstance(raw, bool):
            raise ValueError(f"{spec.name} must be a number, got boolean")
        try:
            val = float(spec.default if raw is None or raw == "" else raw)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"{spec.name} must be a number, got {raw!r}") from exc
        if val != val or val in (float("inf"), float("-inf")):
            raise ValueError(f"{spec.name} must be finite, got {raw!r}")
        if spec.min is not None and val < float(spec.min):
            raise ValueError(f"{spec.name} must be >= {spec.min}, got {val}")
        if spec.max is not None and val > float(spec.max):
            raise ValueError(f"{spec.name} must be <= {spec.max}, got {val}")
        return val
    if spec.kind == "select":
        val = spec.default if raw is None else raw
        allowed = [item["value"] if isinstance(item, dict) else item for item in spec.options]
        if allowed and val not in allowed:
            raise ValueError(f"{spec.name} must be one of {allowed}, got {val!r}")
        return val
    return raw


def validate_graph_structure(graph: dict[str, Any]) -> list[str]:
    """Validate structural integrity of a serialized graph document."""
    errors: list[str] = []
    if not isinstance(graph, dict):
        return ["Graph must be a JSON object"]
    schema = graph.get("schema")
    if schema != GRAPH_SCHEMA:
        errors.append(f"Unsupported graph schema: {schema!r} (expected {GRAPH_SCHEMA!r})")
    rev = graph.get("revision")
    if rev is not None and (type(rev) is not int or rev < 0):
        errors.append(f"Graph 'revision' must be a non-negative integer, got {rev!r}")
    nodes = graph.get("nodes")
    if not isinstance(nodes, dict):
        errors.append("Graph 'nodes' must be a mapping of node_id -> node object")
        return errors
    for node_id, node in nodes.items():
        if not isinstance(node_id, str) or not _NODE_ID_RE.match(node_id):
            errors.append(f"Invalid node_id {node_id!r} (1..64 chars of [A-Za-z0-9_-] required)")
            continue
        if not isinstance(node, dict):
            errors.append(f"Node {node_id!r} must be an object")
            continue
        for req_key in ("type", "version", "xy", "params", "inputs"):
            if req_key not in node:
                errors.append(f"Node {node_id!r} missing required field {req_key!r}")
        if "type" in node and (not isinstance(node["type"], str) or not node["type"].strip()):
            errors.append(f"Node {node_id!r} 'type' must be a non-empty string")
        if "version" in node and type(node["version"]) is not int:
            errors.append(f"Node {node_id!r} 'version' must be an integer")
        xy = node.get("xy")
        if not (
            isinstance(xy, (list, tuple))
            and len(xy) == 2
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)) for v in xy)
        ):
            errors.append(f"Node {node_id!r} 'xy' must be finite [x, y]")
        if "size" in node and node["size"] is not None:
            sz = node.get("size")
            if not (
                isinstance(sz, (list, tuple))
                and len(sz) == 2
                and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)) for v in sz)
            ):
                errors.append(f"Node {node_id!r} 'size' must be finite [width, height]")
            elif not (220 <= float(sz[0]) <= 2400 and 120 <= float(sz[1]) <= 2400):
                errors.append(f"Node {node_id!r} 'size' dimensions out of range [220..2400, 120..2400]")
        if not isinstance(node.get("params"), dict):
            errors.append(f"Node {node_id!r} 'params' must be an object")
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            errors.append(f"Node {node_id!r} 'inputs' must be an object")
        else:
            for port_name, link_raw in inputs.items():
                if link_raw is None or link_raw == "":
                    continue
                if isinstance(link_raw, list):
                    refs = link_raw
                else:
                    refs = [link_raw]
                for ref in refs:
                    try:
                        src_id, _ = parse_link_ref(ref)
                    except ValueError as exc:
                        errors.append(f"Node {node_id!r} input {port_name!r}: {exc}")
                        continue
                    if src_id not in nodes:
                        errors.append(f"Node {node_id!r} input {port_name!r} references missing node {src_id!r}")
    targets = graph.get("targets")
    if targets is not None:
        if not isinstance(targets, list) or any(not isinstance(t, str) or t not in nodes for t in targets):
            errors.append("Graph 'targets' must be a list of existing node IDs")
    return errors
