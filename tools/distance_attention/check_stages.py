"""Exercise the installed Studio planner and the two-stage CLI without starting extra GPU jobs."""
from pathlib import Path
import json
import sys
import tempfile
from unittest.mock import patch
from faces import JOB, read, run
from studio.app import VideoGenReq,compile_video_plan
from tools import h3_regenerate_workflow as wf

CFG=read(run.ROOT/"studio_config.json")
PORTRAIT=JOB/"scene"/"inputs"/"reference_01.png"
TESTS={
 "default":{},
 "sigma_on":dict(draft_sigma_refiner=True),
 "turbo_8":dict(draft_profile="turbo_8step"),
 "classic":dict(video_pipeline="open_h3_regenerate"),
 "relay":dict(video_pipeline="open_h3_regenerate_relay"),
 "tiles":dict(video_pipeline="open_h3_regenerate",regenerate_spatial_tiles=True),
 "tail":dict(video_pipeline="open_h3_regenerate",regenerate_tail_last=str(PORTRAIT)),
 "ic_tiles_invalid":dict(video_pipeline="open_h3_regenerate_ic_hf8",regenerate_spatial_tiles=True),
 "ic_tail_invalid":dict(video_pipeline="open_h3_regenerate_ic_hf8",regenerate_tail_last=str(PORTRAIT)),
}

def test(case,kwargs):
    prompt="A close-up of Sofia. || A wide shot of Sofia." if case=="relay" else "A wide shot of Sofia."
    req=VideoGenReq(prompt=prompt,seconds=5,aspect="21:9",seed=24107,video_submode="multiref",ref_items=[str(PORTRAIT)],**kwargs)
    plan=compile_video_plan(req,CFG,{"gpu_device":0},is_preview=True)
    if case.endswith("_invalid"):
        assert not plan["ok"] and "ic_full_frame" in str(plan["conflicts"]),plan["conflicts"]
        return {"case":case,"blocked":True}
    assert plan["ok"],plan["conflicts"]
    with tempfile.TemporaryDirectory(dir=JOB/"scratch") as root:
        out=Path(root)/"test.mp4"
        src=Path(root)/"prompt.txt"
        src.write_text(prompt,encoding="utf8")
        cmd=list(plan["cmd"][3:])
        cmd[cmd.index("--output")+1]=str(out)
        cmd[cmd.index("--prompt-file")+1]=str(src)
        with patch.object(sys,"argv",cmd):
            args=wf.parse_args()
        stages=[]
        def record(c,check,env):
            assert check
            targets=[Path(c[k+1]) for k,x in enumerate(c) if x=="--ref"]
            assert len(targets)==1 and run.digest(targets[0])==run.digest(PORTRAIT)
            text=Path(c[c.index("--prompt-file")+1]).read_text(encoding="utf8")
            if not stages:
                assert Path(c[3]).name=="h3_generate_latent.py"
                assert ("||" in text)==(case=="relay")
                assert any(x.startswith("window-frames=") for x in c)==(case=="relay")
                assert not set(c).intersection({"--tail-last","--spatial-tiles","--ic-sampler"})
                dest=Path(c[c.index("--output")+1])
                dest.mkdir()
                (dest/"draft.mp4").write_bytes(b"preview stub")
                (dest/"draft.safetensors").write_bytes(b"latent stub")
            else:
                assert Path(c[3]).name=="open_h3_regenerate.py"
                assert Path(c[c.index("--latent")+1]).read_bytes()==b"latent stub"
                assert Path(c[c.index("--input")+1]).read_bytes()==b"preview stub"
                assert text==prompt.replace(" || ","\n\n")
                assert ("--tail-last" in c)==(case=="tail")
                assert ("--spatial-tiles" in c)==(case=="tiles")
                assert ("--ic-sampler" in c)==(case in ("default","sigma_on","turbo_8"))
                if case=="tail":
                    assert run.digest(Path(c[c.index("--tail-last")+1]))==run.digest(PORTRAIT)
            stages.append(Path(c[3]).name)
        with patch.object(wf.importlib.util,"find_spec",return_value=object()),patch.object(wf.subprocess,"run",side_effect=record):
            wf.run(args)
        assert len(stages)==2
        m=read(out.with_suffix(".regenerate")/"workflow.json")
        assert m["draft_sigma_refiner"]==(case=="sigma_on")
        assert m["draft_steps"]==(9 if case=="sigma_on" else 8)
        assert m["refine_steps"]==(8 if case in ("default","sigma_on","turbo_8") else 5)
        assert m["draft_dynamic_cfg"]==(case not in ("turbo_8","relay"))
        assert not m["draft_distance_attention"] and not m["draft_spark"]
        assert m["refine_spark"] and not m["refine_dynamic_cfg"]
        return {"case":case,"pipeline":req.video_pipeline,"stages":stages,**{k:m.get(k) for k in (
          "draft_profile","draft_sigma_refiner","draft_steps","prompt_by_window","ic_sampler","refine_steps",
          "sigma_refiner","spatial_tiles","tail")}}

if __name__=="__main__":
    records=[test(k,kw) for k,kw in TESTS.items()]
    (JOB/"stages.json").write_text(json.dumps(records,indent=2),encoding="utf8")
    print("PASS",len(records),"Studio stage plans (CPU, mocked workers)")
