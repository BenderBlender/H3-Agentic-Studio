"""CPU-only unit tests for tools/mannequin_master.py H3 5 + 17*k frame-grid padding."""

from __future__ import annotations

import base64
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import mannequin_master as mm  # noqa: E402

TEMP_ROOT = Path(r"V:\Tela_Cache\tmp")
ONE_PX_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _create_dummy_models(models_dir: Path, tela_models: Path) -> None:
    for rel in (
        mm.REF2VA_CKPT,
        mm.FL2VA_CKPT,
        mm.FL2VA_TURBO_V4_OVERLAY,
        mm.FL2VA_TURBO_V4_LORA,
        mm.TEXT_ENC,
        mm.VIDEO_VAE,
        mm.AUDIO_VAE,
    ):
        p = models_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"stub")
    dec = tela_models / mm.VIDEO_VAE_MT_FP16
    dec.parent.mkdir(parents=True, exist_ok=True)
    dec.write_bytes(b"stub")


class MannequinMasterFrameGridTests(unittest.TestCase):
    def test_padded_frames_grid_and_validation(self) -> None:
        expected = {
            1: 5,
            3: 5,
            5: 5,
            6: 22,
            17: 22,
            22: 22,
            33: 39,
            39: 39,
            46: 56,
            56: 56,
            85: 90,
            86: 90,
            100: 107,
            124: 124,
            360: 362,
            362: 362,
        }
        for raw_n, want in expected.items():
            with self.subTest(frames=raw_n):
                self.assertEqual(mm.padded_frames(raw_n), want)
        for bad in (0, -5):
            with self.subTest(bad_frames=bad):
                with self.assertRaises(ValueError):
                    mm.padded_frames(bad)

    def test_build_guide_vf_tpad_only_when_needed(self) -> None:
        vf_17 = mm._build_guide_vf(256, 256, 17, 22)
        self.assertIn("scale=256:256:", vf_17)
        self.assertTrue(vf_17.endswith(",tpad=stop_mode=clone:stop=5"))

        vf_360 = mm._build_guide_vf(1344, 768, 360, 362)
        self.assertTrue(vf_360.endswith(",tpad=stop_mode=clone:stop=2"))

        vf_39 = mm._build_guide_vf(336, 192, 39, 39)
        self.assertNotIn("tpad", vf_39)

    def test_stage_and_dry_run_pad_17f_guide_to_22f(self) -> None:
        TEMP_ROOT.mkdir(parents=True, exist_ok=True)
        for key in ("TEMP", "TMP", "TMPDIR"):
            os.environ[key] = str(TEMP_ROOT)
        ffmpeg = mm.DEFAULT_BIN_DIR / "ffmpeg.exe"
        ffprobe = mm.DEFAULT_BIN_DIR / "ffprobe.exe"
        if not ffmpeg.is_file() or not ffprobe.is_file():
            self.skipTest("bundled ffmpeg/ffprobe not present")

        with tempfile.TemporaryDirectory(prefix="mm-grid-", dir=str(TEMP_ROOT)) as td:
            root = Path(td)
            src_mp4 = root / "shot_17f.mp4"
            staged_mp4 = root / "shot_staged_22f.mp4"
            ref_png = root / "ref.png"
            prompt_txt = root / "prompt.txt"
            models_dir = root / "models"
            tela_models = root / "tela_models"
            work_dir = root / "work"
            ref_png.write_bytes(ONE_PX_PNG)
            prompt_txt.write_text("Test prompt.\n", encoding="utf-8")
            _create_dummy_models(models_dir, tela_models)

            subprocess.run([
                str(ffmpeg), "-hide_banner", "-v", "error", "-y",
                "-f", "lavfi", "-i", "testsrc2=size=64x64:rate=24",
                "-frames:v", "17", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-crf", "23",
                str(src_mp4),
            ], check=True)
            info_src = mm.probe_video(src_mp4, ffprobe)
            self.assertEqual(info_src["frames"], 17)

            pad_n = mm.padded_frames(info_src["frames"])
            self.assertEqual(pad_n, 22)
            vf = mm._build_guide_vf(256, 256, info_src["frames"], pad_n)
            subprocess.run([
                str(ffmpeg), "-hide_banner", "-v", "error", "-y",
                "-i", str(src_mp4), "-vf", vf, "-an",
                "-pix_fmt", "yuv420p", "-c:v", "libx264", "-crf", "14",
                str(staged_mp4),
            ], check=True)
            info_staged = mm.probe_video(staged_mp4, ffprobe)
            self.assertEqual(info_staged["frames"], 22)

            rep_m = mm.render_mannequin_master(
                src_mp4,
                root / "out_mannequin.mp4",
                size="256x256",
                work_dir=work_dir / "pass1",
                models_dir=models_dir,
                tela_models=tela_models,
                dry_run=True,
            )
            self.assertEqual(rep_m["frames"], 17)
            self.assertEqual(rep_m["padded_frames"], 22)
            self.assertIn("tpad=stop_mode=clone:stop=5", rep_m["guide_vf"])
            idx_m = rep_m["cmd"].index("--frames")
            self.assertEqual(rep_m["cmd"][idx_m + 1], "22")

            rep_p = mm.render_mannequin_to_previz(
                src_mp4,
                root / "out_previz.mp4",
                refs=[ref_png],
                prompt_file=prompt_txt,
                size="256x256",
                work_dir=work_dir / "pass2",
                models_dir=models_dir,
                tela_models=tela_models,
                dry_run=True,
            )
            self.assertEqual(rep_p["frames"], 17)
            self.assertEqual(rep_p["padded_frames"], 22)
            self.assertIn("tpad=stop_mode=clone:stop=5", rep_p["guide_vf"])
            idx_p = rep_p["draft_cmd"].index("--frames")
            self.assertEqual(rep_p["draft_cmd"][idx_p + 1], "22")


if __name__ == "__main__":
    unittest.main()
