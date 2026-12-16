"""Isolated, reproducible Tela experiment. Never installs or edits the Studio binaries."""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build import ROOT, BIN, DEST, edit
sys.path.insert(0, str(ROOT))
from studio.thermal import ThermalController, temperatures

STUDY = ROOT/"Monociclo_Compare/Distance_Attention"
SOURCE = STUDY.parent/"Studio_HF8_AB/videos/01_turbo_v4_hf8.regenerate"
PYTHON = ROOT/"work/regenerate/python/python.exe"
VARIANTS = {
    "00_dense_control": ("draft", False, None),
    "01_dense_readme": ("draft", False, (15, 2, 4.5, 0)),
    "02_dense_local": ("draft", False, (1, 3, 2.5, 0)),
    "03_spark_early": ("draft", True, (15, 2, 1, .98)),
    "04_ic_control": ("ic", True, None),
    "05_ic_early": ("ic", True, (15, 2, 1, .99)),
    "06_spark_control": ("draft", True, None),
}


def prepare():
    # Keep the real generation/latent contract in one place. Pin only test-specific policy in isolated copies.
    src = (ROOT/"tools/h3_regenerate_workflow.py").read_text(encoding="utf8")
    src = edit(src, "ROOT = Path(__file__).resolve().parents[1]", "ROOT = Path(__file__).resolve().parents[2]")
    # The experimental runner selects its own separate binaries and masks for
    # both stages. Do not let the production default override its A/B controls.
    src = edit(src, "    distance = draft_distance_profile(args, settings)", "    distance = None")
    src = edit(src, '    env.pop("TELA_H3_DISTANCE", None)\n    env.pop("TELA_IC_DISTANCE", None)', "")
    src = edit(src, '            "draft_distance_attention": bool(distance),',
               '            "draft_distance_attention": bool(os.getenv("TELA_H3_DISTANCE")),')
    src = edit(src, '            "draft_distance_params": distance,',
               '            "draft_distance_params": os.getenv("TELA_H3_DISTANCE"),')
    src = edit(src, '            "refine_distance_attention": False,',
               '            "refine_distance_attention": bool(os.getenv("TELA_IC_DISTANCE")),')
    src = edit(src, '''        print(f"[open-h3] Distance Attention: draft={distance or 'off'}, Regenerate=off", flush=True)''', "")
    src = edit(src, "    anchors = tail_inputs(args.tail_first, args.tail_last)", """    if "DISTANCE_DENSE" in os.environ:
        from dataclasses import replace
        settings = replace(settings, spark=os.environ["DISTANCE_DENSE"] == "0")
    anchors = tail_inputs(args.tail_first, args.tail_last)""")
    src = edit(src, '            "draft_spark": settings.spark,',
               '            "draft_spark": settings.spark,\n            "distance": os.getenv("TELA_H3_DISTANCE"),\n            "distance_ic": os.getenv("TELA_IC_DISTANCE"),')
    src = edit(src, 'str(ROOT / "tools" / "open_h3_regenerate.py")',
               'str(Path(__file__).with_name("open_h3_regenerate.py"))')
    src = edit(src, '        subprocess.run(refine_cmd, check=True, env=env)', '''        env.pop("TELA_H3_DISTANCE", None)
        if env.get("TELA_IC_DISTANCE"):
            env["TELA_H3_DISTANCE"] = env["TELA_IC_DISTANCE"]
        subprocess.run(refine_cmd, check=True, env=env)''')
    src = edit(src, '*(args.bin / name for name in ("h3.dll", "tela.exe", "ffmpeg.exe", "ffprobe.exe"))',
               'args.bin / "h3.dll", *(ROOT / "bin" / name for name in ("tela.exe", "ffmpeg.exe", "ffprobe.exe"))')
    (DEST/"h3_regenerate_workflow.py").write_text(src,encoding="utf8")
    ref = (ROOT/"tools/open_h3_regenerate.py").read_text(encoding="utf8")
    ref = edit(ref, '    tla = paths["ic_worker"] if ic else args.bin / "tela.exe"',
               '    tla = args.bin / "tela_ic.exe" if ic else args.bin / "tela.exe"')
    ref = edit(ref,'from h3_latent_upscale import upscale',
               'sys.path.insert(1, str(Path(__file__).resolve().parents[2] / "tools"))\nfrom h3_latent_upscale import upscale')
    ref = edit(ref, 'ffmpeg, ffprobe = (args.bin / name for name in ("ffmpeg.exe", "ffprobe.exe"))',
               'ffmpeg, ffprobe = (ROOT / "bin" / name for name in ("ffmpeg.exe", "ffprobe.exe"))')
    ref = edit(ref, 'os.pathsep.join((str(args.bin), env.get("PATH", "")))',
               'os.pathsep.join((str(args.bin), str(ROOT / "bin"), env.get("PATH", "")))')
    (DEST/"open_h3_regenerate.py").write_text(ref,encoding="utf8")


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def execute(case, job, controller, *, source=SOURCE):
    stage, spark, params = VARIANTS[case]
    manifest = json.loads((source/"workflow.json").read_text(encoding="utf8"))
    inputs = source/"inputs"
    frames = int(manifest["frames"])
    draft_seed = int(manifest["draft_seed"])
    output = job/"videos"/(case+".mp4")
    status = job/(case+".json")
    if status.is_file() or output.exists() or output.with_suffix(".regenerate").exists():
        raise FileExistsError(case)
    refs=[]
    for ref in manifest["references"]:
        path=inputs/ref["file"]
        if digest(path)!=ref["sha256"]:
            raise ValueError(path)
        refs.extend(["--ref",path])
    assert digest(inputs/"prompt.txt")==manifest["prompt_sha256"]
    if stage == "ic":
        assert digest(source/"draft.safetensors")==manifest["latent_sha256"]
    common=["--models",r"M:\Models","--bin",BIN,"--output",output,"--device","0",
            "--ic-sampler","hf8","--prompt-file",inputs/"prompt.txt",*refs]
    if stage=="draft":
        args=[DEST/"h3_regenerate_workflow.py",*common,"--draft-only","--frames",str(frames),"--aspect","21:9",
              "--seed",str(draft_seed),"--draft-lora-dir",Path(manifest["draft_loras"][0]).parent,
              "--draft-profile","turbo_v4","--draft-lora-strength","1","--draft-sigma-refiner"]
    else:
        args=[DEST/"open_h3_regenerate.py",*common,"--input",source/"draft.mp4","--latent",source/"draft.safetensors",
              "--window-frames","124","--size","2688x1152","--seed",str(manifest["refine_seed"])]
    cmd=list(map(str,[PYTHON,"-B","-u",*args]))
    env=dict(os.environ,DISTANCE_DENSE="0" if spark else "1",TELA_GPU_LIMIT="75",COMFYUI_MODELS="off",
             TELA_CACHE=str(job/"videos/.regenerate-cache/tela"),TELA_OUTPUT_DIR=str(job/"videos"),
             PATH=os.pathsep.join([str(BIN),str(ROOT/"bin"),os.environ["PATH"]]))
    env.pop("TELA_H3_DISTANCE",None)
    env.pop("TELA_IC_DISTANCE",None)
    if params:
        env["TELA_H3_DISTANCE"]=" ".join(map(str,params))
    env.update(controller.connect(0,job/"scratch"))
    if "TELA_STUDIO_DUTY_FILE" not in env:
        raise OSError("No thermal control channel")
    for key in ("TMP","TEMP","TMPDIR"):
        env[key] = str(job/"scratch")
    state=dict(case=case,stage=stage,spark=spark,mask=params,prompt=manifest["prompt_sha256"],refs=manifest["references"],
               seed=draft_seed if stage=="draft" else manifest["refine_seed"],source_latent=manifest["latent_sha256"] if stage=="ic" else None,
               args=cmd,start=datetime.now().isoformat(timespec="seconds"),binary=digest(BIN/("h3_thermal.dll" if stage=="draft" else "tela_ic_thermal.exe")))
    start=time.monotonic()
    log=job/(case+".log")
    print("Starting",case,state["start"],flush=True)
    with log.open("xb") as f, (job/"temperature.csv").open("a",encoding="utf8") as csv:
        with subprocess.Popen(cmd,env=env,cwd=ROOT,stdout=f,stderr=subprocess.STDOUT) as proc:
            state.update(pid=proc.pid,status="running")
            status.write_text(json.dumps(state,indent=2),encoding="utf8")
            while proc.poll() is None:
                x=controller.snapshot(0,75)
                csv.write(f"{datetime.now().isoformat(timespec='seconds')},{case},{x['temperature']},{x['effective_limit']}\n")
                csv.flush()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
    raw=log.read_text(encoding="utf8",errors="replace")
    events=[line for line in raw.splitlines() if "[distance] step=" in line]
    target=output.with_name(case+"_draft.mp4") if stage=="draft" else output
    count=0 if not params else (7 if not spark else 2 if stage=="draft" or frames<=124 else 6)
    valid=proc.returncode==0 and target.is_file() and len(events)==count and "thermal live=on" in raw
    state.update(seconds=round(time.monotonic()-start,2),end=datetime.now().isoformat(timespec="seconds"),
                 status="done" if valid else "check",rc=proc.returncode,events=events,
                 thermal=("thermal live=on" in raw),file=str(target),perf=[line for line in raw.splitlines() if "[tela:perf]" in line])
    status.write_text(json.dumps(state,indent=2),encoding="utf8")
    print(case,state["status"],state["seconds"],"seconds",len(events),"masked evaluations",flush=True)
    if not valid:
        raise RuntimeError(f"Review {log}")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases",nargs="+", choices=tuple(VARIANTS))
    args=parser.parse_args()
    for d in (STUDY/"videos",STUDY/"scratch"):
        d.mkdir(exist_ok=True,parents=True)
    prepare()
    cfg=json.loads((ROOT/"studio_config.json").read_text(encoding="utf-8-sig"))
    controller=ThermalController(lambda:temperatures(shutil.which("nvidia-smi")))
    controller.start(cfg.get("gpu_auto_thermal",True))
    try:
        for case in args.cases:
            execute(case,STUDY,controller)
    finally:
        controller.close()


if __name__=="__main__":
    main()
