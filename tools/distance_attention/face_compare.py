"""Reproducible frame crops from the original files. CPU only, no sharpening or synthesis."""
import argparse
import json
from face_review import JOB, NAMES, path, read, call, media, digest
from faces import IC_SOURCE

TITLES={
    0:"Черновик   /   Без патча", 3:"Черновик   /   С патчем",
    1:"A   /   Без патча", 6:"B   /   Только черновик", 7:"C   /   Оба этапа",
    4:"Без Spark   /   Контроль", 5:"Без Spark   /   Патч на 7 шагах",
}
SETS={"drafts":(0,3), "2k":(1,6,7), "dense":(4,5)}
# Coordinates in 1344x576. Each click-stop zoom uses the SAME field of view for all variants.
SAMPLES=(24,30,36,42,48,54,60,72,96,119)
CENTRES={
    0:((668,178),(668,170),(678,180),(672,190),(672,206),(673,218),(680,228),(681,236),(682,237),(682,237)),
    3:((670,136),(675,131),(674,148),(677,168),(675,187),(677,201),(678,211),(682,221),(682,224),(682,224)),
    4:((665,169),(666,165),(679,175),(672,189),(674,204),(672,220),(678,229),(682,235),(682,236),(678,236)),
    5:((670,128),(671,131),(674,149),(678,170),(680,184),(683,198),(685,206),(687,220),(685,222),(684,224)),
}
PARENT={1:0,6:3,7:3}
STILLS={30:176,36:112,42:80,48:64,60:48,96:32}
SPANS=[(24,36,224),(36,48,128),(48,60,80),(60,72,56),(72,96,40),(96,120,40)]
DARK="0x101B27"
TEAL="0x96EDDB"
FONT=r"drawtext=fontfile='C\:/Windows/Fonts/arialbd.ttf':expansion=none:"

def label(s,x,y,size=22,colour=TEAL):
    return FONT+f"text='{s}':fontcolor={colour}:fontsize={size}:x={x}:y={y}"

def centre(i,n):
    anchors=CENTRES[PARENT.get(i,i)]
    if n in SAMPLES:
        return anchors[SAMPLES.index(n)]
    if n>=SAMPLES[-1]:
        return anchors[-1]
    j=next(a for a,v in enumerate(SAMPLES) if v>n)
    t=(n-SAMPLES[j-1])/(SAMPLES[j]-SAMPLES[j-1])
    return tuple(round(a+(b-a)*t) for a,b in zip(anchors[j-1],anchors[j]))

def mult(i):
    return 2 if NAMES[i] in IC_SOURCE else 1

def inputs(ids):
    args=["-y","-filter_complex_threads",2]
    for i in ids:
        assert read(JOB/(NAMES[i]+".checked.json"))["sha256"]==digest(path(i))
        args.extend(["-threads",2,"-i",path(i)])
    return args

def output(ids, chain, out, size=None):
    tmp=JOB/"scratch"/("tmp_"+(JOB/out).name)
    args=[*inputs(ids),"-filter_complex",";".join(chain),"-map","[v]","-threads",3,"-an"]
    if size:
        args+=["-c:v","libx264","-pix_fmt","yuv420p","-crf",14,"-preset","fast","-movflags","+faststart"]
    else:
        args+=["-frames:v",1,"-update",1]
    call("ffmpeg",*args,tmp)
    if size:
        rec=media(tmp,*size)
    else:
        assert tmp.read_bytes()[:8]==b"\x89PNG\r\n\x1a\n"
        rec=dict(file=out,sha256=digest(tmp))
    tmp.replace(JOB/out)
    rec["file"]=out
    print("Checked",out,rec["sha256"][:12],flush=True)
    return rec

def stack(links,horizontal=False):
    return "".join(links)+("hstack" if horizontal else "vstack")+f"=inputs={len(links)}"

def sheet(ids,tag,stills=STILLS):
    grid=[]
    for j,i in enumerate(ids):
        m=mult(i)
        grid.append(f"[{j}:v]split={len(stills)}"+"".join(f"[s{j}_{n}]" for n in stills))
        for n,w in stills.items():
            x,y=centre(i,96 if tag=="2k_end" else n)
            left=round(m*(x-w/2)/2)*2
            top=round(m*(y-w/2)/2)*2
            grid.append(f"[s{j}_{n}]trim=start_frame={n}:end_frame={n+1},setpts=PTS-STARTPTS,"
                        f"crop={m*w}:{m*w}:{left}:{top},format=rgb24,scale=288:288:flags=neighbor,"
                        f"setsar=1,pad=292:322:2:32:color={DARK},"
                        +label(f"{n/24:.2f} с    /    {m*w} px",8,7,17,"0xAFBFCB")+f"[p{j}_{n}]")
        grid.append(stack([f"[p{j}_{n}]" for n in stills],True)+f",pad=iw:364:0:42:color={DARK},"
                    +label(TITLES[i],8,10,23)+f"[r{j}]")
    grid.append(stack([f"[r{j}]" for j in range(len(ids))])+"[v]")
    return output(ids,grid,tag+"_faces.png")

def tracking(ids,tag):
    w=512 if len(ids)==3 else 640
    f=[]
    for j,i in enumerate(ids):
        m=mult(i)
        f.append(f"[{j}:v]split={len(SPANS)}"+"".join(f"[s{j}_{a}]" for a,_,_ in SPANS))
        for a,b,r in SPANS:
            # Keep each span's field of view constant. Follow the approximate head centre.
            x1,y1=centre(i,a)
            x2,y2=centre(i,b)
            left=f"{m*(x1-r//2)}+({m*(x2-x1)})*n/{b-a}"
            top=f"{m*(y1-r//2)}+({m*(y2-y1)})*n/{b-a}"
            f.append(f"[s{j}_{a}]trim=start_frame={a}:end_frame={b},setpts=PTS-STARTPTS,"
                     f"crop={r*m}:{r*m}:{left}:{top},scale={w}:{w}:flags=neighbor,setsar=1,"
                     f"pad={w+4}:{w+94}:2:48:color={DARK},"+label(TITLES[i],15,12,23)+","
                     +label(f"{a/24:.1f}–{b/24:.1f} с    /    {r*m} × {r*m} px    /    0.5×",15,w+60,19,"0xE0E8ED")+f"[g{j}_{a}]")
        f.append("".join(f"[g{j}_{a}]" for a,_,_ in SPANS)+f"concat=n={len(SPANS)}:v=1:a=0,"
                 f"settb=1/24,setpts=2*N,fps=24,tpad=stop_mode=clone:stop=2,trim=end_frame=192[r{j}]")
    f.append(stack([f"[r{j}]" for j in range(len(ids))],True)+"[v]")
    return output(ids,f,tag+"_zoom.mp4",((w+4)*len(ids),w+94,192))

def whole(ids,tag):
    w=896 if len(ids)==3 else 1120
    h=w*3//7
    f=[f"[{j}:v]setpts=PTS-STARTPTS,scale={w}:{h}:flags=lanczos,setsar=1,"
       f"pad={w}:{h+46}:0:44:color={DARK},"+label(TITLES[i],12,10,22)+f"[r{j}]" for j,i in enumerate(ids)]
    f.append(stack([f"[r{j}]" for j in range(len(ids))])+"[v]")
    return output(ids,f,tag+"_full.mp4",(w,(h+46)*len(ids),120))

def make(tag):
    ids=SETS[tag]
    records=[g(ids,tag) for g in (sheet,tracking,whole)]
    if tag=="2k":
        # Lock each crop for the final 48 frames to see any change in expression or rendering.
        records.append(sheet(ids,"2k_end",{k:32 for k in (72,81,90,99,108,119)}))
    (JOB/(tag+".compared.json")).write_text(json.dumps(records,indent=2),encoding="utf8")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("groups",nargs="+",choices=SETS)
    for tag in p.parse_args().groups:
        make(tag)
