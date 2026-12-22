"""Build Alissonerdx 'normal map inside mask' guide video using Depth-Anything-V2-Large -> surface normals + exact BFSNodes hybrid_tint.

Replicates bfs_video_segment_picker.py::hybrid_tint (color=(235,40,40), alpha=0.75) strictly inside shooter_masks_v4_soft.npz.
Strictly keeps untouched frames (f157..185, f209..234, f298), grey-suited zombie, and black SMG raw RGB.
Run ONLY when GPU is free, using ComfyUI's python_embeded (torch CUDA).
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

for _k in ("TEMP", "TMP", "TMPDIR"):
    os.environ[_k] = r"V:\Tela_Cache\tmp"

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import torch  # noqa: E402

AUX_SRC = r"M:\ComfyUI-Easy-Install_9_work_1\ComfyUI-Easy-Install\ComfyUI\custom_nodes\comfyui_controlnet_aux\src"
sys.path.insert(0, AUX_SRC)
from custom_controlnet_aux.depth_anything_v2.dpt import DepthAnythingV2  # noqa: E402

SESSION = Path(r"V:\Tela_Output\Sessions\2026-12-22\brain_dead_shootout_replace")
FULL_DIR = SESSION / "full15s_systems"
FULL_DIR.mkdir(parents=True, exist_ok=True)
SRC_MP4 = SESSION / "dead_heat_15s_src_24fps_noaudio.mp4"
MASK_NPZ = SESSION / "masks" / "shooter_masks_v2.npz"
OUT_MP4 = FULL_DIR / "guide_normal_map_full362.mp4"
OUT_PREVIEW = FULL_DIR / "guide_normal_map_preview.jpg"
CKPT = Path(r"M:\Models\annotator\depth-anything\Depth-Anything-V2-Large\depth_anything_v2_vitl.pth")
FF = Path(r"M:\Neyrosety\Tela_MiniMax-H3\bin\ffmpeg.exe")

UNTOUCHED = set(range(157, 186)) | set(range(209, 235)) | {298}
RED_RGB = np.array([235.0, 40.0, 40.0], dtype=np.float32) / 255.0
HYBRID_TINT = 0.75


def depth_to_normal_rgb(depth: np.ndarray, mask_bool: np.ndarray, strength: float = 8.0) -> np.ndarray:
    """Convert subject-normalized depth [0..1] (near=1) to crisp 3D normal map [0..1] via Sobel gradients."""
    vals = depth[mask_bool]
    d0 = float(np.percentile(vals, 2)) if vals.size else float(depth.min())
    d1 = float(np.percentile(vals, 98)) if vals.size else float(depth.max())
    d = np.clip((depth.astype(np.float32) - d0) / (d1 - d0 + 1e-6), 0.0, 1.0)
    d = cv2.GaussianBlur(d, (5, 5), 1.0)
    gx = cv2.Sobel(d, cv2.CV_32F, 1, 0, ksize=3) * strength
    gy = cv2.Sobel(d, cv2.CV_32F, 0, 1, ksize=3) * strength
    nx = -gx
    ny = gy
    nz = np.ones_like(d)
    norm = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-6
    n = np.stack([nx / norm, ny / norm, nz / norm], axis=-1)
    return np.clip(n * 0.5 + 0.5, 0.0, 1.0)


def hybrid_tint(normal_rgb: np.ndarray, mask_bool: np.ndarray, alpha: float = HYBRID_TINT) -> np.ndarray:
    """Exact BFSNodes hybrid_tint formula with robust 2..98% contrast stretch over the masked subject."""
    gray = normal_rgb[..., 0] * 0.299 + normal_rgb[..., 1] * 0.587 + normal_rgb[..., 2] * 0.114
    vals = gray[mask_bool]
    gmin = float(np.percentile(vals, 2)) if vals.size else float(gray.min())
    gmax = float(np.percentile(vals, 98)) if vals.size else float(gray.max())
    gray_n = np.clip((gray - gmin) / (gmax - gmin + 1e-6), 0.0, 1.0)
    detail = (0.18 + 0.82 * gray_n)[..., None]
    return np.clip(detail * RED_RGB * alpha + detail * (1.0 - alpha), 0.0, 1.0)


def encode_mp4(frames_rgb_u8: list[np.ndarray], out_mp4: Path, fps: float = 24.0) -> None:
    h, w = frames_rgb_u8[0].shape[:2]
    cmd = [
        str(FF), "-y", "-nostdin", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", f"{fps:g}",
        "-i", "-", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    for f in frames_rgb_u8:
        proc.stdin.write(f.tobytes())
    proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg failed rc={rc}")


def main() -> int:
    t0 = time.perf_counter()
    masks = np.load(MASK_NPZ)["masks"]
    cap = cv2.VideoCapture(str(SRC_MP4))
    frames_bgr = []
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        frames_bgr.append(fr)
    cap.release()
    assert len(frames_bgr) == len(masks) == 362, f"Mismatch frames={len(frames_bgr)} masks={len(masks)}"
    print(f"[normal_guide] Loaded {len(frames_bgr)} frames + masks; loading Depth-Anything-V2-Large...", flush=True)

    model = DepthAnythingV2(encoder="vitl", features=256, out_channels=[256, 512, 1024, 1024])
    model.load_state_dict(torch.load(str(CKPT), map_location="cpu"))
    model = model.to("cuda:0").eval()

    out_frames: list[np.ndarray] = []
    with torch.inference_mode():
        for i, bgr in enumerate(frames_bgr):
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
            m = masks[i] > 127
            if i in UNTOUCHED or not m.any():
                out_frames.append(np.clip(np.round(rgb * 255.0), 0, 255).astype(np.uint8))
                continue
            depth = model.infer_image(bgr, input_size=518)
            normal_rgb = depth_to_normal_rgb(depth, m, strength=6.0)
            # Lightly mix fine RGB shading creases with depth normals? Keep pure 3D geometry (no original outfit colors)
            # using exact BFSNodes hybrid_tint formula.
            tinted = hybrid_tint(normal_rgb, m, alpha=HYBRID_TINT)
            m_soft = cv2.GaussianBlur(m.astype(np.float32), (3, 3), 0.7)[..., None]
            comp = rgb * (1.0 - m_soft) + tinted * m_soft
            out_frames.append(np.clip(np.round(comp * 255.0), 0, 255).astype(np.uint8))
            if (i + 1) % 60 == 0 or i == 0:
                print(f"  [normal_guide] {i + 1}/362 ({time.perf_counter() - t0:.1f}s)", flush=True)

    del model
    torch.cuda.empty_cache()
    encode_mp4(out_frames, OUT_MP4, fps=24.0)

    picks = [0, 25, 62, 83, 139, 156, 170, 195, 220, 249, 306, 352]
    tiles = []
    for p in picks:
        im = out_frames[p].copy()
        cv2.putText(im, f"f{p:03d}", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 0), 2, cv2.LINE_AA)
        tiles.append(cv2.resize(im, (320, 240), interpolation=cv2.INTER_AREA))
    rows = [np.concatenate(tiles[r * 4:(r + 1) * 4], axis=1) for r in range(3)]
    sheet = np.concatenate(rows, axis=0)
    cv2.imwrite(str(OUT_PREVIEW), cv2.cvtColor(sheet, cv2.COLOR_RGB2BGR), [int(cv2.IMWRITE_JPEG_QUALITY), 92])
    print(f"[normal_guide] DONE in {time.perf_counter() - t0:.1f}s -> {OUT_MP4} & {OUT_PREVIEW}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
