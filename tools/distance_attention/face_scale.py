"""Match head size in actual video frames, measuring headwear width against the sky.
Only for these specific camera moves. The width is a framing proxy, not an identity metric.
"""
import json
import subprocess
import numpy as np
import sys
from face_compare import JOB,NAMES,STILLS,SETS,SAMPLES,centre,mult,path,output,stack,label,DARK,TITLES
from face_review import run

def measure(i):
    m=mult(i)
    left,top,w,h=550,20,256,288
    raw=subprocess.check_output([str(run.ROOT/"bin/ffmpeg.exe"),"-v","error","-threads","2","-i",str(path(i)),
         "-filter_threads","2","-vf",f"crop={w*m}:{h*m}:{left*m}:{top*m},format=rgb24","-f","rawvideo","-"],
         creationflags=subprocess.CREATE_NO_WINDOW)
    pixels=np.frombuffer(raw,dtype=np.uint8).reshape(-1,h*m,w*m,3)
    assert len(pixels)==120
    pos=np.array([centre(i,x) for x in SAMPLES])
    X=np.interp(np.arange(120),SAMPLES,pos[:,0])
    Y=np.interp(np.arange(120),SAMPLES,pos[:,1])
    trial=np.interp(np.arange(120),SAMPLES,[160,120,70,50,32,24,20,14,12,12])
    out={}
    for k in range(26,120):
        x=round((X[k]-left)*m)
        y=round((Y[k]-top)*m)
        r=round(trial[k]*m*.28)
        rgb=pixels[k,y-r:y+r].astype('i2')
        # Warm skin, dark hair or a saturated scarf. Sky and paving are light and neutral.
        mask=(rgb[:,:,1]<156)|((rgb[:,:,0]-rgb[:,:,1])>42)
        mask[:,1:-1]|=mask[:,:-2]&mask[:,2:]
        l=np.argmax(~mask[:,x::-1],axis=1)
        b=np.argmax(~mask[:,x:],axis=1)
        widths=l+b-1
        both=(l>0)&(b>0)
        if not both.any(): continue
        width=round(float(np.percentile(widths[both],87)))
        out[k]={"x":int(round(X[k]*m)),"y":int(round(Y[k]*m)),"width":width}
    return out

def build(tag,focus):
    ids=SETS[tag]
    measurements={i:measure(i) for i in ids}
    span=(176,120,88,64,44,34)
    grid=[]
    header=[]
    for j,i in enumerate(ids):
        data=measurements[i]
        samples=focus[i]
        m=mult(i)
        grid.append(f"[{j}:v]split={len(samples)}"+"".join(f"[s{j}_{n}]" for n in samples))
        for n,w in zip(samples,span,strict=True):
            area=data[n]
            x,y=area["x"],area["y"]
            left=round((x-m*w/2)/2)*2
            top=round((y-m*w/2)/2)*2
            hdr=f"{n/24:.2f} с     /     ~{area['width']} px"
            header.append(dict(id=NAMES[i],frame=n,crop=w*m,**area))
            grid.append(f"[s{j}_{n}]trim=start_frame={n}:end_frame={n+1},setpts=PTS-STARTPTS,"
                        f"crop={m*w}:{m*w}:{left}:{top},format=rgb24,scale=288:288:flags=neighbor,"
                        f"setsar=1,pad=292:322:2:32:color={DARK},"
                        +label(hdr,8,7,17,"0xAFBFCB")+f"[p{j}_{n}]")
        grid.append(stack([f"[p{j}_{n}]" for n in samples],True)+f",pad=iw:364:0:42:color={DARK},"
                    +label(TITLES[i],8,10,23)+f"[r{j}]")
    grid.append(stack([f"[r{j}]" for j in range(len(ids))])+"[v]")
    record=output(ids,grid,tag+"_matched.png")
    (JOB/(tag+"_matched.json")).write_text(json.dumps(dict(output=record,samples=header),indent=2),encoding="utf8")

if __name__=="__main__":
    for i in map(int,sys.argv[1:]):
        values=measure(i)
        print(i," ".join(f"{k}={v['width']}" for k,v in values.items() if k<=66 or k in [72,84,96,112,119]))
