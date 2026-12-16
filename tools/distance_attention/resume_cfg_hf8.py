"""Continue only the 2K stage of the archived 07 CFG test. Check inputs without loading the GPU by default."""
import argparse
import ast
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import psutil
from cfg_hf8 import (BUNDLE, DRAFT, ENGINE, JOB, LOG, OUT, PYTHON, RECIPE, ROOT, STATE, VIDEO,
                      ThermalController, digest, now, read, temperatures)

def command():
    wf=read(BUNDLE/"workflow.json")
    archive=read(RECIPE)
    checked=read(JOB/"draft_checked.json")
    assert not VIDEO.exists()
    assert digest(DRAFT)==digest(BUNDLE/"draft.mp4")==checked["draft"]["sha256"]
    assert digest(BUNDLE/"draft.safetensors")==checked["latent"]==wf["latent_sha256"]
    assert wf["references"]==archive["references"]==checked["references"]
    assert digest(BUNDLE/"inputs/prompt.txt")==archive["prompt_sha256"]==wf["prompt_sha256"]
    assert digest(BUNDLE/"inputs/ic_prompt.txt")==archive["ic_prompt_sha256"]==wf["ic_prompt_sha256"]
    assert wf["ic_sampler"]=="hf8" and wf["refine_seed"]==1766580932 and wf["refine_window_frames"]==124
    assert wf["output_size"]=="2688x1152" and not wf["refine_distance_attention"]
    args=[PYTHON,"-B","-u",ROOT/"tools/open_h3_regenerate.py","--bin",ROOT/"bin","--models",Path("M:/Models"),
          "--input",BUNDLE/"draft.mp4","--latent",BUNDLE/"draft.safetensors","--prompt-file",BUNDLE/"inputs/prompt.txt",
          "--output",VIDEO,"--size",wf["output_size"],"--device",0,"--seed",wf["refine_seed"],
          "--window-frames",wf["refine_window_frames"],"--ic-sampler","hf8"]
    for item in wf["references"]:
        source=BUNDLE/"inputs"/item["file"]
        assert digest(source)==item["sha256"]
        args+=["--ref",source]
    args=list(map(str,args))
    # Verify equality only. Never run a command supplied by a log.
    old=LOG.read_text(encoding="utf8",errors="replace").splitlines()[-1]
    assert args==ast.literal_eval(old[old.index("["):old.rindex("]")+1])
    print("OK. Same 2K command, source latent, matched pair of prompts, six ordered images and audio.",flush=True)
    return args

def free_mib():
    raw=subprocess.check_output(["nvidia-smi","--id=0","--query-gpu=memory.free","--format=csv,noheader,nounits"],
                                timeout=6,creationflags=subprocess.CREATE_NO_WINDOW)
    return int(raw.strip())

def run(args):
    if free_mib()<19500:raise RuntimeError("Not enough free VRAM to keep desktop headroom.")
    scratch=JOB/"scratch"
    cache=OUT/".regenerate-cache"
    env=dict(os.environ,TELA_GPU_LIMIT="45",TELA_VRAM_BUDGET="16gb",TELA_CACHE=str(cache/"tela"),
             TELA_OUTPUT_DIR=str(OUT),CUDA_CACHE_PATH=str(cache/"cuda"),TORCH_HOME=str(cache/"torch"),
             TRITON_CACHE_DIR=str(cache/"triton"),TMPDIR=str(scratch),TEMP=str(scratch),TMP=str(scratch))
    for key in ("TELA_H3_DISTANCE","TELA_IC_DISTANCE","TELA_TEST_BASE_CFG","TELA_TEST_DYNAMIC_CFG"):
        env.pop(key,None)
    state=JOB/"resume.json"
    log=JOB/"resume.log"
    thermal=JOB/"resume_thermal.csv"
    if any(p.exists() for p in (state,log,thermal)):raise FileExistsError("Preserve previous attempt.")
    ctrl=ThermalController(lambda:temperatures(shutil.which("nvidia-smi")))
    ctrl.start(True)
    try:
        env.update(ctrl.connect(0,scratch))
        assert env.get("TELA_STUDIO_DUTY_FILE")
        item=dict(start=now(),args=args,status="running",budget="16gb",limit=45)
        low=0
        begin=time.monotonic()
        with log.open("xb") as f,thermal.open("x",encoding="utf8") as t:
            with psutil.Popen(args,cwd=ROOT,env=env,stdout=f,stderr=subprocess.STDOUT,
                              creationflags=subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS) as proc:
                item["pid"]=proc.pid
                state.write_text(json.dumps(item,indent=2),encoding="utf8")
                while proc.poll() is None:
                    current=ctrl.snapshot(0,45)
                    try:available=free_mib()
                    except (OSError,ValueError,subprocess.SubprocessError):available=None
                    print(now(),"ic",current["temperature"],current["effective_limit"],available,sep=",",file=t,flush=True)
                    low=low+1 if available is not None and available<2048 else 0
                    if low>=2:
                        for child in proc.children(recursive=True):
                            try:
                                if Path(child.exe()).resolve()==ROOT/"work/regenerate/ic/bin/tela_ic_thermal.exe":
                                    child.terminate()
                                    item["reason"]="Low desktop VRAM"
                            except psutil.NoSuchProcess:pass
                        low=0
                    try:proc.wait(timeout=4)
                    except (psutil.TimeoutExpired,subprocess.TimeoutExpired):pass
            item.update(rc=proc.returncode,status="rendered" if proc.returncode==0 else "stopped",
                        seconds=round(time.monotonic()-begin,2),end=now())
            state.write_text(json.dumps(item,indent=2),encoding="utf8")
            print(item["status"],item["end"],flush=True)
            if proc.returncode:raise RuntimeError("See resume.log")
    finally:ctrl.close()

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--render",action="store_true")
    opt=p.parse_args()
    args=command()
    if opt.render:run(args)
