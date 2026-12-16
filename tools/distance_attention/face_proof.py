"""Observe our live IC jobs. Compare video tensor bytes inside the draft and IC containers."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import time

import psutil
from faces import JOB, IC_SOURCE, read, run

def fingerprint(file, name):
    with file.open("rb") as f:
        meta=json.loads(f.read(int.from_bytes(f.read(8),"little")))[name]
        a,b=meta["data_offsets"]
        f.seek(a,1)
        data=f.read(b-a)
        assert len(data)==b-a
        return {"dtype":meta["dtype"],"shape":meta["shape"],"sha256":hashlib.sha256(data).hexdigest()}

def capture(key,info):
    base=JOB/"videos"/(IC_SOURCE[key]+".regenerate")
    wf=read(base/"workflow.json")
    for proc in psutil.Process(info["pid"]).children(recursive=True):
        if proc.name()!="tela_ic_thermal.exe":
            continue
        args=proc.cmdline()
        work=Path(args[args.index("--canvas")+1]).parent
        assert work.parent==JOB/"videos" and work.name.startswith("open-h3-")
        refs=[x.rsplit(":",1)[0] for k,x in enumerate(args) if k and args[k-1]=="--ref"]
        assert list(map(Path,refs))==[base/"inputs"/"reference_01.png",work/"guide.mp4"]
        prompt=Path(args[args.index("--prompt")+1].lstrip("@"))
        assert prompt==work/"ic_prompt.txt"
        assert run.digest(prompt)==wf["ic_prompt_sha256"]
        assert run.digest(Path(refs[0]))==wf["references"][0]["sha256"]
        assert int(args[args.index("--seed")+1])==wf["refine_seed"]
        assert run.digest(base/"draft.safetensors")==info["source_latent"]==wf["latent_sha256"]
        video=fingerprint(base/"draft.safetensors","video")
        draft=fingerprint(work/"ic_context.safetensors","draft")
        assert video==draft
        assert args[args.index("--spark")+1]=="on"
        params=proc.environ().get("TELA_H3_DISTANCE")
        assert params==(" ".join(map(str,info["mask"])) if info["mask"] else None)
        result=dict(observed=datetime.now().isoformat(timespec="seconds"),case=key,parent=IC_SOURCE[key],
                    worker=proc.pid,reference=run.digest(Path(refs[0])),prompt=run.digest(prompt),
                    guide=run.digest(Path(refs[1])),seed=wf["refine_seed"],source_video=video,ic_draft=draft,
                    mask=params,knots=args[args.index("--knots")+1])
        if key=="07_ic_both":
            before=read(JOB/"06_ic_after_draft.proof.json")
            for item in ("source_video","ic_draft","seed","knots","prompt","reference","guide"):
                assert result[item]==before[item],item
        (JOB/(key+".proof.json")).write_text(json.dumps(result,indent=2),encoding="utf8")
        print("Tensor matched",key,video["sha256"][:14],"distance",params,flush=True)
        return True
    return False

if __name__=="__main__":
    for key in ["01_ic_control","06_ic_after_draft","07_ic_both"]:
        if (JOB/(key+".proof.json")).exists():
            continue
        while True:
            record=JOB/(key+".json")
            try:
                if record.exists():
                    rec=read(record)
                    if rec["status"]!="running":
                        raise RuntimeError("Missed the active IC window for "+key)
                    if capture(key,rec):
                        break
                if time.time()-(JOB/"temperature.csv").stat().st_mtime>180:
                    raise RuntimeError("Render queue inactive")
            except (PermissionError,FileNotFoundError,psutil.NoSuchProcess,json.JSONDecodeError):
                pass
            time.sleep(12)
