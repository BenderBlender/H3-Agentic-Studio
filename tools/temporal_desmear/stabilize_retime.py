"""Standalone port of ComfyUI-H3-ReTime's H3TemporalStabilizer (flow_bilateral).

No ComfyUI imports. Run with C:\\Python310\\python.exe (requires cv2, numpy, torch).
Specification: ComfyUI-H3-ReTime @ ce5fe07 nodes.py lines 1327-1585.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import time
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn.functional as F

FFMPEG = r"M:\Neyrosety\Tela_MiniMax-H3\bin\ffmpeg.exe"
FFPROBE = r"M:\Neyrosety\Tela_MiniMax-H3\bin\ffprobe.exe"
FPS = 24


def read_rgb_frames(path: Path) -> tuple[np.ndarray, int, int]:
    info = json.loads(
        subprocess.run(
            [FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_streams", "-of", "json", str(path)],
            check=True, capture_output=True, text=True,
        ).stdout
    )["streams"][0]
    w, h = int(info["width"]), int(info["height"])
    raw = subprocess.run(
        [FFMPEG, "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        check=True, capture_output=True,
    ).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3).copy()
    return frames, w, h


def write_lossless_rgb(frames_u8: np.ndarray, out_path: Path, fps: int = FPS) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    _, h, w, _ = frames_u8.shape
    cmd = [
        FFMPEG, "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
        "-c:v", "libx264", "-crf", "0", "-preset", "veryfast", "-pix_fmt", "yuv444p",
        "-movflags", "+faststart", str(out_path),
    ]
    subprocess.run(cmd, input=np.ascontiguousarray(frames_u8).tobytes(), check=True)


def _rgb_to_ycbcr(rgb: torch.Tensor) -> torch.Tensor:
    r, g, b = rgb[:, 0:1], rgb[:, 1:2], rgb[:, 2:3]
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    cb = -0.1145721060573399 * r - 0.3854278939426601 * g + 0.5 * b
    cr = 0.5 * r - 0.4541529083058166 * g - 0.0458470916941834 * b
    return torch.cat([y, cb, cr], dim=1)


def _ycbcr_to_rgb(ycbcr: torch.Tensor) -> torch.Tensor:
    y, cb, cr = ycbcr[:, 0:1], ycbcr[:, 1:2], ycbcr[:, 2:3]
    r = y + 1.5748 * cr
    g = y - 0.1873242729306488 * cb - 0.4681242729306488 * cr
    b = y + 1.8556 * cb
    return torch.cat([r, g, b], dim=1).clamp_(0.0, 1.0)


def _spatial_bilateral_ycbcr(ycbcr: torch.Tensor, spatial_strength: float, motion_threshold: float) -> torch.Tensor:
    if spatial_strength <= 1e-5:
        return ycbcr
    sigma_y = max(1e-4, motion_threshold * (0.6 + 1.4 * spatial_strength))
    sigma_c = max(1e-4, sigma_y * 1.5)
    pad = F.pad(ycbcr, (2, 2, 2, 2), mode="reflect")
    h, w = ycbcr.shape[2], ycbcr.shape[3]
    y0, c0 = ycbcr[:, 0:1], ycbcr[:, 1:3]
    acc_y = torch.zeros_like(y0)
    acc_c = torch.zeros_like(c0)
    w_y = torch.zeros_like(y0)
    w_c = torch.zeros_like(c0)
    inv_2sy2 = 0.5 / (sigma_y * sigma_y)
    inv_2sc2 = 0.5 / (sigma_c * sigma_c)
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            sp_w = float(np.exp(-0.5 * (dx * dx + dy * dy) / 2.0))
            patch = pad[:, :, 2 + dy:2 + dy + h, 2 + dx:2 + dx + w]
            py, pc = patch[:, 0:1], patch[:, 1:3]
            dy_diff = py - y0
            dc_diff = pc - c0
            wy = sp_w * torch.exp(-(dy_diff * dy_diff) * inv_2sy2)
            wc = sp_w * torch.exp(-(dc_diff * dc_diff).sum(dim=1, keepdim=True) * inv_2sc2)
            acc_y += wy * py
            w_y += wy
            acc_c += wc * pc
            w_c += wc
    out_y = acc_y / w_y.clamp_min(1e-6)
    out_c = acc_c / w_c.clamp_min(1e-6)
    return torch.lerp(ycbcr, torch.cat([out_y, out_c], dim=1), min(1.0, spatial_strength))


def _make_base_grid(h: int, w: int, device: torch.device) -> torch.Tensor:
    ys = torch.arange(h, device=device, dtype=torch.float32)
    xs = torch.arange(w, device=device, dtype=torch.float32)
    gy, gx = torch.meshgrid(ys, xs, indexing="ij")
    return torch.stack([gx, gy], dim=-1).unsqueeze(0)


def _warp_with_flow(img_bchw: torch.Tensor, flow_hw2: torch.Tensor, base_grid: torch.Tensor) -> torch.Tensor:
    h, w = img_bchw.shape[2], img_bchw.shape[3]
    coords = base_grid + flow_hw2
    gx = 2.0 * coords[..., 0] / max(w - 1, 1) - 1.0
    gy = 2.0 * coords[..., 1] / max(h - 1, 1) - 1.0
    grid = torch.stack([gx, gy], dim=-1)
    return F.grid_sample(img_bchw, grid, mode="bilinear", padding_mode="border", align_corners=True)


def _compute_dis_flow(dis, gray_a: np.ndarray, gray_b: np.ndarray, target_h: int, target_w: int, scale: float) -> np.ndarray:
    fl = dis.calc(gray_a, gray_b, None)
    if fl.shape[0] != target_h or fl.shape[1] != target_w:
        inv_s = 1.0 / scale
        fl = cv2.resize(fl, (target_w, target_h), interpolation=cv2.INTER_LINEAR) * inv_s
    return fl


def _flow_occlusion_weight(flow_ab: torch.Tensor, flow_ba: torch.Tensor, base_grid: torch.Tensor, occ_tol: float = 1.5) -> torch.Tensor:
    bwd_ch = flow_ba.permute(0, 3, 1, 2)
    warped_ba = _warp_with_flow(bwd_ch, flow_ab, base_grid).permute(0, 2, 3, 1)
    fb_err2 = ((flow_ab + warped_ba) ** 2).sum(dim=-1, keepdim=True)
    mag2 = (flow_ab ** 2).sum(dim=-1, keepdim=True)
    tol2 = (occ_tol * occ_tol) + 0.015 * mag2
    return torch.exp(-0.5 * fb_err2 / tol2).permute(0, 3, 1, 2)


@torch.no_grad()
def stabilize_flow_bilateral(
    frames_u8: np.ndarray,
    *,
    luma_strength: float = 0.35,
    chroma_strength: float = 0.50,
    spatial_strength: float = 0.0,
    temporal_radius: int = 2,
    motion_threshold: float = 0.08,
    flow_scale: float = 0.5,
    mix: float = 1.0,
) -> np.ndarray:
    n, h, w, _ = frames_u8.shape
    if n <= 1 or mix <= 1e-5 or (luma_strength <= 1e-5 and chroma_strength <= 1e-5 and spatial_strength <= 1e-5):
        return frames_u8.copy()

    device = torch.device("cpu")
    sh = max(16, int(round(h * flow_scale)))
    sw = max(16, int(round(w * flow_scale)))
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    grays = []
    for i in range(n):
        g = cv2.cvtColor(frames_u8[i], cv2.COLOR_RGB2GRAY)
        if sh != h or sw != w:
            g = cv2.resize(g, (sw, sh), interpolation=cv2.INTER_AREA)
        grays.append(g)

    base_grid = _make_base_grid(h, w, device)
    ycbcr_cache: dict[int, torch.Tensor] = {}
    flow_cache: dict[tuple[int, int], np.ndarray] = {}

    def get_ycbcr(idx: int) -> torch.Tensor:
        t = ycbcr_cache.get(idx)
        if t is None:
            rgb = torch.from_numpy(frames_u8[idx]).float().div_(255.0).permute(2, 0, 1).unsqueeze(0)
            t = _rgb_to_ycbcr(rgb)
            if spatial_strength > 1e-5:
                t = _spatial_bilateral_ycbcr(t, spatial_strength, motion_threshold)
            ycbcr_cache[idx] = t
        return t

    def get_flow(a: int, b: int) -> torch.Tensor:
        arr = flow_cache.get((a, b))
        if arr is None:
            arr = _compute_dis_flow(dis, grays[a], grays[b], h, w, flow_scale)
            flow_cache[(a, b)] = arr
        return torch.from_numpy(arr).unsqueeze(0)

    rad = max(1, min(int(temporal_radius), n - 1))
    sigma_t = max(0.75, rad * 0.65)
    thr_y = max(1e-4, float(motion_threshold))
    thr_c = max(1e-4, float(motion_threshold) * 1.4)
    inv_2ty2 = 0.5 / (thr_y * thr_y)
    inv_2tc2 = 0.5 / (thr_c * thr_c)
    scene_cut_thr = 0.35

    out_u8 = np.empty_like(frames_u8)
    for i in range(n):
        cur = get_ycbcr(i)
        y0, c0 = cur[:, 0:1], cur[:, 1:3]
        acc_y = y0.clone()
        acc_c = c0.clone()
        sum_wy = torch.ones_like(y0)
        sum_wc = torch.ones_like(y0)

        lo, hi = max(0, i - rad), min(n - 1, i + rad)
        for j in range(lo, hi + 1):
            if j == i:
                continue
            nb = get_ycbcr(j)
            if float((nb[:, 0:1] - y0).abs().mean().item()) > scene_cut_thr:
                continue
            f_ij = get_flow(i, j)
            f_ji = get_flow(j, i)
            occ = _flow_occlusion_weight(f_ij, f_ji, base_grid)
            warped = _warp_with_flow(nb, f_ij, base_grid)
            wy_diff = warped[:, 0:1] - y0
            wc_diff = warped[:, 1:3] - c0
            dt = abs(j - i)
            t_w = float(np.exp(-0.5 * (dt * dt) / (sigma_t * sigma_t)))
            if luma_strength > 1e-5:
                wy = (t_w * luma_strength) * occ * torch.exp(-(wy_diff * wy_diff) * inv_2ty2)
                acc_y += wy * warped[:, 0:1]
                sum_wy += wy
            if chroma_strength > 1e-5:
                wc = (t_w * chroma_strength) * occ * torch.exp(-(wc_diff * wc_diff).sum(dim=1, keepdim=True) * inv_2tc2)
                acc_c += wc * warped[:, 1:3]
                sum_wc += wc

        rgb_out = _ycbcr_to_rgb(torch.cat([acc_y / sum_wy, acc_c / sum_wc], dim=1))[0].permute(1, 2, 0)
        if mix < 0.9999:
            orig_f = torch.from_numpy(frames_u8[i]).float().div_(255.0)
            rgb_out = torch.lerp(orig_f, rgb_out, float(mix))
        out_u8[i] = np.clip(np.rint(rgb_out.numpy() * 255.0), 0, 255).astype(np.uint8)

        evict = i - rad - 1
        if evict >= 0:
            ycbcr_cache.pop(evict, None)
            for k in [k for k in flow_cache if k[0] <= evict or k[1] <= evict]:
                del flow_cache[k]
    return out_u8


def main() -> int:
    ap = argparse.ArgumentParser(description="Standalone H3TemporalStabilizer (flow_bilateral).")
    ap.add_argument("--in", dest="inp", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--luma-strength", type=float, default=0.35)
    ap.add_argument("--chroma-strength", type=float, default=0.50)
    ap.add_argument("--spatial-strength", type=float, default=0.0)
    ap.add_argument("--temporal-radius", type=int, default=2)
    ap.add_argument("--motion-threshold", type=float, default=0.08)
    ap.add_argument("--flow-scale", type=float, default=0.5)
    ap.add_argument("--mix", type=float, default=1.0)
    args = ap.parse_args()

    t0 = time.perf_counter()
    frames, w, h = read_rgb_frames(args.inp)
    stab = stabilize_flow_bilateral(
        frames,
        luma_strength=args.luma_strength,
        chroma_strength=args.chroma_strength,
        spatial_strength=args.spatial_strength,
        temporal_radius=args.temporal_radius,
        motion_threshold=args.motion_threshold,
        flow_scale=args.flow_scale,
        mix=args.mix,
    )
    write_lossless_rgb(stab, args.out)
    dt = time.perf_counter() - t0
    print(f"[stabilize] flow_bilateral: {len(frames)}f {w}x{h} in {dt:.2f}s -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
