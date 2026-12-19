"""Memory-bounded spatial refinement on Tela's native latent grid."""

from ctypes import POINTER, byref, c_char_p, c_int, c_float, c_uint8, c_void_p
import logging
from math import prod
from pathlib import Path
import subprocess

import numpy as np


LOG = logging.getLogger("tela.regenerate")
OVERLAP = 8
LATENT_PIXELS = 16
DECODE_SIGMAS = (0.000001, 0.0)


def spatial_spans(extent: int) -> tuple[tuple[int, int], tuple[int, int]]:
    """Return two spans aligned to H3's two-cell spatial patches."""
    middle = (extent // 4) * 2
    if middle < 4 or extent - middle < 4 or extent % 2:
        raise ValueError("Spatial tiling needs at least four aligned latent cells per side")
    halo = min(OVERLAP // 2, middle - 2, extent - middle - 2)
    return (0, middle + halo), (middle - halo, extent)


def cosine_overlap(count: int) -> np.ndarray:
    return 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, count, dtype=np.float32))


def tela_noise(shape: tuple[int, ...], seed: int) -> np.ndarray:
    """Match Tela pack.cpp video noise, Philox stream zero and float32 Box-Muller."""
    count = prod(shape)
    counter = np.arange((count + 3) // 4, dtype=np.uint64)
    c0, c1 = counter.astype(np.uint32), (counter >> 32).astype(np.uint32)
    c2, c3 = np.zeros_like(c0), np.zeros_like(c0)
    k0, k1 = seed & 0xFFFFFFFF, seed >> 32
    for _ in range(10):
        p0 = c0.astype(np.uint64) * 0xD2511F53
        p1 = c2.astype(np.uint64) * 0xCD9E8D57
        c0, c1, c2, c3 = ((p1 >> 32).astype(np.uint32) ^ c1 ^ np.uint32(k0), p1.astype(np.uint32),
                          (p0 >> 32).astype(np.uint32) ^ c3 ^ np.uint32(k1), p0.astype(np.uint32))
        k0, k1 = (k0 + 0x9E3779B9) & 0xFFFFFFFF, (k1 + 0xBB67AE85) & 0xFFFFFFFF

    def box(radius_word, angle_word):
        u = ((radius_word >> 9).astype(np.float32) + np.float32(0.5)) * np.float32(2**-23)
        angle = (angle_word >> 8).astype(np.float32) * np.float32(2**-24) * np.float32(2) * np.float32(np.pi)
        radius = np.sqrt(np.float32(-2) * np.log(u))
        return radius * np.cos(angle), radius * np.sin(angle)

    return np.stack((*box(c0, c1), *box(c2, c3)), axis=1).reshape(-1)[:count].reshape(shape)


def slice_strip(array: np.ndarray, horizontal: bool, span: tuple[int, int]) -> np.ndarray:
    start, stop = span
    return array[..., start:stop] if horizontal else array[..., start:stop, :]


def shared_noise_canvas(canvas: np.ndarray, global_noise: np.ndarray, seed: int, sigma: float) -> np.ndarray:
    # Compensate for Tela generating a fresh noise tensor at the strip shape.
    local_noise = tela_noise(canvas.shape, seed)
    scale = np.float32(sigma) / (np.float32(1.0) - np.float32(sigma))
    return np.ascontiguousarray(canvas + scale * (global_noise - local_noise))


def encode_strips(ffmpeg: Path, rgb_paths: list[Path], destination: Path, native_shape: tuple[int, ...],
                  spans: tuple[tuple[int, int], tuple[int, int]], horizontal: bool, frames: int, fps: int) -> None:
    height, width = (n * LATENT_PIXELS for n in native_shape[-2:])
    shapes = [((height, (end - start) * LATENT_PIXELS, 3) if horizontal else
               ((end - start) * LATENT_PIXELS, width, 3)) for start, end in spans]
    overlap = (spans[0][1] - spans[1][0]) * LATENT_PIXELS
    blend = cosine_overlap(overlap).reshape(-1, 1, 1)
    axis = 1 if horizontal else 0
    cmd = [str(ffmpeg), "-nostdin", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{width}x{height}", "-r", str(fps), "-i", "pipe:0", "-an",
           "-c:v", "libx264", "-preset", "fast", "-crf", "15", "-pix_fmt", "yuv420p",
           "-movflags", "+faststart", str(destination)]
    with rgb_paths[0].open("rb") as left, rgb_paths[1].open("rb") as right, subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
        if proc.stdin is None:
            raise RuntimeError("FFmpeg did not open the tiled RGB input pipe")
        with proc.stdin:
            for _ in range(frames):
                a = np.moveaxis(np.frombuffer(left.read(prod(shapes[0])), np.uint8).reshape(shapes[0]), axis, 0)
                b = np.moveaxis(np.frombuffer(right.read(prod(shapes[1])), np.uint8).reshape(shapes[1]), axis, 0)
                seam = np.rint(a[-overlap:] * (1 - blend) + b[:overlap] * blend).astype(np.uint8)
                joined = np.concatenate((a[:-overlap], seam, b[overlap:]), axis=0)
                proc.stdin.write(memoryview(np.ascontiguousarray(np.moveaxis(joined, 0, axis))).cast("B"))
        if proc.wait():
            raise subprocess.CalledProcessError(proc.returncode, cmd)


def refine_spatial_tiles(args, native: np.ndarray, paths: dict[str, Path], curves: Path, work: Path,
                         target: Path, sigmas: tuple[float, ...], count: int, frames: int, fps: int,
                         pins: list[tuple[int, Path]], vram_budget: str) -> None:
    from safetensors.numpy import save_file
    from h3_generate_latent import read_picture
    from h3_regenerate_workflow import (
        DEFAULT_REF_IMAGE_SIZE, REFINE_SPARK, REFINE_VAE_ENCODE,
        normalize_ref_size, resolve_ref_megapixels, spark_mode,
    )
    from tela_x2_runner import H3Inputs, H3Outputs, H3OutputSpec, H3Picture, load_and_verify_h3_dll

    horizontal = native.shape[-1] >= native.shape[-2]
    extent = native.shape[-1 if horizontal else -2]
    spans = spatial_spans(extent)
    overlap = spans[0][1] - spans[1][0]
    ramp = cosine_overlap(overlap)
    LOG.info("Spatial fallback: two %s strips, %d px overlap", "vertical" if horizontal else "horizontal",
             overlap * LATENT_PIXELS)
    pictures = [read_picture(path, args.bin) for path in args.ref]
    cover = (native.shape[-1] * LATENT_PIXELS, native.shape[-2] * LATENT_PIXELS)
    ref_default = normalize_ref_size(getattr(args, "ref_image_size", DEFAULT_REF_IMAGE_SIZE))
    raw_ref_sizes = list(getattr(args, "ref_size", None) or [])
    if raw_ref_sizes and len(raw_ref_sizes) != len(pictures):
        raise ValueError("--ref-size must match the number of --ref arguments")
    ref_sizes = raw_ref_sizes or [ref_default] * len(pictures)
    picture_mps: list[float] = []
    for idx, (path, pic, raw_mode) in enumerate(zip(args.ref, pictures, ref_sizes), 1):
        ph, pw = pic.shape[0], pic.shape[1]
        mode, mp = resolve_ref_megapixels(
            raw_mode, pw, ph, total_refs=len(pictures), target_size=cover, default=ref_default,
        )
        LOG.info("Refine tile ref %d/%d: %s (%dx%d, mode=%s -> %.6fmp)", idx, len(pictures), path.name, pw, ph, mode, mp)
        picture_mps.append(mp)
    endpoints = [read_picture(path, args.bin, cover) for _, path in pins]
    prompt = args.prompt_file.read_text(encoding="utf-8-sig").strip().encode("utf-8")
    inputs = H3Inputs()
    inputs.prompt, inputs.frames, inputs.seed, inputs.cfg_scale = prompt, frames, args.seed, 1.0
    silence = np.zeros(2 * round(frames * 32000 / fps), dtype=np.float32)
    inputs.audio = silence.ctypes.data_as(POINTER(c_float))
    inputs.audio_samples, inputs.audio_rate, inputs.audio_channels = silence.size // 2, 32000, 2
    window = args.window_frames if 0 < args.window_frames < frames else frames
    options = [
        f"models={args.models}", f"device={args.device}", f"vram-budget={vram_budget}",
        f"checkpoint={paths['checkpoint']}",
        f"text-encoder={paths['text']}", f"video-vae={paths['vae']}", f"video-vae-decode={paths['video_decoder']}",
        f"audio-vae={paths['audio_vae']}", f"lora={paths['lora']}:1:branch", f"lora={curves}:1:branch",
        "quant=dit=int8", "quant=text=int8", "quant=vae-video-dec=int8:bf16",
        *([f"quant=vae-video-enc={REFINE_VAE_ENCODE}"] if (pictures or endpoints) else []),
        "audio=forced", "sampler=euler", "shift=6/6", f"spark={spark_mode(REFINE_SPARK)}", "ref-tokens=full", "preview=off",
        f"window-frames={window}",
    ]
    if pictures or endpoints:
        LOG.info("Reference VAE encoder=%s", REFINE_VAE_ENCODE)
    if window < frames:
        options.extend(("window-overlap=22", "window-blend=average"))
    if pins:
        options.extend(("pins=" + ",".join(["none"] * len(pictures) + [str(index) for index, _ in pins]),
                        "keyframe-until=0"))

    def encoded(items):
        return (c_char_p * len(items))(*(str(item).encode("utf-8") for item in items))

    dll = load_and_verify_h3_dll(args.bin / "h3.dll")
    dll.h3_open.argtypes, dll.h3_open.restype = [POINTER(c_char_p), c_int], c_void_p
    dll.h3_set.argtypes, dll.h3_set.restype = [c_void_p, POINTER(c_char_p), c_int], c_int
    engine = dll.h3_open(encoded(options), len(options))
    if not engine:
        raise RuntimeError(dll.h3_error(None).decode("utf-8", "replace"))

    def render(strip: np.ndarray, knots: tuple[float, ...], name: str) -> H3Outputs:
        canvas = work / f"{name}.safetensors"
        save_file({"video": np.ascontiguousarray(strip)}, str(canvas))
        settings = [f"canvas={canvas}", "knots=" + ",".join(map(str, knots))]
        if dll.h3_set(engine, encoded(settings), len(settings)):
            raise RuntimeError(dll.h3_error(engine).decode("utf-8", "replace"))
        inputs.height, inputs.width = (n * LATENT_PIXELS for n in strip.shape[-2:])
        result = H3Outputs()
        if dll.h3_render(engine, byref(inputs), byref(result)):
            raise RuntimeError(dll.h3_error(engine).decode("utf-8", "replace"))
        spec = H3OutputSpec()
        if dll.h3_get_output_spec(engine, byref(spec)) or (spec.latent_c, spec.latent_t, spec.latent_h, spec.latent_w) != strip.shape:
            raise RuntimeError(f"Unexpected latent geometry for {name}")
        return result

    def set_pictures(images: list[np.ndarray]):
        sheets = (H3Picture * len(images))(*[
            H3Picture(pic.ctypes.data_as(POINTER(c_uint8)), pic.shape[1], pic.shape[0],
                      picture_mps[i] if i < len(pictures) else 1.0, 0)
            for i, pic in enumerate(images)
        ])
        inputs.sheets, inputs.sheet_count = (sheets if images else None), len(sheets)
        inputs.sheet, inputs.sheet_width, inputs.sheet_height = (
            (sheets[0].rgb, sheets[0].width, sheets[0].height) if images else (None, 0, 0)
        )

    rgb_paths = []
    try:
        noise = tela_noise(native.shape, args.seed)
        merged = np.zeros_like(native)
        for i, span in enumerate(spans):
            start, stop = (n * LATENT_PIXELS for n in span)
            crops = [np.ascontiguousarray(image[:, start:stop] if horizontal else image[start:stop])
                     for image in endpoints]
            set_pictures([*pictures, *crops])
            strip = slice_strip(native, horizontal, span)
            canvas = shared_noise_canvas(strip, slice_strip(noise, horizontal, span), args.seed, sigmas[0])
            LOG.info("Sampling strip %d/2", i + 1)
            result = render(canvas, sigmas, f"sample_{i}")
            if not result.latent or result.latent_floats != strip.size:
                raise RuntimeError(f"Tela returned no valid latent for strip {i + 1}")
            refined = np.ctypeslib.as_array(result.latent, shape=(strip.size,)).reshape(strip.shape)
            if not np.isfinite(refined).all():
                raise RuntimeError(f"Tela returned non-finite values for strip {i + 1}")
            weights = np.ones(span[1] - span[0], dtype=np.float32)
            if i == 0:
                weights[-overlap:] = 1 - ramp
            else:
                weights[:overlap] = ramp
            weight_shape = (1, 1, 1, -1) if horizontal else (1, 1, -1, 1)
            slice_strip(merged, horizontal, span)[:] += refined * weights.reshape(weight_shape)
        del noise

        # The public ABI decodes through render. A near-zero step on each
        # overlapping strip keeps the assembled latent and avoids a full-frame DiT allocation.
        set_pictures([])
        if pins and dll.h3_set(engine, encoded(["pins="]), 1):
            raise RuntimeError(dll.h3_error(engine).decode("utf-8", "replace"))
        for i, span in enumerate(spans):
            LOG.info("Decoding merged latent strip %d/2", i + 1)
            result = render(slice_strip(merged, horizontal, span), DECODE_SIGMAS, f"decode_{i}")
            if not result.frames or result.frame_count < count or (result.width, result.height) != (inputs.width, inputs.height):
                raise RuntimeError(f"Tela returned no valid RGB frames for strip {i + 1}")
            pixels = np.ctypeslib.as_array(result.frames, shape=(count * result.width * result.height * 3,))
            path = work / f"strip_{i}.rgb"
            with path.open("wb") as stream:
                stream.write(memoryview(pixels))
            rgb_paths.append(path)
    finally:
        dll.h3_close(engine)

    encode_strips(args.bin / "ffmpeg.exe", rgb_paths, target, native.shape, spans, horizontal, count, fps)
