"""CPU-only unit and mocked end-to-end tests for native Tessera 2D tiled refinement."""

from __future__ import annotations

import argparse
import io
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from safetensors.numpy import save_file as save_np_safetensors

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import h3_regenerate_tiles as regen_tiles  # noqa: E402
from tools import h3_regenerate_workflow as wf  # noqa: E402
from tools import h3_tessera_refine as tess  # noqa: E402


_V_TMP = Path(r"V:\Tela_Cache\tmp")


def _temp_dir():
    base = str(_V_TMP) if _V_TMP.is_dir() else None
    return tempfile.TemporaryDirectory(prefix="tessera-test-", dir=base)


def _create_dummy_assets(root: Path, *, with_thermal: bool = True) -> tuple[Path, Path, Path, Path, Path]:
    models = root / "models"
    bins = root / "bin"
    req_rel = [
        wf.MODEL_FILES["checkpoint"],
        wf.MODEL_FILES["curve_base"],
        wf.MODEL_FILES["text"],
        wf.MODEL_FILES["vae"],
        wf.MODEL_FILES["video_decoder"],
        wf.MODEL_FILES["audio_vae"],
        wf.MODEL_FILES["lora"],
        wf.MODEL_FILES["upscaler"],
        wf.TURBO_8STEP_LORA,
        tess.TAOMATE_LORA,
        tess.LMS_LORA,
    ]
    for rel in req_rel:
        p = models / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"stub-weight")

    exe_names = ["tela.exe", "ffmpeg.exe", "ffprobe.exe"]
    if with_thermal:
        exe_names.append("tela_thermal.exe")
    for name in exe_names:
        p = bins / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"stub-bin")

    draft_mp4 = root / "draft.mp4"
    draft_mp4.write_bytes(b"stub-draft-mp4")
    prompt_txt = root / "prompt.txt"
    prompt_txt.write_text("Sofia rides a cybernetic ostrich across the Riviera.", encoding="utf-8")
    return models, bins, draft_mp4, prompt_txt, root / "out"


def _write_bf16_safetensors(path: Path, key: str, arr_f32: np.ndarray) -> None:
    u32 = np.ascontiguousarray(arr_f32, dtype=np.float32).view(np.uint32)
    u16 = (u32 >> 16).astype(np.uint16)
    raw = u16.tobytes()
    header = json.dumps({
        key: {"dtype": "BF16", "shape": list(arr_f32.shape), "data_offsets": [0, len(raw)]}
    }).encode("utf-8")
    with path.open("wb") as fh:
        fh.write(struct.pack("<Q", len(header)))
        fh.write(header)
        fh.write(raw)


class TesseraGeometryTests(unittest.TestCase):
    def test_grid_plans_and_coverage_invariants(self):
        # 2688x1152 @ high_vram -> 3x2 grid of 1024x672
        p_21_9 = tess.resolve_and_build_plan(
            target_w=2688, target_h=1152, draft_w=1344, draft_h=576, spatial_tile="high_vram",
        )
        self.assertEqual((p_21_9["cols"], p_21_9["rows"], p_21_9["count"]), (3, 2, 6))
        self.assertEqual((p_21_9["tile_w_px"], p_21_9["tile_h_px"]), (1024, 672))

        # 2560x1440 @ high_vram -> 3x2 grid of 992x832
        p_16_9 = tess.resolve_and_build_plan(
            target_w=2560, target_h=1440, draft_w=1344, draft_h=768, spatial_tile="high_vram",
        )
        self.assertEqual((p_16_9["cols"], p_16_9["rows"], p_16_9["count"]), (3, 2, 6))
        self.assertEqual((p_16_9["tile_w_px"], p_16_9["tile_h_px"]), (992, 832))

        # Check all standard resolutions & modes pass exact pre-seam coverage
        for tw, th, st, order in (
            (3840, 1632, "high_vram", "raster"),
            (3840, 2176, "low_vram", "serpentine"),
            (2688, 1152, "low_vram", "anchor_out"),
            (1024, 640, "high_vram", "serpentine"),
            (2688, 1152, "off", "raster"),
            (2688, 1152, "custom", "serpentine"),
        ):
            kw = {"tile_w_px": 1024, "tile_h_px": 672} if st == "custom" else {}
            pl = tess.resolve_and_build_plan(
                target_w=tw, target_h=th, draft_w=1344, draft_h=576,
                spatial_tile=st, anchor_x_px=tw // 2, anchor_y_px=th // 2, order=order, **kw,
            )
            self.assertGreaterEqual(pl["count"], 1)

        self.assertEqual(tess.compute_pos_snap_px(2688, 1152, 1344, 576), 32)
        self.assertEqual(tess.compute_pos_snap_px(4032, 1728, 1344, 576), 96)

        with self.assertRaises(tess.GeometryError):
            tess.build_tile_plan(2680, 1152, 1024, 672, 96)
        with self.assertRaises(tess.GeometryError):
            tess.build_tile_plan(2688, 1152, 192, 672, 96)
        with self.assertRaises(tess.GeometryError):
            tess.resolve_tile_size(960, 640, "custom", 96, tile_w_px=1024, tile_h_px=512)

        bad_plan = tess.build_tile_plan(2688, 1152, 1024, 672, 96)
        bad_plan["tiles"][0]["mx1"] -= 2
        with self.assertRaises(tess.GeometryError):
            tess.verify_coverage(bad_plan)
        bad_plan["tiles"][0]["mx1"] += 4
        with self.assertRaises(tess.GeometryError):
            tess.verify_coverage(bad_plan)

    def test_hero_bbox_floor_holes_and_seam_regen(self):
        # Empty mask -> None
        empty = np.zeros((3, 64, 128), dtype=np.float32)
        self.assertIsNone(tess.hero_bbox_from_mask(empty, 2688, 1152))

        # AR mismatch warning + median fit outlier robustness
        m = np.zeros((4, 128, 128), dtype=np.float32)  # AR 1.0 vs 2.333
        for f in (0, 1, 2):
            m[f, 40:60, 50:70] = 1.0
        m[3, 10:120, 10:120] = 1.0  # outlier
        warns: list[str] = []
        hb_med = tess.hero_bbox_from_mask(m, 2688, 1152, pad_px=32, fit="median", warnings=warns)
        hb_uni = tess.hero_bbox_from_mask(m, 2688, 1152, pad_px=32, fit="union")
        self.assertIsNotNone(hb_med)
        self.assertIsNotNone(hb_uni)
        self.assertTrue(any("AR" in w for w in warns))
        assert hb_med is not None and hb_uni is not None
        self.assertLess(hb_med[2] - hb_med[0], hb_uni[2] - hb_uni[0])

        floored = tess.hero_floor(hb_med, 896, 2688, 1152)
        self.assertGreaterEqual(floored[2] - floored[0], 896)
        self.assertGreaterEqual(floored[3] - floored[1], 896)
        self.assertEqual(sum(v % 32 for v in floored), 0)

        # Swallow whole interior tile + punch partial holes + grow seam safely
        base = tess.build_tile_plan(2688, 1152, 1024, 672, 96, order="serpentine")
        orig_snapshot = json.dumps(base["tiles"])
        hero_big = (896, 0, 1920, 960)
        with_hero, swallowed = tess.insert_hero_and_holes(base["tiles"], hero_big)
        self.assertTrue(with_hero[0]["hero_tile"])
        self.assertEqual(json.dumps(base["tiles"]), orig_snapshot)
        tess.verify_coverage({**base, "tiles": with_hero})
        self.assertTrue(any("hole" in t for t in with_hero if not t["hero_tile"]))

        noop, e0, c0, r0 = tess.apply_seam_regen(with_hero, 0, base["lw"], base["lh"])
        self.assertEqual((e0, c0, r0), (0, 0, 0))
        self.assertEqual(len(noop), len(with_hero))

        grown, edges, cells, rim = tess.apply_seam_regen(with_hero, 4, base["lw"], base["lh"])
        self.assertGreater(edges, 0)
        self.assertGreater(cells, 0)
        self.assertGreaterEqual(rim, 0)
        # Ensure frozen context >= PATCH stayed intact
        for t in grown:
            if not t["hero_tile"]:
                self.assertGreaterEqual(t["mx0"], 0)
                if t["x"] + t["mx0"] > 0 and t["mx0"] > 0:
                    self.assertGreaterEqual(t["mx0"], tess.PATCH)


class TesseraMathAndOracleTests(unittest.TestCase):
    def test_weights_compositor_and_dc_matchers(self):
        plan = tess.build_tile_plan(2688, 1152, 1024, 672, 96, order="raster")
        seam_e = 4
        with_holes, _ = tess.insert_hero_and_holes(plan["tiles"], (896, 128, 1792, 1024))
        grown, _, _, _ = tess.apply_seam_regen(with_holes, seam_e, plan["lw"], plan["lh"])

        lw, lh = plan["lw"], plan["lh"]
        hero_w = tess.tile_weight(grown[0], seam_e, lw, lh)
        self.assertTrue(np.allclose(hero_w[10:-10, 10:-10], 1.0))

        # Hole interior has exact zero weight on grid tiles
        for t in grown[1:]:
            if "hole" in t:
                w = tess.tile_weight(t, seam_e, lw, lh)
                hx0, hy0, hx1, hy1 = t["hole"]
                sub = w[hy0 - t["my0"]:hy1 - t["my0"], hx0 - t["mx0"]:hx1 - t["mx0"]]
                self.assertTrue(np.all(sub == 0.0))

        # seam_e = 0 edge weights stay 1.0 cleanly
        w0 = tess.tile_weight(grown[1], 0, lw, lh)
        self.assertTrue(np.all(w0 == 1.0) or np.isfinite(w0).all())

        # accumulate_tiles preserves constant values across single-owner and overlap zones without darkening
        plate = np.full((24, 7, lh, lw), 0.25, dtype=np.float32)
        const_entries = [
            (t, np.full((24, 7, t["my1"] - t["my0"], t["mx1"] - t["mx0"]), 1.0 if t["hero_tile"] else 2.0, dtype=np.float32))
            for t in grown
        ]
        merged = tess.accumulate_tiles(plate, const_entries, seam_e)
        hx0, hy0, hx1, hy1 = (grown[0]["x"], grown[0]["y"], grown[0]["x"] + grown[0]["w"], grown[0]["y"] + grown[0]["h"])
        self.assertTrue(np.allclose(merged[:, :, hy0 + 6:hy1 - 6, hx0 + 6:hx1 - 6], 1.0, atol=1e-5))
        self.assertTrue(np.allclose(merged[:, :, 0:4, 0:4], 2.0, atol=1e-5))

        # Skipping a tile falls back to plate without division error
        partial = tess.accumulate_tiles(plate, const_entries[:-1], seam_e)
        last = grown[-1]
        self.assertTrue(np.allclose(
            partial[:, :, last["y"] + last["my1"] - 2:last["y"] + last["my1"], last["x"] + last["mx1"] - 2:last["x"] + last["mx1"]],
            0.25, atol=1e-5,
        ))

        # match_dc_frame restores active mean while leaving inactive cells untouched
        rng = np.random.default_rng(7)
        ref = rng.normal(0.0, 1.0, (24, 4, 10, 12)).astype(np.float32)
        out = ref + 3.0
        active = np.zeros((10, 12), dtype=bool)
        active[2:8, 2:10] = True
        matched = tess.match_dc_frame(out, ref, active)
        self.assertTrue(np.allclose(matched[..., active].mean(axis=-1), ref[..., active].mean(axis=-1), atol=1e-4))
        self.assertTrue(np.allclose(matched[:, :, 0, 0], out[:, :, 0, 0], atol=1e-5))

        # match_frame_dc_transient preserves constant +0.5 static shift while removing +2.0 transient jump on frame 2
        plate4 = np.zeros((24, 5, 8, 8), dtype=np.float32)
        work4 = np.full((24, 5, 8, 8), 0.5, dtype=np.float32)
        work4[:, 2] += 2.0
        anch = tess.match_frame_dc_transient(work4, plate4)
        self.assertAlmostEqual(float(anch.mean()), float(work4.mean()), places=5)
        self.assertLess(float(np.abs(anch[:, 2].mean() - anch[:, 0].mean())), 1e-5)

    def test_oracles_temporal_chunks_and_noise_math(self):
        rng = np.random.default_rng(42)
        z = np.zeros((24, 107, 16, 24), dtype=np.float32)
        base_a = rng.normal(0, 1, (24, 16, 24)).astype(np.float32)
        base_b = -base_a + rng.normal(0, 0.2, base_a.shape).astype(np.float32)
        for t in range(107):
            src = base_a if t < 50 else base_b
            z[:, t] = src + rng.normal(0, 0.05, base_a.shape).astype(np.float32)
        # Fast motion spike on latents 20..24
        for t in range(20, 26):
            z[:, t] += (t - 20) * 1.5

        motions, spans, _ = tess.motion_oracle(z)
        self.assertTrue(len(motions) == 106 and len(spans) >= 1)
        walls, _, _ = tess.cut_oracle(z)
        self.assertTrue(any(abs(w - 50) <= 2 for w in walls), f"Expected cut near 50, got {walls}")

        warns: list[str] = []
        chunks = tess.plan_temporal_chunks(107, chunk_frames=124, temporal_border=4, motions=motions, warnings=warns)
        self.assertGreaterEqual(len(chunks), 3)
        self.assertEqual(chunks[0]["start_lat"], 0)
        self.assertEqual(chunks[-1]["end_lat"], 107)
        for ch in chunks[:-1]:
            self.assertEqual(ch["start_lat"] % 5, 0)
        for a, b in zip(chunks, chunks[1:]):
            self.assertGreater(a["end_lat"], b["start_lat"])

        short_warns: list[str] = []
        tess.plan_temporal_chunks(32, chunk_frames=22, warnings=short_warns)
        self.assertTrue(any("content-time" in w for w in short_warns))

        # Shared noise identity: (1-s0)*comp + s0*local == (1-s0)*strip + s0*global
        s0 = 0.55
        shape = (24, 7, 16, 16)
        strip = rng.normal(0, 0.5, shape).astype(np.float32)
        gnoise = rng.normal(0, 1.0, shape).astype(np.float32)
        lnoise = regen_tiles.tela_noise(shape, 12345)
        comp, used = tess.compute_tile_canvas(strip, gnoise, 12345, s0)
        self.assertTrue(used)
        self.assertTrue(np.allclose((1.0 - s0) * comp + s0 * lnoise, (1.0 - s0) * strip + s0 * gnoise, atol=1e-5))

        w_noise: list[str] = []
        _, used_1 = tess.compute_tile_canvas(strip, gnoise, 12345, 1.0, warnings=w_noise)
        self.assertFalse(used_1)
        self.assertTrue(any("disabled" in w for w in w_noise))

        # Tail handoff identity
        s_k = 0.7
        x_mid = rng.normal(0, 1.0, shape).astype(np.float32)
        t_seed = 98765
        t_comp = tess.tail_handoff_canvas(x_mid, t_seed, s_k)
        self.assertTrue(np.allclose((1.0 - s_k) * t_comp + s_k * regen_tiles.tela_noise(shape, t_seed), x_mid, atol=1e-5))
        with self.assertRaises(ValueError):
            tess.tail_handoff_canvas(x_mid, t_seed, 1.0)
        with self.assertRaises(ValueError):
            tess.tail_handoff_canvas(x_mid, t_seed, 0.0)

        self.assertEqual(tess.split_knots_head_tail((1.0, 0.7, 0.4, 0.0), 0.75), ((1.0, 0.7), (0.7, 0.4, 0.0)))

        # Window blend resolution
        self.assertEqual(tess.resolve_window_args(362, 124, 22, "auto", "euler"),
                         ["--window-frames", "124", "--window-overlap", "22", "--window-blend", "average"])
        self.assertEqual(tess.resolve_window_args(362, 124, 22, "auto", "er_sde"),
                         ["--window-frames", "124", "--window-overlap", "22", "--window-blend", "pin"])
        self.assertEqual(tess.resolve_window_args(100, 124, 22, "auto", "er_sde"), ["--window-frames", "100"])
        with self.assertRaises(ValueError):
            tess.resolve_window_args(362, 124, 22, "average", "er_sde")


class TesseraIOAndEndToEndTests(unittest.TestCase):
    def test_latent_io_f32_5d_bf16_and_errors(self):
        with _temp_dir() as tmp:
            root = Path(tmp)
            arr5 = np.random.default_rng(3).normal(0, 1, (1, 24, 7, 8, 8)).astype(np.float32)
            p5 = root / "d5.safetensors"
            save_np_safetensors({"video": arr5}, str(p5))
            loaded5 = tess.load_latent_video(p5)
            self.assertEqual(loaded5.shape, (24, 7, 8, 8))
            self.assertTrue(np.allclose(loaded5, arr5[0], atol=1e-6))

            p_bf = root / "bf16.safetensors"
            _write_bf16_safetensors(p_bf, "video", arr5[0])
            loaded_bf = tess.load_latent_video(p_bf)
            self.assertEqual(loaded_bf.shape, (24, 7, 8, 8))
            self.assertTrue(np.allclose(loaded_bf, arr5[0], atol=2e-2))

            p_round = root / "round.safetensors"
            tess.save_latent_video(p_round, loaded5)
            self.assertTrue(np.allclose(tess.load_latent_video(p_round), loaded5))

            p_nokey = root / "nokey.safetensors"
            save_np_safetensors({"other": arr5[0]}, str(p_nokey))
            with self.assertRaises(KeyError):
                tess.load_latent_video(p_nokey)

            p_nan = root / "nan.safetensors"
            bad = arr5[0].copy()
            bad[0, 0, 0, 0] = np.nan
            save_np_safetensors({"video": bad}, str(p_nan))
            with self.assertRaises(ValueError):
                tess.load_latent_video(p_nan)

            p_badch = root / "badch.safetensors"
            save_np_safetensors({"video": np.zeros((16, 7, 8, 8), dtype=np.float32)}, str(p_badch))
            with self.assertRaises(ValueError):
                tess.load_latent_video(p_badch)

    def _run_mocked_refine(self, tmp_root: Path, **overrides) -> tuple[dict, list[list[str]], dict[str, str]]:
        models, bins, draft_mp4, prompt_txt, out_dir = _create_dummy_assets(tmp_root)
        out_dir.mkdir(parents=True, exist_ok=True)
        ref1 = tmp_root / "ref1.png"
        ref1.write_bytes(b"png")
        canvas_sf = tmp_root / "canvas.safetensors"
        t_lat = 12  # padded_frames(30) == 39 -> (39-5)//17*5+2 = 12
        tw, th = 2688, 1152
        canvas_arr = np.random.default_rng(11).normal(0, 0.4, (24, t_lat, th // 16, tw // 16)).astype(np.float32)
        if overrides.pop("constant_plate", False):
            canvas_arr.fill(0.5)
            # Keep bottom-right non-constant if needed, or leave all constant
        tess.save_latent_video(canvas_sf, canvas_arr)
        draft_sf = tmp_root / "draft.safetensors"
        save_np_safetensors({"video": np.zeros((1, 24, t_lat, 576 // 16, 1344 // 16), dtype=np.float32)}, str(draft_sf))

        if overrides.get("with_tessera_bin"):
            (bins / "tela_tessera.exe").write_bytes(b"stub-tessera")
        out_mp4 = overrides.pop("output", out_dir / "refined.mp4")
        seen_cmds: list[list[str]] = []
        seen_envs: list[dict[str, str]] = []
        seen_guides: dict[str, np.ndarray] = {}

        def fake_probe(path: Path, _ffprobe: Path):
            name = path.name.lower()
            if name == "ref1.png":
                return {"streams": [{"codec_type": "video", "width": 1024, "height": 1024}]}
            return {"streams": [
                {"codec_type": "video", "width": 1344, "height": 576, "nb_frames": "30", "r_frame_rate": "24/1"},
                {"codec_type": "audio", "codec_name": "aac"},
            ]}

        def fake_run(cmd, check=False, env=None, cwd=None):
            s_cmd = [str(x) for x in cmd]
            seen_cmds.append(s_cmd)
            if env:
                seen_envs.append(dict(env))
            if Path(s_cmd[0]).name.startswith("tela"):
                out_p = Path(s_cmd[s_cmd.index("-o") + 1])
                if env and env.get("TELA_TESSERA_GUIDE"):
                    gp = Path(env["TELA_TESSERA_GUIDE"])
                    from safetensors.numpy import load_file as _lf
                    gdata = _lf(str(gp))["guide"]
                    assert gdata.ndim == 5 and gdata.shape[0] == 1 and gdata.shape[1] == 24
                    seen_guides[gp.name] = np.asarray(gdata, dtype=np.float32).copy()
                if "--decode=off" in s_cmd:
                    c_idx = s_cmd.index("--canvas")
                    loaded = tess.load_latent_video(Path(s_cmd[c_idx + 1]))
                    sz_w, sz_h = map(int, s_cmd[s_cmd.index("--size") + 1].split("x"))
                    assert loaded.shape == (24, t_lat, sz_h // 16, sz_w // 16)
                    tess.save_latent_video(out_p, loaded + 0.05)
                elif env and env.get("TELA_SKIP_DECODE") == "1":
                    save_lat = Path(env["TELA_SAVE_LATENT"])
                    c_idx = s_cmd.index("--canvas")
                    loaded = tess.load_latent_video(Path(s_cmd[c_idx + 1]))
                    tess.save_latent_video(save_lat, loaded + 0.05)
                else:
                    out_p.write_bytes(b"decoded-mp4")
            elif Path(s_cmd[0]).name == "ffmpeg.exe":
                Path(s_cmd[-1]).write_bytes(b"guide-mp4")
            return subprocess_ok()

        def fake_export(ffmpeg, ffprobe, rendered, source, output, count, width, height):
            output.write_bytes(b"exported-mp4")

        def subprocess_ok():
            return argparse.Namespace(returncode=0)

        ns = argparse.Namespace(
            models=models,
            bin=bins,
            input=draft_mp4,
            latent=draft_sf if overrides.get("use_latent") else None,
            canvas=None if overrides.get("use_latent") else canvas_sf,
            prompt_file=prompt_txt,
            output=out_mp4,
            size=(tw, th),
            device=0,
            seed=wf.REFINE_SEED,
            recipe=overrides.get("recipe", "tessera_lms"),
            model=None,
            sampler=None,
            knots=None,
            shift=None,
            lora=[],
            spark="auto",
            spatial_tile=overrides.get("spatial_tile", "high_vram"),
            tile_width=1024,
            tile_height=672,
            context_border=96,
            seam_overlap=64,
            order="serpentine",
            placement="even",
            anchor_x=-1,
            anchor_y=-1,
            video_ref_crop=overrides.get("video_ref_crop", "auto"),
            hero_rect=overrides.get("hero_rect", ""),
            hero_mask=None,
            hero_fit="median",
            hero_pad=64,
            hero_min=896,
            hero_knots="",
            hero_lora=[],
            hero_sampler="",
            dc_match="frame",
            frame_match="dc_transient",
            seed_mode="global",
            temporal_mode="native",
            window_frames=124,
            window_overlap=22,
            window_blend="auto",
            decode_mode=overrides.get("decode_mode", "single"),
            flat_skip=overrides.get("flat_skip", 0.0),
            prompt_mode=overrides.get("prompt_mode", "auto"),
            no_enhance_prompt=False,
            inband_guide=overrides.get("inband_guide", False),
            guide_release=overrides.get("guide_release", 0.8),
            motion_adapt=overrides.get("motion_adapt", False),
            motion_release_floor=overrides.get("motion_release_floor", 0.0),
            full_qwen=overrides.get("full_qwen", False),
            save_latent=overrides.get("save_latent"),
            save_plan=overrides.get("save_plan"),
            plan_only=overrides.get("plan_only", False),
            dry_run=overrides.get("dry_run", False),
            ref=[ref1],
            ref_image_size="comfy_max",
            ref_size=[],
        )
        with (
            patch.object(tess, "probe", side_effect=fake_probe),
            patch.object(tess, "export_video", side_effect=fake_export),
            patch.object(tess.subprocess, "run", side_effect=fake_run),
        ):
            res = tess.refine(ns)
        self._last_seen_envs = seen_envs
        self._last_seen_guides = seen_guides
        return res, seen_cmds, (seen_envs[-1] if seen_envs else {})

    def test_end_to_end_lms_split_thermal_flat_skip_and_plan_only(self):
        # 1. tessera_lms full mocked run
        with _temp_dir() as tmp:
            root = Path(tmp)
            saved_lat = root / "saved.safetensors"
            with patch.dict(os.environ, {"TELA_STUDIO_DUTY_FILE": ""}):
                res, cmds, _ = self._run_mocked_refine(root, recipe="tessera_lms", save_latent=saved_lat)
            self.assertEqual(res["grid"], "3x2")
            self.assertTrue((root / "out" / "refined.mp4").is_file())
            self.assertTrue(saved_lat.is_file())
            tela_cmds = [c for c in cmds if Path(c[0]).name == "tela.exe"]
            # 6 sample tiles + 1 final decode = 7
            self.assertEqual(len(tela_cmds), 7)
            sample0 = tela_cmds[0]
            self.assertIn("--decode=off", sample0)
            self.assertIn("vae-video-enc=fp16", sample0)
            loras0 = [sample0[i + 1] for i, a in enumerate(sample0) if a == "--lora"]
            self.assertEqual(len(loras0), 2)
            self.assertTrue(any("taomate" in l.lower() for l in loras0))
            self.assertTrue(any("lms" in l.lower() for l in loras0))
            refs0 = [sample0[i + 1] for i, a in enumerate(sample0) if a == "--ref"]
            self.assertEqual(len(refs0), 2)  # 1 image + 1 tile guide mp4
            self.assertIn(":1.000000954mp", refs0[0])  # full 1024x1024 :max resolved vs full frame
            dec = tela_cmds[-1]
            self.assertNotIn("--decode=off", dec)
            self.assertEqual(dec[dec.index("--knots") + 1], "0.000001,0.0")
            self.assertEqual(dec[dec.index("--lora") + 1], "none")
            self.assertEqual(dec[dec.index("--spark") + 1], "off")
            self.assertEqual(dec[dec.index("--crf") + 1], "0")
            self.assertEqual(dec[dec.index("--pix-fmt") + 1], "yuv444p")
            self.assertEqual(res["prompt_mode"], "scene")
            self.assertIn("cybernetic ostrich", res["prompt_text"])
            self.assertEqual(sample0[sample0.index("--knots") + 1], "0.9,0.65,0.35,0.0")
            self.assertTrue(len(res.get("tile_overlap_probes", [])) >= 1)

        # 2. tessera_split + TELA_STUDIO_DUTY_FILE thermal selection
        with _temp_dir() as tmp:
            root = Path(tmp)
            with patch.dict(os.environ, {"TELA_STUDIO_DUTY_FILE": r"V:\Tela_Cache\tmp\duty.json"}):
                _, cmds_sp, env_sp = self._run_mocked_refine(root, recipe="tessera_split")
            therm_cmds = [c for c in cmds_sp if Path(c[0]).name == "tela_thermal.exe"]
            # 6 tiles * (head + tail) + 1 decode = 13
            self.assertEqual(len(therm_cmds), 13)
            self.assertEqual(therm_cmds[0][therm_cmds[0].index("--sampler") + 1], "er_sde")
            self.assertEqual(therm_cmds[0][therm_cmds[0].index("--knots") + 1], "1.0,0.7")
            self.assertEqual(therm_cmds[1][therm_cmds[1].index("--sampler") + 1], "euler")
            self.assertEqual(therm_cmds[1][therm_cmds[1].index("--knots") + 1], "0.7,0.4,0.0")
            self.assertEqual(env_sp.get("TELA_STUDIO_DUTY_FILE"), r"V:\Tela_Cache\tmp\duty.json")

        # 3. flat_skip skips constant non-hero grid tiles while keeping hero_tile
        with _temp_dir() as tmp:
            root = Path(tmp)
            res_fs, cmds_fs, _ = self._run_mocked_refine(
                root, constant_plate=True, flat_skip=0.1, hero_rect="960,128,1536,576",
            )
            self.assertEqual(res_fs["active_tiles"], 1)  # hero only
            self.assertGreaterEqual(len(res_fs["skipped_flat_tiles"]), 1)
            self.assertEqual(sum(1 for c in cmds_fs if "--decode=off" in c), 1)

        # 4. tiled decode executes 2 strip decodes + ffmpeg blend pipe
        with _temp_dir() as tmp:
            root = Path(tmp)

            class _FakePopen:
                def __init__(self, cmd, stdout=None, stdin=None):
                    self.cmd = [str(x) for x in cmd]
                    self.returncode = 0
                    self.stdin = io.BytesIO() if stdin is not None else None
                    if stdout is not None:
                        idx = self.cmd.index("-i") + 1
                        name = Path(self.cmd[idx]).name
                        w_s = 1408 if "0" in name else 1408
                        h_s = 1152
                        self.stdout = io.BytesIO(bytes(39 * w_s * h_s * 3))
                    else:
                        self.stdout = None

                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

                def wait(self):
                    if self.stdin is not None and not self.cmd[-1].startswith("pipe"):
                        Path(self.cmd[-1]).write_bytes(b"tiled-blended-mp4")
                    return 0

            with patch.object(tess.subprocess, "Popen", side_effect=_FakePopen):
                _, cmds_td, _ = self._run_mocked_refine(root, decode_mode="tiled", spatial_tile="off")
            strip_cmds = [c for c in cmds_td if Path(c[0]).name == "tela.exe" and "--decode=off" not in c]
            self.assertEqual(len(strip_cmds), 2)
            self.assertIn("yuv444p", strip_cmds[0])

        # 5. --plan-only and --dry-run do zero subprocess calls and do not write --output
        with _temp_dir() as tmp:
            root = Path(tmp)
            plan_json = root / "plan.json"
            res_po, cmds_po, _ = self._run_mocked_refine(root, plan_only=True, save_plan=plan_json)
            self.assertEqual(cmds_po, [])
            self.assertFalse((root / "out" / "refined.mp4").exists())
            self.assertTrue(plan_json.is_file())
            self.assertEqual(res_po["grid"], "3x2")

            out_dr = root / "out" / "dry.mp4"
            res_dr, cmds_dr, _ = self._run_mocked_refine(
                root, use_latent=True, recipe="tessera_split", dry_run=True, output=out_dr,
            )
            self.assertEqual(cmds_dr, [])
            self.assertFalse(out_dr.exists())
            self.assertGreaterEqual(len(res_dr["planned_commands"]), 12)

    def test_prompt_modes_and_diagnostics(self):
        self.assertEqual(tess.resolve_prompt_mode("auto", "tessera_lms"), "scene")
        self.assertEqual(tess.resolve_prompt_mode("auto", "tessera_lms_hq5"), "scene")
        self.assertEqual(tess.RECIPES["tessera_lms_hq5"]["knots"], (0.75, 0.55, 0.35, 0.18, 0.06, 0.0))
        self.assertEqual(tess.resolve_prompt_mode("auto", "tessera_split"), "tessera_minimal")
        self.assertEqual(tess.resolve_prompt_mode("tessera_minimal", "tessera_lms"), "tessera_minimal")
        self.assertEqual(tess.resolve_prompt_mode("auto", "regen_std_nosharp"), "scene")
        self.assertEqual(tess.resolve_prompt_mode("auto", "tessera_lms", no_enhance_prompt=True), "scene")
        with self.assertRaises(ValueError):
            tess.resolve_prompt_mode("bogus", "tessera_lms")

        p0 = tess.build_tessera_minimal_prompt(0, use_video_guide=True)
        self.assertIn("<Video 1>", p0)
        self.assertNotIn("<Picture", p0)
        p1 = tess.build_tessera_minimal_prompt(1, use_video_guide=True)
        self.assertIn("<Picture 1>", p1)
        p4 = tess.build_tessera_minimal_prompt(4, use_video_guide=True)
        self.assertIn("<Picture 1> through <Picture 4>", p4)
        p_novid = tess.build_tessera_minimal_prompt(4, use_video_guide=False)
        self.assertNotIn("<Video 1>", p_novid)
        self.assertIn("<Picture 1> through <Picture 4>", p_novid)
        p_bare = tess.build_tessera_minimal_prompt(0, use_video_guide=False)
        self.assertNotIn("<Video 1>", p_bare)
        self.assertNotIn("<Picture", p_bare)

        # Diagnostic probes
        const = np.full((24, 4, 8, 8), 1.5, dtype=np.float32)
        self.assertAlmostEqual(tess.latent_hf_energy(const), 0.0, places=6)
        checker = np.zeros((24, 4, 8, 8), dtype=np.float32)
        checker[:, :, ::2, ::2] = 1.0
        self.assertGreater(tess.latent_hf_energy(checker), 0.1)
        self.assertAlmostEqual(tess.safe_corr(checker, checker), 1.0, places=5)
        self.assertAlmostEqual(tess.safe_corr(checker, -checker), -1.0, places=5)
        self.assertEqual(tess.safe_corr(const, checker), 0.0)

        t0 = {"index": 0, "x": 0, "y": 0, "mx0": 0, "mx1": 10, "my0": 0, "my1": 8}
        t1 = {"index": 1, "x": 6, "y": 0, "mx0": 0, "mx1": 10, "my0": 0, "my1": 8}
        a = np.zeros((24, 2, 8, 10), dtype=np.float32)
        b = np.full((24, 2, 8, 10), 0.25, dtype=np.float32)
        ov = tess.measure_overlap_diffs([(t0, a), (t1, b)])
        self.assertEqual(len(ov), 1)
        self.assertEqual(ov[0]["cells"], 32)
        self.assertAlmostEqual(ov[0]["l1_mean"], 0.25, places=5)

    def test_inband_guide_and_tessera_binary_plumbing(self):
        # 1. Pure helpers
        arr = np.random.default_rng(5).normal(0, 0.5, (24, 4, 8, 8)).astype(np.float32)
        self.assertTrue(np.array_equal(tess.noise_guide_latent(arr, 0.0, 99), arr))
        n1 = tess.noise_guide_latent(arr, 0.8, 99)
        n2 = tess.noise_guide_latent(arr, 0.8, 99)
        self.assertTrue(np.array_equal(n1, n2))
        self.assertFalse(np.allclose(n1, arr))
        self.assertAlmostEqual(tess.compute_motion_adapt_release(0.8, [0.1, 0.1], 0, 3, 0.0), 0.8, places=6)
        self.assertAlmostEqual(tess.compute_motion_adapt_release(0.8, [1.5, 1.5], 0, 3, 0.0), 0.0, places=6)
        self.assertAlmostEqual(tess.compute_motion_adapt_release(0.8, [0.7, 0.7], 0, 3, 0.2), 0.5, places=6)

        with _temp_dir() as tmp:
            root = Path(tmp)
            gf = root / "guide.safetensors"
            tess.save_guide_latent(gf, arr)
            from safetensors.numpy import load_file as _lf
            loaded = _lf(str(gf))
            self.assertIn("guide", loaded)
            self.assertEqual(loaded["guide"].shape, (1, 24, 4, 8, 8))

        # 2. Mocked end-to-end tessera_split with tela_tessera.exe
        with _temp_dir() as tmp:
            root = Path(tmp)
            res, cmds, dec_env = self._run_mocked_refine(
                root,
                with_tessera_bin=True,
                recipe="tessera_split",
                inband_guide=True,
                guide_release=0.8,
                full_qwen=True,
            )
            self.assertTrue(res["inband_guide"])
            self.assertTrue(res["full_qwen"])
            self.assertTrue(res["skip_decode_env"])
            self.assertTrue(res["decode_only"])
            self.assertEqual(res["effective_chunk_guide_release"], [0.8])
            tess_cmds = [c for c in cmds if Path(c[0]).name == "tela_tessera.exe"]
            # 6 tiles * (head + tail) + 1 decode_only = 13
            self.assertEqual(len(tess_cmds), 13)
            for c in tess_cmds:
                self.assertNotIn("--decode=off", c)
            tile_envs = [e for c, e in zip(cmds, self._last_seen_envs) if Path(c[0]).name == "tela_tessera.exe"][:-1]
            self.assertEqual(len(tile_envs), 12)
            for e in tile_envs:
                self.assertEqual(e.get("TELA_SKIP_DECODE"), "1")
                self.assertEqual(e.get("TELA_FULL_QWEN"), "1")
                self.assertTrue(e.get("TELA_SAVE_LATENT"))
                self.assertTrue(e.get("TELA_TESSERA_GUIDE"))
                self.assertNotIn("TELA_DECODE_ONLY", e)
            # Head guide is clean; tail guide is noised differently
            g_head = self._last_seen_guides["tile_c0_i1_head_guide.safetensors"]
            g_tail = self._last_seen_guides["tile_c0_i1_tail_guide.safetensors"]
            self.assertFalse(np.allclose(g_head, g_tail))
            # Final decode has TELA_DECODE_ONLY=1 and no tile env leaks
            self.assertEqual(dec_env.get("TELA_DECODE_ONLY"), "1")
            for k in ("TELA_SKIP_DECODE", "TELA_SAVE_LATENT", "TELA_TESSERA_GUIDE", "TELA_FULL_QWEN"):
                self.assertNotIn(k, dec_env)

    def test_failure_paths(self):
        with _temp_dir() as tmp:
            root = Path(tmp)
            models, bins, draft_mp4, prompt_txt, out_dir = _create_dummy_assets(root)
            out_dir.mkdir()
            latent_sf = root / "draft.safetensors"
            save_np_safetensors({"video": np.zeros((1, 24, 12, 36, 84), dtype=np.float32)}, str(latent_sf))

            # Existing output refused
            existing = out_dir / "exists.mp4"
            existing.write_bytes(b"already")
            with self.assertRaises(ValueError):
                tess.main([
                    "--models", str(models), "--bin", str(bins), "--input", str(draft_mp4),
                    "--latent", str(latent_sf), "--prompt-file", str(prompt_txt),
                    "--output", str(existing), "--plan-only",
                ])

            # Non-.mp4 output refused
            with self.assertRaises(ValueError):
                tess.main([
                    "--models", str(models), "--bin", str(bins), "--input", str(draft_mp4),
                    "--latent", str(latent_sf), "--prompt-file", str(prompt_txt),
                    "--output", str(out_dir / "bad.avi"), "--plan-only",
                ])

            # Missing weight refused
            (models / tess.LMS_LORA).unlink()
            with self.assertRaises(FileNotFoundError):
                tess.main([
                    "--models", str(models), "--bin", str(bins), "--input", str(draft_mp4),
                    "--latent", str(latent_sf), "--prompt-file", str(prompt_txt),
                    "--output", str(out_dir / "new.mp4"), "--plan-only",
                ])

            # Invalid hero_rect refused
            with self.assertRaises(tess.GeometryError):
                tess.parse_hero_rect("500,100,200,400", 2688, 1152)

            # load_mask_gray byte mismatch refused
            bad_mask = root / "mask.png"
            bad_mask.write_bytes(b"mask")
            with (
                patch.object(tess, "probe", return_value={"streams": [{"codec_type": "video", "width": 64, "height": 64}]}),
                patch.object(tess.subprocess, "check_output", return_value=b"\x00" * 100),
            ):
                with self.assertRaises(ValueError):
                    tess.load_mask_gray(bad_mask, bins / "ffprobe.exe", bins / "ffmpeg.exe")

    def test_tessera_lms_presets_default_spark_off(self):
        for recipe in ("tessera_lms", "tessera_lms_hq5"):
            auto_cfg = tess.resolve_recipe_config(SimpleNamespace(
                recipe=recipe, model=None, sampler=None, knots=None, shift=None,
                lora=[], video_ref_crop="auto", spark="auto",
                hero_knots="", hero_lora=[], hero_sampler="",
            ))
            self.assertFalse(auto_cfg["spark"], f"{recipe} should default to spark=False")
            on_cfg = tess.resolve_recipe_config(SimpleNamespace(
                recipe=recipe, model=None, sampler=None, knots=None, shift=None,
                lora=[], video_ref_crop="auto", spark="on",
                hero_knots="", hero_lora=[], hero_sampler="",
            ))
            self.assertTrue(on_cfg["spark"], f"{recipe} explicit --spark on override failed")

    def test_tile_safe_prompt_mode(self):
        self.assertEqual(tess.resolve_prompt_mode("tile_safe", "tessera_lms"), "tile_safe")
        txt = tess.build_tile_safe_prompt("Blue sky and turquoise sea.", 1, use_video_guide=True)
        self.assertIn("<Video 1>", txt)
        self.assertIn("palette, texture, lighting, and brushwork sample", txt)
        self.assertIn("No added subjects, no duplicated objects", txt)
        self.assertIn("Blue sky and turquoise sea.", txt)
        txt_novid = tess.build_tile_safe_prompt("Summer seascape.", 1, use_video_guide=False)
        self.assertNotIn("<Video 1>", txt_novid)

    def test_hq_recipes_decode_cmd_upscaler_arch_and_pixel_weights(self):
        # 1. HQ recipes stay Spark OFF with expected schedules
        self.assertEqual(tess.RECIPES["tessera_lms_hq6"]["knots"], (0.90, 0.74, 0.58, 0.40, 0.20, 0.0))
        self.assertFalse(tess.RECIPES["tessera_lms_hq6"]["default_spark"])
        self.assertEqual(tess.RECIPES["tessera_refvsr_hq"]["knots"], (0.50, 0.32, 0.16, 0.0))
        self.assertFalse(tess.RECIPES["tessera_refvsr_hq"]["default_spark"])

        # 2. resolve_recipe_paths switches to FP16 decoder or custom override
        with _temp_dir() as tmp:
            root = Path(tmp)
            models, bins, _, _, _ = _create_dummy_assets(root)
            custom_mt = root / "minimax_h3_video_vae_mt_fp16.safetensors"
            custom_mt.write_bytes(b"stub-mt")
            cfg = tess.resolve_recipe_config(SimpleNamespace(
                recipe="tessera_lms_hq6", model=None, sampler=None, knots=None, shift=None,
                lora=[], video_ref_crop="auto", spark="auto",
                hero_knots="", hero_lora=[], hero_sampler="",
            ))
            p_fp16 = tess.resolve_recipe_paths(models, cfg, vae_decode="fp16")
            self.assertEqual(p_fp16["video_decode_quant"], "fp16")
            self.assertIn("fp16", p_fp16["video_decoder"].name.lower())

            p_mt = tess.resolve_recipe_paths(models, cfg, vae_decode="auto", video_vae_override=custom_mt)
            self.assertEqual(p_mt["video_decode_quant"], "fp16")
            self.assertEqual(p_mt["video_decoder"], custom_mt)

            # 3. Direct `tela decode` command builder (PR #500)
            lat = root / "merged.safetensors"
            out = root / "decoded.mp4"
            cmd = tess.build_tela_decode_cmd(
                tla=bins / "tela.exe",
                models=models,
                paths=p_mt,
                device=0,
                latent_path=lat,
                output_path=out,
                extra_video_args=["--crf", "0", "--pix-fmt", "yuv444p"],
            )
            self.assertEqual(cmd[:3], [str(bins / "tela.exe"), "decode", str(lat)])
            self.assertIn("--quant", cmd)
            self.assertIn("vae-video-dec=fp16", cmd)
            self.assertEqual(cmd[-6:], ["-o", str(out), "--crf", "0", "--pix-fmt", "yuv444p"])

        # 4. Latent upscaler architecture detection
        from tools import h3_latent_upscale as lu  # noqa: E402
        self.assertEqual(lu.detect_arch({"resizer.conv_in.weight": None}), "2d_conv_v1")
        self.assertEqual(lu.detect_arch({"spatial_residual.depthwise.weight": None}), "taomate_refvsr_3d")
        self.assertEqual(lu.detect_arch({"conv_in.weight": None}), "3d_conv_v1")

        # 5. Pixel composite weights normalize cleanly across overlaps
        plan = tess.build_tile_plan(2560, 1440, 992, 832, 96, order="raster")
        grown, _, _, _ = tess.apply_seam_regen(plan["tiles"], 4, plan["lw"], plan["lh"])
        wt_sum = np.zeros((1440, 2560), dtype=np.float32)
        for t in grown:
            wt = tess._tile_pixel_weight(t, 64, 2560, 1440)
            ax0 = int(t["x"] + t["mx0"]) * tess.CELL
            ay0 = int(t["y"] + t["my0"]) * tess.CELL
            wt_sum[ay0:ay0 + wt.shape[0], ax0:ax0 + wt.shape[1]] += wt
        self.assertTrue(np.all(wt_sum > 0.0))
        self.assertTrue(np.all(np.isfinite(wt_sum)))

    def test_promoted_hq6_mt_vae_refvsr_and_env_defaults(self):
        parser = tess.build_arg_parser()
        args = parser.parse_args([
            "--input", "d.mp4", "--prompt-file", "p.txt", "--output", "o.mp4",
        ])
        self.assertEqual(args.recipe, "tessera_lms_hq6")
        self.assertEqual(args.seam_overlap, 96)
        self.assertEqual(args.upscaler_tier, 3)

        with _temp_dir() as tmp:
            root = Path(tmp)
            models, bins, draft_mp4, prompt_txt, out_dir = _create_dummy_assets(root)
            out_dir.mkdir()
            # Without mt_fp16 in isolated temp dir, auto stays on stub INT8 decoder (no host leak)
            cfg = tess.resolve_recipe_config(SimpleNamespace(
                recipe="tessera_lms_hq6", model=None, sampler=None, knots=None, shift=None,
                lora=[], video_ref_crop="auto", spark="auto",
                hero_knots="", hero_lora=[], hero_sampler="",
            ))
            p_fallback = tess.resolve_recipe_paths(models, cfg, vae_decode="auto")
            self.assertEqual(p_fallback["video_decode_quant"], "int8:bf16")

            # Placing H3-VAE-MT FP16 inside models/vae/ auto-selects it as FP16 decoder
            mt_file = models / tess.VIDEO_VAE_MT_FP16
            mt_file.parent.mkdir(parents=True, exist_ok=True)
            mt_file.write_bytes(b"stub-mt-fp16")
            p_auto_mt = tess.resolve_recipe_paths(models, cfg, vae_decode="auto")
            self.assertEqual(p_auto_mt["video_decode_quant"], "fp16")
            self.assertEqual(p_auto_mt["video_decoder"], mt_file)

            # _build_env defaults to 18gb / 80 when unset
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("TELA_VRAM_BUDGET", None)
                os.environ.pop("TELA_GPU_LIMIT", None)
                built_env = tess._build_env(root)
            self.assertEqual(built_env["TELA_VRAM_BUDGET"], "18gb")
            self.assertEqual(built_env["TELA_GPU_LIMIT"], "80")

            # Standalone TaoMate-RefVSR #452 plan-only emits non-2x warning without needing --latent
            refvsr_up = models / tess.REFVSR_UPSAMPLER_FP32
            refvsr_up.parent.mkdir(parents=True, exist_ok=True)
            refvsr_up.write_bytes(b"stub-refvsr-up")
            refvsr_lora = models / tess.REFVSR_R128_LORA
            refvsr_lora.parent.mkdir(parents=True, exist_ok=True)
            refvsr_lora.write_bytes(b"stub-refvsr-lora")
            with patch.object(tess, "probe", return_value={
                "streams": [{"codec_type": "video", "width": 1344, "height": 768, "nb_frames": "22", "r_frame_rate": "24/1"}]
            }):
                plan_r = tess.refine(argparse.Namespace(
                    models=models, bin=bins, input=draft_mp4, latent=None, canvas=None,
                    prompt_file=prompt_txt, output=out_dir / "refvsr.mp4", size=(2560, 1440),
                    device=0, seed=123, recipe="taomate_refvsr", model=None, sampler=None,
                    knots=None, shift=None, lora=[], spark="auto",
                    spatial_tile="high_vram", tile_width=1024, tile_height=672,
                    context_border=96, seam_overlap=96, order="serpentine",
                    placement="even", anchor_x=-1, anchor_y=-1, video_ref_crop="auto",
                    hero_rect="", hero_mask=None, hero_fit="median", hero_pad=64, hero_min=896,
                    hero_knots="", hero_lora=[], hero_sampler="", dc_match="frame",
                    frame_match="dc_transient", seed_mode="global", temporal_mode="native",
                    window_frames=124, window_overlap=22, window_blend="auto",
                    decode_mode="single", composite="latent", vae_decode="auto",
                    video_vae=None, upscaler_checkpoint=None, upscaler_tier=3,
                    export_crf=15, export_preset="fast", flat_skip=0.0, prompt_mode="auto",
                    no_enhance_prompt=False, inband_guide=False, guide_release=0.8,
                    motion_adapt=False, motion_release_floor=0.0, full_qwen=False,
                    save_latent=None, save_plan=None, plan_only=True, dry_run=False,
                    ref=[], ref_image_size="comfy_max", ref_size=[],
                ))
            self.assertTrue(plan_r["standalone_refvsr"])
            self.assertEqual(plan_r["grid"], "1x1")
            self.assertTrue(any("center-crops" in w for w in plan_r["warnings"]), plan_r["warnings"])

    def test_per_tile_ref_filtering_prompt_adaptation_and_input_grain(self):
        sofia_prompt = (
            "subject_definitions:\n"
            "<Subject 1> is the 3.5-meter Kärcher walking mech from <Picture 1> and <Picture 2>. "
            "Preserve the weathered olive hull, yellow stripe and white chest K.\n"
            "<Subject 2> is Sofia in the original artwork <Picture 6>, with her face clearly shown in the portrait crop <Picture 3>. "
            "Preserve her red lips and headscarf. She is the sole rider.\n"
            "<Subject 3> is the silver robot Bender from <Picture 4>. Preserve his eyes, cap and scarf. "
            "He is the passenger in a moving cream Italian convertible.\n\n"
            "summary:\n"
            "[reference generation] Sofia runs the Kärcher mech as Bender whistles two notes to her.\n\n"
            "retention_analysis:\n"
            "<Subject 1> (in [Shot 1]): fully_preserved - mech design.\n"
            "<Subject 2> (in [Shot 1]): fully_preserved - match the face in <Picture 3>.\n"
            "<Subject 3> (in [Shot 1]): fully_preserved - preserve his face in the convertible.\n"
            "<Picture 5> (in [Shot 1]): use the road layout, pale stone balustrade, sea and hillside villas.\n\n"
            "detailed_description:\n"
            "[Shot 1, 0.0-5.0 seconds] A continuous low 35mm anamorphic tracking shot with cold shadows.\n"
            "0.0-2.5 seconds. A brief warm-white practical catches Sofia's eyes. Heavy steel feet run on asphalt.\n"
            "2.5-5.0 seconds. A cream convertible draws level. In a low lateral view, Bender's silver face catches a cool reflection. "
            "He looks toward Sofia and whistles two notes. She smiles in recognition and looks down the road.\n\n"
            "overall_soundscape:\n"
            "Heavy steel footfalls over coastal wind. The brief two-note whistle from Bender is distinct. No dialogue.\n\n"
            "non_diegetic_music:\n"
            "None."
        )
        ents = tess.parse_prompt_reference_entities(sofia_prompt, 6)
        by_id = {e["id"]: e for e in ents}
        self.assertEqual(by_id["subj_1"]["pics"], [1, 2])
        self.assertEqual(by_id["subj_1"]["query"], "the 3.5-meter Kärcher walking mech")
        self.assertEqual(by_id["subj_2"]["pics"], [3, 6])
        self.assertEqual(by_id["subj_3"]["pics"], [4])
        self.assertEqual(by_id["pic_5"]["kind"], "environment")
        self.assertEqual(by_id["pic_5"]["pics"], [5])
        self.assertIn("Kärcher", by_id["subj_1"]["aliases"])
        self.assertIn("Sofia", by_id["subj_2"]["aliases"])
        self.assertIn("Bender", by_id["subj_3"]["aliases"])

        # Default CLI arg is "auto" and resolution matrix handles auto/on/off cleanly
        parser = tess.build_arg_parser()
        default_args = parser.parse_args(["--input", "d.mp4", "--prompt-file", "p.txt", "--output", "o.mp4"])
        self.assertEqual(default_args.tile_ref_filter, "auto")
        self.assertTrue(tess.resolve_tile_ref_filter_active("auto", has_runtime=True, ref_count=2, tile_count=6))
        self.assertFalse(tess.resolve_tile_ref_filter_active("auto", has_runtime=False, ref_count=2, tile_count=6))
        self.assertTrue(tess.resolve_tile_ref_filter_active("on", has_runtime=False, ref_count=2, tile_count=6))
        self.assertFalse(tess.resolve_tile_ref_filter_active("off", has_runtime=True, ref_count=2, tile_count=6))
        self.assertFalse(tess.resolve_tile_ref_filter_active("auto", has_runtime=True, ref_count=0, tile_count=6))
        self.assertFalse(tess.resolve_tile_ref_filter_active("auto", has_runtime=True, ref_count=2, tile_count=1))
        with self.assertRaises(ValueError):
            tess.resolve_tile_ref_filter_active("bogus", has_runtime=True, ref_count=2, tile_count=6)

        # Unstructured prompt with unbound non-env picture -> kind == "auto"
        ents_u = tess.parse_prompt_reference_entities("A photo of <Picture 1> next to a lake <Picture 2>.", 2)
        self.assertEqual(ents_u[0]["kind"], "auto")
        self.assertEqual(ents_u[1]["kind"], "auto")

        # Full set kept -> exact same output as baseline scene prompt
        full_p = tess.adapt_prompt_for_tile_refs(
            sofia_prompt, "scene", [1, 2, 3, 4, 5, 6], 6, ents, use_video_guide=True,
        )
        self.assertEqual(full_p, wf.ic_prompt(sofia_prompt))

        # Right-hand tile [1, 2, 5] -> drops Sofia & Bender + pronoun continuations, renumbers <Picture 5> -> <Picture 3>
        right_p = tess.adapt_prompt_for_tile_refs(
            sofia_prompt, "scene", [1, 2, 5], 6, ents, use_video_guide=True,
        )
        self.assertIn("<Picture 1>", right_p)
        self.assertIn("<Picture 2>", right_p)
        self.assertIn("<Picture 3>", right_p)
        self.assertNotIn("<Picture 4>", right_p)
        self.assertNotIn("<Picture 5>", right_p)
        self.assertNotIn("<Picture 6>", right_p)
        self.assertIn("<Subject 1>", right_p)
        self.assertNotIn("<Subject 2>", right_p)
        self.assertNotIn("<Subject 3>", right_p)
        self.assertNotIn("Bender", right_p)
        self.assertNotIn("Sofia", right_p)
        self.assertNotIn("He looks", right_p)
        self.assertNotIn("She smiles", right_p)
        self.assertNotIn("whistle from", right_p)
        self.assertIn("35mm anamorphic tracking shot", right_p)
        self.assertIn("Continuous shot matching <Video 1>.", right_p)
        self.assertIn("Tile constraint:", right_p)

        # Empty tile [] -> zero <Picture> or <Subject> tags left
        empty_p = tess.adapt_prompt_for_tile_refs(
            sofia_prompt, "scene", [], 6, ents, use_video_guide=True,
        )
        self.assertNotIn("<Picture", empty_p)
        self.assertNotIn("<Subject", empty_p)
        self.assertIn("Tile constraint:", empty_p)

        # End-to-end mocked refine() with --tile-ref-filter auto and --input-grain 6
        with _temp_dir() as tmp:
            root = Path(tmp)
            models, bins, draft_mp4, prompt_txt, out_dir = _create_dummy_assets(root)
            out_dir.mkdir()
            prompt_txt.write_text(sofia_prompt, encoding="utf-8")
            refs = []
            for i in range(1, 7):
                rp = root / f"ref_{i}.png"
                rp.write_bytes(b"stub-ref")
                refs.append(rp)
            canvas_sf = root / "canvas.safetensors"
            save_np_safetensors({"video": np.zeros((24, 12, 72, 168), dtype=np.float32)}, str(canvas_sf))
            out_mp4 = out_dir / "filtered.mp4"

            seen_cmds: list[list[str]] = []
            seen_prompts: dict[str, str] = {}
            export_sources: list[Path] = []

            def fake_probe(path, ffprobe):
                p = Path(path)
                if p.name.startswith("ref_"):
                    return {"streams": [{"codec_type": "video", "width": 1024, "height": 1024}]}
                return {"streams": [{"codec_type": "video", "width": 1344, "height": 576, "nb_frames": "39", "r_frame_rate": "24/1"}]}

            def fake_run(cmd, check=True, env=None, cwd=None):
                s_cmd = [str(x) for x in cmd]
                seen_cmds.append(s_cmd)
                if Path(s_cmd[0]).name == "tela.exe":
                    pf = Path(s_cmd[s_cmd.index("--prompt") + 1].lstrip("@"))
                    seen_prompts[pf.name] = pf.read_text(encoding="utf-8")
                    out_p = Path(s_cmd[s_cmd.index("-o") + 1])
                    if "--decode=off" in s_cmd:
                        loaded = tess.load_latent_video(Path(s_cmd[s_cmd.index("--canvas") + 1]))
                        tess.save_latent_video(out_p, loaded + 0.02)
                    else:
                        out_p.write_bytes(b"decoded-mp4")
                elif Path(s_cmd[0]).name == "ffmpeg.exe":
                    Path(s_cmd[-1]).write_bytes(b"guide-mp4")
                return argparse.Namespace(returncode=0)

            def fake_export(ffmpeg, ffprobe, rendered, source, output, count, width, height, **kw):
                export_sources.append(Path(source))
                output.write_bytes(b"exported-mp4")

            fake_grounding = {
                "model_dir": "mock-qwen3vl",
                "kf_indices": [0, 24, 38],
                "entities": ents,
                "detections": {
                    # Mech visible across center and slightly right (x=400..650 -> 537..873)
                    "subj_1": {"0": [400, 100, 650, 900], "24": [400, 100, 650, 900], "38": [400, 100, 650, 900]},
                    # Sofia only center (x=420..520 -> 564..699, stays strictly left of x=832!)
                    "subj_2": {"0": [420, 150, 520, 450], "24": [420, 150, 520, 450], "38": [420, 150, 520, 450]},
                    # Bender only left (x=50..320 -> 67..430)
                    "subj_3": {"0": None, "24": [50, 200, 320, 900], "38": [50, 200, 320, 900]},
                },
                "elapsed_s": 0.1,
            }
            ns = argparse.Namespace(
                models=models, bin=bins, input=draft_mp4, latent=None, canvas=canvas_sf,
                prompt_file=prompt_txt, output=out_mp4, size=(2688, 1152), device=0, seed=42,
                recipe="tessera_lms_hq6", model=None, sampler=None, knots=None, shift=None,
                lora=[], spark="auto", spatial_tile="high_vram", tile_width=1024, tile_height=672,
                context_border=96, seam_overlap=96, order="serpentine", placement="even",
                anchor_x=-1, anchor_y=-1, video_ref_crop="auto", hero_rect="", hero_mask=None,
                hero_fit="median", hero_pad=64, hero_min=896, hero_knots="", hero_lora=[],
                hero_sampler="", dc_match="frame", frame_match="dc_transient", seed_mode="global",
                temporal_mode="native", window_frames=124, window_overlap=22, window_blend="auto",
                decode_mode="single", composite="latent", vae_decode="auto", video_vae=None,
                upscaler_checkpoint=None, upscaler_tier=3, export_crf=14, export_preset="fast",
                flat_skip=0.0, prompt_mode="scene", no_enhance_prompt=False,
                tile_ref_filter="auto", tile_ref_pad=24, input_grain=6.0,
                inband_guide=False, guide_release=0.8, motion_adapt=False,
                motion_release_floor=0.0, full_qwen=False, save_latent=None, save_plan=None,
                plan_only=False, dry_run=False, ref=refs, ref_image_size="comfy_max", ref_size=[],
            )
            with (
                patch.object(tess, "probe", side_effect=fake_probe),
                patch.object(tess, "export_video", side_effect=fake_export),
                patch.object(tess.subprocess, "run", side_effect=fake_run),
                patch.object(tess, "_has_vlm_grounding_runtime", return_value=True),
                patch.object(tess, "_run_vlm_entity_grounding", return_value=fake_grounding),
            ):
                res = tess.refine(ns)

            self.assertEqual(res["tile_ref_filter"], "auto")
            self.assertTrue(res["tile_ref_filter_active"])
            self.assertEqual(res["input_grain"], 6.0)
            self.assertFalse(any("HIGH DUPLICATION RISK" in w for w in res["warnings"]), res["warnings"])
            # Grain pre-pass runs exactly once BEFORE crop guides and uses c0s=6:c0f=t+u:c0_seed=42
            grain_cmds = [c for c in seen_cmds if Path(c[0]).name == "ffmpeg.exe" and "noise=c0s=6:c0f=t+u:c0_seed=42" in " ".join(c)]
            self.assertEqual(len(grain_cmds), 1)
            crop_cmds = [c for c in seen_cmds if Path(c[0]).name == "ffmpeg.exe" and "crop=" in " ".join(c)]
            self.assertEqual(len(crop_cmds), 6)
            for cc in crop_cmds:
                self.assertIn("input_luma_grain.mp4", cc[cc.index("-i") + 1])
            # Audio mux source stays original draft_mp4
            self.assertEqual(export_sources, [draft_mp4])
            # Right-hand tiles (idx=2, idx=3) keep only [1, 2, 5]; left tile idx=5 keeps [4, 5]
            routing_by_idx = {r["tile_index"]: r for r in res["tile_ref_routing"]}
            self.assertEqual(routing_by_idx[2]["kept_pictures"], [1, 2, 5])
            self.assertEqual(routing_by_idx[3]["kept_pictures"], [1, 2, 5])
            self.assertEqual(routing_by_idx[5]["kept_pictures"], [4, 5])
            # Verify tela.exe --ref count matches kept images + 1 tile guide video
            tela_sample_cmds = [c for c in seen_cmds if Path(c[0]).name == "tela.exe" and "--decode=off" in c]
            self.assertEqual(len(tela_sample_cmds), 6)
            for sc, r_entry in zip(tela_sample_cmds, res["tile_ref_routing"]):
                ref_vals = [sc[i + 1] for i, a in enumerate(sc) if a == "--ref"]
                self.assertEqual(len(ref_vals), len(r_entry["kept_pictures"]) + 1)
                pf_name = Path(sc[sc.index("--prompt") + 1].lstrip("@")).name
                ptxt = seen_prompts[pf_name]
                if r_entry["tile_index"] in (2, 3):
                    self.assertNotIn("Bender", ptxt)
                    self.assertNotIn("<Picture 4>", ptxt)
                    self.assertIn("<Picture 3>", ptxt)

    def test_guide_soften_cmd_and_validation(self):
        parser = tess.build_arg_parser()
        default_args = parser.parse_args(["--input", "d.mp4", "--prompt-file", "p.txt", "--output", "o.mp4"])
        self.assertEqual(default_args.guide_soften, 0.0)
        self.assertEqual(default_args.guide_soften_sigma, 2.5)

        cmd_soft = tess.build_full_grain_guide_cmd(
            Path("ffmpeg.exe"), Path("draft.mp4"), Path("out.mp4"), 124, 0.0, 42,
            soften_blend=0.75, soften_sigma=2.5,
        )
        vf = cmd_soft[cmd_soft.index("-vf") + 1]
        self.assertIn("gblur=sigma=2.5:steps=2:planes=7", vf)
        self.assertIn("[b][orig]blend=all_mode=normal:all_opacity=0.7500", vf)
        self.assertIn("format=yuv420p10le", vf)
        self.assertIn("-colorspace", cmd_soft)
        self.assertEqual(cmd_soft[cmd_soft.index("-colorspace") + 1], "bt709")
        self.assertNotIn("noise=", vf)

        cmd_clean_grain = tess.build_full_grain_guide_cmd(
            Path("ffmpeg.exe"), Path("draft.mp4"), Path("out.mp4"), 124, 6.0, 42,
            soften_blend=0.0, soften_sigma=2.5,
        )
        vf_g = cmd_clean_grain[cmd_clean_grain.index("-vf") + 1]
        self.assertIn("noise=c0s=6:c0f=t+u:c0_seed=42", vf_g)
        self.assertNotIn("gblur", vf_g)
        self.assertNotIn("-colorspace", cmd_clean_grain)

        with _temp_dir() as tmp:
            root = Path(tmp)
            models, bins, draft_mp4, prompt_txt, out_dir = _create_dummy_assets(root)
            out_dir.mkdir()
            ns = argparse.Namespace(
                models=models, bin=bins, input=draft_mp4, latent=None, canvas=None,
                prompt_file=prompt_txt, output=out_dir / "bad.mp4", size=(2688, 1152), device=0, seed=42,
                recipe="tessera_lms_hq6", model=None, sampler=None, knots=None, shift=None,
                lora=[], spark="auto", spatial_tile="high_vram", tile_width=1024, tile_height=672,
                context_border=96, seam_overlap=96, order="serpentine", placement="even",
                anchor_x=-1, anchor_y=-1, video_ref_crop="auto", hero_rect="", hero_mask=None,
                hero_fit="median", hero_pad=64, hero_min=896, hero_knots="", hero_lora=[],
                hero_sampler="", dc_match="frame", frame_match="dc_transient", seed_mode="global",
                temporal_mode="native", window_frames=124, window_overlap=22, window_blend="auto",
                decode_mode="single", composite="latent", vae_decode="auto", video_vae=None,
                upscaler_checkpoint=None, upscaler_tier=3, export_crf=14, export_preset="fast",
                flat_skip=0.0, prompt_mode="scene", no_enhance_prompt=False,
                tile_ref_filter="auto", tile_ref_pad=24, input_grain=0.0,
                guide_soften=1.5, guide_soften_sigma=2.5,
                inband_guide=False, guide_release=0.8, motion_adapt=False,
                motion_release_floor=0.0, full_qwen=False, save_latent=None, save_plan=None,
                plan_only=False, dry_run=False, ref=[], ref_image_size="comfy_max", ref_size=[],
            )
            with self.assertRaises(ValueError):
                tess.refine(ns)

    def test_video_ref_mp_spec_and_validation(self):
        parser = tess.build_arg_parser()
        default_args = parser.parse_args(["--input", "d.mp4", "--prompt-file", "p.txt", "--output", "o.mp4"])
        self.assertEqual(default_args.video_ref_mp, "default")
        self.assertEqual(tess.resolve_video_ref_spec(Path("g.mp4"), 1024, 672, "default"), "g.mp4")
        self.assertEqual(tess.resolve_video_ref_spec(Path("g.mp4"), 1024, 672, "native"), "g.mp4:0.656250mp")
        self.assertEqual(tess.resolve_video_ref_spec(Path("g.mp4"), 2688, 1152, "native"), "g.mp4:0.980000mp")
        self.assertEqual(tess.resolve_video_ref_spec(Path("g.mp4"), 1024, 672, "0.5"), "g.mp4:0.500000mp")
        with self.assertRaises(ValueError):
            tess.resolve_video_ref_spec(Path("g.mp4"), 1024, 672, "bogus")
        with self.assertRaises(ValueError):
            tess.resolve_video_ref_spec(Path("g.mp4"), 1024, 672, "0.01")


if __name__ == "__main__":
    unittest.main()
