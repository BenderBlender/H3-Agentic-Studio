"""Replay the specific 07_ic_hf8 scene using the current Turbo v4 defaults with draft-only Dynamic CFG."""
import argparse
import datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

from cfg_draft import ROOT,WORK,read,digest,ThermalController,temperatures,PYTHON,cfg_at
from cfg_clean import JOB as PREVIOUS

ARCHIVE=ROOT/"Monociclo_Compare/Night_Sofia_2K_Comparison"
INPUTS=ARCHIVE/"inputs"
JOB=ARCHIVE.parent/"Night_IC_HF8_CFG_Defaults"
OUT=JOB/"videos"
BASE="01_turbo_v4_B_cfg_ic_hf8"
VIDEO=OUT/(BASE+".mp4")
DRAFT=OUT/(BASE+"_draft.mp4")
BUNDLE=VIDEO.with_suffix(".regenerate")
LOG=JOB/"workflow.log"
STATE=JOB/"run.json"
OLD=ARCHIVE/"07_ic_hf8_2k.mp4"
RECIPE=OLD.with_suffix(".json")
ENGINE=WORK/"h3_regenerate_workflow.py"
CURVE=(.9,1.1,3.,0.)
PROMPT=INPUTS/"prompt_original.txt"

def load_workflow():
    spec=importlib.util.spec_from_file_location("cfg_hf8_workflow",ENGINE)
    module=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=module
    spec.loader.exec_module(module)
    return module

def prepare():
    original=read(RECIPE)
    w=load_workflow()
    assert original["ic_sampler"]==w.DEFAULT_IC_SAMPLER=="hf8"
    assert original["draft_profile"]=="turbo_8step" and original["draft_lora_strength"]==.8
    assert original["refine_seed"]==w.REFINE_SEED and original["refine_window_frames"]==w.WINDOW_FRAMES
    assert w.DEFAULT_DRAFT_PROFILE=="turbo_v4" and original["frames"]==240
    assert digest(PROMPT)==original["prompt_sha256"]
    assert digest(INPUTS/"ic_prompt.txt")==original["ic_prompt_sha256"]
    assert w.ic_prompt(PROMPT.read_text(encoding="utf-8-sig")).encode()==(INPUTS/"ic_prompt.txt").read_bytes()
    assert digest(INPUTS/"draft.safetensors")==original["latent_sha256"]
    assert len(original["references"])==6
    assert (ROOT/"work/regenerate/ic/bin/tela_ic_thermal.exe").is_file()
    assert digest(WORK/"h3_distance.dll")==read(JOB.parent/"Dynamic_CFG_Night/01_yc_default.json")["worker"]
    args=[PYTHON,"-B","-u",ENGINE,"--models",Path("M:/Models"),"--bin",ROOT/"bin",
          "--draft-lora-dir",Path("V:/Tela_Models/loras"),"--draft-profile","turbo_v4",
          "--draft-lora-strength","1","--draft-sigma-refiner","--draft-distance-attention",
          "--ic-sampler","hf8","--prompt-file",PROMPT,"--seed",original["draft_seed"],
          "--aspect","21:9","--frames",original["frames"],"--output",VIDEO]
    for item in original["references"]:
        p=INPUTS/item["file"]
        assert digest(p)==item["sha256"]
        args.extend(["--ref",p])
    for p in (LOG,STATE,VIDEO,DRAFT,BUNDLE):
        if p.exists():raise FileExistsError(p)
    (JOB/"scratch").mkdir(parents=True,exist_ok=True)
    # Only cached draft text/ordered-image features. The IC video context is built from the new draft.
    target=OUT/".regenerate-cache/tela/prompts"
    target.mkdir(parents=True,exist_ok=True)
    for series in ("Karcher_Riviera_Sofia_Original/.regenerate-cache","Dynamic_CFG_Night/videos/.regenerate-cache"):
        for blob in (ARCHIVE.parent/series/"tela/prompts").glob("*.blob"):
            out=target/blob.name
            if not out.exists():shutil.copyfile(blob,out)
            assert digest(out)==digest(blob)
    print("Ready. Original prompt, derived IC prompt, 6 ordered references and seeds verified.",flush=True)
    return list(map(str,args))

def now():
    return datetime.datetime.now().isoformat(timespec="seconds")

def wait_for_off():
    print("Waiting for completion of clean CFG pair.",flush=True)
    while True:
        state=PREVIOUS/"02_constant_mean.json"
        if state.exists():
            try:rec=read(state)
            except json.JSONDecodeError:
                time.sleep(2)
                continue
            if rec["status"]=="done" and rec["rc"]==0:
                time.sleep(5)
                return
        if time.time()-(PREVIOUS/"thermal.csv").stat().st_mtime>105:
            raise RuntimeError("Previous worker stopped without a verified result. Check before running this job.")
        time.sleep(5)

def run(args):
    scratch=JOB/"scratch"
    env=dict(os.environ,DISTANCE_DENSE="0" if read(RECIPE)["draft_spark"] else "1",
             TELA_GPU_LIMIT="75",TELA_TEST_BASE_CFG="1.1",TELA_TEST_DYNAMIC_CFG=" ".join(map(str,CURVE)),
             TEMP=str(scratch),TMP=str(scratch),TMPDIR=str(scratch),TELA_OUTPUT_DIR=str(OUT))
    for key in ("TELA_H3_DISTANCE","TELA_IC_DISTANCE"):
        env.pop(key,None)
    ctrl=ThermalController(lambda:temperatures(shutil.which("nvidia-smi")))
    ctrl.start(True)
    start=time.monotonic()
    try:
        env.update(ctrl.connect(0,scratch))
        assert env.get("TELA_STUDIO_DUTY_FILE")
        rec=dict(start=now(),args=args,status="running",source=str(OLD),source_sha256=digest(OLD),
                 schedule=CURVE,worker=digest(WORK/"h3_distance.dll"),version=digest(ENGINE))
        with LOG.open("xb") as f, (JOB/"thermal.csv").open("x",encoding="utf8") as temp:
            with subprocess.Popen(args,cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,env=env) as proc:
                rec["pid"]=proc.pid
                STATE.write_text(json.dumps(rec,indent=2),encoding="utf8")
                print(now(),"Draft started, pid",proc.pid,flush=True)
                while proc.poll() is None:
                    x=ctrl.snapshot(0,75)
                    if DRAFT.is_file() and "draft_ready" not in rec:
                        rec.update(draft_ready=now(),draft_seconds=round(time.monotonic()-start,2))
                        STATE.write_text(json.dumps(rec,indent=2),encoding="utf8")
                        print(now(),"Draft exported. IC stage.",flush=True)
                    print(now(),"ic" if DRAFT.is_file() else "draft",x["temperature"],x["effective_limit"],
                          sep=",",file=temp,flush=True)
                    try:proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:pass
        rec.update(end=now(),seconds=round(time.monotonic()-start,2),rc=proc.returncode,
                   status="rendered" if proc.returncode==0 else "failed")
        STATE.write_text(json.dumps(rec,indent=2),encoding="utf8")
        if proc.returncode!=0:raise RuntimeError(f"Generation error {proc.returncode}, see {LOG}")
        print(now(),"Rendered",VIDEO,flush=True)
    finally:
        ctrl.close()

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--after-clean",action="store_true")
    parser.add_argument("--check",action="store_true")
    options=parser.parse_args()
    args=prepare()
    if not options.check:
        if options.after_clean:wait_for_off()
        run(args)
