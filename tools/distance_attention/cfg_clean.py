"""Night draft replication using the single-passenger archive, no Distance Attention."""
from cfg_draft import ROOT,WORK,CASES,read,control_manifest,digest,start,ThermalController,temperatures
from cfg_night import SOURCE,BASE as PRIOR_BASE,JOB as PRIOR
import argparse
import shutil

BASE=SOURCE/"videos/06_spark_control.regenerate"
JOB=SOURCE.parent/"Dynamic_CFG_Night_Off"
NAMES=("00_control_off",*CASES[:2])

def stage():
    ref=control_manifest(BASE)
    prior=control_manifest(PRIOR_BASE)
    rec=read(SOURCE/"06_spark_control.json")
    assert rec["status"]=="done" and rec["thermal"] and rec["binary"]==digest(ROOT/"bin/h3_distance.dll")
    assert rec["mask"] is None and not rec["events"] and ref["draft_distance_params"] is None
    assert ref["cfg"]==1 and ref["draft_spark"] and ref["frames"]==240 and ref["draft_seed"]==24107
    for key in ("draft_seed","draft_profile","draft_size","draft_sigmas","draft_lora_strength","draft_loras",
                "draft_spark","draft_sigma_refiner","prompt_sha256","references","frames","prompt_by_window","fps"):
        assert prior[key]==ref[key],key
    assert len(ref["references"])==6 and digest(BASE/"draft.safetensors")==ref["latent_sha256"]
    assert digest(WORK/"h3_distance.dll")==read(PRIOR/"01_yc_default.json")["worker"]
    for d in ("scratch","videos","videos/.regenerate-cache/tela/prompts"):
        (JOB/d).mkdir(exist_ok=True,parents=True)
    def copy(src,dst):
        if not dst.exists():shutil.copyfile(src,dst)
        assert digest(dst)==digest(src)
    copy(BASE/"draft.mp4",JOB/"videos/00_control_off_draft.mp4")
    copy(SOURCE/"06_spark_control.log",JOB/"00_control_off.log")
    for path in (PRIOR/"videos/.regenerate-cache/tela/prompts").glob("*.blob"):
        copy(path,JOB/path.relative_to(PRIOR))
    print("Verified single-passenger control, six references and both cached CFG inputs.",flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("cases",choices=NAMES[1:],nargs="+")
    args=p.parse_args()
    stage()
    ctrl=ThermalController(lambda: temperatures(shutil.which("nvidia-smi")))
    ctrl.start(True)
    try:
        for case in args.cases:start(case,ctrl,JOB,BASE)
    finally:
        ctrl.close()
