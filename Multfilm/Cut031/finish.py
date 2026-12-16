"""Use approved native takes for all moving shots, with optional per-take retiming. Film 02 audio is packet copied."""
from montage import *
import numpy as np
from runner import inputs,load,sha,logs
timeline=load(o/'Timeline.json')
takes={t['id']:t for t in load(o/'Takes.json')['shots']}
frame_size=1344*756*3//2
def order(t,cfg):
    n=t['screen_frames']
    if 'map' in cfg:
        anchors=cfg['map']
        assert anchors[0][0]==0 and anchors[-1][0]==n-1
        assert all(b[0]>a[0] and b[1]>=a[1] for a,b in zip(anchors,anchors[1:]))
        return np.rint(np.interp(np.arange(n),*zip(*anchors))).astype(int).tolist()
    first=cfg.get('first',0)
    end=cfg.get('end',first+n)
    assert 0<=first<end<=96
    return np.rint(np.linspace(first,end-1,n)).astype(int).tolist()
def select(tag,cfg):
    name=cfg.get('name',tag)
    assert name[:3]==tag
    shot,p,refs=inputs(name)
    files=sorted(logs.glob(name+'_2*.json'))
    if not files:raise ValueError('No rendered take for '+name)
    job=load(files[-1])
    assert job['verified'] and job['status']==0 and job['sha256_prompt']==sha(p)
    assert job['sha256_refs']==[sha(r) for r in refs]
    draft=o/'Drafts'/(name+'_draft.mp4')
    manifest=load(o/'Drafts'/(name+'.regenerate')/'workflow.json')
    assert not manifest['draft_spark'] and manifest['refine_spark'] and manifest['frames']==96
    assert manifest['draft_seed']==shot['seed_proposed']
    idx=order(takes[tag],cfg)
    assert 0<=min(idx)<=max(idx)<96
    return dict(take=name,indices=idx,mp4=draft.relative_to(o).as_posix(),sha256=sha(draft),notes=cfg.get('notes',''),why=shot.get('reason',''))
def validate(outfilm):
    raw=run('-xerror','-i',outfilm,'-an','-sn','-vf','scale=160:90:flags=area,format=gray','-f','rawvideo','-',ret=True)
    ar=np.frombuffer(raw,dtype=np.uint8).reshape(-1,90,160).astype('float32')
    assert ar.shape[0]==1665
    means=ar.mean(axis=(1,2));diff=np.abs(np.diff(ar,axis=0)).mean(axis=(1,2))
    assert float(means.min())>10
    cuts=[q['start'] for q in shots[1:]]
    sel='+'.join(f'between(n,{j-3},{j+2})' for j in cuts)
    folder=o/'Review'/outfilm.stem
    samples(outfilm,folder)
    run('-i',outfilm,'-an','-sn','-vf',f"select='{sel}',scale=224:126,tile=6x10:padding=2:margin=2:color=0x12292c",'-fps_mode','vfr','-q:v',2,folder/'Join_%02d.jpg')
    motion=[]
    for key,t in takes.items():
        md=diff[t['start']:t['end']-1]
        motion.append(dict(key=key,avg_abs_change=round(float(md.mean()),3),peak=round(float(md.max()),3),peak_frame=int(md.argmax())+1+t['start'],near_still_frames=int((md<.4).sum())))
    save(folder/'checks.json',dict(frames=ar.shape[0],min_luma=float(means.min()),motion=motion))
    print('Technical verification complete. Inspect contacts and joins in',folder)
def assemble(plan):
    assert set(plan['takes'])==set(takes)
    stem=plan['target']
    assert re.fullmatch('FromTheDeep_[A-Za-z0-9_]+',stem)
    movie=o/(stem+'.mp4')
    if movie.exists():raise FileExistsError(movie)
    selected={tag:select(tag,plan['takes'][tag]) for tag in takes}
    cache={'key':None}
    def fetch(q):
        t=timeline[int(q['id'][1:])-1]
        assert (t['id'],t['start'],t['end'])==(q['id'],q['start'],q['end'])
        if t['id']=='C45':
            roll=cut(dict(q,source='@993',frames=45,move='1.32,.52,.97>1.52,.49,.1'))
            seq=np.rint(np.linspace(0,44,t['frames'])).astype(int)
            return b''.join(roll[i*frame_size:(i+1)*frame_size] for i in seq)
        if t['kind']!='new':return cut(q)
        key=t['key']
        active=selected[key]
        if key!=cache['key']:
            cache.clear()
            cache['data']=run('-xerror','-i',o/active['mp4'],'-an','-sn','-vf','crop=1344:756:0:6,setsar=1,format=yuv420p','-f','rawvideo','-',ret=True)
            assert len(cache['data'])==96*frame_size
            cache['key']=key
        a=t['start']-takes[key]['start']
        portion=b''.join(cache['data'][i*frame_size:(i+1)*frame_size] for i in active['indices'][a:a+t['frames']])
        if t['id'] in ('C09','C44'):
            crop='hflip' if t['id']=='C44' else 'crop=704:396:320:116,scale=1344:756:flags=lanczos,setsar=1,format=yuv420p'
            return sp.check_output([str(ff),'-v','error','-f','rawvideo','-pix_fmt','yuv420p','-video_size','1344x756','-framerate','24','-i','-','-vf',crop,'-f','rawvideo','-'],input=portion)
        return portion
    compose(movie,fetch)
    save(o/'Review'/(stem+'_sources.json'),selected)
    validate(movie)
if __name__=='__main__':
    if len(sys.argv)==2 and sys.argv[1]=='--template':
        p=o/'Review/Selection.json'
        if p.exists():raise FileExistsError(p)
        cfg={k:dict(name=k,first=0,end=t['screen_frames'],notes='') for k,t in takes.items()}
        cfg['P18'].update(first=15,end=31)
        save(p,dict(target='FromTheDeep_03',takes=cfg))
        for k,t in takes.items():
            index=order(t,cfg[k])
            assert len(index)==t['screen_frames'] and max(index)<96
        assert sum(t['screen_frames'] for t in takes.values())==592
        print(p)
    elif len(sys.argv)==2:assemble(load(Path(sys.argv[1])))
    else:print('Pass an approved selection JSON.')
