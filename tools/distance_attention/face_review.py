"""Validate native distant-shot outputs, keep a local status page and make review sheets."""
import csv
from datetime import datetime
import html
import json
import re
from pathlib import Path
import subprocess
import sys
import time
from faces import CASES, IC_SOURCE, ORDER, JOB, read, run, verified_source
from run import digest

LABELS = dict(zip(CASES, [
 "Исходный черновик · Turbo v4",
 "A · 2K · оба этапа без патча",
 "IC hf8 · 2K · патч на шагах 1–2",
 "Черновик со Spark · патч на шагах 1–2",
 "Черновик без Spark · контроль",
 "Черновик без Spark · патч на всех 7 шагах",
 "B · 2K · патч только на черновике",
 "C · 2K · патч на черновике и в IC hf8",
]))
NAMES=list(LABELS)


def call(tool,*args):
    return subprocess.check_output([str(run.ROOT/"bin"/(tool+".exe")),"-v","error",*map(str,args)],
                                   cwd=JOB,creationflags=subprocess.CREATE_NO_WINDOW).decode().strip()


def path(index,prefix=""):
    suffix=".mp4" if NAMES[index] in IC_SOURCE else "_draft.mp4"
    return JOB/"videos"/(prefix+NAMES[index]+suffix)


def media(p,w,h,frames=120):
    result=json.loads(call("ffprobe","-show_streams","-of","json",p))["streams"]
    v=next(x for x in result if x["codec_type"]=="video")
    assert (v["width"],v["height"])==(w,h) and int(v["nb_frames"])==frames and v["avg_frame_rate"]=="24/1"
    assert abs(float(v["duration"])-frames/24)<.01
    call("ffmpeg","-xerror","-threads",2,"-i",p,"-map","0","-f","null","-")
    data=dict(file=p.name,width=w,height=h,frames=frames,fps=24,sha256=digest(p))
    if any(x["codec_type"]=="audio" for x in result):
        data["audio"]=call("ffmpeg","-i",p,"-map","0:a","-c","copy","-f","hash","-hash","sha256","-")
    return data


def check(i,prefix=""):
    case=prefix+NAMES[i]
    info=read(JOB/(case+".json"))
    p=path(i,prefix)
    assert info["status"]=="done" and info["rc"]==0 and info["thermal"] and Path(info["file"])==p
    args=info["args"]
    assert digest(Path(args[args.index("--prompt-file")+1]))==info["prompt"]
    assert [digest(Path(args[k+1])) for k,arg in enumerate(args) if arg=="--ref"]==[r["sha256"] for r in info["refs"]]
    d=JOB/"videos"/(prefix+IC_SOURCE.get(NAMES[i],NAMES[0])+".regenerate")
    ref=read(d/"workflow.json")
    assert info["refs"]==ref["references"] and info["prompt"]==ref["prompt_sha256"]
    expected=[[],[],[1,2],[1,2],[],list(range(1,8)),[],[1,2]][i]
    assert [int(re.search(r"step=(\d+)/",line)[1]) for line in info["events"]]==expected
    assert all("launches=50" in line for line in info["events"])
    if NAMES[i] in IC_SOURCE:
        command=read(JOB/(prefix+"00_draft.json"))["args"]
        scene=Path(command[command.index("--prompt-file")+1]).parents[1]
        assert d==verified_source(NAMES[i],scene,prefix)
        data=media(p,2688,1152)
        assert info["seed"]==ref["refine_seed"] and info["source_latent"]==ref["latent_sha256"]==digest(d/"draft.safetensors")
        assert data["audio"]==call("ffmpeg","-i",d/"draft.mp4","-map","0:a","-c","copy","-f","hash","-hash","sha256","-")
        assert digest(d/"inputs/ic_prompt.txt")==ref["ic_prompt_sha256"]
        assert args[args.index("--ic-sampler")+1]=="hf8"
        assert Path(args[args.index("--latent")+1])==d/"draft.safetensors"
        assert Path(args[args.index("--input")+1])==d/"draft.mp4"
        data.update(parent=prefix+IC_SOURCE[NAMES[i]],latent=ref["latent_sha256"],ic_prompt=ref["ic_prompt_sha256"])
    else:
        data=media(p,1344,576)
        folder=JOB/"videos"/(case+".regenerate")
        manifest=read(folder/"workflow.json")
        assert data["sha256"]==digest(folder/"draft.mp4")
        assert digest(folder/"draft.safetensors")==manifest["latent_sha256"]
        for key in ("references","frames","fps","draft_seed","draft_profile","draft_loras","draft_lora_strength","draft_sigma_refiner","draft_sigmas","prompt_sha256"):
            assert ref[key]==manifest[key],key
        assert info["spark"]==manifest["draft_spark"]
    expr="select='eq(mod(n,6),0)*lt(n,114)+eq(n,119)',scale=420:180,tile=4x5:padding=2:color=white"
    call("ffmpeg","-y","-threads",2,"-i",p,"-filter_threads",2,"-vf",expr,"-frames:v",1,"-q:v",2,JOB/(case+".jpg"))
    (JOB/(case+".checked.json")).write_text(json.dumps(data,indent=2),encoding="utf8")
    print("PASS",case,info["seconds"],len(info["events"]),data["sha256"][:16],flush=True)
    return data


def status(prefix=""):
    rows=[]
    progress=0
    active=False
    temps=(JOB/"temperature.csv").read_text().splitlines()
    stamp,_,temp,limit=next(line.split(",") for line in reversed(temps) if line.count(",")==3)
    stale=(datetime.now()-datetime.fromisoformat(stamp)).total_seconds()>180
    for i in ORDER:
        key=NAMES[i]
        name=prefix+key
        q=JOB/(name+".json")
        rec=read(q) if q.is_file() else {}
        state=rec.get("status")
        title=LABELS[key]
        label="Ожидает"
        step=""
        if state:
            title=f'<a href="{name}.log">{title}</a>'
        if state=="done":
            progress+=1
            step=f'{int(rec["seconds"]//60)} мин {int(rec["seconds"]%60):02d} с'
            label=f'<a href="videos/{path(i,prefix).name}">MP4 ↗</a>'
            if (JOB/(name+".checked.json")).exists():
                label+=f' &nbsp; <a href="{name}.jpg">Кадры</a>'
        elif state=="running":
            active=True
            raw=(JOB/(name+".log")).read_text(encoding="utf8",errors="replace")
            steps=re.findall(r"(?:Draft step |window_step .*?step=|^step=)(\d+/\d+)",raw,flags=re.M)
            label="Расчёт" if not stale else "Проверьте журнал"
            elapsed=max(0,int((datetime.fromisoformat(stamp)-datetime.fromisoformat(rec["start"])).total_seconds()))
            step="Шаг "+steps[-1] if steps else ("IC hf8 · 8 шагов" if "dit_stream resident=" in raw else "Подготовка")
            if "decode video_vae:" in raw:step="Экспорт видео"
            step+=f" · {elapsed//60}:{elapsed%60:02d}"
        elif state:
            label="Проверка"
        rows.append(f'<tr class="{state}"><td>{title}</td><td>{step}</td><td>{label}</td></tr>')
    final=progress==len(ORDER)
    reload='<meta http-equiv="refresh" content="15">' if not stale and not final else ""
    report=' &nbsp; · &nbsp; '.join(f'<a href="{filename}">{label}</a>' for filename,label in [
        ("REPORT.html","Отчёт"),("drafts_matched.png","Сравнение черновиков"),("2k_zoom.mp4","Лица в 2K"),
        ("YCNodes.html","Этапы YCNodes")] if (JOB/filename).is_file())
    page=f"""<!DOCTYPE html><html lang="ru"><meta charset="utf-8">{reload}<meta name="viewport" content="width=device-width,initial-scale=1">
<title>София · Дальний план</title><style>body{{font:17px/1.5 Segoe UI,sans-serif;background:#0d1922;color:#e2f1f1;max-width:930px;margin:6vh auto;padding:16px}}
table{{border-collapse:collapse;width:100%}}td{{padding:13px;border-bottom:1px solid #304754}}tr.running{{background:#204249}}a{{color:#95e2d5}}
small,p{{color:#afc4d0}}h1{{margin:.3em 0}}@media(max-width:620px){{td{{padding:6px}}body{{font-size:14px}}}}</style>
<small>TELA &nbsp; / &nbsp; H3 DISTANCE ATTENTION</small><h1>София вдалеке · {progress} из {len(ORDER)}</h1>
<p>Для B и C используется один и тот же латент черновика с патчем. В C патч включён повторно на первых двух шагах Regenerate 2K. Последние две строки — отдельная проверка без Spark.</p>
<p>Последний замер в {stamp[11:]} МСК &nbsp; · &nbsp; GPU {temp} °C &nbsp; · &nbsp; Лимит {limit}%</p>
<table>{''.join(rows)}</table><p>Нажмите на название прогона, чтобы открыть его журнал. Во время работы страница обновляется каждые 15 секунд.</p>
<a href="scene/inputs/prompt.txt">Промт</a> &nbsp;&nbsp; <a href="scene/inputs/reference_01.png">Референс</a> &nbsp;&nbsp; {report}</html>"""
    tmp=JOB/"STATUS.part"
    tmp.write_text(page,encoding="utf8")
    tmp.replace(JOB/"STATUS.html")
    return not stale and not final


if __name__=="__main__":
    prefix=sys.argv[1] if len(sys.argv)>1 else ""
    while True:
        try:
            live=status(prefix)
            for i in ORDER:
                key=NAMES[i]
                name=prefix+key
                fp=JOB/(name+".json")
                if fp.is_file() and not (JOB/(name+".checked.json")).exists() and read(fp)["status"]=="done":
                    check(i,prefix)
            if not live:
                status(prefix)
                break
        except (PermissionError,json.JSONDecodeError,StopIteration):
            pass
        time.sleep(10)
