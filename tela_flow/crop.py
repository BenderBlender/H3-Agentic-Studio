"""Non-destructive server-side image cropping with PIL (EXIF-aware) + ffmpeg.exe fallback."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
from typing import Any

from .pack_helpers import BIN_DIR, probe_image_dimensions


MAX_CROP_PIXELS = 64_000_000


def crop_image_file(
    src_path: Path,
    dst_path: Path,
    *,
    x: int,
    y: int,
    width: int,
    height: int,
    snap: int = 0,
) -> dict[str, int]:
    """Crop `src_path` cleanly into `dst_path` (PNG) with strict integer & bounds verification."""
    src = Path(src_path)
    dst = Path(dst_path)
    if not src.is_file():
        raise FileNotFoundError(f"Source image not found: {src}")

    ix = int(x)
    iy = int(y)
    iw = int(width)
    ih = int(height)
    isnap = int(snap or 0)
    if isnap > 1:
        iw = max(isnap, (iw // isnap) * isnap)
        ih = max(isnap, (ih // isnap) * isnap)
    if ix < 0 or iy < 0 or iw <= 0 or ih <= 0:
        raise ValueError(f"Invalid crop rectangle: x={ix}, y={iy}, w={iw}, h={ih}")
    if iw * ih > MAX_CROP_PIXELS:
        raise ValueError(f"Crop area exceeds {MAX_CROP_PIXELS} pixel safety limit")

    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image, ImageOps, UnidentifiedImageError  # lazy import so Py 3.12 embeds stay happy unless cropping images directly

        prev_max = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = MAX_CROP_PIXELS * 2
        try:
            with Image.open(src) as im:
                raw_w, raw_h = im.size
                if raw_w <= 0 or raw_h <= 0 or raw_w * raw_h > MAX_CROP_PIXELS:
                    raise ValueError(f"Source image exceeds {MAX_CROP_PIXELS} pixel safety limit ({raw_w}x{raw_h})")
                im = ImageOps.exif_transpose(im)
                src_w, src_h = im.size
                if src_w * src_h > MAX_CROP_PIXELS:
                    raise ValueError(f"Source image exceeds {MAX_CROP_PIXELS} pixel safety limit")
                if ix + iw > src_w or iy + ih > src_h:
                    raise ValueError(f"Crop rectangle ({ix},{iy},{iw},{ih}) exceeds source dimensions ({src_w}x{src_h})")
                cropped = im.crop((ix, iy, ix + iw, iy + ih))
                out_mode = "RGBA" if cropped.mode in ("RGBA", "LA", "PA") else "RGB"
                cropped.convert(out_mode).save(dst, format="PNG")
                return {"src_width": src_w, "src_height": src_h, "width": iw, "height": ih}
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as exc:
            raise ValueError(f"Некорректное или повреждённое изображение: {exc}") from exc
        finally:
            Image.MAX_IMAGE_PIXELS = prev_max
    except ImportError:
        dims = probe_image_dimensions(src)
        if not dims:
            raise ValueError("Pillow is unavailable and source dimensions could not be probed")
        src_w, src_h = dims
        if src_w <= 0 or src_h <= 0 or src_w * src_h > MAX_CROP_PIXELS:
            raise ValueError(f"Source image exceeds {MAX_CROP_PIXELS} pixel safety limit ({src_w}x{src_h})")
        if ix + iw > src_w or iy + ih > src_h:
            raise ValueError(f"Crop rectangle ({ix},{iy},{iw},{ih}) exceeds source dimensions ({src_w}x{src_h})")
        ffmpeg = BIN_DIR / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
        if not ffmpeg.is_file():
            raise RuntimeError("Neither Pillow nor bin/ffmpeg.exe is available for image crop")
        cmd = [
            str(ffmpeg),
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-i",
            str(src),
            "-vf",
            f"crop={iw}:{ih}:{ix}:{iy}",
            "-frames:v",
            "1",
            str(dst),
        ]
        try:
            subprocess.run(cmd, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0)
        except subprocess.CalledProcessError as exc:
            raise ValueError(f"Не удалось кадрировать изображение: {exc}") from exc
        return {"src_width": src_w, "src_height": src_h, "width": iw, "height": ih}
