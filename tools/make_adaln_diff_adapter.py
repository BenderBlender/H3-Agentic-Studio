"""Builds base-independent adaln `.diff` / `.diff_b` companions from Larryvrh turbo overlays.

Pre-quantized INT4/W4A8 and NVFP4 checkpoints reject `:fold`, so the adaln overlay
(full replacement weights) cannot be folded there. Every pruned FL2VA release shares
one byte-identical `adaln_t_table`, so `overlay - base` is a portable delta that tela
applies at runtime as `:branch` (shadow-folded linears) on any FL2VA base.

Writes `<backbone stem>_adaln_diff.safetensors` next to each `<stem>_overlay.safetensors`.
PDD-Acc is excluded: its overlay replaces the final video/audio heads with a
32-head bank whose shape differs from the base, which a delta cannot express.
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import torch
from safetensors import safe_open
from safetensors.torch import save_file

BASE_INT8 = Path(r"M:\Models\diffusion_models\H3\minimax_h3_fl2va_pruned_int8_convrot.safetensors")
BASE_INT4 = Path(r"V:\Tela_Models\diffusion_models\minimax-h3-fl2va-int4.safetensors")
LORA_DIR = Path(r"V:\Tela_Models\loras")
TURBO_BACKBONES = (
    "minimax_h3_turbo_v4_step600_ema_fl2va_tela.safetensors",
    "minimax_h3_turbo_v4_step600_fl2va_tela.safetensors",
    "minimax_h3_turbo_4step_ema_ckpt850_fl2va_tela.safetensors",
)


def table_sha(path: Path) -> str:
    with safe_open(str(path), framework="pt") as f:
        key = next((k for k in f.keys() if k.endswith("adaln_t_table")), None)
        if key is None:
            return ""
        t = f.get_tensor(key).float().contiguous()
    return hashlib.sha256(t.numpy().tobytes()).hexdigest()[:16]


def build(backbone: str, sha: str) -> None:
    stem = Path(backbone).stem
    overlay = LORA_DIR / f"{stem}_overlay.safetensors"
    out_path = LORA_DIR / f"{stem}_adaln_diff.safetensors"
    if out_path.is_file():
        print("exists", out_path.name)
        return
    out: dict[str, torch.Tensor] = {}
    with safe_open(str(overlay), framework="pt") as ov, safe_open(str(BASE_INT8), framework="pt") as b8:
        bkeys = set(b8.keys())
        for k in ov.keys():
            if "adaln_proj.linear" not in k:
                raise SystemExit(f"{overlay.name}: non-adaln overlay tensor {k}; delta companion unsupported")
            cand = next((c for c in (k, "model.diffusion_model." + k, "diffusion_model." + k) if c in bkeys), None)
            if cand is None:
                raise SystemExit(f"base missing {k}")
            delta = ov.get_tensor(k).float() - b8.get_tensor(cand).float()
            mod, kind = k.rsplit(".", 1)
            out[f"{mod}.diff" if kind == "weight" else f"{mod}.diff_b"] = delta.contiguous()
    save_file(out, str(out_path), metadata={
        "tela_adapter_kind": "larryvrh_turbo_adaln_diff",
        "tela_companion_role": "adaln_diff_only",
        "tela_backbone_companion": backbone,
        "base_role": "fl2va",
        "adaln_table_sha": sha,
        "recommended_lora_mode": "branch",
    })
    print(f"saved {out_path.name}: {len(out)} tensors, max|delta|={max(float(v.abs().max()) for v in out.values()):.4g}")


def main() -> int:
    sha8, sha4 = table_sha(BASE_INT8), table_sha(BASE_INT4)
    print("adaln_t_table sha int8", sha8, "int4", sha4)
    if not sha8 or (BASE_INT4.is_file() and sha8 != sha4):
        print("adaln tables differ; refusing to build portable deltas")
        return 1
    for b in TURBO_BACKBONES:
        build(b, sha8)
    return 0


if __name__ == "__main__":
    sys.exit(main())
