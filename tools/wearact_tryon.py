"""Production single-GPU RTX 4090 (24 GB) CLI for WearAct-480p virtual garment try-on.

Encodes the UMT5-XXL prompt on GPU first (10.6 GiB) and frees T5 before moving
CausalWan22 (9.3 GiB) + Wan2.2_VAE (2.6 GiB) onto CUDA, avoiding the 22.5 GiB
all-resident OOM of WearAct's stock inference/main.py.

Verified on Dead Heat 15s (362f @ 640x480, 24fps): stream=58.8s (6.16 fps),
peak_alloc=16.22 GiB, peak_reserved=18.11 GiB. Keeps original AAC without `-shortest`.
"""

from __future__ import annotations

import argparse
import gc
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any

DEFAULT_TEMP_DIR = Path(r"V:\Tela_Cache\tmp")
DEFAULT_WEARACT_ROOT = Path(r"V:\WearAct")
DEFAULT_WEIGHTS_DIR = DEFAULT_WEARACT_ROOT / "weights"
DEFAULT_BASE_MODEL = DEFAULT_WEIGHTS_DIR / "Wan2.2-TI2V-5B"
DEFAULT_CHECKPOINT = DEFAULT_WEIGHTS_DIR / "WearAct-480p" / "model.safetensors"
DEFAULT_FFMPEG = Path(__file__).resolve().parents[1] / "bin" / "ffmpeg.exe"
DEFAULT_FFPROBE = Path(__file__).resolve().parents[1] / "bin" / "ffprobe.exe"


def _ensure_temp_dir() -> None:
    DEFAULT_TEMP_DIR.mkdir(parents=True, exist_ok=True)
    for k in ("TEMP", "TMP", "TMPDIR"):
        os.environ[k] = str(DEFAULT_TEMP_DIR)


def check_wearact_health(
    wearact_root: Path = DEFAULT_WEARACT_ROOT,
    base_model: Path = DEFAULT_BASE_MODEL,
    checkpoint: Path = DEFAULT_CHECKPOINT,
) -> dict[str, Any]:
    missing: list[str] = []
    if not (wearact_root / "inference" / "pipeline_wan.py").is_file():
        missing.append(str(wearact_root / "inference" / "pipeline_wan.py"))
    for rel in ("Wan2.2_VAE.pth", "models_t5_umt5-xxl-enc-bf16.pth", "google/umt5-xxl/spiece.model"):
        p = base_model / rel
        if not p.is_file():
            missing.append(str(p))
    if not checkpoint.is_file():
        missing.append(str(checkpoint))
    return {"ok": not missing, "missing": missing, "root": str(wearact_root), "checkpoint": str(checkpoint)}


def _probe_has_audio(ffprobe: Path, media_path: Path) -> bool:
    if not ffprobe.is_file():
        return False
    proc = subprocess.run(
        [str(ffprobe), "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(media_path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    return bool(proc.stdout.strip())


def _mux_audio_no_shortest(ffmpeg: Path, video_mp4: Path, audio_src: Path, out_mp4: Path) -> None:
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        str(ffmpeg), "-y", "-nostdin", "-v", "error",
        "-i", str(video_mp4), "-i", str(audio_src),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-c:a", "copy", "-movflags", "+faststart",
        str(out_mp4),
    ], check=True)


def _format_preflight(args: argparse.Namespace, frames: int, fps: float, src_w: int, src_h: int, tw: int, th: int, prompt: str) -> str:
    return "\n".join([
        "========== PRE-FLIGHT SUMMARY (WearAct-480p Try-On) ==========",
        f"  Model: Wan2.2-TI2V-5B + {Path(args.checkpoint).name} (BF16, T5 offload)",
        "  Schedule: Chunk 0 = 4 steps, subsequent chunks = 2 steps (causal rolling KV, PyTorch SDPA)",
        f"  Input: {Path(args.input_video).name} ({src_w}x{src_h}, {frames}f @ {fps:.3f} fps) -> {tw}x{th}",
        f"  Garment ref: {Path(args.reference_image).name} | seed={args.seed}",
        f"  Audio: {'copy original (no -shortest)' if args.keep_audio else 'off'}",
        f"  Prompt: {prompt[:180]}{'...' if len(prompt) > 180 else ''}",
        "==============================================================",
    ])


def main(argv: list[str] | None = None) -> int:
    _ensure_temp_dir()
    ap = argparse.ArgumentParser(description="WearAct-480p single-GPU virtual garment try-on CLI.")
    ap.add_argument("--wearact-root", type=Path, default=DEFAULT_WEARACT_ROOT)
    ap.add_argument("--model-path", type=Path, default=DEFAULT_BASE_MODEL)
    ap.add_argument("--checkpoint", type=Path, default=DEFAULT_CHECKPOINT)
    ap.add_argument("--input-video", type=Path, required=True)
    ap.add_argument("--reference-image", type=Path, required=True)
    ap.add_argument("--prompt", default="", help="Try-on instruction referencing [image1].")
    ap.add_argument("--prompt-file", type=Path, default=None)
    ap.add_argument("--output-video", type=Path, required=True)
    ap.add_argument("--compare-video", type=Path, default=None, help="Optional [Source | Garment | WearAct] MP4.")
    ap.add_argument("--report-json", type=Path, default=None)
    ap.add_argument("--height", type=int, default=0, help="0 = auto nearest 480p bucket (multiples of 32).")
    ap.add_argument("--width", type=int, default=0, help="0 = auto nearest 480p bucket (multiples of 32).")
    ap.add_argument("--max-frames", type=int, default=0)
    ap.add_argument("--seed", type=int, default=202622)
    ap.add_argument("--device", default="cuda:0")
    ap.add_argument("--no-audio", dest="keep_audio", action="store_false")
    ap.add_argument("--ffmpeg", type=Path, default=DEFAULT_FFMPEG)
    ap.add_argument("--ffprobe", type=Path, default=DEFAULT_FFPROBE)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    prompt = args.prompt.strip()
    if args.prompt_file is not None:
        prompt = args.prompt_file.read_text(encoding="utf-8").strip()
    if not prompt:
        prompt = "Replace the person's outfit with the garment shown in [image1], preserving the person's face, hair, hands, motion, held objects, lighting, and camera cuts unchanged."
    if "[image1]" not in prompt:
        prompt = f"{prompt} Use the garment in [image1]."

    health = check_wearact_health(args.wearact_root, args.model_path, args.checkpoint)
    if args.dry_run:
        print(json.dumps({
            "health": health,
            "input_video": str(args.input_video),
            "reference_image": str(args.reference_image),
            "output_video": str(args.output_video),
            "compare_video": str(args.compare_video) if args.compare_video else "",
            "width": args.width or "auto",
            "height": args.height or "auto",
            "seed": args.seed,
            "prompt": prompt,
        }, indent=2, ensure_ascii=False))
        return 0 if health["ok"] else 1
    if not health["ok"]:
        raise FileNotFoundError("WearAct assets missing: " + ", ".join(health["missing"]))

    sys.path.insert(0, str(args.wearact_root / "inference"))
    import cv2
    import imageio
    import numpy as np
    from PIL import Image
    import torch
    from pipeline_wan import WanVideoEditPipeline, resolve_480p_bucket

    t_all = time.perf_counter()
    cap = cv2.VideoCapture(str(args.input_video))
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 24.0)
    frames_list: list[np.ndarray] = []
    limit = int(args.max_frames) if int(args.max_frames) > 0 else 0
    try:
        while True:
            ok, fr = cap.read()
            if not ok:
                break
            frames_list.append(cv2.cvtColor(fr, cv2.COLOR_BGR2RGB))
            if limit and len(frames_list) >= limit:
                break
    finally:
        cap.release()
    if not frames_list:
        raise ValueError(f"Could not decode video: {args.input_video}")
    video = np.stack(frames_list)
    src_h, src_w = video.shape[1], video.shape[2]
    if args.width > 0 and args.height > 0:
        th, tw = (int(args.height) + 31) // 32 * 32, (int(args.width) + 31) // 32 * 32
    else:
        th, tw, _ = resolve_480p_bucket(src_h, src_w)

    print(_format_preflight(args, len(video), fps, src_w, src_h, tw, th, prompt), flush=True)

    has_audio = args.keep_audio and _probe_has_audio(args.ffprobe, args.input_video)
    out_path = args.output_video
    out_path.parent.mkdir(parents=True, exist_ok=True)
    raw_path = out_path.with_name(out_path.stem + "_raw.mp4") if has_audio else out_path

    def _writer(p: Path):
        p.parent.mkdir(parents=True, exist_ok=True)
        return imageio.get_writer(
            str(p), fps=fps, codec="libx264", pixelformat="yuv420p", quality=None,
            ffmpeg_params=["-crf", "18", "-movflags", "+faststart"], macro_block_size=1,
        )

    ref_img = Image.open(args.reference_image).convert("RGB")
    dev = torch.device(args.device)
    torch.cuda.set_device(dev)
    torch.cuda.reset_peak_memory_stats(dev)

    t0 = time.perf_counter()
    pipe = WanVideoEditPipeline.from_pretrained(
        args.model_path, checkpoint=args.checkpoint, torch_dtype=torch.bfloat16, allow_legacy_checkpoint=True,
    )
    t_load = time.perf_counter() - t0
    print(f"[wearact] CPU load finished in {t_load:.1f}s", flush=True)

    t1 = time.perf_counter()
    pipe.text_encoder.to(dev)
    with torch.inference_mode():
        t5_out = pipe.text_encoder(text_prompts=[prompt])
        prompt_embeds = t5_out["prompt_embeds"].detach().to(device=dev, dtype=torch.bfloat16).contiguous()
    del t5_out
    pipe.text_encoder.to("cpu")
    del pipe.text_encoder
    gc.collect()
    torch.cuda.empty_cache()
    pipe.text_encoder = lambda text_prompts: {"prompt_embeds": prompt_embeds}
    t_enc = time.perf_counter() - t1
    print(f"[wearact] T5 encoded and freed in {t_enc:.1f}s", flush=True)

    t2 = time.perf_counter()
    pipe.transformer.to(dev)
    pipe.vae.to(dev)
    torch.cuda.synchronize(dev)
    mem_loaded_gb = torch.cuda.memory_allocated(dev) / (1024 ** 3)
    print(f"[wearact] DiT+VAE on GPU in {time.perf_counter() - t2:.1f}s (alloc={mem_loaded_gb:.2f} GiB)", flush=True)

    out_writer = _writer(raw_path)
    cmp_writer = _writer(args.compare_video) if args.compare_video else None
    chunk_stats: list[dict[str, Any]] = []
    total_frames = 0
    t_gen0 = time.perf_counter()
    try:
        for chunk in pipe.stream(prompt, video, ref_img, height=th, width=tw, seed=int(args.seed)):
            gen_u8 = np.clip(np.round(chunk.frames * 255.0), 0, 255).astype(np.uint8)
            n = len(gen_u8)
            total_frames += n
            chunk_stats.append({
                "chunk": chunk.chunk_index,
                "frames": [chunk.frame_start, chunk.frame_end - 1],
                "steps": chunk.num_steps,
                "enc_ms": round(chunk.encode_ms, 1),
                "den_ms": round(chunk.denoise_ms, 1),
                "dec_ms": round(chunk.decode_ms, 1),
                "total_ms": round(chunk.total_ms, 1),
            })
            if chunk.chunk_index == 0 or (chunk.chunk_index + 1) % 5 == 0 or chunk.chunk_index + 1 == chunk.total_chunks:
                print(
                    f"  [Chunk {chunk.chunk_index + 1:02d}/{chunk.total_chunks:02d} | f{chunk.frame_start:03d}-{chunk.frame_end - 1:03d} | "
                    f"{chunk.num_steps}st] enc={chunk.encode_ms:.0f}ms den={chunk.denoise_ms:.0f}ms dec={chunk.decode_ms:.0f}ms tot={chunk.total_ms:.0f}ms",
                    flush=True,
                )
            for i in range(n):
                out_writer.append_data(gen_u8[i])
                if cmp_writer is not None:
                    cmp_writer.append_data(np.concatenate([chunk.source_frames[i], chunk.reference_canvas, gen_u8[i]], axis=1))
    finally:
        out_writer.close()
        if cmp_writer is not None:
            cmp_writer.close()

    t_gen = time.perf_counter() - t_gen0
    peak_gb = torch.cuda.max_memory_allocated(dev) / (1024 ** 3)
    peak_res_gb = torch.cuda.max_memory_reserved(dev) / (1024 ** 3)
    if has_audio:
        _mux_audio_no_shortest(args.ffmpeg, raw_path, args.input_video, out_path)
    t_total = time.perf_counter() - t_all
    report = {
        "engine": "wearact_480p",
        "input_video": str(args.input_video),
        "reference_image": str(args.reference_image),
        "output_video": str(out_path),
        "compare_video": str(args.compare_video) if args.compare_video else "",
        "width": tw,
        "height": th,
        "fps": fps,
        "frames": total_frames,
        "seed": int(args.seed),
        "load_s": round(t_load, 2),
        "t5_encode_s": round(t_enc, 2),
        "stream_gen_s": round(t_gen, 2),
        "effective_fps": round(total_frames / max(t_gen, 1e-6), 3),
        "total_s": round(t_total, 2),
        "weights_on_gpu_gib": round(mem_loaded_gb, 2),
        "peak_alloc_gib": round(peak_gb, 2),
        "peak_reserved_gib": round(peak_res_gb, 2),
        "prompt": prompt,
        "chunks": chunk_stats,
    }
    rep_path = args.report_json or out_path.with_suffix(".report.json")
    rep_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        f"[wearact] DONE {total_frames}f in stream={t_gen:.1f}s ({report['effective_fps']:.2f} fps), "
        f"total={t_total:.1f}s, peak_alloc={peak_gb:.2f} GiB -> {out_path}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
