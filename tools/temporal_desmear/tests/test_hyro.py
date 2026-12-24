"""CPU unit tests for HyRo34 V3 port (model strict load, forward shape, motion scoring, hold_map)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import hyro_port as hp  # noqa: E402
from vendor.hyro.model import load_upscaler  # noqa: E402


class HyroTimelineTest(unittest.TestCase):
    def test_snap_and_map(self):
        holds, dilated, t_base, t_dil, plan = hp.temporal_insert_map([1] * 124)
        self.assertEqual(len(holds), 124)
        self.assertEqual(dilated, 124)
        self.assertEqual(t_base, 37)
        self.assertEqual(t_dil, 37)
        self.assertEqual(len(plan), 37)
        # Mixed dilation snaps cleanly to 17k+5
        h_in = [1] * 17 + [4] * 17 + [2] * 90
        h_out, dil, tb, td, _ = hp.temporal_insert_map(h_in)
        self.assertEqual((dil - 5) % 17, 0)
        self.assertEqual(td, (dil - 5) // 17 * 5 + 2)
        self.assertEqual(sum(h_out), dil)
        idx = hp.recover_indices(h_out)
        self.assertEqual(len(idx), 124)
        self.assertEqual(idx[0], 0)
        self.assertLess(idx[-1], dil)

    def test_adaptive_dilations(self):
        torch.manual_seed(0)
        z = torch.zeros(1, 24, 37, 8, 8)
        # Localized fast burst in block 2 (tokens 10..14) so q25 stays low (not flagged as a hard cut).
        for t in range(10, 15):
            z[:, :, t, 2:5, 2:5] = torch.randn(1, 24, 3, 3) * (3.0 if t % 2 else -3.0)
        world_len, dils, scores, peaks, gmeans, gates = hp.auto_adaptive_block_dilations(z)
        self.assertEqual(world_len, 124)
        self.assertEqual(len(dils), 8)
        self.assertGreaterEqual(max(dils), 2)
        self.assertEqual(dils[0], 1)

    def test_dilated_token_mask_and_retime_split(self):
        import retime_port as rp
        self.assertEqual(
            rp.split_sigmas_denoise(rp.PIKA_SIGMAS, 0.6),
            [0.923077, 0.8, 0.571429, 0.333333, 0.0],
        )
        h_in = [1] * 17 + [4] * 17 + [1] * 90
        holds, dil, tb, td, _ = hp.temporal_insert_map(h_in)
        mask = hp.build_dilated_token_mask(holds, td, 4, 4)
        self.assertEqual(tuple(mask.shape), (24, td, 4, 4))
        # Block 0 (frames 0..16, all 1x) => tokens 0..4 must be 0.0; block 1 (frames 17..33, all 4x) must be 1.0
        self.assertEqual(float(mask[:, :5].max()), 0.0)
        self.assertEqual(float(mask[:, 5:10].min()), 1.0)
        self.assertTrue(bool((mask == 0.0).any() and (mask == 1.0).any()))


class HyroModelTest(unittest.TestCase):
    def test_strict_load_and_forward_tiny(self):
        if not hp.DEFAULT_WEIGHTS.is_file():
            self.skipTest("V3 weights missing")
        model, info = load_upscaler(hp.DEFAULT_WEIGHTS, device="cpu", dtype=torch.float32)
        self.assertEqual(info["missing"], [])
        self.assertEqual(info["unexpected"], [])
        self.assertTrue(info["native_4x"])
        self.assertTrue(info["has_motion_warp"])
        self.assertTrue(info["has_deghost"])
        self.assertTrue(info["has_c16_head"])
        # Tiny 17+5=22f (7 tokens) -> 2x (39f -> 12 tokens) on 8x8 latent
        x = torch.randn(1, 24, 7, 8, 8)
        src_t = hp.token_centers(7)
        tgt_t = [c / 2.0 for c in hp.token_centers(12)]
        y = model.forward_temporal(
            x, ratio=2.0, needs_temporal=True, source_times=src_t, target_times=tgt_t, t_embed_max=3.0
        )
        self.assertEqual(tuple(y.shape), (1, 24, 12, 8, 8))
        self.assertTrue(torch.isfinite(y).all())


if __name__ == "__main__":
    unittest.main(verbosity=2)
