"""Decode, validate and align outputs of the isolated Sofia / coast study. CPU only."""
from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[2]
JOB=ROOT/"Monociclo_Compare/Distance_Attention"
SOURCE=JOB.parent/"Studio_HF8_AB/videos/01_turbo_v4_hf8.regenerate"
OUT=JOB/"videos"
os.environ.update(TEMP=str(JOB/"scratch"),TMP=str(JOB/"scratch"),TMPDIR=str(JOB/"scratch"))
CASES=["00_dense_control","01_dense_readme","02_dense_local","03_spark_early","04_ic_control","05_ic_early","06_spark_control"]
LABELS=["A    Контроль  ·  без маски","B    README  ·  масштаб 15  ·  время 2","C    Локальная версия  ·  масштаб 1  ·  время 3",
        "Spark   /   Маска  ·  первые 2 шага", "IC hf8   /   Контроль", "IC hf8   /   Маска  ·  первые 2 шага","Spark   /   Контроль",
        "Один исходник из Studio для обоих проходов IC"]


def load(path):
    return json.loads(path.read_text(encoding="utf8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def call(tool,*args):
    return subprocess.check_output([str(ROOT/"bin"/(tool+".exe")),"-v","error",*map(str,args)],
                                   cwd=JOB,creationflags=subprocess.CREATE_NO_WINDOW).decode().strip()


def video(i):
    if i==7:
        return OUT/"ic_source_draft.mp4"
    return OUT/(CASES[i]+(".mp4" if i in (4,5) else "_draft.mp4"))


def source_video():
    original=SOURCE/"draft.mp4"
    if not video(7).exists():
        with original.open("rb") as src, video(7).open("xb") as dst:
            shutil.copyfileobj(src,dst)
    assert sha(original)==sha(video(7))
    return media(video(7),(1344,576))


def media(path,size,audio=True):
    streams=json.loads(call("ffprobe","-show_streams","-of","json",path))["streams"]
    v=next(x for x in streams if x["codec_type"]=="video")
    assert (v["width"],v["height"])==size and v["nb_frames"]=="240" and v["avg_frame_rate"]=="24/1"
    assert abs(float(v["duration"])-10)<.001
    call("ffmpeg","-xerror","-threads",2,"-i",path,"-map","0","-f","null","-")
    data=dict(file=path.name,frames=240,fps=24,seconds=10,dimensions=size,sha256=sha(path))
    if audio:
        a=next(x for x in streams if x["codec_type"]=="audio")
        assert a["codec_name"]=="aac" and abs(float(a["duration"])-10)<.04
        data["audio"]=call("ffmpeg","-i",path,"-map","0:a","-c","copy","-f","hash","-hash","sha256","-")
    return data


def verify(i):
    name=CASES[i]
    ref=load(SOURCE/"workflow.json")
    run=load(JOB/(name+".json"))
    assert run["status"]=="done" and run["prompt"]==ref["prompt_sha256"] and run["refs"]==ref["references"]
    draft=run["stage"]=="draft"
    assert run["seed"]==ref["draft_seed" if draft else "refine_seed"]
    assert run["thermal"] and run["rc"]==0
    args=run["args"]
    refs=[Path(args[k+1]) for k,key in enumerate(args) if key=="--ref"]
    assert [sha(x) for x in refs]==[x["sha256"] for x in ref["references"]]
    assert sha(Path(args[args.index("--prompt-file")+1]))==ref["prompt_sha256"]
    expected=({1:list(range(1,8)),2:list(range(1,8)),3:[1,2],5:[1,1,1,2,2,2]}).get(i,[])
    assert sorted(int(re.search(r"\bstep=(\d+)/",event)[1]) for event in run["events"])==expected
    assert all(int(re.search(r"\blaunches=(\d+)",event)[1])>=50 for event in run["events"])
    v=video(i)
    data=media(v,(1344,576) if draft else (2688,1152))
    if draft:
        d=OUT/(name+".regenerate")
        wf=load(d/"workflow.json")
        for key in ["draft_seed","draft_steps","draft_sigmas","draft_lora_strength","draft_loras","draft_profile",
                    "draft_size","draft_sigma_refiner","draft_prompt_sha256","references","frames","fps"]:
            assert ref[key]==wf[key],key
        assert wf["draft_spark"]==run["spark"]
        assert sha(d/"draft.mp4")==data["sha256"]
        assert sha(d/"draft.safetensors")==wf["latent_sha256"]
        for image in wf["references"]:
            assert sha(d/"inputs"/image["file"])==image["sha256"]
        data["latent"]=wf["latent_sha256"]
    else:
        assert run["source_latent"]==sha(SOURCE/"draft.safetensors")
        assert args[args.index("--ic-sampler")+1]=="hf8"
        assert sha(Path(args[args.index("--latent")+1]))==ref["latent_sha256"]
        assert sha(SOURCE/"inputs/ic_prompt.txt")==ref["ic_prompt_sha256"]
        sys.path.insert(0,str(ROOT/"work/distance_attention"))
        from h3_regenerate_workflow import ic_prompt
        text=(SOURCE/"inputs/prompt.txt").read_text(encoding="utf-8-sig")
        assert hashlib.sha256(ic_prompt(text).encode("utf-8")).hexdigest()==ref["ic_prompt_sha256"]
        assert data["audio"]==call("ffmpeg","-i",SOURCE/"draft.mp4","-map","0:a","-c","copy","-f","hash","-hash","sha256","-")
    expr="select='eq(mod(n,12),0)*lt(n,228)+eq(n,239)',scale=336:144,tile=4x5:padding=2:color=white"
    call("ffmpeg","-y","-threads",2,"-i",v,"-filter_threads",2,"-vf",expr,"-frames:v",1,"-q:v",2,JOB/(name+".jpg"))
    print(name,data["dimensions"],data["sha256"][:12],run["seconds"],len(run["events"]),flush=True)
    return data


def compare(ids,label):
    args=["-y","-filter_complex_threads",2]
    filters=[]
    row_h=500
    for pos,i in enumerate(ids):
        args+=["-threads",2,"-i",video(i)]
        filters.append(f"[{pos}:v]setpts=PTS-STARTPTS,scale=1050:450:flags=lanczos,setsar=1,pad=1050:{row_h}:0:46:color=0x101721,"
                       "drawtext=fontfile='C\\:/Windows/Fonts/arialbd.ttf':expansion=none:"
                       f"text='{LABELS[i]}':fontcolor=0xBFECEA:fontsize=22:x=16:y=12[v{pos}]")
    filters.append("".join(f"[v{x}]" for x in range(len(ids)))+f"vstack=inputs={len(ids)}[v]")
    target=JOB/(label+".mp4")
    call("ffmpeg",*args,"-filter_complex",";".join(filters),"-map","[v]","-threads",3,"-pix_fmt","yuv420p",
         "-an","-c:v","libx264","-crf",16,"-preset","fast","-movflags","+faststart",target)
    return media(target,(1050,len(ids)*row_h),False)


def faces(ids,label):
    args=["-y","-filter_complex_threads",2]
    filters=[]
    for pos,i in enumerate(ids):
        args+=["-threads",2,"-i",video(i)]
        filters.append(f"[{pos}:v]select='eq(n,18)+eq(n,216)+eq(n,224)+eq(n,232)+eq(n,239)',"
                       "crop=ih:ih:(iw-ih)/2:0,scale=320:320:flags=lanczos,"
                       "tile=5x1:padding=2:color=0x101721,setpts=PTS-STARTPTS,setsar=1,"
                       "pad=iw:360:0:40:color=0x101721,"
                       "drawtext=fontfile='C\\:/Windows/Fonts/arialbd.ttf':expansion=none:"
                       f"text='{LABELS[i]}':fontcolor=0xBFECEA:fontsize=21:x=12:y=8[v{pos}]")
    filters.append("".join(f"[v{x}]" for x in range(len(ids)))+f"vstack=inputs={len(ids)}[v]")
    call("ffmpeg",*args,"-filter_complex",";".join(filters),"-map","[v]","-frames:v",1,"-q:v",2,
         JOB/(label+"_faces.jpg"))


def closeup(ids=(7,4,5),name="compare_ic_detail"):
    """Same central area of the last second. Keep IC pixels at source resolution."""
    labels={7:"Черновик Studio",4:"IC hf8   /   Контроль",5:"IC hf8   /   С патчем"}
    filters=[]
    args=["-y","-filter_complex_threads",2]
    for pos,i in enumerate(ids):
        size=384 if i==7 else 768
        args+=["-threads",2,"-i",video(i)]
        filters.append(f"[{pos}:v]trim=start_frame=216:end_frame=240,setpts=4*(PTS-STARTPTS),"
                       f"crop={size}:{size}:(iw-{size})/2:0,scale=768:768:flags=lanczos,setsar=1,"
                       "fps=24,tpad=stop_mode=clone:stop_duration=2,trim=end_frame=132,"
                       "pad=768:824:0:56:color=0x101721,"
                       "drawtext=fontfile='C\\:/Windows/Fonts/arialbd.ttf':expansion=none:"
                       f"text='{labels[i]}':fontcolor=0xBFECEA:fontsize=26:x=18:y=12[v{pos}]")
    filters.append("".join(f"[v{x}]" for x in range(len(ids)))+f"hstack=inputs={len(ids)}[v]")
    target=JOB/(name+".mp4")
    call("ffmpeg",*args,"-filter_complex",";".join(filters),"-map","[v]","-threads",3,"-pix_fmt","yuv420p",
         "-an","-c:v","libx264","-crf",14,"-preset","fast","-movflags","+faststart",target)
    info=json.loads(call("ffprobe","-show_streams","-of","json",target))["streams"][0]
    assert (info["width"],info["height"],info["nb_frames"],info["avg_frame_rate"])==(768*len(ids),824,"132","24/1")
    call("ffmpeg","-v","error","-xerror","-threads",2,"-i",target,"-f","null","-")
    return dict(file=target.name,sha256=sha(target),seconds=5.5,frames=132,fps=24,dimensions=[768*len(ids),824])


if __name__=="__main__":
    indices=[int(k) for k in sys.argv[1:]]
    data=[verify(i) for i in indices]
    if len(indices)>1:
        assert len({load(JOB/(CASES[i]+".json"))["binary"] for i in indices})==1
        name={(0,1,2):"compare_dense",(6,3):"compare_spark",(4,5):"compare_ic"}[tuple(indices)]
        data.append(compare(indices,name))
        if indices==[4,5]:
            data.append(source_video())
            faces([7,4,5],name)
            data.append(closeup())
        else:
            faces(indices,name)
        (JOB/(name+".json")).write_text(json.dumps(data,indent=2),encoding="utf8")
    print("PASS")
