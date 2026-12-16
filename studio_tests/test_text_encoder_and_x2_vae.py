"""Unit and ASGI integration tests for full INT8 Text Encoder and MiniMax-H3-X2-Detail-VAE."""

from __future__ import annotations

import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest

from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

os.environ.setdefault("TELA_OUTPUT_DIR", r"V:\Tela_Output")

import studio.app as studio_app
from studio.model_registry import inspect_text_encoder_header, inspect_video_vae_header
from tools import tela_x2_runner


def _write_fake_safetensors(
    path: Path,
    tensors: dict[str, tuple[str, list[int]]],
    meta: dict[str, str] | None = None,
) -> None:
    header: dict[str, object] = {}
    if meta:
        header["__metadata__"] = meta
    offset = 0
    for name, (dtype, shape) in tensors.items():
        header[name] = {"dtype": dtype, "shape": shape, "data_offsets": [offset, offset]}
    raw_hdr = json.dumps(header, ensure_ascii=False).encode("utf-8")
    with path.open("wb") as f:
        f.write(struct.pack("<Q", len(raw_hdr)))
        f.write(raw_hdr)


def _mock_doc(gpu_cc: int = 89) -> dict[str, object]:
    return {
        "gpu_cc": gpu_cc,
        "gpu_name": "NVIDIA GeForce RTX 4090",
        "tela_version": "0.5.8",
        "vram_total_gb": 24.0,
        "vram_free_gb": 22.0,
        "commit_avail_gb": 64.0,
        "models_roots": [],
    }


class TextEncoderAndX2VaeTests(unittest.TestCase):
    def test_text_encoder_header_precision_detection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            p_int8 = td_p / "qwen3vl_32b_minimax_h3_int8_convrot.safetensors"
            _write_fake_safetensors(
                p_int8,
                {
                    "language_model.layers.0.self_attn.q_proj.weight": ("I8", [5120, 5120]),
                    "language_model.layers.0.self_attn.q_proj.weight_scale": ("F32", [5120]),
                },
            )
            self.assertEqual(inspect_text_encoder_header(p_int8, gpu_cc=89)["precision"], "int8")
            self.assertTrue(inspect_text_encoder_header(p_int8, gpu_cc=89)["valid"])

            p_bf16 = td_p / "qwen3vl_32b_minimax_h3_bf16.safetensors"
            _write_fake_safetensors(
                p_bf16,
                {"language_model.layers.0.self_attn.q_proj.weight": ("BF16", [5120, 5120])},
            )
            self.assertEqual(inspect_text_encoder_header(p_bf16, gpu_cc=89)["precision"], "bf16")
            self.assertTrue(inspect_text_encoder_header(p_bf16, gpu_cc=89)["valid"])

            p_w4a8 = td_p / "qwen3vl_32b_minimax_h3_int4.safetensors"
            _write_fake_safetensors(
                p_w4a8,
                {"language_model.layers.0.self_attn.q_proj.weight_packed": ("U8", [5120, 2560])},
            )
            self.assertEqual(inspect_text_encoder_header(p_w4a8, gpu_cc=89)["precision"], "w4a8")

            p_nvfp4 = td_p / "qwen3vl_32b_minimax_h3_nvfp4.safetensors"
            _write_fake_safetensors(
                p_nvfp4,
                {
                    "language_model.layers.0.self_attn.q_proj.weight_packed": ("U8", [5120, 2560]),
                    "language_model.layers.0.self_attn.q_proj.weight_scale_2": ("F32", [1]),
                },
            )
            self.assertEqual(inspect_text_encoder_header(p_nvfp4, gpu_cc=89)["precision"], "nvfp4")
            self.assertFalse(inspect_text_encoder_header(p_nvfp4, gpu_cc=89)["valid"])
            self.assertTrue(inspect_text_encoder_header(p_nvfp4, gpu_cc=120)["valid"])

        real_int8 = Path(r"M:\Models\text_encoders\H3\qwen3vl_32b_minimax_h3_int8_convrot.safetensors")
        if real_int8.is_file():
            info = inspect_text_encoder_header(real_int8, gpu_cc=89)
            self.assertTrue(info["valid"], info)
            self.assertEqual(info["precision"], "int8")

    def test_video_vae_header_distinguishes_1x_vs_x2_detail(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            p_1x = td_p / "vae_1x.safetensors"
            _write_fake_safetensors(
                p_1x,
                {
                    "decoder.proj_out.weight": ("F16", [3072, 2048]),
                    "latents_mean": ("F32", [24]),
                },
            )
            i1 = inspect_video_vae_header(p_1x)
            self.assertFalse(i1["is_x2_detail"])
            self.assertEqual(i1["upscale"], 1)

            p_x2_fp16 = td_p / "vae_x2_fp16.safetensors"
            _write_fake_safetensors(
                p_x2_fp16,
                {
                    "decoder.proj_out.weight": ("F16", [12288, 2048]),
                    "latents_mean": ("F32", [24]),
                    "detail_b32.compress.weight": ("F32", [32, 256, 1, 1]),
                },
                meta={"pixel_shuffle": "2"},
            )
            i2 = inspect_video_vae_header(p_x2_fp16)
            self.assertTrue(i2["is_x2_detail"])
            self.assertTrue(i2["has_detail_b32"])
            self.assertEqual(i2["precision"], "fp16")
            self.assertEqual(i2["upscale"], 2)

            p_x2_int8 = td_p / "vae_x2_int8.safetensors"
            _write_fake_safetensors(
                p_x2_int8,
                {
                    "decoder.proj_out.weight": ("F16", [12288, 2048]),
                    "latents_mean": ("F32", [24]),
                    "decoder.mid.block_1.attn.qkv.qweight": ("I8", [2048, 2048]),
                    "detail_b32.out.weight": ("F32", [3, 64, 3, 3]),
                },
            )
            i3 = inspect_video_vae_header(p_x2_int8)
            self.assertTrue(i3["is_x2_detail"])
            self.assertTrue(i3["has_detail_b32"])
            self.assertEqual(i3["precision"], "int8")

        for fname, exp_prec in (
            ("MiniMax-H3-X2-Detail-v1-decoder-int8-convrot.safetensors", "int8"),
            ("MiniMax-H3-X2-Detail-v1.safetensors", "fp16"),
        ):
            p_real = Path(r"M:\Models\vae\H3\04_MiniMax-H3-X2-Detail-v1") / fname
            if p_real.is_file():
                ri = inspect_video_vae_header(p_real)
                self.assertTrue(ri["is_x2_detail"], fname)
                self.assertTrue(ri["has_detail_b32"], fname)
                self.assertEqual(ri["precision"], exp_prec)

    def test_select_quant_and_vram_respects_explicit_int8_text_encoder(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            mroot = Path(td)
            (mroot / "text_encoders").mkdir(parents=True)
            te_int8 = mroot / "text_encoders" / "qwen3vl_32b_minimax_h3_int8_convrot.safetensors"
            _write_fake_safetensors(
                te_int8,
                {
                    "language_model.layers.0.self_attn.q_proj.weight": ("I8", [5120, 5120]),
                    "language_model.layers.0.self_attn.q_proj.weight_scale": ("F32", [5120]),
                },
            )
            flags = studio_app.select_quant_and_lora_flags(
                "minimax-h3-fl2va-int4.safetensors",
                "none",
                24.0,
                "auto",
                gpu_cc=89,
                text_quant="w4a8",
                text_encoder=te_int8.name,
                models_dir=str(mroot),
                is_video=True,
            )
            quant_vals = [flags[i + 1] for i, tok in enumerate(flags[:-1]) if tok == "--quant"]
            self.assertIn("text=int8", quant_vals)
            self.assertNotIn("text=w4a8", quant_vals)
            self.assertIn("--text-encoder", flags)
            self.assertEqual(flags[flags.index("--text-encoder") + 1], te_int8.name)

        # Explicitly selecting full INT8 TE must account for 28GB TE commit even if global text_quant="w4a8"
        vplan_int8 = studio_app.evaluate_vram_and_window(
            vram_total_gb=24.0,
            vram_free_gb=22.0,
            commit_avail_gb=32.0,
            ckpt_precision="int4",
            dit_quant="w4a8",
            width=512,
            height=512,
            frames=22,
            is_image=False,
            is_swap=False,
            has_video_ref=False,
            ref_img_count=0,
            cfg=1.0,
            spark_off=False,
            spark_warmup=None,
            has_dwd=False,
            window_mode="auto",
            window_frames=141,
            window_overlap=39,
            vram_policy="auto",
            text_int4=False,
            text_quant="w4a8",
            text_encoder="qwen3vl_32b_minimax_h3_int8_convrot.safetensors",
        )
        self.assertTrue(vplan_int8["commit_tight"])

    def test_compile_plans_with_x2_detail_vae_and_guards(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            mroot = Path(td)
            for sub in ("diffusion_models", "loras", "vae", "text_encoders"):
                (mroot / sub).mkdir(parents=True, exist_ok=True)
            _write_fake_safetensors(
                mroot / "diffusion_models" / "minimax-h3-fl2va-int4.safetensors",
                {"blocks.0.attn.qkv.weight_packed": ("U8", [5376, 2688])},
            )
            _write_fake_safetensors(
                mroot / "diffusion_models" / "minimax-h3-ref2va-int4.safetensors",
                {"blocks.0.attn.qkv.weight_packed": ("U8", [5376, 2688])},
            )
            x2_name = "MiniMax-H3-X2-Detail-v1-decoder-int8-convrot.safetensors"
            _write_fake_safetensors(
                mroot / "vae" / x2_name,
                {
                    "decoder.proj_out.weight": ("F16", [12288, 2048]),
                    "latents_mean": ("F32", [24]),
                    "decoder.mid.block_1.attn.qkv.qweight": ("I8", [2048, 2048]),
                    "detail_b32.out.weight": ("F32", [3, 64, 3, 3]),
                },
            )
            te_name = "qwen3vl_32b_minimax_h3_int8_convrot.safetensors"
            _write_fake_safetensors(
                mroot / "text_encoders" / te_name,
                {
                    "language_model.layers.0.self_attn.q_proj.weight": ("I8", [5120, 5120]),
                    "language_model.layers.0.self_attn.q_proj.weight_scale": ("F32", [5120]),
                },
            )

            cfg = {"models_dir": str(mroot), "text_quant": "w4a8", "vram_policy": "auto", "comfyui_fallback": False}
            doc = _mock_doc(gpu_cc=89)

            # Video plan: X2 + Mode 2 B32 without refs -> warns non-blocking + wraps runner + 2x output_size
            vreq = studio_app.VideoGenReq(
                checkpoint="minimax-h3-fl2va-int4.safetensors",
                lora="none",
                text_encoder=te_name,
                video_vae=x2_name,
                x2_detail_ref=True,
                x2_detail_strength=0.85,
                aspect="1:1",
                mp="0.5",
                seconds=1.0,
                prompt="A crisp cinematic robot walking",
            )
            vplan = studio_app.compile_video_plan(vreq, cfg, doc, is_preview=True)
            self.assertTrue(vplan["ok"], vplan["conflicts"])
            self.assertTrue(vplan["effective"]["is_x2_vae"])
            self.assertEqual(vplan["effective"]["video_vae"], x2_name)
            self.assertIn("tela_x2_runner.py", " ".join(vplan["cmd"]))
            self.assertIn("--x2-detail-ref", vplan["cmd"])
            self.assertIn("0.85", vplan["cmd"])
            self.assertIn("text=int8", vplan["cmd"])
            self.assertNotIn("text=w4a8", vplan["cmd"])
            bw, bh = [int(x) for x in vplan["effective"]["size"].split("x")]
            self.assertEqual(vplan["effective"]["output_size"], f"{bw * 2}x{bh * 2}")
            cids = {c["id"] for c in vplan["conflicts"]}
            self.assertIn("x2_detail_ref_no_images", cids)

            # Video shots submode must be hard-blocked for X2 VAE
            vshots = vreq.model_copy(update={"video_submode": "shots", "shots": [{"prompt": "a", "seconds": 3}]})
            vshots_plan = studio_app.compile_video_plan(vshots, cfg, doc, is_preview=True)
            self.assertFalse(vshots_plan["ok"])
            self.assertIn("x2_shots_unsupported", {c["id"] for c in vshots_plan["conflicts"]})

            # Swap plan with X2 + ref image -> clean ok, Mode 2 enabled, no ref warning
            sreq = studio_app.SwapGenReq(
                guide_video="<guide_video>",
                role_image="<role_image>",
                checkpoint="minimax-h3-ref2va-int4.safetensors",
                lora="none",
                video_vae=x2_name,
                x2_detail_ref=True,
                x2_detail_strength=1.2,
                aspect="16:9",
                mp="0.5",
            )
            splan = studio_app.compile_swap_plan(sreq, cfg, doc, is_preview=True)
            self.assertTrue(splan["ok"], splan["conflicts"])
            self.assertTrue(splan["effective"]["is_x2_vae"])
            self.assertNotIn("x2_detail_ref_no_images", {c["id"] for c in splan["conflicts"]})

            # Image plan choosing X2 via image_vae overrides `--image-vae` to `off` in underlying render args
            ireq = studio_app.ImageGenReq(
                checkpoint="minimax-h3-fl2va-int4.safetensors",
                image_vae=x2_name,
                aspect="1:1",
                megapixels="4mp",
                prompt="A crisp still frame",
            )
            iplan = studio_app.compile_image_plan(ireq, cfg, doc, is_preview=True)
            self.assertTrue(iplan["ok"], iplan["conflicts"])
            self.assertTrue(iplan["effective"]["is_x2_vae"])
            self.assertIn("tela_x2_runner.py", " ".join(iplan["cmd"]))
            self.assertEqual(iplan["cmd"][iplan["cmd"].index("--image-vae") + 1], "off")
            self.assertEqual(iplan["effective"]["output_size"], "4096x4096")

    def test_tela_x2_runner_abi_and_cli_parsing(self) -> None:
        h3_dll = ROOT_DIR / "bin" / "h3.dll"
        if h3_dll.is_file():
            dll = tela_x2_runner.load_and_verify_h3_dll(h3_dll)
            self.assertEqual(int(dll.h3_abi_version()), 5)

        parsed = tela_x2_runner.parse_runner_cli([
            "--x2-vae", r"V:\fake\x2.safetensors",
            "--x2-detail-ref", "1",
            "--x2-detail-strength", "0.75",
            "--",
            "--checkpoint", "minimax-h3-fl2va-int4.safetensors",
            "--quant", "text=int8",
            "--text-encoder", "qwen3vl_32b_minimax_h3_int8_convrot.safetensors",
            "--size", "512x512",
            "--frames", "22",
            "--prompt", "hello",
            "-o", "out.mp4",
        ])
        self.assertTrue(parsed["x2_detail_ref"])
        self.assertAlmostEqual(parsed["x2_detail_strength"], 0.75)
        self.assertEqual(parsed["width"], 512)
        self.assertEqual(parsed["height"], 512)
        self.assertEqual(parsed["frames"], 22)
        self.assertIn("quant=text=int8", parsed["engine_options"])

        with self.assertRaises(ValueError):
            tela_x2_runner.parse_runner_cli(["--prompt", "hi", "-o", "out.mp4"])

        import numpy as np

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            sf_p = td_p / "lat.safetensors"
            arr = np.zeros((1, 24, 1, 4, 4), dtype=np.float32)
            tela_x2_runner.write_safetensors_f32(sf_p, {"video": arr})
            raw = sf_p.read_bytes()
            hlen = struct.unpack("<Q", raw[:8])[0]
            hdr = json.loads(raw[8 : 8 + hlen].decode("utf-8"))
            self.assertEqual(hdr["video"]["shape"], [1, 24, 1, 4, 4])

            wav_p = td_p / "aud.wav"
            tela_x2_runner.write_wav_f32(wav_p, np.zeros(64, dtype=np.float32), 32000, channels=2)
            self.assertEqual(wav_p.read_bytes()[:4], b"RIFF")

    def test_asgi_status_and_preview_cmd_with_te_and_x2_vae(self) -> None:
        client = TestClient(studio_app.app)
        st = client.get("/api/status")
        self.assertEqual(st.status_code, 200)
        models = st.json().get("models", {})
        self.assertIn("available_text_encoders", models)
        self.assertIn("available_video_vaes", models)

        te_names = {t["filename"] for t in models["available_text_encoders"]}
        vae_names = {v["filename"] for v in models["available_video_vaes"]}
        if "qwen3vl_32b_minimax_h3_int8_convrot.safetensors" in te_names:
            int8_te = next(
                t for t in models["available_text_encoders"] if t["filename"] == "qwen3vl_32b_minimax_h3_int8_convrot.safetensors"
            )
            self.assertEqual(int8_te["precision"], "int8")
        if (Path(r"M:\Models\vae\H3\04_MiniMax-H3-X2-Detail-v1") / "MiniMax-H3-X2-Detail-v1-decoder-int8-convrot.safetensors").is_file():
            self.assertIn("MiniMax-H3-X2-Detail-v1-decoder-int8-convrot.safetensors", vae_names)
            self.assertIn("MiniMax-H3-X2-Detail-v1.safetensors", vae_names)

            pv = client.post(
                "/api/preview-cmd",
                json={
                    "task": "video",
                    "mode": "pro",
                    "params": {
                        "checkpoint": "minimax-h3-fl2va-int4.safetensors",
                        "lora": "none",
                        "text_encoder": "qwen3vl_32b_minimax_h3_int8_convrot.safetensors",
                        "video_vae": "MiniMax-H3-X2-Detail-v1-decoder-int8-convrot.safetensors",
                        "x2_detail_ref": True,
                        "x2_detail_strength": 1.0,
                        "aspect": "1:1",
                        "mp": "0.5",
                        "seconds": 1.0,
                        "prompt": "test",
                    },
                },
            )
            self.assertEqual(pv.status_code, 200)
            body = pv.json()
            self.assertTrue(body["effective"]["is_x2_vae"])
            self.assertIn("text=int8", body["cmd_display"])
            self.assertIn("tela_x2_runner.py", body["cmd_display"])
            bw, bh = [int(x) for x in body["effective"]["size"].split("x")]
            self.assertEqual(body["effective"]["output_size"], f"{bw * 2}x{bh * 2}")


if __name__ == "__main__":
    unittest.main()
