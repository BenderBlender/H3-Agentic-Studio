"""Distant-face trials with the real Tela workers and the Studio temperature policy."""
from pathlib import Path
import sys
import argparse
import json
import shutil
sys.path.insert(0,str(Path(__file__).resolve().parent))
import run

JOB=run.STUDY.parent/"Distance_Faces"
CASES={
 "00_draft": ("draft",True,None),
 "01_ic_control": ("ic",True,None),
 "02_ic_distance": ("ic",True,(15,2,1,.99)),
 "03_draft_early": ("draft",True,(15,2,1,.98)),
 "04_dense_control": ("draft",False,None),
 "05_dense_distance": ("draft",False,(15,2,4.5,0)),
 "06_ic_after_draft": ("ic",True,None),
 "07_ic_both": ("ic",True,(15,2,1,.99)),
}
IC_SOURCE={"01_ic_control":"00_draft", "02_ic_distance":"00_draft",
           "06_ic_after_draft":"03_draft_early", "07_ic_both":"03_draft_early"}
ORDER=(0,3,1,6,7,4,5)


def verified_source(key,scene,prefix=""):
    parent=IC_SOURCE[key]
    directory=JOB/"videos"/(prefix+parent+".regenerate")
    record=read(JOB/(prefix+parent+".json"))
    info=read(directory/"workflow.json")
    base=read(scene/"workflow.json")
    for field in ("draft_seed","frames","draft_loras","prompt_sha256","references"):
        assert info[field]==base[field],field
    assert info["draft_sigma_refiner"] and info["draft_steps"]==7 and info["ic_sampler"]=="hf8"
    assert info["draft_spark"] and record["status"]=="done"
    params=CASES[parent][2]
    assert info["distance"]==(" ".join(map(str,params)) if params else None)
    assert record["mask"]==(list(params) if params else None)
    assert len(record["events"])==(2 if params else 0)
    assert run.digest(directory/"draft.safetensors")==info["latent_sha256"]
    assert run.digest(directory/"inputs/ic_prompt.txt")==info["ic_prompt_sha256"]
    assert run.digest(directory/"draft.mp4")==run.digest(Path(record["file"]))
    if params:
        ref=read(JOB/"videos"/(prefix+"00_draft.regenerate")/"workflow.json")
        for field in ("draft_sigmas","draft_profile","draft_lora_strength","refine_seed","ic_prompt_sha256","sigmas"):
            assert ref[field]==info[field],field
        assert info["latent_sha256"]!=ref["latent_sha256"],"The two drafts must be distinct"
    return directory
def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def init(scene,seed):
    package=JOB/scene
    inputs=package/"inputs"
    original=read(run.SOURCE/"workflow.json")
    ref=original["references"][2]
    source=run.SOURCE/"inputs"/ref["file"]
    assert run.digest(source)==ref["sha256"]
    local=inputs/"reference_01.png"
    if not local.exists():
        with source.open("rb") as src, local.open("xb") as dest:
            shutil.copyfileobj(src,dest)
    assert run.digest(local)==ref["sha256"]
    setup=dict(draft_seed=seed,frames=120,draft_loras=original["draft_loras"],prompt_sha256=run.digest(inputs/"prompt.txt"),
               references=[dict(file=local.name,sha256=ref["sha256"])])
    path=package/"workflow.json"
    if path.exists():
        assert read(path)==setup,"Choose another scene folder for changed inputs"
    else:
        path.write_text(json.dumps(setup,indent=2),encoding="utf8")
    return package


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases",choices=CASES,nargs="+")
    parser.add_argument("--seed",type=int,default=24107)
    parser.add_argument("--scene",default="scene")
    parser.add_argument("--prefix",default="")
    args=parser.parse_args()
    if not args.scene.isidentifier() or not (args.prefix+"safe").isidentifier():
        parser.error("Use simple local identifiers")
    for d in [JOB/"scratch",JOB/"videos"]:
        d.mkdir(exist_ok=True,parents=True)
    scene=init(args.scene,args.seed)
    run.prepare()
    config=read(run.ROOT/"studio_config.json")
    controller=run.ThermalController(lambda:run.temperatures(shutil.which("nvidia-smi")))
    controller.start(config.get("gpu_auto_thermal",True))
    try:
        for key in args.cases:
            name=args.prefix+key
            run.VARIANTS[name]=CASES[key]
            source=scene
            if CASES[key][0]=="ic":
                source=verified_source(key,scene,args.prefix)
            run.execute(name,JOB,controller,source=source)
    finally:
        controller.close()

if __name__=="__main__":
    main()
