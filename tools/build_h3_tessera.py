"""Build isolated native Tessera + Regenerate v2 worker (`tela_tessera.exe`).

Extends the local sm89 Tela build (`_build/build-main-sm89`) via 3 copied source files
under `work/regenerate/tessera/bin/`, leaving `bin/tela.exe`, `tela_ic.exe`, and
`_build/tela-main/` completely untouched.

Capabilities gated strictly by explicit environment variables (zero effect otherwise):
  - `TELA_TESSERA_GUIDE=<path.safetensors>`:
      Loads tensor `"guide"` (`[1, 24, video_t, H/16, W/16]` float32) and injects it as
      an in-band `Kind::cond` keyframe (`minimax_keyframes` / `AddGuide` equivalent) at
      frame 0. `pack_windows` slices it cleanly per temporal window (`win.video_begin`).
  - `TELA_FULL_QWEN=1`:
      Sets `prompt_frames = 0` so Qwen3-VL samples the entire video guide (not just
      the first 124-frame window).
  - `TELA_SAVE_LATENT=<path.safetensors>`:
      Writes raw `dit_result.video` (`[1, 24, T, H, W]` float32, key `"video"`) right
      after `run_dit(...)` before VAE decode.
  - `TELA_SKIP_DECODE=1`:
      Skips VAE decode + codec prefetch and skips `write_clip` media export when
      running latent-only passes (pair with `TELA_SAVE_LATENT=<out.safetensors>`).
  - `TELA_DECODE_ONLY=1`:
      Skips `run_dit(...)` and decodes `s.canvas.encoded.latent` directly, eliminating
      the dummy DiT step (~3.4 min saved per Tessera decode).
"""

from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "_build/build-main-sm89"
SOURCE = ROOT / "_build/tela-main/native"
H3 = SOURCE / "src/models/h3"
DEST = ROOT / "work/regenerate/tessera/bin"

VCVARS = Path(r"C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat")

ENCODE_INJECT = r"""
  if (s.canvas.active || !s.refmod_blocks.empty()) {
    augmented = cond.source();
    if (s.canvas.active) augmented->canvas = s.canvas.encoded;
    if (!s.refmod_blocks.empty()) augmented->refmods = s.refmod_blocks;
    src_encoded = &*augmented;
  }
  if (const std::string t_guide = os::env_var("TELA_TESSERA_GUIDE"); !t_guide.empty()) {
    if (!augmented) {
      augmented = cond.source();
      src_encoded = &*augmented;
    }
    const Safetensors gf(std::filesystem::path(std::u8string(t_guide.begin(), t_guide.end())));
    engine::Keyframe kf;
    kf.frame_index = 0;
    kf.t = s.geometry.video_t;
    kf.h = s.geometry.height / 16;
    kf.w = s.geometry.width / 16;
    const auto& gv = expect_float(gf, "guide", {1, model::latent_channels, kf.t, kf.h, kf.w});
    kf.latent.resize(std::size_t(model::latent_channels) * kf.t * kf.h * kf.w);
    read_into(gf, "guide", kf.latent.data(), kf.latent.size());
    augmented->keyframes.push_back(std::move(kf));
    log("tessera_bin", std::format("inband_guide=on frame=0 grid={}x{}x{} bytes={}",
                                   s.geometry.video_t, s.geometry.height / 16, s.geometry.width / 16, gv.bytes));
  }"""

PACK_WINDOW_SLICE = r"""  const int win_px_begin = pixel_frame_start(win.video_begin), win_px_end = pixel_frame_start(win.video_begin + win.video_len);
  std::vector<PackedKeyframe> win_keyframes;
  for (std::size_t ki = 0; ki < e.keyframes.size(); ++ki) {
    const Keyframe& kf = e.keyframes[ki];
    if (is_windowed && kf.frame_index == 0 && kf.t == p.g.video_t) {
      const int cells = p.target.rows * p.target.cols;
      const std::size_t k_off = std::size_t(win.video_begin) * cells * k_row_floats;
      const std::size_t k_cnt = std::size_t(win.video_len) * cells * k_row_floats;
      win_keyframes.push_back({0, win.video_len, std::span<const float>(p.kf_rows[ki].data() + k_off, k_cnt)});
    } else if (kf.frame_index >= win_px_begin && kf.frame_index < win_px_end) {
      win_keyframes.push_back({kf.frame_index - win_px_begin, kf.t, p.kf_rows[ki]});
    }
  }"""

PIPELINE_PREFETCH_GUARD = r"""    const bool tess_skip_decode = (os::env_var("TELA_SKIP_DECODE") == "1");
    const bool tess_decode_only = (os::env_var("TELA_DECODE_ONLY") == "1");
    engine::Codecs::PrefetchGuard prep_guard;
    if (!in.request && !tess_skip_decode) {"""

PIPELINE_DIT_BLOCK = r"""    model::Result dit_result;
    if (tess_decode_only) {
      if (!s.canvas.active || s.canvas.encoded.empty())
        throw std::runtime_error("TELA_DECODE_ONLY=1 requires an active --canvas latent");
      dit_result.video = s.canvas.encoded.latent;
      if (s.wplan.is_windowed()) {
        s.request.video_t = s.wpacked.base_request.video_t;
        s.request.video_h = s.wpacked.base_request.video_h;
        s.request.video_w = s.wpacked.base_request.video_w;
        s.request.audio_t = s.wpacked.base_request.audio_t;
      }
      log("tessera_bin", std::format("decode_only=on grid={}x{}x{}", s.request.video_t, s.request.video_h, s.request.video_w));
    } else {
      dit_result = run_dit(s, in, stream, out);
    }
    if (const std::string save_lat = os::env_var("TELA_SAVE_LATENT"); !save_lat.empty() && !dit_result.video.empty()) {
      const int lt = s.wplan.is_windowed() ? s.wpacked.base_request.video_t : s.request.video_t;
      const int lh = s.wplan.is_windowed() ? s.wpacked.base_request.video_h : s.request.video_h;
      const int lw = s.wplan.is_windowed() ? s.wpacked.base_request.video_w : s.request.video_w;
      const std::size_t need = std::size_t(model::latent_channels) * lt * lh * lw;
      if (dit_result.video.size() == need) {
        const std::vector<std::int64_t> shp = {1, model::latent_channels, lt, lh, lw};
        const TensorView tv{Dtype::f32, shp, reinterpret_cast<const std::byte*>(dit_result.video.data()),
                            dit_result.video.size() * sizeof(float), 0};
        const std::pair<std::string, TensorView> item{"video", tv};
        write_safetensors(std::filesystem::path(std::u8string(save_lat.begin(), save_lat.end())),
                          std::span<const std::pair<std::string, TensorView>>(&item, 1));
        log("tessera_bin", std::format("saved_latent={} grid={}x{}x{}", save_lat, lt, lh, lw));
      } else {
        log("tessera_bin", std::format("save_latent_skip size={} need={}", dit_result.video.size(), need));
      }
    }
    engine::Decoded decoded;
    if (!in.request && !tess_skip_decode) decoded = decode_outputs(s, dit_result, stream, out);"""

RENDER_SKIP_WRITE = r"""      flush_write();
      const char* skip_dec_env = std::getenv("TELA_SKIP_DECODE");
      const bool skip_media_write = (skip_dec_env && std::string_view(skip_dec_env) == "1" && out.frame_count <= 0);
      fs::path dst = cli.output;
      if (!skip_media_write) {
        const output_name::Fields post_fields = make_fields(i, meta, out.width, out.height, out.frame_count);
        auto reserved = std::make_shared<output_name::ReservedPath>(output_name::reserve(out_spec, post_fields));
        dst = reserved->path();
        if (i + 1 < run_count) {
          auto owned = std::make_shared<OwnedOutput>(copy_output(out));
          const engine::VideoEncodeOptions encode = cli.spec.video_encode;
          pending_write = std::async(std::launch::async, [owned, reserved, encode, fps] {
            write_output_media(owned->view(), reserved->path(), encode, fps);
            reserved->commit();
          });
        } else {
          write_output_media(out, dst, cli.spec.video_encode, fps);
          reserved->commit();
        }
      } else {
        log("tessera_bin", "skip_decode_write=ok");
      }"""


def replace_once(source: str, old: str, new: str, label: str) -> str:
    cnt = source.count(old)
    if cnt != 1:
        raise RuntimeError(f"Expected exactly 1 match for {label}, found {cnt}")
    return source.replace(old, new, 1)


def main() -> int:
    if not VCVARS.is_file():
        raise FileNotFoundError(f"Missing MSVC vcvars64.bat: {VCVARS}")
    DEST.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(r"V:\Tela_Cache\tmp\build_tessera")
    tmp_dir.mkdir(parents=True, exist_ok=True)

    spec = (BUILD / "build.ninja").read_text(encoding="utf-8")

    def rule(name: str) -> tuple[list[str], dict[str, str]]:
        m = re.search(r"^build " + re.escape(name) + r": [^\n]+(?:\n  [^\n]+)+", spec, re.M)
        if not m:
            raise RuntimeError(f"Missing ninja target: {name}")
        lines = m.group().splitlines()
        deps = lines[0].split(": ", 1)[1].split(" | ")[0].split()[1:]
        vars_map = dict(line.strip().split(" = ", 1) for line in lines[1:] if " = " in line.strip())
        return deps, vars_map

    # 1. Patch pipeline/encode.cpp
    enc_src = (H3 / "pipeline/encode.cpp").read_text(encoding="utf-8")
    enc_src = replace_once(
        enc_src,
        "  const int prompt_frames = s.wplan.is_windowed() ? engine::window_pixel_frames(s.wplan.window_t) : 0;",
        '  const bool tess_full_qwen = (os::env_var("TELA_FULL_QWEN") == "1");\n'
        "  const int prompt_frames = (!tess_full_qwen && s.wplan.is_windowed()) ? engine::window_pixel_frames(s.wplan.window_t) : 0;\n"
        '  if (tess_full_qwen) log("tessera_bin", std::format("full_qwen=on frames={}", s.geometry.frames));',
        "encode prompt_frames",
    )
    old_aug = (
        "  if (s.canvas.active || !s.refmod_blocks.empty()) {\n"
        "    augmented = cond.source();\n"
        "    if (s.canvas.active) augmented->canvas = s.canvas.encoded;\n"
        "    if (!s.refmod_blocks.empty()) augmented->refmods = s.refmod_blocks;\n"
        "    src_encoded = &*augmented;\n"
        "  }"
    )
    enc_src = replace_once(enc_src, old_aug, ENCODE_INJECT.lstrip("\n"), "encode canvas/guide inject")
    enc_src = '#include "core/safetensors.h"\n' + enc_src

    # 2. Patch pack.cpp
    pack_src = (H3 / "pack.cpp").read_text(encoding="utf-8")
    old_win_kf = (
        "  const int win_px_begin = pixel_frame_start(win.video_begin), win_px_end = pixel_frame_start(win.video_begin + win.video_len);\n"
        "  std::vector<PackedKeyframe> win_keyframes;\n"
        "  for (std::size_t ki = 0; ki < e.keyframes.size(); ++ki)\n"
        "    if (e.keyframes[ki].frame_index >= win_px_begin && e.keyframes[ki].frame_index < win_px_end)\n"
        "      win_keyframes.push_back({e.keyframes[ki].frame_index - win_px_begin, e.keyframes[ki].t, p.kf_rows[ki]});"
    )
    pack_src = replace_once(pack_src, old_win_kf, PACK_WINDOW_SLICE, "pack win_keyframes slice")

    # 3. Patch pipeline.cpp
    pipe_src = (H3 / "pipeline.cpp").read_text(encoding="utf-8")
    old_prefetch = (
        "    engine::Codecs::PrefetchGuard prep_guard;\n"
        "    if (!in.request) {"
    )
    pipe_src = replace_once(pipe_src, old_prefetch, PIPELINE_PREFETCH_GUARD, "pipeline prefetch guard")
    old_dit = (
        "    model::Result dit_result = run_dit(s, in, stream, out);\n"
        "    engine::Decoded decoded;\n"
        "    if (!in.request) decoded = decode_outputs(s, dit_result, stream, out);"
    )
    pipe_src = replace_once(pipe_src, old_dit, PIPELINE_DIT_BLOCK, "pipeline dit/save/decode")

    # 4. Patch apps/tela/render.cpp so TELA_SKIP_DECODE=1 skips write_clip() on 0-frame outputs
    ren_src = (SOURCE / "apps/tela/render.cpp").read_text(encoding="utf-8")
    old_ren_write = (
        "      flush_write();\n"
        "      const output_name::Fields post_fields = make_fields(i, meta, out.width, out.height, out.frame_count);\n"
        "      auto reserved = std::make_shared<output_name::ReservedPath>(output_name::reserve(out_spec, post_fields));\n"
        "      const fs::path dst = reserved->path();\n"
        "      if (i + 1 < run_count) {\n"
        "        auto owned = std::make_shared<OwnedOutput>(copy_output(out));\n"
        "        const engine::VideoEncodeOptions encode = cli.spec.video_encode;\n"
        "        pending_write = std::async(std::launch::async, [owned, reserved, encode, fps] {\n"
        "          write_output_media(owned->view(), reserved->path(), encode, fps);\n"
        "          reserved->commit();\n"
        "        });\n"
        "      } else {\n"
        "        write_output_media(out, dst, cli.spec.video_encode, fps);\n"
        "        reserved->commit();\n"
        "      }"
    )
    ren_src = replace_once(ren_src, old_ren_write, RENDER_SKIP_WRITE, "render skip_decode write")
    if "#include <cstdlib>" not in ren_src:
        ren_src = "#include <cstdlib>\n" + ren_src
    if "#include <string_view>" not in ren_src:
        ren_src = "#include <string_view>\n" + ren_src

    patched = [
        ("\\src\\models\\h3\\pipeline\\encode.cpp.obj:", enc_src, "encode.cpp"),
        ("\\src\\models\\h3\\pack.cpp.obj:", pack_src, "pack.cpp"),
        ("\\src\\models\\h3\\pipeline.cpp.obj:", pipe_src, "pipeline.cpp"),
        ("\\apps\\tela\\render.cpp.obj:", ren_src, "render.cpp"),
    ]
    bat_lines = [
        "@echo off",
        f'set "TEMP={tmp_dir}"',
        f'set "TMP={tmp_dir}"',
        f'set "TMPDIR={tmp_dir}"',
        f'call "{VCVARS}" >nul || exit /b 1',
        f'cd /d "{BUILD}" || exit /b 1',
    ]
    objects: list[str] = []
    for needle, content, out_name in patched:
        out_cpp = DEST / out_name
        out_cpp.write_text(content, encoding="utf-8")
        line = next(row for row in spec.splitlines() if row.startswith("build ") and needle in row)
        _, flags = rule(line[6:].split(":")[0])
        obj = out_cpp.with_suffix(".obj")
        rsp = out_cpp.with_suffix(".rsp")
        rsp.write_text(
            " ".join([flags["DEFINES"], flags["FLAGS"], flags["INCLUDES"], f'/nologo /c "{out_cpp}" /Fo"{obj}"']),
            encoding="utf-8",
        )
        bat_lines.append(f'cl.exe @"{rsp}" || exit /b 1')
        objects.append(f'"{obj}"')

    cli_deps, link_vars = rule("tela.exe")
    cli_deps = [d for d in cli_deps if not d.endswith(r"\apps\tela\render.cpp.obj")]
    out_exe = DEST / "tela_tessera.exe"
    link_rsp = DEST / "link.rsp"
    link_rsp.write_text(
        " ".join([
            *cli_deps,
            *objects,
            link_vars["LINK_FLAGS"],
            link_vars["LINK_PATH"],
            link_vars["LINK_LIBRARIES"],
            "/MANIFEST:EMBED",
            f'/MANIFESTINPUT:"{SOURCE / "apps/tela/tela.manifest"}"',
            f'/OUT:"{out_exe}"',
        ]),
        encoding="utf-8",
    )
    bat_lines.append(f'link.exe /nologo @"{link_rsp}" || exit /b 1')
    bat_path = DEST / "build.bat"
    bat_path.write_text("\r\n".join(bat_lines) + "\r\n", encoding="utf-8")

    print(f"[build_h3_tessera] compiling {len(objects)} patched TUs -> {out_exe}", flush=True)
    subprocess.run(["cmd.exe", "/c", str(bat_path)], check=True)
    print(f"[build_h3_tessera] OK: {out_exe} ({out_exe.stat().st_size} bytes)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
