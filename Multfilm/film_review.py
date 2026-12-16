"""Timelines and contact sheets for the approved film. No generation calls."""
from pathlib import Path
import json, subprocess as sp, sys, hashlib
import numpy as np
import soundfile as sf
o=Path(r'V:\Tela_Output\FromTheDeep_Film_01')
c=Path(r'V:\Tela_Cache\FromTheDeep_Film_01')
w=Path(__file__).resolve().parent
ff=w.parent/'bin/ffmpeg.exe'
probe=ff.with_name('ffprobe.exe')
plan=json.loads((o/'timing.json').read_text(encoding='utf8'))
folder=o/'Review'
cuts={s['id']:s for s in plan['shots']}
def read(p):
    return json.loads(p.read_text(encoding='utf8'))
def save(p,d):
    p.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def call(*args):
    sp.run([str(ff),'-nostdin','-v','error','-y',*map(str,args)],check=True)
def probe_file(p):
    return json.loads(sp.check_output([str(probe),'-v','error','-show_entries','stream=codec_name,width,height,duration,avg_frame_rate,nb_frames','-of','json',str(p)]))['streams']
def check_edit(p,board=False):
    info=probe_file(p)
    assert int(info[0]['nb_frames'])==1665 and info[0]['avg_frame_rate']=='24/1'
    assert abs(float(info[1]['duration'])-plan['audio_seconds'])<.000005
    audio=sp.check_output([str(ff),'-v','error','-i',str(p),'-map','0:a','-ac','1','-ar','48000','-f','f32le','-'])
    audio=np.frombuffer(audio,dtype='float32')
    mix,s=sf.read(o/'Sound'/'Mix.wav')
    v,s=sf.read(o/'Sound'/'Voice.mp3')
    vl,s=sf.read(o/'Sound'/'Voice_level.wav')
    assert s==48000 and len(v)==len(mix)==plan['samples']
    corr=np.corrcoef(audio[:len(mix)],mix.mean(axis=1))[0,1]
    assert corr>.99
    phrases=[]
    for q in list(cuts.values())[:-1]:
        a=round(s*q['voice_start']);b=round(s*q['voice_end'])
        r=float(np.corrcoef(v[a:b,0],vl[a:b,0])[0,1])
        assert r>.9999
        phrases.append(r)
    vi=sp.check_output([str(ff),'-v','error','-i',str(p),'-map','0:v','-vf','scale=64:36:flags=area','-pix_fmt','gray','-f','rawvideo','-'])
    vi=np.frombuffer(vi,dtype='uint8').reshape(-1,36,64).astype('float32')
    changes=np.abs(np.diff(vi,axis=0)).mean(axis=(1,2))
    assert len(vi)==1665
    report=dict(streams=info,audio_samples=len(v),correlation_zero_lag=float(corr),speech_min_corr=min(phrases),checked_spoken_shots=len(phrases),sha256=sha(p))
    if board:
        expected=list(map(int,np.cumsum(list(map(int,(c/'segments.txt').read_text().split())))[:-1]))
        actual=list(map(int,np.where(changes>3)[0]+1))
        assert expected==actual,(expected,actual)
        report.update(cuts=actual)
    else:
        report['motion']={k:round(float(changes[q['start']:q['end']-1].mean()),3) for k,q in cuts.items()}
    save(folder/(p.stem+'_QC.json'),report)
    print(p.name,report['streams'][0]['nb_frames'],report['speech_min_corr'],report['correlation_zero_lag'])
def review(name):
    q=cuts[name[:3]]
    p=o/'Drafts'/(name+'_draft.mp4')
    m=read(o/'Drafts'/(name+'.regenerate')/'workflow.json')
    st=probe_file(p)
    n=int(st[0]['nb_frames'])
    assert n==m['frames'] and st[0]['avg_frame_rate']=='24/1'
    keys=sorted({0,n-1,q['frames']-1,*np.linspace(0,n-1,12).astype(int).tolist()})
    keys=[i for i in keys if i<n]
    select='+'.join(f'eq(n\\,{k})' for k in keys)
    rows=(len(keys)+3)//4
    call('-i',p,'-vf',f"select='{select}',scale=304:171,tile=4x{rows}:nb_frames={len(keys)}:margin=2:padding=2:color=0x162b2b",'-frames:v','1','-q:v','2',folder/(name+'_grid.jpg'))
    print(name,'contact',keys,'keep',q['frames'],'of',n)
    r=folder/(name+'_sound.mp4')
    call('-i',p,'-ss',q['start']/24,'-i',o/'Sound/Mix.wav','-map','0:v','-map','1:a','-t',f"{q['frames']/24:.8f}",'-vf','scale=1344:756,setsar=1,format=yuv420p','-c:v','libx264','-crf','14','-preset','veryfast','-threads','5','-c:a','aac','-b:a','256k','-movflags','+faststart',r)
    return r
def assemble(edit):
    target=edit.get('target','Film_Draft_01')
    parts=[]
    for sid,q in cuts.items():
        cfg=edit.get(sid,{})
        name=cfg.get('name',sid)
        p=o/'Drafts'/(name+'_draft.mp4')
        n=int(probe_file(p)[0]['nb_frames'])
        a=cfg.get('first',0);b=cfg.get('last',min(n,a+q['frames']))
        assert 0<=a<b<=n
        useful=q['frames']
        order=cfg.get('map')
        if order:
            assert order[0][0]==0 and order[-1][0]==useful-1
            ix=np.rint(np.interp(np.arange(useful),*zip(*order))).astype(int)
        else:ix=np.rint(np.linspace(a,b-1,useful)).astype(int)
        assert ix.min()>=0 and ix.max()<n
        parts.append((p,ix))
    mp4=o/(target+'.mp4')
    if mp4.exists():raise FileExistsError(mp4)
    pre=c/(target+'_temp.mp4')
    cmd=[str(ff),'-y','-v','error','-f','rawvideo','-pix_fmt','yuv420p','-video_size','1344x756','-framerate','24','-i','-','-i',str(o/'Sound/Mix.wav'),'-i',str(o/'Sound/FromTheDeep.srt'),'-map','0:v','-map','1:a','-map','2:s','-c:v','libx264','-crf','13','-preset','fast','-threads','6','-c:a','aac','-b:a','320k','-c:s','mov_text','-metadata:s:s:0','language=rus','-disposition:s:0','0','-movflags','+faststart',str(pre)]
    frame_bytes=1344*756*3//2
    with sp.Popen(cmd,stdin=sp.PIPE) as enc:
        for p,idx in parts:
            raw=sp.check_output([str(ff),'-v','error','-i',str(p),'-an','-vf','scale=1344:756:flags=lanczos,setsar=1','-pix_fmt','yuv420p','-f','rawvideo','-'])
            assert len(raw)>=(idx.max()+1)*frame_bytes
            for i in idx:enc.stdin.write(raw[i*frame_bytes:(i+1)*frame_bytes])
        enc.stdin.close()
        if enc.wait():raise RuntimeError('Film encode failed')
    pre.rename(mp4)
    save(folder/(target+'_edl.json'),{p.name:ix.tolist() for p,ix in parts})
    check_edit(mp4)
if __name__=='__main__':
    for item in sys.argv[1:]:
        if item=='board':check_edit(folder/'Timing.mp4',True)
        elif item.endswith('.json'):assemble(read(w/item))
        else:review(item)
