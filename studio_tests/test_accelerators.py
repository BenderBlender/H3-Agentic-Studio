"""Unit tests for PDD-Acc & Larryvrh Turbo header validation, split overlay/branch pairing, and quality defaults."""

from __future__ import annotations

import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

os.environ.setdefault("TELA_OUTPUT_DIR", r"V:\Tela_Output")

import studio.app as studio_app
from studio.model_registry import inspect_h3_lora_header, scan_models_directory


def _write_fake_safetensors(
    path: Path,
    tensors: dict[str, tuple[str, list[int]]],
    meta: dict[str, str] | None = None,
    min_size: int = 0,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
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
        if min_size > 0 and f.tell() < min_size:
            f.seek(min_size - 1)
            f.write(b"\0")


def _extract_flag_values(flags: list[str], flag_name: str) -> list[str]:
    vals: list[str] = []
    for i, tok in enumerate(flags):
        if tok == flag_name and i + 1 < len(flags):
            vals.append(flags[i + 1])
    return vals


def _make_split_adapter_pair(
    loras_dir: Path,
    backbone_name: str,
    *,
    kind: str,
    role: str = "fl2va",
    min_size: int = 1024 * 1024 + 64,
) -> tuple[str, str]:
    comp_name = f"{Path(backbone_name).stem}_overlay.safetensors"
    _write_fake_safetensors(
        loras_dir / backbone_name,
        {
            "blocks.0.attn.qkv_proj.lora_A.weight": ("BF16", [16, 5376]),
            "blocks.0.attn.qkv_proj.lora_B.weight": ("BF16", [16128, 16]),
        },
        meta={
            "tela_adapter_kind": kind,
            "base_role": role,
            "tela_split_layout": "backbone_branch_v1",
            "tela_overlay_companion": comp_name,
        },
        min_size=min_size,
    )
    overlay_tensors: dict[str, tuple[str, list[int]]] = {
        "blocks.0.adaln_proj.linear.weight": ("F16", [96768, 8]),
        "blocks.0.adaln_proj.linear.bias": ("F32", [96768]),
    }
    if kind == "pdd_acc_8step":
        overlay_tensors.update(
            {
                "final_layer.video_out.weight": ("BF16", [3072, 5376]),
                "final_layer.video_out.bias": ("F32", [3072]),
                "final_layer.audio_out.weight": ("BF16", [32, 5376]),
                "final_layer.audio_out.bias": ("F32", [32]),
            }
        )
    _write_fake_safetensors(
        loras_dir / comp_name,
        overlay_tensors,
        meta={
            "tela_adapter_kind": kind,
            "base_role": role,
            "tela_split_layout": "overlay_only_v1",
            "tela_companion_role": "overlay_only",
            "tela_backbone_companion": backbone_name,
        },
        min_size=min_size,
    )
    return backbone_name, comp_name


class AcceleratorIntegrationTests(unittest.TestCase):
    def test_header_validation_rejects_raw_adaln_and_3d_pdd_but_accepts_adapted(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            p_raw_turbo = root / "minimax_h3_turbo_v4_step600_ema.safetensors"
            _write_fake_safetensors(
                p_raw_turbo,
                {
                    "blocks.0.attn.qkv_proj.lora_A.weight": ("BF16", [16, 5376]),
                    "blocks.0.attn.qkv_proj.lora_B.weight": ("BF16", [16128, 16]),
                    "blocks.0.adaln_proj.linear.lora_A.weight": ("BF16", [16, 2688]),
                    "blocks.0.adaln_proj.linear.lora_B.weight": ("BF16", [96768, 16]),
                },
            )
            r_turbo = inspect_h3_lora_header(p_raw_turbo)
            self.assertFalse(r_turbo["valid_tela_lora"])
            self.assertIn("adaln_proj", r_turbo["reason"])

            p_raw_pdd = root / "minimax_h3_fl2va_pdd_acc_8step_comfyui.safetensors"
            _write_fake_safetensors(
                p_raw_pdd,
                {
                    "diffusion_model.blocks.0.attn.qkv_proj.lora_A.weight": ("BF16", [192, 5376]),
                    "diffusion_model.blocks.0.attn.qkv_proj.lora_B.weight": ("BF16", [16128, 192]),
                    "proj_out.weight": ("BF16", [32, 96, 5376]),
                },
            )
            r_pdd = inspect_h3_lora_header(p_raw_pdd)
            self.assertFalse(r_pdd["valid_tela_lora"])

            # Legacy single-file combined format remains backwards-compatible
            p_adapted_pdd = root / "minimax_h3_fl2va_pdd_acc_8step_tela.safetensors"
            _write_fake_safetensors(
                p_adapted_pdd,
                {
                    "blocks.0.attn.qkv_proj.lora_A.weight": ("BF16", [192, 5376]),
                    "blocks.0.attn.qkv_proj.lora_B.weight": ("BF16", [16128, 192]),
                    "blocks.0.adaln_proj.linear.weight": ("BF16", [96768, 8]),
                    "blocks.0.adaln_proj.linear.bias": ("F32", [96768]),
                    "final_layer.video_out.weight": ("BF16", [3072, 5376]),
                    "final_layer.video_out.bias": ("F32", [3072]),
                    "final_layer.audio_out.weight": ("BF16", [32, 5376]),
                    "final_layer.audio_out.bias": ("F32", [32]),
                },
                meta={"tela_adapter_kind": "pdd_acc_8step", "base_role": "fl2va"},
            )
            r_ok = inspect_h3_lora_header(p_adapted_pdd)
            self.assertTrue(r_ok["valid_tela_lora"], r_ok)
            self.assertTrue(r_ok["requires_overlay_fold"])
            self.assertTrue(r_ok["is_pdd_acc"])
            self.assertEqual(r_ok["role"], "fl2va")

            # Split companion pair (backbone :branch + overlay :fold)
            models_root = root / "models"
            loras_dir = models_root / "loras"
            bb_name, comp_name = _make_split_adapter_pair(
                loras_dir,
                "minimax_h3_turbo_v4_step600_ema_fl2va_tela.safetensors",
                kind="larryvrh_turbo",
                role="fl2va",
            )
            r_bb = inspect_h3_lora_header(loras_dir / bb_name)
            self.assertTrue(r_bb["valid_tela_lora"], r_bb)
            self.assertTrue(r_bb["requires_overlay_fold"])
            self.assertTrue(r_bb["split_branch_ready"])
            self.assertFalse(r_bb["is_overlay_companion"])
            self.assertEqual(r_bb["overlay_companion"], comp_name)
            self.assertEqual(r_bb["role"], "fl2va")

            r_comp = inspect_h3_lora_header(loras_dir / comp_name)
            self.assertTrue(r_comp["valid_tela_lora"], r_comp)
            self.assertTrue(r_comp["is_overlay_companion"])

            scanned = scan_models_directory(models_root, gpu_cc=89)
            lora_map = {item["filename"]: item for item in scanned["available_loras"]}
            self.assertIn(bb_name, lora_map)
            self.assertNotIn(comp_name, lora_map)
            self.assertTrue(lora_map[bb_name]["split_branch_ready"])
            self.assertEqual(lora_map[bb_name]["overlay_companion"], comp_name)

            # Removing companion invalidates the split backbone entry cleanly
            (loras_dir / comp_name).unlink()
            r_missing = inspect_h3_lora_header(loras_dir / bb_name)
            self.assertFalse(r_missing["valid_tela_lora"])
            self.assertIn(comp_name, r_missing["reason"])

    def test_real_generated_adapters_pass_header_check(self) -> None:
        v_models = Path(r"V:\Tela_Models")
        v_loras = v_models / "loras"
        if not v_loras.is_dir():
            self.skipTest("V:\\Tela_Models\\loras not present")
        expected_adapters = (
            ("minimax_h3_fl2va_pdd_acc_8step_tela.safetensors", "fl2va", True),
            ("minimax_h3_ref2va_pdd_acc_8step_tela.safetensors", "ref2va", True),
            ("minimax_h3_turbo_v4_step600_ema_fl2va_tela.safetensors", "fl2va", False),
            ("minimax_h3_turbo_v4_step600_fl2va_tela.safetensors", "fl2va", False),
            ("minimax_h3_turbo_4step_ema_ckpt850_fl2va_tela.safetensors", "fl2va", False),
        )
        comp_names: set[str] = set()
        for fn, expected_role, expected_pdd in expected_adapters:
            p = v_loras / fn
            self.assertTrue(p.is_file(), f"Missing generated adapter {p}")
            res = inspect_h3_lora_header(p)
            self.assertTrue(res["valid_tela_lora"], f"{fn}: {res}")
            self.assertTrue(res["requires_overlay_fold"], fn)
            self.assertTrue(res["split_branch_ready"], fn)
            self.assertFalse(res["is_overlay_companion"], fn)
            self.assertEqual(res["overlay_companion"], f"{p.stem}_overlay.safetensors", fn)
            self.assertEqual(res["role"], expected_role, fn)
            self.assertEqual(res["is_pdd_acc"], expected_pdd, fn)

            comp_p = v_loras / res["overlay_companion"]
            self.assertTrue(comp_p.is_file(), f"Missing companion {comp_p}")
            comp_res = inspect_h3_lora_header(comp_p)
            self.assertTrue(comp_res["valid_tela_lora"], f"{comp_p}: {comp_res}")
            self.assertTrue(comp_res["is_overlay_companion"], comp_p.name)
            comp_names.add(comp_p.name)

        scanned = scan_models_directory(v_models, gpu_cc=89)
        listed_names = {item["filename"] for item in scanned["available_loras"]}
        for fn, _, _ in expected_adapters:
            self.assertIn(fn, listed_names)
        self.assertTrue(listed_names.isdisjoint(comp_names), f"Companion leaked into list: {listed_names & comp_names}")

    def test_family_inference_and_auto_checkpoint_selection(self) -> None:
        self.assertEqual(studio_app.infer_lora_family("minimax_h3_fl2va_pdd_acc_8step_tela.safetensors"), "pdd_acc")
        self.assertEqual(studio_app.infer_lora_family("minimax_h3_turbo_v4_step600_ema_fl2va_tela.safetensors"), "larryvrh_turbo")
        self.assertEqual(studio_app.infer_lora_family("minimax_h3_turbo_4step_ema_ckpt850_fl2va_tela.safetensors"), "larryvrh_turbo_4step")

        models_dir = Path(r"V:\Tela_Models")
        extra_roots = [Path(r"M:\Models")]
        if (models_dir / "loras" / "minimax_h3_turbo_v4_step600_ema_fl2va_tela.safetensors").is_file() and extra_roots[0].is_dir():
            ckpt, lora = studio_app.resolve_auto_checkpoint_and_lora(
                str(models_dir),
                "auto",
                "minimax_h3_turbo_v4_step600_ema_fl2va_tela.safetensors",
                "fl2va",
                gpu_cc=89,
                extra_roots=extra_roots,
            )
            self.assertEqual(studio_app.infer_ckpt_precision(ckpt), "int8", ckpt)
            self.assertEqual(studio_app.infer_ckpt_role(ckpt), "fl2va", ckpt)
            self.assertEqual(lora, "minimax_h3_turbo_v4_step600_ema_fl2va_tela.safetensors")

            ckpt_auto_v4, lora_auto_v4 = studio_app.resolve_auto_checkpoint_and_lora(
                str(models_dir),
                "auto",
                "auto_larryvrh_v4",
                "fl2va",
                gpu_cc=89,
                extra_roots=extra_roots,
            )
            self.assertIn(studio_app.infer_ckpt_precision(ckpt_auto_v4), ("int8", "bf16"), ckpt_auto_v4)
            self.assertEqual(studio_app.infer_ckpt_role(ckpt_auto_v4), "fl2va", ckpt_auto_v4)
            self.assertEqual(lora_auto_v4, "minimax_h3_turbo_v4_step600_ema_fl2va_tela.safetensors")

            ckpt_pdd, _ = studio_app.resolve_auto_checkpoint_and_lora(
                str(models_dir),
                "auto",
                "minimax_h3_ref2va_pdd_acc_8step_tela.safetensors",
                "ref2va",
                gpu_cc=89,
                extra_roots=extra_roots,
            )
            self.assertEqual(studio_app.infer_ckpt_precision(ckpt_pdd), "int8", ckpt_pdd)
            self.assertEqual(studio_app.infer_ckpt_role(ckpt_pdd), "ref2va", ckpt_pdd)

    def test_select_quant_and_lora_flags_for_overlay_adapters_and_quality_defaults(self) -> None:
        # Legacy single-file fallback when models_dir has no companion file
        with tempfile.TemporaryDirectory() as empty_td:
            (Path(empty_td) / "loras").mkdir(parents=True, exist_ok=True)
            flags_pdd = studio_app.select_quant_and_lora_flags(
                "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
                "minimax_h3_fl2va_pdd_acc_8step_tela.safetensors",
                24.0,
                "auto",
                gpu_cc=89,
                models_dir=empty_td,
            )
            self.assertIn("dit=int8", flags_pdd)
            self.assertIn("vae-video-enc=fp16", flags_pdd)
            self.assertIn("vae-video-dec=int8:bf16", flags_pdd)
            self.assertIn("minimax_h3_fl2va_pdd_acc_8step_tela.safetensors:1:fold", flags_pdd)
            self.assertEqual(flags_pdd[flags_pdd.index("--spark") + 1], "off")
            self.assertEqual(flags_pdd[flags_pdd.index("--sampler") + 1], "euler")
            self.assertEqual(flags_pdd[flags_pdd.index("--cfg") + 1], "1.0")
            self.assertEqual(flags_pdd[flags_pdd.index("--shift") + 1], "12/3")
            self.assertEqual(flags_pdd[flags_pdd.index("--steps") + 1], "8")

            flags_v4 = studio_app.select_quant_and_lora_flags(
                "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
                "minimax_h3_turbo_v4_step600_ema_fl2va_tela.safetensors",
                24.0,
                "auto",
                gpu_cc=89,
                models_dir=empty_td,
            )
            self.assertIn("minimax_h3_turbo_v4_step600_ema_fl2va_tela.safetensors:1:fold", flags_v4)
            self.assertEqual(flags_v4[flags_v4.index("--steps") + 1], "6")
            self.assertEqual(flags_v4[flags_v4.index("--shift") + 1], "12/3")
            self.assertEqual(flags_v4[flags_v4.index("--spark") + 1], "off")

            flags_4step = studio_app.select_quant_and_lora_flags(
                "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
                "minimax_h3_turbo_4step_ema_ckpt850_fl2va_tela.safetensors",
                24.0,
                "auto",
                gpu_cc=89,
                models_dir=empty_td,
            )
            self.assertEqual(flags_4step[flags_4step.index("--steps") + 1], "4")
            self.assertEqual(flags_4step[flags_4step.index("--spark") + 1], "off")

            with self.assertRaises(RuntimeError):
                studio_app.select_quant_and_lora_flags(
                    "minimax-h3-fl2va-int4.safetensors",
                    "minimax_h3_fl2va_pdd_acc_8step_tela.safetensors",
                    24.0,
                    "auto",
                    gpu_cc=89,
                    models_dir=empty_td,
                )

        # Split companion adapters (overlay :fold + backbone :branch)
        with tempfile.TemporaryDirectory() as td:
            mroot = Path(td)
            loras_dir = mroot / "loras"
            pdd_bb, pdd_ov = _make_split_adapter_pair(
                loras_dir, "minimax_h3_fl2va_pdd_acc_8step_tela.safetensors", kind="pdd_acc_8step"
            )
            v4_bb, v4_ov = _make_split_adapter_pair(
                loras_dir, "minimax_h3_turbo_v4_step600_ema_fl2va_tela.safetensors", kind="larryvrh_turbo"
            )
            t4_bb, t4_ov = _make_split_adapter_pair(
                loras_dir, "minimax_h3_turbo_4step_ema_ckpt850_fl2va_tela.safetensors", kind="larryvrh_turbo_4step"
            )

            for bb, ov, expected_steps in (
                (pdd_bb, pdd_ov, "8"),
                (v4_bb, v4_ov, "6"),
                (t4_bb, t4_ov, "4"),
            ):
                sp_flags = studio_app.select_quant_and_lora_flags(
                    "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
                    bb,
                    24.0,
                    "auto",
                    gpu_cc=89,
                    models_dir=str(mroot),
                )
                lora_args = _extract_flag_values(sp_flags, "--lora")
                self.assertEqual(lora_args, [f"{ov}:1:fold", f"{bb}:1:branch"], bb)
                self.assertEqual(sp_flags[sp_flags.index("--spark") + 1], "off", bb)
                self.assertEqual(sp_flags[sp_flags.index("--steps") + 1], expected_steps, bb)

            # Explicit fold overrides backbone only, companion remains :1:fold
            fold_flags = studio_app.select_quant_and_lora_flags(
                "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
                v4_bb,
                24.0,
                "auto",
                gpu_cc=89,
                lora_mode="fold",
                models_dir=str(mroot),
            )
            self.assertEqual(_extract_flag_values(fold_flags, "--lora"), [f"{v4_ov}:1:fold", f"{v4_bb}:1:fold"])

            with self.assertRaises(RuntimeError):
                studio_app.select_quant_and_lora_flags(
                    "minimax-h3-fl2va-int4.safetensors",
                    pdd_bb,
                    24.0,
                    "auto",
                    gpu_cc=89,
                    models_dir=str(mroot),
                )

        # Standard LoRA defaults to lossless :branch on INT8/BF16 + Spark OFF for 8 steps
        std_flags = studio_app.select_quant_and_lora_flags(
            "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
            "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors",
            24.0,
            "auto",
            gpu_cc=89,
            lora_mode="auto",
        )
        self.assertEqual(
            _extract_flag_values(std_flags, "--lora"),
            ["minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors:1:branch"],
        )
        self.assertEqual(std_flags[std_flags.index("--spark") + 1], "off")

        # Explicit attn_quant="f16" emits attn-dense=f16
        f16_flags = studio_app.select_quant_and_lora_flags(
            "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
            "none",
            24.0,
            "auto",
            gpu_cc=89,
            attn_quant="f16",
        )
        self.assertIn("attn-dense=f16", _extract_flag_values(f16_flags, "--quant"))

        # Quality policy enables dense f16 attention, FP16 VAE enc, BF16 VAE dec, and disables Spark
        qual_flags = studio_app.select_quant_and_lora_flags(
            "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
            "none",
            24.0,
            "quality",
            gpu_cc=89,
        )
        qual_quants = _extract_flag_values(qual_flags, "--quant")
        self.assertIn("attn-dense=f16", qual_quants)
        self.assertIn("vae-video-enc=fp16", qual_quants)
        self.assertIn("vae-video-dec=int8:bf16", qual_quants)
        self.assertEqual(qual_flags[qual_flags.index("--spark") + 1], "off")

        # Auto policy on 24GB preserves Spark ON for long 25-step unaccelerated renders
        long_auto_flags = studio_app.select_quant_and_lora_flags(
            "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
            "none",
            24.0,
            "auto",
            gpu_cc=89,
        )
        long_quants = _extract_flag_values(long_auto_flags, "--quant")
        self.assertIn("vae-video-enc=fp16", long_quants)
        self.assertIn("vae-video-dec=int8:bf16", long_quants)
        self.assertEqual(long_auto_flags[long_auto_flags.index("--spark") + 1], "on")

        # Speed policy trades VAE precision back to INT8 and keeps Spark ON
        speed_flags = studio_app.select_quant_and_lora_flags(
            "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
            "none",
            24.0,
            "speed",
            gpu_cc=89,
        )
        speed_quants = _extract_flag_values(speed_flags, "--quant")
        self.assertNotIn("vae-video-enc=fp16", speed_quants)
        self.assertIn("vae-video-dec=int8", speed_quants)
        self.assertEqual(speed_flags[speed_flags.index("--spark") + 1], "on")

    def test_swiglu_quant_quality_opt_out_and_warm_server_translation(self) -> None:
        base = studio_app.select_quant_and_lora_flags(
            "minimax_h3_fl2va_pruned_int8_convrot.safetensors", "none", 24.0, "quality", gpu_cc=89
        )
        self.assertNotIn("--swiglu-quant", base)
        off_flags = studio_app.select_quant_and_lora_flags(
            "minimax_h3_fl2va_pruned_int8_convrot.safetensors", "none", 24.0, "quality", gpu_cc=89, swiglu_quant="off"
        )
        self.assertEqual(off_flags[off_flags.index("--swiglu-quant") + 1], "off")

        orig = studio_app.tela_supports_cli_flag
        try:
            studio_app.tela_supports_cli_flag = lambda flag: flag == "--swiglu-quant"
            self.assertEqual(studio_app._auto_swiglu_quant("quality", "minimax_h3_fl2va_pruned_int8_convrot.safetensors"), "off")
            self.assertEqual(studio_app._auto_swiglu_quant("quality", "minimax-h3-fl2va-int4.safetensors"), "auto")
            self.assertEqual(studio_app._auto_swiglu_quant("auto", "minimax_h3_fl2va_pruned_int8_convrot.safetensors"), "auto")
            studio_app.tela_supports_cli_flag = lambda flag: False
            self.assertEqual(studio_app._auto_swiglu_quant("quality", "minimax_h3_fl2va_pruned_int8_convrot.safetensors"), "auto")
        finally:
            studio_app.tela_supports_cli_flag = orig

        from studio.warm_server import cli_cmd_to_serve_request

        cmd = [
            "tela.exe", "render", "--checkpoint", "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
            "--swiglu-quant", "off", "--size", "896x512", "--frames", "22", "--prompt", "waves",
            "-o", r"V:\Tela_Output\videos\x.mp4",
        ]
        tr = cli_cmd_to_serve_request(cmd, active_device=0)
        self.assertTrue(tr.supported, tr.reason)
        self.assertIn("swiglu-quant=off", tr.payload["options"])

    def test_draft_recipe_compiles_dense_fp8_flags(self) -> None:
        rec = next(r for r in studio_app.BUILTIN_RECIPES if r["id"] == "builtin_larryvrh_v4_speed")
        p = rec["params"]
        self.assertEqual((p["prefer_precision"], p["lora"], p["spark_mode"], p["attn_quant"], p["vae_dec_quant"]),
                         ("int8", "auto_larryvrh_v4", "off", "fp8", "int8"))
        flags = studio_app.select_quant_and_lora_flags(
            "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
            "minimax_h3_turbo_v4_step600_ema_fl2va_tela.safetensors",
            24.0,
            "quality",
            gpu_cc=89,
            attn_quant=p["attn_quant"],
            vae_dec_quant=p["vae_dec_quant"],
            spark_mode=p["spark_mode"],
            steps=p["steps"],
        )
        quants = _extract_flag_values(flags, "--quant")
        self.assertIn("attn=fp8", quants)
        self.assertNotIn("attn-dense=f16", quants)
        self.assertIn("vae-video-dec=int8", quants)
        self.assertEqual(_extract_flag_values(flags, "--spark"), ["off"])
        html = (ROOT_DIR / "studio" / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn("p.lora === 'auto_larryvrh_v4'", html)
        self.assertIn("activeRecipeParam('attn_quant')", html)

    def test_int4_base_uses_adaln_diff_companion_as_branch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            mroot = Path(td)
            loras_dir = mroot / "loras"
            bb, ov = _make_split_adapter_pair(
                loras_dir, "minimax_h3_turbo_v4_step600_ema_fl2va_tela.safetensors", kind="larryvrh_turbo"
            )
            with self.assertRaises(RuntimeError):
                studio_app.select_quant_and_lora_flags(
                    "minimax-h3-fl2va-int4.safetensors", bb, 24.0, "speed", gpu_cc=89, models_dir=str(mroot)
                )
            diff_name = f"{Path(bb).stem}_adaln_diff.safetensors"
            _write_fake_safetensors(
                loras_dir / diff_name,
                {
                    "blocks.0.adaln_proj.linear.diff": ("F32", [96768, 8]),
                    "blocks.0.adaln_proj.linear.diff_b": ("F32", [96768]),
                },
                meta={"tela_companion_role": "adaln_diff_only", "base_role": "fl2va"},
                min_size=1024 * 1024 + 64,
            )
            info = inspect_h3_lora_header(loras_dir / bb)
            self.assertEqual(info["adaln_diff_companion"], diff_name)
            dinfo = inspect_h3_lora_header(loras_dir / diff_name)
            self.assertTrue(dinfo["valid_tela_lora"] and dinfo["is_overlay_companion"], dinfo)
            names = {x["filename"] for x in scan_models_directory(mroot, gpu_cc=89)["available_loras"]}
            self.assertIn(bb, names)
            self.assertNotIn(diff_name, names)
            self.assertNotIn(ov, names)

            flags = studio_app.select_quant_and_lora_flags(
                "minimax-h3-fl2va-int4.safetensors", bb, 24.0, "speed", gpu_cc=89, models_dir=str(mroot)
            )
            self.assertIn("dit=w4a8", flags)
            self.assertEqual(_extract_flag_values(flags, "--lora"), [f"{diff_name}:1:branch", f"{bb}:1:branch"])
            int8_flags = studio_app.select_quant_and_lora_flags(
                "minimax_h3_fl2va_pruned_int8_convrot.safetensors", bb, 24.0, "speed", gpu_cc=89, models_dir=str(mroot)
            )
            self.assertEqual(_extract_flag_values(int8_flags, "--lora"), [f"{ov}:1:fold", f"{bb}:1:branch"])

    def test_quality_is_default_vram_policy(self) -> None:
        import inspect

        src = inspect.getsource(studio_app.load_config)
        self.assertIn('"vram_policy": "quality"', src)
        html = (ROOT_DIR / "studio" / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<option value="quality" selected>', html)
        self.assertIn("c.vram_policy || 'quality'", html)


if __name__ == "__main__":
    unittest.main()
