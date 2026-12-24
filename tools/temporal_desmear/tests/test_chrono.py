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
HAS_CV2 = True
try:
    import chrono_oracle  # noqa: E402
except ModuleNotFoundError:
    HAS_CV2 = False


@unittest.skipUnless(HAS_CV2, "OpenCV/SciPy not installed in this Python env (run under C:\\Python310)")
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


if __name__ == "__main__":
    unittest.main()
