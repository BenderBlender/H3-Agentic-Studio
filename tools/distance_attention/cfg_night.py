"""Replay the robot chase against the archived, matching Distance Attention B control."""
from cfg_draft import ROOT,WORK,CASES,read,control_manifest,digest,start,ThermalController,temperatures
import argparse
import shutil

SOURCE=ROOT/"Monociclo_Compare/Distance_Attention"
BASE=SOURCE/"videos/03_spark_early.regenerate"
JOB=SOURCE.parent/"Dynamic_CFG_Night"
NAMES=("00_control_B",*CASES[:2])

def stage():
    ref=control_manifest(BASE)
    rec=read(SOURCE/"03_spark_early.json")
    assert rec["status"]=="done" and rec["thermal"] and rec["binary"]==digest(ROOT/"bin/h3_distance.dll")
    assert rec["mask"]==[15,2,1,.98] and ref["cfg"]==1 and not ref["prompt_by_window"]
    assert ref["frames"]==240 and ref["draft_seed"]==24107 and len(ref["references"])==6
    assert ref["draft_profile"]=="turbo_v4" and ref["draft_lora_strength"]==1 and ref["draft_sigma_refiner"]
    assert ref["draft_size"]=="1344x576" and digest(BASE/"draft.safetensors")==ref["latent_sha256"]
    assert digest(WORK/"h3_distance.dll")==read(JOB.parent/"Dynamic_CFG_Draft/01_yc_default.json")["worker"]
    for d in ("scratch","videos","videos/.regenerate-cache/tela/prompts"):
        (JOB/d).mkdir(exist_ok=True,parents=True)
    def copy(src,dst):
        if not dst.exists():
            shutil.copyfile(src,dst)
        assert digest(dst)==digest(src)
    copy(BASE/"draft.mp4",JOB/"videos/00_control_B_draft.mp4")
    copy(SOURCE/"03_spark_early.log",JOB/"00_control_B.log")
    for path in (SOURCE/"videos/.regenerate-cache/tela/prompts").glob("*.blob"):
        copy(path,JOB/path.relative_to(SOURCE))
    print("Verified original B, seed, six references, workers and input cache.",flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("cases",choices=NAMES[1:],nargs="+")
    args=p.parse_args()
    stage()
    ctrl=ThermalController(lambda: temperatures(shutil.which("nvidia-smi")))
    ctrl.start(True)
    try:
        for case in args.cases:
            start(case,ctrl,JOB,BASE)
    finally:
        ctrl.close()
