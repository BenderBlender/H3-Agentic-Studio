"""Build the isolated IC worker against the exact objects used by this Tela installation.

Requires the local sm89 Ninja build and an x64 MSVC developer environment.
The standard executable, DLLs, build graph and upstream sources stay unchanged.
"""
import argparse
from pathlib import Path
import os
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "_build/build-main-sm89"
SOURCE = ROOT / "_build/tela-main/native"
H3 = SOURCE / "src/models/h3"
BIN_DIR = ROOT / "work/regenerate/ic/bin"

GUIDES = r"""
      .guides = [](const h3_inputs&, const engine::Geometry& g) {
        if (g.guides.size() != 1 || g.guides.front().frames != g.frames)
          throw std::runtime_error("IC requires one complete draft video");
        const Safetensors file("ic_context.safetensors");
        const auto& gg = g.guides.front();
        constexpr int k_pixels = 16;
        std::vector<engine::Guide> guides(1);
        auto& draft = guides.front();
        draft.t = g.video_t;
        draft.h = gg.height / k_pixels;
        draft.w = gg.width / k_pixels;
        const auto& v = expect_float(file, "draft", {1, model::latent_channels, draft.t, draft.h, draft.w});
        draft.latent.resize(std::size_t(model::latent_channels) * draft.t * draft.h * draft.w);
        read_into(file, "draft", draft.latent.data(), draft.latent.size());
        log("ic", std::format("guide={} grid={}x{}x{} bytes={}", g.frames, draft.t, draft.h, draft.w, v.bytes));
        return guides;
      },"""

SILENCE = r"""
    const Safetensors file("ic_context.safetensors");
    expect_float(file, "silence", {audio_in, audio_streams, r.audio_t});
    r.clean_audio.resize(audio_floats);
    read_into(file, "silence", r.clean_audio.data(), audio_floats);
    r.mask_audio.assign(audio_floats, 0.f);
    log("ic", std::format("silence={} ref_aug={} steps={}", r.audio_t, r.visual_aug, settings.knots.size() - 1));"""


def change(source, start, end, replacement):
    if source.count(start) != 1:
        raise RuntimeError(f"Check the Tela revision before rebuilding IC ({start})")
    a = source.index(start)
    b = source.index(end, a)
    return source[:a] + replacement + source[b:]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full-context", action="store_true",
                        help="Build a separate bin_full worker with Qwen samples from the entire guide.")
    full = parser.parse_args().full_context
    dest = BIN_DIR.with_name("bin_full") if full else BIN_DIR
    dest.mkdir(parents=True, exist_ok=True)
    for var in ("TEMP", "TMP", "TMPDIR"):
        os.environ[var] = str(ROOT / "_tmp")
    spec = (BUILD / "build.ninja").read_text(encoding="utf-8")
    def rule(name):
        lines = re.search(r"^build " + re.escape(name) + r": [^\n]+(?:\n  [^\n]+)+", spec, re.M)
        if not lines:
            raise RuntimeError(f"Missing local sm89 build target {name}")
        lines = lines.group().splitlines()
        return lines[0].split(": ", 1)[1].split(" | ")[0].split()[1:], dict(
            line.strip().split(" = ", 1) for line in lines[1:] if " = " in line.strip())
    objects = []
    for filename in ("pipeline/encode.cpp", "pack.cpp"):
        src = (H3 / filename).read_text(encoding="utf-8")
        if filename == "pipeline/encode.cpp":
            src = change(src, "\n      .guides = [&model, &codecs, ctx]", "\n      .sound =", GUIDES)
            src = src.replace("codecs.start_prep(in, g, ng, ns);", "codecs.start_prep(in, g, false, ns);")
            if full:
                limit = "  const int prompt_frames = s.wplan.is_windowed() ? engine::window_pixel_frames(s.wplan.window_t) : 0;"
                if src.count(limit) != 1:
                    raise RuntimeError("Check the Qwen guide frame limit in this Tela revision")
                src = src.replace(limit, '  const int prompt_frames = 0;\n'
                                  '  log("ic", std::format("qwen_context=full frames={}", s.geometry.frames));')
        else:
            src = change(src, "\n    if (eff_audio == AudioMode::forced) {", "\n  }\n", SILENCE)
        path = dest / Path(filename).name
        path.write_text('#include "core/safetensors.h"\n#include "core/log.h"\n#include <format>\n' + src, encoding="utf-8")
        line = next(row for row in spec.splitlines() if row.startswith("build ") and
                    ("\\src\\models\\h3\\" + filename.replace("/", "\\") + ".obj:") in row)
        _, flags = rule(line[6:].split(":")[0])
        obj = path.with_suffix(".obj")
        response = path.with_suffix(".rsp")
        response.write_text(" ".join([flags["DEFINES"], flags["FLAGS"], flags["INCLUDES"],
                                      f'/nologo /c "{path}" /Fo"{obj}"']), encoding="utf-8")
        subprocess.run(["cl.exe", "@" + str(response)], cwd=BUILD, check=True)
        objects.append(str(obj))
    cli, link = rule("tela.exe")
    response = dest / "link.rsp"
    response.write_text(" ".join([*cli, *objects, link["LINK_FLAGS"], link["LINK_PATH"], link["LINK_LIBRARIES"],
                                   "/MANIFEST:EMBED", f'/MANIFESTINPUT:"{SOURCE / "apps/tela/tela.manifest"}"',
                                   f'/OUT:"{dest / "tela_ic.exe"}"']), encoding="utf-8")
    subprocess.run(["link.exe", "/nologo", "@" + str(response)], cwd=BUILD, check=True)


if __name__ == "__main__":
    main()
