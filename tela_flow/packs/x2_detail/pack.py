"""X2 Detail VAE / HyperVAE preview decoder pack (`h3.x2_detail`)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from tela_flow.catalog import resolve_catalog_model
from tela_flow.contracts import (
    NodeSpec,
    PORT_DRAFT_BUNDLE,
    PORT_VIDEO,
    PackManifest,
    PortSpec,
    WidgetSpec,
)
from tela_flow.pack_helpers import (
    BIN_DIR,
    ROOT,
    ensure_tools_on_path,
    resolve_base_models_root,
    resolve_v_models_root,
    sha256_file,
    unique_target_path,
)
from tela_flow.status import make_feature


ensure_tools_on_path()
import h3_regenerate_workflow as wf  # noqa: E402


def _resolve_x2_assets(vae_override: str = "auto") -> tuple[Path | None, dict[str, Any] | None, Path, Path, list[str]]:
    errs: list[str] = []
    roots = [resolve_v_models_root(), resolve_base_models_root()]
    meta: dict[str, Any] | None = None
    vae: Path | None = None
    override = (vae_override or "auto").strip()
    if override and override.lower() not in ("auto", "native"):
        vae, meta, m_err = resolve_catalog_model(override, "x2_vae", allow_auto=False, allow_none=False)
        if m_err:
            errs.append(m_err)
        elif meta and not meta.get("compatible", True):
            errs.append(str(meta.get("reason") or "Выбранный VAE несовместим с PyTorch X2 воркером"))
    else:
        vae = wf.x2_model(roots)
    x2_py, x2_comfy = wf.x2_runtime()
    if not errs and (vae is None or not vae.is_file()):
        errs.append(f"Не найдена модель {wf.X2_FILENAME}")
    if not x2_py.is_file():
        errs.append(f"Не найден Python для X2 Detail: {x2_py}")
    if not (x2_comfy / wf.X2_FAST_NODE).is_file():
        errs.append(f"Не найден узел MiniMaxH3VAEDecodeFast: {x2_comfy / wf.X2_FAST_NODE}")
    return vae, meta, x2_py, x2_comfy, errs


def _health_check() -> dict[str, Any]:
    vae, _, _, _, errs = _resolve_x2_assets("auto")
    return {"ok": not errs, "missing": errs, "notes": [f"vae={vae}"]}


def _compile_x2(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    b = inputs.get("bundle") or {}
    vae_arg = str(params.get("vae_path") or "auto").strip()
    vae, vae_meta, _, _, errs = _resolve_x2_assets(vae_arg)
    if not isinstance(b, dict):
        errs.append("Ожидается входной DraftBundle")
    elif not b.get("pending"):
        if not b.get("bundle_path"):
            errs.append("Не подключён DraftBundle")
        elif not b.get("latent_available", True):
            errs.append("Черновой латент удалён; декодирование X2 невозможно без draft.safetensors.")

    if vae_meta and not vae_meta.get("compatible", True):
        x2_state = "incompatible"
        x2_label = "X2: несовм. INT8"
    elif vae_meta and vae_meta.get("experimental"):
        x2_state = "auto" if not errs else "missing"
        x2_label = "HyperVAE (экспер.)"
    elif vae and vae.is_file():
        x2_state = "on" if not any("X2" in e or "модель" in e or "Python" in e for e in errs) else "missing"
        x2_label = "X2 Detail 2x"
    else:
        x2_state = "missing"
        x2_label = "X2 Detail: нет файла"

    features = [
        make_feature("x2", x2_label, x2_state),
        make_feature("b32", "B32 Ref: OFF (по умолч.)", "off"),
    ]
    return {
        "effective": {
            "vae_path": str(vae) if vae else vae_arg,
            "latent_sha256": b.get("latent_sha256", "") if isinstance(b, dict) else "",
        },
        "models": [str(vae)] if vae else [],
        "worker_fingerprint": f"h3_draft_x2.py:{Path(vae).name if vae else vae_arg}",
        "outputs_preview": {"video": {"pending": True}},
        "features": features,
        "errors": errs,
    }


def _execute_x2(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    b = inputs.get("bundle") or {}
    if not b.get("bundle_path") or not b.get("latent_available", True):
        raise FileNotFoundError("Требуется доступный DraftBundle с draft.safetensors")
    eff = ctx.plan_node["compiled"]["effective"]
    vae, _, x2_py, x2_comfy, errs = _resolve_x2_assets(str(params.get("vae_path") or "auto").strip())
    if errs or vae is None:
        raise FileNotFoundError("; ".join(errs))

    out_mp4 = unique_target_path(ctx.outputs_dir, f"{ctx.node_id}_x2_{ctx.plan_node['cache_key'][:8]}", ".mp4")
    cmd = [
        str(x2_py),
        "-B",
        "-u",
        str(ROOT / "tools" / "h3_draft_x2.py"),
        "--bundle",
        str(b["bundle_path"]),
        "--vae",
        str(vae),
        "--comfyui-dir",
        str(x2_comfy),
        "--bin",
        str(BIN_DIR),
        "--device",
        str(getattr(ctx, "gpu_device", 0)),
        "--output",
        str(out_mp4),
    ]
    env = ctx.make_env(extra={"TELA_FLOW_EMBED_MP4": "0"})
    rc, _ = ctx.run_subprocess(cmd, env=env, cwd=ROOT)
    if rc != 0 or not out_mp4.is_file():
        raise RuntimeError(f"X2 Detail Decode завершился с ошибкой (rc={rc})")
    return {
        "effective": eff,
        "launch": {"backend": "pytorch_x2", "worker": "h3_draft_x2.py", "argv": cmd},
        "models": [str(vae)],
        "outputs": {
            "video": {
                "path": str(out_mp4),
                "name": out_mp4.name,
                "sha256": sha256_file(out_mp4),
                "bytes": out_mp4.stat().st_size,
                "stamp_mp4": True,
            }
        },
    }


PACK = PackManifest(
    pack_id="x2_detail",
    name="X2 Detail VAE Decode",
    version="1.1.0",
    description="Опциональное 2x-декодирование чернового латента через X2-Detail / HyperVAE (без изменения нативного хэнд-оффа).",
    health_check=_health_check,
    nodes=(
        NodeSpec(
            type_id="h3.x2_detail",
            version=1,
            pack_id="x2_detail",
            title="X2 Detail Preview",
            category="Пост-обработка",
            description="Быстрый 2x-декодер латента черновика (.regenerate -> MP4).",
            inputs=(PortSpec("bundle", PORT_DRAFT_BUNDLE, "DraftBundle", required=True),),
            outputs=(PortSpec("video", PORT_VIDEO, "X2 Превью"),),
            widgets=(
                WidgetSpec("vae_path", "model_select", "Декодер X2 / HyperVAE", default="auto", model_kind="x2_vae", section="advanced"),
            ),
            resource="gpu",
            is_output=True,
            color="#0e7490",
            compile=_compile_x2,
            execute=_execute_x2,
        ),
    ),
)
