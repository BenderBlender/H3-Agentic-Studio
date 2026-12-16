"""Verify all native night drafts, then build synchronized comparisons with FFmpeg on CPU."""
import argparse,json,re
import cfg_night as standard
from cfg_night import BASE,JOB,NAMES,SOURCE,control_manifest,digest,read
from cfg_draft import cfg_at
from face_review import call,media
from face_compare import label,DARK,stack

LABELS=("00    Контроль     /     CFG 1", "01    YCNodes     /     CFG 1,033 → 1,062",
        "02    Постоянный     /     CFG 1,043")
COLORS=("0xD4E3EF","0x74E7D3","0xFFBF7E")
PAIRS={(0,1):"compare.mp4",(1,2):"mean.mp4"}

def movie(i,suite=standard):
    return suite.JOB/"videos"/(suite.NAMES[i]+"_draft.mp4")

def verify(i,suite=standard):
    name=suite.NAMES[i]
    bundle=movie(i,suite).with_name(name+".regenerate") if i else suite.BASE
    wf=control_manifest(bundle)
    orig=control_manifest(suite.BASE)
    enabled=orig["draft_distance_params"] is not None
    info=media(movie(i,suite),1344,576,240)
    assert info.get("audio") and info["sha256"]==digest(bundle/"draft.mp4")
    for key in ("prompt_sha256","draft_prompt_sha256","references","draft_seed","draft_size","draft_profile",
                "draft_loras","draft_lora_strength","draft_sigma_refiner","draft_sigmas","draft_steps","draft_spark",
                "draft_distance_params","frames","fps","prompt_by_window","draft_window_frames"):
        assert wf[key]==orig[key],key
    assert not wf["prompt_by_window"] and not wf["draft_window_frames"] and wf["draft_steps"]==7
    assert wf["draft_distance_params"] in (None,"15 2 1 0.98") and wf["draft_spark"] and wf["draft_sigma_refiner"]
    assert len(wf["references"])==6
    for ref in wf["references"]:
        assert digest(bundle/"inputs"/ref["file"])==ref["sha256"]
    assert digest(bundle/"inputs/prompt.txt")==wf["prompt_sha256"]
    assert digest(bundle/"draft.safetensors")==wf["latent_sha256"]
    log=(suite.JOB/(name+".log")).read_text(encoding="utf8",errors="replace")
    assert "thermal live=on" in log and "gpu_limit=75%" in log and "6 original image references" in log
    assert "Exported Tela's generated latent (1, 24, 72, 36, 84)" in log
    models=sorted(set(re.findall(r"^model ([^\r\n]+)",log,re.M)))
    assert models and any("turbo_v4" in s for s in models)
    groups=int(re.search(r"\bhead_groups=(\d+)",log)[1])
    masks=re.findall(r"\[distance\] step=(\d+)/7 .*?offset=(\d+) .*?launches=(\d+)",log)
    assert all(int(q[2])==50*groups for q in masks)
    expected_masks=([1,1,2,2] if i else [1,2]) if enabled else []
    assert [int(q[0]) for q in masks]==expected_masks
    if not enabled:
        assert "[distance]" not in log
        if i:assert "Distance Attention: draft=off, Regenerate=off" in log
    grid=wf["draft_sigmas"][:-1]
    yc=[cfg_at(s,(.9,1.1,3.,0.)) for s in grid]
    if i:
        rec=read(suite.JOB/(name+".json"))
        assert rec["status"]=="done" and rec["sha256"]==info["sha256"]
        assert rec["latent"]==wf["latent_sha256"] and rec["distance"]==list(map(str,expected_masks))
        assert not wf["refine_distance_attention"] and wf["draft_distance_attention"]==enabled
        expected=yc if i==1 else [sum(yc)/7]*7
        vals=[float(e[-1]) for e in rec["events"]]
        assert len(vals)==7 and all(abs(a-b)<1e-6 for a,b in zip(expected,vals))
        worker=rec["worker"]
    else:
        rec=read(SOURCE/(suite.BASE.stem+".json"))
        assert wf["cfg"]==1 and not wf["distance_ic"] and rec["status"]=="done"
        assert not re.search(r"\[dynamic-cfg\]",log)
        vals=[1.0]*7
        worker=rec["binary"]
    info.update(name=name,seconds_dit=float(re.search(r"\bdit=([\d.]+)s",log)[1]),seconds_wall=rec["seconds"],
                qkv_chunk=int(re.search(r"\bqkv_chunk=(\d+)",log)[1]),
                worker=worker,head_groups=groups,models=models,steps=grid,cfg=vals,mask=wf["draft_distance_params"],
                seed=wf["draft_seed"],prompt=wf["prompt_sha256"],refs=wf["references"],latent=wf["latent_sha256"])
    print("Verified",name,info["seconds_dit"],info["head_groups"],flush=True)
    return info

def source(ids,suite=standard):
    ff=["-y","-filter_complex_threads",2]
    for i in ids:
        ff+=["-threads",2,"-i",movie(i,suite)]
    return ff

def paired(ids,suite=standard):
    target=suite.JOB/"scratch"/PAIRS[ids]
    graph=[]
    for k,i in enumerate(ids):
        head=label(LABELS[i],22,9,22,COLORS[i])
        graph.append(f"[{k}:v]setpts=PTS-STARTPTS,setsar=1,pad=1344:616:0:40:color={DARK},{head}[s{k}]")
    graph.append("[s0][s1]vstack=inputs=2[out]")
    call("ffmpeg",*source(ids,suite),"-filter_complex",";".join(graph),"-map","[out]","-an",
         "-threads",3,"-c:v","libx264","-pix_fmt","yuv420p","-preset","fast","-crf",14,
         "-movflags","+faststart",target)
    info=media(target,1344,1232,240)
    target.replace(suite.JOB/target.name)
    print("Checked",target.name,flush=True)
    return info

def contact(name,rows,side=None,suite=standard):
    # rows: three tuples per row containing zero-indexed frame, and optionally cx, cy and width.
    ff=source(range(3),suite)
    graph=[]
    for i in range(3):
        graph.append(f"[{i}:v]split={len(rows)}"+"".join(f"[a{i}_{k}]" for k in range(len(rows))))
        for k,row in enumerate(rows):
            n,*coords=row[i]
            assert 0<=n<240
            if side:
                x,y,w=coords
                x=max(0,min(1344-w,x-w//2))
                y=max(0,min(576-w,y-w//2))
                video=f"crop={w}:{w}:{x}:{y},format=rgb24,scale={side}:{side}:flags=neighbor"
                width,height=side,side
            else:
                video="scale=490:210:flags=lanczos"
                width,height=490,210
            caption=f"{n/24:.2f} c".replace(".",",")
            if side:caption+=f"    /    {w} px"
            graph.append(f"[a{i}_{k}]trim=start_frame={n}:end_frame={n+1},setpts=PTS-STARTPTS,"+
                         f"{video},setsar=1,pad={width+8}:{height+32}:4:28:color={DARK},"+
                         label(caption,6,5,16,"0xB9CDDC")+f"[b{i}_{k}]")
        graph.append(stack([f"[b{i}_{k}]" for k in range(len(rows))],False)+
                     f",pad=iw:ih+40:0:40:color={DARK},"+label(LABELS[i],6,10,18,COLORS[i])+f"[r{i}]")
    graph.append("[r0][r1][r2]hstack=inputs=3[out]")
    dest=suite.JOB/"scratch"/name
    call("ffmpeg",*ff,"-filter_complex",";".join(graph),"-map","[out]","-an","-threads",2,
         "-frames:v",1,"-update",1,dest)
    dest.replace(suite.JOB/name)
    print("Checked",name,flush=True)

def face_sheet():
    contact("faces.png", [[(n,x,y,w)]*3 for n,x,y,w in (
        (12,597,174,328),(170,725,198,344),(234,679,202,392),(239,676,196,392)
    )],side=400)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check",choices=NAMES)
    p.add_argument("--pair",action="store_true")
    args=p.parse_args()
    if args.check:
        verify(NAMES.index(args.check))
        return
    if args.pair:
        for i in (0,1):
            verify(i)
        paired((0,1))
        return
    stats=[verify(i) for i in range(3)]
    for key in ("models","seed","steps","refs","prompt","mask"):
        assert stats[0][key]==stats[1][key]==stats[2][key],key
    assert stats[1]["worker"]==stats[2]["worker"] and stats[1]["head_groups"]==stats[2]["head_groups"]
    assert abs(sum(stats[1]["cfg"])-sum(stats[2]["cfg"]))<1e-5
    assert len({s["sha256"] for s in stats})==len({s["latent"] for s in stats})==3
    (JOB/"checked.json").write_text(json.dumps(stats,indent=2,ensure_ascii=False),encoding="utf8")
    for pair,filename in PAIRS.items():
        if (JOB/filename).exists():
            media(JOB/filename,1344,1232,240)
        else:
            paired(pair)
    contact("timeline.png", [[(n,)]*3 for n in (4,64,96,132,170,193,239)])
    face_sheet()

if __name__=="__main__":
    main()
