"""Upscale finished video with a local Tela build and RelayVSR or SeedVR2."""

from contextlib import nullcontext
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import argparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))
if str(ROOT / "studio") not in sys.path:
    sys.path.insert(0, str(ROOT / "studio"))

from h3_regenerate_workflow import publish_video  # noqa: E402
from thermal import ThermalController, temperatures  # noqa: E402


def compute_relay_pad_count(frame_count: int) -> int:
    """Return frames to clone onto the tail so total sits on RelayVSR/SeedVR2's causal 4k+1 grid."""
    n = int(frame_count)
    if n <= 1:
        return 0
    rem = (n - 1) % 4
    return 0 if rem == 0 else (4 - rem)


def _probe_frame_count(video: Path, ffprobe: Path) -> int:
    out = subprocess.check_output(
        [
            str(ffprobe),
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-count_packets",
            "-show_entries",
            "stream=nb_read_packets",
            "-of",
            "csv=p=0",
            str(video),
        ],
        text=True,
    ).strip()
    val = int(out.splitlines()[0].strip()) if out else 0
    return val


def _maybe_record_and_stamp(source: Path, staged_mp4: Path, target: Path, args: argparse.Namespace) -> None:
    if os.getenv("TELA_FLOW_RECORD", "1") == "0":
        return
    ffmpeg = ROOT / "bin" / "ffmpeg.exe"
    if not ffmpeg.is_file() or ffmpeg.stat().st_size < 100_000 or not staged_mp4.is_file() or staged_mp4.stat().st_size < 1024:
        return
    try:
        from tela_flow.contracts import GRAPH_SCHEMA
        from tela_flow.mp4 import build_mp4_payload, embed_workflow_metadata, extract_workflow_metadata
        from tela_flow.provenance import attach_active_recorder, ensure_external_run

        rec, active_nid = attach_active_recorder()
        if rec is None:
            node_type = "upscale.seedvr2" if args.model == "SeedVR2" else "upscale.relayvsr"
            upstream = extract_workflow_metadata(source)
            src_hash = hashlib.sha256(source.read_bytes()).hexdigest() if source.stat().st_size < 50 * 1024 * 1024 else ""
            graph = {
                "schema": GRAPH_SCHEMA,
                "id": f"relay_{source.stem}",
                "title": f"{args.model} x{args.scale}: {source.name}",
                "revision": 1,
                "nodes": {
                    "src": {"type": "input.load_video", "version": 1, "xy": [40, 120], "params": {"file": str(source)}, "inputs": {}},
                    "upscale": {
                        "type": node_type,
                        "version": 1,
                        "xy": [420, 120],
                        "params": {"scale": args.scale, "detail": args.detail, "budget": args.budget, "gpu_limit": args.limit}
                        if args.model != "SeedVR2"
                        else {"budget": args.budget, "gpu_limit": args.limit},
                        "inputs": {"video": "src.video"},
                    },
                },
                "targets": ["upscale"],
                **({"upstream_mp4_format": upstream.get("format")} if upstream else {}),
            }
            rec = ensure_external_run(source="cli", title=f"{args.model} x{args.scale} {source.name}", slug=f"relay_{source.stem}", graph=graph, targets=["upscale"])
            active_nid = "upscale"
            if rec is not None:
                rec.mark_node("src", status="completed", outputs={"video": {"path": str(source), "name": source.name, "sha256": src_hash}})
                rec.mark_node(active_nid, status="completed", effective={"model": args.model, "scale": args.scale, "detail": args.detail, "budget": args.budget, "gpu_limit": args.limit}, outputs={"video": {"path": str(target), "name": target.name}})
                rec.finish("completed")
        if os.getenv("TELA_FLOW_EMBED_MP4", "1") != "0" and rec is not None:
            payload = build_mp4_payload(rec.run.get("graph") or {}, run=rec.run, output_node=active_nid or "upscale")
            embed_workflow_metadata(staged_mp4, payload, bin_dir=ROOT / "bin")
    except Exception:
        pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("--scale", choices=[2, 4], type=int, required=True)
    parser.add_argument("-o", "--output", type=Path)
    parser.add_argument("--cache", type=Path, default=Path(os.getenv("TELA_CACHE", r"V:\Tela_Cache")))
    parser.add_argument("--model", choices=["RelayVSR", "SeedVR2", "SeedVR2-7B-Sharp"], default="RelayVSR")
    parser.add_argument("--color-fix", choices=["lab", "wavelet", "adain", "off"], default="lab")
    parser.add_argument("--detail", type=float, default=1)
    parser.add_argument("--limit", type=int, default=80)
    parser.add_argument("--budget", default="18gb")
    parser.add_argument("--no-pad-4k1", action="store_true", help="Disable auto tail-clone padding to causal 4k+1 grid.")
    args = parser.parse_args()
    source = args.input.resolve()
    target = (args.output or (Path(os.getenv("TELA_OUTPUT_DIR", r"V:\Tela_Output")) / args.model /
              f"{source.stem}_x{args.scale}.mp4")).resolve()
    if not 0 <= args.detail <= 1 or not 10 <= args.limit <= 100:
        parser.error("Expected detail in [0,1] and GPU limit in [10,100].")
    if target.suffix.lower() != ".mp4" or not source.is_file():
        parser.error("Provide an existing video and an MP4 output path.")
    if target.exists():
        raise FileExistsError(target)
    cfg_path = ROOT / "studio_config.json"
    config = json.loads(cfg_path.read_text(encoding="utf-8-sig")) if cfg_path.is_file() else {}
    models = Path(os.getenv("TELA_MODELS") or config.get("models_dir") or r"V:\Tela_Models")
    if args.model in ("SeedVR2", "SeedVR2-7B-Sharp"):
        if args.scale != 2 or args.detail != 1:
            parser.error("SeedVR2 preset uses --scale 2 without a detail adjustment.")
        folder = Path(r"M:\Models\SEEDVR2")
        if args.model == "SeedVR2-7B-Sharp":
            patch = models / "diffusion_models" / "seedvr2_ema_7b_sharp_fp16.safetensors"
            spec = f"seedvr2-7b-sharp:x2:color-fix={args.color_fix}"
        else:
            patch = models / "diffusion_models" / "seedvr2_3b_int8_convrot.safetensors"
            spec = f"seedvr2-3b:x2:quant=int8:color-fix={args.color_fix}:batch=25:overlap=2"
        vae_local = models / "vae" / "seedvr2_ema_vae_fp16.safetensors"
        vae = vae_local if vae_local.is_file() else (folder / "ema_vae_fp16.safetensors")
    else:
        key = f"relayvsr_x{args.scale}" + ("_lightx2v" if args.scale == 2 else "")
        patch = models / "diffusion_models" / (key + "_int8_convrot.safetensors")
        vae = models / "vae" / f"relayvsr_flash_vae_x{args.scale}_fp32.safetensors"
        spec = f"relayvsr-x{args.scale}:detail={args.detail:g}"
    for file in (patch, vae):
        if not file.is_file():
            raise FileNotFoundError(file)
    target.parent.mkdir(parents=True, exist_ok=True)
    cache = args.cache.resolve()
    cache.mkdir(parents=True, exist_ok=True)

    inherited_duty = (os.getenv("TELA_STUDIO_DUTY_FILE") or "").strip()
    ctrl = None
    if not inherited_duty:
        smi = shutil.which("nvidia-smi")
        ctrl = ThermalController(lambda: temperatures(smi))
        ctrl.start(config.get("gpu_auto_thermal", True))
    try:
        with tempfile.TemporaryDirectory(dir=cache, prefix="relay-") as td:
            work = Path(td)
            env = dict(
                os.environ,
                TELA_MODELS=str(models),
                COMFYUI_MODELS="off",
                TELA_CACHE=str(cache),
                TELA_OUTPUT_DIR=str(target.parent),
                TEMP=td,
                TMP=td,
                TMPDIR=td,
                CUDA_CACHE_PATH=str(cache / "cuda"),
                TELA_OVERWRITE="0",
            )
            if ctrl is not None:
                env.update(ctrl.connect(0, cache) or {})
            output = work / "enhanced.mp4"
            final_staged = work / "final.mp4"
            ffmpeg_bin = ROOT / "bin/ffmpeg.exe"
            ffprobe_bin = ROOT / "bin/ffprobe.exe"
            orig_frames = 0 if args.no_pad_4k1 else _probe_frame_count(source, ffprobe_bin)
            pad_tail = 0 if args.no_pad_4k1 else compute_relay_pad_count(orig_frames)
            upscale_input = source
            if pad_tail > 0:
                padded_input = work / "padded_4k1.mp4"
                subprocess.run(
                    [
                        str(ffmpeg_bin),
                        "-nostdin",
                        "-v",
                        "error",
                        "-y",
                        "-i",
                        str(source),
                        "-vf",
                        f"tpad=stop_mode=clone:stop={pad_tail}",
                        "-an",
                        "-c:v",
                        "libx264",
                        "-crf",
                        "10",
                        "-preset",
                        "fast",
                        "-pix_fmt",
                        "yuv420p",
                        str(padded_input),
                    ],
                    env=env,
                    check=True,
                )
                upscale_input = padded_input
                print(f"[relay] Padded {orig_frames}f -> {orig_frames + pad_tail}f (4k+1 grid); will trim back to {orig_frames}f", flush=True)
            command = [
                ROOT / "bin/tela.exe",
                "render",
                "--models",
                models,
                "-i",
                upscale_input,
                "--upscaler",
                spec,
                "--vram-budget",
                args.budget,
                "--gpu-limit",
                str(args.limit),
                "--seed",
                "24107",
                "--crf",
                "15",
                "-o",
                output,
            ]
            subprocess.run(command, env=env, cwd=ROOT, check=True)
            # Use the original audio track even when a decoder exports silent video, and trim any 4k+1 pad back cleanly.
            mux_cmd = [
                ffmpeg_bin,
                "-nostdin",
                "-v",
                "error",
                "-y",
                "-i",
                output,
                "-i",
                source,
                "-map",
                "0:v:0",
                "-map",
                "1:a:0?",
            ]
            if pad_tail > 0 and orig_frames > 0:
                mux_cmd.extend(["-frames:v", str(orig_frames), "-c:v", "libx264", "-crf", "15", "-preset", "fast", "-pix_fmt", "yuv420p"])
            else:
                mux_cmd.extend(["-c:v", "copy"])
            mux_cmd.extend(["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", final_staged])
            subprocess.run(mux_cmd, env=env, check=True)
            _maybe_record_and_stamp(source, final_staged, target, args)
            publish_video(final_staged, target)
            print(target)
    finally:
        if ctrl is not None:
            ctrl.close()


if __name__ == "__main__":
    main()
