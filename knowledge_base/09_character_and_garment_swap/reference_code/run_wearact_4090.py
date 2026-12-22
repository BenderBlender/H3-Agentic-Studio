"""Single-GPU 24GB RTX 4090 runner for WearAct-480p with T5 VRAM offload.

Encodes the text prompt on GPU (10.6 GiB) FIRST, releases T5 completely,
then loads CausalWan22 (9.3 GiB) + Wan2.2_VAE (2.6 GiB) = ~11.9 GiB weights,
avoiding the 22.5 GiB all-resident OOM in WearAct's stock inference/main.py.
"""
from __future__ import annotations

import argparse
import gc
import json
import os
import subprocess
import sys
import time
from pathlib import Path

for _k in ("TEMP", "TMP", "TMPDIR"):
    os.environ[_k] = r"V:\Tela_Cache\tmp"

WEARACT_ROOT = Path(r"V:\WearAct")
sys.path.insert(0, str(WEARACT_ROOT / "inference"))

import cv2  # noqa: E402
import imageio  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
import torch  # noqa: E402

from pipeline_wan import WanVideoEditPipeline  # noqa: E402


def read_video_rgb(path: Path, max_frames: int | None = None) -> tuple[np.ndarray, float]:
    cap = cv2.VideoCapture(str(path))
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 24.0)
    frames: list[np.ndarray] = []
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            frames.append(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            if max_frames is not None and len(frames) >= max_frames:
                break
    finally:
        cap.release()
    if not frames:
        raise ValueError(f"Could not decode video: {path}")
    return np.stack(frames), fps


def open_writer(path: Path, fps: float):
    path.parent.mkdir(parents=True, exist_ok=True)
    return imageio.get_writer(
        str(path),
        fps=fps,
        codec="libx264",
        pixelformat="yuv420p",
        quality=None,
        ffmpeg_params=["-crf", "18", "-movflags", "+faststart"],
        macro_block_size=1,
    )


def mux_audio(ffmpeg_exe: Path, video_mp4: Path, audio_src_mp4: Path, out_mp4: Path) -> None:
    subprocess.run([
        str(ffmpeg_exe), "-y", "-nostdin", "-v", "error",
        "-i", str(video_mp4), "-i", str(audio_src_mp4),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-c:a", "copy", "-movflags", "+faststart",
        str(out_mp4),
    ], check=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-path", default=r"V:\WearAct\weights\Wan2.2-TI2V-5B")
    ap.add_argument("--checkpoint", default=r"V:\WearAct\weights\WearAct-480p\model.safetensors")
    ap.add_argument("--input-video", required=True)
    ap.add_argument("--reference-image", required=True)
    ap.add_argument("--prompt-file", required=True)
    ap.add_argument("--output-video", required=True)
    ap.add_argument("--compare-video", default=None)
    ap.add_argument("--report-json", default=None)
    ap.add_argument("--audio-source", default=None)
    ap.add_argument("--ffmpeg", default=r"M:\Neyrosety\Tela_MiniMax-H3\bin\ffmpeg.exe")
    ap.add_argument("--height", type=int, default=480)
    ap.add_argument("--width", type=int, default=640)
    ap.add_argument("--max-frames", type=int, default=None)
    ap.add_argument("--seed", type=int, default=202622)
    ap.add_argument("--device", default="cuda:0")
    args = ap.parse_args()

    t_all = time.perf_counter()
    prompt = Path(args.prompt_file).read_text(encoding="utf-8").strip()
    in_path = Path(args.input_video)
    ref_path = Path(args.reference_image)
    out_path = Path(args.output_video)
    raw_path = out_path.with_name(out_path.stem + "_raw.mp4") if args.audio_source else out_path

    video, fps = read_video_rgb(in_path, max_frames=args.max_frames)
    ref_img = Image.open(ref_path).convert("RGB")
    print(f"[wearact] Loaded {len(video)} frames @ {fps:.3f} fps ({video.shape[2]}x{video.shape[1]}) -> target {args.width}x{args.height}", flush=True)

    dev = torch.device(args.device)
    torch.cuda.set_device(dev)
    torch.cuda.reset_peak_memory_stats(dev)

    t0 = time.perf_counter()
    pipe = WanVideoEditPipeline.from_pretrained(
        args.model_path,
        checkpoint=args.checkpoint,
        torch_dtype=torch.bfloat16,
        allow_legacy_checkpoint=True,
    )
    t_load = time.perf_counter() - t0
    print(f"[wearact] CPU load finished in {t_load:.1f}s", flush=True)

    # Offload trick: encode T5 prompt on GPU first, then drop T5 before moving DiT+VAE to GPU.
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
    print(f"[wearact] T5 encoded ({tuple(prompt_embeds.shape)}) and freed in {t_enc:.1f}s", flush=True)

    t2 = time.perf_counter()
    pipe.transformer.to(dev)
    pipe.vae.to(dev)
    torch.cuda.synchronize(dev)
    mem_loaded_gb = torch.cuda.memory_allocated(dev) / (1024 ** 3)
    print(f"[wearact] DiT+VAE on GPU in {time.perf_counter()-t2:.1f}s (alloc={mem_loaded_gb:.2f} GiB)", flush=True)

    out_writer = open_writer(raw_path, fps)
    cmp_writer = open_writer(Path(args.compare_video), fps) if args.compare_video else None

    chunk_stats = []
    total_frames = 0
    t_gen0 = time.perf_counter()
    try:
        for chunk in pipe.stream(
            prompt,
            video,
            ref_img,
            height=args.height,
            width=args.width,
            seed=args.seed,
        ):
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

    if args.audio_source:
        mux_audio(Path(args.ffmpeg), raw_path, Path(args.audio_source), out_path)

    t_total = time.perf_counter() - t_all
    report = {
        "input_video": str(in_path),
        "reference_image": str(ref_path),
        "prompt": prompt,
        "output_video": str(out_path),
        "compare_video": args.compare_video,
        "width": args.width,
        "height": args.height,
        "fps": fps,
        "frames": total_frames,
        "seed": args.seed,
        "load_s": round(t_load, 2),
        "t5_encode_s": round(t_enc, 2),
        "stream_gen_s": round(t_gen, 2),
        "effective_fps": round(total_frames / max(t_gen, 1e-6), 3),
        "total_s": round(t_total, 2),
        "weights_on_gpu_gib": round(mem_loaded_gb, 2),
        "peak_alloc_gib": round(peak_gb, 2),
        "peak_reserved_gib": round(peak_res_gb, 2),
        "chunks": chunk_stats,
    }
    if args.report_json:
        Path(args.report_json).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        f"[wearact] DONE {total_frames}f in stream={t_gen:.1f}s ({report['effective_fps']:.2f} fps), "
        f"total={t_total:.1f}s, peak_alloc={peak_gb:.2f} GiB, peak_res={peak_res_gb:.2f} GiB -> {out_path}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
