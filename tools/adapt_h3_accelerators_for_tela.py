#!/usr/bin/env python3
"""Convert native MiniMax-H3 acceleration packages into Tela v0.5.8 native adapters.

Handles two non-standard MiniMax-H3 acceleration architectures whose raw ComfyUI /
Diffusers weights fail if loaded as an ordinary LoRA in Tela v0.5.8:

1. alibaba-pai/MiniMax-H3-Acc-LoRAs (PDD-Acc 8-step):
   - Re-maps Diffusers trunk LoRA keys (to_q/k/v, to_out.0, ff.net.0.proj, ff.net.2)
     via Jalen-Brunson/ComfyUI-MiniMax-H3-PDD-Acc `split_pdd_state_dict`.
   - Rebases the dense [out, 2688] `adaln_proj.linear` LoRA onto the base pruned
     checkpoint's shared 8-dim `adaln_t_table` curve basis (`c, V`) and adds the
     result onto the base `blocks.*.adaln_proj.linear.{weight,bias}` overlay tensors.
   - Delta-encodes the 32-step PDD video head bank (`proj_out [32, 96, 5376]`) into
     Tela's native 2D bank format (`final_layer.video_out.weight [3072, 5376]`,
     `final_layer.video_out.bias [3072]`) where slice 0 holds head[0] and slices
     1..31 hold `(head[k] - head[0])`.
   - Fuses the 32-step audio heads (`audio_proj_out [32, 32, 5376]`) via
     dt-weighted averaging on `AUDIO_SHIFT=3.0` into `final_layer.audio_out.{weight,bias}`.

2. Larryvrh/ComfyUI-MiniMax-H3-Turbo (`v4_step600`, `v4_step600_ema`, `4step_ema_ckpt850`):
   - Keeps the 416 backbone LoRA tensors (`blocks.*.{attn,mlp}`, `token_refiner.*`).
   - Rebases all 102 `adaln_proj.linear.lora_A/B` updates (50 blocks + `final_layer`)
     from `silu(t_emb)` space into pruned `adaln_t_table` coordinates using the verified
     FL2VA curve basis and merges them into `adaln_proj.linear.{weight,bias}` overlays.

All keys in output files use bare canonical prefixes (`blocks.*`, `token_refiner.*`,
`final_layer.*`) so Tela's `detect_overlay_root()` resolves overlays and `lora::open()`
accepts every tensor cleanly with `:fold` on INT8/BF16 base checkpoints.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any

import numpy as np
import torch
from safetensors import safe_open
from safetensors.torch import save_file

ROOT = Path(__file__).resolve().parents[1]
PDD_CORE_DIR = ROOT / "tools" / "pdd_acc" / "ComfyUI-MiniMax-H3-PDD-Acc"
TURBO_REPO_DIR = ROOT / "tools" / "larryvrh_turbo"

if str(PDD_CORE_DIR) not in sys.path:
    sys.path.insert(0, str(PDD_CORE_DIR))

from pdd_acc_core import (  # noqa: E402
    AUDIO_SHIFT,
    fine_sigmas,
    rebase_adaln_to_curve,
    refit_adaln_basis,
    split_pdd_state_dict,
    table_sha,
)

DEFAULT_H3_DIR = Path(os.environ.get("TELA_EXTRA_MODELS") or r"M:\Models") / "diffusion_models" / "H3"
DEFAULT_FL2VA_BASE = DEFAULT_H3_DIR / "minimax_h3_fl2va_pruned_int8_convrot.safetensors"
DEFAULT_REF2VA_BASE = DEFAULT_H3_DIR / "minimax_h3_ref2va_pruned_int8_convrot.safetensors"
DEFAULT_OUT_DIR = Path(r"V:\Tela_Models\loras")

LEGAL_LORA_SUFFIXES = (
    ".lora_A.weight",
    ".lora_B.weight",
    ".lora_down.weight",
    ".lora_up.weight",
    ".alpha",
)


def _strip_known_prefix(key: str) -> str:
    for pfx in ("model.diffusion_model.", "diffusion_model.", "transformer."):
        if key.startswith(pfx):
            return key[len(pfx) :]
    return key


def _find_base_key(base_keys: set[str], bare_key: str) -> str:
    for cand in (
        bare_key,
        "model.diffusion_model." + bare_key,
        "diffusion_model." + bare_key,
    ):
        if cand in base_keys:
            return cand
    raise KeyError(f"Base checkpoint is missing required tensor '{bare_key}'")


def _load_basis_for_checkpoint(base_path: Path, trunk: str) -> tuple[torch.Tensor, torch.Tensor, str]:
    with safe_open(str(base_path), framework="pt") as bf:
        base_keys = set(bf.keys())
        table_key = _find_base_key(base_keys, "adaln_t_table")
        table = bf.get_tensor(table_key).to(torch.float32)

    basis_path = PDD_CORE_DIR / "adaln_basis" / f"basis_{trunk}.safetensors"
    if not basis_path.is_file():
        raise FileNotFoundError(f"Missing shipped adaln basis file: {basis_path}")

    with safe_open(str(basis_path), framework="pt") as f:
        c = f.get_tensor("c")
        V = f.get_tensor("V")
        bt = f.get_tensor("adaln_t_table").to(torch.float32)

    if table_sha(bt) == table_sha(table):
        return c, V, f"exact table match ({table_sha(table)})"

    c2, V2, rel = refit_adaln_basis(c, V, bt, table)
    if rel >= 5e-3:
        raise ValueError(
            f"adaln basis refit residual too high ({rel:.3e}) for {base_path.name} vs {basis_path.name}"
        )
    return c2, V2, f"refit residual {rel:.3e}"


def _verify_turbo_egrid_consistency(base_path: Path, c: torch.Tensor, V: torch.Tensor) -> float:
    grid_path = TURBO_REPO_DIR / "h3_silu_temb_grid.safetensors"
    if not grid_path.is_file():
        return -1.0
    with safe_open(str(base_path), framework="pt") as bf:
        base_keys = set(bf.keys())
        table = bf.get_tensor(_find_base_key(base_keys, "adaln_t_table")).to(torch.float64)
    with safe_open(str(grid_path), framework="pt") as gf:
        egrid = gf.get_tensor("silu_t_emb_grid").to(torch.float64)
    recon = c.to(torch.float64)[None, :] + table @ V.to(torch.float64).T
    rel = float((egrid - recon).norm() / egrid.norm())
    if rel > 0.02:
        raise ValueError(
            f"Turbo h3_silu_temb_grid disagrees with FL2VA adaln basis (rel={rel:.4f} > 0.02)"
        )
    return rel


def _apply_rebased_adaln_diffs(
    base_path: Path,
    rebased_sd: dict[str, torch.Tensor],
) -> tuple[dict[str, torch.Tensor], int]:
    """Converts rebased `.diff` / `.diff_b` modules into full `adaln_proj.linear.{weight,bias}` overlays."""
    out: dict[str, torch.Tensor] = {}
    diff_mods: dict[str, tuple[torch.Tensor | None, torch.Tensor | None]] = {}

    for k, v in rebased_sd.items():
        bare = _strip_known_prefix(k)
        if bare.endswith(".diff"):
            mod = bare[: -len(".diff")]
            w, b = diff_mods.get(mod, (None, None))
            diff_mods[mod] = (v, b)
        elif bare.endswith(".diff_b"):
            mod = bare[: -len(".diff_b")]
            w, b = diff_mods.get(mod, (None, None))
            diff_mods[mod] = (w, v)
        else:
            out[bare] = v.contiguous()

    with safe_open(str(base_path), framework="pt") as bf:
        base_keys = set(bf.keys())
        for mod, (dw, db) in sorted(diff_mods.items()):
            w_key = _find_base_key(base_keys, f"{mod}.weight")
            b_key = _find_base_key(base_keys, f"{mod}.bias")
            base_w = bf.get_tensor(w_key).to(torch.float32)
            base_b = bf.get_tensor(b_key).to(torch.float32)
            if dw is not None:
                base_w = base_w + dw.to(torch.float32)
            if db is not None:
                base_b = base_b + db.to(torch.float32)
            out[f"{mod}.weight"] = base_w.to(torch.float16).contiguous()
            out[f"{mod}.bias"] = base_b.to(torch.float32).contiguous()

    return out, len(diff_mods)


def _encode_tela_pdd_heads(
    base_path: Path,
    vw: torch.Tensor,
    vb: torch.Tensor,
    aw: torch.Tensor,
    ab: torch.Tensor,
) -> tuple[dict[str, torch.Tensor], dict[str, float]]:
    """Encodes 32-step PDD video & audio heads for Tela v0.5.8."""
    with safe_open(str(base_path), framework="pt") as bf:
        base_keys = set(bf.keys())
        base_v = bf.get_tensor(_find_base_key(base_keys, "final_layer.video_out.weight")).to(torch.float32)
        base_a = bf.get_tensor(_find_base_key(base_keys, "final_layer.audio_out.weight")).to(torch.float32)

    vw_f = vw.to(torch.float32)
    vb_f = vb.to(torch.float32)
    aw_f = aw.to(torch.float32)
    ab_f = ab.to(torch.float32)

    cos_v0 = float(torch.nn.functional.cosine_similarity(base_v.reshape(-1), vw_f[0].reshape(-1), dim=0))
    cos_a0 = float(torch.nn.functional.cosine_similarity(base_a.reshape(-1), aw_f[0].reshape(-1), dim=0))
    if cos_v0 < 0.90 or cos_a0 < 0.90:
        raise ValueError(
            f"Unexpected PDD head sign/direction mismatch vs base: cos_v0={cos_v0:.4f}, cos_a0={cos_a0:.4f}"
        )

    # tela dit_weights.cpp:648-655 casts each stored BF16 slice -> float, then computes
    # bank[k] = raw[0] + raw[k] (for k > 0). Quantize delta slices around BF16-rounded head[0]
    # so runtime reconstruction closely tracks vw_f[k].
    steps = vw_f.shape[0]
    w0_bf16 = vw_f[0].to(torch.bfloat16)
    w0_q = w0_bf16.to(torch.float32)
    raw_w = torch.empty_like(vw_f, dtype=torch.bfloat16)
    raw_w[0] = w0_bf16
    raw_w[1:] = (vw_f[1:] - w0_q.unsqueeze(0)).to(torch.bfloat16)

    raw_b = torch.empty_like(vb_f, dtype=torch.float32)
    raw_b[0] = vb_f[0]
    raw_b[1:] = vb_f[1:] - vb_f[0].unsqueeze(0)

    recon_w = torch.empty_like(vw_f, dtype=torch.float32)
    recon_w[0] = raw_w[0].to(torch.float32)
    recon_w[1:] = recon_w[0].unsqueeze(0) + raw_w[1:].to(torch.float32)
    max_w_err = float((recon_w - vw_f).abs().max())
    if max_w_err >= 0.05:
        raise ValueError(f"PDD delta encoding round-trip error too large: {max_w_err:.5f}")

    # Single-head fused audio projection (tela v0.5.8 takes single [32, 5376] audio_out)
    a_grid = fine_sigmas(AUDIO_SHIFT, steps)
    dt = torch.tensor([a_grid[k] - a_grid[k + 1] for k in range(steps)], dtype=torch.float64)
    weights = dt / dt.sum()
    fused_aw = (aw_f.to(torch.float64) * weights[:, None, None]).sum(dim=0).to(torch.bfloat16).contiguous()
    fused_ab = (ab_f.to(torch.float64) * weights[:, None]).sum(dim=0).to(torch.float32).contiguous()

    tensors = {
        "final_layer.video_out.weight": raw_w.reshape(steps * vw_f.shape[1], vw_f.shape[2]).contiguous(),
        "final_layer.video_out.bias": raw_b.reshape(steps * vb_f.shape[1]).contiguous(),
        "final_layer.audio_out.weight": fused_aw,
        "final_layer.audio_out.bias": fused_ab,
    }
    stats = {"cos_v0": cos_v0, "cos_a0": cos_a0, "max_w_err": max_w_err, "pdd_steps": float(steps)}
    return tensors, stats


def _split_overlay_and_backbone(
    tensors: dict[str, torch.Tensor],
) -> tuple[dict[str, torch.Tensor], dict[str, torch.Tensor]]:
    """Splits weight-override overlay tensors (:fold) from LoRA factor tensors (:branch)."""
    backbone: dict[str, torch.Tensor] = {}
    overlay: dict[str, torch.Tensor] = {}
    for k, v in tensors.items():
        if k.endswith(LEGAL_LORA_SUFFIXES):
            backbone[k] = v
        else:
            overlay[k] = v

    if not backbone:
        raise AssertionError("Split adapter produced empty backbone LoRA tensor map")
    if not overlay:
        raise AssertionError("Split adapter produced empty overlay tensor map")
    if any(not k.endswith(LEGAL_LORA_SUFFIXES) for k in backbone):
        raise AssertionError("Overlay key leaked into backbone tensor map")
    if any(k.endswith(LEGAL_LORA_SUFFIXES) for k in overlay):
        raise AssertionError("LoRA factor key leaked into overlay tensor map")
    return backbone, overlay


def _validate_tela_output(tensors: dict[str, torch.Tensor]) -> None:
    bad_prefixes = ("model.", "diffusion_model.", "transformer.")
    for k, t in tensors.items():
        if k.startswith(bad_prefixes):
            raise AssertionError(f"Forbidden prefix in Tela adapter tensor '{k}'")
        if "adaln_proj" in k and k.endswith(LEGAL_LORA_SUFFIXES):
            raise AssertionError(f"Un-rebased adaln_proj LoRA key leaked into output: '{k}'")
        if k.endswith(".diff") or k.endswith(".diff_b"):
            raise AssertionError(f"Unmerged .diff/.diff_b key leaked into output: '{k}'")
        if t.ndim not in (0, 1, 2):
            raise AssertionError(f"Tensor '{k}' must be <=2D for Tela overlay, got shape {tuple(t.shape)}")


def convert_pdd_acc(
    src_path: Path,
    base_path: Path,
    out_path: Path,
    trunk: str,
) -> dict[str, Any]:
    with safe_open(str(src_path), framework="pt") as f:
        meta = dict(f.metadata() or {})
        sd = {k: f.get_tensor(k) for k in f.keys()}

    lora_sd, (vw, vb, aw, ab), config = split_pdd_state_dict(sd, meta, src_path.name)
    c, V, basis_note = _load_basis_for_checkpoint(base_path, trunk)
    rebased_sd, n_rebased = rebase_adaln_to_curve(lora_sd, c, V)
    out_tensors, n_merged = _apply_rebased_adaln_diffs(base_path, rebased_sd)
    head_tensors, head_stats = _encode_tela_pdd_heads(base_path, vw, vb, aw, ab)
    out_tensors.update(head_tensors)
    _validate_tela_output(out_tensors)
    backbone_tensors, overlay_tensors = _split_overlay_and_backbone(out_tensors)

    overlay_path = out_path.with_name(f"{out_path.stem}_overlay{out_path.suffix}")
    common_meta = {
        "tela_adapter_kind": "pdd_acc_8step",
        "base_role": trunk,
        "base_checkpoint": base_path.name,
        "source_file": src_path.name,
        "converter": "tools/adapt_h3_accelerators_for_tela.py",
    }
    backbone_meta = {
        **common_meta,
        "tela_split_layout": "backbone_branch_v1",
        "tela_overlay_companion": overlay_path.name,
        "recommended_lora_mode": "branch",
        "recommended_spark": "off",
        "adaln_rebased": "true",
        "adaln_modules": str(n_merged),
        "pdd_steps": str(config["num_steps"]),
        "recommended_steps": "8",
        "recommended_shift": "12/3",
        "recommended_sampler": "euler",
        "recommended_cfg": "1.0",
        "source_format": str(config.get("source_format", "")),
        "basis_note": basis_note,
    }
    overlay_meta = {
        **common_meta,
        "tela_split_layout": "overlay_only_v1",
        "tela_companion_role": "overlay_only",
        "tela_backbone_companion": out_path.name,
        "adaln_rebased": "true",
        "adaln_modules": str(n_merged),
        "pdd_steps": str(config["num_steps"]),
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    save_file(backbone_tensors, str(out_path), metadata=backbone_meta)
    save_file(overlay_tensors, str(overlay_path), metadata=overlay_meta)
    return {
        "output": str(out_path),
        "overlay_output": str(overlay_path),
        "backbone_tensors": len(backbone_tensors),
        "overlay_tensors": len(overlay_tensors),
        "adaln_merged": n_merged,
        "basis": basis_note,
        **head_stats,
    }


def convert_larryvrh_turbo(
    src_path: Path,
    base_path: Path,
    out_path: Path,
    *,
    adapter_kind: str,
    recommended_steps: int,
) -> dict[str, Any]:
    with safe_open(str(src_path), framework="pt") as f:
        sd = {k: f.get_tensor(k) for k in f.keys()}

    c, V, basis_note = _load_basis_for_checkpoint(base_path, "fl2va")
    egrid_rel = _verify_turbo_egrid_consistency(base_path, c, V)
    rebased_sd, n_rebased = rebase_adaln_to_curve(sd, c, V)
    out_tensors, n_merged = _apply_rebased_adaln_diffs(base_path, rebased_sd)
    _validate_tela_output(out_tensors)
    backbone_tensors, overlay_tensors = _split_overlay_and_backbone(out_tensors)

    overlay_path = out_path.with_name(f"{out_path.stem}_overlay{out_path.suffix}")
    common_meta = {
        "tela_adapter_kind": adapter_kind,
        "base_role": "fl2va",
        "base_checkpoint": base_path.name,
        "source_file": src_path.name,
        "converter": "tools/adapt_h3_accelerators_for_tela.py",
    }
    backbone_meta = {
        **common_meta,
        "tela_split_layout": "backbone_branch_v1",
        "tela_overlay_companion": overlay_path.name,
        "recommended_lora_mode": "branch",
        "recommended_spark": "off",
        "adaln_rebased": "true",
        "adaln_modules": str(n_merged),
        "recommended_steps": str(recommended_steps),
        "recommended_shift": "12/3",
        "recommended_sampler": "euler",
        "recommended_cfg": "1.0",
        "basis_note": basis_note,
        "egrid_rel_diff": f"{egrid_rel:.6e}",
    }
    overlay_meta = {
        **common_meta,
        "tela_split_layout": "overlay_only_v1",
        "tela_companion_role": "overlay_only",
        "tela_backbone_companion": out_path.name,
        "adaln_rebased": "true",
        "adaln_modules": str(n_merged),
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    save_file(backbone_tensors, str(out_path), metadata=backbone_meta)
    save_file(overlay_tensors, str(overlay_path), metadata=overlay_meta)
    return {
        "output": str(out_path),
        "overlay_output": str(overlay_path),
        "backbone_tensors": len(backbone_tensors),
        "overlay_tensors": len(overlay_tensors),
        "adaln_rebased": n_rebased,
        "adaln_merged": n_merged,
        "basis": basis_note,
        "egrid_rel_diff": egrid_rel,
    }


def build_default_jobs(out_dir: Path, fl2va_base: Path, ref2va_base: Path) -> list[tuple[str, dict[str, Any]]]:
    jobs: list[tuple[str, dict[str, Any]]] = []

    pdd_candidates = [
        (
            "pdd_fl2va",
            Path(r"M:\Models\pdd_acc\MiniMax-H3-FL2VA-Acc-8Step.safetensors"),
            fl2va_base,
            out_dir / "minimax_h3_fl2va_pdd_acc_8step_tela.safetensors",
            "fl2va",
        ),
        (
            "pdd_ref2va",
            Path(r"M:\Models\pdd_acc\MiniMax-H3-Ref2VA-Acc-8Step.safetensors"),
            ref2va_base,
            out_dir / "minimax_h3_ref2va_pdd_acc_8step_tela.safetensors",
            "ref2va",
        ),
    ]
    for label, src, base, dst, trunk in pdd_candidates:
        if src.is_file() and base.is_file():
            jobs.append((label, {"kind": "pdd", "src": src, "base": base, "dst": dst, "trunk": trunk}))

    turbo_candidates = [
        (
            "turbo_v4_step600_ema",
            Path(r"M:\Models\loras\H3\larryvrh_Turbo\minimax_h3_turbo_v4_step600_ema.safetensors"),
            out_dir / "minimax_h3_turbo_v4_step600_ema_fl2va_tela.safetensors",
            "larryvrh_turbo",
            6,
        ),
        (
            "turbo_v4_step600",
            Path(r"M:\Models\loras\H3\larryvrh_Turbo\minimax_h3_turbo_v4_step600.safetensors"),
            out_dir / "minimax_h3_turbo_v4_step600_fl2va_tela.safetensors",
            "larryvrh_turbo",
            6,
        ),
        (
            "turbo_4step_ema_ckpt850",
            Path(r"M:\Models\loras\H3\larryvrh_Turbo\minimax_h3_turbo_4step_ema_ckpt850.safetensors"),
            out_dir / "minimax_h3_turbo_4step_ema_ckpt850_fl2va_tela.safetensors",
            "larryvrh_turbo_4step",
            4,
        ),
    ]
    for label, src, dst, kind, steps in turbo_candidates:
        if src.is_file() and fl2va_base.is_file():
            jobs.append((label, {"kind": "turbo", "src": src, "base": fl2va_base, "dst": dst, "adapter_kind": kind, "steps": steps}))
    return jobs


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    ap.add_argument("--fl2va-base", type=Path, default=DEFAULT_FL2VA_BASE)
    ap.add_argument("--ref2va-base", type=Path, default=DEFAULT_REF2VA_BASE)
    args = ap.parse_args()

    jobs = build_default_jobs(args.out_dir, args.fl2va_base, args.ref2va_base)
    if not jobs:
        print("No matching source accelerators + base checkpoints found.", file=sys.stderr)
        return 1

    for label, spec in jobs:
        if spec["kind"] == "pdd":
            res = convert_pdd_acc(spec["src"], spec["base"], spec["dst"], spec["trunk"])
        else:
            res = convert_larryvrh_turbo(
                spec["src"],
                spec["base"],
                spec["dst"],
                adapter_kind=spec["adapter_kind"],
                recommended_steps=spec["steps"],
            )
        print(f"[OK] {label}: {res}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
