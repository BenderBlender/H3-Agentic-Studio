"""Verify the new native two-stage test against the archived IC hf8 scene, without modifying the originals."""
import argparse
import json
import re
from cfg_hf8 import (ARCHIVE,BUNDLE,CURVE,DRAFT,INPUTS,JOB,LOG,OLD,RECIPE,STATE,VIDEO,cfg_at,digest,read)
from face_review import media,call
from face_compare import DARK,label

def verify(done):
    wf=read(BUNDLE/"workflow.json")
    src=read(RECIPE)
    rec=read(STATE)
    log=LOG.read_text(encoding="utf8",errors="replace")
    completion=rec
    resumed=done and (JOB/"resume.json").is_file()
    if resumed:
        completion=read(JOB/"resume.json")
        assert completion["status"]=="rendered" and completion["rc"]==0
        args=completion["args"]
        for key,value in (("--input",BUNDLE/"draft.mp4"),("--latent",BUNDLE/"draft.safetensors"),
                          ("--prompt-file",BUNDLE/"inputs/prompt.txt"),("--output",VIDEO),
                          ("--ic-sampler","hf8"),("--seed",wf["refine_seed"]),("--window-frames",124)):
            assert args[args.index(key)+1]==str(value),key
        assert [args[i+1] for i,v in enumerate(args) if v=="--ref"]==[
            str(BUNDLE/"inputs"/item["file"]) for item in wf["references"]]
        # Only the completed draft from the interrupted session belongs to this run.
        head,sep,_=log.partition("[open-h3] Using the native latent exported by Tela:")
        assert sep and "Saved draft preview" in head
        log=head+(JOB/"resume.log").read_text(encoding="utf8",errors="replace")
    assert rec["source_sha256"]==digest(OLD)
    same=("frames","fps","draft_size","output_size","draft_seed","refine_seed","start_sigma","sigmas",
          "refine_window_frames","prompt_sha256","references","ic_sampler","ic_prompt_sha256","refine_checkpoint",
          "reference_noise","cfg","init","draft_spark","draft_sigma_refiner")
    for k in same:assert wf[k]==src[k],k
    assert wf["draft_profile"]=="turbo_v4" and wf["draft_lora_strength"]==1 and wf["draft_steps"]==7
    assert wf["draft_distance_attention"] and wf["draft_distance_params"]=="15 2 1 0.98"
    assert not wf["refine_distance_attention"] and not wf["sigma_refiner"] and not wf["spatial_tiles"]
    assert wf["ic_sampler"]=="hf8" and wf["refine_steps"]==8 and wf["cfg"]==1
    assert wf["video_reference"]=="draft.safetensors" and wf["latent_sha256"]!=src["latent_sha256"]
    assert digest(BUNDLE/wf["video_reference"])==wf["latent_sha256"]
    assert digest(BUNDLE/"inputs/prompt.txt")==wf["prompt_sha256"]==wf["draft_prompt_sha256"]
    assert digest(BUNDLE/"inputs/ic_prompt.txt")==wf["ic_prompt_sha256"]
    for idx,item in enumerate(wf["references"]):
        assert digest(BUNDLE/"inputs"/item["file"])==digest(INPUTS/item["file"])==item["sha256"]
        assert rec["args"][len(rec["args"])-11+2*idx]==str(INPUTS/item["file"])
    events=re.findall(r"\[dynamic-cfg\] step=(\d+)/7 sigma=([\d.]+) scale=([\d.]+)",log)
    assert len(events)==7
    for step,(n,s,x) in enumerate(events):
        sigma=wf["draft_sigmas"][step]
        assert int(n)==step+1 and abs(sigma-float(s))<1e-6 and abs(cfg_at(sigma,CURVE)-float(x))<1e-6
    masks=re.findall(r"\[distance\] step=(\d+)/7 .*?offset=(\d+) .*?launches=(\d+)",log)
    assert [e[0] for e in masks]==["1","1","2","2"]
    assert masks[0][1]!=masks[1][1] and masks[0][1]==masks[2][1] and masks[1][1]==masks[3][1]
    groups=int(re.search(r"head_groups=(\d+)",log)[1])
    assert all(int(m[2])==50*groups for m in masks)
    assert "thermal live=on" in log and "6 original image references" in log
    info=media(DRAFT,1344,576,240)
    assert info["sha256"]==digest(BUNDLE/"draft.mp4") and info["audio"]
    result=dict(draft=info,seed=wf["draft_seed"],refine_seed=wf["refine_seed"],latent=wf["latent_sha256"],
                prompts=[wf["prompt_sha256"],wf["ic_prompt_sha256"]],references=wf["references"],cfg=events,
                mask_steps=[int(m[0]) for m in masks],original=rec["source_sha256"],seconds_dit=[float(e) for e in re.findall(r"\bdit=([\d.]+)s",log)])
    print("Draft verified, exact prompts and ordered references, fresh latent, 7 CFG scales, 2 attention steps.",flush=True)
    if done:
        assert completion["rc"]==0 and completion["status"]=="rendered"
        assert "Using the native latent exported by Tela: "+str(BUNDLE/"draft.safetensors") in log
        assert "IC hf8: full draft latent" in log and "Conditioning the refine on 6 original image references" in log
        assert log.count("thermal live=on")>=2 and len(result["seconds_dit"])==2
        post=log.split("Using the native latent exported by Tela:")[-1]
        assert "[distance]" not in post and "[dynamic-cfg]" not in post
        steps=re.findall(r"window_step phase=joint step=(\d+)/8 windows=(\d+)",post)
        assert [(int(step),int(win)) for step,win in steps]==[(n,3) for n in range(1,9)]
        draft_seconds=rec["draft_seconds"]
        refine_seconds=completion["seconds"] if resumed else rec["seconds"]-draft_seconds
        result.update(steps=steps,output=media(VIDEO,2688,1152,240),
                      seconds_wall=round(draft_seconds+refine_seconds,2),draft_seconds=draft_seconds,
                      refine_seconds=refine_seconds,resumed=resumed)
        if resumed:
            samples=[line.split(",") for line in (JOB/"resume_thermal.csv").read_text(encoding="utf8").splitlines()]
            result.update(ic_memory_budget=completion["budget"],ic_duty_ceiling=completion["limit"],
                          min_free_mib=min(int(row[4]) for row in samples if row[4].isdigit()),
                          peak_temp_c=max(int(row[2]) for row in samples if row[2].isdigit()))
        assert result["output"]["audio"]==info["audio"]
        assert result["output"]["sha256"]!=result["original"]
        print("Final verified, IC hf8 8 steps, 3 windows, draft audio identical.",flush=True)
    (JOB/("checked.json" if done else "draft_checked.json")).write_text(json.dumps(result,indent=2),encoding="utf8")

def compare():
    for source,name,head in ((OLD,"old_new","07    Архив     /     Turbo 8step 80%     /     IC hf8"),
                            (DRAFT,"draft_final","01    Черновик     /     Turbo v4     /     Distance B + Dynamic CFG")):
        out=JOB/"scratch"/(name+".mp4")
        if (JOB/out.name).is_file():raise FileExistsError(out.name)
        graph=[]
        for i,title in enumerate([head,"01    Новый финал     /     Turbo v4     /     Distance B + Dynamic CFG     /     IC hf8"]):
            graph.append(f"[{i}:v]setpts=PTS-STARTPTS,scale=1344:576:flags=lanczos,setsar=1,pad=1344:616:0:40:color={DARK},"
                         +label(title,20,9,22,("0xD4E3EF","0x74E7D3")[i])+f"[r{i}]")
        graph.append("[r0][r1]vstack[out]")
        call("ffmpeg","-y","-filter_complex_threads",2,"-threads",2,"-i",source,"-threads",2,"-i",VIDEO,
             "-filter_complex",";".join(graph),"-map","[out]","-map","1:a:0","-threads",3,"-c:v","libx264",
             "-pix_fmt","yuv420p","-preset","fast","-crf",14,"-c:a","copy","-movflags","+faststart",out)
        info=media(out,1344,1232,240)
        assert info["audio"]==read(JOB/"checked.json")["draft"]["audio"]
        out.replace(JOB/out.name)
        print("Verified",out.name,flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("draft","final","compare"))
    mode=parser.parse_args().mode
    if mode=="compare":compare()
    else:verify(mode=="final")
