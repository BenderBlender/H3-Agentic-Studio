"""Tela Chrono — fast, spatially masked, commercially clean temporal de-smearer for MiniMax-H3.

Zero ComfyUI. Zero CC BY-NC 4.0 weights. Uses isolated bin_retime/tela_retime.exe (--chrono)
plus H3-VAE-MT FP16 roundtrip decode via bin/tela.exe decode.

Two modes:
  - vargrid: Single-Pass Mixed-Grid VarRoPE (calm 1-4-4-4 slots frozen from draft.safetensors,
             only smeared 4-frame slots unpacked into 1-1-1-1 with exact physical RoPE spans
             sum(span) == N * 5/3 and 1:1 locked audio).
  - burst:   Selective Burst-Only Rolling Windows (groups smeared frames into minimal intervals,
             commit=8/before=2/after=2 with DD Soft 0.2 spatial motion mask inside DiT).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import torch
from safetensors.torch import save_file

ROOT_PORT = Path(__file__).resolve().parent
if str(ROOT_PORT) not in sys.path:
    sys.path.insert(0, str(ROOT_PORT))
import common  # noqa: E402
import chrono_oracle  # noqa: E402
import retime_port  # noqa: E402

PY310 = Path(r"C:\Python310\python.exe")
RETIME_EXE = common.ROOT / "bin_retime" / "tela_retime.exe"
RETIME_LORA = Path(r"V:\Tela_Models\temporal_desmear\weights\H3-Re-Time-v1.safetensors")
PIKA_FL2VA_LORA = Path(r"V:\Tela_Models\loras\pika_h3_flex_fl2va_v1_bf16.safetensors")
LMS_LORA = Path(r"M:\Models\loras\H3_2\03_Alissonerdx_Loras\minimax_h3_lms_v1.0_r64.safetensors")
T1_IMAGE_VAE = Path(r"M:\Models\vae\H3\01_One_Frame_Vae\minimax_h3_t1_image_vae_step1597.safetensors")
IMAGE_VAE_DEC = Path(r"V:\Tela_Models\vae\ostris_h3_image_vae_fp16.safetensors")
VIDEO_VAE_MT = Path(r"V:\Tela_Models\vae\minimax_h3_video_vae_mt_fp16.safetensors")


def capped_ref_args(refs: list[Path], width: int, height: int, mode: str) -> list[str]:
    """Resolve ref megapixels without upscaling small refs (caps oversized refs at 1.5 MP for h3_1_5mp)."""
    raw = common.ref_args(refs, width, height, "comfy_max" if mode == "h3_1_5mp" else mode)
    if mode != "h3_1_5mp":
        return raw
    out: list[str] = []
    for i in range(0, len(raw), 2):
        flag, spec = raw[i], raw[i + 1]
        if spec.endswith("mp") and ":" in spec:
            path_part, mp_part = spec.rsplit(":", 1)
            mp = min(float(mp_part[:-2]), 1.5)
            out += [flag, f"{path_part}:{mp:.9f}mp"]
        else:
            out += [flag, spec]
    return out


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_plan_file(
    mode: str,
    draft_lat: torch.Tensor,
    oracle_npz: Path,
    plan_path: Path,
    n_frames: int,
    commit: int,
    before: int,
    after: int,
    diff_softness: float,
    roundtrip_vae: Path | None,
    roundtrip_out: Path | None,
    spatial_mask_on: bool = True,
) -> dict:
    data = np.load(str(oracle_npz))
    mask_lat = data["mask_lat"][:n_frames].astype(np.float32)
    splice_mask = data["splice_mask"][:n_frames].astype(np.float32)
    active_slots = [int(t) for t in (data["active_slots"] if "active_slots" in data.files else data["active_4f_slots"]).tolist()]
    active_frames = [int(f) for f in data["active_frames"].tolist() if int(f) < n_frames]
    if not spatial_mask_on:
        mask_lat = np.ones_like(mask_lat, dtype=np.float32)
        splice_mask = np.ones_like(splice_mask, dtype=np.float32)

    active_set = set(active_frames)
    # Lock calm frames outside the active burst strictly to original Pass-1 pixels.
    splice_gated = splice_mask.copy()
    for fi in range(n_frames):
        if fi not in active_set:
            splice_gated[fi] = 0.0

    meta = {
        "mode": mode,
        "diff_diffusion": "1" if spatial_mask_on else "0",
        "diff_softness": f"{diff_softness:.3f}",
        "mask_token_align": "1",
    }
    if roundtrip_vae and roundtrip_out:
        meta["roundtrip_vae"] = str(roundtrip_vae)
        meta["roundtrip_out"] = str(roundtrip_out)

    stats: dict = {"mode": mode, "active_slots": active_slots, "active_frames_count": len(active_frames)}
    if mode == "vargrid":
        # Clip draft latent to exact tokens covering n_frames.
        spans = chrono_oracle.token_frame_spans(n_frames)
        t_need = len(spans)
        base_v = draft_lat[:, :t_need].float().contiguous()
        kinds, idxs, slot_spans, sp_mask = chrono_oracle.build_vargrid_plan(active_slots, n_frames, mask_lat)
        if not spatial_mask_on:
            sp_mask[:] = 0.0
            for k in range(len(kinds)):
                if kinds[k] > 0.5:
                    sp_mask[k] = 1.0
        span_sum = float(slot_spans.sum())
        expected = n_frames * (5.0 / 3.0)
        assert abs(span_sum - expected) < 1e-3, f"vargrid span mismatch: {span_sum} vs {expected}"
        tensors = {
            "base_latent": base_v,
            "slot_kind": torch.from_numpy(kinds),
            "slot_index": torch.from_numpy(idxs),
            "slot_span": torch.from_numpy(slot_spans),
            "spatial_mask": torch.from_numpy(sp_mask),
            "splice_mask": torch.from_numpy(splice_gated),
        }
        stats.update(
            t_base=t_need,
            t_mix=int(len(kinds)),
            unpacked_pf=int((kinds > 0.5).sum()),
            span_sum=round(span_sum, 4),
            expected_span=round(expected, 4),
        )
    else:
        win_idxs, win_commit = chrono_oracle.plan_burst_windows(
            active_frames, n_frames, commit=commit, before=before, after=after, preserve_first=True
        )
        assert len(win_idxs) > 0, "No active burst windows found"
        # Ensure splice_gated only modifies frames actually committed by burst windows.
        committed = set()
        for wi in range(len(win_idxs)):
            c_off, c_cnt = int(round(win_commit[wi, 0])), int(round(win_commit[wi, 1]))
            for k in range(c_cnt):
                committed.add(int(round(win_idxs[wi, c_off + k])))
        for fi in range(n_frames):
            if fi not in committed:
                splice_gated[fi] = 0.0
        tensors = {
            "win_idxs": torch.from_numpy(win_idxs),
            "win_commit": torch.from_numpy(win_commit),
            "frame_spatial_mask": torch.from_numpy(mask_lat),
            "splice_mask": torch.from_numpy(splice_gated),
        }
        unique_enc = len({int(round(x)) for x in win_idxs.flatten().tolist()})
        stats.update(
            windows=int(len(win_idxs)),
            w_len=int(win_idxs.shape[1]),
            unique_enc_frames=unique_enc,
            committed_frames=len(committed),
        )

    save_file(tensors, str(plan_path), metadata=meta)
    return stats


def main() -> None:
    ap = argparse.ArgumentParser(description="Tela Chrono fast commercial-clean temporal de-smearer.")
    ap.add_argument("--latent", required=True, type=Path)
    ap.add_argument("--video", required=True, type=Path)
    ap.add_argument("--prompt", required=True, type=Path)
    ap.add_argument("--ref", action="append", type=Path, required=True)
    ap.add_argument("--width", type=int, required=True)
    ap.add_argument("--height", type=int, required=True)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--mode", choices=("vargrid", "burst"), default="burst")
    ap.add_argument("--ref-image-size", default="h3_1_5mp")
    ap.add_argument("--lms-boost", type=float, default=0.0, help="Optional minimax_h3_lms_v1.0_r64 strength (e.g. 0.45).")
    ap.add_argument("--commit", type=int, default=8)
    ap.add_argument("--before", type=int, default=2)
    ap.add_argument("--after", type=int, default=2)
    ap.add_argument("--denoise", type=float, default=0.6)
    ap.add_argument("--sampler", default="lcm")
    ap.add_argument("--shift", default="12/3")
    ap.add_argument("--burst-q", type=float, default=0.55)
    ap.add_argument("--min-burst-frac", type=float, default=0.35)
    ap.add_argument("--max-burst-frac", type=float, default=0.65)
    ap.add_argument("--flow-low", type=float, default=18.0)
    ap.add_argument("--luma-thr", type=float, default=48.0)
    ap.add_argument("--dilate-px", type=int, default=24)
    ap.add_argument("--feather-px", type=int, default=24)
    ap.add_argument("--whip-frac", type=float, default=0.84)
    ap.add_argument("--whip-speed", type=float, default=24.0)
    ap.add_argument("--min-area", type=int, default=400)
    ap.add_argument("--diff-softness", type=float, default=0.2)
    ap.add_argument("--no-spatial-mask", action="store_true")
    ap.add_argument("--skip-mt-roundtrip", action="store_true")
    ap.add_argument("--post-mode", choices=("mt_spliced", "direct_spliced", "mt_full"), default="mt_spliced")
    ap.add_argument("--frames", type=int, default=0)
    ap.add_argument("--seed", type=int, default=24124)
    ap.add_argument("--exe", type=Path, default=RETIME_EXE)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    w, h, n_src = common.video_info(args.video)
    assert (w, h) == (args.width, args.height), f"Video {w}x{h} != {args.width}x{args.height}"
    n_frames = n_src if args.frames <= 0 else min(args.frames, n_src)
    knots = retime_port.split_sigmas_denoise(list(retime_port.PIKA_SIGMAS), args.denoise)
    knots_str = ",".join(f"{s:.6f}" for s in knots)

    loras = [f"{PIKA_FL2VA_LORA}:1.0:branch", f"{RETIME_LORA}:1.0:branch"]
    if args.lms_boost > 0.0:
        loras.append(f"{LMS_LORA}:{args.lms_boost:g}:branch")

    print(
        f"[chrono] PRE-FLIGHT: mode={args.mode} {n_frames}f {w}x{h} | refs={args.ref_image_size} ({len(args.ref)} imgs) "
        f"| loras={len(loras)} (Pika=1.0, ReTime=1.0, LMS={args.lms_boost:g}) | sampler={args.sampler} "
        f"knots={[round(s,6) for s in knots]} shift={args.shift} | spatial_mask={not args.no_spatial_mask} "
        f"dd_soft={args.diff_softness} | post={args.post_mode} | spark=off | codec_opsd=off | commercial=CLEAN"
    )
    if args.dry_run:
        return

    t_total = time.perf_counter()
    stages: dict[str, float] = {}

    t0 = time.perf_counter()
    oracle_npz = out / "oracle.npz"
    common.run([
        PY310, "-B", ROOT_PORT / "chrono_oracle.py", "analyze",
        "--video", args.video, "--out-npz", oracle_npz,
        "--flow-low", str(args.flow_low), "--luma-thr", str(args.luma_thr),
        "--burst-q", str(args.burst_q), "--min-burst-frac", str(args.min_burst_frac),
        "--max-burst-frac", str(args.max_burst_frac),
        "--dilate-px", str(args.dilate_px), "--feather-px", str(args.feather_px),
        "--whip-frac", str(args.whip_frac), "--whip-speed", str(args.whip_speed),
        "--min-area", str(args.min_area),
    ])
    draft_lat = common.load_latent(args.latent)
    rt_lat = out / "chrono_roundtrip_latent.safetensors"
    do_mt = (not args.skip_mt_roundtrip) and n_frames >= 5 and (n_frames == 5 or (n_frames - 5) % 17 == 0)
    plan_path = out / "chrono_plan.safetensors"
    plan_stats = build_plan_file(
        args.mode, draft_lat, oracle_npz, plan_path, n_frames,
        args.commit, args.before, args.after, args.diff_softness,
        common.VIDEO_VAE if do_mt else None,
        rt_lat if do_mt else None,
        spatial_mask_on=not args.no_spatial_mask,
    )
    stages["oracle_plan_s"] = round(time.perf_counter() - t0, 3)
    print(f"[chrono] plan stats: {plan_stats}", flush=True)

    pass1_wav = out / "pass1_audio.wav"
    common.extract_audio(args.video, pass1_wav)
    chrono_raw = out / "chrono_direct_spliced_lossless.mp4"

    cmd = [
        str(args.exe), "render",
        "--models", str(common.MODELS),
        "--video-vae", str(T1_IMAGE_VAE),
        "--video-vae-decode", str(common.VIDEO_VAE_DECODE),
        "--image-vae", str(IMAGE_VAE_DEC),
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
        "--size", f"{w}x{h}",
        "--frames", str(n_frames),
        "--chrono", str(plan_path),
        "--time-span", "frame",
        "--sampler", args.sampler,
        "--knots", knots_str,
        "--denoise", "1.0",
        "--shift", args.shift,
        "--cfg", "1.0",
        "--spark", "off",
        "--audio", str(pass1_wav),
        "--ref-tokens", "full",
        *capped_ref_args(args.ref, w, h, args.ref_image_size),
        "--crf", "0",
        "--pix-fmt", "yuv444p",
        "--seed", str(args.seed),
        "--prompt", "@" + str(args.prompt),
        "-o", str(chrono_raw),
    ]

    t0 = time.perf_counter()
    proc = subprocess.run(cmd, env=common.env(), capture_output=True, text=True, encoding="utf-8", errors="replace")
    dt_tela = time.perf_counter() - t0
    log_p = out / "chrono.tela.log"
    log_p.write_text(" ".join(cmd) + "\n\n" + proc.stdout + "\n" + proc.stderr, encoding="utf-8")
    if proc.returncode:
        raise RuntimeError(f"tela_retime --chrono failed ({proc.returncode}), see {log_p}")
    stages["tela_chrono_s"] = round(dt_tela, 3)

    final_direct = out / "final_direct_spliced.mp4"
    common.mux(chrono_raw, pass1_wav, final_direct, n_frames)
    outputs = {"direct_spliced": final_direct}

    if do_mt and rt_lat.is_file():
        t_mt = time.perf_counter()
        mt_lossless = out / "chrono_mt_full_lossless.mp4"
        dec_cmd = [
            str(common.BIN / "tela.exe"), "decode", str(rt_lat),
            "--models", str(common.MODELS),
            "--video-vae-decode", str(VIDEO_VAE_MT),
            "--device", "0",
            "--quant", "vae-video-dec=fp16",
            "--crf", "0", "--pix-fmt", "yuv444p",
            "-o", str(mt_lossless),
        ]
        dproc = subprocess.run(dec_cmd, env=common.env(), capture_output=True, text=True, encoding="utf-8", errors="replace")
        (out / "chrono_mt_decode.log").write_text(
            " ".join(dec_cmd) + "\n\n" + dproc.stdout + "\n" + dproc.stderr, encoding="utf-8"
        )
        if dproc.returncode:
            raise RuntimeError(f"H3-VAE-MT FP16 decode failed ({dproc.returncode}), see {out / 'chrono_mt_decode.log'}")
        final_mt_full = out / "final_mt_full.mp4"
        common.mux(mt_lossless, pass1_wav, final_mt_full, n_frames)
        outputs["mt_full"] = final_mt_full

        mt_spliced_lossless = out / "chrono_mt_spliced_lossless.mp4"
        common.run([
            PY310, "-B", ROOT_PORT / "chrono_oracle.py", "splice",
            "--orig", args.video, "--repaired", mt_lossless, "--npz", oracle_npz,
            "--out", mt_spliced_lossless,
        ])
        final_mt_spliced = out / "final_mt_spliced.mp4"
        common.mux(mt_spliced_lossless, pass1_wav, final_mt_spliced, n_frames)
        outputs["mt_spliced"] = final_mt_spliced
        stages["mt_roundtrip_s"] = round(time.perf_counter() - t_mt, 3)

    pick = args.post_mode if args.post_mode in outputs else "direct_spliced"
    shutil.copy2(outputs[pick], out / "final.mp4")
    stages["total_s"] = round(time.perf_counter() - t_total, 3)
    perf = [l for l in (proc.stderr + proc.stdout).splitlines() if l.startswith("[tela:perf") or l.startswith("chrono ")]
    meta = {
        "method": "tela_chrono",
        "mode": args.mode,
        "post_mode": pick,
        "license": "100% commercially clean (no George0667 CC BY-NC 4.0 weights); Pika-H3-Flex / H3-Re-Time-v1 / LMS per HF & MiniMax H3 terms",
        "orig_frames": n_frames,
        "size": [w, h],
        "ref_image_size": args.ref_image_size,
        "lms_boost": args.lms_boost,
        "spatial_mask": not args.no_spatial_mask,
        "diff_softness": args.diff_softness,
        "knots": [round(s, 6) for s in knots],
        "shift": args.shift,
        "sampler": args.sampler,
        "seed": args.seed,
        "plan_stats": plan_stats,
        "stages": stages,
        "outputs": {k: str(v) for k, v in outputs.items()},
        "tela_cmd": cmd,
        "tela_perf": perf[-40:],
        "sha256": {
            "video": sha256_file(args.video),
            "latent": sha256_file(args.latent),
            "final": sha256_file(out / "final.mp4"),
        },
    }
    common.write_run_json(out / "run.json", meta)
    print(f"[chrono] DONE -> {out / 'final.mp4'} ({stages})")


if __name__ == "__main__":
    main()
