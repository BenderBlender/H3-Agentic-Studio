"""MAINodes "Motion Lab / De-RoPE" temporal de-smear, ported to the standalone Tela pipeline.

Specification (code is NOT imported, NOT run): ComfyUI-MAINodes @ bc8fb6d, motion.py
(H3JerkOracle, H3ManualHoldMap, H3TimeSmear, H3V2VInit, H3InjectSchedule, H3ExactRecover,
H3AudioSmear, H3AudioRecover) and examples/motion_pipeline_ref2va_audioinit_api.json (the
recommended graph: pass 1 base 12 steps -> oracle -> smear -> pass 2 turbo LoRA, beta schedule,
total_steps 6, inject 0.45 -> exact recover; audio seeded with the smeared pass-1 track; the
shipped final keeps the pass-1 audio, a second final carries pass 2's recovered foley).

Pipeline here (pass 1 = our existing draft):
  draft latent  --JerkOracle-->  hold_map (per world frame, integer holds, C1 ramps)
  draft frames  --TimeSmear-->   smeared.mp4 (lossless, 17k+5 frames, tail pad in the last hold)
  draft audio   --AudioSmear-->  smeared_audio.wav (phase vocoder, pitch kept)
  tela render --canvas smeared.mp4 --knots <InjectSchedule sigmas> --audio smeared_audio.wav
  pass-2 frames --ExactRecover-> first frame of every hold group -> original count @ 24 fps
  final = recovered video + pass-1 audio (original default), plus seeded-foley variant.

`--no-holds` is the control X0: identical V2V pass (same knots/prompt/refs/seed) on the
unmodified draft (all holds 1, so smear/recover are identities).

Pure functions in this file are CPU-only and unit-tested in tests/test_derope.py.
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import math
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

LEGAL_STEP = 17          # legal pixel lengths are 17k+5
COST_EXP = 1.7           # per-step cost ~ tokens**1.7 (MAINodes measurement, report only)
H3_FLOW_SHIFT = 12.0     # ComfyUI MiniMax-H3 ModelSamplingDiscreteFlow(shift=12, multiplier=1000)
# Longest single-window render documented in this repo (Dead Heat 15 s / 362 f at 736x1312,
# 0.97 MP; our 1344x576 is 0.77 MP). Longer smears need the original's window mode.
TELA_MAX_SINGLE_WINDOW_FRAMES = 362


# =============================================================== H3 token clock (motion.py 1:1)
def _tok_start_frame(t: int) -> int:
    c, i = divmod(t, 5)
    return c * 17 + (0 if i == 0 else 4 * (i - 1) + 1)


def _frame_token(f: int, t_lat: int) -> int:
    for t in range(t_lat - 1, -1, -1):
        if _tok_start_frame(t) <= f:
            return t
    return 0


def _legal_ceil(n: int) -> int:
    k = max(2, -(-(n - 5) // LEGAL_STEP))
    return LEGAL_STEP * k + 5


def _token_count(frames: int) -> int:
    return (_legal_ceil(frames) - 5) // LEGAL_STEP * 5 + 2


def _cost_report(world_len, dilated, fps=24, tail=""):
    world_len = max(1, int(world_len))
    dilated = max(world_len, int(dilated))
    t_world, t_dil = _token_count(world_len), _token_count(dilated)
    time_x = (t_dil / t_world) ** COST_EXP
    rep = (f"{world_len}f ({world_len / fps:.1f}s) -> {dilated}f ({dilated / fps:.1f}s) effective regen, "
           f"{dilated / world_len:.2f}x frames / {time_x:.1f}x time per step; tokens {t_world} -> {t_dil}")
    return rep + (f"; {tail}" if tail else "")


# =============================================================== H3JerkOracle (motion.py 1:1)
def _phase_norm(prof):
    """Divide out the (1,4,4,4,4) grid bias so tokens are comparable."""
    for ph in range(5):
        m = prof[ph::5].mean()
        if m > 0:
            prof[ph::5] /= m
    return prof


def _value_profile(v, order):
    j = np.abs(np.diff(v, n=order, axis=2)).mean(axis=(0, 1, 3, 4))
    lead = order // 2
    return np.pad(j, (lead, v.shape[2] - len(j) - lead), mode="edge")


def _trajectory_profile(v, order=3):
    e = np.abs(v).mean(axis=(0, 1))
    e = e - e.min(axis=(1, 2), keepdims=True)
    tot = e.sum(axis=(1, 2)) + 1e-8
    ys = np.arange(e.shape[1], dtype=np.float64)[None, :, None]
    xs = np.arange(e.shape[2], dtype=np.float64)[None, None, :]
    cy = (e * ys).sum(axis=(1, 2)) / tot
    cx = (e * xs).sum(axis=(1, 2)) / tot
    path = np.stack([cy, cx], axis=1)
    j = np.linalg.norm(np.diff(path, n=order, axis=0), axis=1)
    lead = order // 2
    return np.pad(j, (lead, path.shape[0] - len(j) - lead), mode="edge")


def _camera_compensate(v, max_shift=3):
    T = v.shape[2]
    out = np.empty_like(v)
    out[:, :, 0] = v[:, :, 0]
    dy = dx = 0
    for t in range(1, T):
        prev, cur = out[:, :, t - 1], v[:, :, t]
        best, bs = None, (dy, dx)
        for sy in range(dy - max_shift, dy + max_shift + 1):
            for sx in range(dx - max_shift, dx + max_shift + 1):
                err = float(np.abs(np.roll(cur, (sy, sx), axis=(-2, -1)) - prev).mean())
                if best is None or err < best:
                    best, bs = err, (sy, sx)
        dy, dx = bs
        out[:, :, t] = np.roll(cur, (dy, dx), axis=(-2, -1))
    return out


PROFILE_MODES = {
    "value_d3": ("value", 3),        # "value |d3| (default)"
    "value_d1": ("value", 1),        # "value |d1| (energy baseline)"
    "trajectory_d3": ("traj", 3),    # "trajectory centroid |d3|"
    "camvalue_d3": ("camvalue", 3),  # "value |d3| camera-compensated"
}

ORACLE_PRESETS = {
    "balanced": {"q": 0.75, "d_max": 4, "ramp": True},      # graph default "balanced (default)"
    "max_quality": {"q": 0.70, "d_max": 4, "ramp": True},
    "economy": {"q": 0.85, "d_max": 3, "ramp": True},
}


def jerk_profile(z: torch.Tensor | np.ndarray, mode: str = "value_d3", phase_norm: bool = True) -> np.ndarray:
    """z: video latent [1,24,T,h,w] or [24,T,h,w] -> per-token profile (T,)."""
    v = z.detach().float().cpu().numpy() if isinstance(z, torch.Tensor) else np.asarray(z, np.float32)
    if v.ndim == 4:
        v = v[None]
    kind, order = PROFILE_MODES[mode]
    if kind == "camvalue":
        prof = _value_profile(_camera_compensate(v), order)
    else:
        prof = _value_profile(v, order) if kind == "value" else _trajectory_profile(v, order)
    return _phase_norm(prof) if phase_norm else prof


def _profile_to_plan(prof, length, q, d_max, ramp, bridge):
    prof = np.asarray(prof, dtype=np.float64)
    t_lat = len(prof)
    thr = np.quantile(prof, q)
    tok_d = np.where(prof >= thr, d_max, 1).astype(int)
    if bridge:
        hot = np.where(tok_d == d_max)[0]
        for a, b in zip(hot[:-1], hot[1:]):
            if 1 < b - a <= bridge:
                tok_d[a:b + 1] = d_max
    if ramp:
        for _ in range(d_max - 1):
            left = np.concatenate([[1], tok_d[:-1]])
            right = np.concatenate([tok_d[1:], [1]])
            tok_d = np.maximum(tok_d, np.maximum(left, right) - 1)
    holds = [int(tok_d[_frame_token(f, t_lat)]) for f in range(length)]
    segs, t0 = [], 0
    for t in range(1, t_lat + 1):
        if t == t_lat or tok_d[t] != tok_d[t0]:
            if tok_d[t0] > 1:
                segs.append(f"{t0}:{t}:{int(tok_d[t0])}")
            t0 = t
    hot = np.where(tok_d > 1)[0]
    if len(hot):
        w0 = (_tok_start_frame(int(hot.min())) // 17) * 17
        w1 = min(length, _tok_start_frame(min(int(hot.max()) + 1, t_lat - 1)) + 4)
        wlen = _legal_ceil(w1 - w0)
        wlen = min(wlen, length - w0) if w0 + wlen > length else wlen
    else:
        w0, wlen = 0, length
    return holds, ",".join(segs), int(w0), int(wlen), tok_d


def jerk_oracle(z, length: int, q: float = 0.75, d_max: int = 4, ramp: bool = True, bridge: int = 8,
                mode: str = "value_d3", abstain_below: float = 0.0, protect_tail: int = 0, fps: int = 24) -> dict:
    """H3JerkOracle.read (minimax-h3 profile). Returns hold_map dict + diagnostics."""
    prof = jerk_profile(z, mode)
    t_lat = len(prof)
    if t_lat != _token_count(length) and t_lat != (length - 5) // 17 * 5 + 2:
        raise ValueError(f"latent has {t_lat} tokens, length {length} implies {_token_count(length)}")
    contrast = float(prof.max() / max(prof.mean(), 1e-8))
    if abstain_below > 0.0 and contrast < abstain_below:
        return {"hold_map": {"holds": [1] * length, "world_len": length}, "segments": "", "window_start": 0,
                "window_len": length, "profile": prof.tolist(), "token_holds": [1] * t_lat, "contrast": contrast,
                "report": _cost_report(length, _legal_ceil(length), fps,
                                       f"abstained, profile contrast {contrast:.2f} < {abstain_below:g}")}
    holds, segs, w0, wlen, tok_d = _profile_to_plan(prof, length, q, d_max, ramp, bridge)
    if protect_tail:
        for i in range(max(0, len(holds) - int(protect_tail)), len(holds)):
            holds[i] = 1
    n_held = sum(1 for h in holds if h > 1)
    return {"hold_map": {"holds": holds, "world_len": length}, "segments": segs, "window_start": w0,
            "window_len": wlen, "profile": [float(v) for v in prof], "token_holds": [int(v) for v in tok_d],
            "contrast": contrast,
            "report": _cost_report(length, _legal_ceil(sum(holds)), fps,
                                   f"{n_held} of {length} frames held, peak x{int(tok_d.max())}")}


# =============================================================== H3ManualHoldMap (motion.py 1:1)
def _compile_hold_map(frame_holds, length, ramp, bridge):
    t_lat = 0
    while _tok_start_frame(t_lat) < length:
        t_lat += 1
    tok_d = np.ones(t_lat, int)
    for t in range(t_lat):
        f0, f1 = _tok_start_frame(t), min(_tok_start_frame(t + 1), length)
        if f1 > f0:
            tok_d[t] = int(np.max(frame_holds[f0:f1]))
    d_peak = int(tok_d.max())
    if bridge and d_peak > 1:
        hot = np.where(tok_d == d_peak)[0]
        for a, b in zip(hot[:-1], hot[1:]):
            if 1 < b - a <= bridge:
                tok_d[a:b + 1] = d_peak
    if ramp and d_peak > 1:
        for _ in range(d_peak - 1):
            left = np.concatenate([[1], tok_d[:-1]])
            right = np.concatenate([tok_d[1:], [1]])
            tok_d = np.maximum(tok_d, np.maximum(left, right) - 1)
    holds = [int(tok_d[_frame_token(f, t_lat)]) for f in range(length)]
    segs, t0 = [], 0
    for t in range(1, t_lat + 1):
        if t == t_lat or tok_d[t] != tok_d[t0]:
            if tok_d[t0] > 1:
                segs.append(f"{t0}:{t}:{int(tok_d[t0])}")
            t0 = t
    return holds, ",".join(segs), t_lat


def manual_hold_map(length: int, ranges: str, hold: int = 4, ramp: bool = True, bridge: int = 8, fps: int = 24,
                    oracle_holds: list[int] | None = None) -> dict:
    """H3ManualHoldMap.build: solo mode (ranges at `hold`) or gate mode (oracle holds kept inside ranges)."""
    spans = []
    for part in ranges.split(","):
        part = part.strip()
        if not part:
            continue
        h = hold
        if ":" in part:
            part, hs = part.rsplit(":", 1)
            h = max(1, int(hs))
        a_s, b_s = part.split("-")

        def to_frame(v):
            v = v.strip().lower()
            return int(round(float(v[:-1]) * fps)) if v.endswith("s") else int(v)

        a, b = max(0, to_frame(a_s)), min(length - 1, to_frame(b_s))
        assert a <= b, f"empty range '{part}' after clamping to the clip"
        spans.append((a, b, h))
    wired = oracle_holds is not None
    assert spans or wired, "give at least one range, e.g. '36-60' or '1.5s-2.4s:4' (or the oracle)"
    frame_holds = np.ones(length, int)
    if wired:
        assert len(oracle_holds) == length, (len(oracle_holds), length)
        if not spans:
            frame_holds[:] = oracle_holds
        for a, b, _ in spans:
            frame_holds[a:b + 1] = oracle_holds[a:b + 1]
    else:
        for a, b, h in spans:
            frame_holds[a:b + 1] = h
    holds, segments, _ = _compile_hold_map(frame_holds, length, ramp, bridge)
    return {"hold_map": {"holds": holds, "world_len": length}, "segments": segments,
            "report": _cost_report(length, _legal_ceil(sum(holds)), fps)}


# =============================================================== H3TimeSmear / H3ExactRecover (1:1)
MAX_END_TAIL = LEGAL_STEP


def _hold_runs(holds):
    runs = []
    for h in holds:
        if runs and runs[-1][0] == h:
            runs[-1][1] += 1
        else:
            runs.append([int(h), 1])
    return [(r, c) for r, c in runs]


def _hold_runs_str(holds):
    return "+".join(f"[{r}]*{c}" for r, c in _hold_runs(holds))


def expand_hold_map_to_end(holds):
    holds = [int(h) for h in holds]
    assert holds and min(holds) >= 1, "hold counts are >= 1"
    n = len(holds)
    tail = 0
    while tail < n and holds[n - 1 - tail] == 1:
        tail += 1
    if tail == 0 or tail == n or tail > MAX_END_TAIL:
        return holds, None
    start = n - tail - 1
    r = holds[start]
    while start > 0 and holds[start - 1] == r:
        start -= 1
    out = holds[:start] + [r] * (n - start)
    m = n - start
    q, rem = divmod(_legal_ceil(sum(out)) - sum(out), m)
    for i in range(start, n):
        out[i] += q
    for i in range(n - rem, n):
        out[i] += 1
    note = (f"expand_to_end: rewrote the hold map so the final expansion span runs to world frame {n - 1}. "
            f"{_hold_runs_str(holds)} ({sum(holds)}f) -> {_hold_runs_str(out)} ({sum(out)}f)")
    return out, note


def time_smear_plan(n: int, holds: list[int] | None = None, dilation: int = 4, expand_to_end: bool = True,
                    fps: int = 24) -> dict:
    """H3TimeSmear.smear without the pixels: returns the gather index + hold_map_used.

    Padding policy (original): the 17k+5 tail pad is added to the LAST hold
    (`holds[-1] += target - sum(holds)`), i.e. extra copies of the last world frame.
    """
    uniform = holds is None
    holds = [dilation] * n if uniform else [int(h) for h in holds]
    assert len(holds) == n, f"hold map covers {len(holds)} frames, batch has {n}"
    note = None
    if expand_to_end:
        holds, note = expand_hold_map_to_end(holds)
    target = _legal_ceil(sum(holds))
    n_held = sum(1 for h in holds if h > 1)
    pad = target - sum(holds)
    holds = list(holds)
    holds[-1] += pad
    idx = np.array([i for i, h in enumerate(holds) for _ in range(h)], dtype=np.int64)
    mode = f"uniform x{dilation}" if uniform else f"adaptive, {n_held} of {n} frames held"
    report = _cost_report(n, target, fps, mode) + (("\n" + note) if note else "")
    return {"index": idx, "hold_map_used": {"holds": holds, "world_len": n}, "length": int(target),
            "tail_pad_frames": int(pad), "expand_to_end_note": note, "report": report}


def exact_recover_indices(holds_used: list[int], total: int | None = None) -> np.ndarray:
    """H3ExactRecover: index of the first frame of every hold group."""
    starts, cur = [], 0
    for h in holds_used:
        starts.append(cur)
        cur += int(h)
    if total is not None:
        assert cur == total, (cur, total)
    return np.asarray(starts, dtype=np.int64)


# =============================================================== audio (H3AudioSmear / H3AudioRecover)
def phase_vocoder(spec: torch.Tensor, rate: float, phase_advance: torch.Tensor) -> torch.Tensor:
    """torchaudio.functional.phase_vocoder, re-implemented (torchaudio is not installed here)."""
    if rate == 1.0:
        return spec
    shape = spec.size()
    spec = spec.reshape([-1] + list(shape[-2:]))
    real_dtype = torch.real(spec).dtype
    time_steps = torch.arange(0, spec.size(-1), rate, device=spec.device, dtype=real_dtype)
    alphas = time_steps % 1.0
    phase_0 = spec[..., :1].angle()
    spec = torch.nn.functional.pad(spec, [0, 2])
    s0 = spec.index_select(-1, time_steps.long())
    s1 = spec.index_select(-1, (time_steps + 1).long())
    angle_0, angle_1 = s0.angle(), s1.angle()
    norm_0, norm_1 = s0.abs(), s1.abs()
    phase = angle_1 - angle_0 - phase_advance
    phase = phase - 2 * math.pi * torch.round(phase / (2 * math.pi))
    phase = phase + phase_advance
    phase = torch.cat([phase_0, phase[..., :-1]], dim=-1)
    phase_acc = torch.cumsum(phase, -1)
    mag = alphas * norm_1 + (1 - alphas) * norm_0
    out = torch.polar(mag, phase_acc)
    return out.reshape(shape[:-2] + out.shape[1:])


def _vocoder_rate_for(spec, rate, hop, need):
    n_in = spec.shape[-1]
    if n_in <= 0 or need <= 0:
        return rate
    return min(float(rate), (n_in * hop) / float(need))


def _runs(holds):
    runs = []
    for h in holds:
        if runs and runs[-1][0] == h:
            runs[-1][1] += 1
        else:
            runs.append([int(h), 1])
    return runs


def _xfade_concat(segs, joins):
    parts = []
    for seg, f in zip(segs, joins):
        if f:
            t = torch.arange(1, f + 1, dtype=seg.dtype) / f
            prev = parts[-1].clone()
            prev[:, -f:] = prev[:, -f:] * torch.cos(t * (math.pi / 2)) + seg[:, :f] * torch.sin(t * (math.pi / 2))
            parts[-1] = prev
        parts.append(seg[:, f:])
    return torch.cat(parts, dim=1)


def audio_smear(x: torch.Tensor, sr: int, holds: list[int], fps: int = 24) -> torch.Tensor:
    """H3AudioSmear.smear. x: [C, N] float world-clock track -> dilated-clock track."""
    x = x.float()
    n = x.shape[1]
    n_fft, hop = 2048, 512
    window = torch.hann_window(n_fft)
    phase_adv = torch.linspace(0, math.pi * hop, n_fft // 2 + 1)[..., None]
    spf = sr / float(fps)
    xfade = max(1, int(round(0.005 * sr)))
    segs, joins, cursor, prev_tgt = [], [], 0.0, 0
    for h, count in _runs(holds):
        src = count * spf
        tgt = int(round(h * count * spf))
        s0, s1 = int(round(cursor)), int(round(cursor + src))
        cursor += src
        f = 0 if not segs else min(xfade, tgt, prev_tgt, s0 * max(h, 1))
        prev_tgt = tgt
        seg = x[:, s0 - max(1, f // max(h, 1)):min(s1, n)] if f else x[:, s0:min(s1, n)]
        if seg.shape[1] == 0:
            segs.append(torch.zeros(x.shape[0], tgt))
            joins.append(0)
            continue
        if h > 1:
            spec = torch.stft(seg, n_fft, hop, window=window, return_complex=True)
            spec = phase_vocoder(spec, _vocoder_rate_for(spec, 1.0 / float(h), hop, f + tgt), phase_adv)
            seg = torch.istft(spec, n_fft, hop, window=window, length=f + tgt)
        if seg.shape[1] < f + tgt:
            seg = torch.nn.functional.pad(seg, (0, f + tgt - seg.shape[1]))
        segs.append(seg[:, :f + tgt])
        joins.append(f)
    return _xfade_concat(segs, joins)


def audio_recover(x: torch.Tensor, sr: int, holds: list[int], fps: int = 24, reference: torch.Tensor | None = None,
                  reference_mix: float = 1.0) -> torch.Tensor:
    """H3AudioRecover.recover. x: [C, N] dilated-clock track -> world clock; optional reference blend."""
    x = x.float()
    n = x.shape[1]
    n_fft, hop = 2048, 512
    window = torch.hann_window(n_fft)
    phase_adv = torch.linspace(0, math.pi * hop, n_fft // 2 + 1)[..., None]
    spf = sr / float(fps)
    xfade = max(1, int(round(0.005 * sr)))
    segs, joins, cursor, prev_tgt = [], [], 0.0, 0
    for h, count in _runs(holds):
        src = h * count * spf
        tgt = int(round(count * spf))
        s0, s1 = int(round(cursor)), int(round(cursor + src))
        cursor += src
        f = 0 if not segs else min(xfade, tgt, prev_tgt, s0 // max(h, 1))
        prev_tgt = tgt
        seg = x[:, s0 - f * h:min(s1, n)]
        if seg.shape[1] == 0:
            segs.append(torch.zeros(x.shape[0], tgt))
            joins.append(0)
            continue
        if h > 1:
            spec = torch.stft(seg, n_fft, hop, window=window, return_complex=True)
            spec = phase_vocoder(spec, _vocoder_rate_for(spec, float(h), hop, f + tgt), phase_adv)
            seg = torch.istft(spec, n_fft, hop, window=window, length=f + tgt)
        if seg.shape[1] < f + tgt:
            seg = torch.nn.functional.pad(seg, (0, f + tgt - seg.shape[1]))
        segs.append(seg[:, :f + tgt])
        joins.append(f)
    y = _xfade_concat(segs, joins)
    if reference is not None and reference_mix > 0:
        ref = reference.float()
        n_out = min(y.shape[1], ref.shape[1])
        if ref.shape[0] != y.shape[0]:
            ref = ref[:1].expand(y.shape[0], -1)
        y = (1 - reference_mix) * y[:, :n_out] + reference_mix * ref[:, :n_out]
    return y


def smear_audio_length(holds: list[int], sr: int, fps: int = 24) -> int:
    return sum(int(round(h * c * sr / float(fps))) for h, c in _runs(holds))


def recover_audio_length(holds: list[int], sr: int, fps: int = 24) -> int:
    return sum(int(round(c * sr / float(fps))) for _, c in _runs(holds))


# =============================================================== H3InjectSchedule (comfy schedulers)
def flow_sigma_table(shift: float = H3_FLOW_SHIFT, timesteps: int = 1000) -> np.ndarray:
    """comfy ModelSamplingDiscreteFlow.sigmas: time_snr_shift(shift, i/1000) for i = 1..1000."""
    t = np.arange(1, timesteps + 1, dtype=np.float64) / timesteps
    return shift * t / (1.0 + (shift - 1.0) * t)


@functools.lru_cache(maxsize=4)
def _leggauss(nodes: int):
    return np.polynomial.legendre.leggauss(nodes)


def _betainc(x: float, a: float, b: float, nodes: int = 256) -> float:
    """Regularized incomplete beta I_x(a,b) (Gauss-Legendre after t = u**(1/a); scipy is not installed)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    if x > 0.5:
        return 1.0 - _betainc(1.0 - x, b, a, nodes)
    big_b = math.exp(math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b))
    upper = x ** a
    g, w = _leggauss(nodes)
    u = 0.5 * upper * (g + 1.0)
    w = 0.5 * upper * w
    t = u ** (1.0 / a)
    return float((w * (1.0 - t) ** (b - 1.0)).sum() / a / big_b)


def beta_ppf(p: float, a: float, b: float) -> float:
    """scipy.stats.beta.ppf replacement (bisection, |err| < 1e-12)."""
    if p <= 0.0:
        return 0.0
    if p >= 1.0:
        return 1.0
    lo, hi = 0.0, 1.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if _betainc(mid, a, b) < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def full_sigmas(scheduler: str, steps: int, shift: float = H3_FLOW_SHIFT) -> list[float]:
    table = flow_sigma_table(shift)
    if scheduler == "beta":          # comfy beta_scheduler(alpha=0.6, beta=0.6)
        total = len(table) - 1
        ts = 1 - np.linspace(0, 1, steps, endpoint=False)
        ts = np.rint(np.array([beta_ppf(float(p), 0.6, 0.6) for p in ts]) * total)
        sigs, last = [], -1
        for t in ts:
            if t != last:
                sigs.append(float(table[int(t)]))
            last = t
        return sigs + [0.0]
    if scheduler == "simple":        # comfy simple_scheduler
        ss = len(table) / steps
        return [float(table[-(1 + int(x * ss))]) for x in range(steps)] + [0.0]
    raise ValueError(f"unsupported scheduler {scheduler!r} (beta | simple)")


def inject_sigmas(scheduler: str = "beta", total_steps: int = 6, inject: float = 0.45,
                  shift: float = H3_FLOW_SHIFT) -> dict:
    """H3InjectSchedule.sigmas: run = max(1, round(total*inject)); sigmas = full[total-run:]."""
    full = full_sigmas(scheduler, total_steps, shift)
    run = max(1, int(round(total_steps * inject)))
    tail = full[total_steps - run:]
    return {"full": full, "run_steps": run, "sigmas": tail}


def knots_string(sigmas: list[float]) -> str:
    return ",".join("0" if s == 0 else f"{s:.6f}" for s in sigmas)


TURBO8_GRID = [1.0, 0.988, 0.973, 0.952, 0.923, 0.878, 0.8, 0.632, 0.0]


# =============================================================== IO helpers
def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def has_audio(path: Path) -> bool:
    return any(s["codec_type"] == "audio" for s in common.probe(path)["streams"])


def wav_to_tensor(path: Path) -> tuple[torch.Tensor, int]:
    data, sr = common.read_wav(path)
    return torch.from_numpy(data.T.astype(np.float32) / 32768.0), sr


def tensor_to_wav(path: Path, x: torch.Tensor, sr: int, length: int | None = None) -> None:
    y = x.detach().float().cpu()
    if length is not None:
        y = y[:, :length] if y.shape[1] >= length else torch.nn.functional.pad(y, (0, length - y.shape[1]))
    data = np.clip(np.round(y.numpy().T * 32768.0), -32768, 32767).astype(np.int16)
    common.write_wav(path, data, sr)


# =============================================================== pipeline
def _parse() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--latent", type=Path, required=True, help="pass-1 draft latent (.safetensors, [24,T,H,W])")
    p.add_argument("--video", type=Path, required=True, help="pass-1 draft mp4 (frames + audio)")
    p.add_argument("--prompt", required=True, help="prompt text or path to a prompt file")
    p.add_argument("--ref", type=Path, action="append", default=[], help="reference image (repeatable, :max)")
    p.add_argument("--width", type=int, required=True)
    p.add_argument("--height", type=int, required=True)
    p.add_argument("--out-dir", type=Path, required=True)
    p.add_argument("--inject", type=float, default=0.45, help="H3InjectSchedule inject (0.45 faithful default)")
    p.add_argument("--steps", type=int, default=6, help="H3InjectSchedule total_steps (6 = turbo graph)")
    p.add_argument("--scheduler", choices=["beta", "simple"], default="beta")
    p.add_argument("--seed", type=int, default=20260902, help="pass-2 noise seed (graph default 20260902)")
    p.add_argument("--no-holds", action="store_true", help="control X0: same V2V pass, no time smear")
    p.add_argument("--preset", choices=list(ORACLE_PRESETS) + ["custom"], default="balanced")
    p.add_argument("--q", type=float, default=0.75)
    p.add_argument("--d-max", type=int, default=4)
    p.add_argument("--no-ramp", action="store_true")
    p.add_argument("--bridge", type=int, default=8)
    p.add_argument("--profile-mode", choices=list(PROFILE_MODES), default="value_d3")
    p.add_argument("--abstain-below", type=float, default=0.0)
    p.add_argument("--protect-tail", type=int, default=0)
    p.add_argument("--ranges", default="", help="H3ManualHoldMap gate ranges over the oracle (e.g. '36-60')")
    p.add_argument("--no-expand-to-end", action="store_true")
    p.add_argument("--audio-mode", choices=["seed", "generate"], default="seed",
                   help="seed = smeared pass-1 wav as tela frozen audio (closest to audio_latent seeding); "
                        "generate = audio rows from zeros (H3V2VInit without audio_latent)")
    p.add_argument("--audio-output", choices=["pass1", "seeded_foley"], default="pass1",
                   help="Which audio track is written to final.mp4 (pass1 keeps original speech/audio; seeded_foley uses recovered pass-2 foley).")
    p.add_argument("--profile", choices=["legacy_turbo8", "author_pika", "author_ref2va_turbo4"], default="legacy_turbo8",
                   help="author_pika = dials_simple_pika_derope (FL2VA + Pika Flex 1.0, lcm, shift 12/3, H3DeropeSigmas 0.48); "
                        "author_ref2va_turbo4 = motion_pipeline_ref2va_audioinit (Ref2VA + turbo_4step_768p 1.0, beta, shift 12/3)")
    p.add_argument("--ref-image-size", default="comfy_max")
    p.add_argument("--allow-long", action="store_true",
                   help=f"run even if the smeared clip exceeds {TELA_MAX_SINGLE_WINDOW_FRAMES} frames")
    p.add_argument("--dry-run", action="store_true", help="CPU stages + print the tela command, no render")
    return p.parse_args()


def main() -> int:
    a = _parse()
    out = a.out_dir
    out.mkdir(parents=True, exist_ok=True)
    stages: dict[str, float] = {}
    t_all = time.perf_counter()
    fps = common.FPS

    def stage(name, t0):
        stages[name] = round(time.perf_counter() - t0, 3)

    # ---- inputs
    t0 = time.perf_counter()
    prompt_path = out / "prompt.txt"
    pp = Path(a.prompt)
    prompt_text = pp.read_text(encoding="utf-8") if len(a.prompt) < 400 and pp.is_file() else a.prompt
    prompt_path.write_text(prompt_text, encoding="utf-8")
    lat = common.load_latent(a.latent)                         # [24,T,H,W]
    t_lat = int(lat.shape[1])
    world_len = common.frames_for_latent_t(t_lat)
    frames = common.read_frames(a.video)                       # [N,H,W,3]
    if frames.shape[0] != world_len:
        raise SystemExit(f"draft video has {frames.shape[0]} frames, latent T={t_lat} implies {world_len}")
    vh, vw = frames.shape[1:3]
    if (vw, vh) != (a.width, a.height):
        print(f"[derope] warning: draft video is {vw}x{vh}, --width/--height {a.width}x{a.height}")
    if (lat.shape[2] * 16, lat.shape[3] * 16) != (a.height, a.width):
        print(f"[derope] warning: latent grid {lat.shape[3] * 16}x{lat.shape[2] * 16} != {a.width}x{a.height}")
    pass1_wav = out / "pass1_audio.wav"
    src_has_audio = has_audio(a.video)
    if src_has_audio:
        common.extract_audio(a.video, pass1_wav)
    stage("load_inputs", t0)

    # ---- oracle -> hold map
    t0 = time.perf_counter()
    q, d_max, ramp = a.q, a.d_max, not a.no_ramp
    if a.preset in ORACLE_PRESETS:
        pr = ORACLE_PRESETS[a.preset]
        q, d_max, ramp = pr["q"], pr["d_max"], pr["ramp"]
    oracle = jerk_oracle(lat[None], world_len, q=q, d_max=d_max, ramp=ramp, bridge=a.bridge, mode=a.profile_mode,
                         abstain_below=a.abstain_below, protect_tail=a.protect_tail, fps=fps)
    holds = oracle["hold_map"]["holds"]
    manual = None
    if a.ranges.strip():
        manual = manual_hold_map(world_len, a.ranges, ramp=ramp, bridge=a.bridge, fps=fps, oracle_holds=holds)
        holds = manual["hold_map"]["holds"]
    if a.no_holds:
        holds = [1] * world_len
    smear = time_smear_plan(world_len, holds, expand_to_end=not a.no_expand_to_end, fps=fps)
    holds_used = smear["hold_map_used"]["holds"]
    n_smear = smear["length"]
    stage("oracle_holdmap", t0)
    print("[derope] oracle:", oracle["report"])
    print("[derope] smear :", smear["report"])

    # ---- schedule
    PIKA_SIGMAS = (1.0, 0.972973, 0.923077, 0.8, 0.571429, 0.333333, 0.0)
    if a.profile == "author_pika":
        inj = a.inject if a.inject != 0.45 else 0.48
        start = 12.0 * inj / (1.0 + 11.0 * inj)
        pika_tail = [start] + [s for s in PIKA_SIGMAS if s < start]
        sched = {"full": list(PIKA_SIGMAS), "sigmas": pika_tail, "run_steps": len(pika_tail) - 1}
        knots = knots_string(pika_tail)
        ckpt = common.CHECKPOINT
        loras = [r"V:\Tela_Models\loras\pika_h3_flex_fl2va_v1_bf16.safetensors:1.0:branch"]
        sampler = "lcm"
        shift = "12/3"
    elif a.profile == "author_ref2va_turbo4":
        sched = inject_sigmas(a.scheduler, a.steps, a.inject)
        knots = knots_string(sched["sigmas"])
        ckpt = common.MODELS / r"diffusion_models\H3\minimax_h3_ref2va_pruned_int8_convrot.safetensors"
        loras = [str(common.MODELS / r"loras\H3\Minimax-h3-Turbo\minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors") + ":1.0:branch"]
        sampler = "euler"
        shift = "12/3"
    else:
        sched = inject_sigmas(a.scheduler, a.steps, a.inject)
        knots = knots_string(sched["sigmas"])
        ckpt = common.CHECKPOINT
        loras = [f"{common.TURBO8_LORA}:0.8:branch"]
        sampler = "euler"
        shift = "6/6"

    run_json = out / "run.json"
    payload = {
        "tool": "tools/temporal_desmear/derope_port.py",
        "spec": "ComfyUI-MAINodes bc8fb6d motion.py + examples/motion_pipeline_ref2va_audioinit_api.json",
        "mode": "control_x0_no_holds" if a.no_holds else "derope",
        "inputs": {"latent": str(a.latent), "video": str(a.video), "refs": [str(r) for r in a.ref],
                   "prompt_file": str(prompt_path), "width": a.width, "height": a.height,
                   "latent_shape": list(lat.shape), "world_frames": world_len, "source_has_audio": src_has_audio},
        "oracle": {"preset": a.preset, "q": q, "d_max": d_max, "ramp": ramp, "bridge": a.bridge,
                   "profile_mode": a.profile_mode, "abstain_below": a.abstain_below,
                   "protect_tail": a.protect_tail, "segments": oracle["segments"],
                   "window_start": oracle["window_start"], "window_len": oracle["window_len"],
                   "contrast": oracle["contrast"], "token_holds": oracle["token_holds"],
                   "profile": oracle["profile"], "hold_map": oracle["hold_map"], "report": oracle["report"]},
        "manual_gate": manual,
        "time_smear": {"expand_to_end": not a.no_expand_to_end, "note": smear["expand_to_end_note"],
                       "hold_map_used": smear["hold_map_used"], "smeared_frames": n_smear,
                       "tail_pad_frames": smear["tail_pad_frames"],
                       "padding_policy": "17k+5 tail pad added to the LAST hold (extra copies of the last world "
                                         "frame), exactly as H3TimeSmear; expand_to_end rewrite first",
                       "runs": _hold_runs_str(holds_used), "report": smear["report"]},
        "schedule": {"node": "H3InjectSchedule", "scheduler": a.scheduler, "total_steps": a.steps,
                     "inject": a.inject, "flow_shift": H3_FLOW_SHIFT, "full_sigmas": sched["full"],
                     "run_steps": sched["run_steps"], "knots": knots, "turbo8_grid_reference": TURBO8_GRID},
        "audio": {"mode": a.audio_mode, "sample_rate": common.SAMPLE_RATE},
        "stages_s": stages,
    }

    over = n_smear > TELA_MAX_SINGLE_WINDOW_FRAMES
    payload["frame_limit"] = {"limit": TELA_MAX_SINGLE_WINDOW_FRAMES, "smeared": n_smear, "exceeded": over}
    if over and not a.allow_long:
        payload["status"] = "blocked_frame_limit"
        payload["note"] = ("smeared clip exceeds the longest documented single-window tela render; the original "
                           "would split it with H3WindowPlan/H3WindowCollect (not ported). Lower --d-max / raise "
                           "--q, gate with --ranges, or pass --allow-long.")
        common.write_run_json(run_json, payload)
        print("[derope] BLOCKED:", payload["note"])
        return 2

    # ---- time smear (pixels) + audio smear
    t0 = time.perf_counter()
    smeared_mp4 = out / ("x0_canvas.mp4" if a.no_holds else "smeared.mp4")
    common.write_frames(frames[smear["index"]], smeared_mp4, lossless=True)
    stage("time_smear", t0)
    t0 = time.perf_counter()
    smeared_wav = None
    if src_has_audio and a.audio_mode == "seed":
        x, sr = wav_to_tensor(pass1_wav)
        y = audio_smear(x, sr, holds_used, fps)
        exact = int(round(n_smear / fps * sr))
        payload["audio"].update(smeared_samples_raw=int(y.shape[1]), smeared_samples=exact,
                                expected_raw=smear_audio_length(holds_used, sr, fps))
        smeared_wav = out / ("x0_audio.wav" if a.no_holds else "smeared_audio.wav")
        tensor_to_wav(smeared_wav, y, sr, exact)
    elif a.audio_mode == "seed":
        payload["audio"]["note"] = "draft has no audio stream: falling back to --audio generate"
    stage("audio_smear", t0)

    extra = ["--window-frames", str(TELA_MAX_SINGLE_WINDOW_FRAMES), "--window-overlap", "22"] if over else []
    spec = common.RenderSpec(canvas=smeared_mp4, prompt=prompt_path, refs=list(a.ref), width=a.width,
                             height=a.height, frames=n_smear, knots=knots,
                             out=out / ("pass2_x0.mp4" if a.no_holds else "pass2_derope.mp4"),
                             audio=smeared_wav if smeared_wav else "generate", seed=a.seed,
                             checkpoint=ckpt, loras=loras, sampler=sampler, shift=shift,
                             ref_image_size=a.ref_image_size, extra=extra)
    payload["profile"] = a.profile
    cmd = common.tela_command(spec)
    payload["tela"] = {"cmd": cmd, "lora": spec.loras, "sampler": spec.sampler, "shift": spec.shift,
                       "cfg": spec.cfg, "seed": spec.seed}
    print("[derope] tela command:\n  " + " ".join(f'"{c}"' if " " in c else c for c in cmd))
    print(f"[derope] planned: world {world_len}f -> smeared {n_smear}f (tail pad {smear['tail_pad_frames']}) "
          f"-> recovered {world_len}f; knots {knots} ({sched['run_steps']} steps)")
    if a.dry_run:
        payload["status"] = "dry_run"
        payload["stages_s"]["total"] = round(time.perf_counter() - t_all, 3)
        common.write_run_json(run_json, payload)
        print(f"[derope] dry run written: {run_json}")
        return 0

    # ---- V2V pass (tela)
    t0 = time.perf_counter()
    res = common.tela_render(spec)
    stage("tela_v2v", t0)
    payload["tela"].update(seconds=res["seconds"], perf=res["perf"], log=res["log"])

    # ---- exact recover
    t0 = time.perf_counter()
    gen = common.read_frames(spec.out)
    if gen.shape[0] < n_smear:
        raise SystemExit(f"tela returned {gen.shape[0]} frames, expected {n_smear}")
    gen = gen[:n_smear]
    rec_idx = exact_recover_indices(holds_used, n_smear)
    recovered = gen[rec_idx]
    rec_lossless = out / "recovered_lossless.mp4"
    common.write_frames(recovered, rec_lossless, lossless=True)
    stage("exact_recover", t0)

    # ---- audio: default final keeps the pass-1 performance (reference_mix 1.0)
    t0 = time.perf_counter()
    finals = {}
    if src_has_audio:
        final = out / "final_recovered.mp4"
        common.mux(rec_lossless, pass1_wav, final, world_len)
        finals["recovered_pass1_audio"] = final
        if smeared_wav is not None and has_audio(spec.out):
            p2_wav = out / "pass2_audio.wav"
            common.extract_audio(spec.out, p2_wav)
            x2, sr2 = wav_to_tensor(p2_wav)
            y2 = audio_recover(x2, sr2, holds_used, fps, reference=None, reference_mix=0.0)
            fol_wav = out / "seededfoley_audio.wav"
            tensor_to_wav(fol_wav, y2, sr2, int(round(world_len / fps * sr2)))
            fol = out / "final_seededfoley.mp4"
            common.mux(rec_lossless, fol_wav, fol, world_len)
            finals["seededfoley"] = fol
    else:
        final = out / "final_recovered.mp4"
        common.run([common.FFMPEG, "-y", "-v", "error", "-i", rec_lossless, "-c:v", "libx264", "-crf", "12",
                    "-preset", "slow", "-pix_fmt", "yuv420p", "-movflags", "+faststart", final])
        finals["recovered_silent"] = final
    chosen_final = finals.get("seededfoley", final) if a.audio_output == "seeded_foley" else final
    shutil.copy2(chosen_final, out / "final.mp4")
    stage("audio_recover_mux", t0)

    files = {"smeared": smeared_mp4, "pass2": spec.out, "recovered_lossless": rec_lossless, **finals}
    if smeared_wav:
        files["smeared_audio"] = smeared_wav
    payload["outputs"] = {k: {"path": str(v), "sha256": sha256(v)} for k, v in files.items()}
    payload["status"] = "ok"
    payload["stages_s"]["total"] = round(time.perf_counter() - t_all, 3)
    common.write_run_json(run_json, payload)
    print(f"[derope] done: {finals}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
