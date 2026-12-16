"""Generate 10x10 reference alignment grids, 50/50 overlay, diff heatmap, and coarse proxy metrics."""
from __future__ import annotations

import argparse
import json
import os

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def _load_font(size: int = 13) -> ImageFont.ImageFont:
    for p in (r"C:\Windows\Fonts\consola.ttf", r"C:\Windows\Fonts\arial.ttf"):
        if os.path.isfile(p):
            try:
                return ImageFont.truetype(p, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def draw_grid_10x10(rgb_img: Image.Image) -> Image.Image:
    base = rgb_img.convert("RGBA")
    w, h = base.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font = _load_font(12)

    for step in range(1, 10):
        pct = step * 10
        x = int(round(w * pct / 100.0))
        y = int(round(h * pct / 100.0))
        color = (255, 220, 40, 155) if pct == 50 else (0, 230, 255, 115)
        width = 2 if pct == 50 else 1
        draw.line([(x, 0), (x, h)], fill=color, width=width)
        draw.line([(0, y), (w, y)], fill=color, width=width)
        # X axis labels along top
        draw.rectangle([x + 2, 2, x + 28, 17], fill=(0, 0, 0, 150))
        draw.text((x + 4, 3), f"{pct}%", fill=(255, 255, 255, 235), font=font)
        # Y axis labels along left
        draw.rectangle([2, y + 2, 28, y + 17], fill=(0, 0, 0, 150))
        draw.text((4, y + 3), f"{pct}%", fill=(255, 255, 255, 235), font=font)

    return Image.alpha_composite(base, overlay).convert("RGB")


def compute_proxy_metrics(ref_rgb: np.ndarray, ren_rgb: np.ndarray) -> dict:
    ref_f = ref_rgb.astype(np.float32)
    ren_f = ren_rgb.astype(np.float32)
    diff = ref_f - ren_f
    mae_rgb = float(np.mean(np.abs(diff)))
    rmse_rgb = float(np.sqrt(np.mean(diff * diff)))

    ref_gray = cv2.cvtColor(ref_rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    ren_gray = cv2.cvtColor(ren_rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)

    def _edge_mag(g: np.ndarray) -> np.ndarray:
        gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)
        mag = np.sqrt(gx * gx + gy * gy)
        return cv2.GaussianBlur(mag, (0, 0), sigmaX=3.0, sigmaY=3.0)

    e_ref = _edge_mag(ref_gray)
    e_ren = _edge_mag(ren_gray)
    er = e_ref.ravel() - float(e_ref.mean())
    en = e_ren.ravel() - float(e_ren.mean())
    denom = float(np.linalg.norm(er) * np.linalg.norm(en))
    edge_corr = float(np.dot(er, en) / denom) if denom > 1e-8 else 0.0

    thr_ref = np.percentile(e_ref, 85.0)
    thr_ren = np.percentile(e_ren, 85.0)
    kernel = np.ones((3, 3), dtype=np.uint8)
    m_ref = cv2.dilate((e_ref >= thr_ref).astype(np.uint8), kernel, iterations=1) > 0
    m_ren = cv2.dilate((e_ren >= thr_ren).astype(np.uint8), kernel, iterations=1) > 0
    inter = int(np.logical_and(m_ref, m_ren).sum())
    union = int(np.logical_or(m_ref, m_ren).sum())
    edge_iou_top15 = float(inter / union) if union > 0 else 0.0

    hsv_ref = cv2.cvtColor(ref_rgb, cv2.COLOR_RGB2HSV).astype(np.float32)
    hsv_ren = cv2.cvtColor(ren_rgb, cv2.COLOR_RGB2HSV).astype(np.float32)

    return {
        "mae_rgb": round(mae_rgb, 3),
        "rmse_rgb": round(rmse_rgb, 3),
        "edge_corr": round(edge_corr, 4),
        "edge_iou_top15": round(edge_iou_top15, 4),
        "luma_mean_ref": round(float(ref_gray.mean()), 2),
        "luma_mean_ren": round(float(ren_gray.mean()), 2),
        "luma_std_ref": round(float(ref_gray.std()), 2),
        "luma_std_ren": round(float(ren_gray.std()), 2),
        "hsv_sat_delta": round(float(hsv_ren[:, :, 1].mean() - hsv_ref[:, :, 1].mean()), 2),
        "note": "Coarse alignment proxies only; never a substitute for visual inspection.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="10x10 grid + overlay + coarse metrics.")
    parser.add_argument("--ref", required=True, help="Reference PNG/JPG path")
    parser.add_argument("--render", required=True, help="Rendered image path")
    parser.add_argument("--out-dir", required=True, help="Output directory")
    parser.add_argument("--prefix", required=True, help="Output filename prefix")
    args = parser.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    ref_im = Image.open(args.ref).convert("RGB")
    ren_im = Image.open(args.render).convert("RGB")
    if ren_im.size != ref_im.size:
        ren_im = ren_im.resize(ref_im.size, Image.Resampling.LANCZOS)

    ref_grid_path = os.path.join(args.out_dir, "ref_grid.png")
    if not os.path.isfile(ref_grid_path):
        draw_grid_10x10(ref_im).save(ref_grid_path, format="PNG")

    draw_grid_10x10(ren_im).save(os.path.join(args.out_dir, f"{args.prefix}_grid.png"), format="PNG")
    Image.blend(ref_im, ren_im, alpha=0.5).save(
        os.path.join(args.out_dir, f"{args.prefix}_overlay.png"), format="PNG"
    )

    ref_arr = np.asarray(ref_im, dtype=np.uint8)
    ren_arr = np.asarray(ren_im, dtype=np.uint8)
    diff_2x = np.clip(np.abs(ref_arr.astype(np.int16) - ren_arr.astype(np.int16)) * 2, 0, 255).astype(np.uint8)
    Image.fromarray(diff_2x, mode="RGB").save(os.path.join(args.out_dir, f"{args.prefix}_diff.png"), format="PNG")

    metrics = compute_proxy_metrics(ref_arr, ren_arr)
    metrics_path = os.path.join(args.out_dir, f"{args.prefix}_metrics.json")
    with open(metrics_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(metrics, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    print(f"COMPARE_OK prefix={args.prefix} metrics={json.dumps(metrics, ensure_ascii=False)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
