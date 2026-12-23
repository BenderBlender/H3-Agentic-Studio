"""Check the native latent contract shared by the CLI and Studio's video queue."""

import argparse
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from studio.app import VideoGenReq, _build_mcp_bridge, api_gallery, compile_video_plan
from tools import h3_regenerate_workflow as workflow


def create_assets(root: Path) -> tuple[Path, Path, Path]:
    models = root / "primary"
    loras = root / "turbo" / "loras"
    binaries = root / "bin"
    files = [models / workflow.TURBO_8STEP_LORA, *(models / path for path in workflow.MODEL_FILES.values()),
             *(loras / name for name, _ in workflow.DRAFT_LORAS),
             *(binaries / name for name in ("h3.dll", workflow.DISTANCE_DLL, workflow.DRAFT_CFG_DLL, "tela.exe", "ffmpeg.exe", "ffprobe.exe"))]
    for path in files:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    return models, loras, binaries


class OpenH3RegenerateTests(unittest.TestCase):
    def test_draft_worker_isolates_cfg_and_mask(self):
        import os
        from tools import h3_generate_latent as worker

        with patch.dict(os.environ, {"TELA_TEST_DYNAMIC_CFG": "stale", "TELA_H3_DISTANCE": "stale"}):
            for profile, mask in (("turbo_8step_dynamic_cfg", None), ("turbo_8step", None),
                                  ("turbo_8step_dynamic_cfg", "15 2 1 0.98"), ("turbo_8step", "15 2 1 0.98"),
                                  ("", None)):
                args = argparse.Namespace(turbo_8_profile=profile, distance_attention=mask)
                inputs = worker.H3Inputs()
                dll = worker.configure_draft(args, inputs)
                dynamic = profile == "turbo_8step_dynamic_cfg"
                self.assertEqual(dll, "h3_draft_cfg.dll" if profile else "h3.dll")
                self.assertAlmostEqual(inputs.cfg_scale, 1.1 if dynamic else 1)
                self.assertEqual(os.getenv("TELA_TEST_DYNAMIC_CFG"), "0.9 1.1 3.0 0.0" if dynamic else None)
                self.assertEqual(os.getenv("TELA_H3_DISTANCE"), mask)

    def test_shared_studio_plan_for_both_output_formats(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            models, loras, binaries = create_assets(root)
            cfg = {"models_dir": str(loras.parent), "extra_models_dir": str(models)}
            refs = [str(root / name) for name in ("mech.png", "passenger.jfif")]
            for name in refs:
                Path(name).touch()
            with patch("studio.app.BIN_DIR", binaries):
                for aspect, (draft, final) in workflow.SIZES.items():
                    for pipeline, steps in (("open_h3_regenerate", 5), ("open_h3_regenerate_3_steps", 3),
                                            ("open_h3_regenerate_sigma", 4)):
                        req = VideoGenReq(prompt="Animate <Picture 2>.", video_pipeline=pipeline, aspect=aspect,
                                          video_submode="multiref", ref_items=refs, seconds=15, seed=1963)
                        plan = compile_video_plan(req, cfg, {"gpu_device": 0}, is_preview=True)
                        self.assertTrue(plan["ok"], plan["conflicts"])
                        self.assertEqual(plan["effective"]["size"], draft)
                        self.assertEqual(plan["effective"]["output_size"], final)
                        self.assertEqual(plan["effective"]["frames"], 360)
                        cmd = plan["cmd"]
                        self.assertEqual([cmd[i + 1] for i, arg in enumerate(cmd) if arg == "--ref"], refs)
                        self.assertEqual(cmd[cmd.index("--refine-steps") + 1], str(steps))
                        self.assertEqual(plan["effective"]["refine_steps"], steps)
                        self.assertIs(plan["effective"]["draft_spark"], False)
                        self.assertEqual(plan["effective"]["draft_vae_encode"], "fp16")
                        self.assertEqual(plan["effective"]["refine_vae_encode"], "fp16")
                        self.assertIs(plan["effective"]["refine_spark"], True)
                        self.assertTrue(plan["effective"]["draft_sigma_refiner"])
                        self.assertTrue(plan["effective"]["draft_dynamic_cfg"])
                        self.assertFalse(plan["effective"]["draft_distance_attention"])
                        self.assertIn("--no-draft-distance-attention", cmd)
                        self.assertNotIn("--draft-distance-attention", cmd)
                        self.assertIn("--draft-sigma-refiner", cmd)
                        self.assertNotIn("--no-draft-sigma-refiner", cmd)
                        self.assertNotIn("--prompt-by-window", cmd)
                        self.assertNotIn("--spatial-tiles", cmd)
                        self.assertNotIn("--tail-last", cmd)
                        disabled = compile_video_plan(req.model_copy(update={"draft_sigma_refiner": False}),
                                                      cfg, {"gpu_device": 0}, is_preview=True)
                        self.assertFalse(disabled["effective"]["draft_sigma_refiner"])
                        self.assertIn("--no-draft-sigma-refiner", disabled["cmd"])
                        self.assertIn("--no-draft-distance-attention", disabled["cmd"])
                        enabled = compile_video_plan(req.model_copy(update={"draft_distance_attention": True, "draft_sigma_refiner": True}),
                                                     cfg, {"gpu_device": 0}, is_preview=True)
                        self.assertTrue(enabled["ok"], enabled["conflicts"])
                        self.assertTrue(enabled["effective"]["draft_distance_attention"])
                        self.assertTrue(enabled["effective"]["draft_sigma_refiner"])
                        self.assertIn("--draft-sigma-refiner", enabled["cmd"])
                        self.assertIn("--draft-distance-attention", enabled["cmd"])
                        self.assertNotIn("--no-draft-distance-attention", enabled["cmd"])

    def test_mcp_preserves_explicit_draft_distance_choice(self):
        with patch("studio.app.load_config", return_value={"models_dir": "models"}), \
                patch("studio.app.run_tela_doctor", return_value={}), \
                patch("studio.app._enqueue_render_batch", return_value={"queued": 1, "tasks": []}) as submit:
            bridge = _build_mcp_bridge()
            for choice in (None, True, False):
                args = {"prompt": "Night road"}
                if choice is not None:
                    args["draft_distance_attention"] = choice
                    args["draft_x2"] = choice
                bridge.submit_video(args)
                req = submit.call_args.args[1]
                self.assertIs(req.draft_distance_attention, choice is True)
                self.assertIs(req.draft_x2, choice is True)
                self.assertTrue(req.draft_sigma_refiner)
                self.assertEqual(req.draft_profile, "turbo_8step_dynamic_cfg")

    def test_ic_and_sigma_profiles_are_separate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            models, loras, binaries = create_assets(root)
            cfg = {"models_dir": str(loras.parent), "extra_models_dir": str(models)}
            assets = {key: root / key for key in workflow.IC_FILES}
            full = root / "bin_full/tela_ic.exe"
            full.parent.mkdir()
            full.touch()
            with patch("studio.app.BIN_DIR", binaries), patch.dict(workflow.IC_FILES, assets), patch.object(workflow, "IC_ROOT", root):
                def plan(pipeline, **kw):
                    req = VideoGenReq(prompt="Night road", seconds=10, video_pipeline=pipeline, **kw)
                    return compile_video_plan(req, cfg, {"gpu_device": 0}, is_preview=True)
                self.assertFalse(plan("open_h3_regenerate_ic_up3")["ok"])
                for p in assets.values():
                    p.touch()
                x2 = models / "vae/H3" / workflow.X2_FILENAME
                x2.parent.mkdir(parents=True, exist_ok=True)
                x2.touch()
                req = VideoGenReq(prompt="Night road")
                default = compile_video_plan(req, cfg, {"gpu_device": 0}, is_preview=True)
                self.assertTrue(default["ok"], default["conflicts"])
                self.assertFalse(req.x2_detail_ref)
                self.assertFalse(default["effective"]["draft_x2"])
                self.assertIsNone(default["effective"]["draft_x2_size"])
                self.assertNotIn("--draft-x2", default["cmd"])
                self.assertNotIn("--x2-detail-ref", default["cmd"])
                self.assertNotIn(str(x2), default["cmd"])
                self.assertEqual(default["effective"]["ic_sampler"], "up4_nosharp")
                self.assertIs(default["effective"]["ic_sharp"], False)
                self.assertEqual(default["effective"]["refine_steps"], 4)
                self.assertEqual(default["effective"]["start_sigma"], workflow.IC_GRID[-5])
                self.assertTrue(default["effective"]["draft_sigma_refiner"])
                self.assertEqual(default["effective"]["draft_cfg_schedule"], "0.9 1.1 3.0 0.0")
                self.assertEqual(default["effective"]["draft_steps"], 9)
                self.assertEqual(default["effective"]["draft_profile"], "turbo_8step_dynamic_cfg")
                self.assertEqual(default["effective"]["draft_lora_strength"], 0.8)
                turbo8 = models / workflow.TURBO_8STEP_LORA
                turbo8.parent.mkdir(parents=True, exist_ok=True)
                turbo8.touch()
                mr_lora = models / workflow.MOTION_REPAIR_LORA
                mr_lora.parent.mkdir(parents=True, exist_ok=True)
                mr_lora.touch()
                other = plan(workflow.DEFAULT_VIDEO_PIPELINE, draft_profile="turbo_8step")
                self.assertTrue(other["ok"], other["conflicts"])
                self.assertEqual(other["effective"]["draft_steps"], 9)
                self.assertIsNone(other["effective"]["draft_cfg_schedule"])
                self.assertFalse(other["effective"]["draft_dynamic_cfg"])
                self.assertEqual(other["effective"]["draft_lora_strength"], 0.8)
                self.assertEqual(other["effective"]["ic_sampler"], "up4_nosharp")
                for profile in workflow.STUDIO_DRAFT_STRENGTH:
                    with self.subTest(profile=profile):
                        unmasked = plan(workflow.DEFAULT_VIDEO_PIPELINE, draft_profile=profile, spark_mode="on")
                        self.assertIs(unmasked["effective"]["draft_spark"], False)
                        self.assertIs(unmasked["effective"]["refine_spark"], True)
                        self.assertFalse(unmasked["effective"]["draft_distance_attention"])
                        self.assertIn("--no-draft-distance-attention", unmasked["cmd"])
                        masked = plan(workflow.DEFAULT_VIDEO_PIPELINE, draft_profile=profile,
                                      draft_distance_attention=True, draft_sigma_refiner=False)
                        self.assertTrue(masked["ok"], masked["conflicts"])
                        self.assertIs(masked["effective"]["draft_spark"], False)
                        self.assertIs(masked["effective"]["refine_spark"], True)
                        self.assertIn("--draft-distance-attention", masked["cmd"])
                        self.assertIn("--no-draft-sigma-refiner", masked["cmd"])
                        if profile == "turbo_v4_mr05":
                            self.assertTrue(masked["has_warnings"])
                            self.assertIn("motion_repair_trajectory", {c["id"] for c in masked["conflicts"]})
                            self.assertIn("--draft-motion-repair", masked["cmd"])
                (binaries / workflow.DISTANCE_DLL).unlink()
                self.assertTrue(plan(workflow.DEFAULT_VIDEO_PIPELINE)["ok"])
                unavailable = plan(workflow.DEFAULT_VIDEO_PIPELINE, draft_profile="turbo_v4", draft_distance_attention=True)
                self.assertFalse(unavailable["ok"])
                self.assertIn("draft_distance", {c["id"] for c in unavailable["conflicts"]})
                (binaries / workflow.DRAFT_CFG_DLL).unlink()
                missing = plan(workflow.DEFAULT_VIDEO_PIPELINE)
                self.assertFalse(missing["ok"])
                self.assertIn("draft_cfg", {c["id"] for c in missing["conflicts"]})
                (binaries / workflow.DRAFT_CFG_DLL).touch()
                cmd = other["cmd"]
                self.assertEqual(cmd[cmd.index("--draft-lora-strength") + 1], "0.8")
                self.assertEqual(workflow.recipe_paths(models, "up3_full")["ic_worker"], full)
                self.assertNotIn("upscaler", workflow.recipe_paths(models, "hf8"))
                self.assertNotIn("sharp", workflow.recipe_paths(models, "up4_nosharp"))
                self.assertIn("upscaler", workflow.recipe_paths(models, "up4_nosharp"))
                self.assertIn("sharp", workflow.recipe_paths(models, "up4"))
                self.assertIn("sharp", workflow.recipe_paths(models, "hf8"))
                for name, mode in workflow.IC_PIPELINES.items():
                    p = plan(name)
                    self.assertTrue(p["ok"], p["conflicts"])
                    cmd = p["cmd"]
                    self.assertEqual(cmd[cmd.index("--ic-sampler") + 1], mode)
                    self.assertNotIn("--refine-steps", cmd)
                    self.assertNotIn("--start-sigma", cmd)
                    self.assertEqual(p["effective"]["refine_steps"], workflow.IC_STEPS[mode])
                    self.assertEqual(p["effective"]["start_sigma"], workflow.IC_GRID[-workflow.IC_STEPS[mode]-1])
                    self.assertEqual(p["effective"]["ic_sharp"], mode != "up4_nosharp")
                    self.assertFalse(plan(name, regenerate_spatial_tiles=True)["ok"])
                    self.assertFalse(plan(name, regenerate_start_sigma=0.48)["ok"])
                for start in (0.32, 0.48, 0.8, 0.909375):
                    p = plan("open_h3_regenerate", regenerate_start_sigma=start)
                    self.assertTrue(p["ok"])
                    self.assertEqual(p["cmd"][p["cmd"].index("--start-sigma") + 1], str(start))
                    self.assertNotIn("--ic-sampler", p["cmd"])
                self.assertEqual(plan("open_h3_regenerate")["effective"]["start_sigma"], 0.48)
                self.assertFalse(plan("open_h3_regenerate", regenerate_start_sigma=0.49)["ok"])

    def test_relay_is_opt_in_and_tail_has_separate_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            models, loras, binaries = create_assets(Path(tmp))
            cfg = {"models_dir": str(loras.parent), "extra_models_dir": str(models)}
            req = VideoGenReq(prompt="Sofia || Bender || Sparks", seconds=10,
                              video_pipeline="open_h3_regenerate_relay", regenerate_spatial_tiles=True,
                              regenerate_tail_last="last.png", ref_image="sofia.png")
            with patch("studio.app.BIN_DIR", binaries):
                plan = compile_video_plan(req, cfg, {}, is_preview=True)
                invalid = compile_video_plan(req.model_copy(update={"prompt": "A single prompt"}),
                                             cfg, {}, is_preview=True)
            self.assertTrue(plan["ok"], plan["conflicts"])
            self.assertFalse(invalid["ok"])
            cmd = plan["cmd"]
            self.assertEqual(plan["effective"]["draft_profile"], "turbo_8step")
            self.assertFalse(plan["effective"]["draft_dynamic_cfg"])
            self.assertIn("--prompt-by-window", cmd)
            self.assertIn("--spatial-tiles", cmd)
            self.assertEqual(cmd[cmd.index("--refine-steps") + 1], "5")
            self.assertEqual(cmd[cmd.index("--tail-last") + 1], "last.png")
            self.assertEqual(cmd[cmd.index("--ref") + 1], "sofia.png")
            self.assertEqual((plan["effective"]["draft_window_frames"],
                              plan["effective"]["draft_window_overlap"]), (107, 41))

    def test_optional_x2_preview_uses_full_vae_and_keeps_the_native_handoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            models, loras, binaries = create_assets(root)
            cfg = {"models_dir": str(loras.parent), "extra_models_dir": str(models)}
            req = VideoGenReq(prompt="Night road", seconds=10, aspect="21:9",
                              video_pipeline="open_h3_regenerate", draft_x2=True)
            node = root / workflow.X2_FAST_NODE
            node.parent.mkdir(parents=True)
            node.touch()
            vae = models / "vae/H3" / workflow.X2_FILENAME
            vae.parent.mkdir(parents=True, exist_ok=True)
            vae.with_name("MiniMax-H3-X2-Detail-v1-decoder-int8-convrot.safetensors").touch()
            prompt = root / "prompt.txt"
            prompt.write_text(req.prompt, encoding="utf-8")
            output = root / "test.mp4"

            def plan():
                return compile_video_plan(req, cfg, {}, is_preview=True, prompt_arg=str(prompt),
                                          out_path_str=str(output))

            def stage(cmd, *, env, check):
                dest = Path(cmd[cmd.index("--output") + 1])
                if Path(cmd[3]).name == "h3_generate_latent.py":
                    self.assertFalse(any(opt.startswith("quant=vae-video-enc=") for opt in cmd))
                    dest.mkdir()
                    (dest / "draft.safetensors").write_bytes(b"original latent")
                    (dest / "draft.mp4").write_bytes(b"original draft")
                elif Path(cmd[3]).name == "h3_draft_x2.py":
                    self.assertEqual(Path(cmd[cmd.index("--vae") + 1]).resolve(), vae.resolve())
                    self.assertEqual(Path(cmd[cmd.index("--bundle") + 1]).resolve(), (root / "test.regenerate").resolve())
                    self.assertEqual(dest.resolve(), (root / "test_draft_x2.mp4").resolve())
                    dest.write_bytes(b"x2")
                else:
                    self.assertEqual(Path(cmd[cmd.index("--input") + 1]).read_bytes(), b"original draft")
                    self.assertEqual(Path(cmd[cmd.index("--latent") + 1]).read_bytes(), b"original latent")
                    self.assertNotIn(str(vae), cmd)
                    dest.write_bytes(b"final")

            with patch("studio.app.BIN_DIR", binaries), patch.object(workflow, "x2_runtime", return_value=(node, root)), \
                    patch.object(workflow.importlib.util, "find_spec", return_value=object()), \
                    patch.object(workflow.subprocess, "run", side_effect=stage) as stages:
                self.assertIn("draft_x2_vae", {c["id"] for c in plan()["conflicts"]})
                vae.touch()
                p = plan()
                self.assertTrue(p["ok"], p["conflicts"])
                self.assertEqual(p["effective"]["draft_x2_size"], "2688x1152")
                self.assertIsNone(p["effective"]["draft_vae_encode"])
                self.assertIsNone(p["effective"]["refine_vae_encode"])
                with patch("sys.argv", p["cmd"][3:]):
                    args = workflow.parse_args()
                workflow.run(args)
                self.assertEqual(stages.call_count, 3)
                doc = json.loads((root / "test.regenerate/workflow.json").read_text(encoding="utf-8"))
                self.assertEqual(doc["draft_x2"]["settings"], dict(tiling=True, tile_size=256, tile_overlap=64,
                                                                 output_device="cpu", temporal_tiling=False))
                self.assertFalse(doc["draft_x2"]["detail_ref"])
                self.assertIsNone(doc["draft_vae_encode"])
                self.assertIsNone(doc["refine_vae_encode"])
                self.assertTrue(doc["draft_dynamic_cfg"] and doc["refine_spark"])
                self.assertFalse(doc["draft_spark"])
                self.assertEqual((root / "test_draft_x2.mp4").read_bytes(), b"x2")
                with self.assertRaises(FileExistsError):
                    workflow.run(args)
                node.unlink()
                self.assertIn("draft_x2_runtime", {c["id"] for c in plan()["conflicts"]})

    def test_plan_blocks_options_without_a_native_handoff(self):
        req = VideoGenReq(video_pipeline="open_h3_regenerate", prompt="A clip", seconds=16,
                          aspect="9:16", video_submode="inpaint", audio_mode="forced")
        plan = compile_video_plan(req, {}, {}, is_preview=True)
        self.assertFalse(plan["ok"])
        self.assertTrue({"regenerate_aspect", "regenerate_duration", "regenerate_submode", "regenerate_audio"}
                        <= {item["id"] for item in plan["conflicts"]})

    def test_draft_comparison_profiles(self):
        models, loras = Path("models"), Path("loras")
        for profile, steps, lora_count in (("turbo_v4", 7, 2), ("turbo_8step_dynamic_cfg", 9, 1), ("turbo_8step", 9, 1), ("base_25", 25, 0)):
            with self.subTest(profile=profile):
                settings = workflow.draft_settings(profile, True, models, loras)
                self.assertIs(settings.spark, False)
                self.assertIs(workflow.draft_settings(profile, False, models, loras).spark, False)
                self.assertEqual(len(settings.sigmas), steps + 1)
                self.assertEqual((settings.sigmas[0], settings.sigmas[-1]), (1, 0))
                self.assertEqual(tuple(sorted(set(settings.sigmas), reverse=True)), settings.sigmas)
                self.assertEqual(len(settings.loras), lora_count)
        with_sigma = workflow.draft_settings("turbo_8step", True, models, loras, total_steps=16)
        without_sigma = workflow.draft_settings("turbo_8step", False, models, loras, total_steps=16)
        self.assertEqual(len(with_sigma.sigmas), 17)
        self.assertEqual(len(without_sigma.sigmas), 17)
        self.assertLess(with_sigma.sigmas[-2], without_sigma.sigmas[-2])

    def test_refine_presets_and_cli_default(self):
        self.assertEqual(workflow.START_SIGMA, 0.48)
        self.assertEqual(workflow.refine_sigmas(0.48, steps=3), (0.48, 0.36, 0.12, 0.0))
        self.assertEqual(workflow.refine_sigmas(0.32, steps=3), (0.32, 0.24, 0.08, 0.0))
        for start in workflow.SCHEDULES:
            for count in (3, 4, 5):
                levels = workflow.refine_sigmas(start, steps=count)
                self.assertEqual((len(levels), levels[0], levels[-1]), (count + 1, start, 0.0))
                self.assertTrue(all(a > b for a,b in zip(levels, levels[1:])))
        parser = argparse.ArgumentParser()
        workflow.add_refine_step_options(parser)
        for flags, steps, tail in (
            (["--refine-steps", "5"], 5, (0.36, 0.12)),
            (["--refine-steps", "3"], 3, ()),
            (["--sigma-refiner"], 4, (0.24,)),
        ):
            with self.subTest(flags=flags):
                self.assertEqual(parser.parse_args(flags).refine_steps, steps)
                self.assertEqual(workflow.refine_sigmas(0.8, steps=steps), (0.8, 24 / 35, 0.48, *tail, 0.0))

    def test_cli_default_and_legacy_modes(self):
        base = ["workflow", "--models", "models", "--prompt-file", "test.txt", "--output", "clip.mp4", "--seed", "19"]
        def parse(*flags):
            with patch("sys.argv", base + list(flags)):
                return workflow.parse_args()
        req = parse()
        self.assertIsNone(req.draft_x2)
        self.assertEqual(parse("--draft-x2").draft_x2, "auto")
        self.assertFalse(req.draft_distance_attention)
        for profile in workflow.DRAFT_PROFILES:
            flags = ("--draft-profile", profile)
            with self.subTest(profile=profile):
                self.assertFalse(parse(*flags).draft_distance_attention)
                self.assertFalse(parse(*flags, "--no-draft-distance-attention").draft_distance_attention)
                self.assertFalse(parse(*flags, "--no-draft-sigma-refiner").draft_distance_attention)
                if profile in workflow.STUDIO_DRAFT_STRENGTH:
                    self.assertTrue(parse(*flags, "--draft-distance-attention").draft_distance_attention)
                else:
                    with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                        parse(*flags, "--draft-distance-attention")
        self.assertEqual((req.ic_sampler, req.refine_steps, req.start_sigma), ("up4_nosharp", 4, workflow.IC_GRID[-5]))
        self.assertEqual((req.draft_profile, req.draft_lora_strength), ("turbo_8step_dynamic_cfg", 0.8))
        self.assertEqual(workflow.DRAFT_PROFILES[:3], ("turbo_8step_dynamic_cfg", "turbo_8step", "turbo_v4"))
        self.assertTrue(req.draft_sigma_refiner)
        self.assertTrue(parse("--draft-sigma-refiner").draft_sigma_refiner)
        self.assertFalse(parse("--no-draft-sigma-refiner").draft_sigma_refiner)
        self.assertFalse(parse("--draft-profile", "pdd_8step").draft_sigma_refiner)
        for flags in (["--prompt-by-window"], ["--draft-window-frames", "96"]):
            self.assertEqual(parse(*flags).draft_profile, "turbo_8step")
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                parse(*flags, "--draft-profile", "turbo_8step_dynamic_cfg")
        self.assertEqual(parse("--draft-profile", "turbo_8step").draft_lora_strength, 0.8)
        self.assertEqual(parse("--draft-profile", "turbo_8step", "--draft-lora-strength", "1").draft_lora_strength, 1.0)
        self.assertEqual(parse("--draft-lora-strength", "0").draft_lora_strength, 0.0)
        self.assertEqual(parse("--draft-profile", "pdd_8step").draft_lora_strength, 1.0)
        for mode, steps in workflow.IC_STEPS.items():
            req = parse("--ic-sampler", mode)
            self.assertEqual((req.ic_sampler, req.refine_steps), (mode, steps))
        for flags in (("--start-sigma", "0.48"), ("--refine-steps", "5"), ("--spatial-tiles",),
                      ("--tail-last", "last.jpg"), ("--prompt-by-window",)):
            req = parse(*flags)
            self.assertEqual((req.ic_sampler, req.refine_steps, req.start_sigma), (None, 5, 0.48))
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                parse("--ic-sampler", "hf8", *flags)

    def test_gallery_lists_only_published_regenerate_videos(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            videos = root / "videos"
            for name in ("final.mp4", "final_draft.mp4", "final.regenerate/draft.mp4",
                         "final.regenerate/inputs/reference_01.png", "open-h3-test/refined.mp4"):
                path = videos / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
            with patch("studio.app.OUTPUT_DIR", root):
                self.assertEqual({item["rel"] for item in api_gallery("video")["items"]},
                                 {"final.mp4", "final_draft.mp4"})

    def test_distance_attention_targets_only_early_turbo_steps(self):
        for profile, count in (("turbo_v4", None), ("turbo_8step_dynamic_cfg", None), ("turbo_8step", None), ("turbo_8step", 16)):
            for sigma in (False, True):
                s = workflow.draft_settings(profile, sigma, Path("models"), Path("loras"), total_steps=count)
                args = argparse.Namespace(draft_distance_attention=True)
                value = workflow.draft_distance_profile(args, s)
                if count is None:
                    self.assertEqual(value, "15 2 1 0.98")
                cutoff = float(value.split()[-1])
                self.assertEqual([j for j,x in enumerate(s.sigmas[:-1]) if x >= cutoff], [0,1])
                args.draft_distance_attention = False
                self.assertIsNone(workflow.draft_distance_profile(args, s))

    def test_pdd_uses_the_native_schedule_and_both_adapters(self):
        models, loras = Path("models"), Path("loras")
        settings = workflow.draft_settings("pdd_8step", False, models, loras)
        self.assertEqual(settings.native_steps, 8)
        self.assertEqual(len(settings.sigmas), 9)
        self.assertEqual(settings.loras, tuple((loras / name, mode) for name, mode in workflow.PDD_LORAS))
        self.assertFalse(settings.spark)
        with self.assertRaisesRegex(ValueError, "--no-draft-sigma-refiner"):
            workflow.draft_settings("pdd_8step", True, models, loras)

    def test_original_references_and_native_latent_are_published_together(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            models, loras, binaries = create_assets(root)
            refs = [root / name for name in ("wheel.png", "rider.png")]
            for path in refs:
                path.write_bytes(path.name.encode())
            prompt = root / "prompt.txt"
            prompt.write_text("Use <Picture 2>.", encoding="utf-8")
            output = root / "final.mp4"
            args = argparse.Namespace(models=models, draft_lora_dir=loras, bin=binaries, aspect="21:9", ref=refs,
                                      prompt_file=prompt, output=output, seed=1963, frames=121, device=0,
                                      refine_steps=5, draft_sigma_refiner=True, draft_distance_attention=True, draft_profile="turbo_v4",
                                      draft_lora_strength=0.8, draft_only=False, draft_steps=None,
                                      prompt_by_window=False, draft_window_frames=0, draft_window_overlap=22,
                                      spatial_tiles=True, tail_first=None, tail_last=refs[1])
            draft_preview = root / "final_draft.mp4"

            def run_stage(cmd, *, check, env):
                self.assertTrue(check)
                self.assertNotIn("TELA_H3_DISTANCE", env)
                self.assertNotIn("TELA_IC_DISTANCE", env)
                self.assertNotIn("TELA_TEST_DYNAMIC_CFG", env)
                self.assertEqual(env["COMFYUI_MODELS"], "off")
                self.assertTrue(Path(env["TEMP"]).is_relative_to(root))
                stage_refs = [Path(cmd[i + 1]).read_bytes() for i, arg in enumerate(cmd) if arg == "--ref"]
                self.assertEqual(stage_refs, [path.read_bytes() for path in refs])
                stage_out = Path(cmd[cmd.index("--output") + 1])
                if Path(cmd[3]).name == "h3_generate_latent.py":
                    self.assertEqual([opt for opt in cmd if opt.startswith("spark=")], ["spark=off"])
                    self.assertEqual([opt for opt in cmd if opt.startswith("quant=vae-video-enc=")],
                                     ["quant=vae-video-enc=fp16"])
                    stage_out.mkdir()
                    (stage_out / "draft.mp4").write_bytes(b"preview")
                    (stage_out / "draft.safetensors").write_bytes(b"native latent")
                else:
                    self.assertEqual(draft_preview.read_bytes(), b"preview")
                    self.assertNotIn("spark=off", cmd)
                    self.assertFalse(any(opt.startswith("quant=vae-video-enc=") for opt in cmd))
                    self.assertNotIn("--distance-attention", cmd)
                    self.assertEqual(Path(cmd[cmd.index("--latent") + 1]).read_bytes(), b"native latent")
                    self.assertEqual(cmd[cmd.index("--refine-steps") + 1], "5")
                    self.assertIn("--spatial-tiles", cmd)
                    self.assertEqual(Path(cmd[cmd.index("--tail-last") + 1]).read_bytes(), refs[1].read_bytes())
                    stage_out.write_bytes(b"final")

            with patch.object(workflow.importlib.util, "find_spec", return_value=object()), \
                    patch.object(workflow.subprocess, "run", side_effect=run_stage) as stages:
                workflow.run(args)
                self.assertEqual(stages.call_count, 2)
                draft_cmd = stages.call_args_list[0].args[0]
                self.assertIn("knots=" + ",".join(map(str, workflow.DRAFT_REFINED_SIGMAS)), draft_cmd)
                self.assertIn(f"lora={loras / workflow.DRAFT_LORAS[0][0]}:1:fold", draft_cmd)
                self.assertIn(f"lora={loras / workflow.DRAFT_LORAS[1][0]}:0.8:branch", draft_cmd)
                self.assertEqual(draft_cmd[draft_cmd.index("--distance-attention") + 1], "15 2 1 0.98")
                with self.assertRaises(FileExistsError):
                    workflow.run(args)
                review_args = argparse.Namespace(**vars(args))
                review_args.output = root / "review.mp4"
                review_args.draft_only = True
                review_args.draft_profile = "turbo_8step"
                turbo8 = models / workflow.TURBO_8STEP_LORA
                turbo8.parent.mkdir(parents=True, exist_ok=True)
                turbo8.touch()
                review_args.draft_distance_attention = workflow.DEFAULT_DRAFT_DISTANCE_ATTENTION
                with patch.dict("os.environ", {"TELA_H3_DISTANCE": "15 2 1 0.98", "TELA_IC_DISTANCE": "15 2 1 0.99"}):
                    workflow.run(review_args)
                self.assertEqual(stages.call_count, 3)
                self.assertIn(f"lora={turbo8}:0.8:branch", stages.call_args.args[0])
                self.assertNotIn("--distance-attention", stages.call_args.args[0])
                review = json.loads((root / "review.regenerate" / "workflow.json").read_text(encoding="utf-8"))
                self.assertEqual(review["draft_profile"], "turbo_8step")
                self.assertIs(review["draft_spark"], False)
                self.assertFalse(review["draft_distance_attention"])
                self.assertIsNone(review["draft_distance_params"])
                self.assertTrue(review["draft_sigma_refiner"])
                self.assertTrue((root / "review_draft.mp4").is_file())
                self.assertTrue((root / "review.regenerate" / "draft.safetensors").is_file())
                self.assertFalse(review_args.output.exists())
                for profile in workflow.TURBO_8_PROFILES:
                    review_args.output = root / (profile + ".mp4")
                    review_args.draft_profile = profile
                    review_args.draft_sigma_refiner = False
                    with patch.dict("os.environ", {"TELA_TEST_DYNAMIC_CFG": "stale"}):
                        workflow.run(review_args)
                    cmd = stages.call_args.args[0]
                    self.assertEqual(cmd[cmd.index("--turbo-8-profile") + 1], profile)
                    doc = json.loads((root / (profile + ".regenerate/workflow.json")).read_text(encoding="utf-8"))
                    self.assertEqual(doc["draft_library"], workflow.DRAFT_CFG_DLL)
                    self.assertEqual(doc["draft_vae_encode"], "fp16")
                    self.assertTrue(doc["refine_spark"])
                    self.assertFalse(doc["draft_spark"] or doc["refine_dynamic_cfg"])
                    self.assertEqual(doc["draft_steps"], 8)
                    self.assertEqual(doc["draft_dynamic_cfg"], profile == workflow.DYNAMIC_PROFILE)
            bundle = output.with_suffix(".regenerate")
            manifest = json.loads((bundle / "workflow.json").read_text(encoding="utf-8"))
            self.assertEqual([ref["sha256"] for ref in manifest["references"]], [workflow.file_hash(ref) for ref in refs])
            self.assertEqual(manifest["latent_sha256"], workflow.file_hash(bundle / "draft.safetensors"))
            self.assertEqual(manifest["draft_vae_encode"], "fp16")
            self.assertEqual(manifest["refine_vae_encode"], "fp16")
            self.assertIs(manifest["draft_spark"], False)
            self.assertIs(manifest["refine_spark"], True)
            self.assertEqual(manifest["refine_steps"], 5)
            self.assertEqual(manifest["sigmas"], [0.48, 0.42, 0.36, 0.24, 0.12, 0.0])
            self.assertEqual(manifest["draft_sigmas"], list(workflow.DRAFT_REFINED_SIGMAS))
            self.assertTrue(manifest["draft_distance_attention"])
            self.assertFalse(manifest["refine_distance_attention"])
            self.assertEqual(manifest["draft_distance_params"], "15 2 1 0.98")
            self.assertEqual(manifest["draft_lora_strength"], 0.8)
            self.assertEqual(manifest["tail"]["last"]["sha256"], workflow.file_hash(refs[1]))
            self.assertTrue(manifest["spatial_tiles"])
            self.assertEqual(manifest["draft_preview"], draft_preview.name)
            self.assertEqual(output.read_bytes(), b"final")

    def test_publish_bundle_creates_fresh_directory_and_preserves_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out_dir = root / "output"
            out_dir.mkdir()
            with tempfile.TemporaryDirectory(dir=out_dir) as scratch:
                src = Path(scratch) / "draft"
                (src / "inputs").mkdir(parents=True)
                (src / "draft.safetensors").write_bytes(b"latent-bytes")
                (src / "inputs" / "prompt.txt").write_text("Sofia at night", encoding="utf-8")
                dest = out_dir / "scene.regenerate"
                workflow.publish_bundle(src, dest)
                self.assertEqual((dest / "draft.safetensors").read_bytes(), b"latent-bytes")
                self.assertEqual((dest / "inputs" / "prompt.txt").read_text(encoding="utf-8"), "Sofia at night")
                with self.assertRaises(OSError):
                    workflow.publish_bundle(src, dest)
                self.assertFalse(any(p.name.endswith(".part") for p in out_dir.iterdir()))

    def test_stage2_refine_passes_fp16_vae_encode_for_references_and_tail(self):
        import sys
        import torch
        from tools import open_h3_regenerate as refine_mod
        import h3_regenerate_workflow as top_workflow

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            models, _, binaries = create_assets(root)
            for key in workflow.IC_FILES:
                p = root / "ic" / key
                p.parent.mkdir(parents=True, exist_ok=True)
                p.touch()
            ic_assets = {key: root / "ic" / key for key in workflow.IC_FILES}
            (binaries / "tela_0518.exe").touch()
            draft_mp4 = root / "draft.mp4"
            draft_mp4.touch()
            latent = root / "draft.safetensors"
            latent.touch()
            prompt = root / "prompt.txt"
            prompt.write_text("Sofia and Bender", encoding="utf-8")
            ref_img = root / "ref.png"
            ref_img.touch()
            tail_img = root / "tail.png"
            tail_img.touch()

            recorded = []

            class FakeSafeOpen:
                def __enter__(self):
                    return self

                def __exit__(self, *exc):
                    return False

                def metadata(self):
                    return {"recipe": json.dumps({"sigmas": workflow.IC_GRID})}

            def fake_load_file(path):
                if Path(path) == ic_assets["silence"]:
                    return {"audio_latents": torch.zeros(2, 32, 207)}
                return {"video": torch.zeros(1, 24, 2, 4, 4)}

            def fake_subproc_run(cmd, *, check, env, cwd=None):
                recorded.append(cmd)
                Path(cmd[cmd.index("-o") + 1]).touch()

            def fake_export(ffmpeg, ffprobe, intermediate, source, output, count, w, h):
                output.write_bytes(b"refined")

            fake_probe = {"streams": [{"codec_type": "video", "nb_frames": "5", "width": 64, "height": 64, "r_frame_rate": "24/1"}]}
            with patch.dict(workflow.IC_FILES, ic_assets), \
                    patch.dict(top_workflow.IC_FILES, ic_assets), \
                    patch.object(refine_mod, "probe", return_value=fake_probe), \
                    patch.object(refine_mod, "load_file", side_effect=fake_load_file), \
                    patch.object(refine_mod, "safe_open", return_value=FakeSafeOpen()), \
                    patch.object(refine_mod, "save_file"), \
                    patch.object(refine_mod, "command"), \
                    patch.object(refine_mod, "upscale", return_value=torch.zeros(24, 2, 8, 8)), \
                    patch.object(refine_mod, "make_curve_adapter"), \
                    patch.object(refine_mod, "export_video", side_effect=fake_export), \
                    patch.object(refine_mod.torch.cuda, "set_device"), \
                    patch.object(refine_mod.torch.cuda, "empty_cache"), \
                    patch.object(refine_mod.subprocess, "run", side_effect=fake_subproc_run):
                cases = [
                    ("default_up4_nosharp", ["--ref", str(ref_img)], True),
                    ("up4_sharp", ["--ic-sampler", "up4", "--ref", str(ref_img)], True),
                    ("hf8_refs", ["--ic-sampler", "hf8", "--ref", str(ref_img)], True),
                    ("hf8_noref", ["--ic-sampler", "hf8"], False),
                    ("std_refs", ["--refine-steps", "5", "--ref", str(ref_img)], True),
                    ("std_tail", ["--refine-steps", "5", "--tail-last", str(tail_img)], True),
                    ("std_noref", ["--refine-steps", "5"], False),
                ]
                for idx, (label, extra, expect_fp16) in enumerate(cases):
                    out_mp4 = root / f"{label}_{idx}.mp4"
                    argv = ["prog", "--input", str(draft_mp4), "--latent", str(latent),
                            "--prompt-file", str(prompt), "--models", str(models), "--bin", str(binaries),
                            "--size", "128x128", "--output", str(out_mp4), *extra]
                    with patch.object(sys, "argv", argv):
                        refine_mod.refine(refine_mod.parse_args())
                    cmd = recorded[-1]
                    pairs = [(cmd[i], cmd[i + 1]) for i in range(len(cmd) - 1) if cmd[i] == "--quant"]
                    if expect_fp16:
                        self.assertIn(("--quant", "vae-video-enc=fp16"), pairs, label)
                    else:
                        self.assertFalse(any(val.startswith("vae-video-enc=") for _, val in pairs), label)
                    loras = [cmd[i + 1] for i in range(len(cmd) - 1) if cmd[i] == "--lora"]
                    if label == "default_up4_nosharp":
                        self.assertEqual(loras, [
                            f"{ic_assets['ic_time']}:1:fold",
                            f"{ic_assets['hyperflow']}:1:branch",
                            f"{ic_assets['ic']}:1:branch",
                        ])
                        self.assertEqual(cmd[cmd.index("--knots") + 1], ",".join(map(str, workflow.IC_GRID[-5:])))
                    elif label in ("up4_sharp", "hf8_refs", "hf8_noref"):
                        self.assertIn(f"{ic_assets['sharp']}:1:branch", loras, label)

    def test_stage2_spatial_tiles_passes_fp16_vae_encode_for_references(self):
        import ctypes
        import sys
        import numpy as np
        tools_dir = str(workflow.ROOT / "tools")
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        import h3_generate_latent as latent_mod
        import tela_x2_runner as x2_mod
        from tools import h3_regenerate_tiles as tiles_mod

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            models, _, binaries = create_assets(root)
            paths = workflow.recipe_paths(models, None)
            curves = root / "sharp.safetensors"
            curves.touch()
            prompt = root / "prompt.txt"
            prompt.write_text("Sofia at night", encoding="utf-8")
            ref_img = root / "ref.png"
            ref_img.touch()
            tail_img = root / "tail.png"
            tail_img.touch()
            native = np.zeros((24, 2, 8, 8), dtype=np.float32)

            opened_options = []
            keepalive = []

            class FakeDLL:
                def __init__(self):
                    self._last_geom = (24, 2, 8, 6)

                    def h3_open(opts_ptr, count):
                        opened_options.append([opts_ptr[i].decode("utf-8") for i in range(count)])
                        return 1

                    def h3_set(engine, opts_ptr, count):
                        return 0

                    def h3_render(engine, inputs_ptr, out_ptr):
                        inp = ctypes.cast(inputs_ptr, ctypes.POINTER(x2_mod.H3Inputs)).contents
                        out = ctypes.cast(out_ptr, ctypes.POINTER(x2_mod.H3Outputs)).contents
                        lw, lh = inp.width // 16, inp.height // 16
                        lat_buf = np.zeros((24 * 2 * lh * lw,), dtype=np.float32)
                        rgb_buf = np.zeros((5 * inp.height * inp.width * 3,), dtype=np.uint8)
                        keepalive.extend((lat_buf, rgb_buf))
                        out.latent = lat_buf.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
                        out.latent_floats = lat_buf.size
                        out.frames = rgb_buf.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8))
                        out.frame_count = 5
                        out.width = inp.width
                        out.height = inp.height
                        self._last_geom = (24, 2, lh, lw)
                        return 0

                    def h3_get_output_spec(engine, spec_ptr):
                        spec = ctypes.cast(spec_ptr, ctypes.POINTER(x2_mod.H3OutputSpec)).contents
                        spec.latent_c, spec.latent_t, spec.latent_h, spec.latent_w = self._last_geom
                        return 0

                    def h3_close(engine):
                        return None

                    self.h3_open = h3_open
                    self.h3_set = h3_set
                    self.h3_render = h3_render
                    self.h3_get_output_spec = h3_get_output_spec
                    self.h3_close = h3_close

            fake_pic = np.zeros((128, 128, 3), dtype=np.uint8)
            with patch.object(x2_mod, "load_and_verify_h3_dll", return_value=FakeDLL()), \
                    patch.object(latent_mod, "read_picture", return_value=fake_pic), \
                    patch.object(tiles_mod, "encode_strips"):
                for refs, pins, expect_fp16 in (
                    ([ref_img], [], True),
                    ([], [(4, tail_img)], True),
                    ([], [], False),
                ):
                    args = argparse.Namespace(models=models, bin=binaries, device=0, window_frames=0,
                                              ref=refs, prompt_file=prompt, seed=workflow.REFINE_SEED)
                    tiles_mod.refine_spatial_tiles(args, native, paths, curves, root, root / "out.mp4",
                                                   (0.48, 0.36, 0.12, 0.0), 5, 5, 24, pins, "15872mb")
                    opts = opened_options[-1]
                    if expect_fp16:
                        self.assertIn("quant=vae-video-enc=fp16", opts)
                    else:
                        self.assertFalse(any(o.startswith("quant=vae-video-enc=") for o in opts))

    def test_draft_worker_injects_fp16_vae_encode_default(self):
        import ctypes
        import numpy as np
        from tools import h3_generate_latent as latent_mod

        self.assertEqual(latent_mod.DRAFT_VAE_ENCODE, "fp16")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, _, binaries = create_assets(root)
            prompt = root / "prompt.txt"
            prompt.write_text("Sofia walking", encoding="utf-8")
            ref_img = root / "ref.png"
            ref_img.touch()
            bundle = root / "bundle"
            bundle.mkdir()
            opened_options = []
            keepalive = []

            class FakeDraftDLL:
                def h3_open_ex(self, opts_ptr, count, _cb, _ctx):
                    opened_options.append([opts_ptr[i].decode("utf-8") for i in range(count)])
                    return 1

                def h3_render(self, _engine, _inputs_ptr, out_ptr):
                    out = ctypes.cast(out_ptr, ctypes.POINTER(latent_mod.H3Outputs)).contents
                    lat = np.zeros((24 * 2 * 4 * 4,), dtype=np.float32)
                    audio = np.zeros((16 * 2,), dtype=np.float32)
                    frames = np.zeros((5 * 64 * 64 * 3,), dtype=np.uint8)
                    keepalive.extend((lat, audio, frames))
                    out.latent = lat.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
                    out.latent_floats = lat.size
                    out.audio = audio.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
                    out.audio_samples = 16
                    out.audio_rate = 32000
                    out.frames = frames.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8))
                    out.frame_count = 5
                    out.width = 64
                    out.height = 64
                    return 0

                def h3_get_output_spec(self, _engine, spec_ptr):
                    spec = ctypes.cast(spec_ptr, ctypes.POINTER(latent_mod.H3OutputSpec)).contents
                    spec.latent_c, spec.latent_t, spec.latent_h, spec.latent_w = (24, 2, 4, 4)
                    return 0

                def h3_close(self, _engine):
                    return None

            args = argparse.Namespace(
                bin=binaries,
                models=root,
                prompt_file=prompt,
                ref=[ref_img],
                option=[],
                turbo_8_profile="turbo_8step_dynamic_cfg",
                distance_attention=None,
                width=64,
                height=64,
                frames=5,
                seed=24107,
            )
            fake_pic = np.zeros((32, 32, 3), dtype=np.uint8)
            with patch.object(latent_mod, "read_picture", return_value=fake_pic), \
                    patch.object(latent_mod, "load_and_verify_h3_dll", return_value=FakeDraftDLL()), \
                    patch.object(latent_mod, "write_safetensors_f32"), \
                    patch.object(latent_mod, "write_wav_f32"), \
                    patch.object(latent_mod, "encode_preview"):
                latent_mod.generate(args, bundle)

            self.assertEqual(len(opened_options), 1)
            self.assertIn("quant=vae-video-enc=fp16", opened_options[0])

    def test_ref_size_normalization_parsing_and_megapixel_resolution(self):
        self.assertEqual(workflow.DEFAULT_REF_IMAGE_SIZE, "comfy_max")
        self.assertEqual(workflow.normalize_ref_size(None), "comfy_max")
        self.assertEqual(workflow.normalize_ref_size("max"), "comfy_max")
        self.assertEqual(workflow.normalize_ref_size("match"), "comfy_match")
        self.assertEqual(workflow.normalize_ref_size("2.0mp"), "hd_2mp")
        self.assertEqual(workflow.normalize_ref_size("1.5mp"), "h3_1_5mp")
        self.assertEqual(workflow.normalize_ref_size("eco"), "tela_eco")
        self.assertEqual(workflow.normalize_ref_size("0.25mp"), "previz_0_25mp")
        self.assertEqual(workflow.normalize_ref_size("3.25mp"), "3.25mp")
        with self.assertRaises(ValueError):
            workflow.normalize_ref_size("bogus")
        with self.assertRaises(ValueError):
            workflow.normalize_ref_size("0mp")

        p1, s1 = workflow.parse_ref_spec(r"C:\dir\pic.png")
        self.assertEqual((p1, s1), (Path(r"C:\dir\pic.png").resolve(), None))
        p2, s2 = workflow.parse_ref_spec(r"C:\dir\pic.png:max")
        self.assertEqual((p2, s2), (Path(r"C:\dir\pic.png").resolve(), "comfy_max"))
        p3, s3 = workflow.parse_ref_spec(r"C:\dir\pic.png:1.5mp")
        self.assertEqual((p3, s3), (Path(r"C:\dir\pic.png").resolve(), "h3_1_5mp"))
        p4, s4 = workflow.parse_ref_spec("C:pic.png")
        self.assertEqual((p4, s4), (Path("C:pic.png").resolve(), None))
        with self.assertRaises(ValueError):
            workflow.parse_ref_spec(r"C:\dir\pic.png:prompt")

        self.assertAlmostEqual(
            workflow.resolve_ref_megapixels("comfy_max", 1569, 1880)[1],
            (1569 * 1880 + 1) / 1_048_576.0,
        )
        self.assertAlmostEqual(
            workflow.resolve_ref_megapixels("comfy_max", 3072, 4096)[1],
            (2048 * 2720 + 1) / 1_048_576.0,
        )
        with self.assertRaises(ValueError):
            workflow.resolve_ref_megapixels("comfy_max", 0, 100)
        self.assertAlmostEqual(
            workflow.resolve_ref_megapixels("comfy_match", 1569, 1880, target_size=(2688, 1152))[1],
            (2688 * 1152 + 1) / 1_048_576.0,
        )
        self.assertEqual(workflow.resolve_ref_megapixels("hd_2mp", 1569, 1880)[1], 2.0)
        self.assertEqual(workflow.resolve_ref_megapixels("h3_1_5mp", 1569, 1880)[1], 1.5)
        self.assertEqual(workflow.resolve_ref_megapixels("tela_eco", 1569, 1880, total_refs=2)[1], 0.92)
        self.assertEqual(workflow.resolve_ref_megapixels("tela_eco", 1569, 1880, total_refs=3)[1], 0.5)
        self.assertEqual(workflow.resolve_ref_megapixels("previz_0_25mp", 1569, 1880)[1], 0.25)
        self.assertEqual(workflow.resolve_ref_megapixels("3.25mp", 1569, 1880)[1], 3.25)

        base = ["workflow", "--models", "models", "--prompt-file", "test.txt", "--output", "clip.mp4", "--seed", "19"]
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            with patch("sys.argv", [*base, "--ref", "a.png", "--ref", "b.png", "--ref-size", "comfy_max"]):
                workflow.parse_args()
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            with patch("sys.argv", [*base, "--ref", "a.png:max", "--ref-size", "comfy_max"]):
                workflow.parse_args()

    def test_stage1_and_stage2_honor_comfy_max_and_per_ref_sizes(self):
        import ctypes
        import numpy as np
        import torch
        from tools import h3_generate_latent as latent_mod
        from tools import h3_regenerate_tiles as tiles_mod
        from tools import open_h3_regenerate as refine_mod
        import h3_regenerate_workflow as top_workflow

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            models, _, binaries = create_assets(root)
            for key in workflow.IC_FILES:
                p = root / "ic" / key
                p.parent.mkdir(parents=True, exist_ok=True)
                p.touch()
            ic_assets = {key: root / "ic" / key for key in workflow.IC_FILES}
            (binaries / "tela_0518.exe").touch()
            prompt = root / "prompt.txt"
            prompt.write_text("Sofia and Bender", encoding="utf-8")
            ref_a = root / "bender.jpg"
            ref_b = root / "sofia.png"
            ref_a.touch()
            ref_b.touch()

            # Stage 1 H3Picture.megapixels
            recorded_draft_mps = []

            class FakeDraftDLL:
                def h3_open_ex(self, opts_ptr, count, _cb, _ctx):
                    return 1

                def h3_render(self, _engine, inputs_ptr, out_ptr):
                    inp = ctypes.cast(inputs_ptr, ctypes.POINTER(latent_mod.H3Inputs)).contents
                    recorded_draft_mps.append([inp.sheets[i].megapixels for i in range(inp.sheet_count)])
                    out = ctypes.cast(out_ptr, ctypes.POINTER(latent_mod.H3Outputs)).contents
                    lat = np.zeros((24 * 2 * 4 * 4,), dtype=np.float32)
                    audio = np.zeros((16 * 2,), dtype=np.float32)
                    frames = np.zeros((5 * 64 * 64 * 3,), dtype=np.uint8)
                    out._keep = (lat, audio, frames)
                    out.latent = lat.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
                    out.latent_floats = lat.size
                    out.audio = audio.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
                    out.audio_samples = 16
                    out.audio_rate = 32000
                    out.frames = frames.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8))
                    out.frame_count = 5
                    out.width = 64
                    out.height = 64
                    return 0

                def h3_get_output_spec(self, _engine, spec_ptr):
                    spec = ctypes.cast(spec_ptr, ctypes.POINTER(latent_mod.H3OutputSpec)).contents
                    spec.latent_c, spec.latent_t, spec.latent_h, spec.latent_w = (24, 2, 4, 4)
                    return 0

                def h3_close(self, _engine):
                    return None

            bender_pic = np.zeros((1880, 1569, 3), dtype=np.uint8)
            sofia_pic = np.zeros((2048, 736, 3), dtype=np.uint8)
            with patch.object(latent_mod, "read_picture", side_effect=[bender_pic, sofia_pic, bender_pic, sofia_pic]), \
                    patch.object(latent_mod, "load_and_verify_h3_dll", return_value=FakeDraftDLL()), \
                    patch.object(latent_mod, "write_safetensors_f32"), \
                    patch.object(latent_mod, "write_wav_f32"), \
                    patch.object(latent_mod, "encode_preview"):
                b1 = root / "b1"
                b1.mkdir()
                d_args = argparse.Namespace(
                    bin=binaries, models=root, prompt_file=prompt, ref=[ref_a, ref_b], option=[],
                    turbo_8_profile="turbo_8step_dynamic_cfg", distance_attention=None,
                    width=1344, height=576, frames=5, seed=24107,
                )
                latent_mod.generate(d_args, b1)
                self.assertAlmostEqual(recorded_draft_mps[-1][0], (1569 * 1880 + 1) / 1_048_576.0, places=5)
                self.assertAlmostEqual(recorded_draft_mps[-1][1], (736 * 2048 + 1) / 1_048_576.0, places=5)

                b2 = root / "b2"
                b2.mkdir()
                d_args.ref_image_size = "comfy_max"
                d_args.ref_size = ["h3_1_5mp", "hd_2mp"]
                latent_mod.generate(d_args, b2)
                self.assertAlmostEqual(recorded_draft_mps[-1][0], 1.5, places=5)
                self.assertAlmostEqual(recorded_draft_mps[-1][1], 2.0, places=5)

            # Stage 2 untiled open_h3_regenerate.refine() emits numeric mp, never :max
            draft_mp4 = root / "draft.mp4"
            draft_mp4.touch()
            latent = root / "draft.safetensors"
            latent.touch()
            recorded_cmds = []

            class FakeSafeOpen:
                def __enter__(self):
                    return self

                def __exit__(self, *exc):
                    return False

                def metadata(self):
                    return {"recipe": json.dumps({"sigmas": workflow.IC_GRID})}

            def fake_probe(path, _ffprobe):
                p = Path(path)
                if p == ref_a:
                    return {"streams": [{"codec_type": "video", "width": 1569, "height": 1880}]}
                if p == ref_b:
                    return {"streams": [{"codec_type": "video", "width": 736, "height": 2048}]}
                return {"streams": [{"codec_type": "video", "nb_frames": "5", "width": 64, "height": 64, "r_frame_rate": "24/1"}]}

            def fake_load_file(path):
                if Path(path) == ic_assets["silence"]:
                    return {"audio_latents": torch.zeros(2, 32, 207)}
                return {"video": torch.zeros(1, 24, 2, 4, 4)}

            def fake_subproc_run(cmd, *, check, env, cwd=None):
                recorded_cmds.append(cmd)
                Path(cmd[cmd.index("-o") + 1]).touch()

            def fake_export(ffmpeg, ffprobe, intermediate, source, output, count, w, h):
                output.write_bytes(b"refined")

            with patch.dict(workflow.IC_FILES, ic_assets), \
                    patch.dict(top_workflow.IC_FILES, ic_assets), \
                    patch.object(refine_mod, "probe", side_effect=fake_probe), \
                    patch.object(refine_mod, "load_file", side_effect=fake_load_file), \
                    patch.object(refine_mod, "safe_open", return_value=FakeSafeOpen()), \
                    patch.object(refine_mod, "save_file"), \
                    patch.object(refine_mod, "command"), \
                    patch.object(refine_mod, "upscale", return_value=torch.zeros(24, 2, 8, 8)), \
                    patch.object(refine_mod, "make_curve_adapter"), \
                    patch.object(refine_mod, "export_video", side_effect=fake_export), \
                    patch.object(refine_mod.torch.cuda, "set_device"), \
                    patch.object(refine_mod.torch.cuda, "empty_cache"), \
                    patch.object(refine_mod.subprocess, "run", side_effect=fake_subproc_run):
                argv_default = [
                    "prog", "--input", str(draft_mp4), "--latent", str(latent),
                    "--prompt-file", str(prompt), "--models", str(models), "--bin", str(binaries),
                    "--size", "128x128", "--output", str(root / "out_def.mp4"),
                    "--ref", str(ref_a), "--ref", str(ref_b),
                ]
                with patch.object(sys, "argv", argv_default):
                    refine_mod.refine(refine_mod.parse_args())
                ref_vals = [recorded_cmds[-1][i + 1] for i, a in enumerate(recorded_cmds[-1]) if a == "--ref"]
                self.assertEqual(ref_vals[0], f"{ref_a.resolve()}:2.813073158mp")
                self.assertEqual(ref_vals[1], f"{ref_b.resolve()}:1.437500954mp")
                self.assertFalse(any(v.endswith(":max") for v in ref_vals))

                argv_per = [
                    "prog", "--input", str(draft_mp4), "--latent", str(latent),
                    "--prompt-file", str(prompt), "--models", str(models), "--bin", str(binaries),
                    "--size", "128x128", "--output", str(root / "out_per.mp4"),
                    "--refine-steps", "5", "--ref", f"{ref_a}:1.5mp", "--ref", f"{ref_b}:hd",
                ]
                with patch.object(sys, "argv", argv_per):
                    refine_mod.refine(refine_mod.parse_args())
                ref_vals2 = [recorded_cmds[-1][i + 1] for i, a in enumerate(recorded_cmds[-1]) if a == "--ref"]
                self.assertEqual(ref_vals2[0], f"{ref_a.resolve()}:1.500000000mp")
                self.assertEqual(ref_vals2[1], f"{ref_b.resolve()}:2.000000000mp")

            # Stage 2 tiled keeps comfy_max / h3_1_5mp for refs and 1.0 for tail anchor
            tail_img = root / "tail.png"
            tail_img.touch()
            recorded_tile_mps = []
            keepalive = []

            class FakeTileDLL:
                def __init__(self):
                    self._last_geom = (24, 2, 8, 6)

                    def h3_open(opts_ptr, count):
                        return 1

                    def h3_set(engine, opts_ptr, count):
                        return 0

                    def h3_render(engine, inputs_ptr, out_ptr):
                        inp = ctypes.cast(inputs_ptr, ctypes.POINTER(latent_mod.H3Inputs)).contents
                        if inp.sheet_count:
                            recorded_tile_mps.append([inp.sheets[i].megapixels for i in range(inp.sheet_count)])
                        out = ctypes.cast(out_ptr, ctypes.POINTER(latent_mod.H3Outputs)).contents
                        lw, lh = inp.width // 16, inp.height // 16
                        lat_buf = np.zeros((24 * 2 * lh * lw,), dtype=np.float32)
                        rgb_buf = np.zeros((5 * inp.height * inp.width * 3,), dtype=np.uint8)
                        keepalive.extend((lat_buf, rgb_buf))
                        out.latent = lat_buf.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
                        out.latent_floats = lat_buf.size
                        out.frames = rgb_buf.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8))
                        out.frame_count = 5
                        out.width = inp.width
                        out.height = inp.height
                        self._last_geom = (24, 2, lh, lw)
                        return 0

                    def h3_get_output_spec(engine, spec_ptr):
                        spec = ctypes.cast(spec_ptr, ctypes.POINTER(latent_mod.H3OutputSpec)).contents
                        spec.latent_c, spec.latent_t, spec.latent_h, spec.latent_w = self._last_geom
                        return 0

                    def h3_close(engine):
                        return None

                    self.h3_open = h3_open
                    self.h3_set = h3_set
                    self.h3_render = h3_render
                    self.h3_get_output_spec = h3_get_output_spec
                    self.h3_close = h3_close

            tools_dir = str(workflow.ROOT / "tools")
            if tools_dir not in sys.path:
                sys.path.insert(0, tools_dir)
            import h3_generate_latent as top_latent_mod
            import tela_x2_runner as x2_mod
            with patch.object(x2_mod, "load_and_verify_h3_dll", return_value=FakeTileDLL()), \
                    patch.object(top_latent_mod, "read_picture", side_effect=[bender_pic, np.zeros((128, 128, 3), dtype=np.uint8)] * 2), \
                    patch.object(tiles_mod, "encode_strips"):
                t_args = argparse.Namespace(
                    models=models, bin=binaries, device=0, window_frames=0,
                    ref=[ref_a], prompt_file=prompt, seed=workflow.REFINE_SEED,
                )
                tiles_mod.refine_spatial_tiles(
                    t_args, np.zeros((24, 2, 8, 8), dtype=np.float32),
                    workflow.recipe_paths(models, None), root / "sharp.safetensors",
                    root, root / "tile_out.mp4", (0.48, 0.36, 0.12, 0.0), 5, 5, 24,
                    [(4, tail_img)], "15872mb",
                )
                self.assertAlmostEqual(recorded_tile_mps[-1][0], (1569 * 1880 + 1) / 1_048_576.0, places=5)
                self.assertAlmostEqual(recorded_tile_mps[-1][1], 1.0, places=5)

    def test_studio_and_flow_ref_size_defaults_and_inheritance(self):
        from tela_flow.compiler import compile_graph
        from tela_flow.contracts import GRAPH_SCHEMA
        from tela_flow.pack_helpers import read_bundle_info
        from tela_flow.packs.h3_draft import pack as draft_pack
        from tela_flow.packs.h3_regenerate import pack as regen_pack
        from tela_flow.registry import FlowRegistry

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            models, loras, binaries = create_assets(root)
            cfg = {"models_dir": str(loras.parent), "extra_models_dir": str(models)}
            ref = root / "ref.png"
            ref.touch()

            with patch("studio.app.BIN_DIR", binaries):
                reg_plan = compile_video_plan(
                    VideoGenReq(prompt="Animate <Picture 1>.", video_pipeline="open_h3_regenerate", ref_image=str(ref)),
                    cfg, {"gpu_device": 0}, is_preview=True,
                )
                self.assertTrue(reg_plan["ok"], reg_plan["conflicts"])
                self.assertEqual(reg_plan["effective"]["ref_image_size"], "comfy_max")
                self.assertEqual(reg_plan["cmd"][reg_plan["cmd"].index("--ref-image-size") + 1], "comfy_max")
                self.assertEqual(reg_plan["cmd"][reg_plan["cmd"].index("--ref") + 1], str(ref))

                hd_plan = compile_video_plan(
                    VideoGenReq(
                        prompt="Animate <Picture 1>.", video_pipeline="open_h3_regenerate",
                        ref_image=str(ref), ref_image_size="hd_2mp",
                    ),
                    cfg, {"gpu_device": 0}, is_preview=True,
                )
                self.assertEqual(hd_plan["effective"]["ref_image_size"], "hd_2mp")
                self.assertEqual(hd_plan["cmd"][hd_plan["cmd"].index("--ref-image-size") + 1], "hd_2mp")

            # Legacy omitted video_pipeline + explicit ref_image_size="comfy_match" stays standard mode
            std_req = VideoGenReq(prompt="Hello", ref_image=str(ref), ref_image_size="comfy_match")
            self.assertEqual(std_req.video_pipeline, "standard")

            with patch("studio.app.load_config", return_value={"models_dir": "models"}), \
                    patch("studio.app.run_tela_doctor", return_value={}), \
                    patch("studio.app._enqueue_render_batch", return_value={"queued": 1, "tasks": []}) as submit:
                from studio import mcp_server
                bridge = _build_mcp_bridge()
                mcp_server.dispatch_mcp_tool(bridge, "submit_video", {"prompt": "Regen default"})
                req_mcp = submit.call_args.args[1]
                self.assertNotIn("ref_image_size", req_mcp.model_fields_set)
                self.assertEqual(req_mcp.video_pipeline, workflow.DEFAULT_VIDEO_PIPELINE)

            # Tela Flow bundle manifest + read_bundle_info + h3.draft + h3.regenerate_*
            bundle_dir = root / "scene.regenerate"
            (bundle_dir / "inputs").mkdir(parents=True)
            (bundle_dir / "draft.mp4").write_bytes(b"mp4")
            (bundle_dir / "draft.safetensors").write_bytes(b"lat")
            (bundle_dir / "inputs" / "prompt.txt").write_text("hi", encoding="utf-8")
            (bundle_dir / "inputs" / "reference_01.png").write_bytes(b"r1")
            (bundle_dir / "inputs" / "reference_02.png").write_bytes(b"r2")
            (bundle_dir / "workflow.json").write_text(json.dumps({
                "ref_image_size": "hd_2mp",
                "references": [
                    {"file": "reference_01.png", "size_mode": "comfy_max"},
                    {"file": "reference_02.png", "size_mode": "h3_1_5mp"},
                ],
            }), encoding="utf-8")
            binfo = read_bundle_info(bundle_dir)
            self.assertEqual(binfo["ref_image_size"], "hd_2mp")
            self.assertEqual(binfo["ref_sizes"], ["comfy_max", "h3_1_5mp"])

            ic_comp = regen_pack._compile_ic({}, {"bundle": binfo}, {})
            self.assertEqual(ic_comp["effective"]["sampler"], "up4_nosharp")
            self.assertIs(ic_comp["effective"]["ic_sharp"], False)
            self.assertEqual(ic_comp["effective"]["ref_image_size"], "hd_2mp")
            self.assertEqual(ic_comp["effective"]["ref_sizes"], ["comfy_max", "h3_1_5mp"])
            cls_override = regen_pack._compile_classic({"ref_image_size": "tela_eco"}, {"bundle": binfo}, {})
            self.assertEqual(cls_override["effective"]["ref_sizes"], ["tela_eco", "tela_eco"])

            legacy_binfo = {**binfo, "ref_image_size": "", "ref_sizes": ["", ""]}
            leg_comp = regen_pack._compile_ic({}, {"bundle": legacy_binfo}, {})
            self.assertEqual(leg_comp["effective"]["ref_image_size"], "comfy_max")
            self.assertEqual(leg_comp["effective"]["ref_sizes"], ["comfy_max", "comfy_max"])

            graph = {
                "schema": GRAPH_SCHEMA,
                "id": "g_draft_ref_size",
                "title": "Draft Ref Size",
                "revision": 1,
                "nodes": {
                    "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "Chase"}, "inputs": {}},
                    "r": {
                        "type": "input.references", "version": 1, "xy": [0, 120],
                        "params": {"files": [
                            {"abs_path": str(ref), "name": "ref.png", "ref_size": "hd_2mp"},
                        ]},
                        "inputs": {},
                    },
                    "d": {"type": "h3.draft", "version": 1, "xy": [280, 0], "params": {}, "inputs": {"prompt": "p.text", "references": "r.images"}},
                },
                "targets": ["d"],
            }
            plan_flow = compile_graph(graph, FlowRegistry())
            d_eff = plan_flow["nodes"]["d"]["compiled"]["effective"]
            self.assertEqual(d_eff["ref_image_size"], "comfy_max")
            self.assertEqual(d_eff["ref_sizes"], ["hd_2mp"])

    def test_draft_lms_enhance_smart_default_and_warnings(self):
        base = ["workflow", "--models", "models", "--prompt-file", "test.txt", "--output", "clip.mp4", "--seed", "19"]
        with patch("sys.argv", base):
            cli_args = workflow.parse_args()
        self.assertEqual(cli_args.draft_lms_enhance, "auto")
        self.assertTrue(workflow.resolve_draft_lms_enhance("auto", draft_only=True, has_assets=True))
        self.assertTrue(workflow.resolve_draft_lms_enhance("auto", draft_only=False, has_assets=True))
        self.assertFalse(workflow.resolve_draft_lms_enhance("auto", draft_only=False, has_assets=False))
        self.assertTrue(workflow.resolve_draft_lms_enhance("on", draft_only=False, has_assets=False))
        self.assertFalse(workflow.resolve_draft_lms_enhance("off", draft_only=True, has_assets=True))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            models, loras, binaries = create_assets(root)
            cfg = {"models_dir": str(loras.parent), "extra_models_dir": str(models)}
            with patch("studio.app.BIN_DIR", binaries):
                auto_no_weights = compile_video_plan(
                    VideoGenReq(prompt="Night road", seconds=5, video_pipeline="open_h3_regenerate"),
                    cfg, {"gpu_device": 0}, is_preview=True,
                )
                self.assertTrue(auto_no_weights["ok"], auto_no_weights["conflicts"])
                self.assertEqual(auto_no_weights["effective"]["draft_lms_mode"], "auto")
                self.assertIs(auto_no_weights["effective"]["draft_lms_enhance"], False)
                self.assertNotIn("draft_lms_double_pass", {c["id"] for c in auto_no_weights["conflicts"]})

                missing_on = compile_video_plan(
                    VideoGenReq(prompt="Night road", seconds=5, video_pipeline="open_h3_regenerate", draft_lms_enhance="on"),
                    cfg, {"gpu_device": 0}, is_preview=True,
                )
                self.assertFalse(missing_on["ok"])
                self.assertIn("draft_lms_weights", {c["id"] for c in missing_on["conflicts"]})

                for rel in (workflow.TAOMATE_RESTORE_LORA, workflow.LMS_RESTORE_LORA):
                    p = models / rel
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.touch()
                auto_with_weights = compile_video_plan(
                    VideoGenReq(prompt="Night road", seconds=5, video_pipeline="open_h3_regenerate"),
                    cfg, {"gpu_device": 0}, is_preview=True,
                )
                self.assertTrue(auto_with_weights["ok"], auto_with_weights["conflicts"])
                self.assertEqual(auto_with_weights["effective"]["draft_lms_mode"], "auto")
                self.assertIs(auto_with_weights["effective"]["draft_lms_enhance"], True)
                self.assertNotIn("draft_lms_double_pass", {c["id"] for c in auto_with_weights["conflicts"]})

                forced_on = compile_video_plan(
                    VideoGenReq(prompt="Night road", seconds=5, video_pipeline="open_h3_regenerate", draft_lms_enhance="on"),
                    cfg, {"gpu_device": 0}, is_preview=True,
                )
                self.assertTrue(forced_on["ok"], forced_on["conflicts"])
                self.assertIs(forced_on["effective"]["draft_lms_enhance"], True)
                self.assertIn("--draft-lms-enhance", forced_on["cmd"])
                self.assertEqual(forced_on["cmd"][forced_on["cmd"].index("--draft-lms-enhance") + 1], "on")
                self.assertNotIn("draft_lms_double_pass", {c["id"] for c in forced_on["conflicts"]})

                forced_off = compile_video_plan(
                    VideoGenReq(prompt="Night road", seconds=5, video_pipeline="open_h3_regenerate", draft_lms_enhance="off"),
                    cfg, {"gpu_device": 0}, is_preview=True,
                )
                self.assertTrue(forced_off["ok"], forced_off["conflicts"])
                self.assertIs(forced_off["effective"]["draft_lms_enhance"], False)
                self.assertEqual(forced_off["cmd"][forced_off["cmd"].index("--draft-lms-enhance") + 1], "off")

                # Verify --draft-only with auto invokes h3_lms_restore.py and updates draft.mp4 + draft.safetensors
                prompt = root / "prompt.txt"
                prompt.write_text("Night road", encoding="utf-8")
                output = root / "standalone.mp4"
                turbo8 = models / workflow.TURBO_8STEP_LORA
                turbo8.parent.mkdir(parents=True, exist_ok=True)
                turbo8.touch()
                argv = [
                    "workflow", "--models", str(models), "--draft-lora-dir", str(loras),
                    "--bin", str(binaries), "--prompt-file", str(prompt), "--output", str(output),
                    "--frames", "24", "--seed", "19", "--draft-only",
                ]
                with patch("sys.argv", argv):
                    wf_args = workflow.parse_args()

                calls = []

                def fake_run(cmd, *, check, env):
                    calls.append(cmd)
                    script = Path(cmd[3]).name
                    if script == "h3_generate_latent.py":
                        dest = Path(cmd[cmd.index("--output") + 1])
                        dest.mkdir()
                        (dest / "draft.mp4").write_bytes(b"raw-mp4")
                        (dest / "draft.safetensors").write_bytes(b"raw-latent")
                    elif script == "h3_lms_restore.py":
                        self.assertEqual(Path(cmd[cmd.index("--input") + 1]).read_bytes(), b"raw-mp4")
                        Path(cmd[cmd.index("--output") + 1]).write_bytes(b"sharp-mp4")
                        Path(cmd[cmd.index("--save-latent") + 1]).write_bytes(b"sharp-latent")
                    else:
                        raise AssertionError(f"Unexpected subprocess call: {cmd}")

                with patch.object(workflow.importlib.util, "find_spec", return_value=object()), \
                        patch.object(workflow.subprocess, "run", side_effect=fake_run):
                    workflow.run(wf_args)

                self.assertEqual(len(calls), 2)
                self.assertEqual(Path(calls[1][3]).name, "h3_lms_restore.py")
                bundle = output.with_suffix(".regenerate")
                self.assertEqual((bundle / "draft.mp4").read_bytes(), b"sharp-mp4")
                self.assertEqual((bundle / "draft.safetensors").read_bytes(), b"sharp-latent")
                manifest = json.loads((bundle / "workflow.json").read_text(encoding="utf-8"))
                self.assertEqual(manifest["draft_lms_mode"], "auto")
                self.assertIs(manifest["draft_lms_enhance"], True)
                self.assertEqual(manifest["latent_sha256"], workflow.file_hash(bundle / "draft.safetensors"))
