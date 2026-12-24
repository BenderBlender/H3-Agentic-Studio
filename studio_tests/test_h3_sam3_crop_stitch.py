"""CPU-only unit tests for SAM3 floating-mask crop-and-stitch math, FFmpeg I/O, and CLI."""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import h3_sam3_crop_stitch as scs  # noqa: E402

TEMP_BASE = Path(r"V:\Tela_Cache\tmp")
TEMP_BASE.mkdir(parents=True, exist_ok=True)
BIN_DIR = ROOT / "bin"


def _make_temp_dir():
    return tempfile.TemporaryDirectory(prefix="sam3-test-", dir=str(TEMP_BASE))


def _write_synthetic_video(path: Path, frames: np.ndarray, fps: int = 24) -> None:
    n, h, w, _ = frames.shape
    cmd = [
        str(BIN_DIR / "ffmpeg.exe"), "-y", "-nostdin", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "pipe:0",
        "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-crf", "10", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-shortest", str(path),
    ]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
        assert proc.stdin is not None
        proc.stdin.write(frames.tobytes())
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("Failed to encode synthetic test video")


class Sam3CropStitchTests(unittest.TestCase):
    def test_h3_padded_frames_grid(self):
        self.assertEqual(scs.h3_padded_frames(1), 5)
        self.assertEqual(scs.h3_padded_frames(5), 5)
        self.assertEqual(scs.h3_padded_frames(6), 22)
        self.assertEqual(scs.h3_padded_frames(124), 124)
        self.assertEqual(scs.h3_padded_frames(360), 362)
        self.assertEqual(scs.h3_padded_frames(362), 362)

    def test_floating_segments_gap_fill_split_and_bounds(self):
        boxes = [None] * 40
        # Segment 0: frames 2..12 with a 2-frame gap (6,7) and one huge outlier on frame 5
        for i in range(2, 13):
            if i in (6, 7):
                continue
            cx = 100 + (i - 2) * 20
            cy = 200
            if i == 5:
                cy = 500  # outlier spike
            boxes[i] = (cx - 30, cy - 30, cx + 30, cy + 30)
        # Long absence 13..29 -> splits into Segment 1 at 30..38 near bottom-right corner
        for i in range(30, 39):
            boxes[i] = (920, 480, 990, 560)

        plans = scs.plan_floating_segments(
            boxes, 1000, 600, crop_w=256, crop_h=256, pad_factor=2.0,
            max_gap=4, median_k=5, ema_alpha=0.35,
        )
        self.assertEqual(len(plans), 2)
        p0, p1 = plans
        self.assertEqual((p0.start_frame, p0.end_frame), (2, 12))
        self.assertEqual(p0.valid_mask_frames, 9)
        self.assertEqual(p0.interpolated_frames, 2)
        self.assertEqual((p1.start_frame, p1.end_frame), (30, 38))
        # Ensure all boxes stay strictly in-frame and constant size per segment
        for seg in plans:
            for (x0, y0, x1, y1) in seg.rects:
                self.assertGreaterEqual(x0, 0)
                self.assertGreaterEqual(y0, 0)
                self.assertLessEqual(x1, 1000)
                self.assertLessEqual(y1, 600)
                self.assertEqual(x1 - x0, seg.src_box_w)
                self.assertEqual(y1 - y0, seg.src_box_h)
        # Median filter should crush the single-frame cy=500 outlier
        seg0_cy = [0.5 * (y0 + y1) for _, y0, _, y1 in p0.rects]
        self.assertLess(max(seg0_cy), 260.0)

    def test_soft_alpha_and_border_color_match(self):
        m = np.zeros((160, 160), dtype=np.float32)
        m[55:105, 55:105] = 1.0
        alpha = scs.build_soft_alpha(m, grow_px=6, feather_px=12, rim_clamp_px=6)
        self.assertAlmostEqual(float(alpha[0, 80]), 0.0, places=5)
        self.assertAlmostEqual(float(alpha[80, 0]), 0.0, places=5)
        self.assertGreater(float(alpha[80, 80]), 0.99)

        orig = np.full((160, 160, 3), 120, dtype=np.uint8)
        refined_shifted = np.full((160, 160, 3), 150, dtype=np.uint8)
        matched, stats = scs.match_border_color(refined_shifted, orig, alpha)
        self.assertAlmostEqual(float(matched.mean()), 120.0, delta=1.5)
        self.assertAlmostEqual(stats["mean_shift"], 30.0, delta=1.5)

    def test_open_reconstruct_cleanup_and_token_grid_and_new_flags(self):
        # 3D opening by reconstruction removes tiny 1-frame speck while preserving thin protrusion on main blob.
        m = np.zeros((5, 64, 64), dtype=np.uint8)
        m[:, 20:40, 20:40] = 255
        m[:, 28:30, 40:54] = 255  # thin flag/antenna attached to main body
        m[2, 5:8, 5:8] = 255      # isolated 3x3 speck on 1 frame
        cleaned, drop_c, drop_p = scs.cleanup_mask_open_reconstruct(m, shrink_px=2, min_frames=2)
        self.assertGreaterEqual(drop_c, 1)
        self.assertEqual(drop_p, 9)
        self.assertEqual(int(cleaned[2, 6, 6]), 0)
        self.assertEqual(int(cleaned[2, 29, 50]), 255)  # thin protrusion preserved identically

        # H3 32x32 crop token-grid expansion covers exact full 32x32 block when single corner pixel is active.
        a = np.zeros((96, 96), dtype=np.float32)
        a[33, 65] = 0.5
        tg = scs.project_h3_token_grid_2d(a, cell_px=32)
        self.assertEqual(int(tg[32:64, 64:96].min()), 1)
        self.assertEqual(int(tg[:32, :].max()), 0)
        self.assertEqual(int(tg[:, :64].max()), 0)

        with _make_temp_dir() as tmp:
            t = Path(tmp)
            ref = t / "ref.png"
            ref.write_bytes(b"png")
            cmd = scs.build_tela_refine_command(
                models=Path(r"M:\Models"), bin_dir=BIN_DIR,
                crop_rgb_mp4=t / "rgb.mp4", crop_mask_mp4=t / "msk.mp4",
                prompt_file=t / "p.txt", output_mp4=t / "out.mp4",
                crop_w=512, crop_h=512, frames=64,
                knots=(0.9, 0.5, 0.0), grow_px=6, feather_px=6, denoise=1.0,
                refs=[ref], diff_diffusion="on", diff_diffusion_softness=0.2,
                mask_token_align=False, grow_shape="round", feather_mode="outward",
            )
            self.assertTrue(cmd[cmd.index("--mask") + 1].endswith(":grow=6:feather=6:grow_shape=round:feather_mode=outward"))
            self.assertEqual(cmd[cmd.index("--diff-diffusion-softness") + 1], "0.2")
            self.assertEqual(cmd[cmd.index("--mask-token-align") + 1], "off")

    def test_build_tela_command_modes_and_windowing(self):
        with _make_temp_dir() as tmp:
            t = Path(tmp)
            ref = t / "ref.png"
            ref.write_bytes(b"png")
            cmd = scs.build_tela_refine_command(
                models=Path(r"M:\Models"), bin_dir=BIN_DIR,
                crop_rgb_mp4=t / "rgb.mp4", crop_mask_mp4=t / "msk.mp4",
                prompt_file=t / "p.txt", output_mp4=t / "out.mp4",
                crop_w=512, crop_h=512, frames=200,
                knots=scs.MODE_PRESETS["refine_face"]["knots"],
                grow_px=14, feather_px=18, denoise=1.0,
                refs=[ref], spark="off",
            )
            self.assertEqual(cmd[cmd.index("--spark") + 1], "off")
            self.assertEqual(cmd[cmd.index("--frames") + 1], str(scs.h3_padded_frames(200)))
            self.assertIn("--window-frames", cmd)
            self.assertIn(f"{ref}:max", cmd)
            self.assertTrue(cmd[cmd.index("--mask") + 1].endswith(":grow=14:feather=18:grow_shape=round:feather_mode=outward"))
            self.assertEqual(cmd[cmd.index("--diff-diffusion") + 1], "on")
            self.assertEqual(cmd[cmd.index("--diff-diffusion-softness") + 1], "0.2")

    def test_end_to_end_crop_and_stitch_cpu_roundtrip(self):
        with _make_temp_dir() as tmp:
            t = Path(tmp)
            n, h, w = 12, 256, 384
            base = np.full((n, h, w, 3), 60, dtype=np.uint8)
            masks = np.zeros((n, h, w), dtype=np.uint8)
            boxes = []
            for i in range(n):
                cx = 100 + i * 12
                cy = 128
                base[i, cy - 20 : cy + 20, cx - 20 : cx + 20] = [200, 100, 50]
                masks[i, cy - 18 : cy + 18, cx - 18 : cx + 18] = 255
                boxes.append((cx - 18, cy - 18, cx + 18, cy + 18))
            base_mp4 = t / "base.mp4"
            _write_synthetic_video(base_mp4, base)

            plans = scs.plan_floating_segments(boxes, w, h, crop_w=128, crop_h=128, pad_factor=2.0)
            self.assertEqual(len(plans), 1)
            seg = plans[0]
            c_rgb, c_msk = t / "c_rgb.mp4", t / "c_msk.mp4"
            scs.extract_segment_crops(base_mp4, masks, seg, c_rgb, c_msk, bin_dir=BIN_DIR)
            p_rgb = scs.probe_video(c_rgb, BIN_DIR / "ffprobe.exe")
            self.assertEqual((p_rgb["width"], p_rgb["height"]), (128, 128))
            self.assertEqual(p_rgb["frames"], scs.h3_padded_frames(n))

            # Create a fake "refined" crop painting the masked center bright green-tinted (no color match)
            fake_ref = np.full((n, 128, 128, 3), [40, 220, 40], dtype=np.uint8)
            ref_mp4 = t / "fake_ref.mp4"
            _write_synthetic_video(ref_mp4, fake_ref)

            out_mp4 = t / "stitched.mp4"
            rep = scs.stitch_segments_into_video(
                base_mp4, masks, [(seg, ref_mp4)], out_mp4,
                grow_px=2, feather_px=6, color_match=False, bin_dir=BIN_DIR,
            )
            self.assertEqual(rep["frames_stitched"], n)
            p_out = scs.probe_video(out_mp4, BIN_DIR / "ffprobe.exe")
            self.assertEqual((p_out["width"], p_out["height"], p_out["frames"]), (w, h, n))
            self.assertTrue(p_out["has_audio"])

            # Verify center inside mask turned green while far corner stayed gray ~60
            raw = subprocess.check_output([
                str(BIN_DIR / "ffmpeg.exe"), "-v", "error", "-i", str(out_mp4),
                "-vf", "select='eq(n,0)'", "-fps_mode", "passthrough",
                "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
            ])
            f0 = np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 3)
            self.assertGreater(int(f0[128, 100, 1]), 180)
            self.assertLess(abs(int(f0[10, 10, 0]) - 60), 5)

            ba_jpg = t / "ba.jpg"
            scs.make_before_after_sheet(base_mp4, out_mp4, plans, ba_jpg, bin_dir=BIN_DIR, samples=4)
            self.assertTrue(ba_jpg.is_file() and ba_jpg.stat().st_size > 1000)

    def test_dry_run_cli_and_error_guards(self):
        with _make_temp_dir() as tmp:
            t = Path(tmp)
            out = t / "out.mp4"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = scs.main([
                    "run", "--input", str(t / "in.mp4"), "--text", "woman face",
                    "--mode", "refine_face", "--prompt-file", str(t / "p.txt"),
                    "--output", str(out), "--work-dir", str(t / "work"), "--dry-run",
                ])
            self.assertEqual(rc, 0)
            plan = json.loads(buf.getvalue())
            self.assertEqual(plan["audio_mode_requested"], "auto")
            with self.assertRaises(ValueError):
                scs._parse_knots("0.2,0.5,0.0")
            with self.assertRaises(ValueError):
                scs.plan_floating_segments([(0, 0, 10, 10)], 200, 200, crop_w=500, crop_h=500)

    def test_min_segment_frames_union_masks_and_downscale_warn(self):
        # Single-frame blip at f25 should be dropped when min_segment_frames=3
        boxes = [(10, 10, 50, 50)] * 5 + [None] * 20 + [(10, 10, 50, 50)] + [None] * 10
        segs = scs.plan_floating_segments(boxes, 200, 200, crop_w=512, crop_h=512, min_segment_frames=3, max_gap=2)
        self.assertEqual(len(segs), 1)
        self.assertEqual((segs[0].start_frame, segs[0].end_frame), (0, 4))

        # Union masks merge two archives pixelwise
        with _make_temp_dir() as tmp:
            t = Path(tmp)
            a = np.zeros((4, 64, 64), dtype=np.uint8)
            b = np.zeros((4, 64, 64), dtype=np.uint8)
            a[1, 10:20, 10:20] = 255
            b[1, 30:40, 30:40] = 255
            pa, pb = t / "a.npz", t / "b.npz"
            np.savez_compressed(str(pa), masks=a, width=np.int32(64), height=np.int32(64), fps=np.float32(24.0))
            np.savez_compressed(str(pb), masks=b, width=np.int32(64), height=np.int32(64), fps=np.float32(24.0))
            merged, w, h, fps = scs.load_and_union_masks([pa, pb])
            self.assertEqual((w, h, int(fps)), (64, 64, 24))
            self.assertEqual(int(merged[1, 15, 15]), 255)
            self.assertEqual(int(merged[1, 35, 35]), 255)

        # Downscale warning fires when crop < src_box
        big = scs.SegmentPlan(0, 0, 10, 768, 768, 1152, 1152, [(0, 0, 1152, 1152)] * 11, 11, 0)
        warns = scs.check_downscale_warnings([big])
        self.assertEqual(len(warns), 1)
        self.assertIn("DOWNSCALE", warns[0])

    def test_gap_fill_prevents_dropout_flashes_and_scales_radii(self):
        n, h, w = 8, 128, 192
        masks = np.zeros((n, h, w), dtype=np.uint8)
        boxes = []
        for i in range(n):
            cx = 50 + i * 10
            cy = 64
            if i == 3:
                # Simulate SAM3 single-frame dropout (like f59 / f353)
                boxes.append(None)
                continue
            masks[i, cy - 16 : cy + 16, cx - 16 : cx + 16] = 255
            boxes.append((cx - 16, cy - 16, cx + 16, cy + 16))
        plans = scs.plan_floating_segments(boxes, w, h, crop_w=128, crop_h=128, pad_factor=2.0, max_gap=4)
        self.assertEqual(len(plans), 1)
        overrides, filled = scs.fill_segment_mask_gaps(masks, plans)
        self.assertEqual(filled, [3])
        self.assertIn(3, overrides)
        # Centroid of filled frame f3 should land at cx=80 (midpoint of f2=70 and f4=90)
        ys, xs = np.where(overrides[3] >= 128)
        self.assertGreater(xs.size, 800)
        self.assertAlmostEqual(float(xs.mean()), 79.5, delta=1.5)
        self.assertAlmostEqual(float(ys.mean()), 63.5, delta=1.5)

        # Verify stitch uses filled override so frames_stitched == n and skipped_empty_in_seg == []
        with _make_temp_dir() as tmp:
            t = Path(tmp)
            base = np.full((n, h, w, 3), 40, dtype=np.uint8)
            fake_ref = np.full((n, 128, 128, 3), [20, 220, 20], dtype=np.uint8)
            base_mp4, ref_mp4, out_mp4 = t / "b.mp4", t / "r.mp4", t / "o.mp4"
            _write_synthetic_video(base_mp4, base)
            _write_synthetic_video(ref_mp4, fake_ref)
            rep = scs.stitch_segments_into_video(
                base_mp4, masks, [(plans[0], ref_mp4)], out_mp4,
                grow_px=10, feather_px=0, stitch_feather_px=12,
                mask_close_px=3, mask_smooth_frames=3, mask_overrides=overrides,
                color_match=False, fade_frames=2, bin_dir=BIN_DIR,
            )
            self.assertEqual(rep["frames_stitched"], n)
            self.assertEqual(rep["skipped_empty_in_seg"], [])
            st0 = rep["segments_stitch"][0]
            self.assertEqual(st0["effective_grow_px"], scs.scale_px_to_source(10, plans[0]))
            self.assertEqual(st0["effective_feather_px"], scs.scale_px_to_source(12, plans[0]))
            # Verify frame f3 actually got stitched (green > 100 even with fade/soft mask)
            raw3 = subprocess.check_output([
                str(BIN_DIR / "ffmpeg.exe"), "-v", "error", "-i", str(out_mp4),
                "-vf", "select='eq(n,3)'", "-fps_mode", "passthrough",
                "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
            ])
            f3 = np.frombuffer(raw3, dtype=np.uint8).reshape(h, w, 3)
            self.assertGreater(int(f3[64, 80, 1]), 180)
            # Verify frame f0 was faded (~0.5x blend) when fade_frames=2
            raw0 = subprocess.check_output([
                str(BIN_DIR / "ffmpeg.exe"), "-v", "error", "-i", str(out_mp4),
                "-vf", "select='eq(n,0)'", "-fps_mode", "passthrough",
                "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
            ])
            f0 = np.frombuffer(raw0, dtype=np.uint8).reshape(h, w, 3)
            self.assertGreater(int(f0[64, 50, 1]), 100)
            self.assertLess(int(f0[64, 50, 1]), 165)

    def test_ema_color_smoothing_pinhole_close_and_warnings(self):
        # Pinhole close seals a 3x3 hole inside a white mask
        m = np.zeros((64, 64), dtype=np.float32)
        m[16:48, 16:48] = 1.0
        m[30:33, 30:33] = 0.0
        closed = scs.build_soft_alpha(m, grow_px=0, feather_px=0, rim_clamp_px=0, close_px=4)
        self.assertGreater(float(closed[31, 31]), 0.99)

        # EMA color matching damps a single-frame brightness spike
        alpha = scs.build_soft_alpha(m, grow_px=2, feather_px=6, rim_clamp_px=2)
        orig_steady = np.full((64, 64, 3), 100, dtype=np.uint8)
        orig_spike = np.full((64, 64, 3), 180, dtype=np.uint8)
        ref = np.full((64, 64, 3), 100, dtype=np.uint8)
        state: dict[str, np.ndarray] = {}
        _, s0 = scs.match_border_color(ref, orig_steady, alpha, ema_state=state, ema_alpha=0.25)
        _, s1 = scs.match_border_color(ref, orig_spike, alpha, ema_state=state, ema_alpha=0.25)
        self.assertAlmostEqual(s0["mean_shift"], 0.0, delta=0.5)
        self.assertAlmostEqual(s1["mean_shift"], 20.0, delta=1.5)  # 0.25 * 80 instead of full 80 jump

        # scale_px_to_source scales proportionally on both downscale and upscale
        down_seg = scs.SegmentPlan(0, 0, 150, 1024, 640, 1844, 1152, [(0, 0, 1844, 1152)] * 151, 151, 0)
        up_seg = scs.SegmentPlan(1, 200, 210, 1024, 640, 360, 226, [(0, 0, 360, 226)] * 11, 11, 0)
        self.assertEqual(scs.scale_px_to_source(20, down_seg), 36)
        self.assertEqual(scs.scale_px_to_source(20, up_seg), 7)

        # check_segment_warnings catches FILLED_GAPS, UNTRACKED_GAPS, WINDOWED_NO_DD, EDGE_CLIP, and MASK_CLIPPED_BY_BOX
        mv = np.zeros((250, 1152, 1844), dtype=np.uint8)
        mv[0, 2:30, 10:40] = 255
        warns = scs.check_segment_warnings(
            [down_seg, up_seg], mv, filled_frames=[59], diff_diffusion="off", total_frames=250,
        )
        joined = "\n".join(warns)
        for tag in ("DOWNSCALE", "FILLED_GAPS", "UNTRACKED_GAPS", "WINDOWED_NO_DD", "EDGE_CLIP"):
            self.assertIn(tag, joined)

        # Simulate ultrawide car mask overflowing an AR-clamped crop box (guillotine bug)
        wide_mv = np.zeros((5, 1152, 2688), dtype=np.uint8)
        wide_mv[:, 300:1100, 150:2350] = 255  # 2200 px wide
        narrow_seg = scs.SegmentPlan(0, 0, 4, 1152, 704, 1886, 1152, [(330, 0, 2216, 1152)] * 5, 5, 0)
        clip_warns = scs.check_segment_warnings([narrow_seg], wide_mv, total_frames=5)
        self.assertTrue(any("MASK_CLIPPED_BY_BOX" in w and "L=180px" in w and "R=134px" in w for w in clip_warns), clip_warns)

        # 21:9 crop eliminates the guillotine clip completely
        wide_seg = scs.SegmentPlan(0, 0, 4, 1344, 576, 2688, 1152, [(0, 0, 2688, 1152)] * 5, 5, 0)
        no_clip_warns = scs.check_segment_warnings([wide_seg], wide_mv, total_frames=5)
        self.assertFalse(any("MASK_CLIPPED_BY_BOX" in w for w in no_clip_warns), no_clip_warns)

    def test_extract_binarize_mask_keeps_hard_binary_values(self):
        with _make_temp_dir() as tmp:
            t = Path(tmp)
            n, h, w = 6, 128, 128
            base = np.full((n, h, w, 3), 80, dtype=np.uint8)
            masks = np.zeros((n, h, w), dtype=np.uint8)
            for i in range(n):
                masks[i, 40:88, 40:88] = 255
            # Put a single-frame empty hole at i=2 repaired by override
            masks[2] = 0
            boxes = [(40, 40, 88, 88) if i != 2 else None for i in range(n)]
            base_mp4 = t / "b.mp4"
            _write_synthetic_video(base_mp4, base)
            plans = scs.plan_floating_segments(boxes, w, h, crop_w=128, crop_h=128, pad_factor=1.5)
            overrides, filled = scs.fill_segment_mask_gaps(masks, plans)
            self.assertEqual(filled, [2])
            c_rgb, c_msk = t / "rgb.mp4", t / "msk.mp4"
            scs.extract_segment_crops(
                base_mp4, masks, plans[0], c_rgb, c_msk,
                mask_overrides=overrides, mask_smooth_frames=3, mask_close_px=3,
                binarize_mask=True, bin_dir=BIN_DIR,
            )
            raw_m = subprocess.check_output([
                str(BIN_DIR / "ffmpeg.exe"), "-v", "error", "-i", str(c_msk),
                "-vf", "select='eq(n,2)'", "-fps_mode", "passthrough",
                "-f", "rawvideo", "-pix_fmt", "gray", "-",
            ])
            arr = np.frombuffer(raw_m, dtype=np.uint8).reshape(128, 128)
            self.assertGreater(int((arr > 200).sum()), 1500)
            # Crisp hard binary mask should have essentially no mid-gray pixels
            self.assertEqual(int(((arr > 20) & (arr < 235)).sum()), 0)

    def test_lora_presets_command_generation_and_guard(self):
        with _make_temp_dir() as tmp:
            t = Path(tmp)
            # ref2v_turbo8 -> single comfyui_bf16 branch LoRA, 8 steps (9 knots)
            cmd_t8 = scs.build_tela_refine_command(
                models=Path(r"M:\Models"), bin_dir=BIN_DIR,
                crop_rgb_mp4=t / "rgb.mp4", crop_mask_mp4=t / "msk.mp4",
                prompt_file=t / "p.txt", output_mp4=t / "out.mp4",
                crop_w=896, crop_h=896, frames=90,
                knots=scs.LORA_PRESETS["ref2v_turbo8"]["default_knots"],
                grow_px=20, feather_px=24, denoise=1.0,
                refs=[], lora_preset="ref2v_turbo8",
            )
            models_root = Path(r"M:\Models")
            self.assertIn(f"{models_root / scs.REF2V_TURBO8_LORA}:0.85:branch", cmd_t8)
            self.assertEqual(len(cmd_t8[cmd_t8.index("--knots") + 1].split(",")), 9)

            # ref2v_pdd8 -> overlay:fold + main:branch on tela_models
            cmd_p8 = scs.build_tela_refine_command(
                models=Path(r"M:\Models"), bin_dir=BIN_DIR,
                crop_rgb_mp4=t / "rgb.mp4", crop_mask_mp4=t / "msk.mp4",
                prompt_file=t / "p.txt", output_mp4=t / "out.mp4",
                crop_w=512, crop_h=512, frames=60,
                knots=scs.LORA_PRESETS["ref2v_pdd8"]["default_knots"],
                grow_px=14, feather_px=18, denoise=1.0,
                refs=[], lora_preset="ref2v_pdd8",
            )
            self.assertIn(f"{scs.DEFAULT_TELA_MODELS / scs.REF2V_PDD8_OVERLAY}:1:fold", cmd_p8)
            self.assertIn(f"{scs.DEFAULT_TELA_MODELS / scs.REF2V_PDD8_LORA}:1:branch", cmd_p8)

            # base -> --lora none, 20 steps (21 knots)
            cmd_b = scs.build_tela_refine_command(
                models=Path(r"M:\Models"), bin_dir=BIN_DIR,
                crop_rgb_mp4=t / "rgb.mp4", crop_mask_mp4=t / "msk.mp4",
                prompt_file=t / "p.txt", output_mp4=t / "out.mp4",
                crop_w=512, crop_h=512, frames=60,
                knots=scs.LORA_PRESETS["base"]["default_knots"],
                grow_px=14, feather_px=18, denoise=1.0,
                refs=[], lora_preset="base",
            )
            self.assertEqual(cmd_b[cmd_b.index("--lora") + 1], "none")
            self.assertEqual(len(cmd_b[cmd_b.index("--knots") + 1].split(",")), 21)

            # ref2v_turbo_v4 -> overlay:fold + main:branch, shift 12/3, 6+1 steps (8 knots)
            cmd_v4 = scs.build_tela_refine_command(
                models=Path(r"M:\Models"), bin_dir=BIN_DIR,
                crop_rgb_mp4=t / "rgb.mp4", crop_mask_mp4=t / "msk.mp4",
                prompt_file=t / "p.txt", output_mp4=t / "out.mp4",
                crop_w=896, crop_h=896, frames=90,
                knots=scs.LORA_PRESETS["ref2v_turbo_v4"]["default_knots"],
                grow_px=20, feather_px=0, denoise=1.0,
                refs=[], lora_preset="ref2v_turbo_v4",
            )
            self.assertIn(f"{scs.DEFAULT_TELA_MODELS / scs.REF2V_TURBO_V4_OVERLAY}:1:fold", cmd_v4)
            self.assertIn(f"{scs.DEFAULT_TELA_MODELS / scs.REF2V_TURBO_V4_LORA}:1:branch", cmd_v4)
            self.assertEqual(cmd_v4[cmd_v4.index("--shift") + 1], "12/3")
            self.assertEqual(len(cmd_v4[cmd_v4.index("--knots") + 1].split(",")), 8)

            # base_25 -> --lora none, 25 steps (26 knots)
            cmd_b25 = scs.build_tela_refine_command(
                models=Path(r"M:\Models"), bin_dir=BIN_DIR,
                crop_rgb_mp4=t / "rgb.mp4", crop_mask_mp4=t / "msk.mp4",
                prompt_file=t / "p.txt", output_mp4=t / "out.mp4",
                crop_w=512, crop_h=512, frames=60,
                knots=scs.LORA_PRESETS["base_25"]["default_knots"],
                grow_px=14, feather_px=18, denoise=1.0,
                refs=[], lora_preset="base_25",
            )
            self.assertEqual(cmd_b25[cmd_b25.index("--lora") + 1], "none")
            self.assertEqual(len(cmd_b25[cmd_b25.index("--knots") + 1].split(",")), 26)

            with self.assertRaises(ValueError):
                scs.build_tela_refine_command(
                    models=Path(r"M:\Models"), bin_dir=BIN_DIR,
                    crop_rgb_mp4=t / "rgb.mp4", crop_mask_mp4=t / "msk.mp4",
                    prompt_file=t / "p.txt", output_mp4=t / "out.mp4",
                    crop_w=512, crop_h=512, frames=60,
                    knots=(1.0, 0.0), grow_px=14, feather_px=18, denoise=1.0,
                    refs=[], lora_preset="nonexistent_lora",
                )

            # Custom lora_strength scaling & override across presets
            self.assertEqual(
                scs.resolve_lora_specs("taomate_lms", lora_strength=0.5, models=models_root),
                [
                    f"{models_root / scs.TAOMATE_LORA}:0.5:branch",
                    f"{models_root / scs.LMS_LORA}:0.425:branch",
                ],
            )
            self.assertEqual(
                scs.resolve_lora_specs("ref2v_turbo_v4", lora_strength=0.75, models=models_root),
                [
                    f"{scs.DEFAULT_TELA_MODELS / scs.REF2V_TURBO_V4_OVERLAY}:1:fold",
                    f"{scs.DEFAULT_TELA_MODELS / scs.REF2V_TURBO_V4_LORA}:0.75:branch",
                ],
            )
            self.assertEqual(
                scs.resolve_lora_specs("ref2v_turbo8", lora_strength=0.0, models=models_root),
                ["none"],
            )
            custom_lora = t / "my_custom.safetensors"
            custom_lora.write_bytes(b"lora")
            cmd_custom = scs.build_tela_refine_command(
                models=models_root, bin_dir=BIN_DIR,
                crop_rgb_mp4=t / "rgb.mp4", crop_mask_mp4=t / "msk.mp4",
                prompt_file=t / "p.txt", output_mp4=t / "out.mp4",
                crop_w=512, crop_h=512, frames=60,
                knots=(1.0, 0.0), grow_px=8, feather_px=0, denoise=1.0,
                refs=[], lora_preset="base_25", lora_file=custom_lora, lora_strength=0.65, lora_mode="fold",
            )
            self.assertIn(f"{custom_lora}:0.65:fold", cmd_custom)
            with self.assertRaises(ValueError):
                scs.resolve_lora_specs("taomate_lms", lora_strength=float("nan"))

            # WIDE_MASK_HALO_RISK fires on bloated replace mask with diff_diffusion=off, clears when tightened
            halo_seg = scs.SegmentPlan(0, 0, 10, 1152, 704, 1628, 994, [(0, 0, 1628, 994)] * 11, 11, 0)
            w_halo = scs.check_segment_warnings(
                [halo_seg], diff_diffusion="off", mode="replace", grow_px=24, stitch_grow_px=12, stitch_feather_px=14,
            )
            self.assertTrue(any("WIDE_MASK_HALO_RISK" in w for w in w_halo), w_halo)
            w_tight = scs.check_segment_warnings(
                [halo_seg], diff_diffusion="off", mode="replace", grow_px=6, stitch_grow_px=2, stitch_feather_px=6,
            )
            self.assertFalse(any("WIDE_MASK_HALO_RISK" in w for w in w_tight), w_tight)

            # Flow compile checks for lora_preset default (taomate_lms), lora_strength, custom none, and halo warning
            from tela_flow.packs.sam3_refine import pack as sam3_pack
            c_def = sam3_pack._compile_sam3(
                {"mode": "replace", "track_text": "car", "diff_diffusion": "off", "grow_px": 24, "stitch_grow_px": 12, "stitch_feather_px": 14},
                {"video": {"pending": True}},
                {},
            )
            self.assertEqual(c_def["effective"]["lora_preset"], "taomate_lms")
            self.assertEqual(c_def["effective"]["lora_strength"], -1.0)
            self.assertTrue(any("тёплый жёлтый ореол" in w for w in c_def["warnings"]), c_def["warnings"])

            # Verify promoted RUN B defaults on replace / refine_face and safe remove preset
            c_rb = sam3_pack._compile_sam3({"mode": "replace", "track_text": "car"}, {"video": {"pending": True}}, {})
            eff_rb = c_rb["effective"]
            self.assertEqual((eff_rb["grow_px"], eff_rb["feather_px"], eff_rb["stitch_grow_px"], eff_rb["stitch_feather_px"], eff_rb["mask_close_px"]), (6, 6, 0, 5, 0))
            self.assertEqual((eff_rb["grow_shape"], eff_rb["feather_mode"], eff_rb["diff_diffusion"], eff_rb["diff_diffusion_softness"], eff_rb["mask_token_align"]), ("round", "outward", "on", 0.2, "on"))
            self.assertFalse(any("выбелить" in w for w in c_rb["warnings"]), c_rb["warnings"])
            c_sym = sam3_pack._compile_sam3({"mode": "replace", "track_text": "car", "feather_mode": "symmetric"}, {"video": {"pending": True}}, {})
            self.assertTrue(any("выбелить" in w for w in c_sym["warnings"]), c_sym["warnings"])
            c_rm = sam3_pack._compile_sam3({"mode": "remove", "track_text": "robot"}, {"video": {"pending": True}}, {})
            self.assertEqual((c_rm["effective"]["grow_px"], c_rm["effective"]["feather_px"], c_rm["effective"]["stitch_grow_px"], c_rm["effective"]["stitch_feather_px"]), (18, 10, 4, 10))
            c_opt = sam3_pack._compile_sam3({"mode": "replace", "track_text": "car", "crop_planner": "lp_tracked", "reverse_shot": True}, {"video": {"pending": True}}, {})
            self.assertEqual(c_opt["effective"]["crop_planner"], "lp_tracked")
            self.assertTrue(c_opt["effective"]["reverse_shot"])
            self.assertTrue(any("Reverse Shot" in f["label"] for f in c_opt["features"]), c_opt["features"])
            c_scaled = sam3_pack._compile_sam3(
                {"mode": "replace", "track_text": "car", "lora_preset": "ref2v_turbo_v4", "lora_strength": 0.75},
                {"video": {"pending": True}},
                {},
            )
            self.assertEqual(c_scaled["effective"]["lora_preset"], "ref2v_turbo_v4")
            self.assertEqual(c_scaled["effective"]["lora_strength"], 0.75)
            self.assertTrue(any("×0.75" in f["label"] for f in c_scaled["features"]), c_scaled["features"])
            c_none = sam3_pack._compile_sam3(
                {"mode": "replace", "track_text": "car", "lora_file": "none"},
                {"video": {"pending": True}},
                {},
            )
            self.assertEqual(c_none["effective"]["lora_cli_specs"], ["none"])

    def test_working_mask_preview_mp4_jpg_and_cli_preview_only(self):
        with _make_temp_dir() as tmp:
            t = Path(tmp)
            n, h, w = 8, 192, 320
            base = np.full((n, h, w, 3), 80, dtype=np.uint8)
            masks = np.zeros((n, h, w), dtype=np.uint8)
            masks[:, 60:140, 40:260] = 255
            base_mp4 = t / "base.mp4"
            _write_synthetic_video(base_mp4, base)
            npz_path = t / "m.npz"
            np.savez_compressed(str(npz_path), masks=masks, width=np.int32(w), height=np.int32(h), fps=np.float32(24.0))

            # 1. Direct clipped preview should flag every frame as clipped and write valid MP4 + JPG
            narrow_plan = scs.SegmentPlan(0, 0, n - 1, 160, 160, 180, 180, [(70, 0, 250, 180)] * n, n, 0)
            c_jpg, c_mp4 = t / "clip.jpg", t / "clip.mp4"
            rep_clip = scs.render_working_mask_preview(
                base_mp4, masks, [narrow_plan], out_jpg=c_jpg, out_mp4=c_mp4,
                gen_grow_px=8, gen_feather_px=0, stitch_grow_px=6, stitch_feather_px=10,
                bin_dir=BIN_DIR,
            )
            self.assertTrue(c_jpg.is_file() and c_jpg.stat().st_size > 1000)
            self.assertTrue(c_mp4.is_file() and c_mp4.stat().st_size > 1000)
            self.assertEqual(len(rep_clip["clipped_frames"]), n)
            p_mp4 = scs.probe_video(c_mp4, BIN_DIR / "ffprobe.exe")
            self.assertEqual(p_mp4["frames"], n)

            # 2. CLI --preview-only exits 0 without creating target output MP4
            out_target = t / "should_not_exist.mp4"
            p_file = t / "prompt.txt"
            p_file.write_text("test\n", encoding="utf-8")
            rc = scs.main([
                "run", "--input", str(base_mp4), "--masks", str(npz_path),
                "--mode", "replace", "--prompt-file", str(p_file),
                "--output", str(out_target), "--work-dir", str(t / "work"),
                "--crop-size", "320x192", "--pad-factor", "1.2",
                "--grow-px", "6", "--feather-px", "0", "--stitch-feather-px", "10",
                "--preview-only", "--bin", str(BIN_DIR),
            ])
            self.assertEqual(rc, 0)
            self.assertFalse(out_target.exists())
            pv_mp4 = t / "should_not_exist_mask_preview.mp4"
            pv_jpg = t / "should_not_exist_mask_preview.jpg"
            self.assertTrue(pv_mp4.is_file() and pv_jpg.is_file())

    def test_lp_tracked_planner_outward_alpha_and_reverse_shot_roundtrip(self):
        # 1. Outward feather keeps object core at strictly 1.0 (no inward erosion/bleaching).
        m = np.zeros((96, 96), dtype=np.float32)
        m[30:66, 30:66] = 1.0
        a_out = scs.build_soft_alpha(m, grow_px=4, feather_px=8, rim_clamp_px=0, grow_shape="round", feather_mode="outward")
        self.assertGreaterEqual(float(a_out[30:66, 30:66].min()), 0.9999)
        self.assertGreater(float(a_out[24, 48]), 0.1)
        self.assertLess(float(a_out[24, 48]), 0.999)
        self.assertEqual(float(a_out[0, 0]), 0.0)

        # 2. LP tracked planner: hard containment, steady box with minimal pan travel, exact AR, handles single-frame & infeasible AR.
        boxes = []
        for i in range(40):
            cx = 220 + i * 10 + (18 if i % 2 == 0 else -18)
            cy = 240 + (10 if i % 3 == 0 else -10)
            if i == 15:
                boxes.append(None)  # gap
            else:
                boxes.append((cx - 35, cy - 30, cx + 35, cy + 30))
        lp_plans = scs.plan_floating_segments(
            boxes, 1000, 600, crop_w=512, crop_h=512, pad_factor=1.6, max_gap=4, planner="lp_tracked",
            lp_movement_cost=1.0, lp_min_padding=0.7,
        )
        self.assertEqual(len(lp_plans), 1)
        seg = lp_plans[0]
        self.assertEqual(seg.src_box_w, seg.src_box_h)
        for i, b in enumerate(boxes):
            rx0, ry0, rx1, ry1 = seg.rects[i]
            self.assertGreaterEqual(rx0, 0)
            self.assertGreaterEqual(ry0, 0)
            self.assertLessEqual(rx1, 1000)
            self.assertLessEqual(ry1, 600)
            if b is not None:
                self.assertLessEqual(rx0, b[0])
                self.assertLessEqual(ry0, b[1])
                self.assertGreaterEqual(rx1, b[2])
                self.assertGreaterEqual(ry1, b[3])
        # Single-frame span & infeasible ultrawide fallback must not crash
        p1 = scs.plan_floating_segments([(50, 50, 120, 120)], 400, 300, crop_w=256, crop_h=256, planner="lp_tracked")
        self.assertEqual(len(p1), 1)
        p_wide = scs.plan_floating_segments([(0, 100, 990, 200)] * 5, 1000, 400, crop_w=512, crop_h=512, planner="lp_tracked")
        self.assertEqual((p_wide[0].src_box_w, p_wide[0].src_box_h), (400, 400))

        # 3. Reverse-shot pad & unreverse exact frame-order roundtrip
        with _make_temp_dir() as tmp:
            t = Path(tmp)
            n = 12
            padded = scs.h3_padded_frames(n)
            self.assertEqual(padded, 22)
            frames = np.zeros((padded, 64, 64, 3), dtype=np.uint8)
            for i in range(n):
                frames[i, :, :, 0] = min(255, i * 20)
                frames[i, :, :, 1] = 255 - min(255, i * 20)
            for i in range(n, padded):
                frames[i] = frames[n - 1]
            src_mp4 = t / "src.mp4"
            rev_mp4 = t / "rev.mp4"
            unrev_mp4 = t / "unrev.mp4"
            _write_synthetic_video(src_mp4, frames)
            scs.reverse_segment_video_and_pad(src_mp4, rev_mp4, n, padded, is_mask=False, fps=24.0, bin_dir=BIN_DIR)
            p_rev = scs.probe_video(rev_mp4, BIN_DIR / "ffprobe.exe")
            self.assertEqual(p_rev["frames"], padded)
            raw_rev = subprocess.check_output([
                str(BIN_DIR / "ffmpeg.exe"), "-nostdin", "-v", "error", "-i", str(rev_mp4),
                "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
            ])
            r_arr = np.frombuffer(raw_rev, dtype=np.uint8).reshape(padded, 64, 64, 3)
            # First reversed frame must be original frame 11 (R~220), padded tail must match original frame 0 (R~0)
            self.assertGreater(int(r_arr[0, 32, 32, 0]), 205)
            self.assertLess(int(r_arr[n - 1, 32, 32, 0]), 15)
            self.assertLess(int(r_arr[padded - 1, 32, 32, 0]), 15)
            scs.unreverse_segment_video(rev_mp4, unrev_mp4, n, fps=24.0, bin_dir=BIN_DIR)
            p_un = scs.probe_video(unrev_mp4, BIN_DIR / "ffprobe.exe")
            self.assertEqual(p_un["frames"], n)
            raw_un = subprocess.check_output([
                str(BIN_DIR / "ffmpeg.exe"), "-nostdin", "-v", "error", "-i", str(unrev_mp4),
                "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
            ])
            u_arr = np.frombuffer(raw_un, dtype=np.uint8).reshape(n, 64, 64, 3)
            self.assertLess(int(u_arr[0, 32, 32, 0]), 15)
            self.assertGreater(int(u_arr[n - 1, 32, 32, 0]), 205)

    def test_causal_overlap_components_combined_mp_and_frame_range(self):
        # 1. Causal overlap count snaps cleanly to {9, 5, 1, 0} and respects adjacency & 124f window cap.
        s0 = scs.SegmentPlan(0, 0, 115, 512, 512, 512, 512, [(0, 0, 512, 512)] * 116, 116, 0)
        s1_fit = scs.SegmentPlan(1, 116, 230, 512, 512, 512, 512, [(0, 0, 512, 512)] * 115, 115, 0)
        s1_tight = scs.SegmentPlan(1, 116, 233, 512, 512, 512, 512, [(0, 0, 512, 512)] * 118, 118, 0)
        s1_gap = scs.SegmentPlan(1, 120, 200, 512, 512, 512, 512, [(0, 0, 512, 512)] * 81, 81, 0)
        self.assertEqual(scs.compute_causal_overlap_count(s0, s1_fit, 9), 9)
        self.assertEqual(scs.compute_causal_overlap_count(s0, s1_tight, 9), 5)
        self.assertEqual(scs.compute_causal_overlap_count(s0, s1_gap, 9), 0)
        self.assertEqual(scs.compute_causal_overlap_count(None, s1_fit, 9), 0)
        self.assertEqual(scs.compute_causal_overlap_count(s0, s1_fit, 0), 0)

        # 2. Mask cleanup `components` mode drops small+short noise, keeps long-lived thin and subject blobs.
        mc = np.zeros((6, 80, 80), dtype=np.uint8)
        mc[:, 20:50, 20:50] = 255          # main subject (area=900, 6f)
        mc[:, 5:10, 5:15] = 255            # thin persistent prop (area=50, 6f)
        mc[2, 65:70, 65:75] = 255          # small 1-frame flash (area=50, 1f)
        cleaned, drop_c, drop_p = scs.cleanup_mask_components(mc, min_area=40, min_frames=3)
        self.assertEqual(drop_c, 1)
        self.assertEqual(drop_p, 50)
        self.assertEqual(int(cleaned[2, 67, 70]), 0)
        self.assertEqual(int(cleaned[2, 7, 10]), 255)
        self.assertEqual(int(cleaned[2, 30, 30]), 255)

        # 3. `combined` static planner encloses full motion range with zero pan.
        boxes = [(20 + i * 10, 30, 60 + i * 10, 80) for i in range(10)]
        comb = scs.plan_floating_segments(boxes, 320, 240, crop_w=128, crop_h=128, pad_factor=1.2, planner="combined")
        self.assertEqual(len(comb), 1)
        self.assertEqual(len(set(comb[0].rects)), 1)
        rx0, ry0, rx1, ry1 = comb[0].rects[0]
        self.assertLessEqual(rx0, 20)
        self.assertGreaterEqual(rx1, 150)

        # 4. Megapixel floor & auto resize rule (positive mp never downscales, grid 32).
        self.assertEqual(scs.resolve_crop_size_for_megapixels(1024, 1024, 0.5, mult=32), (1024, 1024))
        up_w, up_h = scs.resolve_crop_size_for_megapixels(512, 512, 1.0, mult=32)
        self.assertEqual((up_w, up_h), (1024, 1024))
        small = np.full((64, 64, 3), 128, dtype=np.uint8)
        self.assertEqual(scs.resize_rgb_frame(small, 128, 128, "auto").shape, (128, 128, 3))
        self.assertEqual(scs.resize_rgb_frame(small, 32, 32, "auto").shape, (32, 32, 3))

        # 5. Python-slice frame range parser + `.npz` archive roundtrip.
        self.assertEqual(scs.parse_frame_ranges("0:3, -1, 6:10:2", 12), [0, 1, 2, 6, 8, 11])
        with self.assertRaises(ValueError):
            scs.parse_frame_ranges("20", 12)
        with _make_temp_dir() as tmp:
            t = Path(tmp)
            out_npz = t / "range.npz"
            info = scs.build_frame_range_masks_npz(64, 48, 12, "0:3, 10:end", out_npz)
            self.assertEqual(info["masked_frames"], 5)
            with np.load(str(out_npz)) as d:
                self.assertEqual(int(d["masks"][0].min()), 255)
                self.assertEqual(int(d["masks"][5].max()), 0)
                self.assertEqual(int(d["masks"][11].min()), 255)

            # 6. Causal continuation crop extraction (9f context mask=0 + prev refined pixels + active BASE).
            n_tot, h, w = 16, 128, 160
            base = np.full((n_tot, h, w, 3), 40, dtype=np.uint8)
            masks = np.zeros((n_tot, h, w), dtype=np.uint8)
            masks[:, 32:96, 40:120] = 255
            base_mp4 = t / "base.mp4"
            _write_synthetic_video(base_mp4, base)
            prev_ref = np.full((10, 128, 160, 3), [220, 30, 30], dtype=np.uint8)
            prev_mp4 = t / "prev_ref.mp4"
            _write_synthetic_video(prev_mp4, prev_ref)
            p_seg = scs.SegmentPlan(0, 0, 9, 160, 128, 160, 128, [(0, 0, 160, 128)] * 10, 10, 0)
            c_seg = scs.SegmentPlan(1, 10, 15, 160, 128, 160, 128, [(0, 0, 160, 128)] * 6, 6, 0)
            ctx_rgb, ctx_msk = t / "ctx_rgb.mp4", t / "ctx_msk.mp4"
            tot = scs.extract_continuation_context_crops(
                base_mp4, masks, p_seg, prev_mp4, c_seg, 9, ctx_rgb, ctx_msk,
                stitch_grow_px=0, stitch_feather_px=0, bin_dir=BIN_DIR,
            )
            self.assertEqual(tot, 15)
            p_ctx = scs.probe_video(ctx_rgb, BIN_DIR / "ffprobe.exe")
            self.assertEqual(p_ctx["frames"], scs.h3_padded_frames(15))
            raw_r = np.frombuffer(subprocess.check_output([
                str(BIN_DIR / "ffmpeg.exe"), "-nostdin", "-v", "error", "-i", str(ctx_rgb),
                "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
            ]), dtype=np.uint8).reshape(p_ctx["frames"], 128, 160, 3)
            raw_m = np.frombuffer(subprocess.check_output([
                str(BIN_DIR / "ffmpeg.exe"), "-nostdin", "-v", "error", "-i", str(ctx_msk),
                "-f", "rawvideo", "-pix_fmt", "gray", "-",
            ]), dtype=np.uint8).reshape(p_ctx["frames"], 128, 160)
            # Leading 9 context frames must carry prev_seg red inside mask AND strictly mask=0
            self.assertGreater(int(raw_r[8, 64, 80, 0]), 180)
            self.assertEqual(int(raw_m[:9].max()), 0)
            # Frame 9 (first active frame) must carry dark gray BASE AND active mask=255
            self.assertLess(int(raw_r[9, 64, 80, 0]), 70)
            self.assertGreater(int(raw_m[9, 64, 80]), 240)

    def test_sam3_auto_selects_mt_fp16_decoder_without_host_leak(self):
        with _make_temp_dir() as tmp:
            t = Path(tmp)
            models = t / "models"
            enc = models / scs.VIDEO_VAE
            dec_i8 = models / scs.VIDEO_VAE_DEC
            enc.parent.mkdir(parents=True, exist_ok=True)
            dec_i8.parent.mkdir(parents=True, exist_ok=True)
            enc.write_bytes(b"enc")
            dec_i8.write_bytes(b"dec")
            cmd_fb = scs.build_tela_refine_command(
                models=models, bin_dir=BIN_DIR,
                crop_rgb_mp4=t / "rgb.mp4", crop_mask_mp4=t / "m.mp4",
                prompt_file=t / "p.txt", output_mp4=t / "o.mp4",
                crop_w=512, crop_h=512, frames=22,
                knots=(0.75, 0.5, 0.25, 0.0), grow_px=6, feather_px=6,
                denoise=0.75, refs=[], seed=1, device=0,
            )
            self.assertEqual(cmd_fb[cmd_fb.index("--video-vae-decode") + 1], str(dec_i8))
            self.assertIn("vae-video-dec=int8:bf16", cmd_fb)

            mt = models / scs.VIDEO_VAE_MT_FP16
            mt.parent.mkdir(parents=True, exist_ok=True)
            mt.write_bytes(b"mt")
            cmd_mt = scs.build_tela_refine_command(
                models=models, bin_dir=BIN_DIR,
                crop_rgb_mp4=t / "rgb.mp4", crop_mask_mp4=t / "m.mp4",
                prompt_file=t / "p.txt", output_mp4=t / "o.mp4",
                crop_w=512, crop_h=512, frames=22,
                knots=(0.75, 0.5, 0.25, 0.0), grow_px=6, feather_px=6,
                denoise=0.75, refs=[], seed=1, device=0,
            )
            self.assertEqual(cmd_mt[cmd_mt.index("--video-vae") + 1], str(enc))
            self.assertEqual(cmd_mt[cmd_mt.index("--video-vae-decode") + 1], str(mt))
            self.assertIn("vae-video-dec=fp16", cmd_mt)

    def test_flat_grey_auto_reverse_small_segments_and_relay_4k1_pad(self):
        from tools import relay_video as rv

        self.assertEqual(rv.compute_relay_pad_count(360), 1)
        self.assertEqual(rv.compute_relay_pad_count(361), 0)
        self.assertEqual(rv.compute_relay_pad_count(357), 0)
        self.assertEqual(rv.compute_relay_pad_count(362), 3)
        self.assertEqual(rv.compute_relay_pad_count(1), 0)

        self.assertEqual(scs.resolve_grey_params("grey_mannequin"), (0.45, 0.45, 7.5))
        self.assertEqual(scs.resolve_grey_params("flat_grey"), (0.52, 0.12, 12.0))
        self.assertEqual(scs.resolve_grey_params("flat_grey", base_gray=0.6), (0.6, 0.12, 12.0))

        # Entry frame heavily occluded (10x10) vs exit frame unoccluded (80x80) -> auto reverse ON.
        m = np.zeros((20, 200, 200), dtype=np.uint8)
        m[0, 10:20, 10:20] = 255
        for fi in range(1, 10):
            m[fi, 40:120, 40:120] = 255
        # Small segment 15..19 (30x30 px at 100x100 work res).
        m[15:20, 60:90, 60:90] = 255
        self.assertTrue(scs.should_auto_reverse_shot(m, 0, 9))
        self.assertFalse(scs.should_auto_reverse_shot(m, 15, 19))
        small = scs.detect_small_object_segments(m, 100, 100, min_px=25, max_gap=2)
        self.assertEqual(len(small), 1)
        self.assertEqual((small[0]["start_frame"], small[0]["end_frame"]), (15, 19))

        # Verify dry-run CLI accepts all new OpenJutsu hybrid flags cleanly.
        with _make_temp_dir() as tmp:
            t = Path(tmp)
            p_out = subprocess.check_output([
                sys.executable, "-X", "utf8", str(ROOT / "tools" / "h3_sam3_crop_stitch.py"), "run",
                "--input", str(t / "in.mp4"), "--prompt-file", str(t / "p.txt"), "--output", str(t / "out.mp4"),
                "--replace-mode", "flat_grey", "--full-frame", "--work-size", "1344x576",
                "--upscale-composite", "relayvsr_x2", "--reverse-shot-auto",
                "--lora-preset", "base_25", "--dry-run",
            ], text=True)
            info = json.loads(p_out)
            self.assertEqual(info["replace_mode"], "flat_grey")
            self.assertEqual(info["grey_params"], [0.52, 0.12, 12.0])
            self.assertEqual(info["work_size"], "1344x576")
            self.assertEqual(info["upscale_composite"], "relayvsr_x2")
            self.assertTrue(info["reverse_shot_auto"])
            self.assertEqual(info["grow_px"], 10)
            self.assertEqual(info["feather_px"], 10)

        # Verify full-frame resize+pad helper and native composite keep empty frames bit-identical.
        with _make_temp_dir() as tmp:
            t = Path(tmp)
            frames = np.full((10, 64, 128, 3), 50, dtype=np.uint8)
            orig_mp4 = t / "orig.mp4"
            _write_synthetic_video(orig_mp4, frames)
            masks_nat = np.zeros((10, 64, 128), dtype=np.uint8)
            masks_nat[:5, 16:48, 32:96] = 255
            work_mp4 = t / "work.mp4"
            wm, orig_f, pad_t = scs.prepare_full_frame_working_inputs(orig_mp4, masks_nat, 64, 32, work_mp4, bin_dir=BIN_DIR)
            self.assertEqual((orig_f, pad_t, wm.shape), (10, 12, (22, 32, 64)))
            self.assertEqual(scs.probe_video(work_mp4, BIN_DIR / "ffprobe.exe")["frames"], 22)
            gen_mp4 = t / "gen.mp4"
            _write_synthetic_video(gen_mp4, np.full((10, 32, 64, 3), [200, 20, 20], dtype=np.uint8))
            comp_mp4 = t / "comp.mp4"
            rep = scs.composite_upscaled_onto_native(orig_mp4, gen_mp4, masks_nat, comp_mp4, grow_px=2, feather_px=2, bin_dir=BIN_DIR)
            self.assertEqual((rep["composited_frames"], rep["restored_orig_frames"]), (5, 5))
            self.assertEqual(scs.probe_video(comp_mp4, BIN_DIR / "ffprobe.exe")["frames"], 10)


if __name__ == "__main__":
    unittest.main()
