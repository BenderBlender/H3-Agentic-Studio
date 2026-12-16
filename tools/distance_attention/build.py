"""Build isolated sm89 workers and test entry point from Tela's existing release object set."""
from pathlib import Path
import os
import sys
import subprocess
import shutil

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
import build_studio_thermal as base

DEST = ROOT / "work/distance_attention"
BIN = DEST / "bin"
SRC = base.SRC / "src"


def edit(src, old, new):
    if src.count(old) != 1:
        raise RuntimeError("Expected exactly one source anchor: " + old)
    return src.replace(old, new)


def stage():
    src = (SRC / "kernels/attn/dense.cu").read_text(encoding="utf8")
    src = edit(src, "  bool reverse_kv;", "  bool reverse_kv;\n  distance::Grid grid{};")
    src = edit(src, "      reduce_top(top, qs);\n      const bool active", """      if constexpr (masked) {
        const int key_tile = p.reverse_kv ? p.tiles - 1 - j : j;
        distance::apply(p.grid, row0 + gid, key_tile * tile, lane, t, qs, top);
      }
      reduce_top(top, qs);
      const bool active""")
    for tag in ("__global__ void __launch_bounds__(warps * 32, (min_ctas", "void launch(const Params& p"):
        old = "template <class Pv, int warps, int stages>\n" + tag
        src = edit(src, old, old.replace("int stages>", "int stages, bool masked = false>"))
    src = src.replace("attend_dense<Pv, warps, stages>", "attend_dense<Pv, warps, stages, masked>")
    # A warp shares its FP8 flush decision. Separate prefix and target queries even for an unaligned offset.
    src = edit(src, "row0 = blockIdx.x * block_rows + warp * 16;",
               "row0 = (masked ? p.grid.begin : 0) + blockIdx.x * block_rows + warp * 16;")
    src = edit(src, "  const dim3 grid((p.rows + warps * 16 - 1) / (warps * 16), p.heads);",
               """  const int count = masked ? p.rows - p.grid.begin : (p.grid.penalty ? p.grid.begin : p.rows);
  const dim3 grid((count + warps * 16 - 1) / (warps * 16), p.heads);""")
    old = "    case Path::mma_fp8: return dispatch<PvFp8>(make_params(PvFp8::pv_tau), shape, stream);"
    src = edit(src, old, """    case Path::mma_fp8: {
      auto params = make_params(PvFp8::pv_tau);
      const auto grid = distance::current();
      if (grid.penalty == 0) return dispatch<PvFp8>(params, shape, stream);
      if (rows != grid.end || eff_kv != rows || shape.warps != 8 || shape.stages != 3)
        throw std::runtime_error("Distance attention expects square packed attention and sm89 FP8");
      params.grid = grid;
      ++distance::launches();
      if (grid.begin > 0) launch<PvFp8, 8, 3>(params, stream);
      return launch<PvFp8, 8, 3, true>(params, stream);
    }""")
    (DEST / "dense.cu").write_text('#include "distance.cuh"\n' + src, encoding="utf8")
    src = (SRC / "models/h3/dit.cpp").read_text(encoding="utf8")
    start = "  const layout::Layout& layout = request.active_layout(sigma);\n  std::optional<Ring> ring;"
    src = edit(src, start, start.replace("  std::optional<Ring> ring;", """  const auto field = distance::grid(layout, sigma);
  const attn::distance::Scope scope(field);
  const plan::Position first{eval_idx, eval_count, 0, block_count, &layout.plan};
  if (field.penalty && (!plan::is_dense_step(attention, first) || model.profile.precision.dense != attn::Path::mma_fp8))
    throw std::runtime_error("Distance attention requires a dense FP8 step. Narrow the sigma range or disable Spark.");
  std::optional<Ring> ring;"""))
    old = "\n}\n\nvoid run_dit_blocks(Model&"
    src = edit(src, old, r"""
  if (field.penalty) {
    if (attn::distance::launches() < block_count)
      throw std::runtime_error("Missing distance launches");
    std::fprintf(stderr, "[distance] step=%d/%d sigma=%.8f offset=%d tokens=%d grid=%dx%dx%d launches=%d\n",
                 eval_idx+1, eval_count, sigma, field.begin, field.end-field.begin,
                 (field.end-field.begin)/field.plane, field.plane/field.width, field.width,
                 attn::distance::launches());
  }""" + old)
    (DEST/"dit.cpp").write_text('#include "options.h"\n' + src, encoding="utf8")


def build():
    BIN.mkdir(parents=True, exist_ok=True)
    os.environ.update(TEMP=str(DEST), TMP=str(DEST), TMPDIR=str(DEST), PATH=str(ROOT/"bin")+os.pathsep+os.environ["PATH"])
    stage()
    cm = (base.BUILD/"build.ninja").read_text(encoding="utf8")
    def flags(name):
        result = next(row[6:].split(":")[0] for row in cm.splitlines()
                      if row.startswith("build ") and "\\" + name + ".obj:" in row)
        return base.rule(cm, result)[1]
    cc = flags("dit.cpp")
    cu = flags("attn\\dense.cu")
    cuda = [cu["DEFINES"], cu["FLAGS"], cu["INCLUDES"], f'-I"{HERE}"', "-Xptxas=-v",
            f'-c "{DEST / "dense.cu"}" -o "{DEST / "dense.obj"}"']
    (DEST/"cuda.rsp").write_text(" ".join(cuda),encoding="utf8")
    subprocess.run(["nvcc.exe", "--options-file", str(DEST/"cuda.rsp")], cwd=base.BUILD, check=True)
    for name,path in (("dit", DEST/"dit.cpp"), ("probe", HERE/"probe.cpp")):
        opts = [cc["DEFINES"],cc["FLAGS"],cc["INCLUDES"],f'/I"{HERE}"',f'/c "{path}" /Fo"{DEST / (name+".obj")}"']
        rsp = DEST/(name+".rsp")
        rsp.write_text(" ".join(opts),encoding="utf8")
        subprocess.run(["cl.exe", "/nologo","@"+str(rsp)],cwd=base.BUILD,check=True)
    for tag,output in (("h3","h3.dll"),("bin","tela_ic.exe")):
        original = (base.DEST/(tag+".rsp")).read_text(encoding="utf8")
        options = edit(original,str(base.DEST/"dit.cpp.obj")," ".join(f'"{DEST/(x+".obj")}"' for x in ("dit","dense","probe")))
        options = options.split('/OUT:')[0].replace(str(base.DEST/"h3_thermal.lib"),str(DEST/"h3_distance.lib"))
        rsp = DEST/(tag+"-link.rsp")
        rsp.write_text(options+f'/OUT:"{BIN/output}"',encoding="utf8")
        subprocess.run(["link.exe","/nologo","@"+str(rsp)],cwd=base.BUILD,check=True)
    shutil.copyfile(BIN/"h3.dll",BIN/"h3_thermal.dll")
    shutil.copyfile(BIN/"tela_ic.exe",BIN/"tela_ic_thermal.exe")
    subprocess.run([str(BIN/"tela_ic.exe"),"--version"], check=True)
    from tela_x2_runner import load_and_verify_h3_dll
    with os.add_dll_directory(str(BIN)), os.add_dll_directory(str(ROOT/"bin")):
        load_and_verify_h3_dll(BIN/"h3.dll")
    print("Distance worker ABI and IC executable ready")


if __name__ == "__main__":
    build()
