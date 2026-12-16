"""Offline, synchronized native draft review. Scaled crops use the nearest source pixel."""
from pathlib import Path
import json
import re
from cfg_draft import JOB,CASES,read,digest
from face_compare import DARK,label,stack
from face_review import call,media

NAMES=("00_control_B",*CASES)
LABELS=("00    /    Контроль   ·   CFG 1", "01    /    YCNodes   ·   1,033–1,062",
        "02    /    Постоянный   ·   1,043","03    /    По шагам черновика   ·   1,00–1,10")
CROPS=((0,24,768,288,0),(24,42,288,528,"4*n"),(42,60,144,602,"106+2.8*n"),(60,120,80,640,"177+min(n\\,26)*0.62"))
def movie(name):
    return JOB/"videos"/(name+"_draft.mp4")
def run(ff,filters,name,size):
    target=JOB/"scratch"/name
    cmd=[*ff,"-filter_complex",";".join(filters),"-map","[out]","-an","-threads",3]
    if size:
        cmd+=["-c:v","libx264","-crf",14,"-preset","fast","-pix_fmt","yuv420p","-movflags","+faststart"]
    else:
        cmd+=["-frames:v",1,"-update",1]
    call("ffmpeg",*cmd,target)
    if size:media(target,*size,120)
    target.replace(JOB/name)
    print("Checked",name,flush=True)

def compare():
    ff=["-y","-filter_complex_threads",2]
    large=[]
    detail=[]
    still=[]
    for i,(slug,title) in enumerate(zip(NAMES,LABELS)):
        ff+=["-threads",2,"-i",movie(slug)]
        large.append(f"[{i}:v]setpts=PTS-STARTPTS,scale=882:378:flags=lanczos,setsar=1,"
                     f"pad=886:424:2:44:color={DARK},"+label(title,12,11)+f"[r{i}]")
        detail.append(f"[{i}:v]split=4"+"".join(f"[s{i}_{a}]" for a,*_ in CROPS))
        for a,b,w,x,y in CROPS:
            h=round(w*3/8)*2
            detail.append(f"[s{i}_{a}]trim=start_frame={a}:end_frame={b},setpts=PTS-STARTPTS,"
                          f"crop={w}:{h}:{x}:{y},scale=624:468:flags=neighbor,setsar=1,"
                          f"pad=628:516:2:44:color={DARK},"+label(title,12,11)+f"[t{i}_{a}]")
        detail.append("".join(f"[t{i}_{a}]" for a,*_ in CROPS)+f"concat=n=4:v=1:a=0[r{i}]")
        frames=(18,28,36,44,54,96)
        still.append(f"[{i}:v]split=6"+"".join(f"[p{i}_{n}]" for n in frames))
        for n,w,x,y in zip(frames,(324,206,128,96,72,46),(672,673,675,675,678,682),(162,128,138,165,191,226)):
            still.append(f"[p{i}_{n}]trim=start_frame={n}:end_frame={n+1},setpts=PTS-STARTPTS,"
                         f"crop={w}:{w}:{x-w//2}:{y-w//2},format=rgb24,scale=224:224:flags=neighbor,setsar=1,"
                         f"pad=228:256:2:30:color={DARK},"+label(f"{n/24:.2f} с   /   {w} px",7,6,16,"0xBED0DA")+f"[q{i}_{n}]")
        still.append(stack([f"[q{i}_{n}]" for n in frames],True)+f",pad=iw:294:0:38:color={DARK},"
                     +label(title,8,8,21)+f"[r{i}]")
    for filters in (large,detail):
        filters.extend(["[r0][r1]hstack[top]","[r2][r3]hstack[bottom]","[top][bottom]vstack[out]"])
    still.append("[r0][r1][r2][r3]vstack=inputs=4[out]")
    run(ff,still,"faces.png",None)
    run(ff,detail,"faces.mp4",(1256,1032))
    run(ff,large,"full.mp4",(1772,848))

def check():
    results=[]
    for i,name in enumerate(NAMES):
        p=movie(name)
        info=media(p,1344,576)
        assert info['audio']
        wf=read(JOB/"videos"/(name+".regenerate")/"workflow.json")
        assert digest(JOB/"videos"/(name+".regenerate")/"draft.safetensors")==wf["latent_sha256"]
        log=(JOB/(name+".log") if i else JOB/"verification/B.log").read_text(encoding="utf8",errors="replace")
        perf=re.search(r"\bdit=(\d+\.?\d*)s",log)
        actual=[1.0]*7
        if i:
            rec=read(JOB/(name+".json"))
            assert rec["status"]=="done" and rec["sha256"]==info["sha256"]
            actual=[float(x[-1]) for x in rec["events"]]
            assert rec["distance"]==["1","1","2","2"]
        else:
            assert log.count("[distance] step=")==2
        info.update(name=name,seconds_dit=float(perf[1]),cfg=actual,sigmas=wf["draft_sigmas"][:-1],seed=wf["draft_seed"],
                    ref=wf["references"][0]["sha256"],prompt=wf["prompt_sha256"],mask=wf["draft_distance_params"])
        results.append(info)
    for field in ("sigmas","seed","ref","prompt","mask"):
        assert all(r[field]==results[0][field] for r in results)
    assert abs(sum(results[1]["cfg"])-sum(results[2]["cfg"]))<1e-5
    (JOB/"checked.json").write_text(json.dumps(results,indent=2),encoding="utf8")
    print("All videos verified",flush=True)

if __name__=="__main__":
    check()
    compare()
