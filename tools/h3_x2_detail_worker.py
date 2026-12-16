# -*- coding: utf-8 -*-
"""CUDA worker for MiniMax-H3-X2-Detail-VAE (2-in-1: Mode 1 X2 Decode & Mode 2 B32 Ref Detail)."""

from __future__ import annotations

import argparse
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile


DEFAULT_COMFYUI_DIR = Path(r"M:\ComfyUI-Easy-Install_9_work_1\ComfyUI-Easy-Install\ComfyUI")
DEFAULT_FFMPEG = Path(r"M:\Neyrosety\Tela_MiniMax-H3\bin\ffmpeg.exe")
TAP = "down.1.block.1"
DEFAULT_TILE = 256
DEFAULT_OVERLAP = 64


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="MiniMax-H3 X2 Detail VAE CUDA worker")
    ap.add_argument("--mode", required=True, choices=("decode", "detail-ref"))
    ap.add_argument("--vae", required=True, help="Path to MiniMax-H3-X2-Detail VAE safetensors")
    ap.add_argument("--out", required=True, help="Output file path (.mp4 or .png/.jpg/.webp)")
    ap.add_argument("--comfyui-dir", default=os.environ.get("TELA_COMFYUI_DIR", str(DEFAULT_COMFYUI_DIR)))
    ap.add_argument("--ffmpeg", default=os.environ.get("TELA_FFMPEG", str(DEFAULT_FFMPEG)))
    # decode mode args
    ap.add_argument("--latent", default="", help="Input latent safetensors containing 'video' tensor")
    ap.add_argument("--audio", default="", help="Optional WAV audio file path")
    ap.add_argument("--fps", type=float, default=24.0)
    ap.add_argument("--crf", type=int, default=16)
    ap.add_argument("--pix-fmt", default="yuv420p", choices=("yuv420p", "yuv444p"))
    ap.add_argument("--fp16-accum", type=int, default=1)
    # detail-ref mode args
    ap.add_argument("--in", dest="in_image", default="", help="Input RGB image for B32 reference detail enhancement")
    ap.add_argument("--strength", type=float, default=1.0, help="B32 detail strength (0.0..1.5)")
    return ap.parse_args()


def _import_comfy(comfyui_dir: str):
    cdir = Path(comfyui_dir)
    if not cdir.is_dir():
        raise RuntimeError(f"ComfyUI directory not found: {cdir}")
    # Prevent comfy.cli_args from attempting to parse worker flags.
    sys.argv = [sys.argv[0]]
    if str(cdir) not in sys.path:
        sys.path.insert(0, str(cdir))

    import torch
    import torch.nn as nn
    import torch.nn.functional as F
    import comfy.model_management as model_management
    import comfy.sd
    import comfy.utils

    return torch, nn, F, model_management, comfy


def _split_checkpoint(sd: dict):
    e34 = {}
    detail = {}
    meta = {}
    for k, v in sd.items():
        if k.startswith("detail_b32.meta."):
            meta[k[len("detail_b32.meta."):]] = v
        elif k.startswith("detail_b32."):
            detail[k[len("detail_b32."):]] = v
        else:
            e34[k] = v
    return e34, detail, meta


def _build_detail_branch(nn, F, torch, bottleneck: int, width: int, max_delta: float):
    class ResBlock(nn.Module):
        def __init__(self, c: int):
            super().__init__()
            self.n1 = nn.GroupNorm(8, c)
            self.c1 = nn.Conv2d(c, c, 3, padding=1)
            self.n2 = nn.GroupNorm(8, c)
            self.c2 = nn.Conv2d(c, c, 3, padding=1)

        def forward(self, x):
            return x + self.c2(F.silu(self.n2(self.c1(F.silu(self.n1(x))))))

    class Down1DetailBranch(nn.Module):
        def __init__(self):
            super().__init__()
            self.max_delta = float(max_delta)
            self.compress = nn.Conv2d(256, bottleneck, 1)
            self.inp = nn.Conv2d(bottleneck, width, 3, padding=1)
            self.b0 = ResBlock(width)
            self.b1 = ResBlock(width)
            self.b2 = ResBlock(width)
            self.b3 = ResBlock(width)
            self.out = nn.Conv2d(width, 3, 3, padding=1)

        def forward(self, down1):
            x = F.silu(self.compress(down1))
            x = F.silu(self.inp(x))
            x = self.b0(x)
            x = self.b1(x)
            x = F.interpolate(x, scale_factor=2, mode="bilinear", align_corners=False)
            x = self.b2(x)
            x = F.interpolate(x, scale_factor=2, mode="bilinear", align_corners=False)
            x = self.b3(x)
            return torch.tanh(self.out(F.silu(x))) * self.max_delta

    return Down1DetailBranch()


def _load_x2_runtime(vae_path: Path, comfyui_dir: str, *, load_detail: bool = False):
    torch, nn, F, model_management, comfy = _import_comfy(comfyui_dir)
    if not vae_path.is_file():
        raise FileNotFoundError(f"X2 VAE file not found: {vae_path}")

    sd, metadata = comfy.utils.load_torch_file(str(vae_path), safe_load=True, return_metadata=True)
    e34_sd, detail_sd, meta_t = _split_checkpoint(sd)

    if "decoder.proj_out.weight" not in e34_sd:
        raise RuntimeError(f"{vae_path.name}: missing decoder.proj_out.weight")
    w = e34_sd["decoder.proj_out.weight"]
    b = e34_sd.get("decoder.proj_out.bias")
    if tuple(w.shape) != (12288, 2048):
        raise RuntimeError(f"{vae_path.name}: expected X2 proj_out (12288, 2048), got {tuple(w.shape)}")

    bootstrap = dict(e34_sd)
    bootstrap["decoder.proj_out.weight"] = w[:3072].contiguous()
    if b is not None:
        bootstrap["decoder.proj_out.bias"] = b[:3072].contiguous()

    vae = comfy.sd.VAE(sd=bootstrap, metadata=metadata)
    vae.throw_exception_if_invalid()
    inner = vae.first_stage_model
    old = inner.decoder.proj_out
    inner.decoder.proj_out = nn.Linear(
        2048,
        12288,
        bias=True,
        device=old.weight.device,
        dtype=old.weight.dtype,
    )
    inner.decoder.out_channels = 12

    incompatible = inner.load_state_dict(e34_sd, strict=False, assign=vae.patcher.is_dynamic())
    missing = list(incompatible.missing_keys)
    unexpected = list(incompatible.unexpected_keys)
    if missing or unexpected:
        raise RuntimeError(f"{vae_path.name}: E34 state mismatch: missing={missing} unexpected={unexpected}")
    if not vae.patcher.is_dynamic():
        inner.decoder.proj_out.to(vae.vae_dtype)

    detail = None
    if load_detail:
        if not detail_sd:
            raise RuntimeError(f"{vae_path.name}: detail_b32.* tensors missing; cannot run detail-ref Mode 2")
        bottleneck = int(meta_t.get("bottleneck", torch.tensor([32])).flatten()[0].item())
        width = int(meta_t.get("width", torch.tensor([64])).flatten()[0].item())
        max_delta = float(meta_t.get("max_delta", torch.tensor([0.12])).flatten()[0].item())
        detail = _build_detail_branch(nn, F, torch, bottleneck, width, max_delta)
        detail.load_state_dict(detail_sd, strict=True)
        detail.eval()
        for p in detail.parameters():
            p.requires_grad_(False)

    return torch, nn, F, model_management, vae, detail


def _expand_rgb_stat(stat, packed_channels: int):
    if packed_channels == 3 or any(int(s) == packed_channels for s in stat.shape):
        return stat
    if packed_channels % 3:
        raise ValueError(f"Cannot expand RGB stat to {packed_channels}")
    if stat.ndim >= 2 and int(stat.shape[1]) == 3:
        return stat.repeat_interleave(packed_channels // 3, dim=1)
    dims = [i for i, n in enumerate(stat.shape) if int(n) == 3]
    if not dims:
        raise ValueError(f"RGB stat has no size-3 dim: {tuple(stat.shape)}")
    return stat.repeat_interleave(packed_channels // 3, dim=dims[0])


def _unpack_x2_chunk(part):
    # part: [1, 12, count, H, W] float32 -> uint8 [count, H*2, W*2, 3]
    import torch

    batch, channels, count, height, width = part.shape
    if batch != 1 or channels != 12:
        raise ValueError(f"Unexpected X2 chunk shape: {tuple(part.shape)}")
    frames = part.reshape(1, 3, 2, 2, count, height, width).permute(0, 4, 5, 2, 6, 3, 1)
    return frames.reshape(count, height * 2, width * 2, 3).mul(255.0).clamp_(0.0, 255.0).to(torch.uint8).cpu().numpy()


def _run_decode_mode(args: argparse.Namespace) -> None:
    if not args.latent:
        raise ValueError("--latent is required for --mode decode")
    latent_path = Path(args.latent)
    if not latent_path.is_file():
        raise FileNotFoundError(f"Latent file not found: {latent_path}")

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    vae_path = Path(args.vae)

    print(f"[x2-vae] loading {vae_path.name} ...", flush=True)
    torch, _nn, F, mm, vae, _ = _load_x2_runtime(vae_path, args.comfyui_dir, load_detail=False)

    from safetensors import safe_open

    with safe_open(str(latent_path), framework="pt", device="cpu") as sf:
        keys = list(sf.keys())
        tkey = "video" if "video" in keys else keys[0]
        z = sf.get_tensor(tkey).detach().float().cpu()
    if z.ndim == 4:
        z = z.unsqueeze(0)
    if z.ndim != 5 or z.shape[0] != 1 or z.shape[1] != 24:
        raise RuntimeError(f"Expected H3 latent [1, 24, T, H, W], got {tuple(z.shape)}")

    t_lat, h_lat, w_lat = int(z.shape[2]), int(z.shape[3]), int(z.shape[4])
    out_h, out_w = h_lat * 32, w_lat * 32
    is_image = (t_lat == 1) or (out_path.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp"))
    inner = vae.first_stage_model

    backend = torch.backends.cuda.matmul
    supports_accum = hasattr(backend, "allow_fp16_accumulation")
    prev_accum = backend.allow_fp16_accumulation if supports_accum else None
    saved = (
        inner.decoder.out_channels,
        inner.pixel_mean,
        inner.pixel_std,
        inner.tiling,
        inner.tile_size,
        inner.tile_overlap_min,
    )

    class _ImageBuffer:
        def __init__(self):
            self.rgb_u8 = None

        def copy_(self, dec):
            self.rgb_u8 = _unpack_x2_chunk(dec.float())[0]

    class _FfmpegPipeSink:
        def __init__(self, proc_stdin, expected_shape):
            self.stdin = proc_stdin
            self.shape = tuple(expected_shape)
            self.written = 0
            self.pending = None

        def __getitem__(self, key):
            if len(key) != 5 or any(key[idx] != slice(None) for idx in (0, 1, 3, 4)):
                raise ValueError(f"Unexpected output_buffer slice: {key}")
            ts = key[2]
            if ts.step is not None or ts.start != self.written:
                raise ValueError(f"Non-sequential H3 chunk write: start={ts.start}, written={self.written}")
            self.pending = ts.stop - ts.start
            return self

        def copy_(self, part):
            if self.pending is not None and int(part.shape[2]) != self.pending:
                raise ValueError(f"Chunk frame mismatch: got {part.shape[2]}, expected {self.pending}")
            np_chunk = _unpack_x2_chunk(part.float())
            for fr in np_chunk:
                self.stdin.write(fr.tobytes())
            self.stdin.flush()
            self.written += int(part.shape[2])
            self.pending = None
            print(f"[x2-vae] decoded {self.written}/{self.shape[2]} frames ({out_w}x{out_h})", flush=True)
            return self

    try:
        with mm.cuda_device_context(vae.device):
            mm.load_models_gpu(
                [vae.patcher],
                memory_required=vae.memory_used_decode(z.shape, vae.vae_dtype),
                force_full_load=vae.disable_offload,
            )
            inner.decoder.out_channels = 12
            inner.tiling = True
            inner.tile_size = DEFAULT_TILE
            inner.tile_overlap_min = DEFAULT_OVERLAP
            # Dynamic VRAM loading restores source buffers; expand after loading.
            inner.pixel_mean = _expand_rgb_stat(inner.pixel_mean, 12)
            inner.pixel_std = _expand_rgb_stat(inner.pixel_std, 12)
            if supports_accum and bool(args.fp16_accum):
                backend.allow_fp16_accumulation = True

            if is_image:
                buf = _ImageBuffer()
                samples = z[:, :, :1].to(device=vae.device, dtype=vae.vae_dtype)
                with torch.no_grad():
                    inner.decode(samples, output_buffer=buf)
                if buf.rgb_u8 is None:
                    raise RuntimeError("X2 VAE produced empty image output")
                from PIL import Image

                tmp_fd, tmp_name = tempfile.mkstemp(prefix=".x2_img_", suffix=out_path.suffix or ".png", dir=str(out_path.parent))
                os.close(tmp_fd)
                tmp_p = Path(tmp_name)
                try:
                    Image.fromarray(buf.rgb_u8, mode="RGB").save(str(tmp_p))
                    os.replace(str(tmp_p), str(out_path))
                finally:
                    tmp_p.unlink(missing_ok=True)
                print(f"[x2-vae] saved image {out_w}x{out_h} -> {out_path}", flush=True)
            else:
                ffmpeg_exe = Path(args.ffmpeg)
                if not ffmpeg_exe.is_file():
                    raise FileNotFoundError(f"ffmpeg not found: {ffmpeg_exe}")
                out_shape = inner.decode_output_shape(z.shape)
                tmp_fd, tmp_name = tempfile.mkstemp(prefix=".x2_vid_", suffix=".part.mp4", dir=str(out_path.parent))
                os.close(tmp_fd)
                tmp_mp4 = Path(tmp_name)

                fps_val = float(args.fps) if math.isfinite(args.fps) and args.fps > 0 else 24.0
                crf_val = max(0, min(51, int(args.crf)))
                pix_fmt = args.pix_fmt if args.pix_fmt in ("yuv420p", "yuv444p") else "yuv420p"
                has_audio = bool(args.audio and Path(args.audio).is_file())

                ff_cmd = [
                    str(ffmpeg_exe),
                    "-hide_banner",
                    "-loglevel", "error",
                    "-y",
                    "-f", "rawvideo",
                    "-pix_fmt", "rgb24",
                    "-s", f"{out_w}x{out_h}",
                    "-r", f"{fps_val:g}",
                    "-i", "pipe:0",
                ]
                if has_audio:
                    ff_cmd += ["-i", str(args.audio), "-map", "0:v:0", "-map", "1:a:0"]
                else:
                    ff_cmd += ["-map", "0:v:0", "-an"]
                ff_cmd += [
                    "-c:v", "libx264",
                    "-crf", str(crf_val),
                    "-pix_fmt", pix_fmt,
                    "-colorspace", "bt709",
                    "-color_primaries", "bt709",
                    "-color_trc", "iec61966-2-1",
                    "-color_range", "tv",
                ]
                if has_audio:
                    exact_dur = int(out_shape[2]) / fps_val
                    ff_cmd += ["-c:a", "aac", "-b:a", "192k", "-t", f"{exact_dur:.6f}"]
                ff_cmd += ["-movflags", "+faststart", str(tmp_mp4)]

                err_dir = os.environ.get("TEMP") or os.environ.get("TMP") or str(out_path.parent)
                Path(err_dir).mkdir(parents=True, exist_ok=True)
                ff_err = tempfile.TemporaryFile(mode="w+b", dir=err_dir)
                proc = None
                try:
                    proc = subprocess.Popen(
                        ff_cmd,
                        stdin=subprocess.PIPE,
                        stdout=subprocess.DEVNULL,
                        stderr=ff_err,
                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                    )
                    assert proc.stdin is not None
                    sink = _FfmpegPipeSink(proc.stdin, out_shape)
                    samples = z.to(device=vae.device, dtype=vae.vae_dtype)
                    with torch.no_grad():
                        inner.decode(samples, output_buffer=sink)
                    if sink.written != int(out_shape[2]):
                        raise RuntimeError(f"Incomplete X2 decode: {sink.written}/{out_shape[2]} frames")
                    proc.stdin.close()
                    rc = proc.wait()
                    ff_err.seek(0)
                    stderr_bytes = ff_err.read()
                    if rc != 0:
                        err_txt = stderr_bytes.decode("utf-8", errors="replace").strip()[-800:]
                        raise RuntimeError(f"ffmpeg mux failed (exit {rc}): {err_txt}")
                    os.replace(str(tmp_mp4), str(out_path))
                except Exception:
                    try:
                        if proc is not None and proc.stdin and not proc.stdin.closed:
                            proc.stdin.close()
                    except Exception:
                        pass
                    if proc is not None and proc.poll() is None:
                        proc.kill()
                        proc.wait()
                    tmp_mp4.unlink(missing_ok=True)
                    raise
                finally:
                    ff_err.close()
                print(f"[x2-vae] saved video {out_w}x{out_h} ({sink.written}f) -> {out_path}", flush=True)
    finally:
        if supports_accum:
            backend.allow_fp16_accumulation = prev_accum
        (
            inner.decoder.out_channels,
            inner.pixel_mean,
            inner.pixel_std,
            inner.tiling,
            inner.tile_size,
            inner.tile_overlap_min,
        ) = saved
        mm.unload_all_models()
        mm.soft_empty_cache()


def _run_detail_ref_mode(args: argparse.Namespace) -> None:
    if not args.in_image:
        raise ValueError("--in is required for --mode detail-ref")
    in_path = Path(args.in_image)
    if not in_path.is_file():
        raise FileNotFoundError(f"Input reference image not found: {in_path}")
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    vae_path = Path(args.vae)

    import numpy as np
    from PIL import Image

    torch, _nn, F, mm, vae, detail = _load_x2_runtime(vae_path, args.comfyui_dir, load_detail=True)
    inner = vae.first_stage_model
    named = dict(inner.encoder.named_modules())
    if TAP not in named:
        raise RuntimeError(f"Cannot resolve encoder tap {TAP}")
    tap_mod = named[TAP]

    pil_img = Image.open(str(in_path)).convert("RGB")
    arr = np.asarray(pil_img, dtype=np.float32) / 255.0
    img = torch.from_numpy(arr).permute(2, 0, 1).unsqueeze(0).contiguous()  # [1, 3, H, W]
    _, _, H, W = img.shape
    nh, nw = (H // 32) * 32, (W // 32) * 32
    if nh < 32 or nw < 32:
        raise RuntimeError(f"Input reference image too small for X2 Detail B32: {W}x{H}")
    if nh != H or nw != W:
        y0, x0 = (H - nh) // 2, (W - nw) // 2
        img = img[:, :, y0:y0 + nh, x0:x0 + nw].contiguous()

    def _tile_starts(n: int, tile: int, overlap: int) -> list[int]:
        if n <= tile:
            return [0]
        stride = tile - overlap
        starts = list(range(0, max(1, n - tile + 1), stride))
        last = n - tile
        if starts[-1] != last:
            starts.append(last)
        return starts

    def _capture_tile(img_bchw):
        cap = []

        def _hook(_m, _i, o):
            t = o if torch.is_tensor(o) else (next((x for x in o if torch.is_tensor(x)), None) if isinstance(o, (tuple, list)) else None)
            if t is not None:
                cap.append(t.detach().float().cpu())

        h = tap_mod.register_forward_hook(_hook)
        try:
            pixels = img_bchw.unsqueeze(2)
            pixels = vae.process_input(pixels).to(device=vae.device, dtype=vae.vae_dtype)
            _ = inner.encoder(inner._normalize_pixels(pixels))
        finally:
            h.remove()
        if len(cap) != 1:
            raise RuntimeError(f"Expected 1 {TAP} capture, got {len(cap)}")
        f = cap[0]
        if f.ndim == 5:
            f = f[:, :, 0]
        if f.ndim != 4 or int(f.shape[1]) != 256:
            raise RuntimeError(f"Unexpected {TAP} shape {tuple(f.shape)}")
        return f

    try:
        with mm.cuda_device_context(vae.device):
            probe_shape = (1, 3, 1, DEFAULT_TILE, DEFAULT_TILE)
            mm.load_models_gpu(
                [vae.patcher],
                memory_required=vae.memory_used_encode(probe_shape, vae.vae_dtype),
                force_full_load=vae.disable_offload,
            )
            _, _, h_c, w_c = img.shape
            if h_c < DEFAULT_TILE or w_c < DEFAULT_TILE:
                with torch.no_grad():
                    feat = _capture_tile(img)
            else:
                ys = _tile_starts(h_c, DEFAULT_TILE, DEFAULT_OVERLAP)
                xs = _tile_starts(w_c, DEFAULT_TILE, DEFAULT_OVERLAP)
                out_f = torch.zeros((1, 256, h_c // 2, w_c // 2), dtype=torch.float32)
                wgt_f = torch.zeros((1, 1, h_c // 2, w_c // 2), dtype=torch.float32)
                with torch.no_grad():
                    for yy in ys:
                        for xx in xs:
                            f = _capture_tile(img[:, :, yy:yy + DEFAULT_TILE, xx:xx + DEFAULT_TILE])
                            fy, fx = yy // 2, xx // 2
                            fh, fw = int(f.shape[-2]), int(f.shape[-1])
                            out_f[:, :, fy:fy + fh, fx:fx + fw] += f
                            wgt_f[:, :, fy:fy + fh, fx:fx + fw] += 1.0
                feat = out_f / wgt_f

        # Canonical H3 latent of the input RGB reference.
        with torch.no_grad():
            z = vae.encode(img.permute(0, 2, 3, 1).contiguous()).detach().float().cpu()
        if z.ndim == 4:
            z = z.unsqueeze(2)

        saved = (
            inner.decoder.out_channels,
            inner.pixel_mean,
            inner.pixel_std,
            inner.tiling,
            inner.tile_size,
            inner.tile_overlap_min,
        )
        try:
            with mm.cuda_device_context(vae.device):
                mm.load_models_gpu(
                    [vae.patcher],
                    memory_required=vae.memory_used_decode(z.shape, vae.vae_dtype),
                    force_full_load=vae.disable_offload,
                )
                inner.decoder.out_channels = 12
                inner.tiling = True
                inner.tile_size = DEFAULT_TILE
                inner.tile_overlap_min = DEFAULT_OVERLAP
                inner.pixel_mean = _expand_rgb_stat(inner.pixel_mean, 12)
                inner.pixel_std = _expand_rgb_stat(inner.pixel_std, 12)

                packed = torch.empty(
                    inner.decode_output_shape(z.shape),
                    device=mm.intermediate_device(),
                    dtype=vae.vae_output_dtype(),
                )
                samples = z.to(device=vae.device, dtype=vae.vae_dtype)
                with torch.no_grad():
                    inner.decode(samples, output_buffer=packed)
                vae.process_output(packed)
                b_p, c_p, t_p, hp, wp = packed.shape
                q = packed.permute(0, 2, 1, 3, 4).reshape(b_p * t_p, c_p, hp, wp)
                q = F.pixel_shuffle(q, 2)
                rgb = q.reshape(b_p, t_p, c_p // 4, hp * 2, wp * 2).permute(0, 2, 1, 3, 4).contiguous()
                base = rgb[:, :, -1].detach().float().cpu()
        finally:
            (
                inner.decoder.out_channels,
                inner.pixel_mean,
                inner.pixel_std,
                inner.tiling,
                inner.tile_size,
                inner.tile_overlap_min,
            ) = saved

        detail = detail.to(device=vae.device, dtype=torch.float32)
        with torch.no_grad():
            delta = detail(feat.to(device=vae.device, dtype=torch.float32)).float().cpu()
        strength = max(0.0, min(1.5, float(args.strength)))
        final = (base + strength * delta).clamp(0.0, 1.0)
        out_u8 = (final[0].permute(1, 2, 0).numpy() * 255.0).round().clip(0, 255).astype(np.uint8)

        tmp_fd, tmp_name = tempfile.mkstemp(prefix=".x2_ref_", suffix=out_path.suffix or ".png", dir=str(out_path.parent))
        os.close(tmp_fd)
        tmp_p = Path(tmp_name)
        try:
            Image.fromarray(out_u8, mode="RGB").save(str(tmp_p))
            os.replace(str(tmp_p), str(out_path))
        finally:
            tmp_p.unlink(missing_ok=True)
        print(f"[x2-detail-ref] {nw}x{nh} -> {out_u8.shape[1]}x{out_u8.shape[0]} (strength={strength:g}) -> {out_path}", flush=True)
    finally:
        mm.unload_all_models()
        mm.soft_empty_cache()


def main() -> int:
    args = _parse_args()
    if args.mode == "decode":
        _run_decode_mode(args)
    else:
        _run_detail_ref_mode(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
