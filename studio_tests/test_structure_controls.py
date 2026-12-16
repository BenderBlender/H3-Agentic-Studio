"""Check the Studio → CLI contract for optional H3 structure control."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import studio.app as studio
from studio_tests.test_ref_image_size import _fake_cfg, _fake_hw_doc


class StructureTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.guide = self.root / "uploads" / "map.mp4"
        self.guide.parent.mkdir()
        self.guide.touch()
        weights = self.root / "cn.safetensors"
        weights.touch()
        for attr, value in (("OUTPUT_DIR", self.root), ("CONTROLNET_MODEL", weights)):
            ctx = patch.object(studio, attr, value)
            ctx.start()
            self.addCleanup(ctx.stop)
        self.hw = _fake_hw_doc()
        self.hw.update(tela_version="0.5.20", available_dit=["minimax_h3_ref2va_pruned_int8_convrot.safetensors"])
        self.opts = dict(video_pipeline="standard", video_submode="multiref", prompt="test",
                         ref_items=["a.mp4", "b.png", "b.png"], ref_image_size="comfy_match",
                         checkpoint=self.hw["available_dit"][0], lora="none", steps=8, cfg=1.0, seconds=5,
                         audio_mode="generate", window_mode="off")

    def plan(self, **changes):
        req = studio.VideoGenReq(**(self.opts | changes))
        return studio.compile_video_plan(req, _fake_cfg(), self.hw, is_preview=True)

    def test_optional(self):
        before = self.plan()["cmd"]
        self.assertNotIn("--control", before)
        self.assertFalse(any(v.endswith(":prompt") for v in before))
        plan = self.plan(control_path=str(self.guide), control_strength=1.2, control_end=.75, prompt_only_refs=[0,2])
        args = plan["cmd"]
        self.assertFalse(plan["has_hard_errors"], plan["conflicts"])
        self.assertEqual([args[i+1] for i,v in enumerate(args) if v=="--ref"],["b.png","b.png:prompt","a.mp4:prompt"])
        self.assertEqual(args[args.index("--control")+1],str(self.guide))
        self.assertTrue(args[args.index("--controlnet")+1].endswith("cn.safetensors:1.2:0:0.75"))
        self.assertNotIn("--window-frames",args)

    def test_bad_parameters(self):
        for changes, code in [
            (dict(control_start=.75, control_end=.5), "control_range"),
            (dict(control_path=str(self.root / "missing.mp4")), "control_file"),
            (dict(control_strength=-1), "control_range"),
            (dict(step_cache="tea"), "control_cache"),
            (dict(facefix=True), "control_facefix"),
            (dict(extra_args="--ref-tokens codec"), "control_extra"),
            (dict(ref_cache="dna"), "control_cache"),
            (dict(dit_quant="w4a8"), "control_precision"),
            (dict(checkpoint="minimax-h3-ref2va-int4.safetensors"), "control_ckpt"),
            (dict(prompt_only_refs=[3]), "prompt_only_index"),
            (dict(prompt_only_refs=[0],ref_items=["a.wav"]), "prompt_only_index"),
            (dict(prompt_only_refs=[0],ref_vlm_drop="on"), "prompt_only_drop"),
            (dict(video_submode="standard"), "control_mode"),
            (dict(video_pipeline="open_h3_regenerate"), "regenerate_control"),
        ]:
            with self.subTest(code=code):
                plan = self.plan(**({"control_path": str(self.guide)} | changes))
                self.assertIn(code,[c["id"] for c in plan["conflicts"] if c["hard"]])

    def test_missing_patch(self):
        with patch.object(studio, "CONTROLNET_MODEL", self.root/"missing"):
            p=self.plan(control_path=str(self.guide))
            self.assertIn("control_weights",[c["id"] for c in p["conflicts"]])

    def test_video_ref_tokens_codecopsd_and_pcrg(self):
        codec_dir = self.root / "loras"
        codec_dir.mkdir(exist_ok=True)
        codec_w = codec_dir / "codecopsd_minimax_h3_ref2va.safetensors"
        codec_w.touch()
        cfg = _fake_cfg() | {"models_dir": str(self.root)}
        hw = self.hw | {"codec_gazer": True}

        req_ok = studio.VideoGenReq(**(self.opts | {"steps": 20, "ref_tokens": "codec", "use_codecopsd": True}))
        plan_ok = studio.compile_video_plan(req_ok, cfg, hw, is_preview=True)
        args = plan_ok["cmd"]
        self.assertFalse(plan_ok["has_errors"], plan_ok["conflicts"])
        self.assertIn("--ref-tokens", args)
        self.assertEqual(args[args.index("--ref-tokens") + 1], "codec")
        lora_vals = [args[i + 1] for i, v in enumerate(args) if v == "--lora"]
        self.assertTrue(any(str(codec_w) + ":1.0:ref" == lv for lv in lora_vals), lora_vals)
        self.assertNotIn("none", [lv.lower() for lv in lora_vals])
        self.assertEqual(plan_ok["effective"]["ref_tokens"], "codec")

        # ControlNet + CodecOPSD must fail with hard conflict control_reftokens
        req_ctrl = studio.VideoGenReq(**(self.opts | {"ref_tokens": "codec", "control_path": str(self.guide)}))
        plan_ctrl = studio.compile_video_plan(req_ctrl, cfg, hw, is_preview=True)
        self.assertIn("control_reftokens", [c["id"] for c in plan_ctrl["conflicts"] if c["hard"]])

        # Manual windowing + CodecOPSD warns and falls back to full
        req_win = studio.VideoGenReq(**(self.opts | {"ref_tokens": "codec", "window_mode": "manual", "seconds": 10.0}))
        plan_win = studio.compile_video_plan(req_win, cfg, hw, is_preview=True)
        self.assertIn("window_reftokens_mutex", [c["id"] for c in plan_win["conflicts"]])
        self.assertEqual(plan_win["effective"]["ref_tokens"], "full")

        # Regenerate 2K rejects ref_tokens=codec with hard conflict
        req_reg = studio.VideoGenReq(video_pipeline="open_h3_regenerate", prompt="test", ref_tokens="codec")
        plan_reg = studio.compile_video_plan(req_reg, cfg, hw, is_preview=True)
        self.assertIn("regenerate_reftokens", [c["id"] for c in plan_reg["conflicts"] if c["hard"]])

        # PCRG mode emits --ref-tokens pcrg
        req_pcrg = studio.VideoGenReq(**(self.opts | {"ref_tokens": "pcrg"}))
        plan_pcrg = studio.compile_video_plan(req_pcrg, cfg, hw, is_preview=True)
        self.assertEqual(plan_pcrg["cmd"][plan_pcrg["cmd"].index("--ref-tokens") + 1], "pcrg")
