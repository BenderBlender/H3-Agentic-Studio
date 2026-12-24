"""Physical Smear & Foreground Motion Oracle + seamless spliced Lab-aligned compositor for Tela Chrono.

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


def select_smeared_slots(
    slot_scores: np.ndarray,
    n_frames: int,
    burst_q: float = 0.55,
    min_frac: float = 0.30,
    max_frac: float = 0.65,
    abs_floor: float = 4.0,
) -> list[int]:
    """Pick smeared 4-frame slots (tok % 5 != 0) plus adjacent/high-motion 1-frame anchors (tok > 0)."""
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
        ranked_asc = sorted(chosen, key=lambda t: float(slot_scores[t]))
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
    """Estimate smooth 2D partial-affine background camera flow (RANSAC biased to frame borders)."""
    step = max(12, min(h, w) // 24)
    ys = np.arange(step // 2, h, step, dtype=np.float32)
    xs = np.arange(step // 2, w, step, dtype=np.float32)
    gy, gx = np.meshgrid(ys, xs, indexing="ij")
    pts_x, pts_y = gx.ravel(), gy.ravel()
    fx = flow[pts_y.astype(np.int32), pts_x.astype(np.int32), 0]
    fy = flow[pts_y.astype(np.int32), pts_x.astype(np.int32), 1]

    # Prefer outer 25% border ring if it gives enough points (avoids hero dominance).
    border = (pts_x < w * 0.25) | (pts_x > w * 0.75) | (pts_y < h * 0.25) | (pts_y > h * 0.75)
    if int(border.sum()) >= 30:
        bx, by, bfx, bfy = pts_x[border], pts_y[border], fx[border], fy[border]
    else:
        bx, by, bfx, bfy = pts_x, pts_y, fx, fy

    src = np.stack([bx, by], axis=1).astype(np.float32)
    dst = np.stack([bx + bfx, by + bfy], axis=1).astype(np.float32)
    M, _ = cv2.estimateAffinePartial2D(src, dst, method=cv2.RANSAC, ransacReprojThreshold=3.5, maxIters=400)
    if M is not None and np.all(np.isfinite(M)):
        yy, xx = np.meshgrid(np.arange(h, dtype=np.float32), np.arange(w, dtype=np.float32), indexing="ij")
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


def build_spatial_masks(
    flow_mags: np.ndarray,
    luma_deltas: np.ndarray,
    h: int,
    w: int,
    flow_low: float = 18.0,
    luma_thr: float = 48.0,
    dilate_px: int = 24,
    feather_px: int = 24,
    whip_frac: float = 0.84,
    close_px: int = 33,
    whip_speed: float = 24.0,
    min_area: int = 400,
    cam_speeds: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Generate smooth foreground smear masks:
      - mask_lat: [N, H//16, W//16] float32 (DiT DD Soft 0.2 control)
      - splice_mask: [N, H//8, W//8] float32 (pixel-level seamless compositor)
    """
    n = int(flow_mags.shape[0])
    scale = float(w) / 1344.0
    k_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (_odd(close_px * scale, 5), _odd(close_px * scale, 5)))
    k_dil = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (_odd(dilate_px * 2 * scale, 5), _odd(dilate_px * 2 * scale, 5)))
    f_px = max(4.0, float(feather_px) * scale)
    min_px = max(1, int(round(min_area * scale * scale)))

    full_masks = np.zeros((n, h, w), dtype=np.float32)
    for f in range(n):
        if cam_speeds is not None and float(cam_speeds[f]) >= whip_speed:
            full_masks[f] = 1.0
            continue
        core = ((flow_mags[f] >= flow_low) | (luma_deltas[f] >= luma_thr)).astype(np.uint8)
        if not np.any(core):
            continue
        if min_px > 1:
            num, labels, stats, _ = cv2.connectedComponentsWithStats(core, connectivity=8)
            clean = np.zeros_like(core)
            for i in range(1, num):
                if stats[i, cv2.CC_STAT_AREA] >= min_px:
                    clean[labels == i] = 1
            core = clean
        if not np.any(core):
            continue
        closed = cv2.morphologyEx(core, cv2.MORPH_CLOSE, k_close)
        filled = binary_fill_holes(closed > 0).astype(np.uint8)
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

    # 3-frame temporal smoothing (max protects leading edge, mean prevents boundary flicker).
    if n >= 3:
        m_max = np.empty_like(full_masks)
        for f in range(n):
            f0, f1 = max(0, f - 1), min(n, f + 2)
            m_max[f] = full_masks[f0:f1].max(axis=0)
        m_sm = np.empty_like(full_masks)
        for f in range(n):
            w_prev = m_max[max(0, f - 1)]
            w_cur = m_max[f]
            w_next = m_max[min(n - 1, f + 1)]
            m_sm[f] = 0.25 * w_prev + 0.5 * w_cur + 0.25 * w_next
        full_masks = np.clip(m_sm, 0.0, 1.0)

    h_lat, w_lat = h // 16, w // 16
    mh, mw = h // 8, w // 8
    mask_lat = full_masks.reshape(n, h_lat, 16, w_lat, 16).max(axis=(2, 4)).astype(np.float32)
    splice_mask = np.stack(
        [cv2.resize(full_masks[f], (mw, mh), interpolation=cv2.INTER_AREA) for f in range(n)],
        axis=0,
    ).astype(np.float32)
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
    cam_speeds = np.zeros((n,), dtype=np.float32)
    is_cut = np.zeros((n,), dtype=bool)
    flow_p98 = np.zeros((n,), dtype=np.float32)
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
            cam_flow, cam_med = estimate_camera_flow(fl_f, h, w)
            res = fl_f - cam_flow
            rmag = np.sqrt(res[..., 0] ** 2 + res[..., 1] ** 2)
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
            flow_p98[f] = max(flow_p98[f], float(q98))
            flow_p98[f + 1] = max(flow_p98[f + 1], float(q98))
            lp = float(np.quantile(wld, 0.99))
            luma_p99[f] = max(luma_p99[f], lp)
            luma_p99[f + 1] = max(luma_p99[f + 1], lp)

    spans = token_frame_spans(n)
    slot_scores = np.zeros((len(spans),), dtype=np.float32)
    for tok, f0, f1 in spans:
        fp = float(flow_p98[f0:f1 + 1].max())
        lp = float(luma_p99[f0:f1 + 1].max())
        slot_scores[tok] = fp + 0.12 * lp

    active_slots = select_smeared_slots(
        slot_scores, n,
        burst_q=args.burst_q, min_frac=args.min_burst_frac, max_frac=args.max_burst_frac,
        abs_floor=args.flow_low,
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
        flow_p98=flow_p98,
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
        "max_flow_p98": round(float(flow_p98.max()), 2),
        "max_luma_p99": round(float(luma_p99.max()), 2),
    }
    print("[chrono_oracle]", json.dumps(summary, ensure_ascii=False))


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
    use_active_only = not args.all_frames

    out = orig.copy()
    for f in range(n):
        if use_active_only and f not in active_frames:
            continue
        a = cv2.resize(splice_mask[f], (w, h), interpolation=cv2.INTER_LINEAR)
        amax = float(a.max())
        if amax <= 1e-4:
            continue
        r_f = rep[f].astype(np.float32)
        o_f = orig[f].astype(np.float32)

        if args.lab_match:
            sel = a >= 0.5
            if float(sel.mean()) >= 0.02:
                o_lab = cv2.cvtColor(orig[f], cv2.COLOR_RGB2LAB).astype(np.float32)
                r_lab = cv2.cvtColor(rep[f], cv2.COLOR_RGB2LAB).astype(np.float32)
                delta = o_lab[sel].mean(axis=0) - r_lab[sel].mean(axis=0)
                delta = np.clip(delta, -args.lab_max_shift, args.lab_max_shift)
                if float(np.abs(delta).max()) > 0.4:
                    r_lab = np.clip(r_lab + delta.reshape(1, 1, 3), 0.0, 255.0).astype(np.uint8)
                    r_f = cv2.cvtColor(r_lab, cv2.COLOR_LAB2RGB).astype(np.float32)

        a3 = np.clip(a, 0.0, 1.0)[..., None]
        out[f] = np.clip(np.rint(o_f * (1.0 - a3) + r_f * a3), 0.0, 255.0).astype(np.uint8)

    _write_lossless(out, args.out)
    print(f"[chrono_splice] {n}f {w}x{h} active={len(active_frames)} in {time.perf_counter()-t0:.2f}s -> {args.out}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Tela Chrono optical-flow smear oracle and masked compositor.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    pa = sub.add_parser("analyze")
    pa.add_argument("--video", required=True, type=Path)
    pa.add_argument("--out-npz", required=True, type=Path)
    pa.add_argument("--flow-low", type=float, default=18.0)
    pa.add_argument("--luma-thr", type=float, default=48.0)
    pa.add_argument("--burst-q", type=float, default=0.55)
    pa.add_argument("--min-burst-frac", type=float, default=0.35)
    pa.add_argument("--max-burst-frac", type=float, default=0.65)
    pa.add_argument("--dilate-px", type=int, default=24)
    pa.add_argument("--feather-px", type=int, default=24)
    pa.add_argument("--whip-frac", type=float, default=0.84)
    pa.add_argument("--whip-speed", type=float, default=24.0)
    pa.add_argument("--min-area", type=int, default=400)
    pa.set_defaults(fn=cmd_analyze)

    ps = sub.add_parser("splice")
    ps.add_argument("--orig", required=True, type=Path)
    ps.add_argument("--repaired", required=True, type=Path)
    ps.add_argument("--npz", required=True, type=Path)
    ps.add_argument("--out", required=True, type=Path)
    ps.add_argument("--all-frames", action="store_true")
    ps.add_argument("--lab-match", action="store_true")
    ps.add_argument("--lab-max-shift", type=float, default=6.0)
    ps.set_defaults(fn=cmd_splice)

    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
