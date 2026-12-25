"""Unit tests for Skill #12 temporal de-smear runner, health check, and Studio API routes."""

from __future__ import annotations

import copy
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
        self.assertEqual(h["default_system"], "lms_chrono")
        self.assertEqual(
            ids,
            [
                "lms_chrono",
                "chrono_lms_chrono_hq",
                "chrono_trigger",
                "hyro_v3_ultra",
                "derope_pika",
                "retime_pika_roundtrip",
                "retime_pika_flow",
                "retime_pika_raw",
            ],
        )
        self.assertTrue(h["systems"][0]["commercial_ok"])
        self.assertTrue(h["systems"][1]["commercial_ok"])
        self.assertTrue(h["systems"][2]["commercial_ok"])
        self.assertFalse(h["systems"][3]["commercial_ok"])
        self.assertTrue(h["systems"][4]["commercial_ok"])
        self.assertTrue(h["systems"][5]["commercial_ok"])

    def test_dry_run_with_zero_refs(self) -> None:
        if not DEMO_VIDEO.is_file():
            self.skipTest(f"Demo video missing: {DEMO_VIDEO}")
        out_dummy = Path(r"V:\Tela_Cache\tmp\test_desmear_dry_out.mp4")
        for sid in ("lms_chrono", "chrono_lms_chrono_hq", "chrono_trigger", "hyro_v3_ultra", "derope_pika", "retime_pika_roundtrip"):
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
            if sid == "lms_chrono":
                self.assertIn("h3_lms_restore.py", " ".join(rep["port_cmd"]))
                self.assertIn("--chrono-trigger", rep["port_cmd"])
                self.assertEqual(rep["post_lms"], "off")
            elif sid == "chrono_lms_chrono_hq":
                self.assertIn("chrono_port.py", " ".join(rep["port_cmd"]))
                self.assertTrue(rep.get("post_lms_cmd"))
                self.assertIn("--chrono-trigger", rep["post_lms_cmd"])
                self.assertTrue(rep["post_lms_chrono"])
        rep_lms = tdr.run_temporal_desmear(
            input_video=DEMO_VIDEO,
            output_video=out_dummy,
            system_id="chrono_trigger",
            refs=[],
            post_lms="ours_taomate_ref",
            dry_run=True,
        )
        self.assertEqual(rep_lms["post_lms"], "ours_taomate_ref")
        self.assertIn("--inject", rep_lms["port_cmd"])
        self.assertIn("--retime-boost", rep_lms["port_cmd"])

    def test_studio_api_endpoints_and_demo_guard(self) -> None:
        client = TestClient(studio_app.app)
        r_sys = client.get("/api/temporal-desmear/systems")
        self.assertEqual(r_sys.status_code, 200)
        data = r_sys.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["default_system"], "lms_chrono")
        self.assertEqual(data["kb_demo_url"], "/api/temporal-desmear/demos/Compare_Temporal_Desmear.html")

        r_demo = client.get("/api/temporal-desmear/demos/Compare_Temporal_Desmear.html")
        self.assertEqual(r_demo.status_code, 200)
        self.assertIn("Skill #12", r_demo.text)
        self.assertIn("Chrono Trigger v3", r_demo.text)

        r_bad = client.get("/api/temporal-desmear/demos/..%2F..%2Fsecret.txt")
        self.assertIn(r_bad.status_code, (400, 404))

    def test_flow_chrono_templates_compile(self) -> None:
        client = TestClient(studio_app.app)
        r_cat = client.get("/api/flow/nodes")
        self.assertEqual(r_cat.status_code, 200)
        node_ids = {n["type_id"] for n in r_cat.json().get("nodes", [])}
        self.assertIn("desmear.chrono_trigger", node_ids)
        self.assertIn("upscale.lms_restore", node_ids)

        r_tpl = client.get("/api/flow/templates")
        self.assertEqual(r_tpl.status_code, 200)
        tpls = {t["id"]: t for t in r_tpl.json().get("templates", [])}
        expected_modes = {
            "temporal_upscale_chrono_standard": "lms_chrono",
            "temporal_upscale_chrono_1x": "lms_chrono",
            "temporal_upscale_chrono_hq": "chrono_lms_chrono_hq",
        }
        for tid, exp_pm in expected_modes.items():
            self.assertIn(tid, tpls)
            graph = copy.deepcopy(tpls[tid]["graph"])
            graph["nodes"]["prompt"]["params"]["text"] = "fast action test"
            self.assertEqual(graph["nodes"]["draft"]["params"]["lms_enhance"], "off")
            self.assertEqual(graph["nodes"]["chrono"]["type"], "desmear.chrono_trigger")
            self.assertEqual(graph["nodes"]["chrono"]["params"]["pipeline_mode"], exp_pm)
            self.assertEqual(graph["nodes"]["chrono"]["params"]["post_lms"], "ours_taomate_ref")
            rp = client.post("/api/flow/plan", json={"graph": graph})
            self.assertEqual(rp.status_code, 200, rp.text)
            plan = rp.json()["plan"]
            self.assertTrue(plan["ok"], f"{tid} errors={plan.get('errors')}")


if __name__ == "__main__":
    unittest.main()
