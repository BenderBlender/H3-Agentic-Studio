"""Build the Windows Studio workers from the local sm89 Ninja configuration.
Use an x64 MSVC prompt. Stock executables and libraries stay in place.
"""
from pathlib import Path
import argparse
import os
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "_build/build-main-sm89"
SRC = ROOT / "_build/tela-main/native"
IC = ROOT / "work/regenerate/ic"
DEST = ROOT / "work/studio_thermal"
SOURCES = ["engine/engine.cpp", "models/h3/codecs.cpp", "models/h3/dit.cpp", "models/h3/dit_graph.cpp",
           "models/h3/dit_sampler.cpp", "models/h3/video_vae.cpp", "models/qwen3vl/qwen3vl.cpp"]


def rule(spec, name):
    match = re.search("^build " + re.escape(name) + r": [^\n]+(?:\n  [^\n]+)+", spec, re.M)
    if not match:
        raise RuntimeError(name)
    rows = match.group().splitlines()
    return (rows[0].split(": ", 1)[1].split(" | ")[0].split()[1:],
            dict(row.strip().split(" = ", 1) for row in rows[1:] if " = " in row))


def run(program, tag, flags):
    response = DEST / (tag + ".rsp")
    response.write_text(" ".join(flags), encoding="utf-8")
    subprocess.run([program, "/nologo", "@"+str(response)], cwd=BUILD, check=True)


def build():
    if "TELA_STUDIO_DUTY_FILE" not in (SRC / "src/engine/engine.cpp").read_text(encoding="utf-8"):
        raise RuntimeError("Apply tools/studio_thermal.patch in _build/tela-main before compiling")
    spec = (BUILD/"build.ninja").read_text(encoding="utf8")
    objects = {}
    for src in SOURCES:
        key = "\\src\\" + src.replace("/", "\\") + ".obj:"
        name = next(row[6:].split(":")[0] for row in spec.splitlines() if row.startswith("build ") and key in row)
        _, flags = rule(spec, name)
        obj = DEST/(Path(src).name+".obj")
        run("cl.exe", obj.stem, [flags["DEFINES"], flags["FLAGS"], flags["INCLUDES"],
            f'/c "{SRC / "src" / src}" /Fo"{obj}"'])
        objects[name]=str(obj)
    # Exercise the same C++ pacer and Windows file mapping as a render without opening CUDA.
    _, link = rule(spec, "h3.dll h3.lib")
    for tag, test in (("thermal_live", ROOT / "studio_tests/thermal_live.cpp"),
                      ("core_duty", SRC / "tests/cpu/core_duty.cpp")):
        run("cl.exe", tag, [flags["DEFINES"], flags["FLAGS"], flags["INCLUDES"],
            f'/I"{SRC / "tests"}" "{test}" /Fo"{DEST / (tag+".obj")}" /Fe"{DEST / (tag+".exe")}"',
            "/link", link["LINK_FLAGS"], link["LINK_PATH"], link["LINK_LIBRARIES"]])
    subprocess.run([str(DEST / "core_duty.exe")], check=True)
    outputs = {}
    for tag in ("h3", "tela", "bin", "bin_full"):
        dll = tag == "h3"
        base, flags = rule(spec, "h3.dll h3.lib" if dll else "tela.exe")
        inputs = [obj for obj in base if obj not in objects] + list(objects.values())
        extra = ["/MANIFEST:EMBED"]
        if dll:
            output = ROOT/"bin/h3_thermal.dll"
            extra += ["/DLL",f'/IMPLIB:"{DEST / "h3_thermal.lib"}"']
        else:
            extra += [f'/MANIFESTINPUT:"{SRC / "apps/tela/tela.manifest"}"']
            if tag == "tela":
                output = ROOT / "bin/tela_thermal.exe"
            else:
                inputs.extend(str(IC/tag/f"{stem}.obj") for stem in ("encode","pack"))
                output = IC / tag / "tela_ic_thermal.exe"
        target = DEST / (tag+"_"+output.name)
        run("link.exe",tag,[*inputs, flags["LINK_FLAGS"],flags["LINK_PATH"],flags["LINK_LIBRARIES"],
                            *extra,f'/OUT:"{target}"'])
        outputs[target] = output
    return outputs


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install",action="store_true")
    args = parser.parse_args()
    DEST.mkdir(exist_ok=True,parents=True)
    os.environ.update(TEMP=str(DEST), TMP=str(DEST), TMPDIR=str(DEST), PATH=str(ROOT/"bin")+os.pathsep+os.environ["PATH"])
    products = build()
    for path, output in products.items():
        if path.suffix == ".exe":
            subprocess.run([str(path),"--version"],check=True)
        else:
            from tela_x2_runner import load_and_verify_h3_dll
            with os.add_dll_directory(str(ROOT/"bin")):
                load_and_verify_h3_dll(path)
    if args.install:
        for path, output in products.items():
            tmp = output.with_suffix(".staged")
            shutil.copyfile(path,tmp)
            os.replace(tmp,output)
            print(output)
