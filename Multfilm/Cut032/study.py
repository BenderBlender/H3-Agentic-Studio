"""Compare equal film frames with the approved trajectory. Report diagnostic measures, not a quality ranking."""
from picture import *
names={'03.1':'03.1','IC':'Regenerate 2K','R2':'RelayVSR x2','R4':'RelayVSR x4','Seed':'SeedVR2 x2','original':'Draft'}
plate=rev/'Tests'
plate.mkdir(exist_ok=True)
def part(cut,s,x,y,w,h,frames):
    q=contact(cut);n=key(q)
    available=[m for m in names if m!='original' and fileof(n,m).is_file()]
    idx=[int(i) for i,r in positions(q,'original')]
    assert all(i<q['frames'] for i in frames)
    panels=[]
    for m in available:
        im=[]
        for i,a in zip(frames,render(q,m,frames)):
            b=bgr(a)
            cv2.imwrite(str(plate/f'{s}_{i}_{m}.png'),b,[cv2.IMWRITE_PNG_COMPRESSION,1])
            tile=b[y:y+h,x:x+w]
            im.append(tile)
        header=np.full((38,w,3),(38,34,24),dtype='uint8')
        cv2.putText(header,names[m],(13,26),cv2.FONT_HERSHEY_DUPLEX,.63,(232,245,250),1,cv2.LINE_AA)
        panels.append(np.vstack([header]+im))
    grid=np.hstack(panels)
    cv2.imwrite(str(rev/(s+'.png')),grid)
    print(s,frames,available)
def correlations(a,b):
    x=cv2.cvtColor(a,cv2.COLOR_BGR2GRAY);y=cv2.cvtColor(b,cv2.COLOR_BGR2GRAY)
    x=cv2.GaussianBlur(x,(7,7),1.3);y=cv2.GaussianBlur(y,(7,7),1.3)
    x=cv2.resize(x,(336,189),interpolation=cv2.INTER_AREA).astype('float32');y=cv2.resize(y,(336,189),interpolation=cv2.INTER_AREA).astype('float32')
    return float(np.corrcoef(x.ravel(),y.ravel())[0,1]),float(np.abs(x-y).mean())
def score(cut,methods):
    q=contact(cut)
    def get(m):
        return [bgr(y) for y in render(q,m)]
    ref=get('03.1')
    def motion(track):
        return np.array([cv2.resize(cv2.cvtColor(x,cv2.COLOR_BGR2GRAY),(336,189),interpolation=cv2.INTER_AREA).astype('float32') for x in track])
    def flow(a):
        m=np.diff(a,axis=0)
        return np.mean(abs(m),axis=(1,2))
    guide=motion(ref)
    data={}
    for m in methods:
        if not fileof(key(q),m).is_file():continue
        cur=ref if m=='03.1' else get(m)
        roi=motion(cur)
        align=np.array([correlations(x,y) for x,y in zip(ref,cur)])
        corr=float(np.corrcoef(flow(guide),flow(roi))[0,1])
        detail=np.array([measure(b) for b in cur[::3]])
        phase=[float(np.mean(abs(np.diff(guide,axis=0)-np.diff(roi,axis=0)))) for _ in range(1)][0]
        data[m]=dict(alignment_min=round(float(np.min(align[:,0])),5),alignment_mean=round(float(np.mean(align[:,0])),5),change_corr=round(corr,5),delta_lowpass=round(float(align[:,1].mean()),3),detail=np.round(np.mean(detail,axis=0),2).tolist(),phase_error=round(phase,4),worst_frame=int(align[:,0].argmin()))
        print(cut,m,data[m],flush=True)
    save(rev/(cut+'_measure.json'),data)
def patches():
    part('C56','Eyes',399,174,361,289,[2,16,29])
    part('C04','Photo',624,257,390,307,[9])
def motion_panel():
    clips=[]
    q=contact('C56')
    for m in ('03.1','IC','R2','R4','Seed'):
        if not fileof(key(q),m).is_file():continue
        frames=[]
        for j,raw in enumerate(render(q,m)):
            x=bgr(raw)[105:685,330:930]
            header=np.full((53,600,3),(38,34,24),dtype='uint8')
            cv2.putText(header,names[m],(16,36),cv2.FONT_HERSHEY_DUPLEX,.92,(232,245,250),1,cv2.LINE_AA)
            frames.append(np.vstack([header,x,np.full((1,600,3),18,dtype='uint8')]))
        clips.append(frames)
    if len(clips)!=5:return
    grid=[]
    for j in range(35):
        panel=np.full((634,600,3),(38,34,24),dtype='uint8')
        for i,s in enumerate(['S17     /     C56','Frame   '+str(1294+j),'24 fps    /    0.5x','1344 x 756','1 : 1 pixels']):
            cv2.putText(panel,s,(40,149+i*78),cv2.FONT_HERSHEY_DUPLEX,1.14,(190,208,255) if i==0 else (186,183,168),2,cv2.LINE_AA)
        grid.append(np.vstack([np.hstack([x[j] for x in clips[:3]]),np.hstack([x[j] for x in clips[3:]]+[panel])]))
    with sp.Popen([str(ff),'-v','error','-nostdin','-y','-f','rawvideo','-video_size','1800x1268','-pix_fmt','bgr24','-framerate','12','-i','-','-pix_fmt','yuv420p','-c:v','libx264','-threads','4','-crf','11','-preset','fast','-movflags','+faststart',str(rev/'Face_motion.mp4')],stdin=sp.PIPE) as pr:
        for pic in grid*2:pr.stdin.write(pic.tobytes())
        pr.stdin.close()
        assert pr.wait()==0
if __name__=='__main__':
    patches()
    if 'video' in sys.argv:motion_panel()
    if 'score' in sys.argv:score('C56',list(names));score('C04',list(names))