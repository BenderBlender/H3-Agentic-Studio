"""Unit tests for Tela Studio Warm Server translation, lifecycle state, and CUDA 13 detection."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from studio.warm_server import WarmServerManager, cli_cmd_to_serve_request


class WarmServerTranslationTests(unittest.TestCase):
    def test_image_render_translates_at_prompt_and_injects_lora_none(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            pfile = Path(td) / "prompt.txt"
            pfile.write_text("  A red apple on oak wood\n", encoding="utf-8")
            cmd = [
                str(ROOT_DIR / "bin" / "tela.exe"),
                "render",
                "--models",
                r"V:\Tela_Models",
                "--checkpoint",
                "minimax-h3-image-int4.safetensors",
                "--image-vae",
                "auto",
                "--quant",
                "dit=w4a8",
                "--qkv-chunk",
                "auto",
                "--size",
                "1024x1024",
                "--frames",
                "1",
                "--audio",
                "none",
                "--seed",
                "42",
                "--preview",
                "on",
                "--prompt",
                f"@{pfile}",
                "-o",
                r"V:\Tela_Output\images\test.png",
            ]
            tr = cli_cmd_to_serve_request(cmd, active_device=0)
            self.assertTrue(tr.supported, tr.reason)
            self.assertEqual(tr.kind, "image")
            self.assertEqual(tr.endpoint, "/render")
            self.assertEqual(tr.payload["prompt"], "  A red apple on oak wood")
            self.assertEqual(tr.payload["out"], r"V:\Tela_Output\images\test.png")
            self.assertEqual(tr.payload["frames"], 1)
            self.assertEqual(tr.payload["size"], "1024x1024")
            self.assertEqual(tr.payload["quant"], ["dit=w4a8"])
            self.assertIn("lora=none", tr.payload["options"])
            self.assertIn("qkv-chunk=auto", tr.payload["options"])
            self.assertIn("checkpoint=minimax-h3-image-int4.safetensors", tr.payload["options"])

    def test_video_render_preserves_lora_and_routes_to_async_v1_videos(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            pfile = Path(td) / "vid_prompt.txt"
            pfile.write_text("Ocean waves at sunset", encoding="utf-8")
            cmd = [
                str(ROOT_DIR / "bin" / "tela.exe"),
                "render",
                "--models",
                r"V:\Tela_Models",
                "--checkpoint",
                "minimax-h3-ref2va-int4.safetensors",
                "--quant",
                "dit=w4a8",
                "--quant",
                "vae-video-dec=int8",
                "--lora",
                "pika_h3_flex_ref2va_v1_bf16.safetensors:1.0:branch",
                "--sampler",
                "lcm",
                "--cfg",
                "1.0",
                "--knots",
                "1.0,0.5,0.0",
                "--spark",
                "on",
                "--qkv-chunk",
                "auto",
                "--ref-tokens",
                "full",
                "--size",
                "896x512",
                "--frames",
                "22",
                "--audio",
                "generate",
                "--crf",
                "16",
                "--pix-fmt",
                "yuv420p",
                "--seed",
                "123",
                "--prompt",
                f"@{pfile}",
                "-o",
                r"V:\Tela_Output\videos\wave.mp4",
            ]
            tr = cli_cmd_to_serve_request(cmd, active_device=0)
            self.assertTrue(tr.supported, tr.reason)
            self.assertEqual(tr.kind, "video")
            self.assertEqual(tr.endpoint, "/v1/videos")
            self.assertEqual(tr.payload["model"], "minimax-h3-ref2va-int4.safetensors")
            self.assertEqual(tr.payload["frames"], 22)
            self.assertEqual(tr.payload["audio"], "generate")
            self.assertEqual(tr.payload["sampler"], "lcm")
            self.assertIn("lora=pika_h3_flex_ref2va_v1_bf16.safetensors:1.0:branch", tr.payload["options"])
            self.assertIn("spark=on", tr.payload["options"])
            self.assertIn("qkv-chunk=auto", tr.payload["options"])
            self.assertIn("ref-tokens=full", tr.payload["options"])
            self.assertIn("knots=1.0,0.5,0.0", tr.payload["options"])
            self.assertNotIn("lora=none", tr.payload["options"])
            self.assertFalse(any(opt.startswith("checkpoint=") for opt in tr.payload["options"]))

    def test_fallback_cases(self) -> None:
        base_out = ["-o", r"V:\Tela_Output\videos\x.mp4", "--prompt", "hello", "--frames", "22"]
        cases = [
            (["tela.exe", "quantize", "--input", "a"], "not render"),
            (["tela.exe", "render", "--shots", "@shots.json", "-o", r"V:\out.mp4"], "--shots"),
            (["tela.exe", "render", "--capture-hessians", r"V:\h.bin", *base_out], "Hessian"),
            (["tela.exe", "render", "--hessians", r"V:\h.bin", *base_out], "Hessian"),
            (["tela.exe", "render", "--audio", r"V:\track.wav", "--prompt", "hello", "-o", r"V:\out.mp4"], "audio"),
            (["tela.exe", "render", "--device", "1", *base_out], "GPU 1"),
        ]
        for cmd, expected_frag in cases:
            tr = cli_cmd_to_serve_request(cmd, active_device=0)
            self.assertFalse(tr.supported, f"Expected fallback for {cmd}")
            self.assertIn(expected_frag, tr.reason)

    def test_deque_log_tail_over_120_lines(self) -> None:
        mgr = WarmServerManager(
            tela_exe=ROOT_DIR / "bin" / "tela.exe",
            root_dir=ROOT_DIR,
            presets_dir=ROOT_DIR / "presets",
            env_builder=lambda _cfg: {},
        )
        for idx in range(155):
            mgr._append_log(f"line-{idx}")
        st = mgr.status({"warm_server_port": 18999})
        self.assertEqual(len(st["logs"]), 120)
        self.assertEqual(st["logs"][0], "line-35")
        self.assertEqual(st["logs"][-1], "line-154")


class StudioEnvAndCudaTests(unittest.TestCase):
    def test_cuda_13_runtime_detected_as_ok(self) -> None:
        os.environ.setdefault("TELA_OUTPUT_DIR", r"V:\Tela_Output")
        import studio.app as studio_app

        details = studio_app.check_cuda_runtime_details()
        self.assertTrue(details["ok"], f"CUDA runtime should be detected cleanly: {details}")
        self.assertIn(details.get("cuda_major"), (12, 13))  # official releases ship cu128 and cu134 builds
        self.assertEqual(studio_app.OUTPUT_DIR, Path(r"V:\Tela_Output"))

    def test_extra_models_bf16_detection_and_direct_access(self) -> None:
        from studio.model_registry import inspect_safetensors_header, direct_model_path, bind_model_paths
        import studio.app as studio_app

        eros_bf16 = Path(r"M:\Models\diffusion_models\H3\10Eros_Max\10Eros_Max_h3_8stepTURBO_beta6_pruned.safetensors")
        if eros_bf16.is_file():
            info = inspect_safetensors_header(eros_bf16, gpu_cc=89)
            self.assertTrue(info["is_tela_compatible"], info)
            self.assertEqual(info["precision"], "bf16")

        hyperflow_lora = Path(r"M:\Models\diffusion_models\hyperflow\custom_node_hyperflow_8step_v1.0_comfyui_pruned.safetensors")
        if hyperflow_lora.is_file():
            hinfo = inspect_safetensors_header(hyperflow_lora, gpu_cc=89)
            self.assertFalse(hinfo["is_tela_compatible"], "LoRA files must not be classified as DiT checkpoints")

        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "extra"
            primary = Path(td) / "primary"
            primary.mkdir()
            fn = "example.safetensors"
            model = src / "diffusion_models" / "H3" / fn
            lora = src / "loras" / "H3" / "community" / fn
            for original in (model, lora):
                original.parent.mkdir(parents=True)
                original.write_bytes(b"original")
            cfg = dict(extra_models_dir=str(src), comfyui_fallback=True)
            self.assertEqual(studio_app._fallback_model_roots(cfg), [src.resolve()])
            cmd = ["render", "--checkpoint", fn, "--lora", fn+":0.8:branch"]
            bind_model_paths(cmd, str(primary), [src])
            self.assertEqual(cmd, ["render", "--checkpoint", str(model), "--lora", str(lora)+":0.8:branch"])
            self.assertTrue(all(x.stat().st_nlink == 1 for x in (model, lora)))
            self.assertFalse((src / "diffusion_models" / fn).exists())
            model.unlink()
            self.assertFalse(direct_model_path(src, "diffusion_models", fn).exists())
            self.assertFalse(studio_app._fallback_model_roots(dict(cfg, comfyui_fallback=False)))

        env_on = studio_app._tela_runtime_env({
            "models_dir": r"V:\Tela_Models",
            "comfyui_fallback": True,
            "extra_models_dir": r"M:\Models",
        })
        self.assertEqual(env_on.get("TELA_MODELS"), r"V:\Tela_Models")
        self.assertEqual(env_on.get("COMFYUI_MODELS"), r"M:\Models" if Path(r"M:\Models").is_dir() else "off")
        env_off = studio_app._tela_runtime_env({
            "models_dir": r"V:\Tela_Models",
            "comfyui_fallback": False,
            "extra_models_dir": r"M:\Models",
        })
        self.assertEqual(env_off.get("TELA_MODELS"), r"V:\Tela_Models")
        self.assertEqual(env_off.get("COMFYUI_MODELS"), "off")


if __name__ == "__main__":
    unittest.main()
