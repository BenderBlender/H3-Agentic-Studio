"""Compare isolated seven-step dynamic CFG drafts, preserving production preset B."""
import argparse,hashlib,os,sys,json,subprocess,shutil,re,time
from datetime import datetime
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from build_cfg_draft import ROOT,WORK
from run import ThermalController,temperatures,PYTHON,digest

JOB=ROOT/"Monociclo_Compare/Dynamic_CFG_Draft"
BASE=JOB/"videos/00_control_B.regenerate"
CASES=("01_yc_default","02_constant_mean","03_draft_range")

def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))

def cfg_at(s,curve):
    lo,hi,start,end=curve
    assert end-1e-6<=s<=start
    return lo+(hi-lo)*(start-s)/(start-end)

def control_manifest(base):
    ref=read(base/"workflow.json")
    if "draft_distance_params" not in ref and ref.get("workflow_version")==6:
        ref["draft_distance_params"]=ref["distance"]
    return ref

def start(case,ctrl,job=JOB,base=BASE):
    ref=control_manifest(base)
    grid=ref["draft_sigmas"][:-1]
    assert len(grid)==7 and ref["draft_distance_params"] in (None,"15 2 1 0.98") and ref["draft_spark"]
    yc=(.9,1.1,3.,0.)
    mean=sum(cfg_at(s,yc) for s in grid)/len(grid)
    curve={"01_yc_default":yc,"02_constant_mean":(mean,mean,3.,0.),"03_draft_range":(1.,1.10,1.,grid[-1])}[case]
    values=[cfg_at(s,curve) for s in grid]
    assert min(values)>=1
    dest=job/"videos"/(case+".mp4")
    log=job/(case+".log")
    state=job/(case+".json")
    if any(p.exists() for p in (log,dest,state,dest.with_suffix(".regenerate"),dest.with_name(case+"_draft.mp4"))):
        raise FileExistsError(case)
    prompt=base/"inputs/prompt.txt"
    assert digest(prompt)==ref["prompt_sha256"]
    refs=[]
    for item in ref["references"]:
        path=base/"inputs"/item["file"]
        assert digest(path)==item["sha256"]
        refs+=["--ref",path]
    args=[PYTHON,"-B","-u",WORK/"h3_regenerate_workflow.py","--models",r"M:\Models",
          "--bin",ROOT/"bin","--draft-lora-dir",Path(ref["draft_loras"][0]).parent,"--draft-profile","turbo_v4",
          "--prompt-file",prompt,*refs,"--aspect","21:9",
          "--output",dest,"--draft-only","--seed",ref["draft_seed"],"--frames",ref["frames"]]
    args.append("--draft-distance-attention" if ref["draft_distance_params"] else "--no-draft-distance-attention")
    env=dict(os.environ,DISTANCE_DENSE="0" if ref["draft_spark"] else "1",
             TELA_GPU_LIMIT="75",TELA_TEST_BASE_CFG=str(curve[1]),
             TELA_TEST_DYNAMIC_CFG=" ".join(map(str,curve)),TELA_OUTPUT_DIR=str(job/"videos"),
             TEMP=str(job/"scratch"),TMP=str(job/"scratch"),TMPDIR=str(job/"scratch"))
    env.update(ctrl.connect(0,job/"scratch"))
    assert "TELA_STUDIO_DUTY_FILE" in env
    rec=dict(case=case,curve=curve,expected=values,seed=ref["draft_seed"],status="running",start=datetime.now().isoformat(),
             worker=digest(WORK/"h3_distance.dll"),args=list(map(str,args)))
    print(case,rec["start"],flush=True)
    start_time=time.monotonic()
    with log.open("xb") as f, (job/"thermal.csv").open("a",encoding="utf8") as temp:
        with subprocess.Popen(rec["args"],cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,env=env) as proc:
            rec["pid"]=proc.pid
            state.write_text(json.dumps(rec,indent=2),encoding="utf8")
            while proc.poll() is None:
                x=ctrl.snapshot(0,75)
                print(datetime.now().isoformat(timespec="seconds"),case,x["temperature"],x["effective_limit"],sep=",",file=temp,flush=True)
                try: proc.wait(timeout=5)
                except subprocess.TimeoutExpired: pass
    sec=time.monotonic()-start_time
    rec.update(seconds=sec,status="check",rc=proc.returncode)
    state.write_text(json.dumps(rec,indent=2),encoding="utf8")
    verify(case,job,base)

def verify(case,job=JOB,base=BASE):
    state=job/(case+".json")
    rec=read(state)
    log=job/(case+".log")
    dest=job/"videos"/(case+".mp4")
    ref=control_manifest(base)
    grid=ref["draft_sigmas"][:-1]
    values=rec["expected"]
    raw=log.read_text(encoding="utf8",errors="replace")
    events=re.findall(r"\[dynamic-cfg\] step=(\d+)/7 sigma=([\d.]+) scale=([\d.]+)",raw)
    assert rec["rc"]==0 and "thermal live=on" in raw and len(events)==7,(log,rec["rc"],events)
    groups=int(re.search(r"\bhead_groups=(\d+)",raw)[1])
    masks=re.findall(r"\[distance\] step=(\d+)/7 .*?offset=(\d+) .*?launches=(\d+)",raw)
    dist=[e[0] for e in masks]
    if ref["draft_distance_params"]:
        assert dist==["1","1","2","2"],dist
        assert all(int(n)==50*groups for _,_,n in masks),masks
        assert masks[0][1]!=masks[1][1] and masks[0][1]==masks[2][1] and masks[1][1]==masks[3][1]
    else:
        assert "[distance]" not in raw and "Distance Attention: draft=off, Regenerate=off" in raw
    rec.update(events=events,distance=dist,head_groups=groups)
    for k,(step,s,val) in enumerate(events):
        assert int(step)==k+1 and abs(float(s)-grid[k])<1e-6 and abs(float(val)-values[k])<1e-5
    directory=dest.with_suffix(".regenerate")
    wf=read(directory/"workflow.json")
    for k in ("draft_seed","references","prompt_sha256","draft_sigmas","draft_profile","draft_lora_strength",
              "draft_sigma_refiner","draft_spark","draft_distance_params","frames","draft_size","draft_loras"):
        assert ref[k]==wf[k],k
    assert wf["draft_distance_attention"]==bool(ref["draft_distance_params"])
    assert digest(directory/"draft.safetensors")==wf["latent_sha256"]
    movie=dest.with_name(case+"_draft.mp4")
    assert digest(movie)==digest(directory/"draft.mp4")
    subprocess.run([str(ROOT/"bin/ffmpeg.exe"),"-v","error","-threads","2","-xerror","-i",str(movie),"-f","null","-"],check=True)
    rec.update(status="done",sha256=digest(movie),latent=wf["latent_sha256"])
    state.write_text(json.dumps(rec,indent=2),encoding="utf8")
    print(case,"OK",round(rec["seconds"],2),events,flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("cases",choices=CASES,nargs="+")
    params=p.parse_args()
    for x in ("videos","scratch"):(JOB/x).mkdir(exist_ok=True,parents=True)
    control=JOB/"videos/00_control_B_draft.mp4"
    if not control.exists():
        shutil.copyfile(BASE/"draft.mp4",control)
    assert digest(control)==digest(BASE/"draft.mp4")
    ctrl=ThermalController(lambda: temperatures(shutil.which("nvidia-smi")))
    ctrl.start(True)
    try:
        for name in params.cases:start(name,ctrl)
    finally:ctrl.close()
