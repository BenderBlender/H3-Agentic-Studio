"""Shared native `tela.exe` flag composer and conflict checker for `tela.video` and `tela.image`."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from .status import make_feature


_QUANT_CSV_RE = re.compile(r"^[a-z0-9:_-]+$")


def collect_subsystem_features_and_validate(
    *,
    is_image: bool,
    ckpt_prec: str,
    use_x2_runner: bool,
    has_cnet: bool,
    engine_cfg: dict[str, Any] | None,
    sampler_cfg: dict[str, Any] | None,
    adapters: dict[str, Any] | None,
    inpaint: dict[str, Any] | None,
    expert: dict[str, Any] | None,
    has_other_loras: bool,
    total_steps: int = 8,
    has_fl_frames: bool = False,
) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    """Validate cross-subsystem engine rules and synthesize concise status chips."""
    feats: list[dict[str, Any]] = []
    warnings: list[str] = []
    errs: list[str] = []

    ec = engine_cfg if isinstance(engine_cfg, dict) else {}
    sc = sampler_cfg if isinstance(sampler_cfg, dict) else {}
    ad = adapters if isinstance(adapters, dict) else {}
    inp = inpaint if isinstance(inpaint, dict) else {}
    exp = expert if isinstance(expert, dict) else {}

    # Engine Config chips & validations
    if ec:
        te_name = Path(str(ec.get("text_encoder") or "auto")).stem
        if str(ec.get("text_encoder") or "auto").lower() != "auto":
            feats.append(make_feature("text_enc", f"Text: {te_name[:18]}", "on", reason=str(ec.get("text_encoder"))))
        sc_mode = str(ec.get("step_cache") or "off").lower()
        if sc_mode != "off":
            if has_cnet:
                errs.append(f"ControlNet Union 2.0 несовместим с Step Cache ({sc_mode}) — установите Step Cache = off.")
                feats.append(make_feature("step_cache", f"StepCache: {sc_mode}", "incompatible"))
            else:
                feats.append(make_feature("step_cache", f"StepCache: {sc_mode}", "on"))
        cg = str(ec.get("cuda_graph") or "auto").lower()
        if cg != "auto":
            feats.append(make_feature("cuda_graph", f"CUDA Graph: {cg.upper()}", "on" if cg == "on" else "off"))
        q_tags = []
        for k, lbl in (("dit_quant", "DiT"), ("attn_quant", "Attn"), ("text_quant", "Txt")):
            val = str(ec.get(k) or "auto").lower()
            if val != "auto":
                q_tags.append(f"{lbl}={val}")
        if q_tags:
            feats.append(make_feature("quant", " ".join(q_tags[:3]), "on"))
        stau = float(ec.get("spark_tau")) if ec.get("spark_tau") is not None else -1.0
        if stau != -1.0 and stau <= 0.0:
            errs.append("Spark Tau (--spark-tau) должен быть > 0 (либо -1 для авто).")
        stopk = float(ec.get("spark_topk") or 0.0)
        if stopk >= 1.0:
            errs.append("Spark Top-K (--spark-topk) должен быть строго в диапазоне (0, 1) (либо 0 для авто).")
        glim = int(ec.get("gpu_limit") or 0)
        if 0 < glim < 10 or glim > 100:
            errs.append("GPU Duty Limit (--gpu-limit) должен быть 10..100% (либо 0 для авто).")

    # Sampler Config chips & validations
    if sc:
        samp = str(sc.get("sampler") or "auto").lower()
        if samp != "auto":
            feats.append(make_feature("sampler", f"Sampler: {samp}", "on"))
        wf_n = int(sc.get("window_frames") or 0)
        if wf_n > 0:
            if has_cnet:
                errs.append("ControlNet Union 2.0 требует 1 окно (установите window_frames = 0).")
            else:
                feats.append(make_feature("windows", f"Окна: {wf_n}f", "on"))
        neg_p = str(sc.get("prompt_neg") or "").strip()
        if neg_p:
            if neg_p.startswith("@"):
                errs.append("Негативный промт не может начинаться с '@' (чтение файлов запрещено).")
            else:
                feats.append(make_feature("neg_prompt", "Neg-промт: ON", "on"))
        if str(sc.get("remake") or "off").lower() == "on":
            feats.append(make_feature("remake", "Viggle Remake: ON", "on"))

    # Adapters (CodecOPSD, PCRG, DnA, SelfLift, RefMod, Dial, DWD)
    if ad:
        rtok = str(ad.get("ref_tokens") or "full").lower()
        rcache = str(ad.get("ref_cache") or "off").lower()
        rdrop = float(ad.get("ref_drop") or 0.0)
        pcrg_sig = float(ad.get("ref_pcrg_sigma") or 0.0)
        if rtok != "full":
            bad = False
            if has_cnet and rtok in ("codec", "pcrg"):
                errs.append(f"ControlNet Union 2.0 несовместим с --ref-tokens {rtok} — установите Full (full).")
                bad = True
            if sc and int(sc.get("window_frames") or 0) > 0:
                errs.append(f"Режим {rtok.upper()} взаимно исключён с оконным рендером (window_frames > 0).")
                bad = True
            if rtok == "codec" and ad.get("codec_error"):
                errs.append(str(ad["codec_error"]))
                bad = True
            if rtok == "pcrg" and pcrg_sig > 0 and not (0.0 < rdrop < 1.0):
                errs.append("PCRG с явным Sigma (--ref-tokens pcrg:drop:sigma) требует 0 < Drop < 1.")
                bad = True
            feats.append(make_feature(
                "ref_tokens",
                f"Ref: {rtok.upper()}" + (f" ({rdrop:g})" if rdrop > 0 else ""),
                "incompatible" if bad else "on",
            ))
        if rcache != "off":
            if has_cnet:
                errs.append(f"ControlNet Union 2.0 несовместим с Ref Cache ({rcache}).")
                feats.append(make_feature("ref_cache", f"DnA Cache: {rcache}", "incompatible"))
            else:
                feats.append(make_feature("ref_cache", f"DnA Cache: {rcache.upper()}", "on"))
        if ad.get("selflift_enabled"):
            sl_scale = float(ad["selflift_scale"]) if ad.get("selflift_scale") is not None else 2.0
            sl_den = float(ad["selflift_denoise"]) if ad.get("selflift_denoise") is not None else 0.6
            sl_split = int(ad["selflift_split_step"]) if ad.get("selflift_split_step") is not None else 6
            sl_bad = False
            if use_x2_runner or is_image:
                errs.append("SelfLift 3D латентный апскейлер несовместим с X2/HyperVAE или режимом статики H3 Image.")
                sl_bad = True
            elif ad.get("selflift_error"):
                errs.append(str(ad["selflift_error"]))
                sl_bad = True
            elif sl_scale <= 1.0:
                errs.append("Масштаб SelfLift должен быть больше 1.0 (например, 1.5 или 2.0).")
                sl_bad = True
            elif not (0.0 < sl_den <= 1.0):
                errs.append("Denoise SelfLift должен быть в диапазоне (0, 1].")
                sl_bad = True
            elif sl_split > 0 and total_steps > 0 and sl_split >= total_steps:
                errs.append(f"SelfLift Split Step ({sl_split}) должен быть строго меньше числа шагов ({total_steps}), либо 0 для режима :xScale:denoise.")
                sl_bad = True
            feats.append(make_feature("selflift", f"SelfLift ×{sl_scale:g}", "incompatible" if sl_bad else "on"))
        if ad.get("dwd_path"):
            dwd_ok = ckpt_prec in ("auto", "int8", "bf16") and not has_other_loras and not use_x2_runner
            if ckpt_prec not in ("auto", "int8", "bf16"):
                errs.append(f"pi-H3 DWD требует INT8 или BF16 чекпоинт (сейчас: {ckpt_prec.upper()}).")
            if has_other_loras:
                errs.append("pi-H3 DWD нельзя совмещать с дополнительными LoRA — установите LoRA = none.")
            if use_x2_runner:
                errs.append("pi-H3 DWD несовместим с X2 Detail / HyperVAE декодером.")
            feats.append(make_feature("dwd", "pi-H3 DWD", "on" if dwd_ok else "incompatible"))
        rm_count = len(ad.get("refmods") or []) + int(ad.get("refmod_pending_count") or 0)
        if rm_count:
            feats.append(make_feature("refmod", f"RefMod: {rm_count}", "on"))
        if ad.get("dial_path"):
            feats.append(make_feature("dial", "Steering Dial: ON", "on"))

    # Inpaint / FaceFix
    if inp:
        has_canvas = bool(inp.get("canvas_path") or inp.get("canvas_pending") or inp.get("pending"))
        has_mask = bool(inp.get("mask_path") or inp.get("mask_pending"))
        in_bad = False
        if has_cnet:
            errs.append("ControlNet Union 2.0 несовместим с Inpaint / Canvas / Mask / FaceFix.")
            in_bad = True
        if use_x2_runner:
            errs.append("Inpaint / Canvas редактирование несовместимо с X2 Detail VAE — выберите Native VAE.")
            in_bad = True
        if has_mask and not has_canvas:
            errs.append("Маска (--mask) требует подключённый Canvas (--canvas).")
            in_bad = True
        if inp.get("facefix"):
            if not has_canvas or not has_mask:
                errs.append("FaceFix в Tela 0.5.20 требует одновременного подключения Canvas И Mask.")
                in_bad = True
            if has_fl_frames or bool((sc or {}).get("pins")) or str((sc or {}).get("remake") or "off").lower() == "on":
                errs.append("FaceFix нельзя совмещать с First/Last Frame (FL2VA), Keyframe Pins или Viggle Remake.")
                in_bad = True
        in_ok = not in_bad and bool(has_canvas)
        lbl = "Inpaint + FaceFix" if inp.get("facefix") else "Inpaint Canvas"
        if inp.get("error"):
            errs.append(str(inp["error"]))
            in_bad = True
        feats.append(make_feature("inpaint", lbl, "incompatible" if in_bad else ("on" if in_ok else "warn")))

    # Expert flags
    if exp:
        for e in exp.get("errors") or ():
            errs.append(str(e))
        for w in exp.get("warnings") or ():
            warnings.append(str(w))
        toks = exp.get("tokens") or []
        if toks:
            feats.append(make_feature("expert", f"Expert: {len(toks)} арг.", "on" if not (exp.get("errors")) else "incompatible"))

    return feats, warnings, errs


def append_subsystem_cli_flags(
    cmd: list[str],
    *,
    is_image: bool,
    has_cnet: bool,
    engine_cfg: dict[str, Any] | None,
    sampler_cfg: dict[str, Any] | None,
    adapters: dict[str, Any] | None,
    inpaint: dict[str, Any] | None,
    expert: dict[str, Any] | None,
    has_lora_none: bool,
    total_steps: int = 8,
) -> list[str]:
    """Append validated CLI flags for all connected Tela subsystem descriptors onto `cmd`."""
    ec = engine_cfg if isinstance(engine_cfg, dict) else {}
    sc = sampler_cfg if isinstance(sampler_cfg, dict) else {}
    ad = adapters if isinstance(adapters, dict) else {}
    inp = inpaint if isinstance(inpaint, dict) else {}
    exp = expert if isinstance(expert, dict) else {}

    # Engine Config
    te = str(ec.get("text_encoder") or "").strip()
    if te and te.lower() != "auto":
        cmd.extend(["--text-encoder", te])
    if ec.get("audio_vae") and str(ec["audio_vae"]).lower() != "auto":
        cmd.extend(["--audio-vae", str(ec["audio_vae"])])
    for part, key in (
        ("dit", "dit_quant"),
        ("attn", "attn_quant"),
        ("text", "text_quant"),
        ("vae-video-enc", "vae_enc_quant"),
        ("vae-video-dec", "vae_dec_quant"),
    ):
        val = str(ec.get(key) or "auto").strip().lower()
        if val != "auto" and _QUANT_CSV_RE.match(val):
            eff_part = "attn-dense" if (part == "attn" and val == "f16") else part
            cmd.extend(["--quant", f"{eff_part}={val}"])

    if not has_cnet:
        step_cache = str(ec.get("step_cache") or "off").strip().lower()
        if step_cache != "off":
            cmd.extend(["--step-cache", step_cache])
            thresh = float(ec.get("step_cache_thresh") or 0.0)
            if thresh > 0:
                cmd.extend(["--step-cache-thresh", f"{thresh:g}"])

    for flag, key in (
        ("--cuda-graph", "cuda_graph"),
        ("--swiglu-quant", "swiglu_quant"),
        ("--qkv-chunk", "qkv_chunk"),
        ("--preload-codecs", "preload_codecs"),
        ("--spark-reblock-reuse", "spark_reblock_reuse"),
    ):
        v = str(ec.get(key) or "auto").strip().lower()
        if v in ("on", "off"):
            cmd.extend([flag, v])

    if ec.get("spark_tau") is not None and float(ec["spark_tau"]) > 0:
        cmd.extend(["--spark-tau", f"{float(ec['spark_tau']):g}"])
    if ec.get("spark_warmup") is not None and float(ec["spark_warmup"]) >= 0:
        cmd.extend(["--spark-warmup", f"{float(ec['spark_warmup']):g}"])
    if int(ec.get("spark_min_rows") or 0) > 0:
        cmd.extend(["--spark-min-rows", str(int(ec["spark_min_rows"]))])
    if ec.get("spark_topk") is not None and 0.0 < float(ec["spark_topk"]) < 1.0:
        cmd.extend(["--spark-topk", f"{float(ec['spark_topk']):g}"])
    if ec.get("vram_budget") and str(ec["vram_budget"]).lower() != "auto":
        cmd.extend(["--vram-budget", str(ec["vram_budget"])])
    if int(ec.get("gpu_limit") or 0) >= 10:
        cmd.extend(["--gpu-limit", str(int(ec["gpu_limit"]))])
    if ec.get("crf") is not None and int(ec["crf"]) != 16:
        cmd.extend(["--crf", str(int(ec["crf"]))])
    if ec.get("pix_fmt") in ("yuv420p", "yuv444p") and ec["pix_fmt"] != "yuv420p":
        cmd.extend(["--pix-fmt", ec["pix_fmt"]])

    # Sampler Config
    if sc.get("sampler") and str(sc["sampler"]).lower() != "auto":
        cmd.extend(["--sampler", str(sc["sampler"])])
    neg_p = str(sc.get("prompt_neg") or "").strip()
    if neg_p:
        if neg_p.startswith("@"):
            raise ValueError("Негативный промт не может начинаться с '@'")
        cmd.extend(["--prompt-neg", neg_p])
    if str(sc.get("knots") or "").strip():
        cmd.extend(["--knots", str(sc["knots"]).strip()])
    if str(sc.get("shift") or "").strip():
        cmd.extend(["--shift", str(sc["shift"]).strip()])
    if not is_image and not has_cnet:
        wf_n = int(sc.get("window_frames") or 0)
        if wf_n > 0:
            cmd.extend(["--window-frames", str(wf_n)])
            wo_n = int(sc["window_overlap"]) if sc.get("window_overlap") is not None else 39
            cmd.extend(["--window-overlap", str(wo_n)])
        if sc.get("window_blend") and str(sc["window_blend"]).lower() != "auto":
            cmd.extend(["--window-blend", str(sc["window_blend"])])
        if sc.get("window_rope") in ("local", "global") and sc["window_rope"] != "local":
            cmd.extend(["--window-rope", sc["window_rope"]])
    if str(sc.get("pins") or "").strip():
        cmd.extend(["--pins", str(sc["pins"]).strip()])
        if sc.get("keyframe_until") is not None:
            cmd.extend(["--keyframe-until", f"{float(sc['keyframe_until']):g}"])
    if str(sc.get("remake") or "off").lower() == "on":
        cmd.extend(["--remake", "on"])
    amask = str(sc.get("audio_mask") or "").strip()
    if amask and amask.lower() not in ("off", "none") and not is_image:
        cmd.extend(["--audio-mask", amask])

    # Adapters (CodecOPSD, PCRG, DnA, SelfLift, RefMod, Dial, DWD)
    rtok = str(ad.get("ref_tokens") or "full").strip().lower()
    if rtok == "codec":
        codec_p = str(ad.get("codec_path") or "").strip()
        if codec_p:
            # Drop any conflicting --lora none when attaching CodecOPSD:1:ref
            if has_lora_none and "--lora" in cmd:
                i = cmd.index("--lora")
                if i + 1 < len(cmd) and cmd[i + 1] == "none":
                    del cmd[i:i + 2]
            cmd.extend(["--lora", f"{codec_p}:1:ref"])
        drop = float(ad.get("ref_drop") or 0.0)
        cmd.extend(["--ref-tokens", f"codec:{drop:g}" if drop > 0 else "codec"])
    elif rtok == "pcrg":
        drop = float(ad.get("ref_drop") or 0.0)
        sig = float(ad.get("ref_pcrg_sigma") or 0.0)
        if drop > 0 and sig > 0:
            cmd.extend(["--ref-tokens", f"pcrg:{drop:g}:{sig:g}"])
        elif drop > 0:
            cmd.extend(["--ref-tokens", f"pcrg:{drop:g}"])
        else:
            cmd.extend(["--ref-tokens", "pcrg"])

    if ad.get("ref_mask_path"):
        cmd.extend(["--ref-mask", str(ad["ref_mask_path"])])
    if str(ad.get("ref_vlm_drop") or "auto").lower() in ("on", "off"):
        cmd.extend(["--ref-vlm-drop", str(ad["ref_vlm_drop"]).lower()])
    if not has_cnet:
        rcache = str(ad.get("ref_cache") or "off").lower()
        if rcache != "off":
            cmd.extend(["--ref-cache", rcache])

    if ad.get("selflift_enabled") and ad.get("selflift_path"):
        s1 = int(ad["selflift_split_step"]) if ad.get("selflift_split_step") is not None else 6
        scale = float(ad["selflift_scale"]) if ad.get("selflift_scale") is not None else 2.0
        denoise = float(ad["selflift_denoise"]) if ad.get("selflift_denoise") is not None else 0.6
        if s1 > 0:
            s2 = max(1, int(total_steps or 8) - s1)
            spec = f"{ad['selflift_path']}:{s1}+{s2}:x{scale:g}"
        else:
            spec = f"{ad['selflift_path']}:x{scale:g}:denoise={denoise:g}"
        cmd.extend(["--latent-upscaler", spec])

    for rm in ad.get("refmods") or ():
        if isinstance(rm, dict) and rm.get("path"):
            rstr = float(rm["strength"]) if rm.get("strength") is not None else 1.0
            rcop = int(rm["copies"]) if rm.get("copies") is not None else 1
            cmd.extend(["--refmod", f"{rm['path']}:{rstr:g}:{rcop}"])
    if ad.get("dial_path"):
        dstr = float(ad["dial_strength"]) if ad.get("dial_strength") is not None else 1.0
        dspec = f"{ad['dial_path']}:{dstr:g}" + (":hold" if ad.get("dial_hold") else "")
        cmd.extend(["--dial", dspec])
    if ad.get("dwd_path"):
        cmd.extend(["--dwd-adapter", str(ad["dwd_path"])])

    # Inpaint / FaceFix
    if inp.get("canvas_path"):
        cmd.extend(["--canvas", str(inp["canvas_path"])])
        if inp.get("denoise") is not None:
            cmd.extend(["--denoise", f"{float(inp['denoise']):g}"])
        if str(inp.get("diff_diffusion") or "auto").lower() in ("on", "off"):
            cmd.extend(["--diff-diffusion", str(inp["diff_diffusion"]).lower()])
    if inp.get("mask_path"):
        mspec = str(inp["mask_path"])
        if inp.get("mask_invert"):
            mspec += ":invert"
        if int(inp.get("mask_grow") or 0) > 0:
            mspec += f":grow={int(inp['mask_grow'])}"
        if int(inp.get("mask_feather") or 0) > 0:
            mspec += f":feather={int(inp['mask_feather'])}"
        cmd.extend(["--mask", mspec])
    if inp.get("facefix"):
        cmd.append("--facefix")

    # Validated future / expert flags
    if exp.get("tokens"):
        cmd.extend(list(exp["tokens"]))
    return cmd
