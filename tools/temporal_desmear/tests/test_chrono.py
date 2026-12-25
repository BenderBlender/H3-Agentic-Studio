"""CPU-only unit tests for Tela Chrono oracle, mixed-grid VarRoPE span conservation, and burst windowing."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

ROOT_PORT = Path(__file__).resolve().parents[1]
if str(ROOT_PORT) not in sys.path:
    sys.path.insert(0, str(ROOT_PORT))

# chrono_oracle imports cv2/scipy lazily in analyze/splice, or top-level; guard cleanly if running under PY312.
HAS_CV2 = False
try:
    import chrono_oracle  # noqa: E402
    HAS_CV2 = getattr(chrono_oracle, "cv2", None) is not None
except ModuleNotFoundError:
    chrono_oracle = None  # type: ignore


class TestChronoOracle(unittest.TestCase):
    def test_token_frame_spans_124(self):
        spans = chrono_oracle.token_frame_spans(124)
        self.assertEqual(len(spans), 37)
        self.assertEqual(spans[0], (0, 0, 0))
        self.assertEqual(spans[1], (1, 1, 4))
        self.assertEqual(spans[-1], (36, 120, 123))
        covered = sum(f1 - f0 + 1 for _, f0, f1 in spans)
        self.assertEqual(covered, 124)

    def test_vargrid_span_conservation(self):
        n = 124
        mask_lat = np.random.rand(n, 36, 84).astype(np.float32)
        for active in ([], [1], [1, 2, 11, 12, 13, 21, 36], [t for t in range(37) if t % 5 != 0]):
            kinds, idxs, spans, sp_m = chrono_oracle.build_vargrid_plan(active, n, mask_lat)
            self.assertEqual(len(kinds), len(idxs))
            self.assertEqual(len(kinds), len(spans))
            self.assertEqual(sp_m.shape, (len(kinds), 36, 84))
            self.assertAlmostEqual(float(spans.sum()), n * (5.0 / 3.0), places=3)
            # Calm tokens must carry zero spatial mask.
            for k in range(len(kinds)):
                if kinds[k] == 0.0:
                    self.assertEqual(float(sp_m[k].max()), 0.0)

    def test_burst_window_coverage_and_bounds(self):
        n = 124
        active = list(range(10, 22)) + list(range(50, 56)) + [122, 123]
        win_idxs, win_commit = chrono_oracle.plan_burst_windows(active, n, commit=8, before=2, after=2, preserve_first=True)
        self.assertEqual(win_idxs.shape[1], 12)
        self.assertTrue((win_idxs >= 0).all())
        self.assertTrue((win_idxs < n).all())
        covered = set()
        for i in range(len(win_idxs)):
            c_off, c_cnt = int(win_commit[i, 0]), int(win_commit[i, 1])
            for k in range(c_cnt):
                covered.add(int(win_idxs[i, c_off + k]))
        self.assertTrue(set(active).issubset(covered))
        self.assertLessEqual(len(win_idxs), 6)

    def test_select_smeared_slots_clamping_and_static(self):
        n = 124
        scores_static = np.ones((37,), dtype=np.float32) * 1.2
        self.assertEqual(chrono_oracle.select_smeared_slots(scores_static, n, abs_floor=5.0), [])
        scores = np.linspace(4.0, 25.0, 37, dtype=np.float32)
        sel = chrono_oracle.select_smeared_slots(scores, n, burst_q=0.55, min_frac=0.35, max_frac=0.65, abs_floor=5.0)
        sel_4f = [t for t in sel if t % 5 != 0]
        self.assertTrue(len(sel_4f) > 0)
        spans = dict((t, f1 - f0 + 1) for t, f0, f1 in chrono_oracle.token_frame_spans(n))
        frac_4f = sum(spans[t] for t in sel_4f) / float(n)
        self.assertGreaterEqual(frac_4f, 0.30)
        self.assertLessEqual(frac_4f, 0.70)
        # Verify adjacent 1-frame anchor slots (tok % 5 == 0, tok > 0) are pulled in.
        for t in sel_4f:
            if t > 1 and (t - 1) % 5 == 0:
                self.assertIn(t - 1, sel)
            if t + 1 < 37 and (t + 1) % 5 == 0:
                self.assertIn(t + 1, sel)

    @unittest.skipUnless(HAS_CV2, "requires cv2")
    def test_camera_flow_uniform_pan_zeroes_residual(self):
        h, w = 128, 256
        flow = np.empty((h, w, 2), dtype=np.float32)
        flow[..., 0] = 9.0
        flow[..., 1] = -3.0
        # Inject small moving object in center.
        flow[50:78, 110:146, 0] = 25.0
        cam, cam_med = chrono_oracle.estimate_camera_flow(flow, h, w)
        self.assertAlmostEqual(cam_med, float(np.hypot(9.0, -3.0)), delta=0.5)
        res = np.sqrt((flow[..., 0] - cam[..., 0]) ** 2 + (flow[..., 1] - cam[..., 1]) ** 2)
        self.assertLess(float(res[10, 10]), 0.5)     # background zeroed
        self.assertGreater(float(res[64, 128]), 12.0) # foreground preserved

    @unittest.skipUnless(HAS_CV2, "requires cv2/scipy")
    def test_spatial_masks_hole_fill_and_whip_pan(self):
        h, w = 128, 256
        flow = np.zeros((5, h, w), dtype=np.float32)
        luma = np.zeros((5, h, w), dtype=np.float32)
        # Ring on frame 2 -> interior should be filled by binary_fill_holes.
        flow[2, 30:90, 80:160] = 12.0
        flow[2, 48:72, 100:140] = 0.0
        # Whip pan on frame 4 -> whole frame promoted to 1.0.
        flow[4, :, :] = 15.0
        mlat, sm = chrono_oracle.build_spatial_masks(flow, luma, h, w, flow_low=5.0, dilate_px=8, feather_px=12, whip_frac=0.6)
        self.assertEqual(mlat.shape, (5, h // 16, w // 16))
        self.assertEqual(sm.shape, (5, h // 8, w // 8))
        self.assertAlmostEqual(float(mlat[2, 3, 7]), 1.0, places=3)  # filled hole center
        self.assertAlmostEqual(float(mlat[4].min()), 1.0, places=3)   # whip-pan full frame
        self.assertTrue(float(sm[0].max()) >= 0.0)

    def test_select_smeared_slots_keeps_continuous_high_smear(self):
        n = 124
        scores = np.full((37,), 75.0, dtype=np.float32)
        scores[:4] = 2.0  # calm intro
        sel = chrono_oracle.select_smeared_slots(scores, n, burst_q=0.55, max_frac=0.65, abs_floor=18.0, high_smear_floor=36.0)
        for tok in range(4, 37):
            self.assertIn(tok, sel)
        self.assertNotIn(0, sel)
        self.assertNotIn(1, sel)

    def test_plan_dilate_holds_legal_and_capped(self):
        n = 124
        # Continuous heavy motion like L_raw -> capped at 362 (17*21+5).
        scores_heavy = np.full((37,), 85.0, dtype=np.float32)
        scores_heavy[:4] = 1.5
        plan_h = chrono_oracle.plan_dilate_holds(scores_heavy, n, max_dilated_frames=362)
        self.assertEqual(sum(plan_h["holds_used"]), plan_h["n_dilated"])
        self.assertLessEqual(plan_h["n_dilated"], 362)
        self.assertEqual((plan_h["n_dilated"] - 5) % 17, 0)
        self.assertEqual(plan_h["holds_orig"][0], 1)
        self.assertGreaterEqual(max(plan_h["holds_orig"]), 3)
        # Calm clip -> all 1x, minimal legal pad.
        scores_calm = np.full((37,), 3.0, dtype=np.float32)
        plan_c = chrono_oracle.plan_dilate_holds(scores_calm, n, max_dilated_frames=362)
        self.assertEqual(plan_c["held_frames"], 0)
        self.assertEqual(plan_c["n_dilated"], 124)

    def test_build_dilated_token_mask_4d_freezes_1x_tokens(self):
        n = 124
        scores = np.zeros((37,), dtype=np.float32)
        scores[10:15] = 65.0
        plan = chrono_oracle.plan_dilate_holds(scores, n, max_dilated_frames=362)
        mask_lat = np.ones((n, 36, 84), dtype=np.float32) * 0.8
        mask_lat[:, :10, :] = 0.0  # static top band
        vmask = chrono_oracle.build_dilated_token_mask_4d(mask_lat, plan["holds_orig"], plan["holds_used"])
        t_dil = (plan["n_dilated"] - 5) // 17 * 5 + 2
        self.assertEqual(vmask.shape, (t_dil, 36, 84))
        self.assertEqual(float(vmask[0].max()), 0.0)         # f0 calm 1x frozen
        self.assertEqual(float(vmask[:, :10, :].max()), 0.0) # static top band frozen everywhere
        self.assertGreater(float(vmask.max()), 0.75)         # active burst preserved

    @unittest.skipUnless(HAS_CV2, "requires cv2/scipy")
    def test_spatial_masks_traj_union_respects_cuts_and_whip_pan(self):
        h, w = 128, 256
        flow = np.zeros((6, h, w), dtype=np.float32)
        luma = np.zeros((6, h, w), dtype=np.float32)
        flow[2, 40:80, 90:130] = 25.0
        is_cut = np.zeros((6,), dtype=bool)
        is_cut[3] = True  # cut between f2 and f3
        cam_speeds = np.zeros((6,), dtype=np.float32)
        cam_speeds[5] = 30.0  # whip-pan on f5 only
        mlat, _ = chrono_oracle.build_spatial_masks(
            flow, luma, h, w, flow_low=18.0, dilate_px=8, feather_px=8,
            cam_speeds=cam_speeds, whip_speed=24.0, is_cut=is_cut, traj_union=True,
        )
        # f1 shares core with f2 via traj_union; f3 is after a cut and must NOT bleed from f2.
        self.assertGreater(float(mlat[1, 3, 6]), 0.5)
        self.assertLess(float(mlat[3, 3, 6]), 0.35)
        # f5 whip-pan is 1.0 everywhere, f4 must NOT become full-frame 1.0 from f5 donor.
        self.assertAlmostEqual(float(mlat[5].min()), 1.0, places=3)
        self.assertLess(float(mlat[4].mean()), 0.4)

    @unittest.skipUnless(HAS_CV2, "requires cv2")
    def test_camera_flow_homography_perspective_road(self):
        h, w = 160, 320
        yy, xx = np.meshgrid(np.arange(h, dtype=np.float32), np.arange(w, dtype=np.float32), indexing="ij")
        # Perspective camera push + slight yaw/keystone homography.
        H = np.array([[1.03, 0.012, 8.0], [-0.008, 1.025, -4.0], [0.00018, -0.00010, 1.0]], dtype=np.float64)
        denom = H[2, 0] * xx + H[2, 1] * yy + H[2, 2]
        fx = (H[0, 0] * xx + H[0, 1] * yy + H[0, 2]) / denom - xx
        fy = (H[1, 0] * xx + H[1, 1] * yy + H[1, 2]) / denom - yy
        flow = np.stack([fx, fy], axis=-1).astype(np.float32)
        # Central moving object.
        flow[60:100, 130:190, 0] += 18.0
        cam, _ = chrono_oracle.estimate_camera_flow(flow, h, w)
        res = np.sqrt((flow[..., 0] - cam[..., 0]) ** 2 + (flow[..., 1] - cam[..., 1]) ** 2)
        bg = np.ones((h, w), dtype=bool)
        bg[56:104, 126:194] = False
        self.assertLess(float(np.percentile(res[bg], 95)), 0.75)
        self.assertGreater(float(res[80, 160]), 10.0)

    @unittest.skipUnless(HAS_CV2, "requires cv2/scipy")
    def test_spatial_masks_flow_anchored_rejects_static_luma_jitter(self):
        h, w = 128, 256
        flow = np.full((3, h, w), 2.0, dtype=np.float32)
        luma = np.zeros((3, h, w), dtype=np.float32)
        # High luma delta on static road stripe -> must stay 0.
        luma[1, 20:60, 20:90] = 80.0
        # Real moving foreground (produces both optical flow and luma delta) -> must activate.
        flow[1, 40:80, 150:200] = 22.0
        luma[1, 40:80, 150:200] = 35.0
        mlat, _ = chrono_oracle.build_spatial_masks(flow, luma, h, w, flow_low=18.0, luma_thr=48.0, dilate_px=6, feather_px=8)
        self.assertEqual(float(mlat[1, 2:4, 2:5].max()), 0.0)
        self.assertAlmostEqual(float(mlat[1, 3, 10]), 1.0, places=3)

    @unittest.skipUnless(HAS_CV2, "requires cv2")
    def test_bilateral_lab_lock_restores_overexposure_preserves_detail(self):
        h, w = 160, 320
        orig = np.full((h, w, 3), (134, 106, 80), dtype=np.uint8)   # tan asphalt (RGB)
        orig[40:120, 60:180] = (220, 195, 152)                     # cream car hood (RGB)
        rep = np.full((h, w, 3), (148, 120, 94), dtype=np.uint8)     # overexposed asphalt
        rep[40:120, 60:180] = (232, 212, 178)                      # overexposed cream hood
        # Newly de-smeared small dark detail (e.g. tire tread / sharp edge).
        rep[75:83, 115:125] = (35, 35, 40)
        fixed = chrono_oracle.bilateral_lab_lock(orig, rep)
        cream_err = np.abs(fixed[50:70, 70:110].astype(np.float32) - orig[50:70, 70:110].astype(np.float32)).mean()
        asph_err = np.abs(fixed[10:30, 200:300].astype(np.float32) - orig[10:30, 200:300].astype(np.float32)).mean()
        self.assertLess(cream_err, 3.5)
        self.assertLess(asph_err, 3.5)
        self.assertLess(float(fixed[78, 120].mean()), 55.0)

    def test_resolve_max_dilated_frames_multi_window(self):
        # chrono_port imports torch/safetensors; skip gracefully if running under PY310 without torch.
        try:
            import chrono_port  # noqa: E402
        except ModuleNotFoundError as exc:
            self.skipTest(f"requires chrono_port runtime deps ({exc})")
        self.assertEqual(chrono_port.resolve_max_dilated_frames(73, 0), 226)
        self.assertEqual(chrono_port.resolve_max_dilated_frames(124, 0), 362)
        self.assertEqual(chrono_port.resolve_max_dilated_frames(243, 0), 702)
        self.assertEqual(chrono_port.resolve_max_dilated_frames(362, 0), 1042)
        self.assertEqual(chrono_port.resolve_max_dilated_frames(362, 838), 838)

    def test_runner_registers_chrono_trigger(self):
        tools_dir = str(ROOT_PORT.parent)
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        import temporal_desmear_runner as runner  # noqa: E402
        sys_entry = runner.get_system("chrono_trigger")
        self.assertEqual(sys_entry["method"], "chrono")
        self.assertTrue(sys_entry["commercial_ok"])
        self.assertEqual(sys_entry["short_title"], "Chrono Trigger")
        self.assertTrue(runner.check_temporal_desmear_health()["all_ready"])

    def test_plan_dilate_holds_no_interior_3_2_3_chatter(self):
        n = 124
        scores = np.full((37,), 38.0, dtype=np.float32)  # uniform 3x burst -> capped down cleanly
        scores[:2] = 0.0
        plan = chrono_oracle.plan_dilate_holds(scores, n, max_dilated_frames=294)
        td = plan["tok_d"]
        interior_dips = [t for t in range(1, len(td) - 1) if td[t - 1] >= 3 and td[t] == 2 and td[t + 1] >= 3]
        self.assertEqual(interior_dips, [])
        self.assertEqual(sum(plan["holds_used"]), plan["n_dilated"])
        self.assertLessEqual(plan["n_dilated"], 294)

    @unittest.skipUnless(HAS_CV2, "requires cv2/scipy")
    def test_hysteresis_object_whole_growth_and_static_rejection(self):
        h, w = 128, 256
        flow = np.full((3, h, w), 2.0, dtype=np.float32)
        luma = np.zeros((3, h, w), dtype=np.float32)
        # Disconnected static stripe with high luma delta -> must stay 0.
        luma[1, 16:40, 16:64] = 90.0
        # Seed region (wheels/bumper) + connected tracked rigid car body (flow=8.5 >= 18*0.36=6.48).
        flow[1, 50:80, 100:130] = 22.0
        luma[1, 50:80, 100:130] = 40.0
        flow[1, 50:80, 130:180] = 8.5
        mlat, _ = chrono_oracle.build_spatial_masks(
            flow, luma, h, w, flow_low=18.0, luma_thr=48.0, dilate_px=4, feather_px=6, min_area=50,
            flow_grow_ratio=0.36, grow_radius_px=320,
        )
        self.assertEqual(float(mlat[1, 1:3, 1:4].max()), 0.0)
        self.assertAlmostEqual(float(mlat[1, 4, 10]), 1.0, places=3)  # connected body captured whole

    @unittest.skipUnless(HAS_CV2, "requires cv2/scipy")
    def test_whip_pan_hysteresis_and_smooth_splice_envelope(self):
        h, w = 128, 256
        flow = np.zeros((8, h, w), dtype=np.float32)
        luma = np.zeros((8, h, w), dtype=np.float32)
        flow[:, 40:80, 100:140] = 24.0
        # Hovering around whip_speed=24.0 must NOT chatter True/False/True.
        cam_speeds = np.array([25.0, 22.0, 23.0, 25.0, 20.5, 14.0, 10.0, 8.0], dtype=np.float32)
        _, sm = chrono_oracle.build_spatial_masks(
            flow, luma, h, w, flow_low=18.0, cam_speeds=cam_speeds, whip_speed=24.0, dilate_px=6, feather_px=12,
        )
        self.assertAlmostEqual(float(sm[1].mean()), float(sm[0].mean()), delta=0.15)
        self.assertGreater(float(sm[2].mean()), 0.85)
        # Transition out of whip-pan must be smooth (no single-frame cliff > 0.40).
        diffs = [abs(float(sm[f].mean()) - float(sm[f - 1].mean())) for f in range(1, 8)]
        self.assertLess(max(diffs), 0.40)
        # Active envelope ramps cleanly next to inactive f0.
        gated = chrono_oracle.apply_splice_envelope(sm, list(range(1, 8)))
        self.assertEqual(float(gated[0].max()), 0.0)
        self.assertLess(float(gated[1].mean()), float(gated[3].mean()) * 0.65)

    @unittest.skipUnless(HAS_CV2, "requires cv2")
    def test_bilateral_lab_lock_sequence_temporal_stability(self):
        h, w = 128, 256
        orig = np.full((6, h, w, 3), (140, 118, 92), dtype=np.uint8)
        rep = orig.copy()
        for t in range(6):
            shift = 12 if (t % 2 == 0) else -6
            rep[t] = np.clip(orig[t].astype(np.int32) + shift, 0, 255).astype(np.uint8)
        locked = chrono_oracle.bilateral_lab_lock_sequence(orig, rep)
        errs = [float(np.abs(locked[t].astype(np.float32) - orig[t].astype(np.float32)).mean()) for t in range(6)]
        self.assertLess(max(errs), 3.0)
        # Adjacent frames remain tightly consistent in luma.
        luma_step = max(abs(float(locked[t].mean()) - float(locked[t - 1].mean())) for t in range(1, 6))
        self.assertLess(luma_step, 1.5)

    @unittest.skipUnless(HAS_CV2, "requires cv2")
    def test_align_feather_seam_fixes_shifted_edge(self):
        h, w = 128, 256
        rng = np.random.default_rng(7)
        base_tex = rng.integers(85, 165, size=(h, w, 3), dtype=np.uint8)
        orig = chrono_oracle.cv2.GaussianBlur(base_tex, (5, 5), 1.0)
        orig[:, 60:72] = (235, 175, 25)   # sharp vertical yellow stripe (like a sign edge)
        orig[:, 180:192] = (40, 40, 45)
        rep = np.roll(orig, shift=5, axis=1)  # shifted +5 px right
        alpha = np.zeros((h, w), dtype=np.float32)
        alpha[:, 40:100] = 0.25  # outer feather skirt around stripe at x=60..72
        alpha[:, 140:220] = 0.98  # core untouched region
        aligned = chrono_oracle.align_feather_seam(orig, rep, alpha, max_shift_px=12.0)
        err_before = float(np.abs(rep[:, 55:80].astype(np.float32) - orig[:, 55:80].astype(np.float32)).mean())
        err_after = float(np.abs(aligned[:, 55:80].astype(np.float32) - orig[:, 55:80].astype(np.float32)).mean())
        self.assertLess(err_after, err_before * 0.35)

    def test_recover_indices_center_ignores_tail_pad(self):
        try:
            import chrono_port  # noqa: E402
        except ModuleNotFoundError as exc:
            self.skipTest(f"requires chrono_port runtime deps ({exc})")
        holds_orig = [1, 2, 3, 2, 3]
        holds_used = [1, 2, 3, 2, 3 + 12]  # tail_pad = 12 dumped onto last frame
        idx = chrono_port.recover_indices_at(holds_used, 5, pos="center", holds_orig=holds_orig)
        # Frame 4 starts at 1+2+3+2=8; offset uses holds_orig[4]=3 -> (3-1)//2=1 -> index 9 (NOT 8+7=15!)
        self.assertEqual(idx, [0, 1, 4, 6, 9])

    @unittest.skipUnless(HAS_CV2, "requires cv2/scipy")
    def test_border_straddling_u_shape_hole_fill(self):
        h, w = 128, 256
        flow = np.zeros((3, h, w), dtype=np.float32)
        luma = np.zeros((3, h, w), dtype=np.float32)
        # U-shaped moving object touching top frame edge y=0 (arms at x=90..108 and x=130..148, base y=42..60).
        flow[1, 0:60, 90:108] = 24.0
        flow[1, 0:60, 130:148] = 24.0
        flow[1, 42:60, 90:148] = 24.0
        mlat, _ = chrono_oracle.build_spatial_masks(flow, luma, h, w, flow_low=18.0, dilate_px=4, feather_px=6, min_area=50, close_px=5)
        # Interior hollow at (y=20..32 -> lat row 1, x=112..128 -> lat col 7) must be filled to 1.0.
        self.assertAlmostEqual(float(mlat[1, 1, 7]), 1.0, places=3)


if __name__ == "__main__":
    unittest.main()
