"""Alex240z "ComfyUI-H3-ReTime" (per-frame 1-1-1-1) runner using isolated bin_retime/tela_retime.exe.

No ComfyUI. Specification (code NOT imported/run): ComfyUI-H3-ReTime @ ce5fe07
  - `nodes.py`: per-frame 1-latent-per-pixel-frame encode/decode, RoPE spacing = 5/3 * 1.0,
    autoregressive rolling windows (default commit=4, before=2, after=2, preserve_first=true,
    pad_start=true, pad_end=true, lead/tail denoise=0.0, commit=1.0, vary_seed=true, freeze_audio=true).
  - `H3-Re-Time-WF.json`: `author_pika` uses `pika_h3_flex_fl2va_v1_bf16.safetensors @ 1.0:branch`
    + `H3-Re-Time-v1.safetensors @ 1.0:branch`, `Pika Sigmas` + `SplitSigmasDenoise(0.6)` ->
    4 eff steps `[0.923077, 0.8, 0.571429, 0.333333, 0.0]`, sampler=lcm, shift 12/3.
    Non-lightning fallback uses base FL2VA INT8 + H3-Re-Time-v1:1.0:branch (20-step simple/flow, denoise=0.6).
  - Single-frame VAE: `minimax_h3_t1_image_vae_step1597.safetensors` (FP16 encoder) +
    `ostris_h3_image_vae_fp16.safetensors` (FP16 MiniMaxH3ImageVAE decoder, matching WF [165]).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT_PORT = Path(__file__).resolve().parent
if str(ROOT_PORT) not in sys.path:
    sys.path.insert(0, str(ROOT_PORT))
import common  # noqa: E402

RETIME_EXE = common.ROOT / "bin_retime" / "tela_retime.exe"
RETIME_LORA = Path(r"V:\Tela_Models\temporal_desmear\weights\H3-Re-Time-v1.safetensors")
PIKA_FL2VA_LORA = Path(r"V:\Tela_Models\loras\pika_h3_flex_fl2va_v1_bf16.safetensors")
T1_IMAGE_VAE = Path(r"M:\Models\vae\H3\01_One_Frame_Vae\minimax_h3_t1_image_vae_step1597.safetensors")
T1_IMAGE_VAE_INT8 = Path(r"V:\Tela_Models\temporal_desmear\weights\minimax_h3_t1_image_vae_step1597_int8_convrot.safetensors")
IMAGE_VAE_DEC = Path(r"V:\Tela_Models\vae\ostris_h3_image_vae_fp16.safetensors")

PIKA_SIGMAS = (1.0, 0.972973, 0.923077, 0.8, 0.571429, 0.333333, 0.0)


def split_sigmas_denoise(sigmas: tuple[float, ...] | list[float], denoise: float) -> list[float]:
    """Exact ComfyUI SplitSigmasDenoise(sigmas, denoise).low_sigmas (round, pre-computed so tela keeps exact knots)."""
    total_steps = len(sigmas) - 1
    if total_steps <= 0 or denoise <= 0.0:
        return [float(sigmas[-1])]
    if denoise >= 1.0:
        return [float(s) for s in sigmas]
    new_steps = max(1, round(total_steps * denoise))
    return [float(s) for s in sigmas[-(new_steps + 1):]]


def simple_flow_sigmas(steps: int, shift: float) -> list[float]:
    """BasicScheduler('simple', steps) with discrete flow shift, matching ComfyUI."""
    out = []
    for i in range(steps):
        t = (steps - i) / float(steps)
        out.append(shift * t / (1.0 + (shift - 1.0) * t))
    out.append(0.0)
    return out


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_cmd(args, out: Path, pass1_wav: Path, retime_raw: Path, n_frames: int, knots: list[float]) -> list[str]:
    retime_spec = f"{args.commit},{args.before},{args.after}:preserve_first={1 if args.preserve_first else 0}:freeze_audio=1"
    loras = []
    if args.preset == "author_pika":
        loras.append(f"{args.pika_lora}:1.0:branch")
    loras.append(f"{args.lora}:1.0:branch")
    if args.extra_lora:
        loras.append(args.extra_lora)
    knots_str = ",".join(f"{s:.6f}" for s in knots)
    cmd = [
        str(args.exe), "render",
        "--models", str(common.MODELS),
        "--video-vae", str(args.t1_vae),
        "--video-vae-decode", str(args.video_vae_decode),
        *([] if str(args.image_vae).lower() == "off" else ["--image-vae", str(args.image_vae)]),
        "--audio-vae", str(common.AUDIO_VAE),
        "--checkpoint", str(common.CHECKPOINT),
        "--text-encoder", str(common.TEXT_ENCODER),
        "--quant", "dit=int8",
        "--quant", "text=int8",
        "--quant", "vae-video-dec=int8:bf16",
        "--quant", "vae-video-enc=fp16",
        "--device", "0",
    ]
    for l in loras:
        cmd += ["--lora", l]
    cmd += [
        "--canvas", str(args.video),
        "--size", f"{args.width}x{args.height}",
        "--frames", str(n_frames),
        "--retime", retime_spec,
        "--time-span", "frame",
        "--sampler", args.sampler,
        "--knots", knots_str,
        "--denoise", "1.0",  # Pre-split in Python so tela inpaint::denoise_sigmas does NOT overwrite --knots!
        "--shift", args.shift,
        "--cfg", "1.0",
        "--spark", "off",
        "--audio", str(pass1_wav),
        "--ref-tokens", "full",
        *common.ref_args(args.ref, args.width, args.height, args.ref_image_size),
        "--crf", "0",
        "--pix-fmt", "yuv444p",
        "--seed", str(args.seed),
        "--prompt", "@" + str(args.prompt),
        "-o", str(retime_raw),
    ]
    return cmd


def main() -> None:
    ap = argparse.ArgumentParser(description="Alex240z H3-ReTime runner via bin_retime/tela_retime.exe.")
    ap.add_argument("--video", required=True, type=Path)
    ap.add_argument("--prompt", required=True, type=Path)
    ap.add_argument("--ref", action="append", type=Path, default=[])
    ap.add_argument("--width", type=int, required=True)
    ap.add_argument("--height", type=int, required=True)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--preset", choices=("author_pika", "non_lightning"), default="author_pika")
    ap.add_argument("--exe", type=Path, default=RETIME_EXE)
    ap.add_argument("--lora", type=Path, default=RETIME_LORA)
    ap.add_argument("--pika-lora", type=Path, default=PIKA_FL2VA_LORA)
    ap.add_argument("--t1-vae", type=Path, default=T1_IMAGE_VAE)
    ap.add_argument("--video-vae-decode", type=Path, default=common.VIDEO_VAE_DECODE)
    ap.add_argument("--image-vae", default=str(IMAGE_VAE_DEC), help="Path to ostris MiniMaxH3ImageVAE fp16 decoder, or 'off' to use --video-vae-decode.")
    ap.add_argument("--ref-image-size", default="comfy_max")
    ap.add_argument("--extra-lora", default="", help="Optional extra LoRA spec (path:strength:mode).")
    ap.add_argument("--commit", type=int, default=4)
    ap.add_argument("--before", type=int, default=2)
    ap.add_argument("--after", type=int, default=2)
    ap.add_argument("--preserve-first", type=int, default=1)
    ap.add_argument("--sampler", default="lcm")
    ap.add_argument("--steps", type=int, default=20, help="Base total steps for non_lightning preset.")
    ap.add_argument("--denoise", type=float, default=0.6, help="SplitSigmasDenoise ratio (WF default=0.6).")
    ap.add_argument("--shift", default="12/3")
    ap.add_argument("--frames", type=int, default=0, help="0 = full video length.")
    ap.add_argument("--seed", type=int, default=24124)
    ap.add_argument("--post-mode", choices=("flow_bilateral", "vae_roundtrip", "raw"), default="flow_bilateral")
    ap.add_argument("--skip-roundtrip", action="store_true", help="Skip 3D Video-VAE roundtrip encode/decode.")
    ap.add_argument("--skip-stabilize", action="store_true", help="Skip H3TemporalStabilizer flow_bilateral.")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    w, h, n_src = common.video_info(args.video)
    assert (w, h) == (args.width, args.height), f"Video {w}x{h} != {args.width}x{args.height}"
    n_frames = n_src if args.frames <= 0 else min(args.frames, n_src)

    shift_v = float(args.shift.split("/")[0])
    if args.preset == "author_pika":
        base_sigmas = list(PIKA_SIGMAS)
    else:
        base_sigmas = simple_flow_sigmas(args.steps, shift_v)
    knots = split_sigmas_denoise(base_sigmas, args.denoise)

    pass1_wav = out / "pass1_audio.wav"
    retime_raw = out / "retime_raw.mp4"
    lat_dump = out / "retime_latent.safetensors"
    cmd = build_cmd(args, out, pass1_wav, retime_raw, n_frames, knots)

    n_chunks = len(range(1 if args.preserve_first else 0, n_frames, args.commit))
    print(f"[retime] preset={args.preset} {n_frames}f {w}x{h}, {n_chunks} rolling chunks (commit={args.commit}, before={args.before}, after={args.after}), "
          f"sampler={args.sampler}, knots={[round(s,6) for s in knots]} ({len(knots)-1} eff steps), shift={args.shift}, img_vae={args.image_vae}")
    if args.dry_run:
        print("[retime] DRY-RUN cmd:\n  " + " ".join(cmd))
        return

    t_total = time.perf_counter()
    common.extract_audio(args.video, pass1_wav)
    run_env = common.env()
    run_env["TELA_RETIME_SAVE_LATENT"] = str(lat_dump)
    rt_lat = out / "retime_roundtrip_latent.safetensors"
    do_roundtrip = (not args.skip_roundtrip) and n_frames >= 5 and (n_frames == 5 or (n_frames - 5) % 17 == 0)
    if do_roundtrip:
        run_env["TELA_RETIME_ROUNDTRIP_VAE"] = str(common.VIDEO_VAE)
        run_env["TELA_RETIME_SAVE_ROUNDTRIP_LATENT"] = str(rt_lat)
    elif not args.skip_roundtrip:
        print(f"[retime] NOTE: skipping 3D Video-VAE roundtrip encode for non-17k+5 length {n_frames}f")

    t0 = time.perf_counter()
    proc = subprocess.run(cmd, env=run_env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    dt = time.perf_counter() - t0
    log = out / "retime.tela.log"
    log.write_text(" ".join(cmd) + "\n\n" + proc.stdout + "\n" + proc.stderr, encoding="utf-8")
    if proc.returncode:
        raise RuntimeError(f"tela_retime failed ({proc.returncode}), see {log}")

    stages = {"tela_retime_s": round(dt, 3)}
    final_raw = out / "final_raw_perframe.mp4"
    common.mux(retime_raw, pass1_wav, final_raw, n_frames)
    outputs = {"raw_perframe": final_raw}

    if not args.skip_stabilize:
        t_st = time.perf_counter()
        stab_lossless = out / "retime_stabilized_lossless.mp4"
        common.run([
            r"C:\Python310\python.exe", "-B", str(ROOT_PORT / "stabilize_retime.py"),
            "--in", str(retime_raw), "--out", str(stab_lossless),
        ])
        final_stab = out / "final_flow_bilateral.mp4"
        common.mux(stab_lossless, pass1_wav, final_stab, n_frames)
        stages["stabilize_s"] = round(time.perf_counter() - t_st, 3)
        outputs["flow_bilateral"] = final_stab

    if do_roundtrip and rt_lat.is_file():
        t_rt = time.perf_counter()
        from safetensors.torch import load_file, save_file
        rt_tensors = load_file(str(rt_lat))
        v_rt = rt_tensors["video"].float()
        if v_rt.ndim == 5 and v_rt.shape[0] == 1:
            v_rt = v_rt[0]
        save_file({"video": v_rt.contiguous()}, str(rt_lat), metadata={"family": "h3", "fps": "24"})
        rt_lossless = out / "retime_roundtrip_lossless.mp4"
        dec_cmd = [
            str(common.BIN / "tela.exe"), "decode", str(rt_lat),
            "--models", str(common.MODELS),
            "--video-vae-decode", str(common.VIDEO_VAE_DECODE),
            "--device", "0",
            "--quant", "vae-video-dec=int8:bf16",
            "--crf", "0", "--pix-fmt", "yuv444p",
            "-o", str(rt_lossless),
        ]
        dproc = subprocess.run(dec_cmd, env=common.env(), capture_output=True, text=True, encoding="utf-8", errors="replace")
        (out / "retime_roundtrip_decode.log").write_text(
            " ".join(dec_cmd) + "\n\n" + dproc.stdout + "\n" + dproc.stderr, encoding="utf-8"
        )
        if dproc.returncode:
            raise RuntimeError(f"tela decode roundtrip failed ({dproc.returncode}), see {out / 'retime_roundtrip_decode.log'}")
        final_rt = out / "final_vae_roundtrip.mp4"
        common.mux(rt_lossless, pass1_wav, final_rt, n_frames)
        stages["vae_roundtrip_s"] = round(time.perf_counter() - t_rt, 3)
        outputs["vae_roundtrip"] = final_rt

    pick_key = args.post_mode if args.post_mode in outputs else "raw_perframe"
    shutil.copy2(outputs[pick_key], out / "final.mp4")
    stages["total_s"] = round(time.perf_counter() - t_total, 3)
    perf = [l for l in (proc.stderr + proc.stdout).splitlines() if l.startswith("[tela:perf") or l.startswith("retime")]
    meta = {
        "method": "alex240z_retime",
        "preset": args.preset,
        "post_mode": pick_key,
        "license": "ComfyUI-H3-ReTime MIT (code); H3-Re-Time-v1 LoRA per HF repo terms; Pika-H3-Flex per MiniMax H3 license",
        "orig_frames": n_frames,
        "size": [w, h],
        "commit": args.commit,
        "before": args.before,
        "after": args.after,
        "preserve_first": bool(args.preserve_first),
        "chunks": n_chunks,
        "sampler": args.sampler,
        "knots": [round(s, 6) for s in knots],
        "eff_steps": len(knots) - 1,
        "denoise": args.denoise,
        "shift": args.shift,
        "ref_image_size": args.ref_image_size,
        "seed": args.seed,
        "exe": str(args.exe),
        "lora": str(args.lora),
        "pika_lora": str(args.pika_lora) if args.preset == "author_pika" else None,
        "t1_vae": str(args.t1_vae),
        "video_vae_decode": str(args.video_vae_decode),
        "image_vae": str(args.image_vae),
        "stages": stages,
        "outputs": {k: str(v) for k, v in outputs.items()},
        "tela_cmd": cmd,
        "tela_perf": perf[-40:],
        "sha256": {
            "video": sha256_file(args.video),
            "lora": sha256_file(args.lora),
            "t1_vae": sha256_file(args.t1_vae),
            "final": sha256_file(out / "final.mp4"),
        },
        "deviations": [
            "Uses native C++ port in isolated bin_retime/tela_retime.exe (no ComfyUI).",
            "SplitSigmasDenoise(round) computed in Python and passed as --knots with --denoise 1.0 (avoids tela inpaint::denoise_sigmas overwriting custom knots).",
            "Primary final.mp4 uses H3TemporalStabilizer flow_bilateral; final_raw_perframe.mp4 and final_vae_roundtrip.mp4 saved alongside for ablation.",
        ],
    }
    common.write_run_json(out / "run.json", meta)
    print(f"[retime] DONE -> {out / 'final.mp4'} ({meta['stages']})")


if __name__ == "__main__":
    main()
