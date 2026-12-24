"""HyRo34 "MiniMax H3 Temporal Upscaler (De-Smear) V3" ported to standalone Tela (no ComfyUI).

Specification (code NOT imported/run): HyRo34/Minimax-H3-Temporal-Latent-Upscaler @ 6776c5b
  - `__init__.py` (`_step_motion_scores`, `_auto_block_metrics`, `_auto_adaptive_block_dilations`,
    `_block_initialize`, `MiniMaxH3UpscaleSchedule`)
  - `timeline.py` (`temporal_insert_map`, `_snap_holds`)
  - `temporal_checkpoint.py` (`expand_video`, chunking) -> pure-PyTorch `vendor/hyro/model.py`
  - Weights: George0667 base CC BY-NC 4.0 (non-commercial) + BobMcoy/HyRo34 V3 fine-tune.

Pipeline:
  1. Score each 17-frame block directly from Pass-1 latent (L2 delta map, q25/q50/q98/q995, hard-cut filter).
  2. Assign 1x/2x/3x/4x dilation per block (`auto_adaptive_4x`, max_avg_dilation=2.40).
  3. Snap per-frame hold_map onto 17k+5 (latent T = 5k+2) by padding final hold (exact `timeline.py` rule).
  4. Expand fast blocks via V3 (`native_4x=True`, `t_embed_max=3.0` single-pass 4x); keep 1x blocks verbatim.
  5. Pass 2 via `common.tela_render` on expanded latent canvas with `distilled_2step` ([0.80,0.42,0])
     or `distilled_1step_desmear` ([0.75,0]), Euler, CFG 1, shift 6/6, Spark OFF, refs :max.
     Audio: original stretches audio latent onto dilated clock and freezes it (`noise_mask=0`);
     we time-stretch Pass-1 wav with ffmpeg `atempo` chain for conditioning, then mux untouched Pass-1 audio.
     (Wait: if dilated length > TELA_MAX_SINGLE_WINDOW_FRAMES, fall back to crop motion window + merge.)
  6. Select first frame of each hold group via `hold_map` back to exact original frame count @ 24 fps, mux Pass-1 audio.
"""
from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
from safetensors.torch import save_file

ROOT_PORT = Path(__file__).resolve().parent
if str(ROOT_PORT) not in sys.path:
    sys.path.insert(0, str(ROOT_PORT))
import common  # noqa: E402
from vendor.hyro.model import load_upscaler  # noqa: E402

LEGAL_STEP = 17
DEFAULT_WEIGHTS = Path(r"V:\Tela_Models\temporal_desmear\weights\minimax_h3_temporal_upscaler_4x_desmear_v3_bf16.safetensors")
DOPEREF_CKPT = Path(r"V:\Tela_Models\temporal_desmear\weights\minimax_h3_hybrid_fl2va_ref2va_DopeRef_pruned_int8_convrot.safetensors")
FLASHGEN_LORA = Path(r"V:\Tela_Models\temporal_desmear\weights\minimax_h3_4step_lora_flashgen_v1.0_768p_fl2va_pruned_avg_rank_13_bf16.safetensors")
RETIME_EXE = common.ROOT / "bin_retime" / "tela_retime.exe"
TELA_MAX_SINGLE_WINDOW_FRAMES = 362

PASS2_SCHEDULES = {
    "distilled_2step": (0.80, 0.42, 0.0),
    "distilled_1step_desmear": (0.75, 0.0),
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ============================================================ timeline.py (1:1)
def tok_start_frame(token_idx: int) -> int:
    group, offset = divmod(token_idx, 5)
    return group * LEGAL_STEP + (0 if offset == 0 else 4 * (offset - 1) + 1)


def token_frame_spans(t_lat: int) -> list[tuple[int, int]]:
    return [(tok_start_frame(t), tok_start_frame(t + 1) - 1) for t in range(t_lat)]


def token_centers(t_lat: int) -> list[float]:
    return [(a + b) / 2.0 for a, b in token_frame_spans(t_lat)]


def legal_ceil(frames: int) -> int:
    k = max(2, -(-(int(frames) - 5) // LEGAL_STEP))
    return LEGAL_STEP * k + 5


def snap_holds(holds: list[int]) -> list[int]:
    snapped = [int(h) for h in holds]
    snapped[-1] += legal_ceil(sum(snapped)) - sum(snapped)
    return snapped


def temporal_insert_map(holds: list[int]):
    holds = snap_holds(holds)
    n_base = len(holds)
    if (n_base - 5) % LEGAL_STEP != 0 or n_base < 5:
        raise ValueError(f"Base clip has {n_base} frames (not 17k+5).")
    dilated = sum(holds)
    frame_map = [fi for fi, h in enumerate(holds) for _ in range(h)]
    t_base = (n_base - 5) // LEGAL_STEP * 5 + 2
    t_dil = (dilated - 5) // LEGAL_STEP * 5 + 2
    base_centers = token_centers(t_base)
    plan = []
    for first, last in token_frame_spans(t_dil):
        covered = frame_map[first:last + 1]
        target_t = sum(covered) / float(len(covered))
        pos = bisect.bisect_left(base_centers, target_t)
        if pos < len(base_centers) and base_centers[pos] == target_t:
            plan.append((target_t, pos, pos, 0.0, pos))
        elif pos <= 0:
            plan.append((target_t, 0, 0, 0.0, 0))
        elif pos >= len(base_centers):
            lt = len(base_centers) - 1
            plan.append((target_t, lt, lt, 0.0, lt))
        else:
            w = (target_t - base_centers[pos - 1]) / (base_centers[pos] - base_centers[pos - 1])
            plan.append((target_t, pos - 1, pos, w, -1))
    return holds, dilated, t_base, t_dil, plan


def recover_indices(holds: list[int]) -> list[int]:
    """Index of the first dilated pixel frame for each original world frame."""
    idx, pos = [], 0
    for h in holds:
        idx.append(pos)
        pos += int(h)
    return idx


def build_dilated_token_mask(holds: list[int], t_dil: int, h_lat: int, w_lat: int, channels: int = 24) -> torch.Tensor:
    """Exact HyRo _apply_block_mask: 1.0 on tokens touching any dilated (>1x) frame, 0.0 on untouched 1x tokens."""
    frame_map = [fi for fi, h in enumerate(holds) for _ in range(int(h))]
    mask = torch.zeros((channels, t_dil, h_lat, w_lat), dtype=torch.float32)
    for tok, (first, last) in enumerate(token_frame_spans(t_dil)):
        support = frame_map[first:last + 1]
        if any(holds[f] > 1 for f in support):
            mask[:, tok] = 1.0
    return mask


# ============================================================ motion scoring (__init__.py 1:1)
def step_motion_scores(diff_map: torch.Tensor) -> tuple[float, float, bool]:
    flat = diff_map.flatten().float()
    q25 = float(torch.quantile(flat, 0.25))
    q50 = float(torch.quantile(flat, 0.50))
    q98 = float(torch.quantile(flat, 0.98))
    q995 = float(torch.quantile(flat, 0.995))
    is_cut = (q25 >= 0.72 and q50 >= 0.85 and q50 >= 0.68 * max(q98, 1e-6))
    floor = min(q50, 0.38)
    sustained = max(0.0, q98 - floor)
    burst = max(sustained, 0.80 * sustained + 0.20 * max(0.0, q995 - floor))
    return sustained, burst, is_cut


def auto_block_metrics(video: torch.Tensor):
    vid = video.detach().float()
    if vid.ndim == 4:
        vid = vid.unsqueeze(0)
    token_count = vid.shape[2]
    world_len = (token_count - 2) // 5 * 17 + 5
    block_count = (token_count - 2) // 5 + 1
    sustained_lists: list[list[float]] = [[] for _ in range(block_count)]
    burst_lists: list[list[float]] = [[] for _ in range(block_count)]
    internal_gmeans = [0.0] * block_count
    seam_gmeans: list[list[float]] = [[] for _ in range(block_count)]

    for b in range(block_count - 1):
        base = 5 * b
        diff_4f = (vid[:, :, base + 2:base + 5] - vid[:, :, base + 1:base + 4]).pow(2).mean(dim=1).sqrt()
        step_means = []
        for step in range(3):
            sust, burst, is_cut = step_motion_scores(diff_4f[:, step])
            if is_cut:
                continue
            sustained_lists[b].append(sust)
            burst_lists[b].append(burst)
            step_means.append(float(diff_4f[:, step].mean()))
        internal_gmeans[b] = (sum(step_means) / len(step_means)) if step_means else 0.0

    for b in range(1, block_count):
        base = 5 * b
        diff_seam = (vid[:, :, base + 1:base + 2] - vid[:, :, base - 1:base]).pow(2).mean(dim=1).sqrt() * (4.0 / 5.0)
        seam_sust, seam_burst, seam_is_cut = step_motion_scores(diff_seam)
        if seam_is_cut:
            continue
        seam_mean = float(diff_seam.mean())
        if b < block_count - 1:
            prev_tail = sustained_lists[b - 1][-1] if sustained_lists[b - 1] else 0.0
            next_head = sustained_lists[b][0] if sustained_lists[b] else 0.0
            denom = max(prev_tail, next_head) + 0.08
            w_prev = min(1.0, (prev_tail + 0.08) / denom)
            w_next = min(1.0, (next_head + 0.08) / denom)
            sustained_lists[b - 1].append(seam_sust * w_prev)
            burst_lists[b - 1].append(seam_burst * w_prev)
            seam_gmeans[b - 1].append(seam_mean * w_prev)
            sustained_lists[b].append(seam_sust * w_next)
            burst_lists[b].append(seam_burst * w_next)
            seam_gmeans[b].append(seam_mean * w_next)
        else:
            sustained_lists[b - 1].append(seam_sust)
            burst_lists[b - 1].append(seam_burst)
            seam_gmeans[b - 1].append(seam_mean)
            sustained_lists[b].append(seam_sust)
            burst_lists[b].append(seam_burst)
            internal_gmeans[b] = seam_mean

    if block_count == 1:
        if token_count >= 2:
            diff_tail = (vid[:, :, 1:2] - vid[:, :, 0:1]).pow(2).mean(dim=1).sqrt() * (4.0 / 2.5)
            tail_sust, tail_burst, tail_is_cut = step_motion_scores(diff_tail)
            if not tail_is_cut:
                sustained_lists[0].append(tail_sust)
                burst_lists[0].append(tail_burst)
                internal_gmeans[0] = float(diff_tail.mean())
        else:
            return world_len, [0.0], [0.0], [0.0]

    scores, peak_steps, global_means = [], [], []
    for b in range(block_count):
        s_sorted = sorted(sustained_lists[b], reverse=True)
        b_sorted = sorted(burst_lists[b], reverse=True)
        scores.append(0.60 * s_sorted[0] + 0.40 * s_sorted[1] if len(s_sorted) >= 2 else (s_sorted[0] if s_sorted else 0.0))
        peak_steps.append(b_sorted[0] if b_sorted else 0.0)
        if seam_gmeans[b]:
            seam_avg = sum(seam_gmeans[b]) / len(seam_gmeans[b])
            global_means.append(0.75 * internal_gmeans[b] + 0.25 * seam_avg)
        else:
            global_means.append(internal_gmeans[b])
    return world_len, scores, peak_steps, global_means


def auto_adaptive_block_dilations(
    video: torch.Tensor,
    low_thresh: float = 0.72,
    mid_thresh: float = 0.82,
    high_thresh: float = 0.87,
    rel_ratio: float = 0.65,
    max_dilation: int = 4,
    max_avg_dilation: float | None = 2.40,
):
    world_len, scores, peak_steps, global_means = auto_block_metrics(video)
    clip_sust_peak = max(scores) if scores else 0.0
    low_gate = max(low_thresh, clip_sust_peak * rel_ratio)
    if max_dilation >= 4:
        mid_gate = max(mid_thresh, low_gate + 0.08)
        high_gate = max(high_thresh, mid_gate + 0.05)
    else:
        mid_gate = None
        high_gate = max(high_thresh, low_gate + 0.10)

    block_dilations = []
    last_block = len(scores) - 1
    for b, (score, peak_step, gmean) in enumerate(zip(scores, peak_steps, global_means)):
        is_short_tail = b == last_block and (world_len - b * 17) <= 5
        score_low = max(low_gate, 0.55) if is_short_tail else low_gate
        gmean_low = 1.05 if is_short_tail else 0.90
        if max_dilation >= 4:
            peak_mid = max(mid_gate, 0.75) if is_short_tail else mid_gate
            peak_high = max(high_gate, 0.92) if is_short_tail else high_gate
            gmean_mid = 1.18 if is_short_tail else 1.05
            gmean_high = 1.32 if is_short_tail else 1.20
            if peak_step >= peak_high or gmean >= gmean_high:
                dil = 4
            elif peak_step >= peak_mid or gmean >= gmean_mid:
                dil = 3
            elif score >= score_low or gmean >= gmean_low:
                dil = 2
            else:
                dil = 1
        else:
            peak_high = max(high_gate, 0.85) if is_short_tail else high_gate
            gmean_high = 1.25 if is_short_tail else 1.10
            if peak_step >= peak_high or gmean >= gmean_high:
                dil = 3
            elif score >= score_low or gmean >= gmean_low:
                dil = 2
            else:
                dil = 1
        block_dilations.append(dil)

    if max_avg_dilation is not None and len(block_dilations) >= 4:
        block_weights = [min(world_len, (i + 1) * 17) - i * 17 for i in range(len(block_dilations))]
        max_dilated = max(world_len, int(round(world_len * float(max_avg_dilation))))
        ranked_4x = sorted([i for i, d in enumerate(block_dilations) if d >= 4],
                           key=lambda i: (peak_steps[i], scores[i]), reverse=True)
        protected = set(ranked_4x[:2])
        while sum(d * w for d, w in zip(block_dilations, block_weights)) > max_dilated:
            chosen = None
            weak_2x = [i for i, d in enumerate(block_dilations) if d == 2 and i not in protected and (mid_gate is None or peak_steps[i] < mid_gate)]
            if weak_2x:
                chosen = min(weak_2x, key=lambda i: (peak_steps[i], scores[i]))
            else:
                high_c = [i for i, d in enumerate(block_dilations) if d >= 3 and i not in protected]
                if high_c:
                    chosen = min(high_c, key=lambda i: (peak_steps[i], scores[i]))
                else:
                    rem_2x = [i for i, d in enumerate(block_dilations) if d == 2 and i not in protected]
                    if rem_2x:
                        chosen = min(rem_2x, key=lambda i: (peak_steps[i], scores[i]))
                    else:
                        any_d = [i for i, d in enumerate(block_dilations) if d > 1]
                        if any_d:
                            chosen = min(any_d, key=lambda i: (peak_steps[i], scores[i]))
            if chosen is None:
                break
            block_dilations[chosen] -= 1

    gates = (round(low_gate, 3), round(mid_gate, 3), round(high_gate, 3)) if mid_gate is not None else (round(low_gate, 3), round(high_gate, 3))
    return world_len, block_dilations, [round(s, 3) for s in scores], [round(p, 3) for p in peak_steps], [round(g, 3) for g in global_means], gates


def dilations_to_holds(block_dilations: list[int], world_len: int) -> list[int]:
    holds: list[int] = []
    for b, dil in enumerate(block_dilations):
        holds.extend([int(dil)] * min(17, world_len - b * 17))
    return holds


# ============================================================ V3 latent expansion (temporal_checkpoint.py 1:1)
@torch.no_grad()
def expand_video_chunked(model, video: torch.Tensor, target_tokens: int, ratio: float, device, dtype,
                         t_embed_max: float | None = None) -> torch.Tensor:
    src_times = token_centers(video.shape[2])
    tgt_times = [c / ratio for c in token_centers(target_tokens)]
    out_t = len(tgt_times)
    out_hw = (video.shape[3], video.shape[4])
    needs_temporal = (float(ratio) != 1.0 or video.shape[2] != target_tokens)

    def _run_one(sub_v, sub_src, sub_tgt):
        x = sub_v.to(device=device, dtype=dtype)
        y = model.forward_temporal(
            x, target_hw=None, spatial_scale=1.0, ratio=ratio, needs_temporal=needs_temporal,
            source_times=sub_src, target_times=sub_tgt, t_embed_max=t_embed_max,
        )
        return y.float().cpu()

    if out_t > 40 and out_t * out_hw[0] * out_hw[1] > 110_000:
        t_in = int(video.shape[2])
        chunk_core, halo = 30, 5
        out_buf = torch.empty((video.shape[0], video.shape[1], out_t, out_hw[0], out_hw[1]), dtype=torch.float32)
        for c0 in range(0, out_t, chunk_core):
            c1 = min(out_t, c0 + chunk_core)
            w0, w1 = max(0, c0 - halo), min(out_t, c1 + halo)
            sub_tgt = tgt_times[w0:w1]
            t_lo, t_hi = float(sub_tgt[0]) - 6.0, float(sub_tgt[-1]) + 6.0
            s0 = 0
            while s0 + 5 < t_in and src_times[s0 + 5] <= t_lo:
                s0 += 5
            s1 = t_in
            while s1 - 1 > s0 + 2 and src_times[s1 - 2] >= t_hi:
                s1 -= 1
            if s1 - s0 < 2:
                s0 = max(0, (s0 // 5) * 5)
                s1 = min(t_in, max(s0 + 2, s1))
            sub_out = _run_one(video[:, :, s0:s1], src_times[s0:s1], sub_tgt)
            ks = c0 - w0
            out_buf[:, :, c0:c1] = sub_out[:, :, ks:ks + (c1 - c0)]
        return out_buf
    return _run_one(video, src_times, tgt_times)


def block_initialize_v3(source: torch.Tensor, block_dilations: list[int], world_len: int, model, info: dict,
                        device, dtype) -> tuple[torch.Tensor, list[int], str]:
    """Assemble expanded [1,24,t_dil,h,w] latent matching timeline.py exact snapped token count."""
    if source.ndim == 4:
        source = source.unsqueeze(0)
    count = source.shape[2]
    native_4x = bool(info.get("native_4x", False))
    eff_4x = "native_4x" if native_4x else "cascaded_2x2"
    holds_raw = dilations_to_holds(block_dilations, world_len)
    holds, dilated, t_base, t_dil, _ = temporal_insert_map(holds_raw)

    needed = sorted({d for d in block_dilations if d > 1})
    uniform_by_dil: dict[int, torch.Tensor] = {}
    slice_offset: dict[int, int] = {}
    n_blocks = len(block_dilations)
    for dil in needed:
        matching = [i for i, d in enumerate(block_dilations) if d == dil]
        s_blk, e_blk = max(0, matching[0] - 1), min(n_blocks - 1, matching[-1] + 1)
        if s_blk == 0 and e_blk == n_blocks - 1:
            sub_src, sub_world, tok_off = source, world_len, 0
        else:
            t0 = 5 * s_blk
            t1 = count if e_blk == n_blocks - 1 else 5 * (e_blk + 1) + 2
            sub_src = source[:, :, t0:t1]
            sub_world = (sub_src.shape[2] - 2) // 5 * 17 + 5
            tok_off = t0
        _, _, _, u_count, _ = temporal_insert_map([dil] * sub_world)
        if dil == 4 and eff_4x == "cascaded_2x2":
            _, _, _, half_c, _ = temporal_insert_map([2] * sub_world)
            half = expand_video_chunked(model, sub_src, half_c, 2.0, device, dtype)
            uniform_by_dil[dil] = expand_video_chunked(model, half, u_count, 2.0, device, dtype)
        elif dil == 4 and eff_4x == "native_4x":
            uniform_by_dil[dil] = expand_video_chunked(model, sub_src, u_count, 4.0, device, dtype, t_embed_max=3.0)
        else:
            uniform_by_dil[dil] = expand_video_chunked(model, sub_src, u_count, float(dil), device, dtype)
        slice_offset[dil] = tok_off

    pieces = []
    for b, token in enumerate(range(0, count, 5)):
        dil = block_dilations[b]
        if dil > 1:
            uv = uniform_by_dil[dil]
            lt = token - slice_offset[dil]
            first = lt * dil
            end = first + 5 * dil if token + 5 < count else uv.shape[2]
            pieces.append(uv[:, :, first:end])
        else:
            pieces.append(source[:, :, token:token + 5].float().cpu())

    expanded = torch.cat(pieces, dim=2)
    # _snap_holds pads the final hold to hit 17k+5 (t_dil). Match exact length via tail replicate/trim.
    if expanded.shape[2] < t_dil:
        pad = expanded[:, :, -1:].repeat(1, 1, t_dil - expanded.shape[2], 1, 1)
        expanded = torch.cat([expanded, pad], dim=2)
    elif expanded.shape[2] > t_dil:
        expanded = expanded[:, :, :t_dil]
    return expanded, holds, eff_4x


def build_stretched_wav(src_wav: Path, dst_wav: Path, ratio: float) -> None:
    """Time-stretch Pass-1 wav onto dilated clock (pitch preserved) using ffmpeg atempo chain."""
    if abs(ratio - 1.0) < 1e-4:
        dst_wav.write_bytes(src_wav.read_bytes())
        return
    tempo = 1.0 / ratio  # ratio > 1 => slower audio (longer duration)
    chain = []
    while tempo < 0.5:
        chain.append("atempo=0.5")
        tempo /= 0.5
    while tempo > 2.0:
        chain.append("atempo=2.0")
        tempo /= 2.0
    chain.append(f"atempo={tempo:.6f}")
    common.run([common.FFMPEG, "-y", "-v", "error", "-i", src_wav, "-af", ",".join(chain), "-ar", common.SAMPLE_RATE, "-ac", "2", dst_wav])


def select_mode_dilations(
    latent: torch.Tensor, mode: str, *, max_avg_dilation: float | None = None
) -> tuple[int, list[int], list[float], list[float], list[float], tuple]:
    if mode == "auto_adaptive_4x":
        cap = 2.40 if max_avg_dilation is None else float(max_avg_dilation)
        return auto_adaptive_block_dilations(latent, low_thresh=0.72, mid_thresh=0.82, high_thresh=0.87, max_dilation=4, max_avg_dilation=cap)
    if mode == "auto_adaptive_4x_bursts":
        cap = 1.85 if max_avg_dilation is None else float(max_avg_dilation)
        return auto_adaptive_block_dilations(latent, low_thresh=0.76, mid_thresh=0.85, high_thresh=0.88, max_dilation=4, max_avg_dilation=cap)
    if mode.startswith("full_"):
        d = int(mode[-2])
        world_len, scores, peaks, gmeans = auto_block_metrics(latent)
        return world_len, [d] * len(scores), scores, peaks, gmeans, (float(d),)
    raise ValueError(f"Unsupported mode: {mode}")


def main() -> None:
    ap = argparse.ArgumentParser(description="HyRo34 V3 temporal latent upscaler (standalone Tela port).")
    ap.add_argument("--latent", required=True, type=Path)
    ap.add_argument("--video", required=True, type=Path)
    ap.add_argument("--prompt", required=True, type=Path)
    ap.add_argument("--ref", action="append", type=Path, default=[])
    ap.add_argument("--width", type=int, required=True)
    ap.add_argument("--height", type=int, required=True)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--weights", type=Path, default=DEFAULT_WEIGHTS)
    ap.add_argument("--mode", choices=("auto_adaptive_4x", "auto_adaptive_4x_bursts", "full_2x", "full_3x", "full_4x"), default="auto_adaptive_4x")
    ap.add_argument("--pass2", choices=tuple(PASS2_SCHEDULES), default="distilled_2step")
    ap.add_argument("--seed", type=int, default=24124)
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--preset", choices=("author_ultra_v2", "legacy_turbo8"), default="author_ultra_v2")
    ap.add_argument("--exe", type=Path, default=None)
    ap.add_argument("--checkpoint", type=Path, default=None)
    ap.add_argument("--lora", action="append", default=None, help="Override LoRA spec (repeatable).")
    ap.add_argument("--shift", default=None)
    ap.add_argument("--video-vae", type=Path, default=common.VIDEO_VAE)
    ap.add_argument("--video-vae-decode", type=Path, default=common.VIDEO_VAE_DECODE)
    ap.add_argument("--ref-image-size", default="comfy_max")
    ap.add_argument("--max-avg-dilation", type=float, default=None, help="Override average dilation cap for auto_adaptive_4x* modes (default 2.40 / 1.85).")
    ap.add_argument("--freeze-1x", type=int, choices=(-1, 0, 1), default=-1, help="Native DiT noise_mask freeze for 1x blocks (-1=preset default, 1=on, 0=off).")
    ap.add_argument("--freeze-1x-blocks", action="store_true", help="Also copy Pass-1 pixels verbatim on untouched 1x blocks after decode.")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.preset == "author_ultra_v2":
        exe = args.exe or RETIME_EXE
        checkpoint = args.checkpoint or DOPEREF_CKPT
        loras = args.lora if args.lora is not None else [f"{FLASHGEN_LORA}:0.95:branch"]
        shift = args.shift or "12/3"
        use_native_mask = True
    else:
        exe = args.exe or (common.BIN / "tela.exe")
        checkpoint = args.checkpoint or common.CHECKPOINT
        loras = args.lora if args.lora is not None else [f"{common.TURBO8_LORA}:0.8:branch"]
        shift = args.shift or "6/6"
        use_native_mask = False
    if args.freeze_1x >= 0:
        use_native_mask = bool(args.freeze_1x)

    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    t_total = time.perf_counter()

    lat = common.load_latent(args.latent)  # [24,T,h,w]
    w, h, n_orig = common.video_info(args.video)
    assert (w, h) == (args.width, args.height), f"Video {w}x{h} != {args.width}x{args.height}"
    world_len, block_dils, scores, peaks, gmeans, gates = select_mode_dilations(
        lat, args.mode, max_avg_dilation=args.max_avg_dilation
    )
    holds_raw = dilations_to_holds(block_dils, world_len)
    holds, dilated, t_base, t_dil, _ = temporal_insert_map(holds_raw)
    sigmas = PASS2_SCHEDULES[args.pass2]
    knots = ",".join(map(str, sigmas))

    print(f"[hyro] preset={args.preset} world_len={world_len} (orig={n_orig}) block_dils={block_dils} scores={scores} peaks={peaks} gmeans={gmeans} gates={gates}")
    print(f"[hyro] dilated={dilated}f ({t_base}->{t_dil} latent tok, avg={sum(holds)/len(holds):.2f}x) pass2={args.pass2} knots={knots} shift={shift} mask={use_native_mask}")

    if dilated > TELA_MAX_SINGLE_WINDOW_FRAMES:
        print(f"[hyro] NOTE: dilated={dilated}f > single-window limit {TELA_MAX_SINGLE_WINDOW_FRAMES}f; tela windowed pass will engage (window-frames={TELA_MAX_SINGLE_WINDOW_FRAMES}, overlap=22).")

    if args.dry_run:
        canvas_p = out / "expanded_canvas.safetensors"
        aud_p = out / "stretched_audio.wav"
        p2_p = out / "pass2_raw.mp4"
        spec = common.RenderSpec(
            canvas=canvas_p, prompt=args.prompt, refs=args.ref, width=args.width, height=args.height,
            frames=dilated, knots=knots, out=p2_p, audio=aud_p, seed=args.seed,
            exe=exe, checkpoint=checkpoint, loras=loras, shift=shift,
            video_vae=args.video_vae, video_vae_decode=args.video_vae_decode,
            ref_image_size=args.ref_image_size,
            extra=[] if dilated <= TELA_MAX_SINGLE_WINDOW_FRAMES else ["--window-frames", str(TELA_MAX_SINGLE_WINDOW_FRAMES), "--window-overlap", "22"],
        )
        print(f"[hyro] DRY-RUN planned canvas=[24,{t_dil},{lat.shape[2]},{lat.shape[3]}], final={n_orig}f @ 24fps")
        print("[hyro] DRY-RUN spec:", spec)
        return

    stages: dict[str, float] = {}
    t0 = time.perf_counter()
    use_cuda = args.device.startswith("cuda") and torch.cuda.is_available()
    dev = torch.device(args.device if use_cuda else "cpu")
    dtype = torch.bfloat16 if use_cuda else torch.float32
    model, info = load_upscaler(args.weights, device=dev, dtype=dtype)
    print(f"[hyro] Loaded V3 ({info['tensors']} tensors, native_4x={info['native_4x']}, dtype={dtype}, dev={dev})")

    needs_temporal = any(d > 1 for d in block_dils)
    if needs_temporal:
        expanded, holds, eff_4x = block_initialize_v3(lat, block_dils, world_len, model, info, dev, dtype)
    else:
        expanded, eff_4x = lat.unsqueeze(0), "passthrough"
    del model
    if use_cuda:
        torch.cuda.empty_cache()
    stages["expand_v3_s"] = round(time.perf_counter() - t0, 3)

    canvas_p = out / "expanded_canvas.safetensors"
    active_tokens = t_dil
    if use_native_mask and needs_temporal:
        vmask = build_dilated_token_mask(holds, t_dil, int(lat.shape[2]), int(lat.shape[3]), channels=int(lat.shape[0]))
        active_tokens = int((vmask[0, :, 0, 0] > 0.5).sum().item())
        print(f"[hyro] native DiT noise_mask: {active_tokens}/{t_dil} video tokens active (1x blocks frozen at 0.0)")
        save_file({"video": expanded[0].float().contiguous(), "mask": vmask.contiguous()}, str(canvas_p))
    else:
        common.save_canvas(expanded, canvas_p)
    del expanded

    t0 = time.perf_counter()
    pass1_wav = out / "pass1_audio.wav"
    common.extract_audio(args.video, pass1_wav)
    stretched_wav = out / "stretched_audio.wav"
    import derope_port  # piecewise phase-vocoder matching per-block hold_map (pitch kept)
    aud_x, aud_sr = derope_port.wav_to_tensor(pass1_wav)
    aud_y = derope_port.audio_smear(aud_x, aud_sr, holds, common.FPS)
    derope_port.tensor_to_wav(stretched_wav, aud_y, aud_sr, int(round(dilated / float(common.FPS) * aud_sr)))
    stages["audio_prep_s"] = round(time.perf_counter() - t0, 3)

    p2_raw = out / "pass2_raw.mp4"
    extra = []
    if dilated > TELA_MAX_SINGLE_WINDOW_FRAMES:
        extra = ["--window-frames", str(TELA_MAX_SINGLE_WINDOW_FRAMES), "--window-overlap", "22"]
    spec = common.RenderSpec(
        canvas=canvas_p, prompt=args.prompt, refs=args.ref, width=args.width, height=args.height,
        frames=dilated, knots=knots, out=p2_raw, audio=stretched_wav, seed=args.seed, extra=extra,
        exe=exe, checkpoint=checkpoint, loras=loras, shift=shift,
        video_vae=args.video_vae, video_vae_decode=args.video_vae_decode,
        ref_image_size=args.ref_image_size,
    )
    if not needs_temporal:
        print("[hyro] Calm 1x clip -> skipping Pass 2 (passthrough).")
        res = {"seconds": 0.0, "cmd": [], "perf": [], "log": ""}
        common.mux(args.video, pass1_wav, out / "final.mp4", n_orig)
    else:
        res = common.tela_render(spec)
        stages["pass2_tela_s"] = round(res["seconds"], 3)
        t0 = time.perf_counter()
        p2_frames = common.read_frames(p2_raw)
        rec_idx = recover_indices(holds)[:n_orig]
        rec_idx = [min(i, len(p2_frames) - 1) for i in rec_idx]
        recovered = p2_frames[rec_idx]
        if args.freeze_1x_blocks:
            src_frames = common.read_frames(args.video)
            for fi in range(min(n_orig, len(src_frames))):
                if holds[fi] <= 1:
                    recovered[fi] = src_frames[fi]
        rec_raw = out / "recovered_raw.mp4"
        common.write_frames(recovered, rec_raw, lossless=True)
        common.mux(rec_raw, pass1_wav, out / "final.mp4", n_orig)
        stages["recover_mux_s"] = round(time.perf_counter() - t0, 3)

    stages["total_s"] = round(time.perf_counter() - t_total, 3)
    meta = {
        "method": "hyro34_v3",
        "preset": args.preset,
        "license": "Base weights George0667 CC BY-NC 4.0 (non-commercial only); LBH architecture MIT",
        "mode": args.mode,
        "pass2_schedule": args.pass2,
        "knots": knots,
        "eff_4x": eff_4x,
        "world_len": world_len,
        "orig_frames": n_orig,
        "dilated_frames": dilated,
        "t_base": t_base,
        "t_dil": t_dil,
        "active_tokens": active_tokens,
        "native_noise_mask": bool(use_native_mask and needs_temporal),
        "block_dilations": block_dils,
        "scores": scores,
        "peaks": peaks,
        "gmeans": gmeans,
        "gates": list(gates),
        "holds": holds,
        "seed": args.seed,
        "exe": str(exe),
        "checkpoint": str(checkpoint),
        "loras": loras,
        "shift": shift,
        "video_vae": str(args.video_vae),
        "video_vae_decode": str(args.video_vae_decode),
        "ref_image_size": args.ref_image_size,
        "freeze_1x_blocks": bool(args.freeze_1x_blocks),
        "size": [args.width, args.height],
        "stages": stages,
        "tela_cmd": res["cmd"],
        "tela_perf": res["perf"],
        "sha256": {
            "latent": sha256_file(args.latent),
            "video": sha256_file(args.video),
            "weights": sha256_file(args.weights),
            "final": sha256_file(out / "final.mp4"),
        },
        "deviations": [
            "Pass 2 uses author_ultra_v2 stack (DopeRef int8 + FlashGen r13 0.95:branch + shift 12/3 + native DiT 1x-block mask=0 + piecewise audio_smear) via isolated bin_retime/tela_retime.exe."
            if args.preset == "author_ultra_v2"
            else "Legacy preset: FL2VA int8 + Turbo 8step 0.8:branch + shift 6/6, no temporal noise_mask.",
            "Uses stock causal H3 Video VAE (int8:bf16) instead of ComfyUI Sol-H3-VAE (decoder.blocks.* not implemented in tela v0.5.26), matching HyRo34 README stock-VAE option and keeping decoder apples-to-apples with X0/De-RoPE.",
            "No Pass-3 spatial upscale (pure temporal de-smear comparison).",
        ],
    }
    common.write_run_json(out / "run.json", meta)
    print(f"[hyro] DONE -> {out / 'final.mp4'} ({stages})")


if __name__ == "__main__":
    main()
