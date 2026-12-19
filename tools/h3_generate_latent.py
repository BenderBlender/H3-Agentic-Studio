"""Generate a draft and export the final video latent from Tela's C API."""

from __future__ import annotations

import argparse
from ctypes import POINTER, byref, c_char_p, c_uint8
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from h3_regenerate_workflow import (
    DEFAULT_REF_IMAGE_SIZE, DRAFT_SPARK, DRAFT_VAE_ENCODE, TURBO_8_PROFILES,
    add_ref_size_options, draft_cfg, draft_library, normalize_ref_size, publish_bundle,
    resolve_ref_megapixels, resolve_ref_size_options, spark_mode,
)
from tela_x2_runner import (
    H3Inputs, H3Outputs, H3OutputSpec, H3Picture, H3_PROGRESS_CB, H3_STAGE_STEP_X0,
    load_and_verify_h3_dll, write_safetensors_f32, write_wav_f32,
)


def read_picture(path: Path, bin_dir: Path, cover: tuple[int, int] | None = None) -> np.ndarray:
    filters = []
    if cover:
        width, height = cover
        filters = ["-vf", f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}"]
    else:
        meta = subprocess.check_output([
            str(bin_dir / "ffprobe.exe"), "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height", "-of", "json", str(path),
        ])
        image = json.loads(meta)["streams"][0]
        width, height = image["width"], image["height"]
    pixels = subprocess.check_output([
        str(bin_dir / "ffmpeg.exe"), "-nostdin", "-v", "error", "-noautorotate", "-i", str(path),
        *filters, "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1",
    ])
    return np.frombuffer(pixels, dtype=np.uint8).reshape(height, width, 3)


def encode_preview(bin_dir: Path, output: Path, frames: np.ndarray, audio: Path) -> None:
    count, height, width, _ = frames.shape
    cmd = [str(bin_dir / "ffmpeg.exe"), "-nostdin", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{width}x{height}", "-r", "24", "-i", "pipe:0", "-i", str(audio),
           "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-crf", "16", "-preset", "fast",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-t", f"{count / 24:.9f}",
           "-movflags", "+faststart", str(output)]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
        if proc.stdin is None:
            raise RuntimeError("FFmpeg did not open the draft input pipe")
        with proc.stdin:
            for frame in frames:
                proc.stdin.write(memoryview(frame).cast("B"))
        if proc.wait():
            raise subprocess.CalledProcessError(proc.returncode, cmd)


def configure_draft(args: argparse.Namespace, inputs: H3Inputs) -> str:
    # These names are part of the tested sm89 DLL interface. Only the draft child sets them.
    profile = args.turbo_8_profile
    cfg = draft_cfg(profile)
    inputs.cfg_scale = cfg["draft_cfg_base"]
    os.environ.pop("TELA_TEST_DYNAMIC_CFG", None)
    os.environ.pop("TELA_H3_DISTANCE", None)
    if cfg["draft_dynamic_cfg"]:
        os.environ["TELA_TEST_DYNAMIC_CFG"] = cfg["draft_cfg_schedule"]
    if args.distance_attention:
        os.environ["TELA_H3_DISTANCE"] = args.distance_attention
    return draft_library(profile, bool(args.distance_attention))


def generate(args: argparse.Namespace, folder: Path) -> None:
    package_bin = Path(__file__).resolve().parents[1] / "bin"
    media = args.bin if (args.bin / "ffmpeg.exe").is_file() else package_bin
    pictures = [read_picture(path, media) for path in args.ref]
    inputs = H3Inputs()
    inputs.prompt = args.prompt_file.read_text(encoding="utf-8-sig").strip().encode("utf-8")
    library = configure_draft(args, inputs)
    inputs.width, inputs.height, inputs.frames, inputs.seed = args.width, args.height, args.frames, args.seed
    ref_default = normalize_ref_size(getattr(args, "ref_image_size", DEFAULT_REF_IMAGE_SIZE))
    raw_ref_sizes = list(getattr(args, "ref_size", None) or [])
    if raw_ref_sizes and len(raw_ref_sizes) != len(pictures):
        raise ValueError("--ref-size must match the number of --ref arguments")
    ref_sizes = raw_ref_sizes or [ref_default] * len(pictures)
    ref_structs = []
    for idx, (path, pic, raw_mode) in enumerate(zip(args.ref, pictures, ref_sizes), 1):
        h, w = pic.shape[0], pic.shape[1]
        mode, mp = resolve_ref_megapixels(
            raw_mode, w, h, total_refs=len(pictures), target_size=(args.width, args.height), default=ref_default,
        )
        print(f"[open-h3] Draft ref {idx}/{len(pictures)}: {path.name} ({w}x{h}, mode={mode} -> {mp:.6f}mp)", flush=True)
        ref_structs.append(H3Picture(pic.ctypes.data_as(POINTER(c_uint8)), w, h, mp, 0))
    refs = (H3Picture * len(pictures))(*ref_structs)
    if pictures:
        inputs.sheets, inputs.sheet_count = refs, len(pictures)
        inputs.sheet, inputs.sheet_width, inputs.sheet_height = refs[0].rgb, refs[0].width, refs[0].height

    options = [f"models={args.models}", "audio=generate", "ref-tokens=full", "sampler=euler", "steps=6",
               "shift=12/3", "quant=dit=int8", "quant=text=int8", "quant=vae-video-dec=int8"]
    if pictures and not any(option.startswith("quant=vae-video-enc=") for option in args.option):
        options.append(f"quant=vae-video-enc={DRAFT_VAE_ENCODE}")
    if not any(option.startswith("spark=") for option in args.option):
        options.append(f"spark={spark_mode(DRAFT_SPARK)}")
    options.extend(args.option)
    options_bytes = [option.encode("utf-8") for option in options]
    array = (c_char_p * len(options_bytes))(*options_bytes)

    @H3_PROGRESS_CB
    def on_progress(_ctx, event_ptr):
        if event_ptr and event_ptr.contents.stage == H3_STAGE_STEP_X0:
            event = event_ptr.contents
            print(f"[open-h3] Draft step {event.step + 1}/{event.steps}", flush=True)

    # Keep the shared CUDA runtime visible while the experimental engine is loaded.
    runtime = os.add_dll_directory(str(package_bin)) if os.name == "nt" and media == package_bin and args.bin != package_bin else None
    dll = load_and_verify_h3_dll(args.bin / library)
    engine = dll.h3_open_ex(array, len(options_bytes), on_progress, None)
    if not engine:
        raise RuntimeError(dll.h3_error(None).decode("utf-8", errors="replace"))
    try:
        out = H3Outputs()
        if dll.h3_render(engine, byref(inputs), byref(out)):
            raise RuntimeError(dll.h3_error(engine).decode("utf-8", errors="replace"))
        spec = H3OutputSpec()
        if dll.h3_get_output_spec(engine, byref(spec)):
            raise RuntimeError("Tela did not report the generated latent shape")
        shape = (1, spec.latent_c, spec.latent_t, spec.latent_h, spec.latent_w)
        if not out.latent or out.latent_floats != np.prod(shape) or shape[1] != 24:
            raise RuntimeError(f"Tela returned an invalid H3 latent: {shape}")
        latent = np.ctypeslib.as_array(out.latent, shape=(out.latent_floats,)).reshape(shape)
        write_safetensors_f32(folder / "draft.safetensors", {"video": latent})
        print(f"[open-h3] Exported Tela's generated latent {shape} directly", flush=True)

        if not out.frames or out.frame_count < args.frames or not out.audio or out.audio_samples == 0:
            raise RuntimeError("The draft preview is missing frames or generated audio")
        audio = folder.parent / "audio.wav"
        pcm = np.ctypeslib.as_array(out.audio, shape=(out.audio_samples * 2,))
        write_wav_f32(audio, pcm, out.audio_rate)
        pixels = np.ctypeslib.as_array(out.frames, shape=(out.frame_count * out.height * out.width * 3,))
        pixels = pixels.reshape(out.frame_count, out.height, out.width, 3)
        encode_preview(media, folder / "draft.mp4", pixels[:args.frames], audio)
    finally:
        dll.h3_close(engine)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "prompt-file", "models", "bin"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    parser.add_argument("--option", action="append", default=[])
    parser.add_argument("--turbo-8-profile", choices=TURBO_8_PROFILES, default="", help="Single-window Turbo 8step draft")
    parser.add_argument("--distance-attention", help="Draft-only native mask parameters from the workflow")
    parser.add_argument("--ref", action="append", type=str, default=[])
    add_ref_size_options(parser)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--frames", type=int, required=True)
    parser.add_argument("--width", type=int, default=1344)
    parser.add_argument("--height", type=int, default=768)
    args = parser.parse_args()
    resolve_ref_size_options(parser, args)
    if not 1 <= args.frames <= 362:
        parser.error("--frames must be 1 through 362")
    if min(args.width, args.height) < 32 or args.width % 32 or args.height % 32:
        parser.error("--width and --height must be positive multiples of 32")
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="native-draft-", dir=args.output.parent) as tmp:
        bundle = Path(tmp) / "draft"
        bundle.mkdir()
        generate(args, bundle)
        publish_bundle(bundle, args.output)
