"""Unit tests for `tools/h3_lms_restore.py` and Tela Flow `upscale.lms_restore`."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = ROOT / "tools"
BIN_DIR = ROOT / "bin"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import h3_lms_restore as lms  # noqa: E402
from tela_flow.compiler import compile_graph  # noqa: E402
from tela_flow.registry import FlowRegistry  # noqa: E402
from tela_flow.templates import list_templates  # noqa: E402


TEMP_BASE = Path(r"V:\Tela_Cache\tmp")


def _make_test_mp4(
    path: Path,
    *,
    width: int = 256,
    height: int = 160,
    frames: int = 12,
    fps: int = 24,
    with_audio: bool = False,
) -> None:
    ffmpeg = BIN_DIR / "ffmpeg.exe"
    if not ffmpeg.is_file():
        raise unittest.SkipTest("bin/ffmpeg.exe not available")
    dur = frames / float(fps)
    cmd = [
        str(ffmpeg),
        "-nostdin",
        "-v",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c=#336699:s={width}x{height}:d={dur:.6f}:r={fps}",
    ]
    if with_audio:
        cmd.extend(["-f", "lavfi", "-i", f"sine=frequency=440:duration={dur:.6f}"])
    cmd.extend(["-frames:v", str(frames), "-c:v", "libx264", "-pix_fmt", "yuv420p"])
    if with_audio:
        cmd.extend(["-c:a", "aac", "-shortest"])
    cmd.append(str(path))
    subprocess.run(cmd, check=True)


class TestH3LmsRestore(unittest.TestCase):
    def test_padded_frames_grid(self):
        cases = {
            5: 5,
            6: 22,
            22: 22,
            23: 39,
            120: 124,
            124: 124,
            240: 243,
            360: 362,
        }
        for src, expected in cases.items():
            with self.subTest(src=src):
                self.assertEqual(lms.padded_frames(src), expected)
        with self.assertRaises(ValueError):
            lms.padded_frames(4)

    def test_resolve_target_size(self):
        self.assertEqual(lms.resolve_target_size(1024, 576), (1024, 576))
        self.assertEqual(lms.resolve_target_size(1000, 570), (992, 576))
        self.assertEqual(lms.resolve_target_size(422, 736, size_arg="576x1024"), (576, 1024))
        self.assertEqual(lms.resolve_target_size(1024, 576, megapixels=0.59), (1056, 576))
        self.assertEqual(lms.resolve_target_size(422, 736, megapixels=0.59), (608, 1024))
        with self.assertRaises(ValueError):
            lms.resolve_target_size(1024, 576, size_arg="1000x576")
        with self.assertRaises(ValueError):
            lms.resolve_target_size(1024, 576, megapixels=0.0)
        with self.assertRaises(ValueError):
            lms.resolve_target_size(1024, 576, size_arg="invalid")

    def test_dry_run_presets_and_fail_fast(self):
        TEMP_BASE.mkdir(parents=True, exist_ok=True)
        old_temp = os.environ.get("TEMP")
        old_tmp = os.environ.get("TMP")
        os.environ["TEMP"] = str(TEMP_BASE)
        os.environ["TMP"] = str(TEMP_BASE)
        td = Path(tempfile.mkdtemp(prefix="test_lms_", dir=str(TEMP_BASE)))
        try:
            src_24 = td / "src_24.mp4"
            src_30 = td / "src_30.mp4"
            src_short = td / "src_short.mp4"
            _make_test_mp4(src_24, width=256, height=160, frames=12, fps=24)
            _make_test_mp4(src_30, width=256, height=160, frames=12, fps=30)
            _make_test_mp4(src_short, width=256, height=160, frames=4, fps=24)

            parser = lms.build_parser()

            # 1. author_lms (fixed: TaoMate + AddGuide + Canvas + audio=generate, s0=0.85, shift=6/6)
            args_a = parser.parse_args([
                "--input", str(src_24),
                "--output", str(td / "out_a.mp4"),
                "--preset", "author_lms",
                "--dry-run",
            ])
            plan_a = lms.restore_video(args_a)
            cmd_a = plan_a["tela_cmd"]
            self.assertEqual(plan_a["padded_frames"], 22)
            self.assertEqual(plan_a["guide_mode"], "canvas_and_inband_cond")
            self.assertEqual(plan_a["audio_mode"], "generate")
            self.assertIn("--canvas", cmd_a)
            self.assertIn("--extend", cmd_a)
            ext_val = cmd_a[cmd_a.index("--extend") + 1]
            self.assertTrue(ext_val.endswith(":at=0:no-audio:soft"), ext_val)
            self.assertNotIn("--ref", cmd_a)
            self.assertEqual(cmd_a[cmd_a.index("--shift") + 1], "6/6")
            self.assertEqual(cmd_a[cmd_a.index("--knots") + 1], "0.85,0.7,0.54,0.38,0.2,0")
            self.assertEqual(cmd_a[cmd_a.index("--audio") + 1], "generate")
            self.assertEqual(cmd_a[cmd_a.index("--spark") + 1], "off")
            loras_a = [cmd_a[i + 1] for i, tok in enumerate(cmd_a) if tok == "--lora"]
            self.assertEqual(len(loras_a), 2)
            self.assertTrue(loras_a[0].endswith("minimax_h3_taomate_3step_lora_avg_rank_19_bf16.safetensors:1:branch"), loras_a[0])
            self.assertTrue(loras_a[1].endswith("minimax_h3_lms_v1.0_r64.safetensors:1:branch"), loras_a[1])

            # 2. author_lms_13
            args_13 = parser.parse_args([
                "--input", str(src_24),
                "--output", str(td / "out_13.mp4"),
                "--preset", "author_lms_13",
                "--plan-only",
            ])
            plan_13 = lms.restore_video(args_13)
            cmd_13 = plan_13["tela_cmd"]
            loras_13 = [cmd_13[i + 1] for i, tok in enumerate(cmd_13) if tok == "--lora"]
            self.assertTrue(loras_13[1].endswith("minimax_h3_lms_v1.0_r64.safetensors:1.3:branch"), loras_13[1])

            # 2b. explicit raw legacy pure-noise override with Turbo4
            args_raw = parser.parse_args([
                "--input", str(src_24),
                "--output", str(td / "out_raw.mp4"),
                "--preset", "author_lms",
                "--guide-mode", "inband_cond",
                "--lora-backbone", "turbo4",
                "--steps", "8",
                "--shift", "12/3",
                "--audio-mode", "none",
                "--plan-only",
            ])
            plan_raw = lms.restore_video(args_raw)
            cmd_raw = plan_raw["tela_cmd"]
            self.assertEqual(plan_raw["guide_mode"], "inband_cond")
            self.assertNotIn("--canvas", cmd_raw)
            self.assertIn("--extend", cmd_raw)
            self.assertEqual(cmd_raw[cmd_raw.index("--steps") + 1], "8")
            self.assertEqual(cmd_raw[cmd_raw.index("--shift") + 1], "12/3")
            self.assertEqual(cmd_raw[cmd_raw.index("--audio") + 1], "none")
            loras_raw = [cmd_raw[i + 1] for i, tok in enumerate(cmd_raw) if tok == "--lora"]
            self.assertTrue(loras_raw[0].endswith("minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors:1:branch"), loras_raw[0])

            # 3. default preset is ours_taomate_ref (+ save-latent + ref + scene-prompt + warnings)
            ref_img = td / "hero.png"
            ref_img.write_bytes(b"")
            args_o = parser.parse_args([
                "--input", str(src_24),
                "--output", str(td / "out_o.mp4"),
                "--save-latent", str(td / "out_o.safetensors"),
                "--ref", str(ref_img),
                "--scene-prompt", "Hero standing on a wet neon street.",
                "--window-frames", "10",
                "--window-overlap", "4",
                "--dry-run",
            ])
            plan_o = lms.restore_video(args_o)
            cmd_o = plan_o["tela_cmd"]
            self.assertEqual(plan_o["preset"], "ours_taomate_ref")
            self.assertIn("--canvas", cmd_o)
            self.assertIn("--ref", cmd_o)
            self.assertEqual(cmd_o.count("--ref"), 2)
            self.assertNotIn("--extend", cmd_o)
            self.assertEqual(cmd_o[cmd_o.index("--shift") + 1], "6/6")
            self.assertEqual(cmd_o[cmd_o.index("--knots") + 1], "0.9,0.74,0.58,0.4,0.2,0")
            self.assertTrue(cmd_o[cmd_o.index("-o") + 1].endswith(".safetensors"))
            self.assertNotIn("--crf", cmd_o)
            self.assertIsNotNone(plan_o["decode_cmd"])
            self.assertEqual(plan_o["decode_cmd"][1], "decode")
            self.assertIn("--window-frames", cmd_o)
            self.assertEqual(cmd_o[cmd_o.index("--window-frames") + 1], "10")
            self.assertIn("Scene description: Hero standing on a wet neon street.", plan_o["prompt"])
            self.assertIn(lms.DRAFT_LMS_WARNING, plan_o["warnings"])

            # 4. Fail-fast checks
            with self.assertRaises(FileNotFoundError):
                lms.restore_video(parser.parse_args([
                    "--input", str(td / "does_not_exist.mp4"),
                    "--output", str(td / "x.mp4"),
                    "--dry-run",
                ]))
            with self.assertRaises(ValueError):
                lms.restore_video(parser.parse_args([
                    "--input", str(src_30),
                    "--output", str(td / "x30.mp4"),
                    "--dry-run",
                ]))
            with self.assertRaises(ValueError):
                lms.restore_video(parser.parse_args([
                    "--input", str(src_short),
                    "--output", str(td / "xs.mp4"),
                    "--dry-run",
                ]))
        finally:
            if old_temp is None:
                os.environ.pop("TEMP", None)
            else:
                os.environ["TEMP"] = old_temp
            if old_tmp is None:
                os.environ.pop("TMP", None)
            else:
                os.environ["TMP"] = old_tmp
            shutil.rmtree(td, ignore_errors=True)

    def test_tela_flow_node_and_template_compile(self):
        reg = FlowRegistry()
        spec = reg.get_node("upscale.lms_restore")
        self.assertIsNotNone(spec)
        compiled = spec.compile(
            {"lms_strength": -1.0, "size_mode": "match_1x", "vae_decode": "auto", "seed": "42"},
            {"video": {"pending": True}},
            {},
        )
        self.assertEqual(compiled["errors"], [], compiled["errors"])
        self.assertEqual(compiled["effective"]["preset"], "ours_taomate_ref")
        self.assertTrue(compiled["warnings"])
        self.assertIn(lms.DRAFT_LMS_WARNING_RU, compiled["warnings"])

        author_compiled = spec.compile(
            {"preset": "author_lms", "lms_strength": -1.0, "size_mode": "match_1x", "vae_decode": "auto", "seed": "42"},
            {"video": {"pending": True}},
            {},
        )
        self.assertEqual(author_compiled["errors"], [], author_compiled["errors"])
        self.assertEqual(author_compiled["effective"]["preset"], "author_lms")
        self.assertEqual(len(author_compiled["warnings"]), 2)
        self.assertTrue(any(f["id"] == "guide" and f["label"] == "canvas+AddGuide" for f in author_compiled["features"]))

        tpls = list_templates(reg)
        tpl = next((t for t in tpls if t["id"] == "lms_author_restore_1x"), None)
        self.assertIsNotNone(tpl)
        self.assertTrue(tpl.get("recommended"))
        self.assertTrue(tpl.get("ready"), tpl.get("missing"))

        graph = tpl["graph"]
        graph = {
            **graph,
            "nodes": {
                **graph["nodes"],
                "video": {
                    **graph["nodes"]["video"],
                    "params": {"file": "dummy.mp4"},
                },
            },
        }
        plan = compile_graph(graph, reg, fast_preview=True)
        # Missing dummy file causes input error, while upscale.lms_restore itself must have valid config.
        self.assertIn("lms", plan["nodes"])
        self.assertEqual(plan["nodes"]["lms"]["compiled"]["effective"]["preset"], "ours_taomate_ref")

    def test_prompt_presets_custom_override_and_input_audio(self):
        TEMP_BASE.mkdir(parents=True, exist_ok=True)
        old_temp = os.environ.get("TEMP")
        old_tmp = os.environ.get("TMP")
        os.environ["TEMP"] = str(TEMP_BASE)
        os.environ["TMP"] = str(TEMP_BASE)
        td = Path(tempfile.mkdtemp(prefix="test_lms_pa_", dir=str(TEMP_BASE)))
        try:
            src_silent = td / "silent.mp4"
            src_audio = td / "with_audio.mp4"
            _make_test_mp4(src_silent, width=256, height=160, frames=12, fps=24, with_audio=False)
            _make_test_mp4(src_audio, width=256, height=160, frames=12, fps=24, with_audio=True)
            parser = lms.build_parser()

            # 1. ours_taomate_ref default audio=input falls back cleanly to none on silent video
            plan_s = lms.restore_video(parser.parse_args([
                "--input", str(src_silent),
                "--output", str(td / "out_s.mp4"),
                "--dry-run",
            ]))
            self.assertEqual(plan_s["audio_mode_requested"], "input")
            self.assertEqual(plan_s["audio_mode"], "none")
            self.assertEqual(plan_s["audio_fallback_reason"], "input has no audio stream")
            self.assertEqual(plan_s["prompt_preset"], "author_photo")
            self.assertIn("natural photorealistic appearance", plan_s["prompt"])

            # 2. ours_taomate_ref with audio stream extracts WAV padded to 22/24s and passes --audio <wav>
            plan_a = lms.restore_video(parser.parse_args([
                "--input", str(src_audio),
                "--output", str(td / "out_a.mp4"),
                "--prompt-preset", "cartoon_2d",
                "--scene-prompt", "Two characters sparring in a basement.",
                "--dry-run",
            ]))
            cmd_a = plan_a["tela_cmd"]
            self.assertEqual(plan_a["audio_mode"], "input")
            self.assertIsNotNone(plan_a["input_audio_wav"])
            self.assertTrue(cmd_a[cmd_a.index("--audio") + 1].endswith("input_audio.wav"))
            self.assertEqual(len(plan_a["ffmpeg_cmds"]), 3)
            extract_cmd = plan_a["ffmpeg_cmds"][1]
            self.assertIn(f"apad=whole_dur={22 / 24.0:.6f}", extract_cmd)
            self.assertEqual(plan_a["prompt_preset"], "cartoon_2d")
            self.assertNotIn("natural photorealistic appearance", plan_a["prompt"])
            self.assertIn("Do not make it photorealistic.", plan_a["prompt"])
            self.assertIn("Scene description: Two characters sparring in a basement.", plan_a["prompt"])

            # 3. Verbatim custom prompt override (also supports --audio-mode draft alias)
            plan_c = lms.restore_video(parser.parse_args([
                "--input", str(src_audio),
                "--output", str(td / "out_c.mp4"),
                "--preset", "author_lms",
                "--audio-mode", "draft",
                "--prompt", "Sharpen ink lines only. Keep mouths completely closed.",
                "--dry-run",
            ]))
            self.assertEqual(plan_c["prompt_preset"], "custom")
            self.assertEqual(plan_c["prompt"], "Sharpen ink lines only. Keep mouths completely closed.")
            self.assertEqual(plan_c["audio_mode"], "input")
            self.assertTrue(plan_c["tela_cmd"][plan_c["tela_cmd"].index("--audio") + 1].endswith("input_audio.wav"))

            # 4. custom preset without text fails fast
            with self.assertRaises(ValueError):
                lms.restore_video(parser.parse_args([
                    "--input", str(src_audio),
                    "--output", str(td / "out_bad.mp4"),
                    "--prompt-preset", "custom",
                    "--dry-run",
                ]))

            # 5. Tela Flow upscale.lms_restore validates custom empty prompt and accepts cartoon_2d + input
            reg = FlowRegistry()
            spec = reg.get_node("upscale.lms_restore")
            bad = spec.compile(
                {"prompt_preset": "custom", "custom_prompt": "", "audio_mode": "input"},
                {"video": {"pending": True}},
                {},
            )
            self.assertTrue(bad["errors"])
            ok = spec.compile(
                {"prompt_preset": "cartoon_2d", "custom_prompt": "", "audio_mode": "input"},
                {"video": {"pending": True}},
                {},
            )
            self.assertEqual(ok["errors"], [])
            self.assertEqual(ok["effective"]["prompt_preset"], "cartoon_2d")
            self.assertEqual(ok["effective"]["audio_mode"], "input")

            # 6. Studio API endpoint returns presets metadata
            from studio.app import api_lms_prompt_presets
            meta = api_lms_prompt_presets()
            self.assertEqual(meta["default_prompt_preset"], "author_photo")
            preset_ids = [p["id"] for p in meta["prompt_presets"]]
            self.assertIn("cartoon_2d", preset_ids)
            self.assertIn("custom", preset_ids)
            self.assertIn("input", meta["audio_modes"])
        finally:
            if old_temp is None:
                os.environ.pop("TEMP", None)
            else:
                os.environ["TEMP"] = old_temp
            if old_tmp is None:
                os.environ.pop("TMP", None)
            else:
                os.environ["TMP"] = old_tmp
            shutil.rmtree(td, ignore_errors=True)

    def test_chrono_trigger_helpers_and_dry_run(self):
        self.assertEqual(lms.resolve_chrono_dilated_cap(362, 0, 124, 22), 1042)
        self.assertEqual(lms.resolve_chrono_dilated_cap(124, 0, 124, 22), 362)
        self.assertEqual(lms.resolve_chrono_dilated_cap(22, 0, 124, 22), 73)
        self.assertEqual(lms.resolve_chrono_dilated_cap(362, 500, 124, 22), 500)
        self.assertEqual(lms.recover_chrono_indices([1, 3, 2, 4], 4, pos="center"), [0, 2, 4, 7])
        self.assertEqual(lms.recover_chrono_indices([1, 3, 2, 4], 4, pos="first"), [0, 1, 4, 6])
        self.assertEqual(
            lms.recover_chrono_indices([1, 3, 4], 3, pos="center", holds_orig=[1, 3, 2]),
            [0, 2, 4],
        )

        TEMP_BASE.mkdir(parents=True, exist_ok=True)
        td = Path(tempfile.mkdtemp(prefix="test_lms_chrono_", dir=str(TEMP_BASE)))
        try:
            src_24 = td / "src_24.mp4"
            _make_test_mp4(src_24, width=256, height=160, frames=22, fps=24, with_audio=True)
            parser = lms.build_parser()
            plan = lms.restore_video(parser.parse_args([
                "--input", str(src_24),
                "--output", str(td / "out_chrono.mp4"),
                "--preset", "ours_taomate_ref",
                "--chrono-trigger",
                "--dry-run",
            ]))
            self.assertTrue(plan["chrono_trigger"])
            self.assertEqual(plan["chrono_retime_boost"], 0.4)
            self.assertEqual(plan["chrono_recover_pos"], "center")
            self.assertEqual(plan["chrono_dilated_cap"], 73)
            self.assertEqual(Path(plan["binary"]).name, "tela_retime.exe")
            self.assertEqual(Path(plan["decode_binary"]).name, "tela.exe")
            lora_names = [(Path(l["path"]).name, l["strength"], l["mode"]) for l in plan["loras"]]
            self.assertIn(("minimax_h3_taomate_3step_lora_avg_rank_19_bf16.safetensors", 1.0, "branch"), lora_names)
            self.assertIn(("minimax_h3_lms_v1.0_r64.safetensors", 0.85, "branch"), lora_names)
            self.assertIn(("H3-Re-Time-v1.safetensors", 0.4, "branch"), lora_names)
            cmd = plan["tela_cmd"]
            self.assertEqual(cmd[cmd.index("--frames") + 1], "73")
            self.assertTrue(cmd[cmd.index("-o") + 1].endswith(".safetensors"))
            self.assertIsNotNone(plan["decode_cmd"])
            self.assertIn("minimax_h3_video_vae_mt_fp16.safetensors", " ".join(plan["decode_cmd"]))
        finally:
            shutil.rmtree(td, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
