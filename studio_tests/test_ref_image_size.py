"""Tests for ref_image_size modes across Studio compilers, MCP schemas, UI wiring, and locales."""

from __future__ import annotations

import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
import zlib

from studio.app import (
    ImageGenReq,
    SwapGenReq,
    VideoGenReq,
    compile_image_plan,
    compile_swap_plan,
    compile_video_plan,
    normalize_ref_image_size,
    resolve_ref_image_spec,
)
from studio import mcp_server

ROOT = Path(__file__).resolve().parents[1]


def _write_dummy_png(path: Path, width: int, height: int) -> Path:
    """Write a minimal valid RGB PNG header+IHDR+IDAT+IEND with arbitrary dimensions."""
    def _chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00\x00\x00\x00")
    png = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")
    path.write_bytes(png)
    return path


def _fake_hw_doc() -> dict:
    return {
        "gpu_cc": 89,
        "gpu_name": "RTX 4090",
        "vram_total_gb": 24.0,
        "vram_free_gb": 22.0,
        "commit_avail_gb": 96.0,
        "tela_version": "0.5.3",
        "gpu_device": 0,
        "gpu_count": 1,
        "available_dit": ["minimax-h3-fl2va-int4.safetensors"],
        "available_text_encoders": ["qwen3vl_32b_minimax_h3_int8_convrot.safetensors"],
        "available_loras": [],
        "available_refmods": [],
    }


def _fake_cfg() -> dict:
    return {
        "models_dir": "",
        "vram_policy": "auto",
        "text_quant": "int8",
        "gpu_limit": 0,
    }


def _extract_ref_args(cmd: list[str]) -> list[str]:
    return [cmd[i + 1] for i in range(len(cmd) - 1) if cmd[i] == "--ref"]


class RefImageSizeUnitTests(unittest.TestCase):
    def test_normalize_aliases_and_fallback(self):
        self.assertEqual(normalize_ref_image_size(None), "comfy_match")
        self.assertEqual(normalize_ref_image_size(""), "comfy_match")
        self.assertEqual(normalize_ref_image_size("match"), "comfy_match")
        self.assertEqual(normalize_ref_image_size("ComfyUI Match"), "comfy_match")
        self.assertEqual(normalize_ref_image_size("2.0mp"), "hd_2mp")
        self.assertEqual(normalize_ref_image_size("HD"), "hd_2mp")
        self.assertEqual(normalize_ref_image_size("max"), "comfy_max")
        self.assertEqual(normalize_ref_image_size("comfyui-max"), "comfy_max")
        self.assertEqual(normalize_ref_image_size("eco"), "tela_eco")
        self.assertEqual(normalize_ref_image_size("unknown_garbage"), "comfy_match")

    def test_resolve_ref_image_spec_all_four_modes(self):
        with TemporaryDirectory() as tmp:
            big_portrait = _write_dummy_png(Path(tmp) / "portrait_4k.png", 3060, 5440)
            hd_shot = _write_dummy_png(Path(tmp) / "hd_shot.png", 1344, 768)

            # 1) comfy_match leaves path bare so tela.exe fits canvas pixel area
            spec, meta = resolve_ref_image_spec(str(big_portrait), "comfy_match", 3)
            self.assertEqual(spec, str(big_portrait))
            self.assertFalse(meta["high_vram_warn"])

            # 2) hd_2mp forces clean 2.0mp cap
            spec, meta = resolve_ref_image_spec(str(big_portrait), "hd_2mp", 3)
            self.assertEqual(spec, f"{big_portrait}:2.0mp")
            self.assertFalse(meta["high_vram_warn"])

            # 3) comfy_max caps short edge at 2048px (3060x5440 -> 2048x3648 = 7.125mp) and warns
            spec, meta = resolve_ref_image_spec(str(big_portrait), "comfy_max", 1)
            self.assertEqual(meta["target_w"], 2048)
            self.assertEqual(meta["target_h"], 3648)
            self.assertAlmostEqual(meta["effective_mp"], 7.125, places=3)
            self.assertTrue(meta["high_vram_warn"])
            self.assertTrue(spec.endswith(":7.125mp"))

            # 3b) comfy_max on HD <= 2048px doesn't upscale or warn
            spec_hd, meta_hd = resolve_ref_image_spec(str(hd_shot), "comfy_max", 1)
            self.assertEqual((meta_hd["target_w"], meta_hd["target_h"]), (1344, 768))
            self.assertFalse(meta_hd["high_vram_warn"])
            self.assertTrue(spec_hd.startswith(str(hd_shot) + ":"))

            # 4) tela_eco preserves legacy thresholds for video/image & swap
            spec_e2, _ = resolve_ref_image_spec(str(hd_shot), "tela_eco", 2)
            self.assertEqual(spec_e2, f"{hd_shot}:0.92mp")
            spec_e3, _ = resolve_ref_image_spec(str(hd_shot), "tela_eco", 3)
            self.assertEqual(spec_e3, f"{hd_shot}:0.5mp")
            spec_sp1, _ = resolve_ref_image_spec(str(hd_shot), "tela_eco", 1, swap_role="swap_primary")
            self.assertEqual(spec_sp1, f"{hd_shot}:0.92mp")
            spec_sp2, _ = resolve_ref_image_spec(str(hd_shot), "tela_eco", 2, swap_role="swap_primary")
            self.assertEqual(spec_sp2, f"{hd_shot}:0.6mp")
            spec_sx, _ = resolve_ref_image_spec(str(hd_shot), "tela_eco", 2, swap_role="swap_extra")
            self.assertEqual(spec_sx, f"{hd_shot}:0.5mp")

    def test_video_swap_and_image_compilers_emit_expected_ref_specs(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)
            big = str(_write_dummy_png(p / "rear_4k.png", 3060, 5440))
            crew = str(_write_dummy_png(p / "crew.png", 1344, 756))
            sofia = str(_write_dummy_png(p / "sofia.png", 1344, 756))
            vid_ref = str(p / "motion.mp4")
            Path(vid_ref).write_bytes(b"\x00" * 16)

            cfg, doc = _fake_cfg(), _fake_hw_doc()

            # Multi-ref video: default comfy_match leaves images bare, keeps video intact
            plan_match = compile_video_plan(
                VideoGenReq(
                    prompt="test prompt",
                    video_submode="multiref",
                    ref_items=[big, crew, sofia, vid_ref],
                    ref_image_size="comfy_match",
                ),
                cfg,
                doc,
                is_preview=True,
            )
            self.assertEqual(plan_match["effective"]["ref_image_size"], "comfy_match")
            self.assertEqual(_extract_ref_args(plan_match["cmd"]), [big, crew, sofia, vid_ref])
            self.assertFalse(any(c["id"] == "ref_max_high_vram" for c in plan_match["conflicts"]))

            # hd_2mp applies :2.0mp only to image refs, never to video refs
            plan_hd = compile_video_plan(
                VideoGenReq(
                    prompt="test prompt",
                    video_submode="multiref",
                    ref_items=[big, vid_ref],
                    ref_image_size="hd_2mp",
                ),
                cfg,
                doc,
                is_preview=True,
            )
            self.assertEqual(_extract_ref_args(plan_hd["cmd"]), [f"{big}:2.0mp", vid_ref])

            # comfy_max triggers non-blocking ref_max_high_vram warning with fix_patch
            plan_max = compile_video_plan(
                VideoGenReq(
                    prompt="test prompt",
                    video_submode="standard",
                    ref_image=big,
                    ref_image_size="comfy_max",
                ),
                cfg,
                doc,
                is_preview=True,
            )
            warn = next((c for c in plan_max["conflicts"] if c["id"] == "ref_max_high_vram"), None)
            self.assertIsNotNone(warn)
            self.assertEqual(warn["severity"], "warn")
            self.assertEqual(warn["fix_patch"], {"ref_image_size": "hd_2mp"})

            # tela_eco on 3 images in multiref applies 0.5mp
            plan_eco = compile_video_plan(
                VideoGenReq(
                    prompt="test prompt",
                    video_submode="multiref",
                    ref_items=[big, crew, sofia],
                    ref_image_size="tela_eco",
                ),
                cfg,
                doc,
                is_preview=True,
            )
            self.assertEqual(_extract_ref_args(plan_eco["cmd"]), [f"{big}:0.5mp", f"{crew}:0.5mp", f"{sofia}:0.5mp"])

            # Swap compiler respects comfy_max warning & hd_2mp without breaking guide_video
            plan_swap = compile_swap_plan(
                SwapGenReq(
                    role_image=big,
                    extra_ref_images=[crew],
                    guide_video=vid_ref,
                    ref_image_size="comfy_max",
                ),
                cfg,
                doc,
                guide_input_path_str=vid_ref,
                is_preview=True,
            )
            self.assertEqual(plan_swap["effective"]["ref_image_size"], "comfy_max")
            self.assertTrue(any(c["id"] == "ref_max_high_vram" for c in plan_swap["conflicts"]))

            # Image compiler respects hd_2mp & ref_max_high_vram
            plan_img = compile_image_plan(
                ImageGenReq(prompt="portrait", ref_images=[big], ref_image_size="comfy_max"),
                cfg,
                doc,
                is_preview=True,
            )
            self.assertEqual(plan_img["effective"]["ref_image_size"], "comfy_max")
            self.assertTrue(any(c["id"] == "ref_max_high_vram" for c in plan_img["conflicts"]))

    def test_mcp_server_accepts_valid_and_rejects_invalid_ref_image_size(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "outputs"
            for sub in ("images", "videos", "swaps", "uploads"):
                (out / sub).mkdir(parents=True, exist_ok=True)
            (out / "uploads" / "ref.png").write_bytes(b"\x89PNG\r\n\x1a\n")
            (out / "uploads" / "drv.mp4").write_bytes(b"\x00" * 16)
            recorded = []

            bridge = mcp_server.McpBridge(
                studio_version="0.5.3",
                upload_dir=out / "uploads",
                output_dir=out,
                get_capabilities=lambda: {},
                submit_image=lambda p: recorded.append(("image", p)) or {"ok": True},
                submit_video=lambda p: recorded.append(("video", p)) or {"ok": True},
                submit_swap=lambda p: recorded.append(("swap", p)) or {"ok": True},
                extract_last_frame=lambda k, r: {},
                list_queue=lambda: {},
                get_task_status=lambda t: {},
                cancel_task=lambda t: {},
                list_history=lambda k, s, l: {},
            )

            mcp_server.dispatch_mcp_tool(bridge, "submit_video", {"prompt": "hi", "ref_image_size": "hd_2mp"})
            mcp_server.dispatch_mcp_tool(bridge, "submit_image", {"prompt": "hi", "ref_image_size": "comfy_max"})
            mcp_server.dispatch_mcp_tool(
                bridge,
                "submit_swap",
                {"role_media_id": "upload:ref.png", "video_media_id": "upload:drv.mp4", "ref_image_size": "tela_eco"},
            )
            self.assertEqual([x[1]["ref_image_size"] for x in recorded], ["hd_2mp", "comfy_max", "tela_eco"])

            with self.assertRaises(ValueError):
                mcp_server.dispatch_mcp_tool(bridge, "submit_video", {"prompt": "hi", "ref_image_size": "invalid_mode"})

    def test_frontend_html_and_locales_have_ref_image_size_wiring(self):
        html = (ROOT / "studio" / "static" / "index.html").read_text(encoding="utf-8")
        for eid in ("bsRefSize", "psRefSize", "bvRefSize", "pvRefSize", "biRefSize", "piRefSize"):
            self.assertIn(f'id="{eid}"', html)
            self.assertIn(f'id="{eid}Hint"', html)
        for token in ("REF_SIZE_OPTIONS", "REF_SIZE_TOOLTIP_ROWS", "REF_SIZE_HINTS", "comfy_match", "hd_2mp", "comfy_max", "tela_eco"):
            self.assertIn(token, html)

        cn = json.loads((ROOT / "studio" / "static" / "locales" / "zh-CN.json").read_text(encoding="utf-8"))
        ru = json.loads((ROOT / "studio" / "static" / "locales" / "ru.json").read_text(encoding="utf-8"))
        self.assertIn("参考图尺寸模式", cn)
        self.assertIn("参考图尺寸模式", ru)


if __name__ == "__main__":
    unittest.main()
