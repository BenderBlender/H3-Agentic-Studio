"""Unit tests for Skill #12 temporal de-smear runner, health check, and Studio API routes."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = ROOT / "tools"
STUDIO_DIR = ROOT / "studio"
for _p in (str(ROOT), str(TOOLS_DIR), str(STUDIO_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import temporal_desmear_runner as tdr  # noqa: E402
import app as studio_app  # noqa: E402


DEMO_VIDEO = Path(r"V:\Tela_Output\Knowledge_Base_Demos\12_temporal_desmear\00_drafts\R_raw_draft.mp4")


class TemporalDesmearRunnerTests(unittest.TestCase):
    def test_frame_grid_math(self) -> None:
        cases = [(1, 5), (5, 5), (6, 22), (22, 22), (100, 107), (120, 124), (124, 124), (362, 362)]
        for raw, expected in cases:
            self.assertEqual(tdr.padded_h3_frames(raw), expected, f"raw={raw}")
        self.assertEqual(tdr.latent_t_for_frames(1), 1)
        self.assertEqual(tdr.latent_t_for_frames(5), 2)
        self.assertEqual(tdr.latent_t_for_frames(124), 37)
        with self.assertRaises(ValueError):
            tdr.latent_t_for_frames(100)

    def test_health_and_escalation_order(self) -> None:
        h = tdr.check_temporal_desmear_health()
        self.assertTrue(h["ok"], f"missing={h['missing']}")
        self.assertTrue(h["all_ready"], f"missing={h['missing']}")
        self.assertTrue(h["kb_demos_ready"], f"demos dir missing: {h['kb_demos_dir']}")
        ids = [s["id"] for s in h["systems"]]
        self.assertEqual(
            ids,
            [
                "hyro_v3_ultra",
                "derope_pika",
                "retime_pika_roundtrip",
                "retime_pika_flow",
                "retime_pika_raw",
            ],
        )
        self.assertFalse(h["systems"][0]["commercial_ok"])
        self.assertTrue(h["systems"][1]["commercial_ok"])
        self.assertTrue(h["systems"][2]["commercial_ok"])

    def test_dry_run_with_zero_refs(self) -> None:
        if not DEMO_VIDEO.is_file():
            self.skipTest(f"Demo video missing: {DEMO_VIDEO}")
        out_dummy = Path(r"V:\Tela_Cache\tmp\test_desmear_dry_out.mp4")
        for sid in ("hyro_v3_ultra", "derope_pika", "retime_pika_roundtrip"):
            rep = tdr.run_temporal_desmear(
                input_video=DEMO_VIDEO,
                output_video=out_dummy,
                system_id=sid,
                refs=[],
                dry_run=True,
            )
            self.assertTrue(rep["dry_run"])
            self.assertEqual(rep["system"], sid)
            self.assertEqual(rep["orig_frames"], 124)
            self.assertEqual(rep["padded_frames"], 124)
            self.assertFalse(rep["needs_pad"])
            self.assertEqual(rep["refs_count"], 0)
            self.assertTrue(rep["port_cmd"])

    def test_studio_api_endpoints_and_demo_guard(self) -> None:
        client = TestClient(studio_app.app)
        r_sys = client.get("/api/temporal-desmear/systems")
        self.assertEqual(r_sys.status_code, 200)
        data = r_sys.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["default_system"], "hyro_v3_ultra")
        self.assertEqual(data["kb_demo_url"], "/api/temporal-desmear/demos/Compare_Temporal_Desmear.html")

        r_demo = client.get("/api/temporal-desmear/demos/Compare_Temporal_Desmear.html")
        self.assertEqual(r_demo.status_code, 200)
        self.assertIn("Skill #12", r_demo.text)

        r_bad = client.get("/api/temporal-desmear/demos/..%2F..%2Fsecret.txt")
        self.assertIn(r_bad.status_code, (400, 404))


if __name__ == "__main__":
    unittest.main()
