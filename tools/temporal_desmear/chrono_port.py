"""Chrono Trigger — automatic, drift-free, commercially clean temporal de-smearer for MiniMax-H3.

Zero ComfyUI. Zero CC BY-NC 4.0 weights. Uses isolated bin_retime/tela_retime.exe
plus H3 ViT3DDecoder decode via bin/tela.exe decode and automatic Homography optical-flow
masking + 4-band joint-bilateral local Lab tonal lock.

Three modes:
  - dilate (default): Adaptive 1x..4x time-dilation with native 3D Video-VAE encode,
                      Pika FL2VA 1.0 + H3-Re-Time-v1 0.40 with 4D spatial-temporal
                      DiT mask pinning (eliminates trajectory drift & splice tearing),
                      sequence bilateral-temporal 4-band local Lab tonal lock
                      (eliminates d%17 strobe & overexposure), H3-VAE-MT FP16 decode,
                      center-of-hold recovery (holds_orig-indexed), and INTER_CUBIC
                      feather-band DIS seam alignment.
  - vargrid:          Single-Pass Mixed-Grid VarRoPE (legacy research mode).
  - burst:            Selective Burst-Only Rolling Windows (legacy research mode).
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
from safetensors.torch import load_file, save_file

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


def build_dilate_sigmas(denoise: float, inject: float, shift: float = 12.0) -> list[float]:
    """Build Pika FL2VA sigma schedule via either SplitSigmasDenoise(denoise) or H3DeropeSigmas(inject)."""
    pika = list(retime_port.PIKA_SIGMAS)
    if inject > 0.0:
        start = shift * inject / (1.0 + (shift - 1.0) * inject)
        tail = [round(start, 6)] + [float(s) for s in pika if s < start - 1e-4]
        return tail
    return retime_port.split_sigmas_denoise(pika, denoise)


def recover_indices_at(
    holds_used: list[int],
    n_frames: int,
    pos: str = "first",
    holds_orig: list[int] | None = None,
) -> list[int]:
    """Return frame indices into dilated clip for each original world frame ('first' or 'center')."""
    out: list[int] = []
    cur = 0
    for i, h in enumerate(holds_used[:n_frames]):
        hi = int(h)
        hi_off = int(holds_orig[i]) if holds_orig is not None else hi
        off = 0 if pos == "first" else (hi_off - 1) // 2
        out.append(cur + min(off, max(0, hi - 1)))
        cur += hi
    return out


def build_dilated_frames(frames: np.ndarray, holds_used: list[int], init_mode: str = "hold") -> np.ndarray:
    """Expand RGB frames [N,H,W,3] according to holds_used using exact 'hold' or 'linear' sub-frame blend."""
    n = len(frames)
    if init_mode == "hold":
        idx = np.array([i for i, h in enumerate(holds_used[:n]) for _ in range(int(h))], dtype=np.int64)
        return frames[idx]
    out: list[np.ndarray] = []
    for i in range(n):
        hi = int(holds_used[i])
        f0 = frames[i].astype(np.float32)
        f1 = frames[min(n - 1, i + 1)].astype(np.float32)
        for s in range(hi):
            if s == 0 or i == n - 1:
                out.append(frames[i])
            else:
                a = float(s) / float(hi)
                out.append(np.clip(np.rint(f0 * (1.0 - a) + f1 * a), 0.0, 255.0).astype(np.uint8))
    return np.stack(out, axis=0)


def resolve_max_dilated_frames(n_frames: int, user_max: int) -> int:
    """Resolve dilated frame cap: scale <=124f proportionally (~2.92x), snap >124f to avoid thin window spillovers."""
    if user_max > 0:
        return int(user_max)
    raw = chrono_oracle.legal_ceil(int(round(n_frames * (362.0 / 124.0))))
    if n_frames <= 124:
        return min(362, raw)
    t_lat = common.latent_t(raw)
    win_t, stride_t = 107, 100  # --window-frames 362 --window-overlap 22 in native/src/engine/pack.cpp
    if t_lat > win_t:
        rem = (t_lat - win_t) % stride_t
        if 0 < rem <= 15:
            t_lat -= rem
    return common.frames_for_latent_t(t_lat)


def run_dilate_mode(args, out: Path, w: int, h: int, n_frames: int, knots: list[float], loras: list[str]) -> None:
    import derope_port  # reuse exact phase-vocoder audio_smear

    t_total = time.perf_counter()
    stages: dict[str, float] = {}
    knots_str = ",".join(f"{s:.6f}" for s in knots)

    t0 = time.perf_counter()
    oracle_npz = out / "oracle.npz"
    if args.oracle_npz and Path(args.oracle_npz).is_file():
        shutil.copy2(args.oracle_npz, oracle_npz)
    else:
        cmd_or = [
            PY310, "-B", ROOT_PORT / "chrono_oracle.py", "analyze",
            "--video", args.video, "--out-npz", oracle_npz,
            "--flow-low", str(args.flow_low), "--luma-thr", str(args.luma_thr),
            "--burst-q", str(args.burst_q), "--min-burst-frac", str(args.min_burst_frac),
            "--max-burst-frac", str(args.max_burst_frac),
            "--high-smear-floor", str(args.high_smear_floor),
            "--dilate-px", str(args.dilate_px), "--feather-px", str(args.feather_px),
            "--whip-frac", str(args.whip_frac), "--whip-speed", str(args.whip_speed),
            "--min-area", str(args.min_area),
            "--flow-grow-ratio", str(args.flow_grow_ratio),
            "--grow-radius-px", str(args.grow_radius_px),
            "--min-comp-luma-err", str(args.min_comp_luma_err),
        ]
        if args.no_traj_union:
            cmd_or.append("--no-traj-union")
        common.run(cmd_or)

    data = np.load(str(oracle_npz))
    slot_scores = data["slot_scores"]
    mask_lat = data["mask_lat"][:n_frames].astype(np.float32)
    splice_mask = data["splice_mask"][:n_frames].astype(np.float32)
    is_cut = data["is_cut"][:n_frames].astype(np.uint8) if "is_cut" in data.files else np.zeros((n_frames,), dtype=np.uint8)
    if args.no_spatial_mask:
        mask_lat = np.ones_like(mask_lat, dtype=np.float32)
        splice_mask = np.ones_like(splice_mask, dtype=np.float32)

    eff_max_dilated = resolve_max_dilated_frames(n_frames, args.max_dilated_frames)
    dplan = chrono_oracle.plan_dilate_holds(
        slot_scores, n_frames,
        d2_thr=args.dilate_d2, d3_thr=args.dilate_d3, d4_thr=args.dilate_d4,
        max_dilated_frames=eff_max_dilated, ramp=True, bridge=2, pin_first=True,
    )
    holds_orig = dplan["holds_orig"]
    holds_used = dplan["holds_used"]
    n_dil = int(dplan["n_dilated"])
    active_frames = [fi for fi, hv in enumerate(holds_orig) if hv > 1]
    stages["oracle_plan_s"] = round(time.perf_counter() - t0, 3)
    print(f"[chrono_trigger:dilate] plan: {n_frames}f -> {n_dil}f (avg={dplan['avg_dilation']}x, held={dplan['held_frames']}/{n_frames}, tail_pad={dplan['tail_pad']}, tok_d={dplan['tok_d']})", flush=True)

    pass1_wav = out / "pass1_audio.wav"
    common.extract_audio(args.video, pass1_wav)
    if not active_frames:
        shutil.copy2(args.video, out / "final.mp4")
        stages["total_s"] = round(time.perf_counter() - t_total, 3)
        common.write_run_json(out / "run.json", {"method": "chrono_trigger", "title": "Chrono Trigger", "mode": "dilate", "passthrough": True, "stages": stages})
        print(f"[chrono_trigger:dilate] calm clip -> passthrough {out / 'final.mp4'}")
        return

    # Build dilated RGB canvas and audio track.
    t0 = time.perf_counter()
    orig_frames = common.read_frames(args.video)[:n_frames]
    dil_frames = build_dilated_frames(orig_frames, holds_used, init_mode=args.dilate_init)
    assert len(dil_frames) == n_dil, f"dilated frames {len(dil_frames)} != {n_dil}"
    dil_mp4 = out / "dilated_input.mp4"
    common.write_frames(dil_frames, dil_mp4, lossless=True)
    del dil_frames

    dil_wav = out / "dilated_audio.wav"
    aud_x, aud_sr = derope_port.wav_to_tensor(pass1_wav)
    aud_y = derope_port.audio_smear(aud_x, aud_sr, holds_used, common.FPS)
    derope_port.tensor_to_wav(dil_wav, aud_y, aud_sr, int(round(n_dil / float(common.FPS) * aud_sr)))
    stages["dilate_prep_s"] = round(time.perf_counter() - t0, 3)

    # Encode dilated input with native 3D Video-VAE via isolated tela_retime.exe encode.
    t0 = time.perf_counter()
    dil_raw_lat = out / "dilated_raw_latent.safetensors"
    enc_cmd = [
        str(args.exe), "encode", str(dil_mp4),
        "-o", str(dil_raw_lat),
        "--video-vae", str(common.VIDEO_VAE),
        "--models", str(common.MODELS),
        "--device", "0",
        "--vram-budget", "18gb",
    ]
    eproc = subprocess.run(enc_cmd, env=common.env(), capture_output=True, text=True, encoding="utf-8", errors="replace")
    (out / "chrono_encode.log").write_text(" ".join(enc_cmd) + "\n\n" + eproc.stdout + "\n" + eproc.stderr, encoding="utf-8")
    if eproc.returncode:
        raise RuntimeError(f"tela_retime encode failed ({eproc.returncode}), see {out / 'chrono_encode.log'}")
    stages["encode_3d_s"] = round(time.perf_counter() - t0, 3)

    # Pin calm background tokens (m=0) inside DiT by default to eliminate spatial drift & splice tearing,
    # while retime_boost=0.0 + sequence-smoothed local Lab lock eliminate d%17 strobe and overexposure.
    v_lat = load_file(str(dil_raw_lat))["video"].float()
    if v_lat.ndim == 5 and v_lat.shape[0] == 1:
        v_lat = v_lat[0]
    canvas_p = out / "dilated_canvas.safetensors"
    use_dit_mask = False
    use_dit_spatial = not args.no_dit_spatial_mask
    if args.no_spatial_mask:
        save_file({"video": v_lat.contiguous()}, str(canvas_p))
        active_toks = int(v_lat.shape[1])
        mean_mask_dil = 1.0
        dit_mask_mode = "none"
    elif use_dit_spatial:
        vmask_3d = chrono_oracle.build_dilated_token_mask_4d(mask_lat, holds_orig, holds_used)
        assert vmask_3d.shape[0] == v_lat.shape[1], f"mask T {vmask_3d.shape[0]} != lat T {v_lat.shape[1]}"
        vmask_4d = np.broadcast_to(vmask_3d[None], tuple(v_lat.shape)).copy()
        save_file({"video": v_lat.contiguous(), "mask": torch.from_numpy(vmask_4d)}, str(canvas_p))
        active_toks = int((vmask_3d.reshape(vmask_3d.shape[0], -1).max(axis=1) > 1e-4).sum())
        mean_mask_dil = float(vmask_3d.mean())
        use_dit_mask = True
        dit_mask_mode = "spatial_4d"
        del vmask_4d
    else:
        ones_lat = np.ones_like(mask_lat, dtype=np.float32)
        vmask_3d = chrono_oracle.build_dilated_token_mask_4d(ones_lat, holds_orig, holds_used)
        assert vmask_3d.shape[0] == v_lat.shape[1], f"mask T {vmask_3d.shape[0]} != lat T {v_lat.shape[1]}"
        active_toks = int((vmask_3d.reshape(vmask_3d.shape[0], -1).max(axis=1) > 0.5).sum())
        if active_toks >= int(v_lat.shape[1]) - 1:
            save_file({"video": v_lat.contiguous()}, str(canvas_p))
            mean_mask_dil = 1.0
            use_dit_mask = False
            dit_mask_mode = "none_all_active"
        else:
            vmask_4d = np.broadcast_to(vmask_3d[None], tuple(v_lat.shape)).copy()
            save_file({"video": v_lat.contiguous(), "mask": torch.from_numpy(vmask_4d)}, str(canvas_p))
            mean_mask_dil = float(vmask_3d.mean())
            use_dit_mask = True
            dit_mask_mode = "temporal_only"
            del vmask_4d
    print(f"[chrono_trigger:dilate] canvas [24,{v_lat.shape[1]},{v_lat.shape[2]},{v_lat.shape[3]}] dit_mask={dit_mask_mode} active_toks={active_toks}/{v_lat.shape[1]} mean_mask={mean_mask_dil:.3f}", flush=True)
    del v_lat

    # Single-pass DiT -> save dilated latent so we decode directly with FP16 H3-VAE-MT!
    p2_lat = out / "pass2_dilated_latent.safetensors"
    cmd = [
        str(args.exe), "render",
        "--models", str(common.MODELS),
        "--video-vae", str(common.VIDEO_VAE),
        "--video-vae-decode", str(common.VIDEO_VAE_DECODE),
        "--audio-vae", str(common.AUDIO_VAE),
        "--checkpoint", str(common.CHECKPOINT),
        "--text-encoder", str(common.TEXT_ENCODER),
        "--quant", "dit=int8",
        "--quant", "text=int8",
        "--quant", "vae-video-enc=fp16",
        "--quant", "vae-video-dec=int8:bf16",
        "--device", "0",
    ]
    for l in loras:
        cmd += ["--lora", l]
    cmd += [
        "--canvas", str(canvas_p),
        "--diff-diffusion", "on" if use_dit_mask else "off",
        "--diff-diffusion-softness", f"{args.diff_softness:.3f}",
        "--mask-token-align", "on" if use_dit_mask else "off",
        "--size", f"{w}x{h}",
        "--frames", str(n_dil),
        "--sampler", args.sampler,
        "--knots", knots_str,
        "--denoise", "1.0",
        "--shift", args.shift,
        "--cfg", "1.0",
        "--spark", "off",
        "--audio", str(dil_wav),
        "--ref-tokens", "full",
        *capped_ref_args(args.ref, w, h, args.ref_image_size),
        "--seed", str(args.seed),
        "--prompt", "@" + str(args.prompt),
        "-o", str(p2_lat),
    ]
    if n_dil > 362:
        cmd += ["--window-frames", "362", "--window-overlap", "22"]

    t0 = time.perf_counter()
    proc = subprocess.run(cmd, env=common.env(), capture_output=True, text=True, encoding="utf-8", errors="replace")
    dt_dit = time.perf_counter() - t0
    log_p = out / "chrono.tela.log"
    log_p.write_text(" ".join(cmd) + "\n\n" + proc.stdout + "\n" + proc.stderr, encoding="utf-8")
    if proc.returncode:
        raise RuntimeError(f"tela_retime dilate failed ({proc.returncode}), see {log_p}")
    stages["tela_chrono_s"] = round(dt_dit, 3)

    # Ensure family=h3 & fps=24 metadata for bin\tela.exe decode.
    lt = load_file(str(p2_lat))
    v_out = lt["video"].float()
    if v_out.ndim == 5 and v_out.shape[0] == 1:
        v_out = v_out[0]
    p2_lat_clean = out / "pass2_dilated_4d.safetensors"
    save_file({"video": v_out.contiguous()}, str(p2_lat_clean), metadata={"family": "h3", "fps": "24"})
    del lt, v_out

    # Decode dilated clip using H3-VAE-MT FP16 (sharpest 3D decoder) or int8:bf16.
    t0 = time.perf_counter()
    p2_mp4 = out / "pass2_dilated_mt.mp4"
    dec_vae = VIDEO_VAE_MT if args.dilate_vae_dec == "mt_fp16" else common.VIDEO_VAE_DECODE
    dec_quant = "vae-video-dec=fp16" if args.dilate_vae_dec == "mt_fp16" else "vae-video-dec=int8:bf16"
    dec_cmd = [
        str(common.BIN / "tela.exe"), "decode", str(p2_lat_clean),
        "--models", str(common.MODELS),
        "--video-vae-decode", str(dec_vae),
        "--device", "0",
        "--quant", dec_quant,
        "--crf", "0", "--pix-fmt", "yuv444p",
        "-o", str(p2_mp4),
    ]
    dproc = subprocess.run(dec_cmd, env=common.env(), capture_output=True, text=True, encoding="utf-8", errors="replace")
    (out / "chrono_mt_decode.log").write_text(" ".join(dec_cmd) + "\n\n" + dproc.stdout + "\n" + dproc.stderr, encoding="utf-8")
    if dproc.returncode:
        raise RuntimeError(f"dilate decode failed ({dproc.returncode}), see {out / 'chrono_mt_decode.log'}")
    stages["mt_decode_s"] = round(time.perf_counter() - t0, 3)

    # Recover 124f + splice moving foreground cleanly onto Pass-1 orig frames.
    t0 = time.perf_counter()
    gen = common.read_frames(p2_mp4)
    if len(gen) < n_dil:
        raise RuntimeError(f"decoded dilated video has {len(gen)}f, expected {n_dil}")
    gen = gen[:n_dil]

    splice_npz = out / "dilate_splice.npz"
    splice_gated = chrono_oracle.apply_splice_envelope(splice_mask, active_frames, is_cut=is_cut)
    np.savez_compressed(
        str(splice_npz),
        splice_mask=splice_gated,
        active_frames=np.asarray(active_frames, dtype=np.int32),
        is_cut=is_cut,
    )

    outputs: dict[str, Path] = {}
    rec_positions = ("first", "center") if args.recover_pos == "both" else (args.recover_pos,)
    for rpos in rec_positions:
        r_idx = recover_indices_at(holds_used, n_frames, pos=rpos, holds_orig=holds_orig)
        rec_raw = gen[np.asarray(r_idx, dtype=np.int64)]
        # Guarantee untouched 1x frames stay verbatim Pass-1 pixels.
        for fi in range(n_frames):
            if holds_orig[fi] <= 1:
                rec_raw[fi] = orig_frames[fi]
        rec_lossless = out / f"rec_{rpos}_lossless.mp4"
        common.write_frames(rec_raw, rec_lossless, lossless=True)
        if rpos == args.select_recover or (rpos == "first" and "unspliced_first" not in outputs):
            final_unspl = out / ("final_unspliced_rec.mp4" if rpos == args.select_recover else f"final_unspliced_{rpos}.mp4")
            common.mux(rec_lossless, pass1_wav, final_unspl, n_frames)
            outputs[f"unspliced_{rpos}"] = final_unspl

        if args.no_spatial_mask:
            final_p = out / f"final_rec_{rpos}.mp4"
            common.mux(rec_lossless, pass1_wav, final_p, n_frames)
        else:
            spl_lossless = out / f"rec_{rpos}_spliced_lossless.mp4"
            scmd = [
                PY310, "-B", ROOT_PORT / "chrono_oracle.py", "splice",
                "--orig", args.video, "--repaired", rec_lossless, "--npz", splice_npz,
                "--out", spl_lossless,
            ]
            if args.no_local_lab_lock:
                scmd.append("--no-local-lab-lock")
            if args.no_seam_align:
                scmd.append("--no-seam-align")
            if args.lab_match:
                scmd.append("--lab-match")
            if args.splice_all_frames:
                scmd.append("--all-frames")
            common.run(scmd)
            final_p = out / f"final_rec_{rpos}.mp4"
            common.mux(spl_lossless, pass1_wav, final_p, n_frames)
        outputs[f"rec_{rpos}"] = final_p
    stages["recover_splice_s"] = round(time.perf_counter() - t0, 3)

    pick_key = f"rec_{args.select_recover}"
    if pick_key not in outputs:
        pick_key = next(k for k in ("rec_first", "rec_center") if k in outputs)
    shutil.copy2(outputs[pick_key], out / "final.mp4")

    # Clean large raw intermediate videos unless explicitly kept (keep latents/lossless tiny? No, drop big dilated mp4s & canvases).
    if not args.keep_intermediates:
        for tmp_name in ("dilated_input.mp4", "dilated_raw_latent.safetensors", "dilated_canvas.safetensors",
                         "pass2_dilated_latent.safetensors", "pass2_dilated_4d.safetensors", "pass2_dilated_mt.mp4",
                         "rec_first_lossless.mp4", "rec_center_lossless.mp4",
                         "rec_first_spliced_lossless.mp4", "rec_center_spliced_lossless.mp4"):
            tp = out / tmp_name
            if tp.is_file():
                tp.unlink()

    stages["total_s"] = round(time.perf_counter() - t_total, 3)
    perf = [l for l in (proc.stderr + proc.stdout).splitlines() if l.startswith("[tela:perf") or l.startswith("chrono ")]
    meta = {
        "method": "chrono_trigger",
        "title": "Chrono Trigger",
        "mode": "dilate",
        "post_mode": f"dilate_{args.dilate_vae_dec}_{pick_key}_{dit_mask_mode}{'_local_lab' if not args.no_local_lab_lock else ''}",
        "license": "100% commercially clean (no George0667 CC BY-NC 4.0 weights); Pika-H3-Flex / MiniMax H3 per HF & MiniMax H3 terms",
        "orig_frames": n_frames,
        "size": [w, h],
        "ref_image_size": args.ref_image_size,
        "dilate_init": args.dilate_init,
        "dilate_vae_dec": args.dilate_vae_dec,
        "dit_spatial_mask": bool(use_dit_spatial),
        "dit_mask_mode": dit_mask_mode,
        "local_lab_lock": not bool(args.no_local_lab_lock),
        "seam_align": not bool(args.no_seam_align),
        "lab_match": bool(args.lab_match),
        "lms_boost": args.lms_boost,
        "retime_boost": args.retime_boost,
        "spatial_mask": not args.no_spatial_mask,
        "diff_softness": args.diff_softness,
        "inject": args.inject,
        "denoise": args.denoise,
        "knots": [round(s, 6) for s in knots],
        "shift": args.shift,
        "sampler": args.sampler,
        "seed": args.seed,
        "plan_stats": {
            **dplan,
            "eff_max_dilated": eff_max_dilated,
            "active_tokens": active_toks,
            "mean_mask_4d": round(mean_mask_dil, 4),
        },
        "stages": stages,
        "outputs": {k: str(v) for k, v in outputs.items()},
        "tela_cmd": cmd,
        "tela_perf": perf[-40:],
        "sha256": {
            "video": sha256_file(args.video),
            "final": sha256_file(out / "final.mp4"),
        },
    }
    common.write_run_json(out / "run.json", meta)
    print(f"[chrono_trigger:dilate] DONE -> {out / 'final.mp4'} ({stages})")


def main() -> None:
    ap = argparse.ArgumentParser(description="Chrono Trigger automatic commercial-clean temporal de-smearer.")
    ap.add_argument("--latent", type=Path, default=None, help="Optional for dilate mode; required/auto-encoded for vargrid/burst.")
    ap.add_argument("--video", required=True, type=Path)
    ap.add_argument("--prompt", required=True, type=Path)
    ap.add_argument("--ref", action="append", type=Path, default=[])
    ap.add_argument("--width", type=int, required=True)
    ap.add_argument("--height", type=int, required=True)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--mode", choices=("vargrid", "burst", "dilate"), default="dilate")
    ap.add_argument("--ref-image-size", default="h3_1_5mp")
    ap.add_argument("--lms-boost", type=float, default=0.0, help="Optional minimax_h3_lms_v1.0_r64 strength (e.g. 0.45).")
    ap.add_argument("--retime-boost", type=float, default=-1.0, help="H3-Re-Time-v1 strength (-1=mode default: 0.40 for dilate, 1.0 for vargrid/burst).")
    ap.add_argument("--commit", type=int, default=8)
    ap.add_argument("--before", type=int, default=2)
    ap.add_argument("--after", type=int, default=2)
    ap.add_argument("--denoise", type=float, default=0.6)
    ap.add_argument("--inject", type=float, default=0.36, help="If >0, use exact H3DeropeSigmas(shift=12) inject tail onto Pika sigmas (default 0.36 -> sigma 0.871; 0 uses --denoise).")
    ap.add_argument("--sampler", default="lcm")
    ap.add_argument("--shift", default="12/3")
    ap.add_argument("--burst-q", type=float, default=0.55)
    ap.add_argument("--min-burst-frac", type=float, default=0.35)
    ap.add_argument("--max-burst-frac", type=float, default=0.65)
    ap.add_argument("--high-smear-floor", type=float, default=36.0)
    ap.add_argument("--flow-low", type=float, default=18.0)
    ap.add_argument("--luma-thr", type=float, default=48.0)
    ap.add_argument("--dilate-px", type=int, default=26)
    ap.add_argument("--feather-px", type=int, default=38)
    ap.add_argument("--whip-frac", type=float, default=0.76)
    ap.add_argument("--whip-speed", type=float, default=24.0)
    ap.add_argument("--min-area", type=int, default=800)
    ap.add_argument("--flow-grow-ratio", type=float, default=0.28)
    ap.add_argument("--grow-radius-px", type=int, default=144)
    ap.add_argument("--min-comp-luma-err", type=float, default=12.0)
    ap.add_argument("--no-traj-union", action="store_true")
    ap.add_argument("--dilate-d2", type=float, default=18.0)
    ap.add_argument("--dilate-d3", type=float, default=34.0)
    ap.add_argument("--dilate-d4", type=float, default=50.0)
    ap.add_argument("--max-dilated-frames", type=int, default=0, help="0=auto (362 for <=124f; window-snapped ~2.9x for >124f).")
    ap.add_argument("--dilate-init", choices=("hold", "linear"), default="hold")
    ap.add_argument("--dilate-vae-dec", choices=("mt_fp16", "int8_bf16"), default="mt_fp16")
    ap.add_argument("--recover-pos", choices=("first", "center", "both"), default="center")
    ap.add_argument("--select-recover", choices=("first", "center"), default="center")
    ap.add_argument("--no-dit-spatial-mask", action="store_true", help="Disable default 4D spatial mask inside DiT (not recommended with partial splice).")
    ap.add_argument("--no-local-lab-lock", action="store_true", help="Disable default temporally-smoothed 4-band joint-bilateral local Lab tonal lock.")
    ap.add_argument("--no-seam-align", action="store_true", help="Disable default DIS-flow feather-band seam alignment during splice.")
    ap.add_argument("--lab-match", action="store_true")
    ap.add_argument("--splice-all-frames", action="store_true")
    ap.add_argument("--oracle-npz", type=Path, default=None)
    ap.add_argument("--diff-softness", type=float, default=0.16)
    ap.add_argument("--no-spatial-mask", action="store_true")
    ap.add_argument("--skip-mt-roundtrip", action="store_true")
    ap.add_argument("--post-mode", choices=("mt_spliced", "direct_spliced", "mt_full"), default="mt_spliced")
    ap.add_argument("--keep-intermediates", action="store_true")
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
    shift_v = float(args.shift.split("/")[0])
    knots = build_dilate_sigmas(args.denoise, args.inject, shift=shift_v)
    knots_str = ",".join(f"{s:.6f}" for s in knots)

    loras = [f"{PIKA_FL2VA_LORA}:1.0:branch"]
    if args.retime_boost < 0.0:
        args.retime_boost = 0.40 if args.mode == "dilate" else 1.0
    if args.retime_boost > 0.0:
        loras.append(f"{RETIME_LORA}:{args.retime_boost:g}:branch")
    if args.lms_boost > 0.0:
        loras.append(f"{LMS_LORA}:{args.lms_boost:g}:branch")

    print(
        f"[chrono_trigger] PRE-FLIGHT: mode={args.mode} {n_frames}f {w}x{h} | refs={args.ref_image_size} ({len(args.ref)} imgs) "
        f"| loras={loras} | sampler={args.sampler} knots={[round(s,6) for s in knots]} shift={args.shift} "
        f"| dit_spatial_mask={not args.no_dit_spatial_mask} local_lab_lock={not args.no_local_lab_lock} seam_align={not args.no_seam_align} "
        f"| splice_mask={not args.no_spatial_mask} | spark=off | codec_opsd=off | commercial=CLEAN"
    )
    if args.dry_run:
        return

    if args.mode == "dilate":
        run_dilate_mode(args, out, w, h, n_frames, knots, loras)
        return

    if args.latent is None:
        raise ValueError(f"--latent is required for mode={args.mode}")

    t_total = time.perf_counter()
    stages: dict[str, float] = {}

    t0 = time.perf_counter()
    oracle_npz = out / "oracle.npz"
    if args.oracle_npz and Path(args.oracle_npz).is_file():
        shutil.copy2(args.oracle_npz, oracle_npz)
    else:
        cmd_or = [
            PY310, "-B", ROOT_PORT / "chrono_oracle.py", "analyze",
            "--video", args.video, "--out-npz", oracle_npz,
            "--flow-low", str(args.flow_low), "--luma-thr", str(args.luma_thr),
            "--burst-q", str(args.burst_q), "--min-burst-frac", str(args.min_burst_frac),
            "--max-burst-frac", str(args.max_burst_frac),
            "--high-smear-floor", str(args.high_smear_floor),
            "--dilate-px", str(args.dilate_px), "--feather-px", str(args.feather_px),
            "--whip-frac", str(args.whip_frac), "--whip-speed", str(args.whip_speed),
            "--min-area", str(args.min_area),
            "--flow-grow-ratio", str(args.flow_grow_ratio),
            "--grow-radius-px", str(args.grow_radius_px),
            "--min-comp-luma-err", str(args.min_comp_luma_err),
        ]
        if args.no_traj_union:
            cmd_or.append("--no-traj-union")
        common.run(cmd_or)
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
