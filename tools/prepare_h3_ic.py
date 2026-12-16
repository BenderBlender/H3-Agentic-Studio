"""Prepare HyperFlow, LMS Sharp and a schedule-specific Ref2VA AdaLN overlay for Tela."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from uuid import uuid4

import torch
from safetensors import safe_open
from safetensors.torch import load_file, save_file

sys.path.insert(0, str(Path(__file__).resolve().parent))
from h3_regenerate_workflow import MODEL_FILES, ROOT, file_hash

IC = ROOT / "work/regenerate/ic"
HASHES = {
    "base": "9255f52b6677845ad238f20dfaafa94727053694127ab7f255c048f0f9365779",
    "sharp": "16f3195bc6bffa431c0598dc2031e520ba058b4fcbc9f104db9e3fdfdeacf60c",
    "hyperflow": "9297f4505bfdef59c3014d11274411809c19b0abfe26161cab2b425a696df447",
    "offsets": "7c535077898a2130f684548e198bdd5d7724f3719b2a30489282fd423429fd03",
}
TABLE = "c02a6c11888297688c1e6278185ea1f947023acfc69f9003bbcdcec9a229a8e7"


def write(tensors, path, meta):
    tmp = path.with_suffix(f".{uuid4().hex}.tmp")
    try:
        save_file(tensors, str(tmp), metadata=meta)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def factor_file(source, path, keep, count):
    with safe_open(str(source), framework="pt", device="cpu") as reader:
        tensors = {k: reader.get_tensor(k) for k in reader.keys() if keep(k)}
        if len(tensors) != 2 * count or any(not k.endswith((".lora_A.weight", ".lora_B.weight")) for k in tensors):
            raise ValueError("Invalid factor count in " + source.name)
        write(tensors, path, {"source": source.name, "strength": "1"})
    print(path, count, "pairs", flush=True)


def table_rows(table, t):
    x = t * 1024
    lo = x.floor().long().clamp(0, 1023)
    return torch.lerp(table[lo], table[lo + 1], (x - lo).unsqueeze(-1))


def overlay(base_path, sharp_path, hf_path, offset_path):
    with safe_open(str(hf_path), framework="pt") as f:
        meta = f.metadata()
        if meta["lora_alpha"] != meta["lora_rank"] or float(meta["hyperflow_gate"]) != .25:
            raise ValueError("Unsupported HyperFlow recipe")
        raw = torch.tensor(json.loads(meta["hyperflow_sigmas"]), dtype=torch.float32)
        sigmas = 12 * raw / (1 + 11 * raw)
    times = torch.cat([1 - sigmas[:-1], torch.tensor([.999, 1.])])
    endpoints = torch.cat([1 - sigmas[1:], times[-2:]])
    data = load_file(str(offset_path))
    prefix = "hyperflow_adaln.ref2va."
    pairs = data[prefix + "pairs"].float()
    query = torch.stack((times, endpoints), 1)
    err, rows = (query[:, None] - pairs[None]).abs().amax(-1).min(1)
    if float(err.max()) > 1e-6 or rows.unique().numel() != 10:
        raise ValueError("Incomplete Ref2VA time grid")
    # Each generated row selects one column. Pinned visual and audio rows use
    # independent modality channels of the bias. The final head only reads generated video and audio.
    encoded = torch.zeros((1025, 8))
    for index, t in enumerate(times[:8]):
        cell = int(t * 1024)
        encoded[cell:cell + 2, index] = 1
    torch.testing.assert_close(table_rows(encoded, times), torch.eye(10, 8), atol=0, rtol=0)
    weights = {"adaln_t_table": encoded}
    errors = []
    with safe_open(str(base_path), framework="pt") as base, safe_open(str(sharp_path), framework="pt") as sharp:
        table = base.get_tensor("adaln_t_table").float()
        if hashlib.sha256(table.numpy().tobytes()).hexdigest() != TABLE:
            raise ValueError("The Ref2VA curve in this checkpoint does not match LMS Sharp")
        coords = table_rows(table, times)
        for i in range(51):
            is_head = i == 50
            name = ("final_layer" if is_head else f"blocks.{i}") + ".adaln_proj.linear"
            w = base.get_tensor(name + ".weight").float()
            bias = base.get_tensor(name + ".bias").float()
            target = coords @ w.T + bias
            if is_head:
                target += data[prefix + "final"][rows].float()
                fixed = target[9]
            else:
                a = sharp.get_tensor("diffusion_model." + name + ".lora_A.weight").float()
                b = sharp.get_tensor("diffusion_model." + name + ".lora_B.weight").float()
                target += (coords @ a.T) @ b.T
                target += data[prefix + "blocks"][i, rows].float()
                fixed = target[8].clone()
                fixed.view(3, -1)[2].copy_(target[9].view(3, -1)[2])
            packed = (target[:8] - fixed).T.contiguous()
            reconstructed = table_rows(encoded, times) @ packed.T + fixed
            torch.testing.assert_close(reconstructed[:8], target[:8], rtol=1e-5, atol=2e-5)
            if not is_head:
                torch.testing.assert_close(reconstructed[8].view(3, -1)[0], target[8].view(3, -1)[0])
                torch.testing.assert_close(reconstructed[9].view(3, -1)[2], target[9].view(3, -1)[2])
            errors.append(float((packed.bfloat16().float()-packed).norm()/target[:8].norm()))
            weights[name + ".weight"] = packed
            weights[name + ".bias"] = fixed.clone()
    report = dict(sigmas=sigmas.tolist(), pair_error_max=float(err.max()),
                  projected_bf16_error_max=max(errors), hashes=HASHES, table_sha256=TABLE)
    write(weights, IC / "lora/time.safetensors", {"recipe": json.dumps(report)})
    print(json.dumps(report), flush=True)


def main():
    parser = argparse.ArgumentParser()
    for name in ("models", "sharp", "hyperflow"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    torch.set_num_threads(4)
    base = args.models / MODEL_FILES["curve_base"]
    offsets = IC / "hyperflow_ref2va_offsets.safetensors"
    for key, path in (("base", base), ("sharp", args.sharp), ("hyperflow", args.hyperflow), ("offsets", offsets)):
        if file_hash(path) != HASHES[key]:
            raise ValueError(f"Unexpected {key} hash in {path}")
        print("verified", key, flush=True)
    overlay(base, args.sharp, args.hyperflow, offsets)
    factor_file(args.hyperflow, IC / "lora/hyperflow.safetensors", lambda k: "time_embedder" not in k, 312)
    factor_file(args.sharp, IC / "lora/sharp.safetensors", lambda k: ".adaln_proj." not in k, 208)


if __name__ == "__main__":
    main()
