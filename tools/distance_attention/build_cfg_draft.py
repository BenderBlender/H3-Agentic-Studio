"""Build an isolated continuous CFG test for the existing sm89 draft worker. No changes to installed binaries."""
from pathlib import Path
import os
import subprocess
from build import ROOT, SRC, DEST, base, edit

WORK=ROOT/"work/dynamic_cfg_draft"

def build():
    WORK.mkdir(parents=True,exist_ok=True)
    os.environ.update(TEMP=str(WORK),TMP=str(WORK),TMPDIR=str(WORK))
    sampler=SRC/"models/h3/dit_sampler.cpp"
    code=sampler.read_text(encoding="utf8")
    code=edit(code,"#include \"core/os.h\"","""#include "core/os.h"
#include <cstdio>
#include <sstream>""")
    code=edit(code,"  StepCacheRunner cache;\n  cache.init(model, request, attention);",r"""  float cfg_low = request.cfg_scale, cfg_high = request.cfg_scale;
  float cfg_start = 0, cfg_end = 0;
  const auto schedule = os::env_var("TELA_TEST_DYNAMIC_CFG");
  if (!schedule.empty()) {
    std::istringstream input(schedule);
    std::string extra;
    if (!has_cfg || !(input >> cfg_low >> cfg_high >> cfg_start >> cfg_end) || input >> extra ||
        !(cfg_start > cfg_end && cfg_end >= 0 && cfg_low >= 0.5f && cfg_high <= 2 && cfg_low <= cfg_high))
      throw std::runtime_error("Dynamic CFG test needs both prediction branches and valid low high start end");
  }
  StepCacheRunner cache;
  cache.init(model, request, attention);""")
    code=edit(code,"      steps::cfg_combine(b.denoised, cfg.denoised, request.cfg_scale, floats, stream);",r"""      float scale = request.cfg_scale;
      if (!schedule.empty() && ev.sigma <= cfg_start && ev.sigma >= cfg_end) {
        const float t = (cfg_start - ev.sigma) / (cfg_start - cfg_end);
        scale = cfg_low + (cfg_high - cfg_low) * t;
      }
      if (!(scale >= 1.f && scale <= 2.f))
        throw std::runtime_error("This Tela CFG combine supports scales >= 1 only");
      steps::cfg_combine(b.denoised, cfg.denoised, scale, floats, stream);
      std::fprintf(stderr, "[dynamic-cfg] step=%d/%d sigma=%.8f scale=%.8f\n",
                   eval_idx+1, eval_count, ev.sigma, scale);""")
    generated=WORK/"dit_sampler.cpp"
    generated.write_text(code,encoding="utf8")
    obj=base.DEST/"dit_sampler.cpp.obj"
    cc=(base.DEST/"dit_sampler.cpp.rsp").read_text(encoding="utf8")
    cc=edit(edit(cc,str(sampler),str(generated)),str(obj),str(WORK/obj.name))
    link=(DEST/"h3-link.rsp").read_text(encoding="utf8")
    link=edit(link,str(obj),str(WORK/obj.name))
    link=edit(link,str(DEST/"h3_distance.lib"),str(WORK/"h3_distance.lib"))
    link=edit(link,str(DEST/"bin/h3.dll"),str(WORK/"h3_distance.dll"))
    for exe,content in (("cl.exe",cc),("link.exe",link)):
        rsp=WORK/(exe+".rsp")
        rsp.write_text(content,encoding="utf8")
        subprocess.run([exe,"/nologo","@"+str(rsp)],cwd=base.BUILD,check=True)
    source=(ROOT/"tools/h3_generate_latent.py").read_text(encoding="utf8")
    source=edit(source,'sys.path.insert(0, str(Path(__file__).resolve().parent))',
                'sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"tools"))')
    source=edit(source,'package_bin = Path(__file__).resolve().parents[1]', 'package_bin = Path(__file__).resolve().parents[2]')
    source=edit(source,'    library = configure_draft(args, inputs)', """    inputs.cfg_scale = float(os.environ["TELA_TEST_BASE_CFG"])
    library = "h3_distance.dll"
    os.environ.pop("TELA_H3_DISTANCE", None)
    if args.distance_attention:
        os.environ["TELA_H3_DISTANCE"] = args.distance_attention""")
    source=edit(source,'dll = load_and_verify_h3_dll(args.bin / library)',
                'with os.add_dll_directory(str(args.bin)):\n        dll = load_and_verify_h3_dll(Path(__file__).resolve().parent / library)')
    (WORK/"h3_generate_latent.py").write_text(source,encoding="utf8")
    wf=(ROOT/"tools/h3_regenerate_workflow.py").read_text(encoding="utf8")
    wf=edit(wf,"ROOT = Path(__file__).resolve().parents[1]","ROOT = Path(__file__).resolve().parents[2]")
    wf=edit(wf,'str(ROOT / "tools" / "h3_generate_latent.py")','str(Path(__file__).with_name("h3_generate_latent.py"))')
    wf=edit(wf,'    env.pop("TELA_TEST_DYNAMIC_CFG", None)\n    env.pop("TELA_TEST_BASE_CFG", None)', '')
    wf=edit(wf,'DEFAULT_DRAFT_PROFILE = DYNAMIC_PROFILE', 'DEFAULT_DRAFT_PROFILE = "turbo_v4"')
    wf=wf.replace('DEFAULT_DRAFT_SIGMA_REFINER = False', 'DEFAULT_DRAFT_SIGMA_REFINER = True')
    wf=edit(wf,'    if library != "h3.dll":', '    if library == DISTANCE_DLL:')
    # Archived CFG comparisons must use the attention mode of their control.
    wf=edit(wf,'    spark: bool = DRAFT_SPARK','    spark: bool = os.getenv("DISTANCE_DENSE") == "0"')
    wf=edit(wf,'            "draft_spark": settings.spark,','''            "draft_spark": settings.spark,
            "cfg_test_base": float(os.environ["TELA_TEST_BASE_CFG"]),
            "cfg_test_schedule": os.environ.get("TELA_TEST_DYNAMIC_CFG"),''')
    (WORK/"h3_regenerate_workflow.py").write_text(wf,encoding="utf8")

if __name__=="__main__":
    build()
