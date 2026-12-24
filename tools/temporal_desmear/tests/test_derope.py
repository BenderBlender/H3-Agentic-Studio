"""CPU-only unit tests for tools/temporal_desmear/derope_port.py (MAINodes De-RoPE port).

Run: work\\regenerate\\python\\python.exe -m unittest tools.temporal_desmear.tests.test_derope -v
  or: work\\regenerate\\python\\python.exe tools\\temporal_desmear\\tests\\test_derope.py
"""
from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import derope_port as dp  # noqa: E402


def synthetic_latent(t_lat=37, h=6, w=10, burst=(14, 24), seed=0):
    """Smooth low-frequency sinusoidal latent motion with a violent zig-zag in tokens [burst)."""
    g = np.random.default_rng(seed)
    base = g.standard_normal((24, 1, h, w)).astype(np.float32)
    amp = 0.05 * g.standard_normal((24, 1, h, w)).astype(np.float32)
    t = np.arange(t_lat, dtype=np.float32)[None, :, None, None]
    # Non-zero smooth |d3| everywhere outside burst; 10-token burst covers >= 25% of 37 tokens cleanly.
    z = base + amp * np.sin(0.25 * t)
    for k in range(*burst):
        z[:, k] += (4.0 if k % 2 else -4.0) * np.abs(g.standard_normal((24, h, w))).astype(np.float32)
    return torch.from_numpy(z)[None]          # [1,24,T,h,w]


class OracleTest(unittest.TestCase):
    def test_token_clock(self):
        # (1,4,4,4,4) per 17 frames; 124 frames <-> 37 tokens
        self.assertEqual([dp._tok_start_frame(t) for t in range(7)], [0, 1, 5, 9, 13, 17, 18])
        self.assertEqual(dp._token_count(124), 37)
        self.assertEqual(dp._legal_ceil(124), 124)
        self.assertEqual(dp._legal_ceil(125), 141)
        self.assertEqual(dp._legal_ceil(10), 39)      # k >= 2 clamp of the original

    def test_jerk_oracle_finds_burst(self):
        z = synthetic_latent()
        o = dp.jerk_oracle(z, 124)
        holds, tok = o["hold_map"]["holds"], np.array(o["token_holds"])
        self.assertEqual(len(holds), 124)
        self.assertEqual(len(tok), 37)
        self.assertEqual(int(tok.max()), 4)                       # d_max
        hot = np.where(tok == 4)[0]
        self.assertTrue(all(k in hot for k in range(15, 20)), hot)  # burst tokens [15..19] hit d_max
        self.assertTrue(np.all(np.abs(np.diff(tok)) <= 1))         # C1 ramp shoulders
        self.assertEqual(tok[0], 1)
        self.assertEqual(tok[-1], 1)
        # holds are the token value of the frame's token
        for f in range(124):
            self.assertEqual(holds[f], tok[dp._frame_token(f, 37)])
        self.assertIn("frames held, peak x4", o["report"])

    def test_phase_norm_and_quantile(self):
        prof = dp.jerk_profile(synthetic_latent())
        for ph in range(5):
            self.assertAlmostEqual(float(prof[ph::5].mean()), 1.0, places=5)
        # q=0.75: at least a quarter of tokens get d_max before bridge/ramp
        thr = np.quantile(prof, 0.75)
        self.assertGreaterEqual(int((prof >= thr).sum()), math.ceil(0.25 * 37) - 1)

    def test_abstain_flat(self):
        o = dp.jerk_oracle(synthetic_latent(), 124, abstain_below=1e6)
        self.assertEqual(o["hold_map"]["holds"], [1] * 124)

    def test_manual_gate(self):
        o = dp.jerk_oracle(synthetic_latent(), 124)
        m = dp.manual_hold_map(124, "0-40", oracle_holds=o["hold_map"]["holds"])
        self.assertEqual(len(m["hold_map"]["holds"]), 124)
        self.assertTrue(all(h == 1 for h in m["hold_map"]["holds"][60:]))
        solo = dp.manual_hold_map(124, "36-60:3")
        self.assertEqual(max(solo["hold_map"]["holds"]), 3)


class SmearRecoverTest(unittest.TestCase):
    def _roundtrip(self, holds, n=124):
        frames = np.random.default_rng(1).integers(0, 255, (n, 4, 6, 3), dtype=np.uint8)
        plan = dp.time_smear_plan(n, holds)
        L = plan["length"]
        self.assertEqual((L - 5) % 17, 0)
        self.assertEqual(L, sum(plan["hold_map_used"]["holds"]))
        self.assertEqual(len(plan["index"]), L)
        smeared = frames[plan["index"]]
        rec = smeared[dp.exact_recover_indices(plan["hold_map_used"]["holds"], L)]
        self.assertEqual(rec.shape, frames.shape)
        self.assertTrue(np.array_equal(rec, frames))
        return plan

    def test_oracle_map_roundtrip(self):
        holds = dp.jerk_oracle(synthetic_latent(), 124)["hold_map"]["holds"]
        plan = self._roundtrip(holds)
        self.assertGreater(plan["length"], 124)

    def test_no_holds_identity(self):
        plan = self._roundtrip([1] * 124)
        self.assertEqual(plan["length"], 124)
        self.assertTrue(np.array_equal(plan["index"], np.arange(124)))
        self.assertEqual(plan["tail_pad_frames"], 0)

    def test_tail_pad_in_last_hold(self):
        holds = [1] * 100 + [2] * 24            # 148 -> 158? expand_to_end no-op (ends in expansion)
        plan = dp.time_smear_plan(124, holds)
        used = plan["hold_map_used"]["holds"]
        self.assertEqual(used[:-1], holds[:-1])
        self.assertEqual(used[-1], holds[-1] + plan["tail_pad_frames"])
        self._roundtrip(holds)

    def test_expand_to_end_rewrite(self):
        holds = [1] * 90 + [3] * 24 + [1] * 10   # short rate-1 tail after an expansion -> lifted
        plan = dp.time_smear_plan(124, holds)
        self.assertIsNotNone(plan["expand_to_end_note"])
        used = plan["hold_map_used"]["holds"]
        self.assertTrue(all(h >= 3 for h in used[90:]))
        self.assertEqual(plan["tail_pad_frames"], 0)
        self._roundtrip(holds)
        # long rest tail (> 17) is left alone
        holds2 = [1] * 60 + [3] * 24 + [1] * 40
        self.assertIsNone(dp.time_smear_plan(124, holds2)["expand_to_end_note"])
        self._roundtrip(holds2)

    def test_uniform(self):
        plan = dp.time_smear_plan(124, None, dilation=4)
        self.assertEqual(plan["length"], dp._legal_ceil(496))


class AudioTest(unittest.TestCase):
    SR = 48000

    def _tone(self, n_frames, freq=440.0):
        n = int(round(n_frames / 24 * self.SR))
        t = torch.arange(n) / self.SR
        return torch.stack([torch.sin(2 * math.pi * freq * t), 0.5 * torch.sin(2 * math.pi * freq * t)])

    def _peak_hz(self, x):
        spec = np.abs(np.fft.rfft(x[0].numpy()))
        return np.argmax(spec) * self.SR / len(x[0])

    def test_smear_recover_lengths_and_pitch(self):
        holds = dp.jerk_oracle(synthetic_latent(), 124)["hold_map"]["holds"]
        used = dp.time_smear_plan(124, holds)["hold_map_used"]["holds"]
        x = self._tone(124)
        y = dp.audio_smear(x, self.SR, used)
        self.assertEqual(y.shape[1], dp.smear_audio_length(used, self.SR))
        L = sum(used)
        self.assertLessEqual(abs(y.shape[1] - L / 24 * self.SR), len(dp._runs(used)))
        self.assertAlmostEqual(self._peak_hz(y), 440.0, delta=3.0)      # pitch preserved
        r = dp.audio_recover(y, self.SR, used)
        self.assertEqual(r.shape[1], dp.recover_audio_length(used, self.SR))
        self.assertLessEqual(abs(r.shape[1] - x.shape[1]), len(dp._runs(used)))
        self.assertAlmostEqual(self._peak_hz(r), 440.0, delta=3.0)

    def test_identity_map_is_passthrough(self):
        x = self._tone(124)
        y = dp.audio_smear(x, self.SR, [1] * 124)
        self.assertEqual(y.shape[1], x.shape[1])
        self.assertTrue(torch.allclose(y, x))
        r = dp.audio_recover(y, self.SR, [1] * 124)
        self.assertTrue(torch.allclose(r, x))

    def test_reference_mix(self):
        x = self._tone(39)
        ref = self._tone(39, 220.0)
        r = dp.audio_recover(x, self.SR, [1] * 39, reference=ref, reference_mix=1.0)
        self.assertTrue(torch.allclose(r, ref[:, :r.shape[1]]))


class ScheduleTest(unittest.TestCase):
    def test_beta_ppf(self):
        self.assertAlmostEqual(dp.beta_ppf(0.5, 0.6, 0.6), 0.5, places=9)
        self.assertAlmostEqual(dp.beta_ppf(0.5, 1.0, 1.0), 0.5, places=9)   # uniform
        self.assertAlmostEqual(dp.beta_ppf(0.25, 1.0, 1.0), 0.25, places=9)
        self.assertAlmostEqual(dp._betainc(0.3, 2.0, 1.0), 0.09, places=9)   # I_x(2,1) = x^2
        p = dp.beta_ppf(1 / 6, 0.6, 0.6)
        self.assertAlmostEqual(dp.beta_ppf(5 / 6, 0.6, 0.6), 1 - p, places=9)

    def test_inject_schedule(self):
        s = dp.inject_sigmas("beta", 6, 0.45)
        self.assertEqual(s["run_steps"], 3)                      # round(2.7)
        self.assertEqual(len(s["full"]), 7)
        self.assertEqual(s["sigmas"], s["full"][3:])
        self.assertEqual(s["sigmas"][-1], 0.0)
        self.assertAlmostEqual(s["full"][0], 1.0, places=6)
        self.assertAlmostEqual(s["sigmas"][0], 12 * 0.501 / (1 + 11 * 0.501), places=6)   # rint(499.5)=500
        self.assertTrue(all(a > b for a, b in zip(s["sigmas"], s["sigmas"][1:])))
        simple = dp.inject_sigmas("simple", 25, 0.70)
        self.assertEqual(simple["run_steps"], 18)
        self.assertEqual(len(simple["sigmas"]), 19)

    def test_knots_string(self):
        self.assertEqual(dp.knots_string([0.9234, 0.5, 0.0]), "0.923400,0.500000,0")


if __name__ == "__main__":
    unittest.main(verbosity=2)
