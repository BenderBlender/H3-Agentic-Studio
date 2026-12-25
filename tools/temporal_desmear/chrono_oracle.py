"""Physical Smear & Foreground Motion Oracle + seamless spliced local-Lab-locked compositor for Chrono Trigger.

Runs under C:\\Python310\\python.exe (OpenCV DIS optical flow + NumPy + SciPy; zero ComfyUI).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

try:
    import cv2  # type: ignore
except ModuleNotFoundError:
    cv2 = None
import numpy as np
try:
    from scipy.ndimage import binary_fill_holes  # type: ignore
except ModuleNotFoundError:
    binary_fill_holes = None

FFMPEG = r"M:\Neyrosety\Tela_MiniMax-H3\bin\ffmpeg.exe"
FFPROBE = r"M:\Neyrosety\Tela_MiniMax-H3\bin\ffprobe.exe"
K_FRAME_RESCALE = 5.0 / 3.0


def tok_start_frame(tok: int) -> int:
    group, offset = divmod(int(tok), 5)
    return group * 17 + (0 if offset == 0 else 4 * (offset - 1) + 1)


def token_frame_spans(n_frames: int) -> list[tuple[int, int, int]]:
    """Return (tok_idx, f0, f1_incl) for H3 1-4-4-4 tokens covering [0, n_frames - 1]."""
    out: list[tuple[int, int, int]] = []
    tok = 0
    while True:
        f0 = tok_start_frame(tok)
        if f0 >= n_frames:
            break
        f1 = min(n_frames - 1, tok_start_frame(tok + 1) - 1)
        out.append((tok, f0, f1))
        tok += 1
    return out


LEGAL_STEP = 17


def legal_ceil(n: int) -> int:
    k = max(2, -(-(int(n) - 5) // LEGAL_STEP))
    return LEGAL_STEP * k + 5


def select_smeared_slots(
    slot_scores: np.ndarray,
    n_frames: int,
    burst_q: float = 0.55,
    min_frac: float = 0.30,
    max_frac: float = 0.65,
    abs_floor: float = 4.0,
    high_smear_floor: float | None = 36.0,
) -> list[int]:
    """Pick smeared 4-frame slots (tok % 5 != 0) plus adjacent/high-motion 1-frame anchors (tok > 0).

    Slots at or above high_smear_floor are never dropped by max_frac so continuous lateral action
    (e.g. L_raw flag waving) keeps 100% of genuinely smeared tokens active.
    """
    spans = token_frame_spans(n_frames)
    four_slots = [(tok, f0, f1) for tok, f0, f1 in spans if tok % 5 != 0 and f1 > f0]
    if not four_slots:
        return []
    scores = np.array([float(slot_scores[tok]) for tok, _, _ in four_slots], dtype=np.float64)
    if float(scores.max()) < abs_floor:
        return []

    thr = float(np.quantile(scores, np.clip(burst_q, 0.0, 1.0)))
    gate = max(thr, abs_floor)
    chosen = {tok for (tok, _, _), sc in zip(four_slots, scores) if sc >= gate}
    locked_high = (
        {tok for (tok, _, _), sc in zip(four_slots, scores) if sc >= float(high_smear_floor)}
        if high_smear_floor is not None
        else set()
    )
    chosen |= locked_high

    # Bridge single-slot gaps so bursts stay contiguous.
    sorted_4 = [tok for tok, _, _ in four_slots]
    for i in range(1, len(sorted_4) - 1):
        prev_t, cur_t, next_t = sorted_4[i - 1], sorted_4[i], sorted_4[i + 1]
        if prev_t in chosen and next_t in chosen and cur_t not in chosen:
            chosen.add(cur_t)

    span_len = {tok: (f1 - f0 + 1) for tok, f0, f1 in four_slots}

    def frac() -> float:
        return sum(span_len[t] for t in chosen) / float(max(1, n_frames))

    if frac() > max_frac:
        ranked_asc = sorted(
            [t for t in chosen if t not in locked_high],
            key=lambda t: float(slot_scores[t]),
        )
        for t in ranked_asc:
            if frac() <= max_frac or len(chosen) <= 1:
                break
            chosen.remove(t)

    if frac() < min_frac:
        ranked_desc = sorted(
            [tok for tok, _, _ in four_slots if tok not in chosen],
            key=lambda t: float(slot_scores[t]),
            reverse=True,
        )
        for t in ranked_desc:
            if frac() >= min_frac:
                break
            if float(slot_scores[t]) >= abs_floor * 0.5:
                chosen.add(t)

    # Also include 1-frame anchor slots (tok % 5 == 0, tok > 0) adjacent to selected bursts or >= gate.
    # f51 (tok 15), f68 (tok 20), f85 (tok 25) sit on 17*k boundaries and inherit causal blur.
    active = set(chosen)
    for tok, f0, f1 in spans:
        if tok > 0 and tok % 5 == 0:
            if ((tok - 1) in chosen) or ((tok + 1) in chosen) or (float(slot_scores[tok]) >= gate):
                active.add(tok)

    return sorted(active)


def plan_dilate_holds(
    slot_scores: np.ndarray,
    n_frames: int,
    d2_thr: float = 18.0,
    d3_thr: float = 34.0,
    d4_thr: float = 50.0,
    max_dilated_frames: int = 362,
    ramp: bool = True,
    bridge: int = 2,
    pin_first: bool = True,
) -> dict:
    """Map per-token foreground smear scores to integer holds in {1..4} capped to legal 17k+5 <= max_dilated_frames."""
    spans = token_frame_spans(n_frames)
    t_lat = len(spans)
    tok_d = np.ones((t_lat,), dtype=np.int32)
    for tok, _, _ in spans:
        if pin_first and tok == 0:
            tok_d[tok] = 1
            continue
        sc = float(slot_scores[tok])
        if sc >= d4_thr:
            tok_d[tok] = 4
        elif sc >= d3_thr:
            tok_d[tok] = 3
        elif sc >= d2_thr:
            tok_d[tok] = 2
        else:
            tok_d[tok] = 1

    # Bridge short dips inside active bursts.
    if bridge > 0:
        for t in range(1 if pin_first else 0, t_lat):
            if tok_d[t] < 4:
                left = int(tok_d[max(0, t - bridge):t].max()) if t > 0 else 1
                right = int(tok_d[t + 1:min(t_lat, t + 1 + bridge)].max()) if t + 1 < t_lat else 1
                lvl = min(left, right)
                if lvl >= 2 and tok_d[t] < lvl:
                    tok_d[t] = lvl

    if pin_first and t_lat > 0:
        tok_d[0] = 1

    def apply_ramp(arr: np.ndarray) -> np.ndarray:
        out = arr.copy()
        if ramp and t_lat >= 2:
            d_max = int(out.max())
            for _ in range(max(0, d_max - 1)):
                left = np.concatenate([[1], out[:-1]])
                right = np.concatenate([out[1:], [1]])
                out = np.maximum(out, np.maximum(left, right) - 1)
            if pin_first:
                out[0] = 1
        return out

    tok_d = apply_ramp(tok_d)
    span_lens = np.array([f1 - f0 + 1 for _, f0, f1 in spans], dtype=np.int32)

    def raw_sum(arr: np.ndarray) -> int:
        return int((arr * span_lens).sum())

    # Cap to single-window H3 17k+5 budget while preserving the strongest peaks and avoiding 3->1->3 holes.
    cap = int(max_dilated_frames)
    if cap >= legal_ceil(n_frames) and raw_sum(tok_d) > cap:
        order_asc = sorted(range(1 if pin_first else 0, t_lat), key=lambda t: float(slot_scores[t]))
        ranked_desc = sorted(range(1 if pin_first else 0, t_lat), key=lambda t: float(slot_scores[t]), reverse=True)
        protected = set(ranked_desc[:4])

        def step_down(allow_protected: bool, lvl_order: tuple[int, ...], allow_interior: bool = False) -> bool:
            for pass_lvl in lvl_order:
                for t in order_asc:
                    if raw_sum(tok_d) <= cap:
                        return False
                    if (not allow_protected and t in protected) or int(tok_d[t]) != pass_lvl:
                        continue
                    # Avoid carving an interior dip (3->2->3 or 2->1->2) inside a plateau.
                    if not allow_interior and 0 < t < t_lat - 1 and int(tok_d[t - 1]) >= pass_lvl and int(tok_d[t + 1]) >= pass_lvl:
                        continue
                    tok_d[t] = pass_lvl - 1
                    return True
            return False

        # Peel from burst boundaries inward before allowing interior dips.
        while raw_sum(tok_d) > cap:
            if not (
                step_down(False, (4, 3), False)
                or step_down(False, (2,), False)
                or step_down(False, (4, 3, 2), True)
                or step_down(True, (4, 3, 2), False)
                or step_down(True, (4, 3, 2), True)
            ):
                moved = False
                for t in order_asc:
                    if raw_sum(tok_d) <= cap:
                        break
                    if int(tok_d[t]) > 1:
                        tok_d[t] -= 1
                        moved = True
                        break
                if not moved:
                    break

    holds_orig = [1] * n_frames
    for tok, f0, f1 in spans:
        h = int(tok_d[tok])
        for fi in range(f0, f1 + 1):
            holds_orig[fi] = h

    s_orig = sum(holds_orig)
    target = legal_ceil(s_orig)
    pad = target - s_orig
    holds_used = list(holds_orig)
    holds_used[-1] += pad
    return {
        "holds_orig": holds_orig,
        "holds_used": holds_used,
        "tok_d": [int(x) for x in tok_d.tolist()],
        "n_dilated": int(target),
        "tail_pad": int(pad),
        "avg_dilation": round(float(s_orig) / float(max(1, n_frames)), 3),
        "held_frames": int(sum(1 for h in holds_orig if h > 1)),
    }


def build_dilated_token_mask_4d(
    mask_lat: np.ndarray,
    holds_orig: list[int],
    holds_used: list[int],
) -> np.ndarray:
    """Project per-original-frame spatial mask onto dilated 1-4-4-4 token grid [T_dil, H_lat, W_lat].

    Tokens whose entire support comes from calm (holds_orig == 1) frames stay strictly 0.0.
    """
    n_dil = int(sum(holds_used))
    spans = token_frame_spans(n_dil)
    t_dil = len(spans)
    _, h_lat, w_lat = mask_lat.shape
    frame_map: list[int] = []
    for fi, h in enumerate(holds_used):
        frame_map.extend([fi] * int(h))
    vmask = np.zeros((t_dil, h_lat, w_lat), dtype=np.float32)
    for tok, d0, d1 in spans:
        active_src = [frame_map[d] for d in range(d0, d1 + 1) if holds_orig[frame_map[d]] > 1]
        if not active_src:
            continue
        cur = np.zeros((h_lat, w_lat), dtype=np.float32)
        for fi in set(active_src):
            cur = np.maximum(cur, mask_lat[fi])
        vmask[tok] = cur
    return np.clip(vmask, 0.0, 1.0)


def build_vargrid_plan(
    active_slots: list[int],
    n_frames: int,
    mask_lat: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Build mixed 1-4-4-4 + 1-1-1-1 slot arrays preserving sum(slot_span) == n_frames * 5/3."""
    active_set = {int(t) for t in active_slots}
    spans = token_frame_spans(n_frames)
    h_lat, w_lat = int(mask_lat.shape[1]), int(mask_lat.shape[2])

    kinds: list[float] = []
    idxs: list[float] = []
    slot_spans: list[float] = []
    masks: list[np.ndarray] = []

    zero_m = np.zeros((h_lat, w_lat), dtype=np.float32)
    for tok, f0, f1 in spans:
        if tok in active_set:
            for fi in range(f0, f1 + 1):
                kinds.append(1.0)
                idxs.append(float(fi))
                slot_spans.append(K_FRAME_RESCALE)
                masks.append(mask_lat[fi].astype(np.float32))
        else:
            count = f1 - f0 + 1
            kinds.append(0.0)
            idxs.append(float(tok))
            slot_spans.append(float(count) * K_FRAME_RESCALE)
            masks.append(zero_m)

    return (
        np.asarray(kinds, dtype=np.float32),
        np.asarray(idxs, dtype=np.float32),
        np.asarray(slot_spans, dtype=np.float32),
        np.stack(masks, axis=0).astype(np.float32),
    )


def plan_burst_windows(
    active_frames: list[int],
    n_frames: int,
    commit: int = 8,
    before: int = 2,
    after: int = 2,
    preserve_first: bool = True,
) -> tuple[np.ndarray, np.ndarray]:
    """Group active frames into minimal rolling windows [W, before+commit+after] covering every active frame."""
    w_len = before + commit + after
    if not active_frames or n_frames <= 1:
        return np.zeros((0, w_len), dtype=np.float32), np.zeros((0, 2), dtype=np.float32)

    pts = sorted({int(f) for f in active_frames if (1 if preserve_first else 0) <= int(f) < n_frames})
    if not pts:
        return np.zeros((0, w_len), dtype=np.float32), np.zeros((0, 2), dtype=np.float32)

    # Merge nearby bursts when gap <= before + after so we don't pay redundant context windows.
    merge_gap = max(1, before + after)
    groups: list[tuple[int, int]] = []
    g0 = g1 = pts[0]
    for f in pts[1:]:
        if f - g1 <= merge_gap + 1:
            g1 = f
        else:
            groups.append((g0, g1))
            g0 = g1 = f
    groups.append((g0, g1))

    win_idxs: list[list[int]] = []
    win_commit: list[list[float]] = []
    for s0, s1 in groups:
        t0 = s0
        while t0 <= s1:
            c_cnt = min(commit, s1 - t0 + 1)
            row: list[int] = []
            for j in range(before):
                row.append(max(0, t0 - before + j))
            for j in range(commit):
                row.append(min(n_frames - 1, t0 + j))
            for j in range(after):
                row.append(min(n_frames - 1, t0 + commit + j))
            win_idxs.append(row)
            win_commit.append([float(before), float(c_cnt)])
            t0 += c_cnt

    return np.asarray(win_idxs, dtype=np.float32), np.asarray(win_commit, dtype=np.float32)


def _odd(v: float, lo: int = 3) -> int:
    k = max(lo, int(round(v)))
    return k if (k % 2 == 1) else k + 1


def estimate_camera_flow(flow: np.ndarray, h: int, w: int) -> tuple[np.ndarray, float]:
    """Estimate smooth 2D perspective homography camera flow (RANSAC biased to frame borders).

    Falls back from 8-DOF homography -> 6-DOF affine -> 4-DOF partial affine -> median translation.
    """
    step = max(12, min(h, w) // 28)
    ys = np.arange(step // 2, h, step, dtype=np.float32)
    xs = np.arange(step // 2, w, step, dtype=np.float32)
    gy, gx = np.meshgrid(ys, xs, indexing="ij")
    pts_x, pts_y = gx.ravel(), gy.ravel()
    fx = flow[pts_y.astype(np.int32), pts_x.astype(np.int32), 0]
    fy = flow[pts_y.astype(np.int32), pts_x.astype(np.int32), 1]

    # Prefer outer 25% border ring if it gives enough points (avoids hero dominance).
    border = (pts_x < w * 0.25) | (pts_x > w * 0.75) | (pts_y < h * 0.25) | (pts_y > h * 0.75)
    if int(border.sum()) >= 40:
        bx, by, bfx, bfy = pts_x[border], pts_y[border], fx[border], fy[border]
    else:
        bx, by, bfx, bfy = pts_x, pts_y, fx, fy

    src = np.stack([bx, by], axis=1).astype(np.float32)
    dst = np.stack([bx + bfx, by + bfy], axis=1).astype(np.float32)
    yy, xx = np.meshgrid(np.arange(h, dtype=np.float32), np.arange(w, dtype=np.float32), indexing="ij")

    if len(src) >= 8:
        H, _ = cv2.findHomography(src, dst, cv2.RANSAC, 3.0, maxIters=500)
        if H is not None and np.all(np.isfinite(H)) and abs(float(H[2, 2])) > 1e-6:
            denom = H[2, 0] * xx + H[2, 1] * yy + H[2, 2]
            if float(np.abs(denom).min()) > 0.2:
                cam_x = (H[0, 0] * xx + H[0, 1] * yy + H[0, 2]) / denom - xx
                cam_y = (H[1, 0] * xx + H[1, 1] * yy + H[1, 2]) / denom - yy
                if np.all(np.isfinite(cam_x)) and np.all(np.isfinite(cam_y)):
                    cam_flow = np.stack([cam_x, cam_y], axis=-1).astype(np.float32)
                    cam_med = float(np.median(np.sqrt(cam_x ** 2 + cam_y ** 2)))
                    return cam_flow, cam_med

    for est_fn in (cv2.estimateAffine2D, cv2.estimateAffinePartial2D):
        M, _ = est_fn(src, dst, method=cv2.RANSAC, ransacReprojThreshold=3.5, maxIters=400)
        if M is not None and np.all(np.isfinite(M)):
            cam_x = (M[0, 0] - 1.0) * xx + M[0, 1] * yy + M[0, 2]
            cam_y = M[1, 0] * xx + (M[1, 1] - 1.0) * yy + M[1, 2]
            cam_flow = np.stack([cam_x, cam_y], axis=-1).astype(np.float32)
            cam_med = float(np.median(np.sqrt(cam_x ** 2 + cam_y ** 2)))
            return cam_flow, cam_med

    med_x, med_y = float(np.median(bfx)), float(np.median(bfy))
    cam_flow = np.empty((h, w, 2), dtype=np.float32)
    cam_flow[..., 0] = med_x
    cam_flow[..., 1] = med_y
    return cam_flow, float(np.hypot(med_x, med_y))


def _compute_whip_flags(cam_speeds: np.ndarray | None, n: int, whip_speed: float, stay_ratio: float = 0.78, is_cut: np.ndarray | None = None) -> np.ndarray:
    """Hysteresis whip-pan detector (reset across cuts) to prevent single-frame 1.0<->0.15 mask pops."""
    whip_flags = np.zeros((n,), dtype=bool)
    if cam_speeds is None:
        return whip_flags
    stay_thr = float(whip_speed) * float(stay_ratio)
    in_whip = False
    for f in range(n):
        if is_cut is not None and bool(is_cut[f]):
            in_whip = False
        cs = float(cam_speeds[f])
        if not in_whip and cs >= whip_speed:
            in_whip = True
        elif in_whip and cs < stay_thr:
            in_whip = False
        whip_flags[f] = in_whip
    return whip_flags


def _warp_core_by_flow(core: np.ndarray, flow_xy: np.ndarray, h: int, w: int, sign: float) -> np.ndarray:
    """Pull binary core mask into neighboring frame using forward flow_xy (full-res pixel units)."""
    hf, wf = flow_xy.shape[:2]
    if (hf, wf) != (h, w):
        fx = cv2.resize(flow_xy[..., 0].astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR)
        fy = cv2.resize(flow_xy[..., 1].astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR)
    else:
        fx = flow_xy[..., 0].astype(np.float32)
        fy = flow_xy[..., 1].astype(np.float32)
    yy, xx = np.meshgrid(np.arange(h, dtype=np.float32), np.arange(w, dtype=np.float32), indexing="ij")
    mx = xx + sign * fx
    my = yy + sign * fy
    return cv2.remap(core, mx, my, interpolation=cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT, borderValue=0)


def apply_splice_envelope(
    splice_mask: np.ndarray,
    active_frames: list[int] | set[int],
    is_cut: np.ndarray | None = None,
) -> np.ndarray:
    """Gate splice_mask to active frames with smooth 2-frame onset/offset ramps next to calm 1x frames."""
    n = int(splice_mask.shape[0])
    out = np.zeros_like(splice_mask, dtype=np.float32)
    active_set = {int(f) for f in active_frames if 0 <= int(f) < n}
    for fi in active_set:
        out[fi] = splice_mask[fi]
    if n < 3 or not active_set:
        return np.clip(out, 0.0, 1.0)
    ramp_gains = (0.50, 0.82)
    for fi in sorted(active_set):
        dist_edge = 99
        for d in (1, 2):
            if fi - d < 0 or (is_cut is not None and bool(is_cut[fi - d + 1])):
                break
            if (fi - d) not in active_set:
                dist_edge = min(dist_edge, d)
                break
        for d in (1, 2):
            if fi + d >= n or (is_cut is not None and bool(is_cut[fi + d])):
                break
            if (fi + d) not in active_set:
                dist_edge = min(dist_edge, d)
                break
        if dist_edge in (1, 2):
            out[fi] *= ramp_gains[dist_edge - 1]
    return np.clip(out, 0.0, 1.0)


def build_spatial_masks(
    flow_mags: np.ndarray,
    luma_deltas: np.ndarray,
    h: int,
    w: int,
    flow_low: float = 18.0,
    luma_thr: float = 48.0,
    dilate_px: int = 26,
    feather_px: int = 38,
    whip_frac: float = 0.76,
    close_px: int = 65,
    whip_speed: float = 24.0,
    min_area: int = 800,
    cam_speeds: np.ndarray | None = None,
    is_cut: np.ndarray | None = None,
    traj_union: bool = True,
    flows_fwd: np.ndarray | None = None,
    flow_grow_ratio: float = 0.28,
    grow_radius_px: int = 144,
    min_comp_luma_err: float = 12.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Generate smooth foreground smear masks:
      - mask_lat: [N, H//16, W//16] float32 (DiT 4D DD Soft control)
      - splice_mask: [N, H//8, W//8] float32 (temporally stabilized seamless compositor)
    """
    n = int(flow_mags.shape[0])
    scale = float(w) / 1344.0
    k_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (_odd(close_px * scale, 5), _odd(close_px * scale, 5)))
    k_dil = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (_odd(dilate_px * 2 * scale, 5), _odd(dilate_px * 2 * scale, 5)))
    f_px = max(4.0, float(feather_px) * scale)
    min_px = max(1, int(round(min_area * scale * scale)))
    grow_r = max(8.0, float(grow_radius_px) * scale)
    grow_thr = float(flow_low) * float(flow_grow_ratio)

    whip_flags = _compute_whip_flags(cam_speeds, n, whip_speed, stay_ratio=0.78, is_cut=is_cut)
    raw_cores = np.zeros((n, h, w), dtype=np.uint8)
    for f in range(n):
        if whip_flags[f]:
            continue
        seed = ((flow_mags[f] >= flow_low) | ((flow_mags[f] >= flow_low * 0.55) & (luma_deltas[f] >= luma_thr))).astype(np.uint8)
        if min_px > 1 and np.any(seed):
            num, labels, stats, _ = cv2.connectedComponentsWithStats(seed, connectivity=8)
            clean = np.zeros_like(seed)
            ld_f = luma_deltas[f]
            check_ld = min_comp_luma_err > 0.0 and float(ld_f.max()) > 0.0
            for i in range(1, num):
                area_i = int(stats[i, cv2.CC_STAT_AREA])
                left_i = int(stats[i, cv2.CC_STAT_LEFT])
                right_i = left_i + int(stats[i, cv2.CC_STAT_WIDTH])
                comp = labels == i
                req_px = min_px
                # Allow clipped fast objects entering at left/right frame borders before reaching full min_px.
                if (left_i == 0 or right_i >= w) and float(flow_mags[f][comp].mean()) >= flow_low * 1.25:
                    req_px = max(1, min_px // 3)
                if area_i < req_px:
                    continue
                # Drop smooth low-contrast 3D depth parallax blobs (ocean/cliff/shadow) while keeping real moving edges.
                if check_ld and float(ld_f[comp].mean()) < min_comp_luma_err:
                    continue
                clean[comp] = 1
            seed = clean
        # Hysteresis growth connects tracked hero body parts to high-flow wheels/limbs without grabbing static lines.
        if np.any(seed) and 0.0 < flow_grow_ratio < 1.0:
            sh, sw = max(8, h // 4), max(8, w // 4)
            seed_s = cv2.resize(seed, (sw, sh), interpolation=cv2.INTER_NEAREST)
            dist_s = cv2.distanceTransform((seed_s == 0).astype(np.uint8), cv2.DIST_L2, 3)
            vic_s = (dist_s <= max(2.0, grow_r / 4.0)).astype(np.uint8)
            vicinity = cv2.resize(vic_s, (w, h), interpolation=cv2.INTER_NEAREST) > 0
            cand = ((flow_mags[f] >= grow_thr) & vicinity) | (seed > 0)
            _, lbl_c = cv2.connectedComponents(cand.astype(np.uint8), connectivity=8)
            seed_lbls = np.unique(lbl_c[seed > 0])
            seed_lbls = seed_lbls[seed_lbls > 0]
            core = np.isin(lbl_c, seed_lbls).astype(np.uint8) if len(seed_lbls) else seed
        else:
            core = seed
        raw_cores[f] = core

    full_masks = np.zeros((n, h, w), dtype=np.float32)
    for f in range(n):
        if whip_flags[f]:
            full_masks[f] = 1.0
            continue
        core = raw_cores[f]
        if traj_union and n >= 2:
            cu = core.copy()
            if f > 0 and not whip_flags[f - 1] and (is_cut is None or not bool(is_cut[f])):
                prev_c = raw_cores[f - 1]
                if flows_fwd is not None and (f - 1) < len(flows_fwd):
                    prev_c = _warp_core_by_flow(prev_c, flows_fwd[f - 1], h, w, sign=-1.0)
                cu |= prev_c
            if f + 1 < n and not whip_flags[f + 1] and (is_cut is None or not bool(is_cut[f + 1])):
                next_c = raw_cores[f + 1]
                if flows_fwd is not None and f < len(flows_fwd):
                    next_c = _warp_core_by_flow(next_c, flows_fwd[f], h, w, sign=1.0)
                cu |= next_c
            core = cu
        if not np.any(core):
            continue
        closed = cv2.morphologyEx(core, cv2.MORPH_CLOSE, k_close)
        # Close 1D gaps along the 4 outer borders in a helper copy to fill U-shaped hero hollows touching edges.
        k_b = _odd(145.0 * scale, 5)
        closed_b = closed.copy()
        kh = np.ones((1, k_b), dtype=np.uint8)
        kv = np.ones((k_b, 1), dtype=np.uint8)
        closed_b[0:1, :] = cv2.morphologyEx(closed_b[0:1, :], cv2.MORPH_CLOSE, kh)
        closed_b[h - 1:h, :] = cv2.morphologyEx(closed_b[h - 1:h, :], cv2.MORPH_CLOSE, kh)
        closed_b[:, 0:1] = cv2.morphologyEx(closed_b[:, 0:1], cv2.MORPH_CLOSE, kv)
        closed_b[:, w - 1:w] = cv2.morphologyEx(closed_b[:, w - 1:w], cv2.MORPH_CLOSE, kv)
        holes = (binary_fill_holes(closed_b > 0)) & (~(closed_b > 0))
        filled = ((closed > 0) | holes).astype(np.uint8)
        dil = cv2.dilate(filled, k_dil)
        if float(dil.mean()) >= whip_frac:
            full_masks[f] = 1.0
            continue
        inv = (dil == 0).astype(np.uint8)
        dist = cv2.distanceTransform(inv, cv2.DIST_L2, 5)
        ramp = np.clip(dist / f_px, 0.0, 1.0)
        soft = np.where(dil > 0, 1.0, 0.5 * (1.0 + np.cos(np.pi * ramp))).astype(np.float32)
        soft[dist >= f_px] = 0.0
        full_masks[f] = soft

    # Keep mask_lat crisp (3-frame [0.2, 0.6, 0.2] skipping whip frames) for tight DiT pinning.
    lat_masks = full_masks
    if n >= 3:
        m_lat_sm = np.empty_like(full_masks)
        for f in range(n):
            if whip_flags[f]:
                m_lat_sm[f] = full_masks[f]
                continue
            w_cur = full_masks[f]
            w_prev = full_masks[f - 1] if (f > 0 and not whip_flags[f - 1] and (is_cut is None or not bool(is_cut[f]))) else w_cur
            w_next = full_masks[f + 1] if (f + 1 < n and not whip_flags[f + 1] and (is_cut is None or not bool(is_cut[f + 1]))) else w_cur
            m_lat_sm[f] = 0.2 * w_prev + 0.6 * w_cur + 0.2 * w_next
        lat_masks = np.clip(m_lat_sm, 0.0, 1.0)

    h_lat, w_lat = h // 16, w // 16
    mh, mw = h // 8, w // 8
    mask_lat = lat_masks.reshape(n, h_lat, 16, w_lat, 16).max(axis=(2, 4)).astype(np.float32)

    # Stabilize splice_mask with a 5-frame cut-aware Gaussian across ALL frames (including whip-pan transitions).
    splice_raw = np.stack(
        [cv2.resize(full_masks[f], (mw, mh), interpolation=cv2.INTER_AREA) for f in range(n)],
        axis=0,
    ).astype(np.float32)
    if n >= 3:
        kern = ((-2, 0.12), (-1, 0.22), (0, 0.32), (1, 0.22), (2, 0.12))
        splice_sm = np.empty_like(splice_raw)
        for f in range(n):
            acc = np.zeros((mh, mw), dtype=np.float32)
            wsum = 0.0
            for off, wt in kern:
                j = f + off
                if j < 0 or j >= n:
                    continue
                if is_cut is not None:
                    step_ok = True
                    lo, hi = (j + 1, f) if off < 0 else (f + 1, j)
                    for ck in range(lo, hi + 1):
                        if bool(is_cut[ck]):
                            step_ok = False
                            break
                    if not step_ok:
                        continue
                acc += wt * splice_raw[j]
                wsum += wt
            splice_sm[f] = acc / max(wsum, 1e-6)
        splice_mask = splice_sm
    else:
        splice_mask = splice_raw
    return mask_lat, np.clip(splice_mask, 0.0, 1.0)


def _video_info(path: Path) -> tuple[int, int, int]:
    out = subprocess.run(
        [FFPROBE, "-v", "error", "-show_streams", "-count_frames", "-of", "json", str(path)],
        check=True, capture_output=True, text=True,
    ).stdout
    st = next(s for s in json.loads(out)["streams"] if s["codec_type"] == "video")
    return int(st["width"]), int(st["height"]), int(st.get("nb_read_frames") or st["nb_frames"])


def _read_frames(path: Path) -> np.ndarray:
    w, h, _ = _video_info(path)
    raw = subprocess.run(
        [FFMPEG, "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        check=True, capture_output=True,
    ).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3).copy()


def _write_lossless(frames: np.ndarray, path: Path) -> None:
    _, h, w, _ = frames.shape
    cmd = [
        FFMPEG, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{w}x{h}", "-r", "24", "-i", "-",
        "-c:v", "libx264", "-crf", "0", "-preset", "veryfast", "-pix_fmt", "yuv444p",
        "-movflags", "+faststart", str(path),
    ]
    subprocess.run(cmd, input=np.ascontiguousarray(frames).tobytes(), check=True)


def cmd_analyze(args) -> None:
    t0 = time.perf_counter()
    frames = _read_frames(args.video)
    n, h, w, _ = frames.shape
    grays = [cv2.cvtColor(frames[i], cv2.COLOR_RGB2GRAY) for i in range(n)]
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)

    res_mags = np.zeros((n, h, w), dtype=np.float32)
    warped_lds = np.zeros((n, h, w), dtype=np.float32)
    fh, fw = max(16, h // 2), max(16, w // 2)
    flows_fwd = np.zeros((max(0, n - 1), fh, fw, 2), dtype=np.float16)
    cam_speeds = np.zeros((n,), dtype=np.float32)
    is_cut = np.zeros((n,), dtype=bool)
    raw_flow_p98 = np.zeros((n,), dtype=np.float32)
    res_p98 = np.zeros((n,), dtype=np.float32)
    res_p995 = np.zeros((n,), dtype=np.float32)
    luma_p99 = np.zeros((n,), dtype=np.float32)
    yy, xx = np.meshgrid(np.arange(h, dtype=np.float32), np.arange(w, dtype=np.float32), indexing="ij")

    for f in range(n - 1):
        fl_f = dis.calc(grays[f], grays[f + 1], None)
        mag_f = np.sqrt(fl_f[..., 0] ** 2 + fl_f[..., 1] ** 2)
        ld_raw = np.abs(grays[f + 1].astype(np.float32) - grays[f].astype(np.float32))
        q25, _, q98 = np.quantile(mag_f, [0.25, 0.50, 0.98])
        cut = bool(q25 >= 35.0 and ld_raw.mean() >= 45.0)
        is_cut[f + 1] = cut
        if not cut:
            flows_fwd[f] = cv2.resize(fl_f, (fw, fh), interpolation=cv2.INTER_LINEAR).astype(np.float16)
            cam_flow, cam_med = estimate_camera_flow(fl_f, h, w)
            res = fl_f - cam_flow
            rmag = np.sqrt(res[..., 0] ** 2 + res[..., 1] ** 2)
            rq98, rq995 = np.quantile(rmag, [0.98, 0.995])
            # Warp frame f into frame f+1 by camera flow so steady pans yield low luma delta.
            map_x = (xx - cam_flow[..., 0]).astype(np.float32)
            map_y = (yy - cam_flow[..., 1]).astype(np.float32)
            prev_warped = cv2.remap(grays[f], map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            wld = np.abs(grays[f + 1].astype(np.float32) - prev_warped.astype(np.float32))

            cam_speeds[f] = max(cam_speeds[f], cam_med)
            cam_speeds[f + 1] = max(cam_speeds[f + 1], cam_med)
            res_mags[f] = np.maximum(res_mags[f], rmag)
            res_mags[f + 1] = np.maximum(res_mags[f + 1], rmag)
            warped_lds[f] = np.maximum(warped_lds[f], wld)
            warped_lds[f + 1] = np.maximum(warped_lds[f + 1], wld)
            raw_flow_p98[f] = max(raw_flow_p98[f], float(q98))
            raw_flow_p98[f + 1] = max(raw_flow_p98[f + 1], float(q98))
            res_p98[f] = max(res_p98[f], float(rq98))
            res_p98[f + 1] = max(res_p98[f + 1], float(rq98))
            res_p995[f] = max(res_p995[f], float(rq995))
            res_p995[f + 1] = max(res_p995[f + 1], float(rq995))
            lp = float(np.quantile(wld, 0.99))
            luma_p99[f] = max(luma_p99[f], lp)
            luma_p99[f + 1] = max(luma_p99[f + 1], lp)

    # Smooth cam_speeds across 3-frame same-shot neighbors to prevent whip-pan boundary chatter.
    if n >= 3:
        cs_sm = cam_speeds.copy()
        for f in range(n):
            vals = [float(cam_speeds[f])]
            if f > 0 and not bool(is_cut[f]):
                vals.append(float(cam_speeds[f - 1]))
            if f + 1 < n and not bool(is_cut[f + 1]):
                vals.append(float(cam_speeds[f + 1]))
            cs_sm[f] = float(np.median(vals))
        cam_speeds = cs_sm

    spans = token_frame_spans(n)
    slot_scores = np.zeros((len(spans),), dtype=np.float32)
    for tok, f0, f1 in spans:
        rf = float(res_p98[f0:f1 + 1].max())
        cs = float(cam_speeds[f0:f1 + 1].max())
        eff_flow = max(rf, cs if cs >= args.whip_speed else 0.0)
        lp = float(luma_p99[f0:f1 + 1].max())
        slot_scores[tok] = eff_flow + 0.10 * lp

    active_slots = select_smeared_slots(
        slot_scores, n,
        burst_q=args.burst_q, min_frac=args.min_burst_frac, max_frac=args.max_burst_frac,
        abs_floor=args.flow_low, high_smear_floor=args.high_smear_floor,
    )
    active_4f = [t for t in active_slots if t % 5 != 0]
    active_frames: list[int] = []
    active_set = set(active_slots)
    for tok, f0, f1 in spans:
        if tok in active_set:
            active_frames.extend(range(f0, f1 + 1))
    active_frames = sorted(set(active_frames))

    mask_lat, splice_mask = build_spatial_masks(
        res_mags, warped_lds, h, w,
        flow_low=args.flow_low, luma_thr=args.luma_thr,
        dilate_px=args.dilate_px, feather_px=args.feather_px, whip_frac=args.whip_frac,
        whip_speed=args.whip_speed, min_area=args.min_area, cam_speeds=cam_speeds,
        is_cut=is_cut, traj_union=not args.no_traj_union, flows_fwd=flows_fwd,
        flow_grow_ratio=args.flow_grow_ratio, grow_radius_px=args.grow_radius_px,
        min_comp_luma_err=args.min_comp_luma_err,
    )

    active_f_mask = np.zeros((n,), dtype=bool)
    for fi in active_frames:
        active_f_mask[fi] = True
    mean_area_active = float(splice_mask[active_f_mask].mean()) if np.any(active_f_mask) else 0.0

    args.out_npz.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        str(args.out_npz),
        n_frames=np.int32(n),
        height=np.int32(h),
        width=np.int32(w),
        flow_p98=res_p98,
        raw_flow_p98=raw_flow_p98,
        res_p98=res_p98,
        res_p995=res_p995,
        luma_p99=luma_p99,
        cam_speeds=cam_speeds,
        is_cut=is_cut.astype(np.uint8),
        slot_scores=slot_scores,
        active_slots=np.asarray(active_slots, dtype=np.int32),
        active_4f_slots=np.asarray(active_4f, dtype=np.int32),
        active_frames=np.asarray(active_frames, dtype=np.int32),
        mask_lat=mask_lat,
        splice_mask=splice_mask,
    )
    dt = time.perf_counter() - t0
    summary = {
        "n_frames": n, "size": [w, h], "seconds": round(dt, 3),
        "n_slots_total": len(spans), "active_slots": active_slots,
        "active_frames_count": len(active_frames),
        "active_frac": round(len(active_frames) / float(max(1, n)), 3),
        "mean_mask_area_on_active": round(mean_area_active, 3),
        "max_cam_speed": round(float(cam_speeds.max()), 2),
        "max_res_p98": round(float(res_p98.max()), 2),
        "max_raw_flow_p98": round(float(raw_flow_p98.max()), 2),
        "max_luma_p99": round(float(luma_p99.max()), 2),
    }
    print("[chrono_oracle]", json.dumps(summary, ensure_ascii=False))


_LAB_BAND_CENTERS = (0.0, 85.0, 170.0, 255.0)
_LAB_BAND_SIGMA = 55.0


def _compute_lab_corr_bands(
    orig_rgb: np.ndarray,
    rep_rgb: np.ndarray,
    sigma_px: float = 36.0,
    tau_l: float = 26.0,
    tau_ab: float = 20.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Return low-res 4-band Lab correction grids [4, sh, sw, 3] and full-res rep Lab [h, w, 3]."""
    h, w = orig_rgb.shape[:2]
    o_lab = cv2.cvtColor(orig_rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    r_lab = cv2.cvtColor(rep_rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    diff = o_lab - r_lab
    dl = diff[..., 0]
    dab2 = diff[..., 1] ** 2 + diff[..., 2] ** 2
    w_conf = np.exp(-0.5 * (dl / tau_l) ** 2 - 0.5 * dab2 / (tau_ab ** 2)).astype(np.float32) + 0.02

    sh, sw = max(8, h // 4), max(8, w // 4)
    scale = float(w) / 1344.0
    sig_s = max(2.0, (sigma_px * scale) / 4.0)
    lo_s = cv2.resize(o_lab[..., 0], (sw, sh), interpolation=cv2.INTER_AREA)
    ws = cv2.resize(w_conf, (sw, sh), interpolation=cv2.INTER_AREA)
    ds = np.stack([cv2.resize(diff[..., c], (sw, sh), interpolation=cv2.INTER_AREA) for c in range(3)], axis=-1)

    bands_s = np.empty((len(_LAB_BAND_CENTERS), sh, sw, 3), dtype=np.float32)
    for bi, ctr in enumerate(_LAB_BAND_CENTERS):
        bk_s = np.exp(-0.5 * ((lo_s - ctr) / _LAB_BAND_SIGMA) ** 2).astype(np.float32)
        wb = ws * bk_s
        wb_blur = cv2.GaussianBlur(wb, (0, 0), sig_s) + 1e-5
        for c in range(3):
            bands_s[bi, ..., c] = cv2.GaussianBlur(ds[..., c] * wb, (0, 0), sig_s) / wb_blur
    return bands_s, r_lab


def _apply_lab_corr_bands(
    r_lab: np.ndarray,
    bands_s: np.ndarray,
    max_dl: float = 24.0,
    max_dab: float = 16.0,
) -> np.ndarray:
    h, w = r_lab.shape[:2]
    r_l_full = r_lab[..., 0]
    corr_full = np.zeros((h, w, 3), dtype=np.float32)
    w_sum_full = np.zeros((h, w, 1), dtype=np.float32)
    for bi, ctr in enumerate(_LAB_BAND_CENTERS):
        band_corr = cv2.resize(bands_s[bi], (w, h), interpolation=cv2.INTER_LINEAR)
        bk_full = np.exp(-0.5 * ((r_l_full - ctr) / _LAB_BAND_SIGMA) ** 2).astype(np.float32)[..., None]
        corr_full += band_corr * bk_full
        w_sum_full += bk_full
    corr = corr_full / np.maximum(w_sum_full, 1e-5)
    corr[..., 0] = np.clip(corr[..., 0], -max_dl, max_dl)
    corr[..., 1:] = np.clip(corr[..., 1:], -max_dab, max_dab)
    out_lab = np.clip(np.rint(r_lab + corr), 0.0, 255.0).astype(np.uint8)
    return cv2.cvtColor(out_lab, cv2.COLOR_LAB2RGB)


def bilateral_lab_lock(
    orig_rgb: np.ndarray,
    rep_rgb: np.ndarray,
    sigma_px: float = 36.0,
    tau_l: float = 26.0,
    tau_ab: float = 20.0,
    max_dl: float = 24.0,
    max_dab: float = 16.0,
) -> np.ndarray:
    """Edge-aware 4-band joint-bilateral local Lab tonal lock (RGB input/output)."""
    bands_s, r_lab = _compute_lab_corr_bands(orig_rgb, rep_rgb, sigma_px=sigma_px, tau_l=tau_l, tau_ab=tau_ab)
    return _apply_lab_corr_bands(r_lab, bands_s, max_dl=max_dl, max_dab=max_dab)


def bilateral_lab_lock_sequence(
    orig: np.ndarray,
    rep: np.ndarray,
    active_mask: np.ndarray | None = None,
    is_cut: np.ndarray | None = None,
    sigma_px: float = 36.0,
    tau_l: float = 26.0,
    tau_ab: float = 20.0,
    max_dl: float = 24.0,
    max_dab: float = 16.0,
) -> dict[int, np.ndarray]:
    """Temporally smoothed 4-band joint-bilateral local Lab lock across same-shot active frames."""
    n = min(len(orig), len(rep))
    flags = np.ones((n,), dtype=bool) if active_mask is None else np.asarray(active_mask[:n], dtype=bool)
    bands_map: dict[int, np.ndarray] = {}
    rlab_map: dict[int, np.ndarray] = {}
    for f in range(n):
        if not flags[f]:
            continue
        b_s, r_l = _compute_lab_corr_bands(orig[f], rep[f], sigma_px=sigma_px, tau_l=tau_l, tau_ab=tau_ab)
        bands_map[f] = b_s
        rlab_map[f] = r_l

    kern = ((-2, 0.12), (-1, 0.22), (0, 0.32), (1, 0.22), (2, 0.12))
    tau_t = 3.0
    locked: dict[int, np.ndarray] = {}
    for f in sorted(bands_map):
        b_cur = bands_map[f]
        acc = np.zeros_like(b_cur, dtype=np.float32)
        wsum = np.zeros_like(b_cur, dtype=np.float32)
        for off, wt in kern:
            j = f + off
            if j not in bands_map:
                continue
            if is_cut is not None:
                lo, hi = (j + 1, f) if off < 0 else (f + 1, j)
                if any(bool(is_cut[ck]) for ck in range(lo, hi + 1)):
                    continue
            b_nb = bands_map[j]
            # Bilateral temporal weight removes small frame-to-frame wobble while preserving 100% strobe cancellation.
            if off == 0:
                w_eff = np.full_like(b_cur, wt, dtype=np.float32)
            else:
                w_eff = (wt * np.exp(-0.5 * ((b_nb - b_cur) / tau_t) ** 2)).astype(np.float32)
            acc += w_eff * b_nb
            wsum += w_eff
        sm_bands = acc / np.maximum(wsum, 1e-6)
        locked[f] = _apply_lab_corr_bands(rlab_map[f], sm_bands, max_dl=max_dl, max_dab=max_dab)
    return locked


def align_feather_seam(
    orig_rgb: np.ndarray,
    rep_rgb: np.ndarray,
    alpha: np.ndarray,
    max_shift_px: float = 14.0,
) -> np.ndarray:
    """DIS-flow-align residual background drift inside the feather skirt while keeping alpha>=0.55 core unwarped."""
    amean = float(alpha.mean())
    if amean <= 0.01 or amean >= 0.98:
        return rep_rgb
    h, w = orig_rgb.shape[:2]
    sh, sw = max(16, h // 2), max(16, w // 2)
    og = cv2.resize(cv2.cvtColor(orig_rgb, cv2.COLOR_RGB2GRAY), (sw, sh), interpolation=cv2.INTER_AREA)
    rg = cv2.resize(cv2.cvtColor(rep_rgb, cv2.COLOR_RGB2GRAY), (sw, sh), interpolation=cv2.INTER_AREA)
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    fl_s = dis.calc(og, rg, None)
    fx = cv2.resize(fl_s[..., 0], (w, h), interpolation=cv2.INTER_LINEAR) * (float(w) / float(sw))
    fy = cv2.resize(fl_s[..., 1], (w, h), interpolation=cv2.INTER_LINEAR) * (float(h) / float(sh))
    fx = cv2.GaussianBlur(fx, (0, 0), 3.0)
    fy = cv2.GaussianBlur(fy, (0, 0), 3.0)
    mag = np.sqrt(fx * fx + fy * fy)
    cap_scale = np.where(mag > max_shift_px, max_shift_px / np.maximum(mag, 1e-6), 1.0).astype(np.float32)
    fx *= cap_scale
    fy *= cap_scale

    t = np.clip((alpha - 0.10) / (0.55 - 0.10), 0.0, 1.0).astype(np.float32)
    smooth = t * t * (3.0 - 2.0 * t)
    w_seam = 1.0 - smooth
    yy, xx = np.meshgrid(np.arange(h, dtype=np.float32), np.arange(w, dtype=np.float32), indexing="ij")
    mx = (xx + fx * w_seam).astype(np.float32)
    my = (yy + fy * w_seam).astype(np.float32)
    return cv2.remap(rep_rgb, mx, my, interpolation=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def cmd_splice(args) -> None:
    t0 = time.perf_counter()
    orig = _read_frames(args.orig)
    rep = _read_frames(args.repaired)
    n = min(len(orig), len(rep))
    orig, rep = orig[:n], rep[:n]
    h, w = orig.shape[1], orig.shape[2]
    data = np.load(str(args.npz))
    splice_mask = data["splice_mask"][:n].astype(np.float32)
    active_frames = {int(f) for f in data["active_frames"].tolist()}
    is_cut = data["is_cut"][:n].astype(bool) if "is_cut" in data.files else None
    use_active_only = not args.all_frames

    alphas: dict[int, np.ndarray] = {}
    active_flags = np.zeros((n,), dtype=bool)
    for f in range(n):
        if use_active_only and f not in active_frames:
            continue
        a = np.clip(cv2.resize(splice_mask[f], (w, h), interpolation=cv2.INTER_LINEAR), 0.0, 1.0)
        if float(a.max()) <= 1e-4:
            continue
        alphas[f] = a
        active_flags[f] = True

    locked_map: dict[int, np.ndarray] = {}
    if not args.no_local_lab_lock and np.any(active_flags):
        locked_map = bilateral_lab_lock_sequence(orig, rep, active_mask=active_flags, is_cut=is_cut)

    out = orig.copy()
    seam_aligned = 0
    for f in sorted(alphas):
        a = alphas[f]
        o_f = orig[f].astype(np.float32)
        if not args.no_local_lab_lock:
            r_u8 = locked_map[f]
        else:
            r_u8 = rep[f]
            if args.lab_match:
                sel = a >= 0.5
                if float(sel.mean()) >= 0.02:
                    o_lab = cv2.cvtColor(orig[f], cv2.COLOR_RGB2LAB).astype(np.float32)
                    r_lab = cv2.cvtColor(r_u8, cv2.COLOR_RGB2LAB).astype(np.float32)
                    delta = o_lab[sel].mean(axis=0) - r_lab[sel].mean(axis=0)
                    delta = np.clip(delta, -args.lab_max_shift, args.lab_max_shift)
                    if float(np.abs(delta).max()) > 0.4:
                        r_lab = np.clip(r_lab + delta.reshape(1, 1, 3), 0.0, 255.0).astype(np.uint8)
                        r_u8 = cv2.cvtColor(r_lab, cv2.COLOR_LAB2RGB)

        if not args.no_seam_align and 0.01 < float(a.mean()) < 0.98:
            r_u8 = align_feather_seam(orig[f], r_u8, a, max_shift_px=args.seam_max_shift)
            seam_aligned += 1

        a3 = a[..., None]
        out[f] = np.clip(np.rint(o_f * (1.0 - a3) + r_u8.astype(np.float32) * a3), 0.0, 255.0).astype(np.uint8)

    _write_lossless(out, args.out)
    print(f"[chrono_splice] {n}f {w}x{h} active={len(alphas)} local_lab_seq={not args.no_local_lab_lock} seam_align={seam_aligned} in {time.perf_counter()-t0:.2f}s -> {args.out}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Chrono Trigger optical-flow smear oracle and local-Lab-locked compositor.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    pa = sub.add_parser("analyze")
    pa.add_argument("--video", required=True, type=Path)
    pa.add_argument("--out-npz", required=True, type=Path)
    pa.add_argument("--flow-low", type=float, default=18.0)
    pa.add_argument("--luma-thr", type=float, default=48.0)
    pa.add_argument("--burst-q", type=float, default=0.55)
    pa.add_argument("--min-burst-frac", type=float, default=0.35)
    pa.add_argument("--max-burst-frac", type=float, default=0.65)
    pa.add_argument("--high-smear-floor", type=float, default=36.0)
    pa.add_argument("--dilate-px", type=int, default=26)
    pa.add_argument("--feather-px", type=int, default=38)
    pa.add_argument("--whip-frac", type=float, default=0.76)
    pa.add_argument("--whip-speed", type=float, default=24.0)
    pa.add_argument("--min-area", type=int, default=800)
    pa.add_argument("--flow-grow-ratio", type=float, default=0.28)
    pa.add_argument("--grow-radius-px", type=int, default=144)
    pa.add_argument("--min-comp-luma-err", type=float, default=12.0)
    pa.add_argument("--no-traj-union", action="store_true")
    pa.set_defaults(fn=cmd_analyze)

    ps = sub.add_parser("splice")
    ps.add_argument("--orig", required=True, type=Path)
    ps.add_argument("--repaired", required=True, type=Path)
    ps.add_argument("--npz", required=True, type=Path)
    ps.add_argument("--out", required=True, type=Path)
    ps.add_argument("--all-frames", action="store_true")
    ps.add_argument("--no-local-lab-lock", action="store_true")
    ps.add_argument("--no-seam-align", action="store_true")
    ps.add_argument("--seam-max-shift", type=float, default=14.0)
    ps.add_argument("--lab-match", action="store_true")
    ps.add_argument("--lab-max-shift", type=float, default=6.0)
    ps.set_defaults(fn=cmd_splice)

    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
