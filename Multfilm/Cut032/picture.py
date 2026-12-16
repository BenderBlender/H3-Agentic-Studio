"""Rebuild only selected zooms. Source indices follow both approved edit maps, never interpolate time."""
from pathlib import Path
import os,sys,math,hashlib,json,subprocess as sp,csv
import numpy as np,cv2
cv2.setNumThreads(3)
work=Path(__file__).resolve().parent
sys.path.insert(0,str(work.parent/'Cut031'))
from montage import o,old,ff,probe,read,run,metadata,tc,c,samples,save
dst=o/'Cut032'
rev=dst/'Review'
test=dst/'Upscale'
sound=dst/'Sound'
base=o/'FromTheDeep_03.mp4'
rows=json.loads(read(o/'Review/FinalTimeline.json'))
chosen={v['take']:v['indices'] for v in json.loads(read(o/'Review/FromTheDeep_03_sources.json')).values()}
new_in={k:min(t['start'] for t in rows if t['key']==k) for k in chosen}
old_map=json.loads(read(old/'Review/FromTheDeep_v02_edl.json'))
old_in={r['take']:int(r['in_frame']) for r in csv.DictReader(read(old/'Review/Cut.csv').splitlines(),delimiter=';')}
width,height=1344,756
def fileof(n,mode):
    if mode=='03.1':return base
    if mode=='IC':return dst/f'2K/{n}.mp4'
    if mode=='original':
        if n.startswith('Proof'):return test/(n+'.mp4')
        return (old if n[0]=='S' else o)/f'Drafts/{n}_draft.mp4'
    if mode in ('R2','R4','Seed'):return test/f'{n}_{mode}.mp4'
    raise ValueError(mode)
def contact(key):
    return next(t for t in rows if t['id']==key)
def key(q):
    return q['source'] if q['kind']=='photo' else q['key']
def opt(q,i,count=None):
    a,b=[np.array([float(u) for u in p.split(',')]) for p in q['move'].split('>')]
    count=count or q['frames']
    z,x,y=a+(b-a)*(.5-.5*math.cos(math.pi*i/(count-1)))
    return np.array([x*(1-1/z),y*(1-1/z),1/z,1/z])
full=np.array([0.,0.,1.,1.])
def positions(q,mode):
    k=key(q)
    if mode=='03.1':
        return [(i,full) for i in range(q['start'],q['end'])]
    if q['kind']=='photo':
        return [(6,opt(q,i)) for i in range(q['frames'])]
    if q['kind']=='new':
        b=q['start']-new_in[k]
        out=[]
        for i in range(q['frames']):
            roi=([320/1344,122/768,704/1344,396/768] if q['id']=='C09' else [0.,6/768,1.,756/768])
            out.append((chosen[k][b+i],np.array(roi)))
        return out
    a,b=q['origin']
    assert a>=old_in[k] and b<=old_in[k]+len(old_map[k+'_draft.mp4'])
    idx=np.rint(np.linspace(0,b-a-1,q['frames'])).astype(int)
    return [(old_map[k+'_draft.mp4'][a-old_in[k]+int(i)],opt(q,i,b-a)) for i in idx]
def read_yuv(path,idx):
    s=metadata(path)[0];w,h=s['width'],s['height']
    assert min(idx)>=0 and max(idx)<int(s['nb_frames'])
    size=w*h*3//2
    filters="select='"+'+'.join(f'eq(n,{int(i-min(idx))})' for i in sorted(set(idx)))+"'"
    cmd=[str(ff),'-nostdin','-v','error','-xerror','-threads','4','-ss',format(min(idx)/24,'.9f'),'-i',str(path),'-an','-sn','-filter_threads','2','-vf',filters,'-frames:v',str(len(set(idx))),'-fps_mode','vfr','-pix_fmt','yuv420p','-f','rawvideo','-']
    data={}
    with sp.Popen(cmd,stdout=sp.PIPE) as p:
        for j in sorted(set(idx)):
            raw=p.stdout.read(size)
            assert len(raw)==size,(path,j,len(raw),size)
            x=np.frombuffer(raw,dtype=np.uint8)
            data[j]=[x[:h*w].reshape(h,w),*x[h*w:].reshape(2,h//2,w//2)]
        assert p.wait()==0
    return data
def warp(ch,rect,w,h):
    x,y,dw,dh=rect
    hh,ww=ch.shape
    ax=ww*dw/w;ay=hh*dh/h
    if max(ax,ay)>1.58:
        f=max(1,round(min(ax,ay)*.8))
        if f>1:
            w0=ww//f;h0=hh//f
            ch=cv2.resize(ch,(w0,h0),interpolation=cv2.INTER_AREA)
            ax*=w0/ww;ay*=h0/hh
            ww,hh=w0,h0
    if min(ax,ay)>1.13:
        sig=.47*math.sqrt(ax*ay-1)
        ch=cv2.GaussianBlur(ch,(0,0),sig)
    M=np.array([[ax,0,x*ww+(ax-1)/2],[0,ay,y*hh+(ay-1)/2]],dtype=np.float64)
    return cv2.warpAffine(ch,M,(w,h),flags=cv2.INTER_LANCZOS4|cv2.WARP_INVERSE_MAP,borderMode=cv2.BORDER_REPLICATE)
def convert(q,frame,r,mode):
    if mode=='03.1':return b''.join(ch.tobytes() for ch in frame)
    if q['kind']=='photo':r=np.array([8/832,10/480,0,0])+r*np.array([816/832,460/480,816/832,460/480])
    st=[]
    for j,ch in enumerate(frame):
        w,h=(width,height) if j==0 else (width//2,height//2)
        z=warp(ch,r,w,h)
        if q.get('flip_x'):z=cv2.flip(z,1)
        st.append(z.tobytes())
    return b''.join(st)
def render(q,mode,local=None):
    p=positions(q,mode)
    if local is not None:p=[p[i] for i in local]
    src=read_yuv(fileof(key(q),mode),[i for i,r in p])
    for i,r in p:yield convert(q,src[i],r,mode)
def bgr(z):
    return cv2.cvtColor(np.frombuffer(z,np.uint8).reshape(height*3//2,width),cv2.COLOR_YUV2BGR_I420)
def frame(cut,mode,j=None):
    q=contact(cut)
    return bgr(next(render(q,mode,[j if j!=None else q['frames']//2])))
def measure(x):
    y=cv2.cvtColor(x,cv2.COLOR_BGR2GRAY).astype('float32')
    m=cv2.magnitude(cv2.Sobel(y,-1,1,0),cv2.Sobel(y,-1,0,1))
    return [round(float(np.percentile(m,97.5)),2),round(float(np.sqrt(np.mean(cv2.Laplacian(y,-1)**2))),3)]
def sha(p):
    hh=hashlib.sha256()
    with p.open('rb') as f:
        while block:=f.read(2**20):hh.update(block)
    return hh.hexdigest()
def assemble(plan,stem):
    movie=dst/(stem+'.mp4')
    assert not movie.exists()
    first=metadata(base)[0]; assert first['nb_frames']=='1665'
    assert sha(base)==json.loads(read(o/'Review/Verification.json'))['sha256']
    sequence=[];pairs={}
    for q in rows:
        k=q['id'];n=key(q);method=plan.get(k,plan.get(n,'03.1'))
        src=fileof(n,method)
        assert src.exists(),src
        assert q['end']==q['start']+q['frames']
        indices=positions(q,method)
        assert len(indices)==q['frames']
        if str(src) not in pairs:pairs[str(src)]=sha(src)
        sequence.append(dict(id=k,key=n,method=method,src=str(src),at=q['at'],end=q['out'],start=q['start'],count=q['frames'],indices=[int(i) for i,_ in indices],rectangles=[r.tolist() for _,r in indices],flip=bool(q.get('flip_x') and method!='03.1')))
    # Reuse the exact encoded sound auditioned by the director, keep the timed text track.
    tmp=c/(stem+'_tmp.mp4')
    cmd=[str(ff),'-v','error','-nostdin','-y','-f','rawvideo','-pix_fmt','yuv420p','-video_size',f'{width}x{height}','-framerate','24','-i','-','-i',str(dst/'Sound_Preview_031.mp4'),'-map','0:v','-map','1:a','-map','1:s','-c:v','libx264','-crf','12','-threads','6','-preset','fast','-c:a','copy','-c:s','copy','-disposition:a:0','default','-disposition:a:1','0','-disposition:s:0','0','-movflags','+faststart',str(tmp)]
    i=0
    with sp.Popen(cmd,stdin=sp.PIPE) as enc,sp.Popen([str(ff),'-nostdin','-v','error','-xerror','-threads','3','-i',str(base),'-an','-sn','-pix_fmt','yuv420p','-f','rawvideo','-'],stdout=sp.PIPE) as rd:
        for q,k in zip(rows,sequence):
            assert i==q['start']
            method=k['method']
            m=1344*756*3//2
            native=render(q,method) if method!='03.1' else None
            for j in range(q['frames']):
                original=rd.stdout.read(m);assert len(original)==m
                y=next(native) if native else original
                assert len(y)==width*height*3//2
                enc.stdin.write(y)
                i+=1
            del native
            print(k['id'],k['key'],method,q['frames'],i,flush=True)
        assert rd.wait()==0
        enc.stdin.close();assert enc.wait()==0
    assert i==1665
    assert metadata(tmp)[0]==dict(first,width=width,height=height)
    tmp.replace(movie)
    save(rev/(stem+'_edl.json'),dict(segments=sequence,hashes=pairs,frames=i,video_sha256=sha(movie)))
    return movie
if __name__=='__main__':
    if sys.argv[1]=='--large':
        width,height=2560,1440
        assemble(json.loads(read(rev/'large.json')),sys.argv[2])
    if sys.argv[1]=='--assemble':assemble(json.loads(read(rev/'selection.json')),sys.argv[2])
    if sys.argv[1]=='--test':
        for k in ['C04','C09','C10','C22','C31','C39','C45','C46','C51','C53','C55','C56','C58','C63']:
            a,b=(frame(k,m) for m in ('03.1','original'))
            print(k,'difference',round(cv2.absdiff(a,b).mean(),2),measure(a),measure(b))
            if k in ['C56','C04','C39']:cv2.imwrite(str(rev/(k+'_source.png')),a)