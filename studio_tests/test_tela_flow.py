"""Comprehensive unit & integration tests for Tela Flow (isolated in temporary directories)."""

from __future__ import annotations

import gzip
import hashlib
import base64
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from tela_flow.api import create_flow_runtime
from tela_flow.compiler import compile_graph
from tela_flow.contracts import (
    GRAPH_SCHEMA,
    NodeSpec,
    PORT_DRAFT_BUNDLE,
    PORT_PROMPT,
    PORT_VIDEO,
    PackManifest,
    PortSpec,
    WidgetSpec,
)
from tela_flow.executor import FlowExecutor
from tela_flow.mp4 import (
    MAX_DECOMPRESSED_BYTES,
    TAG_PREFIX,
    build_mp4_payload,
    decode_mp4_tag,
    embed_workflow_metadata,
    encode_mp4_tag,
    extract_workflow_metadata,
)
from tela_flow.registry import FlowRegistry
from tela_flow.sessions import (
    create_session,
    discard_latent,
    finish_session,
    ingest_input_file,
    list_session_latents,
    list_sessions,
    set_latent_pinned,
)
from tela_flow.storage import FlowStore


ROOT = Path(__file__).resolve().parents[1]
BIN_DIR = ROOT / "bin"
PY312 = ROOT / "work" / "regenerate" / "python" / "python.exe"


def _make_sample_mp4(path: Path) -> None:
    ffmpeg = BIN_DIR / "ffmpeg.exe"
    if not ffmpeg.is_file():
        raise unittest.SkipTest("bin/ffmpeg.exe not available")
    subprocess.run(
        [
            str(ffmpeg),
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=#2255aa:s=128x128:d=0.5:r=24",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=32000:cl=stereo",
            "-t",
            "0.5",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(path),
        ],
        check=True,
    )


def _decoded_media_hashes(mp4_path: Path) -> tuple[str, str]:
    ffmpeg = BIN_DIR / "ffmpeg.exe"
    v_bytes = subprocess.check_output(
        [str(ffmpeg), "-nostdin", "-v", "error", "-i", str(mp4_path), "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
    )
    a_bytes = subprocess.check_output(
        [str(ffmpeg), "-nostdin", "-v", "error", "-i", str(mp4_path), "-vn", "-f", "s16le", "-acodec", "pcm_s16le", "pipe:1"]
    )
    return hashlib.sha256(v_bytes).hexdigest(), hashlib.sha256(a_bytes).hexdigest()


class TelaFlowCoreTests(unittest.TestCase):
    def test_imports_on_py310_and_py312(self):
        # Current interpreter (3.10)
        import tela_flow.contracts  # noqa: F401
        import tela_flow.mp4  # noqa: F401
        import tela_flow.sessions  # noqa: F401
        import tela_flow.provenance  # noqa: F401
        import tela_flow.registry  # noqa: F401
        import tela_flow.compiler  # noqa: F401

        if PY312.is_file():
            code = (
                f"import sys; sys.path.insert(0, {str(ROOT)!r}); "
                "from tela_flow.registry import FlowRegistry; "
                "r = FlowRegistry(); "
                "assert len(r.list_packs()) >= 7"
            )
            proc = subprocess.run([str(PY312), "-B", "-c", code], capture_output=True, text=True, check=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_dropin_pack_discovery_toggle_and_missing_node_safety(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache_dir = root / "cache"
            ext_dir = root / "ext_packs"
            pack_dir = ext_dir / "custom_fx"
            pack_dir.mkdir(parents=True)
            (pack_dir / "pack.py").write_text(
                "\n".join([
                    "from tela_flow.contracts import PackManifest, NodeSpec, PortSpec, WidgetSpec, PORT_VIDEO",
                    "PACK = PackManifest(",
                    "    pack_id='custom_fx', name='Custom FX', version='1.0.0', description='Test pack',",
                    "    nodes=(NodeSpec(type_id='fx.bloom', version=1, pack_id='custom_fx', title='Bloom FX',",
                    "        category='FX', inputs=(PortSpec('video', PORT_VIDEO, 'In', required=True),),",
                    "        outputs=(PortSpec('video', PORT_VIDEO, 'Out'),),",
                    "        widgets=(WidgetSpec('intensity', 'float', 'Strength', default=0.5),)),),",
                    ")",
                ]),
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"TELA_FLOW_CACHE_DIR": str(cache_dir), "TELA_FLOW_EXTERNAL_PACKS": str(ext_dir)}):
                reg = FlowRegistry()
                self.assertIn("custom_fx", [p["pack_id"] for p in reg.list_packs()])
                self.assertIn("fx.bloom", [n["type_id"] for n in reg.list_nodes()])

                # Disable pack -> hidden from active palette, but compile_graph still handles saved graph gracefully
                reg.set_pack_enabled("custom_fx", False)
                self.assertNotIn("fx.bloom", [n["type_id"] for n in reg.list_nodes()])
                spec_disabled = reg.get_node("fx.bloom")
                self.assertIsNotNone(spec_disabled)
                self.assertFalse(spec_disabled.available)

                g = {
                    "schema": GRAPH_SCHEMA,
                    "id": "g_disabled",
                    "revision": 1,
                    "nodes": {
                        "v": {"type": "input.load_video", "version": 1, "xy": [0, 0], "params": {"file": "a.mp4"}, "inputs": {}},
                        "b": {"type": "fx.bloom", "version": 1, "xy": [200, 0], "params": {"intensity": 0.9}, "inputs": {"video": "v.video"}},
                    },
                    "targets": ["b"],
                }
                plan = compile_graph(g, reg)
                self.assertFalse(plan["ok"])
                self.assertIn("b", plan["node_errors"])

                # Re-enable + reload restores node cleanly
                reg.set_pack_enabled("custom_fx", True)
                self.assertTrue(reg.get_node("fx.bloom").available)

    def test_compiler_cycles_port_types_and_cache_key_stability(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp) / "cache"
            with patch.dict(os.environ, {"TELA_FLOW_CACHE_DIR": str(cache_dir)}):
                reg = FlowRegistry()

                # Cycle detection
                cyclic = {
                    "schema": GRAPH_SCHEMA, "id": "cyc", "revision": 1,
                    "nodes": {
                        "a": {"type": "media.preview", "version": 1, "xy": [0, 0], "params": {}, "inputs": {"media": "b.media"}},
                        "b": {"type": "media.preview", "version": 1, "xy": [200, 0], "params": {}, "inputs": {"media": "a.media"}},
                    },
                    "targets": ["b"],
                }
                plan_cyc = compile_graph(cyclic, reg)
                self.assertFalse(plan_cyc["ok"])
                self.assertTrue(any("Cycle" in e for e in plan_cyc["errors"]))

                # Port type mismatch: PROMPT -> VIDEO
                mismatch = {
                    "schema": GRAPH_SCHEMA, "id": "badport", "revision": 1,
                    "nodes": {
                        "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "hello"}, "inputs": {}},
                        "e": {"type": "media.export", "version": 1, "xy": [200, 0], "params": {}, "inputs": {"video": "p.text"}},
                    },
                    "targets": ["e"],
                }
                plan_bad = compile_graph(mismatch, reg)
                self.assertFalse(plan_bad["ok"])
                self.assertTrue(any("Incompatible port type" in e for e in plan_bad["errors"]))

                # Cache key invariance to xy, sensitivity to seed
                g1 = {
                    "schema": GRAPH_SCHEMA, "id": "g1", "title": "First", "revision": 1,
                    "nodes": {
                        "p": {"type": "input.prompt", "version": 1, "xy": [10, 10], "params": {"text": "night road"}, "inputs": {}},
                        "d": {"type": "h3.draft", "version": 1, "xy": [300, 10], "params": {"seed": "24107", "frames": 120}, "inputs": {"prompt": "p.text"}},
                    },
                    "targets": ["d"],
                }
                g2 = json.loads(json.dumps(g1))
                g2["title"] = "Moved"
                g2["nodes"]["d"]["xy"] = [999, 555]
                p1 = compile_graph(g1, reg)
                p2 = compile_graph(g2, reg)
                self.assertEqual(p1["nodes"]["d"]["cache_key"], p2["nodes"]["d"]["cache_key"])

                g2["nodes"]["d"]["params"]["seed"] = "24108"
                p3 = compile_graph(g2, reg)
                self.assertNotEqual(p1["nodes"]["d"]["cache_key"], p3["nodes"]["d"]["cache_key"])

    def test_sessions_dated_numbering_hardlink_free_and_latent_discard(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sess_root = root / "Sessions"
            cache_dir = root / "FlowCache"
            with patch.dict(os.environ, {"TELA_FLOW_SESSIONS_DIR": str(sess_root), "TELA_FLOW_CACHE_DIR": str(cache_dir)}):
                s1_dir, s1 = create_session(title="First Run", slug="first", date_str="2026-12-14")
                s2_dir, s2 = create_session(title="Second Run", slug="second", date_str="2026-12-14")
                self.assertEqual(s1_dir.name, "001_first")
                self.assertEqual(s2_dir.name, "002_second")
                self.assertEqual(s1["seq"], 1)
                self.assertEqual(s2["seq"], 2)

                # Ingest input file cleanly without hardlinks/symlinks
                src_img = root / "ref.png"
                src_img.write_bytes(b"PNG_FAKE_BYTES")
                ing1 = ingest_input_file(s1_dir, src_img, role="ref")
                ing2 = ingest_input_file(s1_dir, src_img, role="ref")
                self.assertEqual(ing1["rel_path"], ing2["rel_path"])
                st = os.lstat(ing1["abs_path"])
                self.assertEqual(st.st_nlink, 1)
                self.assertEqual(getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT, 0)

                # Simulate 2 draft bundles in session: one pinned, one unpinned, plus final MP4
                for name in ("a_draft", "b_draft"):
                    bdir = s1_dir / "artifacts" / f"{name}.regenerate"
                    bdir.mkdir(parents=True)
                    (bdir / "draft.mp4").write_bytes(b"MP4_PREVIEW")
                    (bdir / "draft.safetensors").write_bytes(b"LATENT" * 100)
                    (bdir / "workflow.json").write_text('{"frames": 24}', encoding="utf-8")
                final_mp4 = s1_dir / "outputs" / "final_2k.mp4"
                final_mp4.write_bytes(b"FINAL_2K_MP4")

                latents = list_session_latents(s1_dir)
                self.assertEqual(len(latents), 2)
                pinned_id = next(x["artifact_id"] for x in latents if x["name"] == "a_draft.regenerate")
                unpinned_id = next(x["artifact_id"] for x in latents if x["name"] == "b_draft.regenerate")
                set_latent_pinned(s1_dir, pinned_id, True)

                res = finish_session(s1_dir, discard_unpinned_latents=True)
                self.assertEqual(res["discarded_ids"], [unpinned_id])
                self.assertTrue((s1_dir / "artifacts" / "a_draft.regenerate" / "draft.safetensors").is_file())
                self.assertFalse((s1_dir / "artifacts" / "b_draft.regenerate" / "draft.safetensors").exists())
                # Videos, manifests, inputs remain untouched
                self.assertTrue((s1_dir / "artifacts" / "b_draft.regenerate" / "draft.mp4").is_file())
                self.assertTrue(final_mp4.is_file())
                self.assertTrue((s1_dir / "workflow.json").is_file())

                days = list_sessions()
                self.assertEqual(days[0]["date"], "2026-12-14")
                self.assertEqual([x["seq"] for x in days[0]["sessions"]], [2, 1])

    def test_real_ffmpeg_mp4_metadata_lossless_roundtrip_and_tamper_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache_dir = root / "cache"
            with patch.dict(os.environ, {"TELA_FLOW_TEMP_DIR": str(root / "tmp"), "TELA_FLOW_CACHE_DIR": str(cache_dir)}):
                raw_mp4 = root / "sample.mp4"
                _make_sample_mp4(raw_mp4)
                v_before, a_before = _decoded_media_hashes(raw_mp4)

                graph = {
                    "schema": GRAPH_SCHEMA,
                    "id": "mp4_rt",
                    "title": "Roundtrip Тест Керхер",
                    "revision": 2,
                    "nodes": {
                        "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "Крупный план мех Kärcher ночью"}, "inputs": {}},
                        "d": {"type": "h3.draft", "version": 1, "xy": [320, 0], "params": {"seed": "9223372036854775000"}, "inputs": {"prompt": "p.text"}},
                    },
                    "targets": ["d"],
                }
                payload = build_mp4_payload(graph, output_node="d", models=["ref2va.safetensors"])
                stamped_mp4 = root / "stamped.mp4"
                embed_workflow_metadata(raw_mp4, payload, target_mp4=stamped_mp4, bin_dir=BIN_DIR)
                self.assertTrue(stamped_mp4.is_file())

                v_after, a_after = _decoded_media_hashes(stamped_mp4)
                self.assertEqual(v_before, v_after)
                self.assertEqual(a_before, a_after)

                extracted = extract_workflow_metadata(stamped_mp4, bin_dir=BIN_DIR)
                self.assertEqual(extracted, payload)
                self.assertEqual(extracted["graph"]["nodes"]["d"]["params"]["seed"], "9223372036854775000")

                # Corrupt SHA-256 detection
                tag = encode_mp4_tag(payload)
                parts = tag.split(".", 2)
                tampered = f"{TAG_PREFIX}{'0' * 64}.{parts[2]}"
                with self.assertRaises(ValueError):
                    decode_mp4_tag(tampered)

                # Oversized payload guard
                huge = build_mp4_payload({"schema": GRAPH_SCHEMA, "nodes": {"p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "x" * (MAX_DECOMPRESSED_BYTES + 100)}, "inputs": {}}}})
                with self.assertRaises(ValueError):
                    encode_mp4_tag(huge)

    def test_branch_execution_draft_reuse_and_force_rerun(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sess_root = root / "Sessions"
            cache_dir = root / "Cache"
            counts = {"draft": 0, "branch_a": 0, "branch_b": 0}

            ext_dir = root / "mock_pack_dir" / "mock_nodes"
            # Register test nodes in an isolated pack
            ext_dir.mkdir(parents=True)
            with patch.dict(os.environ, {"TELA_FLOW_SESSIONS_DIR": str(sess_root), "TELA_FLOW_CACHE_DIR": str(cache_dir), "TELA_FLOW_EMBED_MP4": "0"}):
                reg = FlowRegistry()
                store = FlowStore()

                def exec_draft(params, inputs, ctx):
                    counts["draft"] += 1
                    bdir = ctx.artifacts_dir / f"{ctx.node_id}_{counts['draft']}.regenerate"
                    bdir.mkdir(parents=True, exist_ok=True)
                    (bdir / "draft.mp4").write_bytes(b"FAKE_DRAFT_MP4")
                    lat_bytes = b"FAKE_LATENT_DATA"
                    (bdir / "draft.safetensors").write_bytes(lat_bytes)
                    lat_sha = hashlib.sha256(lat_bytes).hexdigest()
                    (bdir / "workflow.json").write_text('{"frames": 24}', encoding="utf-8")
                    return {"outputs": {"bundle": {"bundle_path": str(bdir), "draft_mp4": str(bdir / "draft.mp4"), "latent_sha256": lat_sha}}}

                def exec_branch(name):
                    def _fn(params, inputs, ctx):
                        counts[name] += 1
                        out = ctx.outputs_dir / f"{name}_{counts[name]}.mp4"
                        data = f"VID_{name}_{inputs['bundle']['latent_sha256']}".encode("utf-8")
                        out.write_bytes(data)
                        return {"outputs": {"video": {"path": str(out), "name": out.name, "sha256": hashlib.sha256(data).hexdigest()}}}
                    return _fn

                reg._nodes["mock.draft"] = NodeSpec(
                    type_id="mock.draft", version=1, pack_id="mock", title="Mock Draft", category="Test",
                    inputs=(PortSpec("prompt", PORT_PROMPT, "P", required=True),),
                    outputs=(PortSpec("bundle", PORT_DRAFT_BUNDLE, "B"),),
                    widgets=(WidgetSpec("seed", "seed", "Seed", default="24107"),),
                    resource="cpu",
                    execute=exec_draft,
                )
                reg._nodes["mock.branch"] = NodeSpec(
                    type_id="mock.branch", version=1, pack_id="mock", title="Mock Branch", category="Test",
                    inputs=(PortSpec("bundle", PORT_DRAFT_BUNDLE, "B", required=True),),
                    outputs=(PortSpec("video", PORT_VIDEO, "V"),),
                    widgets=(WidgetSpec("mode", "text", "Mode", default="ic"),),
                    resource="cpu", is_output=True,
                    compile=lambda p, ins, c: {"effective": {**p, "lat": (ins.get("bundle") or {}).get("latent_sha256", "")}},
                    execute=exec_branch("branch_a"),
                )
                reg._nodes["mock.branch_b"] = NodeSpec(
                    type_id="mock.branch_b", version=1, pack_id="mock", title="Mock Branch B", category="Test",
                    inputs=(PortSpec("bundle", PORT_DRAFT_BUNDLE, "B", required=True),),
                    outputs=(PortSpec("video", PORT_VIDEO, "V"),),
                    widgets=(WidgetSpec("mode", "text", "Mode", default="classic"),),
                    resource="cpu", is_output=True,
                    compile=lambda p, ins, c: {"effective": {**p, "lat": (ins.get("bundle") or {}).get("latent_sha256", "")}},
                    execute=exec_branch("branch_b"),
                )

                graph = {
                    "schema": GRAPH_SCHEMA, "id": "branch_test", "revision": 1,
                    "nodes": {
                        "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "test scene"}, "inputs": {}},
                        "d": {"type": "mock.draft", "version": 1, "xy": [200, 0], "params": {"seed": "24107"}, "inputs": {"prompt": "p.text"}},
                        "a": {"type": "mock.branch", "version": 1, "xy": [400, 0], "params": {"mode": "ic"}, "inputs": {"bundle": "d.bundle"}},
                        "b": {"type": "mock.branch_b", "version": 1, "xy": [400, 200], "params": {"mode": "classic"}, "inputs": {"bundle": "d.bundle"}},
                    },
                    "targets": ["a"],
                }
                sdir, sdoc = create_session(title="Branch Test", slug="branch")
                executor = FlowExecutor(registry=reg, store=store)

                r1 = executor.execute_graph(session_dir=sdir, session_id=sdoc["session_id"], graph=graph, targets=["a"])
                self.assertEqual(r1["status"], "completed")
                self.assertEqual(counts["draft"], 1)
                self.assertEqual(counts["branch_a"], 1)
                self.assertEqual(r1["nodes"]["b"]["status"], "skipped")

                # Run branch B -> upstream Prompt + Draft MUST be cached!
                r2 = executor.execute_graph(session_dir=sdir, session_id=sdoc["session_id"], graph=graph, targets=["b"])
                self.assertEqual(r2["status"], "completed")
                self.assertEqual(counts["draft"], 1)
                self.assertEqual(counts["branch_b"], 1)
                self.assertEqual(r2["nodes"]["d"]["status"], "cached")
                self.assertEqual(r2["nodes"]["d"]["reused_from"], r1["id"])

                # Force re-run from Draft targeting A -> invalidates A too!
                r3 = executor.execute_graph(session_dir=sdir, session_id=sdoc["session_id"], graph=graph, targets=["a"], force_nodes=["d"])
                self.assertEqual(counts["draft"], 2)
                self.assertEqual(counts["branch_a"], 2)
                self.assertEqual(r3["nodes"]["d"]["status"], "completed")

    def test_fastapi_flow_router_and_mp4_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sess_root = root / "Sessions"
            cache_dir = root / "Cache"
            raw_mp4 = root / "demo.mp4"
            _make_sample_mp4(raw_mp4)
            stamped = root / "demo_flow.mp4"
            g = {
                "schema": GRAPH_SCHEMA, "id": "api_demo", "title": "API Demo Graph", "revision": 1,
                "nodes": {"p": {"type": "input.prompt", "version": 1, "xy": [50, 50], "params": {"text": "test"}, "inputs": {}}},
                "targets": ["p"],
            }
            embed_workflow_metadata(raw_mp4, build_mp4_payload(g, output_node="p"), target_mp4=stamped, bin_dir=BIN_DIR)

            with patch.dict(os.environ, {"TELA_FLOW_SESSIONS_DIR": str(sess_root), "TELA_FLOW_CACHE_DIR": str(cache_dir), "TELA_FLOW_TEMP_DIR": str(root / "tmp")}):
                api_app = FastAPI()
                router, _ = create_flow_runtime(None)
                api_app.include_router(router, prefix="/api/flow")
                client = TestClient(api_app)

                self.assertGreaterEqual(len(client.get("/api/flow/nodes").json()["nodes"]), 14)
                self.assertGreaterEqual(len(client.get("/api/flow/templates").json()["templates"]), 4)
                self.assertGreaterEqual(len(client.get("/api/flow/packs").json()["packs"]), 7)

                # Packs toggle / reload
                self.assertEqual(client.post("/api/flow/packs/media_tools/toggle", json={"enabled": False}).status_code, 200)
                self.assertEqual(client.post("/api/flow/packs/media_tools/toggle", json={"enabled": True}).status_code, 200)
                self.assertEqual(client.post("/api/flow/packs/reload").status_code, 200)

                # Create session -> save workflow -> upload file -> plan -> run CPU-only prompt graph -> SSE events
                s_res = client.post("/api/flow/sessions", json={"template_id": "open_h3_ic_hf8"}).json()["session"]
                day, folder = s_res["session_id"].split("/")
                self.assertEqual(client.put(f"/api/flow/sessions/{day}/{folder}/workflow", json={"graph": g}).status_code, 200)
                up = client.post(f"/api/flow/sessions/{day}/{folder}/upload", files={"file": ("ref.png", b"IMG", "image/png")})
                self.assertEqual(up.status_code, 200)

                plan_res = client.post("/api/flow/plan", json={"session_id": s_res["session_id"], "graph": g})
                self.assertTrue(plan_res.json()["plan"]["ok"])

                run_res = client.post("/api/flow/run", json={"session_id": s_res["session_id"], "graph": g})
                self.assertEqual(run_res.status_code, 200)
                run_id = run_res.json()["run_id"]

                # Stream SSE until done
                sse = client.get(f"/api/flow/runs/{run_id}/events")
                self.assertEqual(sse.status_code, 200)
                self.assertIn("event: done", sse.text)
                self.assertEqual(client.get(f"/api/flow/runs/{run_id}").json()["run"]["status"], "completed")

                # Latents pin / discard / finish endpoints
                bdir = sess_root / day / folder / "artifacts" / "d_test.regenerate"
                bdir.mkdir(parents=True)
                (bdir / "draft.mp4").write_bytes(b"MP4")
                (bdir / "draft.safetensors").write_bytes(b"LATENT")
                (bdir / "workflow.json").write_text("{}", encoding="utf-8")
                lats = client.get(f"/api/flow/sessions/{day}/{folder}/latents").json()["latents"]
                self.assertEqual(len(lats), 1)
                aid = lats[0]["artifact_id"]
                self.assertEqual(client.post(f"/api/flow/sessions/{day}/{folder}/latents/{aid}/pin", json={"pinned": False}).status_code, 200)
                self.assertEqual(client.post(f"/api/flow/sessions/{day}/{folder}/latents/{aid}/discard").status_code, 200)
                self.assertFalse((bdir / "draft.safetensors").exists())
                self.assertEqual(client.post(f"/api/flow/sessions/{day}/{folder}/finish", json={"discard_unpinned_latents": True}).status_code, 200)

                # Import MP4 via multipart upload + import JSON + rebuild index
                with stamped.open("rb") as f:
                    imp = client.post("/api/flow/import-mp4", files={"file": ("demo_flow.mp4", f, "video/mp4")})
                self.assertEqual(imp.status_code, 200)
                self.assertEqual(imp.json()["session"]["workflow"]["title"], "API Demo Graph")
                self.assertTrue((sess_root / imp.json()["session"]["session_id"] / "outputs" / "demo_flow.mp4").is_file())
                self.assertEqual(client.post("/api/flow/import-graph", json={"graph": g, "title": "JSON Import"}).status_code, 200)
                self.assertTrue(client.post("/api/flow/index/rebuild").json()["ok"])

    def test_security_determinism_topology_and_queue_regressions(self):
        from studio.task_queue import BatchQueueController, TaskHistoryStore
        from tela_flow.compiler import _verify_cached_outputs
        from tela_flow.pack_helpers import resolve_media_items, resolve_v_models_root

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sess_root = root / "Sessions"
            cache_dir = root / "Cache"
            out_dir = root / "Outputs"
            sess_root.mkdir(parents=True)
            cache_dir.mkdir(parents=True)
            out_dir.mkdir(parents=True)

            # 1. Model root fallback ignores empty env var (never '.')
            with patch.dict(os.environ, {"TELA_MODELS": "", "TELA_FLOW_SESSIONS_DIR": str(sess_root), "TELA_FLOW_CACHE_DIR": str(cache_dir), "TELA_OUTPUT_DIR": str(out_dir)}):
                self.assertNotEqual(resolve_v_models_root(), Path("."))
                self.assertNotEqual(str(resolve_v_models_root()), ".")

                # 2. Missing references error cleanly & live sha256 always wins over supplied fake hash
                img_real = sess_root / "ref1.png"
                img_real.write_bytes(b"REAL_IMG_BYTES")
                resolved, ref_errs = resolve_media_items(
                    [{"abs_path": str(img_real), "sha256": "0" * 64}, str(sess_root / "missing.png")],
                    restrict_roots=True,
                )
                self.assertEqual(len(resolved), 1)
                self.assertEqual(resolved[0]["sha256"], hashlib.sha256(b"REAL_IMG_BYTES").hexdigest())
                self.assertEqual(len(ref_errs), 1)

                # 3. Duplicate upstream edges (tail_first & tail_last -> same input.image) keep draft before classic
                reg = FlowRegistry()
                img_in_sess = sess_root / "tail.png"
                img_in_sess.write_bytes(b"PNG_TAIL")
                dup_graph = {
                    "schema": GRAPH_SCHEMA, "id": "dup_tail", "revision": 1,
                    "nodes": {
                        "t": {"type": "input.image", "version": 1, "xy": [0, 0], "params": {"file": str(img_in_sess)}, "inputs": {}},
                        "p": {"type": "input.prompt", "version": 1, "xy": [0, 100], "params": {"text": "test scene"}, "inputs": {}},
                        "d": {"type": "h3.draft", "version": 1, "xy": [200, 0], "params": {"seed": "24107"}, "inputs": {"prompt": "p.text"}},
                        "c": {"type": "h3.regenerate_classic", "version": 1, "xy": [450, 0], "params": {}, "inputs": {"bundle": "d.bundle", "tail_first": "t.image", "tail_last": "t.image"}},
                    },
                    "targets": ["c"],
                }
                plan_dup = compile_graph(dup_graph, reg, runtime_ctx={"restrict_media_roots": True})
                self.assertTrue(plan_dup["ok"], plan_dup["errors"])
                self.assertLess(plan_dup["order"].index("d"), plan_dup["order"].index("c"))

            # 4. Worker fingerprints distinguish IC up3 vs up3_full and tiled classic -> h3.dll
            p_up3 = compile_graph({
                "schema": GRAPH_SCHEMA, "id": "u3", "revision": 1,
                "nodes": {
                    "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "x"}, "inputs": {}},
                    "d": {"type": "h3.draft", "version": 1, "xy": [100, 0], "params": {"seed": "1"}, "inputs": {"prompt": "p.text"}},
                    "r": {"type": "h3.regenerate_ic", "version": 1, "xy": [200, 0], "params": {"sampler": "up3"}, "inputs": {"bundle": "d.bundle"}},
                },
                "targets": ["r"],
            }, reg)
            p_full = compile_graph({
                "schema": GRAPH_SCHEMA, "id": "u3f", "revision": 1,
                "nodes": {
                    "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "x"}, "inputs": {}},
                    "d": {"type": "h3.draft", "version": 1, "xy": [100, 0], "params": {"seed": "1"}, "inputs": {"prompt": "p.text"}},
                    "r": {"type": "h3.regenerate_ic", "version": 1, "xy": [200, 0], "params": {"sampler": "up3_full"}, "inputs": {"bundle": "d.bundle"}},
                },
                "targets": ["r"],
            }, reg)
            self.assertNotEqual(p_up3["nodes"]["r"]["compiled"]["worker_fingerprint"], p_full["nodes"]["r"]["compiled"]["worker_fingerprint"])
            p_tiles = compile_graph({
                "schema": GRAPH_SCHEMA, "id": "tiles", "revision": 1,
                "nodes": {
                    "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "x"}, "inputs": {}},
                    "d": {"type": "h3.draft", "version": 1, "xy": [100, 0], "params": {"seed": "1"}, "inputs": {"prompt": "p.text"}},
                    "c": {"type": "h3.regenerate_classic", "version": 1, "xy": [200, 0], "params": {"spatial_tiles": True}, "inputs": {"bundle": "d.bundle"}},
                },
                "targets": ["c"],
            }, reg)
            self.assertTrue(p_tiles["nodes"]["c"]["compiled"]["worker_fingerprint"].startswith("h3.dll:"))

            # 5. Cache output verification rejects URL-only objects without filesystem path
            ok_url_only, _ = _verify_cached_outputs("h3.regenerate_ic", {"video": {"url": "/sessions/fake.mp4", "name": "fake.mp4"}}, spec=reg.get_node("h3.regenerate_ic"))
            self.assertFalse(ok_url_only)

            # 6. Bounded MP4 tag decompression + invalid JSON error instead of uncaught zlib/BadGzipFile
            raw_bomb = b'{"format":"tela_flow_mp4_v1","graph":{"schema":"tela.flow.graph/v1","nodes":{}}}'
            bad_tag = f"{TAG_PREFIX}{hashlib.sha256(raw_bomb).hexdigest()}.{base64.urlsafe_b64encode(b'not_gzip').decode('ascii').rstrip('=')}"
            with self.assertRaises(ValueError):
                decode_mp4_tag(bad_tag)
            bomb_bytes = b"{" + (b" " * (MAX_DECOMPRESSED_BYTES + 2048)) + b"}"
            bomb_gz = gzip.compress(bomb_bytes)
            bomb_tag = f"{TAG_PREFIX}{hashlib.sha256(bomb_bytes).hexdigest()}.{base64.urlsafe_b64encode(bomb_gz).decode('ascii').rstrip('=')}"
            with self.assertRaises(ValueError):
                decode_mp4_tag(bomb_tag)

            # 7. tela.video preserves lora_strength=0.0 and omits auto model flags
            plan_nat = compile_graph({
                "schema": GRAPH_SCHEMA, "id": "nat", "revision": 1,
                "nodes": {
                    "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "scene"}, "inputs": {}},
                    "t": {"type": "tela.video", "version": 1, "xy": [200, 0], "params": {"lora_strength": 0.0, "seed": "-1"}, "inputs": {"prompt": "p.text"}},
                },
                "targets": ["t"],
            }, reg)
            self.assertTrue(plan_nat["ok"])
            self.assertEqual(plan_nat["nodes"]["t"]["effective"]["lora_strength"], 0.0)
            self.assertFalse(plan_nat["nodes"]["t"]["compiled"]["cacheable"])

            # 8. FastAPI security routes (traversal import-mp4, upload role, bad video, bad graph)
            with patch.dict(os.environ, {"TELA_FLOW_SESSIONS_DIR": str(sess_root), "TELA_FLOW_CACHE_DIR": str(cache_dir), "TELA_FLOW_TEMP_DIR": str(root / "tmp"), "TELA_OUTPUT_DIR": str(out_dir)}):
                api_app = FastAPI()
                router, refs = create_flow_runtime(None)
                api_app.include_router(router, prefix="/api/flow")
                client = TestClient(api_app)

                s_res = client.post("/api/flow/sessions", json={"title": "SecTest"}).json()["session"]
                day, folder = s_res["session_id"].split("/")
                # Upload role traversal / bad extension rejected
                self.assertEqual(client.post(f"/api/flow/sessions/{day}/{folder}/upload?role=../../bad", files={"file": ("a.png", b"IMG", "image/png")}).status_code, 400)
                self.assertEqual(client.post(f"/api/flow/sessions/{day}/{folder}/upload?role=ref", files={"file": ("evil.exe", b"MZ", "application/octet-stream")}).status_code, 400)

                # Invalid graph structure returns 400 (not 500)
                self.assertFalse(client.post("/api/flow/plan", json={"graph": {"schema": GRAPH_SCHEMA, "nodes": {"x": {"type": "h3.draft", "version": "bad", "xy": [0, 0], "params": {}, "inputs": {}}}}}).json()["plan"]["ok"])
                # Arbitrary non-video file rejected by input.load_video
                non_vid = sess_root / day / folder / "inputs" / "note.mp4"
                non_vid.parent.mkdir(parents=True, exist_ok=True)
                non_vid.write_bytes(b"NOT_A_REAL_VIDEO_FILE")
                bad_v_plan = client.post("/api/flow/plan", json={
                    "session_id": s_res["session_id"],
                    "graph": {"schema": GRAPH_SCHEMA, "nodes": {"v": {"type": "input.load_video", "version": 1, "xy": [0, 0], "params": {"file": str(non_vid)}, "inputs": {}}}, "targets": ["v"]},
                }).json()["plan"]
                self.assertFalse(bad_v_plan["ok"])

                # Immutable source video check + MP4 traversal import + SQLite isolation
                raw_mp4 = root / "src_ok.mp4"
                _make_sample_mp4(raw_mp4)
                src_mp4 = sess_root / day / folder / "inputs" / "source_clip.mp4"
                src_mp4.write_bytes(raw_mp4.read_bytes())
                src_hash_before = hashlib.sha256(src_mp4.read_bytes()).hexdigest()
                load_vid_res = refs["executor"].execute_graph(
                    session_dir=sess_root / day / folder,
                    session_id=s_res["session_id"],
                    graph={"schema": GRAPH_SCHEMA, "nodes": {"v": {"type": "input.load_video", "version": 1, "xy": [0, 0], "params": {"file": str(src_mp4)}, "inputs": {}}}, "targets": ["v"]},
                    restrict_media_roots=True,
                )
                self.assertEqual(load_vid_res["status"], "completed")
                self.assertEqual(hashlib.sha256(src_mp4.read_bytes()).hexdigest(), src_hash_before)

                # Traversal run.id inside MP4 metadata gets neutralized with fresh local ID and marked imported_snapshot
                trav_mp4 = root / "trav.mp4"
                trav_payload = build_mp4_payload(
                    {"schema": GRAPH_SCHEMA, "id": "trav", "title": "Traversal Test", "revision": 1, "nodes": {"p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "ok"}, "inputs": {}}}, "targets": ["p"]},
                    run={"id": "..\\..\\..\\evil_run", "status": "completed", "nodes": {"p": {"status": "completed", "cache_key": "fake_key", "outputs": {"text": {"text": "ok"}}}}},
                    output_node="p",
                )
                embed_workflow_metadata(raw_mp4, trav_payload, target_mp4=trav_mp4, bin_dir=BIN_DIR)
                with trav_mp4.open("rb") as f:
                    imp = client.post("/api/flow/import-mp4", files={"file": ("trav.mp4", f, "video/mp4")})
                self.assertEqual(imp.status_code, 200)
                imp_sess = imp.json()["session"]
                imp_run = imp_sess["runs"][0]
                self.assertTrue(imp_run["id"].startswith("imp_"))
                self.assertEqual(imp_run["imported_original_run_id"], "..\\..\\..\\evil_run")
                self.assertTrue(imp_run["imported_snapshot"])
                # Rebuilding index must NOT populate executable cache_entries from imported snapshot
                self.assertEqual(client.post("/api/flow/index/rebuild").json()["cache_entries"], 1)  # Only load_vid_res node, not fake_key
                self.assertIsNone(refs["store"].get_cache_entry("fake_key"))

            # 9. BatchQueueController survives history_store.prepend OSError without wedging _idle_event
            hist = TaskHistoryStore(root / "hist.json")
            q = BatchQueueController(hist, run_render_item=lambda it: {"status": "done"})
            with patch.object(hist, "prepend", side_effect=PermissionError("disk blocked")):
                q.enqueue_render("flow", "Test Resilient", target_fn=lambda: None)
                deadline = time.monotonic() + 3.0
                while time.monotonic() < deadline and not q._idle_event.is_set():
                    time.sleep(0.02)
                self.assertTrue(q._idle_event.is_set())
                self.assertFalse(q.is_render_busy())

    def test_ux_overhaul_formats_catalog_crop_controlnet_and_plan_features(self):
        import struct
        import zlib
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from tela_flow.api import create_flow_runtime
        from tela_flow.catalog import resolve_catalog_model, scan_catalog
        from tela_flow.contracts import GRAPH_SCHEMA
        from tela_flow.executor import _resolve_random_seeds_in_graph
        from tela_flow.formats import resolve_draft_sizes, resolve_native_size, resolve_regenerate_target
        from tela_flow.pack_helpers import probe_image_dimensions, read_bundle_info
        from tela_flow.registry import FlowRegistry

        def make_png_bytes(w: int, h: int) -> bytes:
            def chunk(tag: bytes, data: bytes) -> bytes:
                return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

            row = b"\x00" + (b"\x40\x80\xc0" * w)
            raw = zlib.compress(row * h, level=1)
            return (
                b"\x89PNG\r\n\x1a\n"
                + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", raw)
                + chunk(b"IEND", b"")
            )

        # 1. Formats: legacy #10, presets, 32px grid alignment, target < draft check
        self.assertEqual(resolve_draft_sizes({"aspect": "21:9"}, {"aspect": "21:9"}), ("1344x576", "2688x1152", []))
        self.assertEqual(resolve_draft_sizes({"aspect": "16:9"}, {"aspect": "16:9"}), ("1344x768", "2560x1440", []))
        preset_ds, _, preset_errs = resolve_draft_sizes({"size_mode": "preset", "aspect": "9:16", "mp": "0.98"})
        self.assertEqual(preset_errs, [])
        self.assertEqual(preset_ds, "736x1312")
        _, _, bad_errs = resolve_draft_sizes({"size_mode": "custom", "custom_size": "1000x500"})
        self.assertTrue(bad_errs and "32" in bad_errs[0])
        _, small_errs, _ = resolve_regenerate_target(
            {"size_mode": "custom", "custom_size": "960x544"},
            bundle={"draft_size": "1344x576", "aspect": "21:9"},
        )
        self.assertTrue(small_errs and "меньше черновика" in small_errs[0])

        # 2. Catalog scanning & containment + X2 INT8 incompatibility
        cat = scan_catalog(force_refresh=True)
        models = cat["models"]
        self.assertGreater(len(models), 0)
        kinds = {m["kind"] for m in models}
        self.assertIn("checkpoint", kinds)
        self.assertIn("lora", kinds)
        self.assertIn("vae", kinds)
        for m in models[:10]:
            for k in ("id", "name", "label", "compatible", "precision"):
                self.assertIn(k, m)
        self.assertEqual(resolve_catalog_model("auto", "checkpoint"), (None, None, ""))
        _, none_meta, none_err = resolve_catalog_model("none", "lora")
        self.assertEqual(none_err, "")
        self.assertEqual(none_meta["id"], "none")
        _, _, esc_err = resolve_catalog_model(r"C:\Windows\System32\drivers\etc\hosts", "checkpoint")
        self.assertTrue(esc_err)
        x2_int8 = [m for m in models if "x2-detail" in m["abs_path"].lower() and m.get("precision") == "int8"]
        if x2_int8:
            self.assertFalse(x2_int8[0]["compatible"])
            _, _, x2_err = resolve_catalog_model(x2_int8[0]["id"], "x2_vae", allow_auto=False, allow_none=False)
            self.assertIn("INT8", x2_err)

        reg = FlowRegistry()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sess_root = root / "Sessions"
            cache_dir = root / "Cache"
            out_dir = root / "Outputs"
            sess_root.mkdir(parents=True)
            cache_dir.mkdir(parents=True)
            out_dir.mkdir(parents=True)

            # Create minimal dummy checkpoints/loras to test INT4+:fold & ControlNet+INT4
            fake_models = root / "FakeModels"
            (fake_models / "diffusion_models").mkdir(parents=True)
            (fake_models / "loras").mkdir(parents=True)
            (fake_models / "vae").mkdir(parents=True)
            (fake_models / "model_patches").mkdir(parents=True)
            int4_ckpt = fake_models / "diffusion_models" / "minimax_h3_int4_test.safetensors"
            int4_ckpt.write_bytes(b"{}")
            cnet_file = fake_models / "model_patches" / "minimax_h3_fun_controlnet_union_2.0_pruned_int8_convrot.safetensors"
            cnet_file.write_bytes(b"CNET")

            with patch.dict(os.environ, {
                "TELA_FLOW_SESSIONS_DIR": str(sess_root),
                "TELA_FLOW_CACHE_DIR": str(cache_dir),
                "TELA_FLOW_TEMP_DIR": str(root / "tmp"),
                "TELA_OUTPUT_DIR": str(out_dir),
            }):
                api_app = FastAPI()
                router, refs = create_flow_runtime(None)
                api_app.include_router(router, prefix="/api/flow")
                client = TestClient(api_app)

                # 3. API catalog/templates + Upload dims + /crop + /media + traversal block + image.crop exec
                self.assertEqual(client.get("/api/flow/catalog").status_code, 200)
                self.assertEqual(client.post("/api/flow/catalog/refresh").status_code, 200)
                tpls = client.get("/api/flow/templates").json()["templates"]
                self.assertGreaterEqual(len(tpls), 10)
                for t in tpls:
                    self.assertIn("category", t)
                    self.assertIn("purpose", t)
                    self.assertIn("systems", t)
                    self.assertIn("ready", t)

                sess = client.post("/api/flow/sessions", json={"template_id": "open_h3_ic_hf8"}).json()["session"]
                day, folder = sess["session_id"].split("/")
                png_320 = make_png_bytes(320, 240)
                up_res = client.post(
                    f"/api/flow/sessions/{day}/{folder}/upload?role=ref",
                    files={"file": ("hero.png", png_320, "image/png")},
                )
                self.assertEqual(up_res.status_code, 200)
                up_file = up_res.json()["file"]
                self.assertEqual((up_file.get("width"), up_file.get("height")), (320, 240))
                self.assertEqual(client.get(f"/api/flow/sessions/{day}/{folder}/inputs/{up_file['id']}/media").status_code, 200)

                orig_bytes = Path(up_file["abs_path"]).read_bytes()
                crop_res = client.post(
                    f"/api/flow/sessions/{day}/{folder}/crop",
                    json={"source_input_id": up_file["id"], "x": 16, "y": 16, "width": 200, "height": 150, "snap": 32, "role": "ref"},
                )
                self.assertEqual(crop_res.status_code, 200, crop_res.text)
                cfile = crop_res.json()["file"]
                self.assertEqual((cfile["width"], cfile["height"]), (192, 128))
                self.assertEqual(cfile["origin_input_id"], up_file["id"])
                self.assertEqual(Path(up_file["abs_path"]).read_bytes(), orig_bytes)
                self.assertEqual(probe_image_dimensions(Path(cfile["abs_path"])), (192, 128))

                # Traversal blocked on /crop
                bad_crop = client.post(
                    f"/api/flow/sessions/{day}/{folder}/crop",
                    json={"source_rel_path": "../workflow.json", "x": 0, "y": 0, "width": 64, "height": 64},
                )
                self.assertIn(bad_crop.status_code, (400, 403, 404))

                # Execute image.crop node
                crop_run = refs["executor"].execute_graph(
                    session_dir=sess_root / day / folder,
                    session_id=sess["session_id"],
                    graph={
                        "schema": GRAPH_SCHEMA,
                        "id": "crop_exec",
                        "revision": 1,
                        "nodes": {
                            "img": {"type": "input.image", "version": 1, "xy": [0, 0], "params": {"file": up_file["abs_path"]}, "inputs": {}},
                            "crp": {"type": "image.crop", "version": 1, "xy": [200, 0], "params": {"x": 0, "y": 0, "width": 160, "height": 128, "snap_32": True}, "inputs": {"image": "img.image"}},
                        },
                        "targets": ["crp"],
                    },
                    restrict_media_roots=True,
                )
                self.assertEqual(crop_run["status"], "completed")
                out_img = crop_run["nodes"]["crp"]["outputs"]["image"]
                self.assertEqual((out_img["width"], out_img["height"]), (160, 128))
                self.assertTrue(Path(out_img["path"]).is_file())

                # 4. h3.draft #10 CLI invariants + zero values + validation + features + scope="all" plan
                plan_all = client.post("/api/flow/plan", json={
                    "session_id": sess["session_id"],
                    "scope": "all",
                    "fast_preview": True,
                    "graph": {
                        "schema": GRAPH_SCHEMA,
                        "id": "draft_feat",
                        "revision": 1,
                        "nodes": {
                            "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "test scene"}, "inputs": {}},
                            "d": {"type": "h3.draft", "version": 1, "xy": [200, 0], "params": {"profile": "turbo_8step_dynamic_cfg", "aspect": "21:9", "lora_strength": 0.0, "window_overlap": 0}, "inputs": {"prompt": "p.text"}},
                            "orphan": {"type": "input.videos", "version": 1, "xy": [0, 200], "params": {"files": []}, "inputs": {}},
                        },
                        "targets": ["d"],
                    },
                })
                self.assertEqual(plan_all.status_code, 200)
                pl_data = plan_all.json()["plan"]
                self.assertTrue(pl_data["ok"], pl_data["errors"])
                self.assertIn("orphan", pl_data["nodes"])
                d_eff = pl_data["nodes"]["d"]["effective"]
                self.assertTrue(d_eff["legacy_size_cli"])
                self.assertEqual(d_eff["draft_size"], "1344x576")
                self.assertEqual(d_eff["lora_strength"], 0.0)
                self.assertEqual(d_eff["window_overlap"], 0)
                self.assertIsNone(d_eff["draft_vae_encode"])
                feats_d = {f["id"]: f for f in pl_data["nodes"]["d"]["features"]}
                self.assertEqual(feats_d["vae_enc"]["state"], "off")
                self.assertEqual(feats_d["spark"]["state"], "off")

                bad_steps = compile_graph({
                    "schema": GRAPH_SCHEMA, "id": "bstep", "revision": 1,
                    "nodes": {
                        "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "scene"}, "inputs": {}},
                        "d": {"type": "h3.draft", "version": 1, "xy": [200, 0], "params": {"profile": "turbo_v4", "steps": 10}, "inputs": {"prompt": "p.text"}},
                    },
                    "targets": ["d"],
                }, reg)
                self.assertFalse(bad_steps["ok"])

                # 5. tela.video seed=0 normalization vs h3.draft seed=0 preservation + ControlNet / INT4+:fold guards
                seeds_g = _resolve_random_seeds_in_graph({
                    "nodes": {
                        "d": {"type": "h3.draft", "params": {"seed": "0"}},
                        "t": {"type": "tela.video", "params": {"seed": "0"}},
                    }
                })
                self.assertEqual(seeds_g["nodes"]["d"]["params"]["seed"], "0")
                self.assertGreaterEqual(int(seeds_g["nodes"]["t"]["params"]["seed"]), 1)

                # Plan with :max ref, prompt_only, video, audio, seed=0
                sample_mp4 = sess_root / day / folder / "inputs" / "clip.mp4"
                _make_sample_mp4(sample_mp4)
                wav_path = sess_root / day / folder / "inputs" / "voice.wav"
                wav_path.write_bytes(
                    b"RIFF" + struct.pack("<I", 36 + 3200) + b"WAVEfmt "
                    + struct.pack("<IHHIIHH", 16, 1, 1, 16000, 32000, 2, 16) + b"data" + struct.pack("<I", 3200) + (b"\x00" * 3200)
                )
                multi_plan = compile_graph({
                    "schema": GRAPH_SCHEMA, "id": "multi", "revision": 1,
                    "nodes": {
                        "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "<Picture 1> <Video 1> <Audio 1>"}, "inputs": {}},
                        "ri": {"type": "input.references", "version": 1, "xy": [0, 100], "params": {"files": [{**up_file, "prompt_only": True}]}, "inputs": {}},
                        "rv": {"type": "input.videos", "version": 1, "xy": [0, 200], "params": {"files": [str(sample_mp4)]}, "inputs": {}},
                        "ra": {"type": "input.audio", "version": 1, "xy": [0, 300], "params": {"file": str(wav_path)}, "inputs": {}},
                        "tv": {"type": "tela.video", "version": 1, "xy": [300, 100], "params": {"seed": "0", "ref_image_size": "comfy_max"}, "inputs": {"prompt": "p.text", "references": "ri.images", "videos": "rv.videos", "audio": "ra.audio"}},
                    },
                    "targets": ["tv"],
                }, reg, session_dir=sess_root / day / folder, runtime_ctx={"restrict_media_roots": True})
                self.assertTrue(multi_plan["ok"], multi_plan["errors"])
                tv_node = multi_plan["nodes"]["tv"]
                self.assertFalse(tv_node["compiled"]["cacheable"])
                self.assertTrue(tv_node["effective"]["ref_specs"][0]["spec"].endswith(":max:prompt"))

                # ControlNet + INT4 checkpoint / INT4 + :fold hard conflicts
                with patch.dict(os.environ, {"TELA_MODELS": str(fake_models), "TELA_EXTRA_MODELS": "", "COMFYUI_MODELS": ""}):
                    scan_catalog(force_refresh=True)
                    try:
                        bad_fold = compile_graph({
                            "schema": GRAPH_SCHEMA, "id": "fold", "revision": 1,
                            "nodes": {
                                "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "x"}, "inputs": {}},
                                "tv": {"type": "tela.video", "version": 1, "xy": [200, 0], "params": {"checkpoint": str(int4_ckpt), "lora_mode": "fold"}, "inputs": {"prompt": "p.text"}},
                            },
                            "targets": ["tv"],
                        }, reg)
                        self.assertFalse(bad_fold["ok"])

                        bad_cnet = compile_graph({
                            "schema": GRAPH_SCHEMA, "id": "cnet_int4", "revision": 1,
                            "nodes": {
                                "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "x"}, "inputs": {}},
                                "im": {"type": "input.image", "version": 1, "xy": [0, 100], "params": {"file": up_file["abs_path"]}, "inputs": {}},
                                "cn": {"type": "controlnet.union", "version": 1, "xy": [150, 100], "params": {"model": str(cnet_file), "strength": 0.8, "start": 0.0, "end": 0.75}, "inputs": {"media": "im.image"}},
                                "tv": {"type": "tela.video", "version": 1, "xy": [350, 50], "params": {"checkpoint": str(int4_ckpt)}, "inputs": {"prompt": "p.text", "control": "cn.control"}},
                            },
                            "targets": ["tv"],
                        }, reg)
                        self.assertFalse(bad_cnet["ok"])
                        self.assertTrue(any("ControlNet" in e for e in bad_cnet["errors"]))
                    finally:
                        pass
                scan_catalog(force_refresh=True)

                # 6. read_bundle_info detects missing references cleanly
                bdir = sess_root / day / folder / "artifacts" / "missing_ref_check.regenerate"
                (bdir / "inputs").mkdir(parents=True)
                (bdir / "draft.mp4").write_bytes(b"MP4")
                (bdir / "draft.safetensors").write_bytes(b"LAT")
                (bdir / "inputs" / "prompt.txt").write_text("hi\n", encoding="utf-8")
                (bdir / "workflow.json").write_text(json.dumps({"references": [{"file": "gone.png", "sha256": "0" * 64}]}), encoding="utf-8")
                binfo = read_bundle_info(bdir)
                self.assertEqual(binfo["missing_refs"], ["gone.png"])


    def test_audit_security_integrity_compatibility_and_provenance_regressions(self):
        """Regression suite for Astra 6.3 audit findings #1-#21."""
        if str(ROOT / "tools") not in sys.path:
            sys.path.insert(0, str(ROOT / "tools"))
        import h3_regenerate_workflow as wf
        from tela_flow.catalog import resolve_catalog_model, scan_catalog
        from tela_flow.contracts import GRAPH_SCHEMA, validate_graph_structure
        from tela_flow.formats import align32, resolve_regenerate_target
        from tela_flow.pack_helpers import read_bundle_info, sha256_file, unique_target_path
        from tela_flow.provenance import RunRecorder

        # 1. Node ID traversal & unique_target_path traversal guards (#1)
        bad_graph = {
            "schema": GRAPH_SCHEMA,
            "id": "bad",
            "revision": 1,
            "nodes": {"../evil": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "hi"}, "inputs": {}}},
            "targets": ["../evil"],
        }
        self.assertTrue(validate_graph_structure(bad_graph))
        bad_rev = {
            "schema": GRAPH_SCHEMA,
            "id": "badrev",
            "revision": -5,
            "nodes": {"p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "hi"}, "inputs": {}}},
            "targets": ["p"],
        }
        self.assertTrue(validate_graph_structure(bad_rev))
        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            with self.assertRaises(ValueError):
                unique_target_path(troot / "out", "../escape", ".mp4")
            with self.assertRaises(ValueError):
                unique_target_path(troot / "out", r"C:\evil\out", ".mp4")

            # 2. align32 half-up & pending target < draft blocked at compile time (#14)
            self.assertEqual(align32(720), 736)
            _, fmt_errs, _ = resolve_regenerate_target(
                {"size_mode": "custom", "custom_size": "960x544"},
                bundle={"pending": True, "draft_size": "1344x576"},
            )
            self.assertTrue(any("не может быть меньше" in e for e in fmt_errs), fmt_errs)

            # 3. h3_regenerate_workflow sizing 1344x768 -> 2560x1440 & zero-lora disabling (#9, #13)
            with patch.dict(os.environ, {"TELA_MODELS": str(troot), "TELA_EXTRA_MODELS": "", "COMFYUI_MODELS": "off"}):
                ds_base = wf.draft_settings("base_25", False, troot, troot)
                self.assertEqual(ds_base.loras, ())
            legacy_map = {d: t for d, t in wf.SIZES.values()}
            self.assertEqual(legacy_map.get("1344x768"), "2560x1440")
            self.assertEqual(legacy_map.get("1344x576"), "2688x1152")

            # 4. Graph compile guards: window_frames=30, :prompt in h3.draft, pending FP16 Ref VAE in Stage 2 (#11, #12, #14)
            reg = FlowRegistry()
            ref_png = troot / "ref.png"
            ref_png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
            bad_win_graph = {
                "schema": GRAPH_SCHEMA,
                "id": "win30",
                "revision": 1,
                "nodes": {
                    "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "scene"}, "inputs": {}},
                    "r": {"type": "input.references", "version": 1, "xy": [0, 120], "params": {"files": [{"abs_path": str(ref_png), "name": "ref.png", "prompt_only": True}]}, "inputs": {}},
                    "d": {"type": "h3.draft", "version": 1, "xy": [280, 0], "params": {"profile": "turbo_8step", "window_frames": 30}, "inputs": {"prompt": "p.text", "references": "r.images"}},
                    "ic": {"type": "h3.regenerate_ic", "version": 1, "xy": [560, 0], "params": {"sampler": "hf8"}, "inputs": {"bundle": "d.bundle"}},
                },
                "targets": ["ic"],
            }
            plan_bad = compile_graph(bad_win_graph, reg, fast_preview=True)
            self.assertFalse(plan_bad["ok"])
            self.assertTrue(any("window_frames" in e for e in plan_bad["errors"]), plan_bad["errors"])
            self.assertTrue(any(":prompt" in e for e in plan_bad["errors"]), plan_bad["errors"])
            ic_vae_feat = next(f for f in plan_bad["nodes"]["ic"]["features"] if f["id"] == "vae_enc")
            self.assertEqual(ic_vae_feat["state"], "on", plan_bad["nodes"]["ic"]["features"])

            # Clear prompt_only and window_frames, test out_name traversal + distinct cache keys (#1, #15)
            bad_win_graph["nodes"]["r"]["params"]["files"] = [{"abs_path": str(ref_png), "name": "ref.png", "prompt_only": False}]
            bad_win_graph["nodes"]["d"]["params"]["window_frames"] = 0
            bad_win_graph["nodes"]["ic"]["params"]["out_name"] = "../bad"
            plan_bad_name = compile_graph(bad_win_graph, reg, fast_preview=True)
            self.assertFalse(plan_bad_name["ok"])

            bad_win_graph["nodes"]["ic"]["params"]["out_name"] = "take_one"
            p1 = compile_graph(bad_win_graph, reg, fast_preview=True)
            bad_win_graph["nodes"]["ic"]["params"]["out_name"] = "take_two"
            p2 = compile_graph(bad_win_graph, reg, fast_preview=True)
            self.assertNotEqual(p1["nodes"]["ic"]["cache_key"], p2["nodes"]["ic"]["cache_key"])

            # 5. Bundle integrity validation: missing manifest/prompt & tampered latent/prompt SHA (#6)
            sess_root = troot / "Sessions"
            cache_root = troot / "Cache"
            with patch.dict(os.environ, {"TELA_FLOW_SESSIONS_DIR": str(sess_root), "TELA_FLOW_CACHE_DIR": str(cache_root), "TELA_FLOW_TEMP_DIR": str(troot / "tmp"), "TELA_FLOW_EMBED_MP4": "0"}):
                bdir = sess_root / "ext.regenerate"
                (bdir / "inputs").mkdir(parents=True)
                (bdir / "draft.mp4").write_bytes(b"MP4")
                lat_bytes = b"ORIGINAL_LATENT"
                (bdir / "draft.safetensors").write_bytes(lat_bytes)
                prompt_bytes = b"hello world"
                (bdir / "inputs" / "prompt.txt").write_bytes(prompt_bytes)
                (bdir / "workflow.json").write_text(json.dumps({
                    "frames": 24,
                    "latent_sha256": hashlib.sha256(lat_bytes).hexdigest(),
                    "prompt_sha256": hashlib.sha256(prompt_bytes).hexdigest(),
                }), encoding="utf-8")

                ok_info = read_bundle_info(bdir, skip_hash=False)
                self.assertTrue(ok_info["has_manifest"])
                self.assertFalse(ok_info["latent_sha_mismatch"])
                self.assertFalse(ok_info["prompt_sha_mismatch"])

                # Tamper draft.safetensors and prompt.txt
                (bdir / "draft.safetensors").write_bytes(b"TAMPERED_LATENT")
                (bdir / "inputs" / "prompt.txt").write_bytes(b"tampered prompt")
                tampered_info = read_bundle_info(bdir, skip_hash=False)
                self.assertTrue(tampered_info["latent_sha_mismatch"])
                self.assertTrue(tampered_info["prompt_sha_mismatch"])

                load_graph = {
                    "schema": GRAPH_SCHEMA, "id": "load_bad", "revision": 1,
                    "nodes": {
                        "lb": {"type": "input.load_draft_bundle", "version": 1, "xy": [0, 0], "params": {"bundle_path": str(bdir)}, "inputs": {}},
                    },
                    "targets": ["lb"],
                }
                plan_load = compile_graph(load_graph, reg, fast_preview=False)
                self.assertFalse(plan_load["ok"])
                self.assertTrue(any("draft.safetensors" in e for e in plan_load["errors"]), plan_load["errors"])

                # 6. discard_latent preserves sibling .regenerate-cache if sibling bundle is live (#3)
                sdir, sdoc = create_session(title="Latent Cache Test", slug="latcache")
                b1 = sdir / "artifacts" / "one.regenerate"
                b2 = sdir / "artifacts" / "two.regenerate"
                for bd in (b1, b2):
                    bd.mkdir(parents=True)
                    (bd / "draft.mp4").write_bytes(b"MP4")
                    (bd / "draft.safetensors").write_bytes(b"LATENT")
                    (bd / "workflow.json").write_text("{}", encoding="utf-8")
                sib_cache = sdir / "artifacts" / ".regenerate-cache"
                sib_cache.mkdir()
                (sib_cache / "shared.bin").write_bytes(b"CACHE")
                lats = list_session_latents(sdir)
                id_one = next(x["artifact_id"] for x in lats if x["name"] == "one.regenerate")
                id_two = next(x["artifact_id"] for x in lats if x["name"] == "two.regenerate")
                discard_latent(sdir, id_one, include_caches=True)
                self.assertTrue(sib_cache.is_dir(), "Sibling .regenerate-cache deleted while two.regenerate is still active")
                discard_latent(sdir, id_two, include_caches=True)
                self.assertFalse(sib_cache.exists(), "Sibling .regenerate-cache should be deleted after last bundle is discarded")

                # 7. RunRecorder.set_resolved_graph keeps graph_sha256 consistent with randomized seeds (#16)
                rec = RunRecorder(session_dir=sdir, session_id=sdoc["session_id"], graph=bad_rev, targets=["p"])
                orig_sha = rec.run["graph_sha256"]
                resolved_g = {
                    "schema": GRAPH_SCHEMA, "id": "okseed", "revision": 1,
                    "nodes": {"p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "hi"}, "inputs": {}}},
                    "targets": ["p"],
                }
                rec.set_resolved_graph(resolved_g)
                self.assertNotEqual(rec.run["graph_sha256"], orig_sha)
                self.assertEqual(rec.run.get("submitted_graph_sha256"), orig_sha)

                # 8. Cross-session cache reuse materializes output into current session's outputs/ (#15)
                store = FlowStore()
                local_counts = {"out": 0}
                reg._nodes["mock.export_cache"] = NodeSpec(
                    type_id="mock.export_cache", version=1, pack_id="mock", title="Mock Output", category="Test",
                    inputs=(PortSpec("prompt", PORT_PROMPT, "P", required=True),),
                    outputs=(PortSpec("video", PORT_VIDEO, "V"),),
                    widgets=(WidgetSpec("out_name", "text", "Out", default=""),),
                    resource="cpu", is_output=True,
                    execute=lambda p, ins, ctx: (
                        local_counts.__setitem__("out", local_counts["out"] + 1) or True
                    ) and (
                        lambda f: (f.write_bytes(b"FAKE_VIDEO_DATA") or True) and {
                            "outputs": {"video": {"path": str(f), "name": f.name, "sha256": sha256_file(f), "bytes": f.stat().st_size}}
                        }
                    )(unique_target_path(ctx.outputs_dir, p.get("out_name") or "gen", ".mp4")),
                )
                exp_g = {
                    "schema": GRAPH_SCHEMA, "id": "cross_cache", "revision": 1,
                    "nodes": {
                        "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "shared prompt"}, "inputs": {}},
                        "v": {"type": "mock.export_cache", "version": 1, "xy": [240, 0], "params": {"out_name": "shared_take"}, "inputs": {"prompt": "p.text"}},
                    },
                    "targets": ["v"],
                }
                s2_dir, s2_doc = create_session(title="Cross Session 2", slug="cross2")
                exec_inst = FlowExecutor(registry=reg, store=store)
                run_s1 = exec_inst.execute_graph(session_dir=sdir, session_id=sdoc["session_id"], graph=exp_g, targets=["v"])
                self.assertEqual(run_s1["status"], "completed")
                run_s2 = exec_inst.execute_graph(session_dir=s2_dir, session_id=s2_doc["session_id"], graph=exp_g, targets=["v"])
                self.assertEqual(run_s2["status"], "completed")
                self.assertEqual(local_counts["out"], 1)
                s2_out_path = Path(run_s2["nodes"]["v"]["outputs"]["video"]["path"])
                self.assertTrue(s2_out_path.is_file())
                self.assertTrue(s2_out_path.resolve().is_relative_to(s2_dir.resolve()))
                self.assertIn(s2_doc["session_id"], run_s2["nodes"]["v"]["outputs"]["video"]["url"])

                # 9. HTTP API malformed inputs & corrupt image crop return HTTP 400 instead of 500 (#21)
                api_app = FastAPI()
                router, _ = create_flow_runtime(None)
                api_app.include_router(router, prefix="/api/flow")
                client = TestClient(api_app)
                sd_res = client.post("/api/flow/sessions", json={"title": "API Error Guards"}).json()["session"]
                day_s, fold_s = sd_res["session_id"].split("/")
                bad_save = client.put(f"/api/flow/sessions/{day_s}/{fold_s}/workflow", json={"graph": bad_graph})
                self.assertEqual(bad_save.status_code, 400)
                up_bad = client.post(f"/api/flow/sessions/{day_s}/{fold_s}/upload", files={"file": ("corrupt.png", b"NOT_A_PNG", "image/png")})
                self.assertEqual(up_bad.status_code, 200)
                bad_fid = up_bad.json()["file"]["id"]
                crop_bad = client.post(f"/api/flow/sessions/{day_s}/{fold_s}/crop", json={"source_input_id": bad_fid, "x": 0, "y": 0, "width": 32, "height": 32})
                self.assertEqual(crop_bad.status_code, 400)

            # 10. Catalog CodecOPSD / HyperVAE+B32 / Split LoRA companion / checkpoint=auto guards (#5, #8, #10)
            cat_real = scan_catalog(force_refresh=True)
            has_codecopsd = any(m.get("role") == "codecopsd" for m in cat_real["models"])
            if has_codecopsd:
                codec_m = next(m for m in cat_real["models"] if m.get("role") == "codecopsd")
                self.assertFalse(codec_m.get("compatible", True))
                g_codec = {
                    "schema": GRAPH_SCHEMA, "id": "codec_blk", "revision": 1,
                    "nodes": {
                        "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "test"}, "inputs": {}},
                        "tv": {"type": "tela.video", "version": 1, "xy": [240, 0], "params": {"lora": codec_m["id"]}, "inputs": {"prompt": "p.text"}},
                    },
                    "targets": ["tv"],
                }
                self.assertFalse(compile_graph(g_codec, reg, fast_preview=True)["ok"])

            hyper_vaes = [m for m in cat_real["models"] if m.get("kind") == "vae" and m.get("experimental") and not m.get("b32", False)]
            if hyper_vaes:
                hv = hyper_vaes[0]
                g_hv = {
                    "schema": GRAPH_SCHEMA, "id": "hv_b32", "revision": 1,
                    "nodes": {
                        "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "test"}, "inputs": {}},
                        "tv": {"type": "tela.video", "version": 1, "xy": [240, 0], "params": {"video_vae": hv["id"], "x2_detail_ref": True}, "inputs": {"prompt": "p.text"}},
                    },
                    "targets": ["tv"],
                }
                pl_hv = compile_graph(g_hv, reg, fast_preview=True)
                self.assertFalse(pl_hv["ok"])
                self.assertTrue(any("detail_b32" in e for e in pl_hv["errors"]), pl_hv["errors"])

            # 11. checkpoint="auto" resolution & split LoRA companion expansion (#5, #8, #9)
            split_loras = [m for m in cat_real["models"] if m.get("kind") == "lora" and m.get("overlay_companion")]
            if split_loras:
                sp = split_loras[0]
                g_split = {
                    "schema": GRAPH_SCHEMA, "id": "split_lora", "revision": 1,
                    "nodes": {
                        "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "test split"}, "inputs": {}},
                        "tv": {"type": "tela.video", "version": 1, "xy": [240, 0], "params": {"checkpoint": "auto", "lora": sp["id"], "lora_strength": 0.75, "lora_mode": "branch"}, "inputs": {"prompt": "p.text"}},
                    },
                    "targets": ["tv"],
                }
                pl_sp = compile_graph(g_split, reg, fast_preview=True)
                self.assertTrue(pl_sp["ok"], pl_sp["errors"])
                eff_sp = pl_sp["nodes"]["tv"]["effective"]
                self.assertNotEqual(eff_sp["checkpoint"], "auto")
                self.assertTrue(Path(eff_sp["checkpoint"]).is_file())
                self.assertTrue(any(":fold" in s or ":branch" in s for s in eff_sp["lora_cli_specs"]), eff_sp["lora_cli_specs"])
                self.assertGreaterEqual(len(eff_sp["lora_cli_specs"]), 2)

    def test_engine_introspection_subsystems_and_p1_regressions(self):
        """Verify engine introspection, modular packs, CLI dry-run parity, telemetry, and P1/P2 backend fixes."""
        from tela_flow.catalog import scan_catalog
        from tela_flow.compiler import _fingerprint_model_list, _verify_cached_outputs
        from tela_flow.contracts import normalize_seed_str
        from tela_flow.engine_introspect import KNOWN_FLOW_FLAGS, inspect_engine, validate_expert_args
        from tela_flow.formats import resolve_draft_sizes, resolve_still_size
        from tela_flow.pack_helpers import is_valid_video_file, parse_tela_telemetry, sha256_file
        from tela_flow.tela_cli_builder import append_subsystem_cli_flags
        from tela_flow.templates import list_templates

        reg = FlowRegistry()
        self.assertEqual(len(reg.list_packs()), 15)
        self.assertEqual(len(reg.list_nodes()), 41)
        self.assertEqual(reg._load_errors, {})

        # Verify new MaskVidExperiments standalone CPU nodes compile cleanly
        for tid in ("h3.frame_range_mask", "h3.mask_token_preview", "h3.subject_uncrop"):
            spec = reg.get_node(tid)
            self.assertIsNotNone(spec, f"Missing node {tid}")
        frm = reg.get_node("h3.frame_range_mask").compile(
            {"width": 320, "height": 192, "frames": 24, "fps": 24.0, "ranges": "0:5, 20:end"},
            {}, {},
        )
        self.assertEqual(frm["errors"], [])
        self.assertEqual(frm["effective"]["masked_frames"], 9)
        mtp = reg.get_node("h3.mask_token_preview").compile(
            {"masks_npz": "m.npz", "crop_planner": "combined"},
            {"video": {"pending": True}}, {},
        )
        self.assertEqual(mtp["errors"], [])
        unc = reg.get_node("h3.subject_uncrop").compile(
            {"masks_npz": "m.npz", "crop_planner": "lp_tracked", "resize_method": "auto"},
            {"video": {"pending": True}, "crop_video": {"pending": True}}, {},
        )
        self.assertEqual(unc["errors"], [])

        tpls = list_templates(reg)
        self.assertEqual(len(tpls), 41)
        for tid in ("desmear.hyro_v3", "desmear.derope", "desmear.retime"):
            spec = reg.get_node(tid)
            self.assertIsNotNone(spec, f"Missing node {tid}")
            c_bundle = spec.compile({}, {"bundle": {"pending": True}}, {})
            self.assertEqual(c_bundle["errors"], [], f"{tid} bundle errors: {c_bundle['errors']}")
            c_video = spec.compile({}, {"video": {"pending": True}}, {})
            self.assertEqual(c_video["errors"], [], f"{tid} video errors: {c_video['errors']}")
        for tpl_id in ("temporal_desmear_hyro_fast", "temporal_desmear_derope_fast", "temporal_desmear_retime_hq"):
            tpl = next(t for t in tpls if t["id"] == tpl_id)
            self.assertTrue(tpl["ready"], f"Template {tpl_id} not ready: {tpl['missing']}")
        mm_c = reg.get_node("mannequin.master").compile(
            {"color_scheme": "red_white_blue", "precolor": "off"},
            {"video": {"pending": True}}, {},
        )
        self.assertEqual(mm_c["errors"], [])
        mp_c = reg.get_node("mannequin.to_previz").compile(
            {"size": "1344x768", "ref_size": "match", "lms_preset": "ours_taomate_ref"},
            {"mannequin": {"pending": True}, "prompt": {"pending": True}, "references": [{"abs_path": "a.png"}]}, {},
        )
        self.assertEqual(mp_c["errors"], [])
        obj_tpl = next(t for t in tpls if t["id"] == "object_swap_openjutsu_hybrid_15s")
        self.assertEqual(obj_tpl["graph"]["nodes"]["sam3"]["params"]["replace_mode"], "flat_grey")
        self.assertEqual(obj_tpl["graph"]["nodes"]["sam3"]["params"]["work_size"], "1344x576")
        self.assertEqual(obj_tpl["graph"]["nodes"]["sam3"]["params"]["upscale_composite"], "relayvsr_x2")
        gar_tpl = next(t for t in tpls if t["id"] == "wearact_garment_tryon")
        self.assertEqual(gar_tpl["graph"]["nodes"]["wearact"]["params"]["tryon_mode"], "hybrid")
        self.assertEqual(gar_tpl["graph"]["nodes"]["wearact"]["params"]["track_text"], "person")
        wt_c = reg.get_node("wearact.tryon").compile(
            {"tryon_mode": "hybrid", "track_text": ""},
            {"video": {"pending": True}, "garment": {"pending": True}}, {},
        )
        self.assertEqual(wt_c["errors"], [])
        self.assertEqual(wt_c["worker_fingerprint"], "wearact_tryon:v3.2:hybrid")
        self.assertEqual(wt_c["effective"]["track_text"], "person")
        self.assertEqual(tpls[0]["id"], "open_h3_ic_up4_nosharp")
        self.assertEqual(tpls[0]["graph"]["nodes"]["ic_up4_nosharp"]["params"]["sampler"], "up4_nosharp")
        for tpl in tpls:
            self.assertTrue(tpl.get("ready"), f"Template {tpl['id']} missing: {tpl.get('missing')}")

        v4fl_tpl = next(t for t in tpls if t["id"] == "tela_previz_v4fl_marked")
        self.assertTrue(v4fl_tpl.get("recommended"))
        v4fl_nodes = v4fl_tpl["graph"]["nodes"]
        self.assertEqual(v4fl_nodes["tela"]["params"]["steps"], 6)
        self.assertEqual(v4fl_nodes["tela"]["params"]["ref_image_size"], "previz_0_25mp")
        self.assertEqual(v4fl_nodes["tela"]["params"]["ref_video_scale"], "quarter_guide")
        self.assertFalse(v4fl_nodes["tela"]["params"]["use_video_audio"])
        self.assertNotIn("cnet", v4fl_nodes)
        v4fl_graph = json.loads(json.dumps(v4fl_tpl["graph"]))
        v4fl_graph["nodes"]["prompt"]["params"]["text"] = "Chase test"
        p_v4fl = compile_graph(v4fl_graph, reg, fast_preview=True)
        self.assertTrue(p_v4fl["ok"], p_v4fl["errors"])
        self.assertEqual(p_v4fl["nodes"]["tela"]["warnings"], [])
        v4fl_eff = p_v4fl["nodes"]["tela"]["compiled"]["effective"]
        self.assertTrue(v4fl_eff["checkpoint"].endswith("minimax_h3_fl2va_pruned_int8_convrot.safetensors"))
        self.assertEqual(len(v4fl_eff["lora_cli_specs"]), 2)
        self.assertTrue(v4fl_eff["lora_cli_specs"][0].endswith("_overlay.safetensors:1:fold"))
        self.assertTrue(v4fl_eff["lora_cli_specs"][1].endswith("_tela.safetensors:1:branch"))
        self.assertEqual(v4fl_eff["ref_video_guide_size"], "336x144")
        self.assertEqual(v4fl_eff["ref_video_guide_mp"], "0.046142578125mp")

        v4ref_tpl = next(t for t in tpls if t["id"] == "tela_previz_v4ref_direct")
        self.assertFalse(v4ref_tpl.get("recommended"))
        v4ref_graph = json.loads(json.dumps(v4ref_tpl["graph"]))
        v4ref_graph["nodes"]["prompt"]["params"]["text"] = "Chase test"
        p_v4ref = compile_graph(v4ref_graph, reg, fast_preview=True)
        self.assertTrue(p_v4ref["ok"], p_v4ref["errors"])
        self.assertEqual(len(p_v4ref["nodes"]["tela"]["compiled"]["effective"]["lora_cli_specs"]), 2)

        b25_tpl = next(t for t in tpls if t["id"] == "tela_previz_base25_direct")
        self.assertFalse(b25_tpl.get("recommended"))
        b25_graph = json.loads(json.dumps(b25_tpl["graph"]))
        b25_graph["nodes"]["prompt"]["params"]["text"] = "Chase test"
        p_b25 = compile_graph(b25_graph, reg, fast_preview=True)
        self.assertTrue(p_b25["ok"], p_b25["errors"])
        self.assertTrue(p_b25["nodes"]["tela"]["compiled"]["effective"]["lora_disabled"])
        self.assertEqual(p_b25["nodes"]["tela"]["compiled"]["effective"]["steps"], 25)

        blk_b = next(t for t in tpls if t["id"] == "tela_blocking_controlnet_prompt")
        self.assertFalse(blk_b.get("recommended"))
        blk_b_nodes = blk_b["graph"]["nodes"]
        self.assertEqual(blk_b_nodes["cnet"]["params"]["strength"], 0.75)
        self.assertEqual(blk_b_nodes["cnet"]["params"]["start"], 0.0)
        self.assertEqual(blk_b_nodes["cnet"]["params"]["end"], 0.45)
        self.assertEqual(blk_b_nodes["tela"]["params"]["ref_image_size"], "h3_1_5mp")
        self.assertEqual(blk_b_nodes["tela"]["params"]["spark"], "off")
        self.assertEqual(blk_b_nodes["tela"]["inputs"]["videos"], "videos.videos")

        blk_a = next(t for t in tpls if t["id"] == "tela_blocking_preset_a")
        self.assertNotIn("cnet", blk_a["graph"]["nodes"])
        self.assertNotIn("control", blk_a["graph"]["nodes"]["tela"]["inputs"])
        self.assertEqual(blk_a["graph"]["nodes"]["tela"]["inputs"]["videos"], "videos.videos")

        blk_c = next(t for t in tpls if t["id"] == "tela_blocking_preset_c")
        self.assertEqual(blk_c["graph"]["nodes"]["cnet"]["params"]["strength"], 0.80)
        self.assertEqual(blk_c["graph"]["nodes"]["cnet"]["params"]["start"], 0.0)
        self.assertEqual(blk_c["graph"]["nodes"]["cnet"]["params"]["end"], 0.45)

        blk_d = next(t for t in tpls if t["id"] == "tela_blocking_preset_d")
        self.assertEqual(blk_d["graph"]["nodes"]["cnet"]["params"]["strength"], 0.60)
        self.assertEqual(blk_d["graph"]["nodes"]["cnet"]["params"]["start"], 0.0)
        self.assertEqual(blk_d["graph"]["nodes"]["cnet"]["params"]["end"], 0.22)
        codec_tpl = next(t for t in tpls if t["id"] == "tela_codecopsd_turbo")
        codec_nodes = codec_tpl["graph"]["nodes"]
        self.assertFalse(codec_tpl.get("recommended"))
        self.assertEqual(codec_nodes["adapters"]["params"].get("ref_tokens"), "full")
        self.assertEqual(codec_nodes["videos"]["type"], "input.videos")
        self.assertEqual(codec_nodes["tela"]["inputs"]["videos"], "videos.videos")

        # Engine introspection & expert validator
        eng = inspect_engine(force_refresh=True)
        self.assertGreaterEqual(len(eng.get("discovered_flags") or []), 50)
        self.assertIn("--ref-tokens", eng["mapped_flags"])
        self.assertIn("--cuda-graph", eng["mapped_flags"])
        self.assertIn("--latent-upscaler", KNOWN_FLOW_FLAGS)
        bad_toks, _, bad_errs = validate_expert_args("-o /tmp/evil.mp4", eng["discovered_flags"])
        self.assertEqual(bad_toks, [])
        self.assertTrue(any("-o" in e for e in bad_errs), bad_errs)
        _, _, mod_errs = validate_expert_args("--models C:\\evil", eng["discovered_flags"])
        self.assertTrue(mod_errs)
        for bad_expert in (
            "--prompt @C:\\secret.txt",
            "--prompt C:\\evil\\file.txt",
            "--prompt /etc/passwd",
            "--quant=C:\\evil\\q",
            "--sampler=@bad",
        ):
            tok_b, _, err_b = validate_expert_args(bad_expert, eng["discovered_flags"])
            self.assertEqual(tok_b, [], f"Should block {bad_expert}")
            self.assertTrue(err_b, f"Expected error for {bad_expert}")
        ok_toks, ok_warns, ok_errs = validate_expert_args("--future-experimental-flag 42", eng["discovered_flags"])
        self.assertEqual(ok_errs, [])
        self.assertEqual(ok_toks, ["--future-experimental-flag", "42"])
        self.assertTrue(ok_warns)

        # Extended catalog discovery (H3 Image, Text Encoder, SelfLift, Audio VAE, CodecOPSD)
        cat = scan_catalog(force_refresh=True)
        self.assertIn("engine", cat)
        models = cat["models"]
        self.assertTrue(any(m["kind"] == "checkpoint" and m.get("role") == "image" for m in models))
        self.assertTrue(any(m["kind"] == "text_encoder" for m in models))
        self.assertTrue(any(m["kind"] == "vae" and m.get("role") == "image" for m in models))
        self.assertTrue(any(m["kind"] == "vae" and m.get("role") == "audio" for m in models))
        self.assertTrue(any(m["kind"] == "latent_upscaler" for m in models))
        self.assertTrue(any(m["kind"] == "upscaler" for m in models))
        codec_m = next((m for m in models if m.get("role") == "codecopsd"), None)
        self.assertIsNotNone(codec_m)
        self.assertTrue(codec_m.get("special_adapter"))
        self.assertFalse(codec_m.get("compatible", True))

        # Telemetry parser
        tel = parse_tela_telemetry([
            "[tela:perf] qkv_chunk=OFF(rows<=32k) quant_norm=ON attn_gate=ON swiglu_quant=ON mlp_gate=ON cuda_graph=ON text_evictions=0 heap_parks=0 streamed_blocks=0/50 enc=1.1s dit=0.9s vae=0.2s total=2.2s",
            "[tela:perf:warn] fallback_test=ON",
        ])
        self.assertEqual(tel["fusions"]["quant_norm"], "ON")
        self.assertEqual(tel["fusions"]["cuda_graph"], "ON")
        self.assertEqual(tel["runtime"]["text_evictions"], "0")
        self.assertEqual(tel["warnings"], ["fallback_test=ON"])

        # Seed normalization & format strictness
        self.assertEqual(normalize_seed_str("00"), "0")
        self.assertEqual(normalize_seed_str("-01"), "-1")
        _, _, fmt_errs = resolve_draft_sizes({"size_mode": "custom", "custom_size": "bad_size"}, {"size_mode": "custom", "custom_size": "bad_size"})
        self.assertTrue(fmt_errs)
        still_sz, still_errs = resolve_still_size({"aspect": "1:1", "size_mode": "preset", "mp": "1mp"})
        self.assertEqual(still_errs, [])
        self.assertEqual(still_sz, "1024x1024")
        still_2mp, _ = resolve_still_size({"aspect": "1:1", "size_mode": "preset", "mp": "2mp"})
        self.assertEqual(still_2mp, "1408x1408")

        # Real CLI builder + checkpoint-aware bin/tela.exe --dry-run checks
        exe = BIN_DIR / "tela.exe"
        h3_ckpt = next((m["abs_path"] for m in models if m["kind"] == "checkpoint" and m.get("role") == "ref2va" and m.get("compatible", True)), "")
        sl_mod = next((m["abs_path"] for m in models if m["kind"] == "latent_upscaler" and m.get("compatible", True)), "")
        if exe.is_file() and h3_ckpt:
            with tempfile.TemporaryDirectory() as td:
                tmp_d = Path(td)
                png_c = tmp_d / "canvas.png"
                png_m = tmp_d / "mask.png"
                png_c.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
                png_m.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
                wav_a = tmp_d / "clip.wav"
                ffmpeg_dry = BIN_DIR / "ffmpeg.exe"
                if ffmpeg_dry.is_file():
                    subprocess.run(
                        [str(ffmpeg_dry), "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=32000:cl=mono", "-t", "0.6", str(wav_a)],
                        check=True,
                    )
                dry_cmd = [
                    str(exe), "render", "--dry-run", "--models", r"V:\Tela_Models",
                    "--checkpoint", h3_ckpt,
                    "--size", "1344x576",
                    "--prompt", "test scene", "--frames", "25", "--steps", "8",
                    "-o", str(tmp_d / "dry.mp4"),
                ]
                if wav_a.is_file():
                    dry_cmd.extend(["--audio", f"{wav_a}:0.1s-0.4s"])
                append_subsystem_cli_flags(
                    dry_cmd,
                    is_image=False,
                    has_cnet=False,
                    engine_cfg={"dit_quant": "w4a8", "attn_quant": "f16", "step_cache": "tea", "step_cache_thresh": 0.15, "cuda_graph": "on"},
                    sampler_cfg={"sampler": "euler", "prompt_neg": "blur"},
                    adapters={"ref_tokens": "codec", "codec_path": codec_m["abs_path"], "ref_cache": "dna"},
                    inpaint={"canvas_path": str(png_c), "mask_path": str(png_m), "denoise": 0.75, "facefix": True},
                    expert={"tokens": ["--preload-codecs", "on"]},
                    has_lora_none=False,
                    total_steps=8,
                )
                self.assertIn("attn-dense=f16", dry_cmd)
                self.assertNotIn("attn=f16", dry_cmd)
                res_dry = subprocess.run(dry_cmd, capture_output=True, text=True, cwd=str(ROOT))
                self.assertEqual(res_dry.returncode, 0, res_dry.stderr or res_dry.stdout)
                self.assertEqual(json.loads(res_dry.stdout).get("family"), "h3")

                remake_cmd = [
                    str(exe), "render", "--dry-run", "--models", r"V:\Tela_Models",
                    "--checkpoint", h3_ckpt, "--size", "1344x576",
                    "--prompt", "test remake", "--frames", "25", "--steps", "8",
                    "-o", str(tmp_d / "remake.mp4"),
                ]
                append_subsystem_cli_flags(
                    remake_cmd, is_image=False, has_cnet=False,
                    engine_cfg=None, sampler_cfg={"sampler": "piflow", "remake": "on"},
                    adapters=None, inpaint=None, expert=None, has_lora_none=False, total_steps=8,
                )
                res_rmk = subprocess.run(remake_cmd, capture_output=True, text=True, cwd=str(ROOT))
                self.assertEqual(res_rmk.returncode, 0, res_rmk.stderr or res_rmk.stdout)

                if sl_mod:
                    for sl_split in (6, 0):
                        sl_cmd = [
                            str(exe), "render", "--dry-run", "--models", r"V:\Tela_Models",
                            "--checkpoint", h3_ckpt, "--size", "1344x576",
                            "--prompt", "test selflift", "--frames", "25", "--steps", "8",
                            "-o", str(tmp_d / f"sl_{sl_split}.mp4"),
                        ]
                        append_subsystem_cli_flags(
                            sl_cmd, is_image=False, has_cnet=False,
                            engine_cfg=None, sampler_cfg=None,
                            adapters={"selflift_enabled": True, "selflift_path": sl_mod, "selflift_split_step": sl_split, "selflift_scale": 2.0, "selflift_denoise": 0.6},
                            inpaint=None, expert=None, has_lora_none=False, total_steps=8,
                        )
                        res_sl = subprocess.run(sl_cmd, capture_output=True, text=True, cwd=str(ROOT))
                        self.assertEqual(res_sl.returncode, 0, f"SelfLift split={sl_split} failed: {res_sl.stderr or res_sl.stdout}")

        # Full tela.video + subsystems compile & conflict guards + model mtime fingerprint
        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            fake_mod = troot / "model_a.safetensors"
            fake_mod.write_bytes(b"ABCD")
            fp1 = _fingerprint_model_list([str(fake_mod)])
            fake_mod.write_bytes(b"ABCDEFGH")
            fp2 = _fingerprint_model_list([str(fake_mod)])
            self.assertNotEqual(fp1, fp2)

            # RIFF AVI validity check (real ffmpeg AVI + corrupt guard)
            avi_ok = troot / "clip.avi"
            ffmpeg_exe = BIN_DIR / "ffmpeg.exe"
            if ffmpeg_exe.is_file():
                subprocess.run(
                    [str(ffmpeg_exe), "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=#112233:s=64x64:d=0.1:r=10", "-c:v", "mjpeg", str(avi_ok)],
                    check=True,
                )
            else:
                avi_ok.write_bytes(b"RIFF\x24\x00\x00\x00AVI " + b"\x00" * 32)
            self.assertTrue(is_valid_video_file(avi_ok))
            avi_bad = troot / "bad.avi"
            avi_bad.write_bytes(b"NOT_AVI_DATA" * 4)
            self.assertFalse(is_valid_video_file(avi_bad))

            # Full subsystem graph compile (engine + sampler + adapters) & conflict check
            ok_sub_graph = {
                "schema": GRAPH_SCHEMA, "id": "sub_ok", "revision": 1,
                "nodes": {
                    "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "test"}, "inputs": {}},
                    "ec": {"type": "tela.engine_config", "version": 1, "xy": [0, 200], "params": {"dit_quant": "auto", "attn_quant": "f16", "step_cache": "tea"}, "inputs": {}},
                    "sc": {"type": "tela.sampler_config", "version": 1, "xy": [0, 420], "params": {"sampler": "euler", "window_frames": 0}, "inputs": {}},
                    "ad": {"type": "tela.adapters", "version": 1, "xy": [0, 640], "params": {"ref_tokens": "codec", "selflift_enabled": True}, "inputs": {}},
                    "tv": {"type": "tela.video", "version": 1, "xy": [360, 120], "params": {"preset": "turbo_8step_dynamic_cfg"}, "inputs": {"prompt": "p.text", "engine_cfg": "ec.engine_cfg", "sampler_cfg": "sc.sampler_cfg", "adapters": "ad.adapters"}},
                },
                "targets": ["tv"],
            }
            pl_ok = compile_graph(ok_sub_graph, reg, fast_preview=True)
            self.assertTrue(pl_ok["ok"], pl_ok["errors"])

            # Mutually exclusive SelfLift + X2 VAE blocked at compile time
            bad_selflift = json.loads(json.dumps(ok_sub_graph))
            x2_cand = next((m for m in models if m.get("kind") == "vae" and m.get("role") == "x2" and m.get("compatible", True)), None)
            if x2_cand:
                bad_selflift["nodes"]["tv"]["params"]["video_vae"] = x2_cand["id"]
                self.assertFalse(compile_graph(bad_selflift, reg, fast_preview=True)["ok"])

            # ControlNet + StepCache blocked at compile time
            smp_mp4 = troot / "sample.mp4"
            _make_sample_mp4(smp_mp4)
            cnet_cand = next((m for m in models if m.get("kind") == "controlnet" and m.get("compatible", True)), None)
            if cnet_cand:
                bad_cnet = {
                    "schema": GRAPH_SCHEMA, "id": "cnet_sc", "revision": 1,
                    "nodes": {
                        "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "test"}, "inputs": {}},
                        "cv": {"type": "input.load_video", "version": 1, "xy": [0, 180], "params": {"file": str(smp_mp4)}, "inputs": {}},
                        "cn": {"type": "controlnet.union", "version": 1, "xy": [180, 180], "params": {"model": cnet_cand["id"]}, "inputs": {"media": "cv.video"}},
                        "ec": {"type": "tela.engine_config", "version": 1, "xy": [0, 360], "params": {"step_cache": "tea"}, "inputs": {}},
                        "tv": {"type": "tela.video", "version": 1, "xy": [420, 120], "params": {}, "inputs": {"prompt": "p.text", "control": "cn.control", "engine_cfg": "ec.engine_cfg"}},
                    },
                    "targets": ["tv"],
                }
                pl_bc = compile_graph(bad_cnet, reg, fast_preview=True)
                self.assertFalse(pl_bc["ok"])
                self.assertTrue(any("Step Cache" in e for e in pl_bc["errors"]), pl_bc["errors"])

            # ui_only compare video -> media.export blocked + media.frame_extract compiles & extracts PNG
            sess_root = troot / "Sessions"
            cache_root = troot / "Cache"
            with patch.dict(os.environ, {"TELA_FLOW_SESSIONS_DIR": str(sess_root), "TELA_FLOW_CACHE_DIR": str(cache_root), "TELA_FLOW_TEMP_DIR": str(troot / "tmp"), "TELA_FLOW_EMBED_MP4": "0"}):
                g_cmp_bad = {
                    "schema": GRAPH_SCHEMA, "id": "cmp_exp_bad", "revision": 1,
                    "nodes": {
                        "v": {"type": "input.load_video", "version": 1, "xy": [0, 0], "params": {"file": str(smp_mp4)}, "inputs": {}},
                        "c": {"type": "media.compare", "version": 1, "xy": [240, 0], "params": {}, "inputs": {"a": "v.video", "b": "v.video"}},
                        "e": {"type": "media.export", "version": 1, "xy": [480, 0], "params": {"out_name": "bad"}, "inputs": {"media": "c.preview"}},
                    },
                    "targets": ["e"],
                }
                self.assertFalse(compile_graph(g_cmp_bad, reg, fast_preview=True)["ok"])

                # media.frame_extract execution produces valid PNG
                s_fe, s_fe_doc = create_session(title="Frame Extract", slug="fext")
                g_fe = {
                    "schema": GRAPH_SCHEMA, "id": "fext_g", "revision": 1,
                    "nodes": {
                        "v": {"type": "input.load_video", "version": 1, "xy": [0, 0], "params": {"file": str(smp_mp4)}, "inputs": {}},
                        "fx": {"type": "media.frame_extract", "version": 1, "xy": [260, 0], "params": {"position": "last"}, "inputs": {"video": "v.video"}},
                    },
                    "targets": ["fx"],
                }
                exec_fe = FlowExecutor(registry=reg, store=FlowStore())
                r_fe = exec_fe.execute_graph(session_dir=s_fe, session_id=s_fe_doc["session_id"], graph=g_fe, targets=["fx"])
                self.assertEqual(r_fe["status"], "completed", r_fe.get("error"))
                out_png = Path(r_fe["nodes"]["fx"]["outputs"]["image"]["path"])
                self.assertTrue(out_png.is_file())
                self.assertTrue(out_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

                # PORT_DRAFT_BUNDLE cached outputs check rejects tampered ordered ref_hashes
                b_chk = s_fe / "artifacts" / "chk.regenerate"
                (b_chk / "inputs").mkdir(parents=True)
                (b_chk / "draft.mp4").write_bytes(b"MP4")
                (b_chk / "draft.safetensors").write_bytes(b"LAT")
                (b_chk / "inputs" / "prompt.txt").write_text("hi", encoding="utf-8")
                r1_p = b_chk / "inputs" / "r1.png"
                r2_p = b_chk / "inputs" / "r2.png"
                r1_p.write_bytes(b"\x89PNG\r\n\x1a\n1")
                r2_p.write_bytes(b"\x89PNG\r\n\x1a\n2")
                h1 = sha256_file(r1_p)
                h2 = sha256_file(r2_p)
                lat_h = hashlib.sha256(b"LAT").hexdigest()
                ordered_hashes = [
                    {"file": "r1.png", "sha256": h1},
                    {"file": "r2.png", "sha256": h2},
                ]
                (b_chk / "workflow.json").write_text(json.dumps({
                    "latent_sha256": lat_h,
                    "prompt_sha256": hashlib.sha256(b"hi").hexdigest(),
                    "references": ordered_hashes,
                }), encoding="utf-8")
                draft_spec = reg.get_node("h3.draft")
                draft_mp4_sha = sha256_file(b_chk / "draft.mp4")
                cached_same = {
                    "bundle": {"bundle_path": str(b_chk), "latent_sha256": lat_h, "ref_hashes": ordered_hashes},
                    "video": {"path": str(b_chk / "draft.mp4"), "sha256": draft_mp4_sha},
                }
                cached_swap = {
                    "bundle": {"bundle_path": str(b_chk), "latent_sha256": lat_h, "ref_hashes": list(reversed(ordered_hashes))},
                    "video": {"path": str(b_chk / "draft.mp4"), "sha256": draft_mp4_sha},
                }
                ok_same, msg_same = _verify_cached_outputs("h3.draft", cached_same, spec=draft_spec)
                self.assertTrue(ok_same, msg_same)
                ok_swap, msg_swap = _verify_cached_outputs("h3.draft", cached_swap, spec=draft_spec)
                self.assertFalse(ok_swap)
                self.assertIn("ordered reference", msg_swap)

                # Cross-session DRAFT_BUNDLE cache reuse copies preview MP4 into current session
                b_src = s_fe / "artifacts" / "src.regenerate"
                (b_src / "inputs").mkdir(parents=True)
                _make_sample_mp4(b_src / "draft.mp4")
                (b_src / "draft.safetensors").write_bytes(b"LATENT_BUNDLE_V1")
                (b_src / "inputs" / "prompt.txt").write_text("cross draft", encoding="utf-8")
                (b_src / "workflow.json").write_text(json.dumps({
                    "latent_sha256": hashlib.sha256(b"LATENT_BUNDLE_V1").hexdigest(),
                    "prompt_sha256": hashlib.sha256(b"cross draft").hexdigest(),
                }), encoding="utf-8")
                reg._nodes["mock.draft_producer"] = NodeSpec(
                    type_id="mock.draft_producer", version=1, pack_id="mock", title="Mock Draft", category="Test",
                    inputs=(PortSpec("prompt", PORT_PROMPT, "P", required=True),),
                    outputs=(PortSpec("bundle", PORT_DRAFT_BUNDLE, "B"),),
                    resource="cpu",
                    execute=lambda p, ins, ctx: {
                        "outputs": {
                            "bundle": {
                                "bundle_path": str(b_src),
                                "draft_mp4": str(b_src / "draft.mp4"),
                                "latent_sha256": hashlib.sha256(b"LATENT_BUNDLE_V1").hexdigest(),
                            }
                        }
                    },
                )
                g_draft = {
                    "schema": GRAPH_SCHEMA, "id": "cross_draft", "revision": 1,
                    "nodes": {
                        "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "cross draft"}, "inputs": {}},
                        "d": {"type": "mock.draft_producer", "version": 1, "xy": [240, 0], "params": {}, "inputs": {"prompt": "p.text"}},
                    },
                    "targets": ["d"],
                }
                s_b1, s_b1_doc = create_session(title="Draft 1", slug="d1")
                s_b2, s_b2_doc = create_session(title="Draft 2", slug="d2")
                exec_d = FlowExecutor(registry=reg, store=FlowStore())
                rd1 = exec_d.execute_graph(session_dir=s_b1, session_id=s_b1_doc["session_id"], graph=g_draft, targets=["d"])
                self.assertEqual(rd1["status"], "completed")
                rd2 = exec_d.execute_graph(session_dir=s_b2, session_id=s_b2_doc["session_id"], graph=g_draft, targets=["d"])
                self.assertEqual(rd2["status"], "completed")
                b2_out = rd2["nodes"]["d"]["outputs"]["bundle"]
                self.assertTrue(b2_out.get("shared_from_session"))
                self.assertIn(s_b2_doc["session_id"], str(b2_out.get("draft_url") or ""))
                copied_rel = str(b2_out["draft_url"]).split(f"/sessions/{s_b2_doc['session_id']}/", 1)[-1]
                b2_mp4 = s_b2 / copied_rel
                self.assertTrue(b2_mp4.is_file())
                self.assertTrue(b2_mp4.resolve().is_relative_to(s_b2.resolve()))

                # POST /api/flow/sessions rejects malformed graph (HTTP 400) & GET /api/flow/engine returns 200
                api_app = FastAPI()
                router, _ = create_flow_runtime(None)
                api_app.include_router(router, prefix="/api/flow")
                client = TestClient(api_app)
                bad_create = client.post("/api/flow/sessions", json={"title": "Bad Graph", "graph": {"schema": "wrong", "nodes": {}, "targets": []}})
                self.assertEqual(bad_create.status_code, 400)
                eng_res = client.get("/api/flow/engine")
                self.assertEqual(eng_res.status_code, 200)
                self.assertIn("capabilities", eng_res.json())

                # Additional Astra P1/P2 fixes verification
                from tela_flow.executor import _resolve_random_seeds_in_graph
                from tela_flow.formats import resolve_regenerate_target

                # 1. Negative prompt @file rejection, ControlNet mutexes, and FaceFix canvas+mask/FL2VA mutex
                bad_neg_g = {
                    "schema": GRAPH_SCHEMA, "id": "bad_neg", "revision": 1,
                    "nodes": {
                        "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "ok"}, "inputs": {}},
                        "sc": {"type": "tela.sampler_config", "version": 1, "xy": [0, 180], "params": {"prompt_neg": "@C:/secret.txt"}, "inputs": {}},
                        "tv": {"type": "tela.video", "version": 1, "xy": [320, 0], "params": {}, "inputs": {"prompt": "p.text", "sampler_cfg": "sc.sampler_cfg"}},
                    },
                    "targets": ["tv"],
                }
                self.assertFalse(compile_graph(bad_neg_g, reg, fast_preview=True)["ok"])

                ff_no_mask = {
                    "schema": GRAPH_SCHEMA, "id": "ff_nomask", "revision": 1,
                    "nodes": {
                        "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "ok"}, "inputs": {}},
                        "cimg": {"type": "input.image", "version": 1, "xy": [0, 160], "params": {"file": str(r1_p)}, "inputs": {}},
                        "inp": {"type": "tela.inpaint", "version": 1, "xy": [200, 160], "params": {"facefix": True}, "inputs": {"canvas": "cimg.image"}},
                        "tv": {"type": "tela.video", "version": 1, "xy": [420, 0], "params": {}, "inputs": {"prompt": "p.text", "inpaint": "inp.inpaint"}},
                    },
                    "targets": ["tv"],
                }
                self.assertFalse(compile_graph(ff_no_mask, reg, fast_preview=True)["ok"])

                if cnet_cand:
                    for bad_ad_params in ({"ref_tokens": "codec"}, {"ref_tokens": "pcrg"}):
                        g_cn_ad = {
                            "schema": GRAPH_SCHEMA, "id": "cn_ad", "revision": 1,
                            "nodes": {
                                "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "ok"}, "inputs": {}},
                                "cv": {"type": "input.load_video", "version": 1, "xy": [0, 160], "params": {"file": str(smp_mp4)}, "inputs": {}},
                                "cn": {"type": "controlnet.union", "version": 1, "xy": [180, 160], "params": {"model": cnet_cand["id"]}, "inputs": {"media": "cv.video"}},
                                "ad": {"type": "tela.adapters", "version": 1, "xy": [180, 320], "params": bad_ad_params, "inputs": {}},
                                "tv": {"type": "tela.video", "version": 1, "xy": [420, 80], "params": {}, "inputs": {"prompt": "p.text", "control": "cn.control", "adapters": "ad.adapters"}},
                            },
                            "targets": ["tv"],
                        }
                        self.assertFalse(compile_graph(g_cn_ad, reg, fast_preview=True)["ok"], f"Expected ControlNet mutex for {bad_ad_params}")

                # 2. Runtime generated canvas/mask/refmod propagation in FlowExecutor -> tela.image/tela.video
                reg._nodes["mock.gen_png"] = NodeSpec(
                    type_id="mock.gen_png", version=1, pack_id="mock", title="Gen PNG", category="Test",
                    inputs=(PortSpec("prompt", PORT_PROMPT, "P", required=True),),
                    outputs=(PortSpec("image", reg.get_node("input.image").outputs[0].type, "Img"),),
                    resource="cpu",
                    compile=lambda p, ins, c: {"outputs_preview": {"image": {"pending": True}}},
                    execute=lambda p, ins, ctx: (
                        lambda f: (f.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32) or True) and {
                            "outputs": {"image": {"path": str(f), "abs_path": str(f), "name": f.name}}
                        }
                    )(ctx.artifacts_dir / f"{ctx.node_id}_gen.png"),
                )
                g_rt_inp = {
                    "schema": GRAPH_SCHEMA, "id": "rt_inp", "revision": 1,
                    "nodes": {
                        "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "gen"}, "inputs": {}},
                        "gc": {"type": "mock.gen_png", "version": 1, "xy": [200, 0], "params": {}, "inputs": {"prompt": "p.text"}},
                        "gm": {"type": "mock.gen_png", "version": 1, "xy": [200, 140], "params": {}, "inputs": {"prompt": "p.text"}},
                        "inp": {"type": "tela.inpaint", "version": 1, "xy": [420, 70], "params": {"facefix": True}, "inputs": {"canvas": "gc.image", "mask": "gm.image"}},
                    },
                    "targets": ["inp"],
                }
                s_rt, s_rt_doc = create_session(title="Runtime Inpaint", slug="rtinp")
                r_rt = FlowExecutor(registry=reg, store=FlowStore()).execute_graph(session_dir=s_rt, session_id=s_rt_doc["session_id"], graph=g_rt_inp, targets=["inp"])
                self.assertEqual(r_rt["status"], "completed", r_rt.get("error"))
                rt_inp_out = r_rt["nodes"]["inp"]["outputs"]["inpaint"]
                self.assertTrue(Path(rt_inp_out["canvas_path"]).is_file())
                self.assertTrue(Path(rt_inp_out["mask_path"]).is_file())
                self.assertFalse(rt_inp_out.get("canvas_pending"))

                # 3. Regenerate cache keys include text/vae/video_decoder/audio_vae/silence & bundle draft.mp4 changes
                g_reg_ic = {
                    "schema": GRAPH_SCHEMA, "id": "reg_ic_ck", "revision": 1,
                    "nodes": {
                        "lb": {"type": "input.load_draft_bundle", "version": 1, "xy": [0, 0], "params": {"bundle_path": str(b_src)}, "inputs": {}},
                        "ic": {"type": "h3.regenerate_ic", "version": 1, "xy": [260, 0], "params": {"sampler": "hf8"}, "inputs": {"bundle": "lb.bundle"}},
                    },
                    "targets": ["ic"],
                }
                pl_ic1 = compile_graph(g_reg_ic, reg, fast_preview=False)
                self.assertTrue(pl_ic1["ok"], pl_ic1["errors"])
                ic_mods = " ".join(pl_ic1["nodes"]["ic"]["models"]).lower()
                self.assertIn("qwen3vl", ic_mods)
                self.assertIn("silence", ic_mods)
                ck_mp4_1 = pl_ic1["nodes"]["lb"]["cache_key"]
                # Overwrite draft.mp4 inside b_src -> cache_key MUST change
                ffmpeg_exe2 = BIN_DIR / "ffmpeg.exe"
                if ffmpeg_exe2.is_file():
                    subprocess.run(
                        [str(ffmpeg_exe2), "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=#ff0000:s=128x128:d=0.5:r=24", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(b_src / "draft.mp4")],
                        check=True,
                    )
                    pl_ic2 = compile_graph(g_reg_ic, reg, fast_preview=False)
                    self.assertNotEqual(pl_ic2["nodes"]["lb"]["cache_key"], ck_mp4_1)

                # 4. Auto target reset for 16:9 & tela.image seed=0 randomization
                auto_169, auto_errs, _ = resolve_regenerate_target(
                    {"size_mode": "custom", "target_size": "auto"},
                    bundle={"draft_size": "1344x768", "output_size": "2560x1440"},
                )
                self.assertEqual(auto_errs, [])
                self.assertEqual(auto_169, "2560x1440")
                img_seed_g = {
                    "schema": GRAPH_SCHEMA, "id": "img_seed0", "revision": 1,
                    "nodes": {"im": {"type": "tela.image", "version": 1, "xy": [0, 0], "params": {"seed": "0"}, "inputs": {}}},
                    "targets": ["im"],
                }
                resolved_img_g = _resolve_random_seeds_in_graph(img_seed_g)
                self.assertNotIn(resolved_img_g["nodes"]["im"]["params"]["seed"], ("0", "-1"))

                # 5. media.frame_extract position="last" extracts exact true last frame (not an earlier -0.1s frame)
                if ffmpeg_exe2.is_file():
                    two_tone = troot / "two_tone.mp4"
                    subprocess.run(
                        [
                            str(ffmpeg_exe2), "-nostdin", "-v", "error", "-y",
                            "-f", "lavfi", "-i", "color=c=#ff0000:s=64x64:d=0.4:r=10",
                            "-f", "lavfi", "-i", "color=c=#00ff00:s=64x64:d=0.1:r=10",
                            "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0",
                            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(two_tone),
                        ],
                        check=True,
                    )
                    s_tt, s_tt_doc = create_session(title="True Last Frame", slug="tlf")
                    g_tt = {
                        "schema": GRAPH_SCHEMA, "id": "tt_g", "revision": 1,
                        "nodes": {
                            "v": {"type": "input.load_video", "version": 1, "xy": [0, 0], "params": {"file": str(two_tone)}, "inputs": {}},
                            "fx": {"type": "media.frame_extract", "version": 1, "xy": [260, 0], "params": {"position": "last"}, "inputs": {"video": "v.video"}},
                        },
                        "targets": ["fx"],
                    }
                    r_tt = FlowExecutor(registry=reg, store=FlowStore()).execute_graph(session_dir=s_tt, session_id=s_tt_doc["session_id"], graph=g_tt, targets=["fx"])
                    self.assertEqual(r_tt["status"], "completed", r_tt.get("error"))
                    last_png = Path(r_tt["nodes"]["fx"]["outputs"]["image"]["path"])
                    px = subprocess.check_output([str(ffmpeg_exe2), "-nostdin", "-v", "error", "-i", str(last_png), "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"])
                    r_ch, g_ch, b_ch = px[0], px[1], px[2]
                    self.assertGreater(g_ch, r_ch + 100, f"Expected green final frame, got RGB=({r_ch},{g_ch},{b_ch})")

                # 6. Cross-session cached media.export subfolder materialization (sanitize_slug import)
                g_exp_sub = {
                    "schema": GRAPH_SCHEMA, "id": "exp_sub_cache", "revision": 1,
                    "nodes": {
                        "v": {"type": "input.load_video", "version": 1, "xy": [0, 0], "params": {"file": str(smp_mp4)}, "inputs": {}},
                        "e": {"type": "media.export", "version": 1, "xy": [260, 0], "params": {"subfolder": "final_takes", "filename": "sub_clip"}, "inputs": {"video": "v.video"}},
                    },
                    "targets": ["e"],
                }
                s_e1, s_e1_doc = create_session(title="Export Cache 1", slug="ec1")
                s_e2, s_e2_doc = create_session(title="Export Cache 2", slug="ec2")
                exec_exp = FlowExecutor(registry=reg, store=FlowStore())
                re1 = exec_exp.execute_graph(session_dir=s_e1, session_id=s_e1_doc["session_id"], graph=g_exp_sub, targets=["e"])
                self.assertEqual(re1["status"], "completed", re1.get("error"))
                re2 = exec_exp.execute_graph(session_dir=s_e2, session_id=s_e2_doc["session_id"], graph=g_exp_sub, targets=["e"])
                self.assertEqual(re2["status"], "completed", re2.get("error"))
                self.assertEqual(re2["nodes"]["e"]["status"], "cached")
                self.assertEqual(re2["nodes"]["e"].get("reused_from"), re1["id"])
                re2_path = Path(re2["nodes"]["e"]["outputs"]["video"]["path"])
                self.assertTrue(re2_path.is_file())
                self.assertEqual(re2_path.parent.name, "final_takes")
                self.assertTrue(re2_path.resolve().is_relative_to((s_e2 / "outputs").resolve()))

                # 7. Spark Tau CLI+pack bounds (-0.5/0.0 fail, -1.0 auto ok); aspect-only 16:9 auto reset; missing pending/missing-file adapters fail
                from tela_flow.tela_cli_builder import collect_subsystem_features_and_validate

                for bad_tau in (-0.5, 0.0):
                    _, _, tau_errs = collect_subsystem_features_and_validate(
                        is_image=False, ckpt_prec="int8", use_x2_runner=False, has_cnet=False,
                        engine_cfg={"spark_tau": bad_tau}, sampler_cfg=None, adapters=None, inpaint=None, expert=None, has_other_loras=False,
                    )
                    self.assertTrue(any("Spark Tau" in e for e in tau_errs), f"Expected error for spark_tau={bad_tau}")
                _, _, ok_tau_errs = collect_subsystem_features_and_validate(
                    is_image=False, ckpt_prec="int8", use_x2_runner=False, has_cnet=False,
                    engine_cfg={"spark_tau": -1.0}, sampler_cfg=None, adapters=None, inpaint=None, expert=None, has_other_loras=False,
                )
                self.assertEqual(ok_tau_errs, [])

                g_tau_bad = {
                    "schema": GRAPH_SCHEMA, "id": "tau_neg", "revision": 1,
                    "nodes": {
                        "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "ok"}, "inputs": {}},
                        "ec": {"type": "tela.engine_config", "version": 1, "xy": [0, 180], "params": {"spark_tau": -0.5}, "inputs": {}},
                        "tv": {"type": "tela.video", "version": 1, "xy": [280, 0], "params": {}, "inputs": {"prompt": "p.text", "engine_cfg": "ec.engine_cfg"}},
                    },
                    "targets": ["tv"],
                }
                self.assertFalse(compile_graph(g_tau_bad, reg, fast_preview=True)["ok"])
                auto_aspect_169, _, _ = resolve_regenerate_target(
                    {"size_mode": "custom", "target_size": "auto"},
                    bundle={"aspect": "16:9"},
                )
                self.assertEqual(auto_aspect_169, "2560x1440")
                ad_spec = reg.get_node("tela.adapters")
                with tempfile.TemporaryDirectory() as td_ad:
                    class _DummyCtx:
                        plan_node = {"compiled": {"effective": {"ref_mask_pending": True, "refmod_pending_count": 0}}}
                    with self.assertRaises(FileNotFoundError):
                        ad_spec.execute({}, {}, _DummyCtx())
                    class _DummyCtxRm:
                        plan_node = {"compiled": {"effective": {"ref_mask_pending": False, "refmod_pending_count": 1}}}
                    with self.assertRaises(FileNotFoundError):
                        ad_spec.execute({}, {"refmod": []}, _DummyCtxRm())
                    class _DummyCtxRmFile:
                        plan_node = {"compiled": {"effective": {"ref_mask_pending": False, "refmod_pending_count": 0}}}
                    with self.assertRaises(FileNotFoundError):
                        ad_spec.execute({}, {"refmod": [{"path": str(Path(td_ad) / "missing_refmod.safetensors")}]}, _DummyCtxRmFile())

                # 8. Canvas JS drag/resize return-to-origin preserves full 60-item undoStack & redoStack
                import shutil
                node_bin = shutil.which("node")
                if node_bin:
                    import re as _re
                    canvas_js_path = (ROOT / "tela_flow" / "static" / "canvas.js").read_text(encoding="utf-8")
                    # Strip browser module imports and test real FlowCanvas class via Node
                    js_body = _re.sub(r'import\s*\{[\s\S]*?\}\s*from\s*["\'][^"\']+["\'];?', "", canvas_js_path)
                    js_body = js_body.replace("export class FlowCanvas", "class FlowCanvas")
                    node_probe = (
                        "const assert = require('assert');\n"
                        "const winHandlers = {};\n"
                        "global.window = { addEventListener: (ev, fn) => { winHandlers[ev] = fn; } };\n"
                        "global.document = { createElementNS: () => ({ setAttribute: () => {}, appendChild: () => {}, replaceChildren: () => {}, querySelector: () => null }) };\n"
                        "global.CSS = { escape: (x) => String(x) };\n"
                        "global.requestAnimationFrame = (fn) => {};\n"
                        "const renderNodeCard = () => ({});\n"
                        + js_body +
                        "\nconst mkEl = () => ({ addEventListener: () => {}, querySelector: () => null, querySelectorAll: () => [], replaceChildren: () => {}, classList: { add: () => {}, remove: () => {}, toggle: () => {} }, style: {}, getBoundingClientRect: () => ({ left: 0, top: 0, width: 800, height: 600 }) });\n"
                        "let changes = 0;\n"
                        "const c = new FlowCanvas({ wrapEl: mkEl(), stageEl: mkEl(), svgEl: mkEl(), nodesEl: mkEl(), callbacks: { onGraphChanged: () => { changes += 1; } } });\n"
                        "c.graph = { nodes: { n1: { xy: [100, 100], size: [300, 220], params: {}, inputs: {} } } };\n"
                        "c.undoStack = Array.from({ length: 60 }, (_, i) => String(i));\n"
                        "c.redoStack = ['future'];\n"
                        "// Drag +10 then back to 0: must leave undoStack=60 and redoStack=['future'] untouched\n"
                        "c._dragNode = { nodeId: 'n1', startX: 0, startY: 0, origX: 100, origY: 100, preDragJson: JSON.stringify(c.graph) };\n"
                        "winHandlers.pointermove({ clientX: 10, clientY: 0 });\n"
                        "winHandlers.pointermove({ clientX: 0, clientY: 0 });\n"
                        "winHandlers.pointerup({});\n"
                        "assert.strictEqual(changes, 0);\n"
                        "assert.strictEqual(c.undoStack.length, 60);\n"
                        "assert.deepStrictEqual(c.redoStack, ['future']);\n"
                        "// Resize +20 then back to 0: must also leave both stacks untouched\n"
                        "c._resizeDrag = { nodeId: 'n1', startX: 0, startY: 0, origW: 300, origH: 220, preDragJson: JSON.stringify(c.graph) };\n"
                        "winHandlers.pointermove({ clientX: 20, clientY: 0 });\n"
                        "winHandlers.pointermove({ clientX: 0, clientY: 0 });\n"
                        "winHandlers.pointerup({});\n"
                        "assert.strictEqual(changes, 0);\n"
                        "assert.strictEqual(c.undoStack.length, 60);\n"
                        "assert.deepStrictEqual(c.redoStack, ['future']);\n"
                        "// Genuine drag +20 commits snapshot once & clears redoStack\n"
                        "c._dragNode = { nodeId: 'n1', startX: 0, startY: 0, origX: 100, origY: 100, preDragJson: JSON.stringify(c.graph) };\n"
                        "winHandlers.pointermove({ clientX: 20, clientY: 0 });\n"
                        "winHandlers.pointerup({});\n"
                        "assert.strictEqual(changes, 1);\n"
                        "assert.strictEqual(c.undoStack.length, 60);\n"
                        "assert.deepStrictEqual(c.redoStack, []);\n"
                    )
                    res_node = subprocess.run([node_bin, "-"], input=node_probe, capture_output=True, text=True, encoding="utf-8")
                    self.assertEqual(res_node.returncode, 0, res_node.stderr or res_node.stdout)

    def test_video_prompt_only_and_controlnet_cli(self):
        """Verify input.videos supports :prompt, updates cache keys, and emits clean CLI flags."""
        from types import SimpleNamespace
        from tela_flow.compiler import compile_graph
        from tela_flow.packs.tela_native.pack import _execute_native

        reg = FlowRegistry()
        vid_spec = reg.get_node("input.videos")
        files_w = next(w for w in vid_spec.widgets if w.name == "files")
        self.assertTrue(files_w.allow_prompt_only)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            guide = root / "blocking.mp4"
            guide.write_bytes(b"mp4-stub")
            cnet_media = root / "depth.mp4"
            cnet_media.write_bytes(b"depth-stub")
            cnet_model = root / "union2.safetensors"
            cnet_model.write_bytes(b"cnet-stub")

            def _make_graph(po: bool, with_cnet: bool = False):
                nodes = {
                    "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "Walk"}, "inputs": {}},
                    "v": {"type": "input.videos", "version": 1, "xy": [0, 140], "params": {"files": [{"abs_path": str(guide), "name": guide.name, "prompt_only": po}]}, "inputs": {}},
                    "sc": {"type": "tela.sampler_config", "version": 1, "xy": [180, 260], "params": {"audio_mode": "forced"}, "inputs": {}},
                    "t": {"type": "tela.video", "version": 1, "xy": [380, 100], "params": {"size_mode": "custom", "custom_size": "1344x576"}, "inputs": {"prompt": "p.text", "videos": "v.videos", "sampler_cfg": "sc.sampler_cfg"}},
                }
                if with_cnet:
                    nodes["t"]["inputs"]["control"] = "cn.control"
                return {"schema": GRAPH_SCHEMA, "id": "vid_po", "revision": 1, "nodes": nodes, "targets": ["t"]}

            with patch("tela_flow.packs.core_inputs.pack.resolve_media_items") as rmi:
                def _fake_resolve(raw_items, *_a, **_kw):
                    return [
                        {"abs_path": str(guide), "name": guide.name, "sha256": "deadbeef", "bytes": 8, "prompt_only": bool(it.get("prompt_only"))}
                        for it in raw_items
                    ], []

                rmi.side_effect = _fake_resolve
                p_po = compile_graph(_make_graph(True), reg, fast_preview=True)
                p_full = compile_graph(_make_graph(False), reg, fast_preview=True)

            self.assertTrue(p_po["ok"], p_po["errors"])
            self.assertTrue(p_full["ok"], p_full["errors"])
            self.assertNotEqual(p_po["nodes"]["t"]["cache_key"], p_full["nodes"]["t"]["cache_key"])
            self.assertEqual(p_po["nodes"]["t"]["compiled"]["effective"]["video_prompt_only"], [True])
            self.assertEqual(p_po["nodes"]["t"]["compiled"]["effective"]["vae_enc_quant"], "auto")
            self.assertEqual(p_full["nodes"]["t"]["compiled"]["effective"]["vae_enc_quant"], "fp16")
            self.assertTrue(any(f.get("id") == "video_prompt_only" for f in p_po["nodes"]["t"]["compiled"]["features"]))

            # Verify _execute_native CLI with :prompt video + ControlNet
            out_dir = root / "out"
            art_dir = root / "art"
            tmp_dir = root / "tmp"
            for d in (out_dir, art_dir, tmp_dir):
                d.mkdir()
            recorded_cmds = []

            def _fake_run(cmd, env=None, cwd=None):
                out_p = Path(cmd[cmd.index("-o") + 1])
                out_p.write_bytes(b"rendered-mp4")
                recorded_cmds.append(cmd)
                return 0, []

            ctx = SimpleNamespace(
                plan_node={"cache_key": "0123456789abcdef", "compiled": p_po["nodes"]["t"]["compiled"]},
                node_id="t",
                outputs_dir=out_dir,
                artifacts_dir=art_dir,
                temp_dir=tmp_dir,
                artifacts=art_dir,
                gpu_device=0,
                use_thermal=False,
                thermal_env={},
                make_env=lambda extra=None: dict(extra or {}),
                run_subprocess=_fake_run,
            )
            eff_cnet = dict(p_po["nodes"]["t"]["compiled"]["effective"])
            eff_cnet["vae_enc_quant"] = "fp16"
            ctx.plan_node["compiled"] = {**p_po["nodes"]["t"]["compiled"], "effective": eff_cnet}
            _execute_native(
                {},
                {
                    "prompt": {"text": "Walk"},
                    "videos": [{"abs_path": str(guide), "prompt_only": True}],
                    "sampler_cfg": {"audio_mode": "forced"},
                    "control": {"model_path": str(cnet_model), "media_path": str(cnet_media), "strength": 0.75, "start": 0.0, "end": 0.45},
                },
                ctx,
            )
            self.assertEqual(len(recorded_cmds), 1)
            cmd = recorded_cmds[0]
            self.assertIn(f"{guide}:prompt", cmd)
            self.assertEqual(cmd[cmd.index("--audio") + 1], "generate")
            self.assertEqual(cmd[cmd.index("--window-frames") + 1], "0")
            self.assertIn("vae-video-enc=fp16", cmd)

    def test_previz_025mp_and_quarter_guide_scaling(self):
        from types import SimpleNamespace
        from tela_flow.compiler import compile_graph
        from tela_flow.pack_helpers import resolve_ref_image_spec_flow
        from tela_flow.packs.tela_native.pack import _execute_native

        reg = FlowRegistry()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ref_png = root / "hero.png"
            ref_png.write_bytes(b"png-stub")
            spec, meta = resolve_ref_image_spec_flow(str(ref_png), "previz_0_25mp", 4)
            self.assertEqual(spec, f"{ref_png}:0.25mp")
            self.assertEqual(meta["effective_mp"], 0.25)

            guide = root / "previz.mp4"
            po_vid = root / "po.mp4"
            _make_sample_mp4(guide)
            po_vid.write_bytes(guide.read_bytes())

            def _make_q4_graph(scale_mode: str):
                return {
                    "schema": GRAPH_SCHEMA,
                    "id": f"q4_{scale_mode}",
                    "revision": 1,
                    "nodes": {
                        "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "Chase"}, "inputs": {}},
                        "v": {"type": "input.videos", "version": 1, "xy": [0, 140], "params": {
                            "files": [
                                {"abs_path": str(guide), "name": guide.name, "prompt_only": False},
                                {"abs_path": str(po_vid), "name": po_vid.name, "prompt_only": True},
                            ]
                        }, "inputs": {}},
                        "t": {"type": "tela.video", "version": 1, "xy": [380, 100], "params": {
                            "size_mode": "custom",
                            "custom_size": "1344x576",
                            "steps": 6,
                            "ref_video_scale": scale_mode,
                            "use_video_audio": False,
                        }, "inputs": {"prompt": "p.text", "videos": "v.videos"}},
                    },
                    "targets": ["t"],
                }

            with patch("tela_flow.packs.core_inputs.pack.resolve_media_items") as rmi:
                def _fake_resolve(raw_items, *_a, **_kw):
                    return [
                        {"abs_path": it["abs_path"], "name": it["name"], "sha256": "abc123", "bytes": 100, "prompt_only": bool(it.get("prompt_only"))}
                        for it in raw_items
                    ], []

                rmi.side_effect = _fake_resolve
                p_q4 = compile_graph(_make_q4_graph("quarter_guide"), reg, fast_preview=True)
                p_auto = compile_graph(_make_q4_graph("auto"), reg, fast_preview=True)

            self.assertTrue(p_q4["ok"], p_q4["errors"])
            self.assertTrue(p_auto["ok"], p_auto["errors"])
            self.assertNotEqual(p_q4["nodes"]["t"]["cache_key"], p_auto["nodes"]["t"]["cache_key"])
            self.assertEqual(p_q4["nodes"]["t"]["compiled"]["effective"]["ref_video_guide_size"], "336x144")
            self.assertEqual(p_q4["nodes"]["t"]["compiled"]["effective"]["ref_video_guide_mp"], "0.046142578125mp")
            self.assertTrue(any(f.get("id") == "video_guide" for f in p_q4["nodes"]["t"]["compiled"]["features"]))

            out_dir, art_dir, tmp_dir = root / "out", root / "art", root / "tmp"
            for d in (out_dir, art_dir, tmp_dir):
                d.mkdir()
            recorded_cmds = []

            def _fake_run(cmd, env=None, cwd=None):
                out_p = Path(cmd[cmd.index("-o") + 1])
                out_p.write_bytes(b"rendered-mp4")
                recorded_cmds.append(cmd)
                return 0, []

            ctx = SimpleNamespace(
                plan_node={"cache_key": "0123456789abcdef", "compiled": p_q4["nodes"]["t"]["compiled"]},
                node_id="t",
                outputs_dir=out_dir,
                artifacts_dir=art_dir,
                temp_dir=tmp_dir,
                artifacts=art_dir,
                gpu_device=0,
                use_thermal=False,
                thermal_env={},
                make_env=lambda extra=None: dict(extra or {}),
                run_subprocess=_fake_run,
            )
            _execute_native(
                {},
                {
                    "prompt": {"text": "Chase"},
                    "videos": [
                        {"abs_path": str(guide), "prompt_only": False},
                        {"abs_path": str(po_vid), "prompt_only": True},
                    ],
                },
                ctx,
            )
            self.assertEqual(len(recorded_cmds), 1)
            cmd = recorded_cmds[0]
            ref_args = [cmd[i + 1] for i in range(len(cmd) - 1) if cmd[i] == "--ref"]
            self.assertEqual(len(ref_args), 2)
            self.assertTrue(ref_args[0].endswith(":0.046142578125mp"))
            scaled_mp4 = Path(ref_args[0].rsplit(":", 1)[0])
            self.assertTrue(scaled_mp4.is_file())
            ffprobe = BIN_DIR / "ffprobe.exe"
            probe = json.loads(subprocess.check_output(
                [str(ffprobe), "-v", "error", "-show_streams", "-of", "json", str(scaled_mp4)],
                text=True,
            ))
            vstreams = [s for s in probe.get("streams", []) if s.get("codec_type") == "video"]
            astreams = [s for s in probe.get("streams", []) if s.get("codec_type") == "audio"]
            self.assertEqual(len(vstreams), 1)
            self.assertEqual((vstreams[0]["width"], vstreams[0]["height"]), (336, 144))
            self.assertEqual(len(astreams), 0)
            self.assertTrue(ref_args[1].endswith(":prompt"))
            self.assertIn(f"_{po_vid.stem}_", ref_args[1])

    def test_h3_tessera_refine_compile(self):
        """Verify compilation, 1/2-stage help/chips, knots override, hero_mask wiring, and validation."""
        from types import SimpleNamespace
        from tela_flow.packs.h3_regenerate.pack import _execute_tessera

        reg = FlowRegistry()
        spec = reg.get_node("h3.tessera_refine")
        self.assertEqual(spec.type_id, "h3.tessera_refine")
        w_map = {w.name: w for w in spec.widgets}
        self.assertEqual(w_map["recipe"].default, "tessera_lms_hq6")
        self.assertEqual(w_map["seam_overlap"].default, 96)
        self.assertIn("vae_decode", w_map)
        self.assertIn("1 ступень", w_map["recipe"].help)
        self.assertIn("2 ступени", w_map["recipe"].help)
        self.assertIn("knots", w_map)
        self.assertTrue(bool(w_map["knots"].help))
        self.assertIn("prompt_mode", w_map)
        self.assertEqual(w_map["prompt_mode"].default, "auto")
        self.assertTrue(bool(w_map["prompt_mode"].help))
        self.assertIn("tile_ref_filter", w_map)
        self.assertEqual(w_map["tile_ref_filter"].default, "auto")
        self.assertIn("input_grain", w_map)
        self.assertEqual(w_map["input_grain"].default, 0)
        self.assertIn("guide_soften", w_map)
        self.assertEqual(w_map["guide_soften"].default, 0.0)

        # Check promoted RelayVSR / SeedVR2 defaults
        relay_w = {w.name: w for w in reg.get_node("upscale.relayvsr").widgets}
        self.assertEqual(relay_w["budget"].default, "18gb")
        self.assertEqual(relay_w["gpu_limit"].default, 80)

        for recipe in ("tessera_lms_hq6", "tessera_lms", "taomate_refvsr", "tessera_split", "regen_std_nosharp", "turbo8_nosharp"):
            g = {
                "schema": GRAPH_SCHEMA,
                "id": f"tess_{recipe}",
                "revision": 1,
                "nodes": {
                    "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "Riviera chase"}, "inputs": {}},
                    "d": {"type": "h3.draft", "version": 1, "xy": [180, 0], "params": {"aspect": "21:9", "seed": "24107"}, "inputs": {"prompt": "p.text"}},
                    "t": {
                        "type": "h3.tessera_refine",
                        "version": 1,
                        "xy": [420, 0],
                        "params": {"recipe": recipe},
                        "inputs": {"bundle": "d.bundle"},
                    },
                },
                "targets": ["t"],
            }
            pl = compile_graph(g, reg, fast_preview=True)
            self.assertTrue(pl["ok"], f"{recipe} compile failed: {pl['errors']}")
            node_pl = pl["nodes"]["t"]
            feats = {f["id"]: f for f in node_pl["compiled"]["features"]}
            if recipe == "taomate_refvsr":
                self.assertEqual(feats["tile_plan"]["label"], "1×1 (RefVSR #452)")
            else:
                self.assertEqual(feats["tile_plan"]["label"], "3×2 (6t, 1024×672)")
            self.assertEqual(feats["hero"]["state"], "off")
            self.assertIn("tile_ref_filter", feats)
            self.assertEqual(feats["tile_ref_filter"]["state"], "off")  # no image refs wired yet
            self.assertEqual(node_pl["compiled"]["effective"]["recipe"], recipe)
            warns = node_pl.get("warnings", [])
            if recipe == "tessera_split":
                self.assertTrue(feats["recipe"]["label"].startswith("2 ст."), feats["recipe"])
                self.assertTrue(any("σ=1.0" in w for w in warns), warns)
            else:
                self.assertTrue(feats["recipe"]["label"].startswith("1 ст."), feats["recipe"])
                self.assertFalse(any("σ=1.0" in w for w in warns), warns)

        # Custom knots starting < 1.0 keep 2-stage split AND preserve shared noise (no σ=1.0 warning)
        g_knots = {
            "schema": GRAPH_SCHEMA,
            "id": "tess_split_custom_knots",
            "revision": 1,
            "nodes": {
                "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "Riviera chase"}, "inputs": {}},
                "d": {"type": "h3.draft", "version": 1, "xy": [180, 0], "params": {"aspect": "21:9", "seed": "24107"}, "inputs": {"prompt": "p.text"}},
                "t": {
                    "type": "h3.tessera_refine",
                    "version": 1,
                    "xy": [420, 0],
                    "params": {"recipe": "tessera_split", "knots": "0.85,0.65,0.4,0.0"},
                    "inputs": {"bundle": "d.bundle"},
                },
            },
            "targets": ["t"],
        }
        pl_knots = compile_graph(g_knots, reg, fast_preview=True)
        self.assertTrue(pl_knots["ok"], pl_knots["errors"])
        node_k = pl_knots["nodes"]["t"]
        feats_k = {f["id"]: f for f in node_k["compiled"]["features"]}
        self.assertTrue(feats_k["recipe"]["label"].startswith("2 ст."), feats_k["recipe"])
        self.assertEqual(node_k["compiled"]["effective"]["knots"], "0.85,0.65,0.4,0.0")
        self.assertFalse(any("σ=1.0" in w for w in node_k.get("warnings", [])), node_k.get("warnings"))

        # Invalid non-decreasing knots rejected
        g_bad_knots = json.loads(json.dumps(g_knots))
        g_bad_knots["id"] = "tess_bad_knots"
        g_bad_knots["nodes"]["t"]["params"]["knots"] = "0.2,0.8,0.0"
        pl_bad_k = compile_graph(g_bad_knots, reg, fast_preview=True)
        self.assertFalse(pl_bad_k["ok"])
        self.assertTrue(any("knots" in e.lower() or "decrease" in e.lower() for e in pl_bad_k["errors"]), pl_bad_k["errors"])

        # Mocked _execute_tessera forwards --knots into h3_tessera_refine.py CLI argv
        tmp_base = r"V:\Tela_Cache\tmp" if Path(r"V:\Tela_Cache\tmp").is_dir() else None
        with tempfile.TemporaryDirectory(prefix="tf-tess-exec-", dir=tmp_base) as tmp:
            root = Path(tmp)
            bdir = root / "b.regenerate"
            bdir.mkdir()
            draft_mp4 = bdir / "draft.mp4"
            latent_sf = bdir / "draft.safetensors"
            prompt_txt = bdir / "prompt.txt"
            draft_mp4.write_bytes(b"mp4-stub")
            latent_sf.write_bytes(b"sf-stub")
            prompt_txt.write_text("Riviera chase", encoding="utf-8")
            out_dir = root / "out"
            out_dir.mkdir()
            recorded_cmds = []

            def _fake_run(cmd, env=None, cwd=None, on_line=None):
                recorded_cmds.append([str(x) for x in cmd])
                out_p = Path(cmd[cmd.index("--output") + 1])
                out_p.write_bytes(b"refined-mp4-stub")
                return 0, []

            ctx = SimpleNamespace(
                plan_node={"cache_key": "0123456789abcdef", "compiled": node_k["compiled"]},
                node_id="t",
                outputs_dir=out_dir,
                gpu_device=0,
                use_thermal=False,
                thermal_env={},
                make_env=lambda extra=None: dict(extra or {}),
                run_subprocess=_fake_run,
                progress=lambda *_a, **_kw: None,
            )
            bundle_in = {
                "bundle_path": str(bdir),
                "draft_mp4": str(draft_mp4),
                "latent_path": str(latent_sf),
                "prompt_file": str(prompt_txt),
                "refs": [],
                "draft_size": "1344x576",
                "output_size": "2688x1152",
            }
            exec_res = _execute_tessera(g_knots["nodes"]["t"]["params"], {"bundle": bundle_in}, ctx)
            self.assertEqual(len(recorded_cmds), 1)
            argv = recorded_cmds[0]
            self.assertIn("--knots", argv)
            self.assertEqual(argv[argv.index("--knots") + 1], "0.85,0.65,0.4,0.0")
            self.assertIn("--prompt-mode", argv)
            self.assertEqual(argv[argv.index("--prompt-mode") + 1], "auto")
            self.assertIn("--tile-ref-filter", argv)
            self.assertEqual(argv[argv.index("--tile-ref-filter") + 1], "auto")
            self.assertIn("--vae-decode", argv)
            self.assertTrue(Path(exec_res["outputs"]["video"]["path"]).is_file())

            # ExecutionContext.make_env defaults to TELA_VRAM_BUDGET=18gb and TELA_GPU_LIMIT=80
            from tela_flow.executor import ExecutionContext
            import threading
            fake_rec = SimpleNamespace(child_env=lambda _nid: {})
            ectx = ExecutionContext(
                executor=None, session_dir=root, session_id="s", node_id="t",
                plan_node={}, recorder=fake_rec, thermal_env={}, cancel_event=threading.Event(),
            )
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("TELA_VRAM_BUDGET", None)
                os.environ.pop("TELA_GPU_LIMIT", None)
                menv = ectx.make_env()
            self.assertEqual(menv["TELA_VRAM_BUDGET"], "18gb")
            self.assertEqual(menv["TELA_GPU_LIMIT"], "80")

        # Optional hero_mask input wiring
        with tempfile.TemporaryDirectory(dir=tmp_base) as tmp:
            mask_png = Path(tmp) / "mask.png"
            mask_png.write_bytes(b"png-mask-stub")
            g_hero = {
                "schema": GRAPH_SCHEMA,
                "id": "tess_hero",
                "revision": 1,
                "nodes": {
                    "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "Riviera chase"}, "inputs": {}},
                    "d": {"type": "h3.draft", "version": 1, "xy": [180, 0], "params": {"aspect": "21:9", "seed": "24107"}, "inputs": {"prompt": "p.text"}},
                    "m": {"type": "input.image", "version": 1, "xy": [180, 220], "params": {"file": str(mask_png)}, "inputs": {}},
                    "t": {
                        "type": "h3.tessera_refine",
                        "version": 1,
                        "xy": [420, 0],
                        "params": {"recipe": "tessera_lms"},
                        "inputs": {"bundle": "d.bundle", "hero_mask": "m.image"},
                    },
                },
                "targets": ["t"],
            }
            pl_hero = compile_graph(g_hero, reg, fast_preview=True, runtime_ctx={"restrict_media_roots": False})
            self.assertTrue(pl_hero["ok"], pl_hero["errors"])
            feats_h = {f["id"]: f for f in pl_hero["nodes"]["t"]["compiled"]["features"]}
            self.assertEqual(feats_h["hero"]["state"], "on")

            # Verify tile_ref_filter feature flips ON with refs + VLM runtime and OFF when explicitly disabled
            ref_png = Path(tmp) / "ref.png"
            ref_png.write_bytes(b"png-ref-stub")
            g_refs = {
                "schema": GRAPH_SCHEMA,
                "id": "tess_refs_filter",
                "revision": 1,
                "nodes": {
                    "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "Riviera chase"}, "inputs": {}},
                    "r": {"type": "input.references", "version": 1, "xy": [0, 180], "params": {"files": [str(ref_png)]}, "inputs": {}},
                    "d": {"type": "h3.draft", "version": 1, "xy": [180, 0], "params": {"aspect": "21:9", "seed": "24107"}, "inputs": {"prompt": "p.text", "references": "r.images"}},
                    "t": {"type": "h3.tessera_refine", "version": 1, "xy": [420, 0], "params": {"recipe": "tessera_lms_hq6"}, "inputs": {"bundle": "d.bundle"}},
                },
                "targets": ["t"],
            }
            with patch("tools.h3_tessera_refine._has_vlm_grounding_runtime", return_value=True):
                pl_on = compile_graph(g_refs, reg, fast_preview=True, runtime_ctx={"restrict_media_roots": False})
            self.assertTrue(pl_on["ok"], pl_on["errors"])
            self.assertEqual({f["id"]: f for f in pl_on["nodes"]["t"]["compiled"]["features"]}["tile_ref_filter"]["state"], "on")
            self.assertFalse(any("Риск дубликатов" in w for w in pl_on["nodes"]["t"]["warnings"]))
            g_refs_off = json.loads(json.dumps(g_refs))
            g_refs_off["id"] = "tess_refs_filter_off"
            g_refs_off["nodes"]["t"]["params"]["tile_ref_filter"] = "off"
            with patch("tools.h3_tessera_refine._has_vlm_grounding_runtime", return_value=True):
                pl_off = compile_graph(g_refs_off, reg, fast_preview=True, runtime_ctx={"restrict_media_roots": False})
            self.assertTrue(pl_off["ok"], pl_off["errors"])
            self.assertEqual({f["id"]: f for f in pl_off["nodes"]["t"]["compiled"]["features"]}["tile_ref_filter"]["state"], "off")
            self.assertTrue(any("Риск дубликатов" in w for w in pl_off["nodes"]["t"]["warnings"]))

        # Reject unaligned context_border (48) and invalid hero_rect ("100,100,50,50")
        g_bad_border = {
            "schema": GRAPH_SCHEMA,
            "id": "tess_bad_border",
            "revision": 1,
            "nodes": {
                "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "x"}, "inputs": {}},
                "d": {"type": "h3.draft", "version": 1, "xy": [180, 0], "params": {"aspect": "21:9", "seed": "1"}, "inputs": {"prompt": "p.text"}},
                "t": {
                    "type": "h3.tessera_refine",
                    "version": 1,
                    "xy": [420, 0],
                    "params": {"context_border": 48},
                    "inputs": {"bundle": "d.bundle"},
                },
            },
            "targets": ["t"],
        }
        pl_bad_b = compile_graph(g_bad_border, reg, fast_preview=True)
        self.assertFalse(pl_bad_b["ok"])
        self.assertTrue(any("32" in e or "border" in e.lower() for e in pl_bad_b["errors"]), pl_bad_b["errors"])

        g_bad_hero = {
            "schema": GRAPH_SCHEMA,
            "id": "tess_bad_hero",
            "revision": 1,
            "nodes": {
                "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "x"}, "inputs": {}},
                "d": {"type": "h3.draft", "version": 1, "xy": [180, 0], "params": {"aspect": "21:9", "seed": "1"}, "inputs": {"prompt": "p.text"}},
                "t": {
                    "type": "h3.tessera_refine",
                    "version": 1,
                    "xy": [420, 0],
                    "params": {"hero_rect": "100,100,50,50"},
                    "inputs": {"bundle": "d.bundle"},
                },
            },
            "targets": ["t"],
        }
        pl_bad_h = compile_graph(g_bad_hero, reg, fast_preview=True)
        self.assertFalse(pl_bad_h["ok"])
        self.assertTrue(any("hero_rect" in e for e in pl_bad_h["errors"]), pl_bad_h["errors"])

        g_bad_soft = {
            "schema": GRAPH_SCHEMA,
            "id": "tess_bad_soft",
            "revision": 1,
            "nodes": {
                "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "x"}, "inputs": {}},
                "d": {"type": "h3.draft", "version": 1, "xy": [180, 0], "params": {"aspect": "21:9", "seed": "1"}, "inputs": {"prompt": "p.text"}},
                "t": {
                    "type": "h3.tessera_refine",
                    "version": 1,
                    "xy": [420, 0],
                    "params": {"guide_soften": 1.5},
                    "inputs": {"bundle": "d.bundle"},
                },
            },
            "targets": ["t"],
        }
        pl_bad_s = compile_graph(g_bad_soft, reg, fast_preview=True)
        self.assertFalse(pl_bad_s["ok"])
        self.assertTrue(any("guide_soften" in e for e in pl_bad_s["errors"]), pl_bad_s["errors"])

    def test_audio_mask_sampler_config_and_cli_flags(self):
        from tela_flow.contracts import GRAPH_SCHEMA
        from tela_flow.registry import FlowRegistry
        from tela_flow.tela_cli_builder import append_subsystem_cli_flags

        reg = FlowRegistry()
        g_ok = {
            "schema": GRAPH_SCHEMA,
            "id": "am_ok",
            "revision": 1,
            "nodes": {
                "sc": {
                    "type": "tela.sampler_config",
                    "version": 1,
                    "xy": [0, 0],
                    "params": {"audio_mode": "forced", "audio_mask": "0.4s-1.0s, 2.2s-3.0s:invert"},
                    "inputs": {},
                }
            },
            "targets": ["sc"],
        }
        pl_ok = compile_graph(g_ok, reg, fast_preview=True)
        self.assertTrue(pl_ok["ok"], pl_ok["errors"])
        sc_eff = pl_ok["nodes"]["sc"]["effective"]
        self.assertEqual(sc_eff["audio_mask"], "0.4s-1.0s, 2.2s-3.0s:invert")
        cmd = ["tela", "render"]
        append_subsystem_cli_flags(
            cmd, is_image=False, has_cnet=False,
            engine_cfg=None, sampler_cfg=sc_eff, adapters=None, inpaint=None, expert=None, has_lora_none=False,
        )
        self.assertIn("--audio-mask", cmd)
        self.assertEqual(cmd[cmd.index("--audio-mask") + 1], "0.4s-1.0s, 2.2s-3.0s:invert")

        for label, bad_params in (
            ("not_forced", {"audio_mode": "generate", "audio_mask": "0.4s-1.0s"}),
            ("with_range", {"audio_mode": "forced", "audio_range": "0.1s-0.5s", "audio_mask": "0.6s-1.0s"}),
            ("bad_fmt", {"audio_mode": "forced", "audio_mask": "400-800"}),
        ):
            pl_bad = compile_graph(
                {
                    "schema": GRAPH_SCHEMA,
                    "id": f"am_{label}",
                    "revision": 1,
                    "nodes": {"sc": {"type": "tela.sampler_config", "version": 1, "xy": [0, 0], "params": bad_params, "inputs": {}}},
                    "targets": ["sc"],
                },
                reg,
                fast_preview=True,
            )
            self.assertFalse(pl_bad["ok"], f"{label} should fail")

    def test_h3_draft_lms_enhance_auto_stays_on_before_stage2_2k(self):
        reg = FlowRegistry()
        base_nodes = {
            "p": {"type": "input.prompt", "version": 1, "xy": [0, 0], "params": {"text": "Chase"}, "inputs": {}},
            "d": {"type": "h3.draft", "version": 1, "xy": [280, 0], "params": {}, "inputs": {"prompt": "p.text"}},
        }
        pl_standalone = compile_graph(
            {"schema": GRAPH_SCHEMA, "id": "lms_standalone", "revision": 1, "nodes": base_nodes, "targets": ["d"]},
            reg, fast_preview=True,
        )
        d_standalone = pl_standalone["nodes"]["d"]
        self.assertEqual(d_standalone["compiled"]["effective"]["lms_enhance_mode"], "auto")
        self.assertIs(d_standalone["compiled"]["effective"]["draft_lms_enhance"], True)
        self.assertTrue(any("LMS Enhance 1×" in w for w in d_standalone["warnings"]))

        g_tessera = {
            "schema": GRAPH_SCHEMA,
            "id": "lms_with_tessera",
            "revision": 1,
            "nodes": {
                **base_nodes,
                "t": {"type": "h3.tessera_refine", "version": 1, "xy": [580, 0], "params": {}, "inputs": {"bundle": "d.bundle"}},
            },
            "targets": ["t"],
        }
        pl_tessera = compile_graph(g_tessera, reg, fast_preview=True)
        d_tessera = pl_tessera["nodes"]["d"]
        self.assertIs(d_tessera["compiled"]["effective"]["draft_lms_enhance"], True)
        self.assertTrue(any("LMS Enhance 1×" in w for w in d_tessera["warnings"]))

        g_ic = {
            "schema": GRAPH_SCHEMA,
            "id": "lms_with_ic",
            "revision": 1,
            "nodes": {
                **base_nodes,
                "ic": {"type": "h3.regenerate_ic", "version": 1, "xy": [580, 0], "params": {}, "inputs": {"bundle": "d.bundle"}},
            },
            "targets": ["ic"],
        }
        pl_ic = compile_graph(g_ic, reg, fast_preview=True)
        self.assertIs(pl_ic["nodes"]["d"]["compiled"]["effective"]["draft_lms_enhance"], True)

        g_off = {
            "schema": GRAPH_SCHEMA,
            "id": "lms_off_tessera",
            "revision": 1,
            "nodes": {
                "p": base_nodes["p"],
                "d": {"type": "h3.draft", "version": 1, "xy": [280, 0], "params": {"lms_enhance": "off"}, "inputs": {"prompt": "p.text"}},
                "t": {"type": "h3.tessera_refine", "version": 1, "xy": [580, 0], "params": {}, "inputs": {"bundle": "d.bundle"}},
            },
            "targets": ["t"],
        }
        pl_off = compile_graph(g_off, reg, fast_preview=True)
        d_off = pl_off["nodes"]["d"]
        self.assertIs(d_off["compiled"]["effective"]["draft_lms_enhance"], False)
        self.assertNotEqual(d_tessera["cache_key"], d_off["cache_key"])

        upscaler_spec = reg.get_node("upscale.lms_restore")
        preset_widget = next(w for w in upscaler_spec.widgets if w.name == "preset")
        self.assertEqual(preset_widget.default, "ours_taomate_ref")


if __name__ == "__main__":
    unittest.main()
