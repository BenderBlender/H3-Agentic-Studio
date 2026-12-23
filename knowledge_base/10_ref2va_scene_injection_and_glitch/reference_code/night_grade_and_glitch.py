"""Reusable night-camera color/grain grade + found-footage V/H/S signal glitch pass.

Replaces overly clean/saturated RAW MiniMax-H3 Ref2VA outputs and neon-red/green
model glitches with matching handheld low-light film color, ISO-6400 sensor grain,
halation, and a three-phase dying-camera signal collapse while preserving screams.
"""
import argparse
import subprocess
import wave
from pathlib import Path

import cv2
import numpy as np


def read_frames(path: Path) -> tuple[list[np.ndarray], float]:
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    frames: list[np.ndarray] = []
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        frames.append(fr)
    cap.release()
    return frames, fps


def night_cam_grade(
    fr: np.ndarray,
    rng: np.random.Generator,
    sat_keep: float,
    cool_b: float,
    cool_r: float,
    grain_sigma: float,
) -> np.ndarray:
    f = fr.astype(np.float32) / 255.0
    luma = 0.114 * f[:, :, 0] + 0.587 * f[:, :, 1] + 0.299 * f[:, :, 2]
    warm_flash = np.clip((f[:, :, 2] - f[:, :, 0]) * 2.2, 0.0, 1.0) * np.clip((luma - 0.35) * 3.0, 0.0, 1.0)
    bright_mask = np.clip((luma - 0.62) * 3.2, 0.0, 1.0)

    hsv = cv2.cvtColor(np.clip(f * 255.0, 0, 255).astype(np.uint8), cv2.COLOR_BGR2HSV).astype(np.float32)
    hsv[:, :, 1] = np.clip(hsv[:, :, 1] * (sat_keep + 0.36 * warm_flash), 0, 255)
    f = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR).astype(np.float32) / 255.0

    cool_w = 1.0 - np.maximum(warm_flash, bright_mask * 0.6)
    f[:, :, 0] += cool_b * cool_w
    f[:, :, 1] += 0.006 * cool_w
    f[:, :, 2] -= cool_r * cool_w

    fog_color = np.array([0.088, 0.082, 0.075], dtype=np.float32)
    f = f * 0.84 + fog_color * (1.0 - np.clip(luma, 0.0, 1.0)[:, :, None] * 0.65)
    f = np.power(np.clip(f, 0.0, 1.0), 1.09)

    soft = cv2.GaussianBlur(f, (0, 0), 0.75)
    f = f * 0.52 + soft * 0.48
    bloom = cv2.GaussianBlur(np.clip(f - 0.58, 0.0, 1.0), (0, 0), 11.0)
    f = np.clip(f + bloom * 0.55, 0.0, 1.0)

    h, w = f.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx - w * 0.5) / (w * 0.5)
    ny = (yy - h * 0.5) / (h * 0.5)
    f *= (1.0 - 0.22 * np.clip(nx * nx + ny * ny - 0.15, 0.0, 1.4))[:, :, None]

    shadow_gain = 1.0 - 0.55 * np.clip(luma, 0.0, 1.0)
    luma_noise = rng.normal(0.0, grain_sigma, (h, w)).astype(np.float32) * shadow_gain
    chroma_noise = cv2.resize(
        rng.normal(0.0, grain_sigma * 0.39, (h // 2, w // 2, 3)).astype(np.float32),
        (w, h),
        interpolation=cv2.INTER_NEAREST,
    )
    f = np.clip(f + luma_noise[:, :, None] + chroma_noise * shadow_gain[:, :, None], 0.0, 1.0)
    return (f * 255.0).astype(np.uint8)


def apply_found_footage_glitch(
    base_fr: np.ndarray,
    alt_fr: np.ndarray,
    phase: float,
    idx: int,
    glitch_start: int,
    total_frames: int,
    rng: np.random.Generator,
) -> np.ndarray:
    h, w = base_fr.shape[:2]
    out = base_fr.copy()

    if phase > 0.12 and rng.random() < 0.45 + 0.3 * phase:
        alpha = float(rng.uniform(0.25, 0.72))
        out = cv2.addWeighted(out, 1.0 - alpha, alt_fr, alpha, 0)

    if phase > 0.18:
        roll_px = int(rng.integers(-int(h * 0.35 * phase), int(h * 0.35 * phase) + 1))
        out = np.roll(out, roll_px, axis=0)

    for _ in range(int(5 + 22 * phase)):
        y0 = int(rng.integers(0, h - 4))
        y1 = min(h, y0 + int(rng.integers(3, max(8, int(48 * (0.35 + phase))))))
        shift = int(rng.integers(-int(180 * (0.25 + phase)), int(180 * (0.25 + phase)) + 1))
        out[y0:y1] = np.roll(out[y0:y1], shift, axis=1)

    if phase > 0.22:
        for _ in range(int(8 + 38 * phase)):
            bw, bh = int(rng.integers(16, 96)), int(rng.integers(8, 36))
            x0, y0 = int(rng.integers(0, max(1, w - bw))), int(rng.integers(0, max(1, h - bh)))
            if rng.random() < 0.55:
                sx, sy = int(rng.integers(0, max(1, w - bw))), int(rng.integers(0, max(1, h - bh)))
                out[y0:y0 + bh, x0:x0 + bw] = alt_fr[sy:sy + bh, sx:sx + bw]
            else:
                stripe = out[y0:y0 + bh, x0:min(w, x0 + 6)].mean(axis=1, keepdims=True)
                out[y0:y0 + bh, x0:x0 + bw] = np.repeat(np.clip(stripe * rng.uniform(0.25, 1.35), 0, 255).astype(np.uint8), bw, axis=1)

    split = int(4 + 26 * phase)
    b, g, r = cv2.split(out)
    r, b = np.roll(r, split, axis=1), np.roll(b, -split, axis=1)
    if phase > 0.45 and rng.random() < 0.4:
        g = np.roll(g, int(rng.integers(-6, 7)), axis=1)
    out = cv2.merge([b, g, r])

    gray_bgr = cv2.cvtColor(cv2.cvtColor(out, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
    out = cv2.addWeighted(out, 1.0 - float(np.clip((phase - 0.15) * 0.95, 0.0, 0.85)), gray_bgr, float(np.clip((phase - 0.15) * 0.95, 0.0, 0.85)), 0)

    scan = np.ones((h, 1, 1), dtype=np.float32)
    scan[::2] = 0.72 if phase < 0.5 else 0.58
    f = out.astype(np.float32) * scan

    if phase > 0.28:
        vis = float(np.clip(1.0 - ((phase - 0.25) / 0.62) ** 1.15, 0.04, 1.0))
        if phase < 0.65 and rng.random() < 0.25:
            vis = min(0.55, vis + 0.28)
        elif phase >= 0.72:
            vis = float(rng.uniform(0.02, 0.11))
        f *= vis

    for _ in range(int(2 + 8 * phase)):
        y0 = int(rng.integers(0, h - 2))
        y1 = min(h, y0 + int(rng.integers(2, int(6 + 22 * phase))))
        if rng.random() < 0.75:
            noise = np.clip(rng.normal(78 * (1.0 - 0.55 * phase), 52, (y1 - y0, w)), 0, 235).astype(np.float32)
            f[y0:y1] = np.repeat(noise[:, :, None], 3, axis=2) * np.array([1.03, 1.0, 0.96], dtype=np.float32)
        else:
            f[y0:y1] *= 0.05

    snow_amp = 10.0 + 36.0 * (phase if phase < 0.65 else max(0.35, 1.25 - phase))
    f = np.clip(f + rng.normal(0.0, snow_amp, (h, w)).astype(np.float32)[:, :, None], 0.0, 255.0)

    if idx in (glitch_start, glitch_start + 6):
        f = np.clip(f * 1.65 + 45.0, 0.0, 255.0)

    if idx >= total_frames - 7:
        fade = max(0.05, 1.0 - (idx - (total_frames - 8)) / 7.5)
        bar = np.zeros_like(f)
        for _ in range(3):
            y0 = int(rng.integers(0, h - 4))
            y1 = min(h, y0 + int(rng.integers(2, 10)))
            bar[y0:y1] = np.clip(rng.normal(95, 55, (y1 - y0, w)), 0, 200).astype(np.float32)[:, :, None]
        f = np.clip(f * fade + bar * 0.65, 0.0, 255.0)

    return f.astype(np.uint8)


def build_glitch_audio(raw_mp4: Path, out_wav: Path, glitch_start_sec: float, rng: np.random.Generator) -> None:
    tmp_orig = out_wav.with_name(out_wav.stem + "_orig.wav")
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(raw_mp4), "-vn", "-ar", "48000", "-ac", "2", str(tmp_orig)],
        check=True,
    )
    with wave.open(str(tmp_orig), "rb") as wf:
        sr, nch = wf.getframerate(), wf.getnchannels()
        data = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32).reshape(-1, nch) / 32768.0
    n = data.shape[0]
    t = np.arange(n, dtype=np.float32) / sr

    env_hit = np.exp(-np.maximum(0.0, t - glitch_start_sec) * 14.0) * (t >= glitch_start_sec)
    env_tail = np.clip((t - glitch_start_sec) / 0.15, 0.0, 1.0) * 0.22
    noise = rng.normal(0.0, 0.18, (n, nch)).astype(np.float32)
    spikes = (rng.random(n) < 0.0025).astype(np.float32) * ((t >= glitch_start_sec) & (t <= glitch_start_sec + 0.7))
    spike_sig = np.convolve(spikes, np.exp(-np.arange(180) / 28.0).astype(np.float32), mode="same")[:, None]
    buzz = (np.sin(2.0 * np.pi * 60.0 * t) * 0.03 + np.sin(2.0 * np.pi * 180.0 * t) * 0.015)[:, None]

    mixed = data.copy()
    i0, i1 = int(glitch_start_sec * sr), min(n, int((glitch_start_sec + 0.20) * sr))
    if i1 > i0 + 12:
        seg = mixed[i0:i1]
        for k in range(0, len(seg), 12):
            seg[k:k + 6] = seg[k:k + 1]
        mixed[i0:i1] = seg * 0.85

    mixed = mixed + noise * (env_hit[:, None] * 0.85 + env_tail[:, None] * 0.16) + spike_sig * 0.22 + buzz * (env_tail[:, None] * 0.4)
    peak = float(np.max(np.abs(mixed)))
    if peak > 0.89:
        mixed *= 0.89 / peak

    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(nch)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(np.clip(mixed * 32767.0, -32768, 32767).astype(np.int16).tobytes())
    tmp_orig.unlink(missing_ok=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", type=Path, required=True)
    ap.add_argument("--src", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--compare", type=Path, default=None)
    ap.add_argument("--glitch-start-frame", type=int, default=97)
    ap.add_argument("--pool-frames", type=str, default="84,86,88,90,92,94,96,98,100,102")
    ap.add_argument("--sat-keep", type=float, default=0.44)
    ap.add_argument("--cool-b", type=float, default=0.024)
    ap.add_argument("--cool-r", type=float, default=0.022)
    ap.add_argument("--grain-sigma", type=float, default=0.028)
    ap.add_argument("--seed", type=int, default=20262201)
    args = ap.parse_args()

    rng = np.random.default_rng(args.seed)
    raw_frames, fps = read_frames(args.raw)
    src_frames, _ = read_frames(args.src)
    h, w = raw_frames[0].shape[:2]
    pool = [i for i in (int(x) for x in args.pool_frames.split(",") if x.strip()) if 0 <= i < len(raw_frames)] or list(range(max(0, args.glitch_start_frame - 12), args.glitch_start_frame))

    graded = [night_cam_grade(fr, rng, args.sat_keep, args.cool_b, args.cool_r, args.grain_sigma) for fr in raw_frames]
    final_frames = []
    for i in range(len(raw_frames)):
        if i < args.glitch_start_frame:
            final_frames.append(graded[i])
        else:
            phase = (i - args.glitch_start_frame) / max(1, (len(raw_frames) - 1 - args.glitch_start_frame))
            base_idx = i if i <= min(args.glitch_start_frame + 5, max(pool)) else int(pool[int(rng.integers(0, len(pool)))])
            alt_idx = int(pool[int(rng.integers(0, len(pool)))])
            final_frames.append(apply_found_footage_glitch(graded[base_idx], graded[alt_idx], phase, i, args.glitch_start_frame, len(raw_frames), rng))

    args.out.parent.mkdir(parents=True, exist_ok=True)
    tmp_vid = args.out.with_name("_tmp_" + args.out.stem + ".mp4")
    tmp_aud = args.out.with_name("_tmp_" + args.out.stem + ".wav")

    vw = cv2.VideoWriter(str(tmp_vid), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    for fr in final_frames:
        vw.write(fr)
    vw.release()
    build_glitch_audio(args.raw, tmp_aud, args.glitch_start_frame / fps, rng)

    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(tmp_vid), "-i", str(tmp_aud),
         "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-crf", "16", "-preset", "slow",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(args.out)],
        check=True,
    )

    if args.compare:
        pw, ph = 640, 360
        tmp_c = args.compare.with_name("_tmp_" + args.compare.stem + ".mp4")
        cw = cv2.VideoWriter(str(tmp_c), cv2.VideoWriter_fourcc(*"mp4v"), fps, (pw * 3, ph))
        for i in range(len(final_frames)):
            panels = []
            for img, label in ((src_frames[min(i, len(src_frames) - 1)], "SOURCE"), (raw_frames[i], "RAW Ref2VA base_25"), (final_frames[i], "FINAL Grade + Glitch")):
                p = cv2.resize(img, (pw, ph), interpolation=cv2.INTER_AREA)
                cv2.rectangle(p, (8, 8), (270, 38), (0, 0, 0), -1)
                cv2.putText(p, label, (14, 29), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (235, 240, 120), 2, cv2.LINE_AA)
                panels.append(p)
            cw.write(np.hstack(panels))
        cw.release()
        subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(tmp_c), "-i", str(tmp_aud),
             "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-crf", "19", "-preset", "medium",
             "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(args.compare)],
            check=True,
        )
        tmp_c.unlink(missing_ok=True)

    tmp_vid.unlink(missing_ok=True)
    tmp_aud.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
