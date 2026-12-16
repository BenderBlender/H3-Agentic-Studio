"""Night replication. Fail on unpaired inputs or on any unexpected distance mask."""
import argparse,json
import cfg_clean as off
import cfg_night as on
from cfg_night_review import verify,paired,contact,read,movie,media,call,stack,LABELS,COLORS,DARK,label
from cfg_night_report import render
from cfg_clean import JOB

def check_pair(i):
    a=verify(i,off)
    b=verify(i,on)
    for key in ("steps","cfg","models","seed","refs","prompt","worker","fps","frames","width","height"):
        assert a[key]==b[key],(i,key)
    assert a["mask"] is None and b["mask"]=="15 2 1 0.98"
    assert a["sha256"]!=b["sha256"] and a["latent"]!=b["latent"]
    return a,b

def all_six(frames=None):
    """Inputs in row-major order. Each row holds off then on, at one CFG setting."""
    ff=["-y","-filter_complex_threads",2]
    graph=[]
    output="passengers.png" if frames else "six.mp4"
    path=JOB/"scratch"/output
    for row in range(3):
        for col,suite in enumerate((off,on)):
            idx=row*2+col
            ff+=["-threads",2,"-i",movie(row,suite)]
            head=LABELS[row].split("/")[0].strip()+"    /    Distance "+("выкл." if not col else "вкл.")
            if frames:
                n=frames[row][col]
                assert 0<=n<240
                prefix=f"trim=start_frame={n}:end_frame={n+1},"
                head+="    /    "+f"{n/24:.2f}".replace(".",",")+" с"
            else:
                prefix=""
            graph.append(f"[{idx}:v]{prefix}setpts=PTS-STARTPTS,scale=784:336:flags=lanczos,setsar=1,"
                        f"pad=792:382:4:42:color={DARK},"+label(head,14,9,20,COLORS[row])+f"[s{idx}]")
        graph.append(stack([f"[s{row*2}]",f"[s{row*2+1}]"],True)+f"[r{row}]")
    graph.append("[r0][r1][r2]vstack=inputs=3[out]")
    args=[*ff,"-filter_complex",";".join(graph),"-map","[out]","-an","-threads",3]
    if frames:
        args+=["-frames:v",1,"-update",1]
    else:
        args+=["-c:v","libx264","-pix_fmt","yuv420p","-preset","fast","-crf",15,"-movflags","+faststart"]
    call("ffmpeg",*args,path)
    if not frames:media(path,1584,1146,240)
    path.replace(JOB/output)
    print("Checked",output,flush=True)

def compare():
    test=[check_pair(i) for i in range(3)]
    stats=[a for a,b in test]
    assert abs(sum(stats[1]["cfg"])-sum(stats[2]["cfg"]))<.00001
    assert len({item["sha256"] for item in stats})==3
    for key in ("models","seed","steps","refs","prompt","mask"):
        assert stats[0][key]==stats[1][key]==stats[2][key],key
    (JOB/"checked.json").write_text(json.dumps(stats,indent=2,ensure_ascii=False),encoding="utf8")
    for pair,name in [((0,1),"compare.mp4"),((1,2),"mean.mp4")]:
        if not (JOB/name).exists():
            paired(pair,off)
        else:
            media(JOB/name,1344,1232,240)
    all_six()

def stills():
    marks=read(JOB/"marks.json")
    all_six(marks["passengers"])
    contact("timeline.png",[[(n,)]*3 for n in marks["timeline"]],suite=off)
    contact("faces.png",marks["faces"],side=400,suite=off)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("control","pair","compare","stills","report"))
    mode=parser.parse_args().mode
    if mode=="control":check_pair(0)
    if mode=="pair":
        check_pair(0)
        check_pair(1)
        paired((0,1),off)
    if mode=="compare":compare()
    if mode=="stills":stills()
    if mode=="report":render(off)
