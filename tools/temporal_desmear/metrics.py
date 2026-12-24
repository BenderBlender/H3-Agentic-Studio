"""Objective metrics for the temporal de-smear comparison (CPU, OpenCV; run with C:\\Python310).

usage: python metrics.py --baseline base.mp4 --video NAME=path.mp4 [--video ...] --out DIR [--peaks 6]

Motion regions are defined once from the BASELINE (DIS optical flow), so every method is measured
on the same pixels. All videos must have the same size and frame count as the baseline.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

import cv2
import numpy as np

FFMPEG = r"M:\Neyrosety\Tela_MiniMax-H3\bin\ffmpeg.exe"
FFPROBE = r"M:\Neyrosety\Tela_MiniMax-H3\bin\ffprobe.exe"


def read_frames(path: str) -> np.ndarray:
    info = json.loads(subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_streams", "-of", "json",
                                      path], check=True, capture_output=True, text=True).stdout)["streams"][0]
    w, h = int(info["width"]), int(info["height"])
    raw = subprocess.run([FFMPEG, "-v", "error", "-i", path, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                         check=True, capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3)


def gray(f):
    return cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)


_DIS = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)


def flow(a, b):
    return _DIS.calc(gray(a), gray(b), None)


def warp(img, fl):
    h, w = fl.shape[:2]
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    return cv2.remap(img, gx + fl[..., 0], gy + fl[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def lap_var(g, mask):
    lap = cv2.Laplacian(g.astype(np.float32), cv2.CV_32F, ksize=3)
    v = lap[mask]
    return float(v.var()) if v.size > 64 else float("nan")


def tenengrad(g, mask):
    gx = cv2.Sobel(g.astype(np.float32), cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(g.astype(np.float32), cv2.CV_32F, 0, 1, ksize=3)
    v = (gx * gx + gy * gy)[mask]
    return float(v.mean()) if v.size > 64 else float("nan")


def psnr(a, b, mask):
    d = (a.astype(np.float32) - b.astype(np.float32))[mask]
    mse = float((d * d).mean()) if d.size else 0.0
    return 99.0 if mse <= 1e-9 else float(10 * np.log10(255.0 ** 2 / mse))


def ghost_score(f, fl_prev, fl_next, prev, nxt, mask):
    """How much frame t looks like a blend of its motion-compensated neighbours minus how much it looks like
    the un-compensated ones. High = frame t contains raw (uncompensated) neighbour content = ghost/double image.
    Computed on the method's own frames and its own flow."""
    g = gray(f).astype(np.float32)
    raw_blend = 0.5 * (gray(prev).astype(np.float32) + gray(nxt).astype(np.float32))
    comp_blend = 0.5 * (warp(gray(prev), fl_prev).astype(np.float32) + warp(gray(nxt), fl_next).astype(np.float32))
    e_raw = np.abs(g - raw_blend)[mask].mean()
    e_comp = np.abs(g - comp_blend)[mask].mean()
    return float(e_comp / max(e_raw, 1e-3))  # <1 good motion compensation; ~1 means frame = smear of neighbours


def analyse(frames: np.ndarray, base: np.ndarray, motion: list[np.ndarray], static: list[np.ndarray]) -> dict:
    n = len(frames)
    per = {k: [] for k in ("lap_motion", "ten_motion", "lap_static", "lap_full", "warp_err", "ghost",
                           "psnr_static", "flicker_static", "dE_full")}
    flows_f = [flow(frames[i], frames[i + 1]) for i in range(n - 1)]  # t -> t+1
    flows_b = [flow(frames[i + 1], frames[i]) for i in range(n - 1)]  # t+1 -> t
    for t in range(n):
        g = gray(frames[t])
        m, s = motion[t], static[t]
        per["lap_motion"].append(lap_var(g, m))
        per["ten_motion"].append(tenengrad(g, m))
        per["lap_static"].append(lap_var(g, s))
        per["lap_full"].append(lap_var(g, np.ones_like(m)))
        per["psnr_static"].append(psnr(frames[t], base[t], s))
        la = cv2.cvtColor(frames[t], cv2.COLOR_BGR2LAB).astype(np.float32)
        lb = cv2.cvtColor(base[t], cv2.COLOR_BGR2LAB).astype(np.float32)
        per["dE_full"].append(float(np.sqrt(((la - lb) ** 2).sum(-1)).mean() * (100 / 255)))
        if t < n - 1:
            # backward warp of t+1 into t using flow t->t+1, forward-backward consistency mask
            fw, bw = flows_f[t], flows_b[t]
            back = warp(bw, fw)
            ok = (np.linalg.norm(fw + back, axis=-1) < 1.5)
            pred = warp(frames[t + 1], fw)
            err = np.abs(pred.astype(np.float32) - frames[t].astype(np.float32)).mean(-1)
            mm = ok & m
            per["warp_err"].append(float(err[mm].mean()) if mm.sum() > 64 else float("nan"))
            sd = np.abs(gray(frames[t + 1]).astype(np.float32) - g.astype(np.float32))[s & static[t + 1]]
            per["flicker_static"].append(float(sd.mean()) if sd.size > 64 else float("nan"))
        if 0 < t < n - 1:
            per["ghost"].append(ghost_score(frames[t], flows_b[t - 1], flows_f[t], frames[t - 1], frames[t + 1], m))
    return per


def summarize(per: dict, weights: np.ndarray) -> dict:
    out = {}
    for k, v in per.items():
        a = np.asarray(v, np.float64)
        ok = np.isfinite(a)
        out[k] = float(np.nanmean(a)) if ok.any() else None
    # motion-weighted (fast frames count more)
    for k in ("lap_motion", "ten_motion"):
        a = np.asarray(per[k], np.float64); ok = np.isfinite(a)
        out[k + "_wfast"] = float((a[ok] * weights[ok]).sum() / weights[ok].sum()) if ok.any() else None
    return out


def pick_peaks(mag: np.ndarray, k: int, gap: int = 8) -> list[int]:
    order = np.argsort(-mag)
    chosen: list[int] = []
    for i in order:
        if all(abs(int(i) - c) >= gap for c in chosen):
            chosen.append(int(i))
        if len(chosen) == k:
            break
    return sorted(chosen)


def crop_box(mask: np.ndarray, w: int, h: int, cw: int, ch: int):
    ys, xs = np.nonzero(mask)
    cx, cy = (int(xs.mean()), int(ys.mean())) if xs.size else (w // 2, h // 2)
    x0 = int(np.clip(cx - cw // 2, 0, w - cw)); y0 = int(np.clip(cy - ch // 2, 0, h - ch))
    return x0, y0


def sheet(videos: dict[str, np.ndarray], peaks: list[int], motion: list[np.ndarray], out: Path, labels: dict[str, str]):
    names = list(videos)
    h, w = next(iter(videos.values())).shape[1:3]
    ch, cw = h // 2, h // 2  # square crops, 1:1 pixels
    rows = []
    for t in peaks:
        x0, y0 = crop_box(motion[t], w, h, cw, ch)
        tiles = []
        for n in names:
            c = videos[n][t, y0:y0 + ch, x0:x0 + cw].copy()
            cv2.rectangle(c, (0, 0), (cw - 1, 26), (0, 0, 0), -1)
            cv2.putText(c, f"{labels[n]}  f{t}", (6, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)
            tiles.append(c)
        rows.append(np.concatenate(tiles, 1))
    cv2.imwrite(str(out), np.concatenate(rows, 0), [cv2.IMWRITE_JPEG_QUALITY, 92])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline", required=True)
    ap.add_argument("--video", action="append", default=[], help="NAME=path.mp4")
    ap.add_argument("--out", required=True)
    ap.add_argument("--peaks", type=int, default=6)
    ap.add_argument("--blind", default="", help="json mapping NAME->label for sheet (blind letters)")
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)

    base = read_frames(a.baseline)
    n, h, w = base.shape[:3]
    bflow = [flow(base[i], base[i + 1]) for i in range(n - 1)]
    mags = [np.linalg.norm(f, axis=-1) for f in bflow]
    mags.append(mags[-1])
    motion, static, mean_mag = [], [], []
    for m in mags:
        thr = max(2.0, float(np.percentile(m, 90)))
        mm = cv2.dilate((m > thr).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
        motion.append(mm)
        static.append(cv2.erode((m < 0.5).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0)
        mean_mag.append(float(m[mm].mean()) if mm.any() else 0.0)
    mean_mag = np.asarray(mean_mag)
    weights = mean_mag / max(mean_mag.max(), 1e-6)

    videos = {"baseline": base}
    for spec in a.video:
        name, path = spec.split("=", 1)
        v = read_frames(path)
        if v.shape != base.shape:
            raise SystemExit(f"{name}: shape {v.shape} != baseline {base.shape}")
        videos[name] = v

    result = {"frames": n, "size": [w, h], "motion_px_per_frame_mean": float(mean_mag.mean()),
              "peaks": pick_peaks(mean_mag, a.peaks), "methods": {}}
    per_frame = {}
    for name, v in videos.items():
        per = analyse(v, base, motion, static)
        per_frame[name] = per
        result["methods"][name] = summarize(per, weights)
        print(name, json.dumps(result["methods"][name]), flush=True)
    (out / "metrics.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    (out / "metrics_per_frame.json").write_text(json.dumps(per_frame), encoding="utf-8")
    labels = json.loads(Path(a.blind).read_text()) if a.blind else {k: k for k in videos}
    sheet(videos, result["peaks"], motion, out / ("peaks_blind.jpg" if a.blind else "peaks.jpg"), labels)


if __name__ == "__main__":
    main()
