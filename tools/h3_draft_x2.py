"""Decode a Tela .regenerate bundle using the released MiniMax H3 fast X2 node."""

from __future__ import annotations

import argparse
import importlib.util
import json
import mmap
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack, contextmanager

sys.path.insert(0, str(Path(__file__).resolve().parent))
from h3_regenerate_workflow import X2_FAST_NODE, X2_SETTINGS, file_hash, publish_video
from h3_x2_detail_worker import _load_x2_runtime, DEFAULT_COMFYUI_DIR


def fast_node(directory):
    # Load the installed node and its relative utils without starting a ComfyUI server.
    path = directory / X2_FAST_NODE
    spec = importlib.util.spec_from_file_location("tela_h3_fast", path, submodule_search_locations=[str(path.parent)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.MiniMaxH3VAEDecodeFast()


@contextmanager
def paced_tiles(torch, vae):
    """Respect Studio's live duty byte between spatial tiles, outside the node math."""
    manual = int(os.environ.get("TELA_GPU_LIMIT", "").strip().rstrip("%") or 100)
    channel = os.getenv("TELA_STUDIO_DUTY_FILE")
    if not channel and manual >= 100:
        yield
        return
    with ExitStack() as stack:
        shared = None
        if channel:
            stream = stack.enter_context(open(channel, "rb"))
            shared = stack.enter_context(mmap.mmap(stream.fileno(), 1, access=mmap.ACCESS_READ))
        start = torch.cuda.Event(enable_timing=True)
        end = torch.cuda.Event(enable_timing=True)
        count = 0

        def before(module, args):
            start.record()

        def after(module, args, result):
            nonlocal count
            duty = min(manual, shared[0] if shared else 100)
            if 0 < duty < 100:
                end.record()
                end.synchronize()
                time.sleep(start.elapsed_time(end) * (100 / duty - 1) / 1000)
            count += 1
            if count % 100 == 0:
                print(f"[x2] tiles={count} duty={duty}%", flush=True)

        decoder = vae.first_stage_model.decoder
        stack.enter_context(decoder.register_forward_pre_hook(before))
        stack.enter_context(decoder.register_forward_hook(after))
        yield


def decode(args):
    import torch
    from safetensors.torch import load_file

    torch.cuda.set_device(args.device)
    latent = args.bundle / "draft.safetensors"
    audio = args.bundle / "draft.mp4"
    doc = json.loads((args.bundle / "workflow.json").read_text(encoding="utf-8-sig"))
    frames = int(doc["frames"])
    width, height = map(int, doc["draft_size"].split("x"))
    if not audio.is_file() or file_hash(latent) != doc["latent_sha256"]:
        raise ValueError("Missing draft MP4 or draft latent checksum mismatch")
    z = load_file(str(latent), device="cpu")["video"]
    if z.ndim == 4:
        z = z.unsqueeze(0)
    if (z.ndim != 5 or tuple(z.shape[:2]) != (1, 24) or tuple(z.shape[-2:]) != (height // 16, width // 16)
            or not torch.isfinite(z).all() or not 5 <= frames <= 360 or doc["fps"] != 24):
        raise ValueError("Invalid Tela H3 draft shape, values, frame count or frame rate")
    print(f"[x2] latent={tuple(z.shape)} frames={frames} vae={args.vae}", flush=True)
    _, _, _, mm, vae, _ = _load_x2_runtime(args.vae, str(args.comfyui_dir), load_detail=False)
    try:
        node = fast_node(args.comfyui_dir)
        with torch.inference_mode(), paced_tiles(torch, vae):
            images, = node.decode(samples={"samples": z}, vae=vae, **X2_SETTINGS)
    finally:
        mm.unload_all_models()
        mm.soft_empty_cache()
    if images.shape[0] < frames or tuple(images.shape[1:]) != (height * 2, width * 2, 3):
        raise ValueError(f"Unexpected X2 decode shape {tuple(images.shape)}")
    print(f"[x2] {tuple(images.shape)} -> {frames} frames, copying AAC", flush=True)
    with tempfile.TemporaryDirectory(prefix="x2-", dir=args.output.parent) as tmp:
        video = Path(tmp) / "x2.mp4"
        cmd = [str(args.bin / "ffmpeg.exe"), "-nostdin", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", f"{width*2}x{height*2}", "-r", "24", "-i", "pipe:0", "-i", str(audio),
               "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-crf", "16", "-preset", "fast",
               "-pix_fmt", "yuv420p", "-c:a", "copy", "-t", f"{frames / 24:.9f}", "-movflags", "+faststart", str(video)]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
            with proc.stdin:
                for chunk in images[:frames].split(4):
                    if not torch.isfinite(chunk).all():
                        raise ValueError("Non-finite X2 pixels")
                    proc.stdin.write(chunk.mul(255).round_().clamp_(0, 255).byte().contiguous().numpy().tobytes())
            if proc.wait():
                raise subprocess.CalledProcessError(proc.returncode, cmd)
        if os.getenv("TELA_FLOW_EMBED_MP4", "1") != "0":
            ffmpeg_bin = args.bin / "ffmpeg.exe"
            if ffmpeg_bin.is_file() and ffmpeg_bin.stat().st_size > 100_000 and video.is_file() and video.stat().st_size > 1024:
                try:
                    root_dir = str(Path(__file__).resolve().parents[1])
                    if root_dir not in sys.path:
                        sys.path.insert(0, root_dir)
                    from tela_flow.contracts import GRAPH_SCHEMA
                    from tela_flow.mp4 import build_mp4_payload, embed_workflow_metadata
                    from tela_flow.provenance import attach_active_recorder

                    rec, nid = attach_active_recorder()
                    if rec is not None:
                        payload = build_mp4_payload(rec.run.get("graph") or {}, run=rec.run, output_node=nid or "x2_detail")
                    else:
                        g = {
                            "schema": GRAPH_SCHEMA,
                            "id": f"x2_{args.output.stem}",
                            "title": f"X2 Detail: {args.output.stem}",
                            "revision": 1,
                            "nodes": {
                                "bundle": {"type": "input.load_draft_bundle", "version": 1, "xy": [40, 120], "params": {"bundle_path": str(args.bundle)}, "inputs": {}},
                                "x2": {"type": "h3.x2_detail", "version": 1, "xy": [420, 120], "params": {"vae_path": str(args.vae)}, "inputs": {"bundle": "bundle.bundle"}},
                            },
                            "targets": ["x2"],
                        }
                        payload = build_mp4_payload(g, output_node="x2", models=[str(args.vae)])
                    embed_workflow_metadata(video, payload, bin_dir=args.bin)
                except Exception:
                    pass
        publish_video(video, args.output)
    print(f"[x2] Saved {args.output}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("bundle", "vae", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--device", type=int, default=0)
    parser.add_argument("--bin", type=Path, default=Path(__file__).resolve().parents[1] / "bin")
    parser.add_argument("--comfyui-dir", type=Path, default=os.getenv("TELA_COMFYUI_DIR", str(DEFAULT_COMFYUI_DIR)))
    args = parser.parse_args()
    if args.output.exists() or args.output.suffix.lower() != ".mp4":
        parser.error("Choose an unused .mp4 output path")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    decode(args)
