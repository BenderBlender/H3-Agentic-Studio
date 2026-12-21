"""Run Open H3 Regenerate 2K on a video using the local Tela engine and PyTorch."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import wave

import torch
from safetensors import safe_open
from safetensors.torch import load_file, save_file

sys.path.insert(0, str(Path(__file__).resolve().parent))
from h3_latent_upscale import upscale
from h3_regenerate_workflow import (
    DEFAULT_REF_IMAGE_SIZE, FPS, IMAGE_SUFFIXES, MAX_FRAMES, REFINE_SEED, REFINE_SPARK, REFINE_VAE_ENCODE, ROOT,
    add_ref_size_options, ic_uses_sharp, normalize_ref_size, resolve_ref_megapixels, resolve_ref_size_options,
    resolve_refine_options, spark_mode, IC_GRID, IC_STEPS, add_refine_step_options, ic_prompt,
    publish_video, recipe_paths, refine_sigmas, tail_inputs,
)


SAMPLE_RATE = 32000
REFERENCE_TABLE_SHA256 = "c02a6c11"
LOG = logging.getLogger("tela.regenerate")


def command(*args, env: dict[str, str] | None = None) -> None:
    subprocess.run([str(arg) for arg in args], check=True, env=env)


def probe(path: Path, ffprobe: Path) -> dict:
    info = subprocess.check_output([
        str(ffprobe), "-v", "error", "-show_streams", "-of", "json", str(path),
    ])
    return json.loads(info)


def video_stream(info: dict) -> dict:
    stream = next((item for item in info["streams"] if item["codec_type"] == "video"), None)
    if stream is None:
        raise ValueError("The input has no video stream")
    return stream


def padded_frames(count: int) -> int:
    return 5 + 17 * max(0, (count - 5 + 16) // 17)


def parse_size(value: str) -> tuple[int, int]:
    try:
        width, height = map(int, value.lower().split("x"))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("--size must be WIDTHxHEIGHT") from exc
    if min(width, height) < 32 or width % 32 or height % 32:
        raise argparse.ArgumentTypeError("--size dimensions must be positive multiples of 32")
    return width, height


def read_curve_table(path: Path) -> torch.Tensor:
    with safe_open(str(path), framework="pt", device="cpu") as reader:
        keys = [key for key in reader.keys() if key.endswith("adaln_t_table")]
        if len(keys) != 1:
            raise ValueError(f"Expected one AdaLN table in {path.name}")
        table = reader.get_tensor(keys[0]).float().contiguous()
    if table.shape != (1025, 8):
        raise ValueError(f"Bad AdaLN table shape in {path.name}: {tuple(table.shape)}")
    return table


def curve_rows(table: torch.Tensor, times: torch.Tensor) -> torch.Tensor:
    positions = times * (table.shape[0] - 1)
    low = positions.floor().long().clamp(max=table.shape[0] - 2)
    return table[low].double().lerp(table[low + 1].double(), (positions - low).unsqueeze(1))


def make_curve_adapter(paths: dict[str, Path], output: Path, sigmas: tuple[float, ...]) -> None:
    base = read_curve_table(paths["checkpoint"])
    reference = read_curve_table(paths["curve_base"])
    reference_hash = hashlib.sha256(reference.numpy().tobytes()).hexdigest()
    if not reference_hash.startswith(REFERENCE_TABLE_SHA256):
        raise ValueError(f"Sharp requires NVIDIA's reference AdaLN curve, found {reference_hash}")

    # Fit Sharp on the exact Euler evaluations and the clean audio state.
    times = torch.tensor([1 - level for level in sigmas], dtype=torch.float64)
    source, target = curve_rows(base, times), curve_rows(reference, times)
    transfer = torch.linalg.pinv(source) @ target
    fitted = source @ transfer
    if source.shape[0] <= source.shape[1]:
        torch.testing.assert_close(fitted, target, rtol=1e-8, atol=1e-8)
    else:
        LOG.info("Sharp curve fit uses %d times and %d basis values, max table residual %.3g",
                 source.shape[0], source.shape[1], (fitted - target).abs().max().item())
    tensors = {}
    with safe_open(str(paths["curves"]), framework="pt", device="cpu") as reader:
        for index in range(50):
            prefix = f"transformer.transformer_blocks.{index}.adaln_proj.linear.curve_"
            a = reader.get_tensor(prefix + "A.weight").float()
            b = reader.get_tensor(prefix + "B.weight").float()
            delta = b @ (a @ transfer.T.float())
            # Verify the applied adapter at every evaluation, including overdetermined fits.
            torch.testing.assert_close(source.float() @ delta.T, (target.float() @ a.T) @ b.T,
                                       rtol=2e-3, atol=2e-4)
            tensors[f"blocks.{index}.adaln_proj.linear.diff"] = delta.contiguous()
    save_file(tensors, str(output), metadata={"reference_table_sha256": reference_hash,
                                              "sigmas": json.dumps(sigmas)})


def write_silence(path: Path, frames: int) -> None:
    with wave.open(str(path), "wb") as stream:
        stream.setparams((2, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
        stream.writeframes(bytes(4 * round(frames * SAMPLE_RATE / FPS)))


def export_video(ffmpeg: Path, ffprobe: Path, rendered: Path, source: Path, output: Path,
                 count: int, width: int, height: int) -> None:
    streams = probe(source, ffprobe)["streams"]
    audio_codec = next((item["codec_name"] for item in streams if item["codec_type"] == "audio"), None)
    # Cutting a B-frame stream by timestamp can retain presentation frames past the cut.
    video_options = ["-c:v", "copy"]
    if int(video_stream(probe(rendered, ffprobe))["nb_frames"]) != count:
        # The trim filter already limits video. A second -frames:v stops the muxer
        # early enough to drop the last packet of a copied AAC soundtrack.
        video_options = ["-vf", f"trim=end_frame={count},setpts=PTS-STARTPTS,setsar=1",
                         "-c:v", "libx264", "-crf", "15", "-preset", "fast", "-pix_fmt", "yuv420p"]
    command(ffmpeg, "-nostdin", "-v", "error", "-i", rendered, "-i", source,
            "-map", "0:v:0", "-map", "1:a:0?", *video_options, "-c:a", "copy" if audio_codec == "aac" else "aac",
            "-t", f"{count / FPS:.9f}", "-movflags", "+faststart", output)
    info = probe(output, ffprobe)
    video = video_stream(info)
    if (video["width"], video["height"], int(video["nb_frames"])) != (width, height, count):
        raise RuntimeError(f"Exported video does not match the {count}-frame {width}x{height} refine")
    if audio_codec and not any(item["codec_type"] == "audio" for item in info["streams"]):
        raise RuntimeError("The draft's soundtrack is missing from the export")


def prepare_ic(args, paths, work, latent, total_frames, width, height, ffmpeg):
    # Qwen reads sampled RGB frames. The IC worker takes its video rows directly from the original latent.
    prompt = work / "ic_prompt.txt"
    prompt.write_bytes(ic_prompt(args.prompt_file.read_text(encoding="utf-8-sig")).encode("utf-8"))
    guide = work / "guide.mp4"
    command(ffmpeg, "-nostdin", "-v", "error", "-i", args.input, "-an",
            "-vf", f"tpad=stop_mode=clone:stop={total_frames}", "-frames:v", total_frames,
            "-c:v", "libx264", "-crf", "0", "-preset", "ultrafast", "-pix_fmt", "yuv420p", guide)
    silence = load_file(str(paths["silence"]))["audio_latents"].float()
    if tuple(silence.shape) != (2, 32, 207) or not torch.isfinite(silence).all():
        raise ValueError("Invalid NVIDIA silent audio latent")
    ticks = round(total_frames / FPS * 40)
    if ticks > silence.size(-1):
        silence = torch.cat((silence[..., :100], silence[..., 100:101].expand(-1, -1, ticks - 207),
                             silence[..., 100:]), -1)
    elif ticks < silence.size(-1):
        silence = torch.cat((silence[..., :ticks//2], silence[..., -(ticks-ticks//2):]), -1)
    save_file({"draft": latent.float().contiguous(), "silence": silence.transpose(0, 1).contiguous()},
              str(work / "ic_context.safetensors"))
    with safe_open(str(paths["ic_time"]), framework="pt") as reader:
        if tuple(json.loads(reader.metadata()["recipe"])["sigmas"]) != IC_GRID:
            raise ValueError("The IC time overlay does not correspond to the HyperFlow grid")
    return prompt, ("--ref", f"{guide}:{width * height / 1048576:.9f}mp")


def refine(args: argparse.Namespace) -> None:
    ic = getattr(args, "ic_sampler", None)
    paths = recipe_paths(args.models, ic)
    # The legacy refine runner shares the 0.5.18 draft ABI and its thermal companion.
    legacy = args.bin / "tela_0518.exe"
    tla = paths["ic_worker"] if ic else (legacy if legacy.is_file() else args.bin / "tela.exe")
    if os.getenv("TELA_STUDIO_DUTY_FILE"):
        tla = tla.with_name(tla.stem + "_thermal.exe")
    if ic:
        paths["checkpoint"] = paths["curve_base"]
        if args.spatial_tiles or args.tail_first or args.tail_last:
            raise ValueError("IC requires full frames and no Tail anchors.")
        if getattr(args, "full_qwen_context", False):
            full_worker = paths["ic_worker"].parent.with_name("bin_full") / "tela_ic.exe"
            if os.getenv("TELA_STUDIO_DUTY_FILE"):
                full_worker = full_worker.with_name(full_worker.stem + "_thermal.exe")
            tla = full_worker
    ffmpeg, ffprobe = (args.bin / name for name in ("ffmpeg.exe", "ffprobe.exe"))
    anchors = tail_inputs(args.tail_first, args.tail_last)
    required = [args.input, args.latent, args.prompt_file, tla, ffmpeg, ffprobe,
                *paths.values(), *args.ref, *(path for _, path in anchors)]
    missing = [path for path in required if not path.is_file()]
    if missing:
        raise FileNotFoundError("Missing Regenerate input or weight:\n" + "\n".join(map(str, missing)))
    if not args.prompt_file.read_text(encoding="utf-8-sig").strip():
        raise ValueError("The text prompt is empty")
    if args.output.suffix.lower() != ".mp4" or args.output.exists():
        raise ValueError(f"Output must be a new .mp4 file: {args.output}")

    started = time.perf_counter()
    sigmas = IC_GRID[-IC_STEPS[ic]-1:] if ic else refine_sigmas(args.start_sigma, steps=args.refine_steps)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="open-h3-", dir=args.output.parent) as temporary:
        work = Path(temporary)
        env = dict(os.environ, TELA_CACHE=os.environ.get("TELA_CACHE") or str(work),
                   TELA_OVERWRITE="0", COMFYUI_MODELS="off",
                   TEMP=str(work), TMP=str(work), TMPDIR=str(work))
        canvas = work / "canvas.safetensors"
        audio, curves = work / "silence.wav", work / "sharp.safetensors"
        intermediate, output = work / "refined.mp4", work / "ready.mp4"
        base = ["--models", args.models, "--video-vae", paths["vae"], "--audio-vae", paths["audio_vae"],
                "--device", args.device]
        preview = video_stream(probe(args.input, ffprobe))
        count = int(preview["nb_frames"])
        width, height = preview["width"], preview["height"]
        if not 5 <= count <= MAX_FRAMES or preview["r_frame_rate"] != f"{FPS}/1":
            raise ValueError("The draft preview must be the 24 fps MP4 from the original Tela render")
        if min(width, height) < 32 or width % 32 or height % 32:
            raise ValueError("The draft preview must match the native H3 grid")
        raw = load_file(str(args.latent))["video"]
        latent = raw.unsqueeze(0) if raw.ndim == 4 else raw
        LOG.info("Using the native latent exported by Tela: %s", args.latent)
        total_frames = padded_frames(count)
        time_grid = (total_frames - 5) // 17 * 5 + 2
        if tuple(latent.shape) != (1, 24, time_grid, height // 16, width // 16):
            raise RuntimeError(f"Expected the full draft latent, got {tuple(latent.shape)}")
        if not torch.isfinite(latent).all():
            raise ValueError("Non-finite values in the draft latent")
        default_size = (2560, 1440) if width >= height else (1440, 2560)
        target_w, target_h = args.size or default_size
        if target_w < width or target_h < height:
            raise ValueError("Regenerate output dimensions cannot be smaller than the draft grid")
        torch.cuda.set_device(args.device)
        prompt, guide = args.prompt_file, ()
        if ic:
            env["PATH"] = os.pathsep.join((str(args.bin), env.get("PATH", "")))
            env["TELA_OUTPUT_DIR"] = str(work)
            prompt, guide = prepare_ic(args, paths, work, latent, total_frames, width, height, ffmpeg)
            LOG.info("IC %s: full draft latent (%d frames), sampled Qwen video context, frozen silence", ic, total_frames)
        if ic == "hf8":
            LOG.info("Starting IC from pure noise")
            native = torch.zeros(24, time_grid, target_h // 16, target_w // 16)
        else:
            LOG.info("Upscaling the normalized latent to %dx%d", target_w, target_h)
            native = upscale(latent, target_w, target_h, paths["upscaler"])
        if not torch.isfinite(native).all():
            raise RuntimeError("The upscaler returned non-finite values")
        del latent
        torch.cuda.empty_cache()
        if not ic:
            make_curve_adapter(paths, curves, sigmas)

        LOG.info("Refining with Regenerate 2K%s (Euler sigmas %s)",
                 " and Sharp" if (not ic or ic_uses_sharp(ic)) else "", sigmas)
        if args.ref:
            LOG.info("Conditioning the refine on %d original image references", len(args.ref))
        pins = [(0 if end == "first" else count - 1, path) for end, path in anchors]
        if pins:
            LOG.info("Tail reference frame indices: %s", [index for index, _ in pins])
        if args.spatial_tiles:
            from h3_regenerate_tiles import refine_spatial_tiles

            if env.get("TELA_VRAM_BUDGET", "auto").strip().lower() in ("", "auto"):
                free_mib = torch.cuda.mem_get_info(args.device)[0] // (1024 * 1024)
                # Keep room for the CUDA context, video decoder and other apps.
                reserve_mib = min(2048, free_mib // 4)
                env["TELA_VRAM_BUDGET"] = f"{max(1, free_mib - reserve_mib)}mb"
            LOG.info("Spatial VRAM budget: %s", env["TELA_VRAM_BUDGET"])
            os.environ.update(env)
            refine_spatial_tiles(args, native.numpy(), paths, curves, work, intermediate,
                                 sigmas, count, total_frames, FPS, pins, env["TELA_VRAM_BUDGET"])
        else:
            save_file({"video": native}, str(canvas))
            del native
            if ic:
                adapters = [(paths["ic_time"], "fold"), (paths["hyperflow"], "branch")]
                if ic_uses_sharp(ic):
                    adapters.append((paths["sharp"], "branch"))
                adapters.append((paths["ic"], "branch"))
            else:
                write_silence(audio, total_frames)
                adapters = [(paths["lora"], "branch"), (curves, "branch")]
            knots = ",".join(map(str, sigmas))
            ref_default = normalize_ref_size(getattr(args, "ref_image_size", DEFAULT_REF_IMAGE_SIZE))
            raw_ref_sizes = list(getattr(args, "ref_size", None) or [])
            if raw_ref_sizes and len(raw_ref_sizes) != len(args.ref):
                raise ValueError("--ref-size must match the number of --ref arguments")
            ref_sizes = raw_ref_sizes or [ref_default] * len(args.ref)
            reference_args = []
            for idx, (path, raw_mode) in enumerate(zip(args.ref, ref_sizes), 1):
                st = video_stream(probe(path, ffprobe))
                rw, rh = int(st["width"]), int(st["height"])
                mode, mp = resolve_ref_megapixels(
                    raw_mode, rw, rh, total_refs=len(args.ref), target_size=(target_w, target_h), default=ref_default,
                )
                LOG.info("Refine ref %d/%d: %s (%dx%d, mode=%s -> %.6fmp)", idx, len(args.ref), path.name, rw, rh, mode, mp)
                reference_args.extend(("--ref", f"{path}:{mp:.9f}mp" if mp > 0 else str(path)))
            if pins:
                reference_args.extend(arg for _, path in pins for arg in ("--ref", f"{path}:1mp"))
                pin_list = ",".join(["none"] * len(args.ref) + [str(index) for index, _ in pins])
                reference_args.extend(("--pins", pin_list, "--keyframe-until", "0"))
            window_args = ["--window-frames", total_frames]
            if 0 < args.window_frames < total_frames:
                window_args = ["--window-frames", args.window_frames,
                               "--window-overlap", 22, "--window-blend", "average"]
            vae_enc_args = ["--quant", f"vae-video-enc={REFINE_VAE_ENCODE}"] if (args.ref or pins) else []
            if vae_enc_args:
                LOG.info("Reference VAE encoder=%s", REFINE_VAE_ENCODE)
            # Avoid double lossy H.264 encode when export_video must trim padded frames.
            encode_args = ["--crf", "0", "--pix-fmt", "yuv444p"] if count != total_frames else []
            cmd = [tla, "render", *base, "--video-vae-decode", paths["video_decoder"],
                    "--checkpoint", paths["checkpoint"], "--text-encoder", paths["text"],
                    "--quant", "dit=int8", "--quant", "text=int8", "--quant", "vae-video-dec=int8:bf16",
                    *vae_enc_args,
                    *(arg for path, mode in adapters for arg in ("--lora", f"{path}:1:{mode}")),
                    "--canvas", canvas, "--size", f"{target_w}x{target_h}", "--frames", total_frames,
                    *window_args, "--sampler", "euler", "--knots", knots,
                    "--shift", "12/12" if ic else "6/6", "--cfg", 1, "--spark", spark_mode(REFINE_SPARK),
                    "--audio", "generate" if ic else audio,
                    "--ref-tokens", "full", *reference_args, *guide,
                    *encode_args,
                    "--seed", args.seed, "--prompt", "@" + str(prompt), "-o", intermediate]
            subprocess.run(list(map(str, cmd)), check=True, env=env, cwd=work if ic else None)

        LOG.info("Exporting %d frames with the draft's soundtrack", count)
        try:
            export_video(ffmpeg, ffprobe, intermediate, args.input, output, count, target_w, target_h)
        except (OSError, RuntimeError, subprocess.CalledProcessError):
            recovery = args.output.with_suffix(".refined.mp4")
            if not recovery.exists():
                publish_video(intermediate, recovery)
                LOG.error("Export failed. The completed refine is available at %s", recovery)
            raise
        if os.getenv("TELA_FLOW_EMBED_MP4", "1") != "0" and ffmpeg.is_file() and ffmpeg.stat().st_size > 100_000 and output.is_file() and output.stat().st_size > 1024:
            try:
                if str(ROOT) not in sys.path:
                    sys.path.insert(0, str(ROOT))
                from tela_flow.contracts import GRAPH_SCHEMA, normalize_seed_str
                from tela_flow.mp4 import build_mp4_payload, embed_workflow_metadata
                from tela_flow.provenance import attach_active_recorder

                rec, nid = attach_active_recorder()
                if rec is not None:
                    payload = build_mp4_payload(rec.run.get("graph") or {}, run=rec.run, output_node=nid or ("ic" if ic else "classic"))
                else:
                    wf_file = args.latent.parent / "workflow.json"
                    manifest = json.loads(wf_file.read_text(encoding="utf-8-sig")) if wf_file.is_file() else {}
                    prompt_txt = args.prompt_file.read_text(encoding="utf-8-sig").strip()
                    refine_nid = "ic" if ic else "classic"
                    refine_node = {
                        "type": "h3.regenerate_ic" if ic else "h3.regenerate_classic",
                        "version": 1,
                        "xy": [780, 140],
                        "params": {"sampler": ic, "target_size": f"{target_w}x{target_h}"} if ic else {
                            "refine_steps": args.refine_steps, "start_sigma": args.start_sigma,
                            "spatial_tiles": bool(args.spatial_tiles), "target_size": f"{target_w}x{target_h}",
                        },
                        "inputs": {"bundle": "draft.bundle"},
                    }
                    g = {
                        "schema": GRAPH_SCHEMA,
                        "id": f"regen_{args.output.stem}",
                        "title": args.output.stem,
                        "revision": 1,
                        "nodes": {
                            "prompt": {"type": "input.prompt", "version": 1, "xy": [40, 80], "params": {"text": prompt_txt}, "inputs": {}},
                            "refs": {"type": "input.references", "version": 1, "xy": [40, 320], "params": {"files": [{"name": r.name} for r in args.ref]}, "inputs": {}},
                            "draft": {
                                "type": "h3.draft", "version": 1, "xy": [400, 140],
                                "params": {
                                    "profile": manifest.get("draft_profile", "turbo_8step_dynamic_cfg"),
                                    "frames": int(manifest.get("frames") or count),
                                    "seed": normalize_seed_str(manifest.get("draft_seed", "24107")),
                                },
                                "inputs": {"prompt": "prompt.text", "references": "refs.images"},
                            },
                            refine_nid: refine_node,
                        },
                        "targets": [refine_nid],
                    }
                    payload = build_mp4_payload(g, output_node=refine_nid)
                embed_workflow_metadata(output, payload, bin_dir=args.bin)
            except Exception as exc:
                LOG.warning("Failed to embed tela_flow metadata: %s", exc)
        publish_video(output, args.output)
    LOG.info("Saved %s, elapsed %.1f s", args.output, time.perf_counter() - started)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("input", "output", "prompt-file"):
        parser.add_argument(f"--{name}", required=True, type=lambda value: Path(value).resolve())
    parser.add_argument("--models", type=lambda value: Path(value).resolve(), default=Path(r"M:\Models"))
    parser.add_argument("--bin", type=lambda value: Path(value).resolve(), default=ROOT / "bin")
    parser.add_argument("--latent", type=lambda value: Path(value).resolve(), required=True,
                        help="Native Tela video safetensors, with --input supplying the original draft audio")
    parser.add_argument("--seed", type=int, default=REFINE_SEED)
    parser.add_argument("--device", type=int, default=0)
    add_refine_step_options(parser)
    parser.add_argument("--spatial-tiles", action="store_true", help="Refine overlapping spatial strips for low VRAM")
    parser.add_argument("--tail-first", type=Path, help="Optional image to guide the first refined frame")
    parser.add_argument("--tail-last", type=Path, help="Optional image to guide the last published frame")
    parser.add_argument("--size", type=parse_size, help="Override the default 2K output grid (WIDTHxHEIGHT)")
    parser.add_argument("--ref", action="append", type=str, default=[],
                        help="Image reference, repeat in the prompt's <Picture N> order")
    add_ref_size_options(parser)
    parser.add_argument("--window-frames", type=int, default=0,
                        help="Refine in overlapping windows of this many frames, 0 uses the complete draft")
    parser.add_argument("--full-qwen-context", action="store_true",
                        help="Use work/regenerate/ic/bin_full/tela_ic.exe so Qwen sees the whole video guide.")
    args = parser.parse_args()
    resolve_refine_options(parser, args)
    resolve_ref_size_options(parser, args)
    if any(path.suffix.lower() not in IMAGE_SUFFIXES for _, path in tail_inputs(args.tail_first, args.tail_last)):
        parser.error("Tail requires image files")
    if args.window_frames and not 39 <= args.window_frames <= MAX_FRAMES:
        parser.error(f"--window-frames must be 0 or 39 through {MAX_FRAMES}")
    if not 0 <= args.seed < 2**63:
        parser.error("--seed must be a nonnegative signed 64-bit integer")
    if args.device < 0:
        parser.error("--device must be nonnegative")
    return args


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="[open-h3] %(message)s")
    refine(parse_args())
