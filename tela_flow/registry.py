"""Drop-in modular node pack discovery, hot-reload, enable/disable state, and placeholders."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import threading
from typing import Any

from .contracts import NodeSpec, PackManifest, PortSpec, PORT_ANY, WidgetSpec
from .sessions import get_cache_root


BUILTIN_PACKS_DIR = Path(__file__).resolve().parent / "packs"


def get_external_packs_dir() -> Path:
    return Path(os.getenv("TELA_FLOW_EXTERNAL_PACKS") or r"V:\Tela_Models\flow_packs")


def _packs_state_path() -> Path:
    return get_cache_root() / "packs.json"


def _load_pack_module(pack_file: Path, module_key: str) -> PackManifest:
    digest = hashlib.sha256(str(pack_file).encode("utf-8")).hexdigest()[:8]
    mod_name = f"tela_flow_pack_{module_key}_{digest}"
    spec = importlib.util.spec_from_file_location(mod_name, str(pack_file), submodule_search_locations=[str(pack_file.parent)])
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not create import spec for {pack_file}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    if hasattr(module, "PACK"):
        pack = getattr(module, "PACK")
    elif hasattr(module, "get_pack"):
        pack = module.get_pack()
    else:
        raise AttributeError(f"{pack_file} must expose PACK or get_pack()")
    if not isinstance(pack, PackManifest):
        raise TypeError(f"{pack_file} PACK must be a PackManifest instance, got {type(pack).__name__}")
    return pack


def make_missing_node_spec(type_id: str, version: int, *, pack_id: str = "missing", reason: str = "") -> NodeSpec:
    """Create a read-only placeholder spec so graphs referencing removed/disabled packs still open cleanly."""
    return NodeSpec(
        type_id=type_id,
        version=version,
        pack_id=pack_id,
        title=f"{type_id} (недоступен)",
        category="Unavailable",
        description=reason or "Модуль или пак этого блока отключён или удалён.",
        inputs=(PortSpec("in", PORT_ANY, "Вход"),),
        outputs=(PortSpec("out", PORT_ANY, "Выход"),),
        widgets=(WidgetSpec("info", "readonly_info", "Статус", default=reason, section="basic"),),
        resource="cpu",
        available=False,
        unavailable_reason=reason or f"Node {type_id} v{version} is unavailable",
    )


class FlowRegistry:
    """Discovers drop-in packs from `tela_flow/packs/*` and `V:\\Tela_Models\\flow_packs/*`."""

    def __init__(self, *, extra_pack_dirs: list[Path] | None = None) -> None:
        self._lock = threading.RLock()
        self._extra_dirs = list(extra_pack_dirs or [])
        self._packs: dict[str, PackManifest] = {}
        self._pack_errors: dict[str, PackManifest] = {}
        self._load_errors: dict[str, str] = {}
        self._nodes: dict[str, NodeSpec] = {}
        self._enabled: dict[str, bool] = {}
        self.reload()

    def _read_enabled_state(self) -> dict[str, bool]:
        p = _packs_state_path()
        if not p.is_file():
            return {}
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
            raw = doc.get("enabled") if isinstance(doc, dict) else None
            return {str(k): bool(v) for k, v in (raw or {}).items()}
        except (OSError, json.JSONDecodeError):
            return {}

    def _write_enabled_state(self) -> None:
        p = _packs_state_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"enabled": self._enabled}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, p)

    def reload(self) -> None:
        with self._lock:
            saved_enabled = self._read_enabled_state()
            packs: dict[str, PackManifest] = {}
            pack_errors: dict[str, str] = {}
            broken_manifests: dict[str, PackManifest] = {}
            nodes: dict[str, NodeSpec] = {}

            roots: list[tuple[str, Path]] = [("builtin", BUILTIN_PACKS_DIR)]
            ext_dir = get_external_packs_dir()
            if ext_dir.is_dir():
                roots.append(("external", ext_dir))
            for d in self._extra_dirs:
                if Path(d).is_dir():
                    roots.append(("external", Path(d)))

            for source_kind, base_dir in roots:
                if not base_dir.is_dir():
                    continue
                for sub in sorted(base_dir.iterdir(), key=lambda p: p.name):
                    pack_file = sub / "pack.py"
                    if not sub.is_dir() or sub.name.startswith("_") or not pack_file.is_file():
                        continue
                    try:
                        manifest = _load_pack_module(pack_file, sub.name)
                        manifest = PackManifest(
                            pack_id=manifest.pack_id,
                            name=manifest.name,
                            version=manifest.version,
                            description=manifest.description,
                            nodes=manifest.nodes,
                            health_check=manifest.health_check,
                            source=source_kind,
                            origin_path=str(pack_file),
                        )
                        packs[manifest.pack_id] = manifest
                        saved_enabled.setdefault(manifest.pack_id, True)
                        if saved_enabled.get(manifest.pack_id, True):
                            for node in manifest.nodes:
                                if node.type_id in nodes:
                                    raise ValueError(f"Duplicate node type_id {node.type_id!r} in pack {manifest.pack_id}")
                                nodes[node.type_id] = node
                    except Exception as exc:
                        pid = sub.name
                        pack_errors[pid] = str(exc)
                        broken_manifests[pid] = PackManifest(
                            pack_id=pid,
                            name=pid,
                            version="0.0.0",
                            description="Ошибка загрузки пака",
                            nodes=(),
                            source=source_kind,
                            origin_path=str(pack_file),
                        )
                        saved_enabled.setdefault(pid, True)

            self._packs = packs
            self._pack_errors = broken_manifests
            self._load_errors = pack_errors
            self._nodes = nodes
            self._enabled = saved_enabled

    def is_pack_enabled(self, pack_id: str) -> bool:
        with self._lock:
            return self._enabled.get(pack_id, True)

    def set_pack_enabled(self, pack_id: str, enabled: bool) -> dict[str, Any]:
        with self._lock:
            if pack_id not in self._packs and pack_id not in self._pack_errors:
                raise KeyError(f"Unknown pack: {pack_id}")
            self._enabled[pack_id] = bool(enabled)
            self._write_enabled_state()
        self.reload()
        return self.get_pack_info(pack_id)

    def get_pack_info(self, pack_id: str) -> dict[str, Any]:
        with self._lock:
            if pack_id in self._packs:
                return self._packs[pack_id].to_public_dict(enabled=self._enabled.get(pack_id, True))
            if pack_id in self._pack_errors:
                return self._pack_errors[pack_id].to_public_dict(
                    enabled=self._enabled.get(pack_id, True),
                    load_error=self._load_errors.get(pack_id, ""),
                )
            raise KeyError(f"Unknown pack: {pack_id}")

    def list_packs(self) -> list[dict[str, Any]]:
        with self._lock:
            out: list[dict[str, Any]] = []
            for pid in sorted(self._packs.keys() | self._pack_errors.keys()):
                out.append(self.get_pack_info(pid))
            return out

    def list_nodes(self) -> list[dict[str, Any]]:
        with self._lock:
            return [self._nodes[k].to_public_dict() for k in sorted(self._nodes.keys())]

    def get_node(self, type_id: str, version: int | None = None) -> NodeSpec | None:
        with self._lock:
            spec = self._nodes.get(type_id)
            if spec is not None:
                return spec
            # Check if the node exists inside a disabled pack so we return an informative placeholder.
            for pid, manifest in self._packs.items():
                if not self._enabled.get(pid, True):
                    for candidate in manifest.nodes:
                        if candidate.type_id == type_id:
                            return make_missing_node_spec(
                                type_id,
                                version or candidate.version,
                                pack_id=pid,
                                reason=f"Пак '{manifest.name}' ({pid}) сейчас выключен в Менеджере паков.",
                            )
            return None
