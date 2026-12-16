"""Read-only checks on the picture, voice, approved prompt files and native latent bundles. Save review data."""
from film_review import *
import csv, re
name='FromTheDeep_v02'
project=read(w/'edit.json')
delivery='--final' in sys.argv
if delivery:
    movie=o/(name+'.mp4')
    edl=read(folder/(name+'_edl.json'))
    qc=read(folder/(name+'_QC.json'))
    assert sha(movie)==qc['sha256']
src=o.parent/'FromTheDeep_Previs_01'/'Sound_New'
assert sha(next(src.glob('*.mp3')))==sha(o/'Sound/Voice.mp3')
assert sha(src/'PorchBlues.flac')==sha(o/'Sound/PorchBlues.flac')
required=dict(draft_profile='turbo_8step_dynamic_cfg',draft_size='1344x768',fps=24,draft_steps=8,draft_dynamic_cfg=True,draft_cfg_base=1.1,draft_cfg_schedule='0.9 1.1 3.0 0.0',draft_lora_strength=0.8,draft_spark=False,draft_distance_attention=False,draft_sigma_refiner=False,draft_window_frames=0,draft_vae_encode='fp16',refine_spark=True,refine_distance_attention=False,refine_steps=8,refine_vae_encode='fp16',start_sigma=1.0,cfg=1,ic_sampler='hf8',output_size='2560x1440')
def small(p):
    data=sp.check_output([str(ff),'-v','error','-i',str(p),'-map','0:v','-vf','scale=160:90:flags=area','-pix_fmt','gray','-f','rawvideo','-'])
    return np.frombuffer(data,dtype='uint8').reshape(-1,90,160)
if delivery:
    frames=small(movie)
    assert len(frames)==1665
rows=[];full=[];ptr=0
for sid,q in cuts.items():
    assert ptr==q['start'] and q['end']==ptr+q['frames'] and q['render_frames']<=360
    ptr=q['end']
    cfg=project.get(sid,{})
    take=cfg.get('name',sid)
    p=o/'Drafts'/(take+'_draft.mp4')
    if not p.exists() and not delivery:continue
    bundle=o/'Drafts'/(take+'.regenerate')
    m=read(bundle/'workflow.json')
    errs=[k for k,v in required.items() if m[k]!=v]
    assert not errs,(take,errs)
    payload=bundle/'inputs'
    assert sha(payload/'prompt.txt')==sha(o/'Prompts'/(take+'.txt'))==m['prompt_sha256']==m['draft_prompt_sha256']
    assert sha(payload/'reference_01.png')==sha(o/'Frames'/(sid+'.png'))==m['references'][0]['sha256']
    assert sha(bundle/'draft.safetensors')==m['latent_sha256']
    assert sha(payload/'ic_prompt.txt')==m['ic_prompt_sha256']
    runpath=sorted((o/'Logs').glob(take+'_2*.json'))[-1]
    run=read(runpath)
    assert run['verified'] and run['status']==0 and run['thermal'] and m['frames']==q['render_frames']
    thermo=[json.loads(line) for line in runpath.with_name(runpath.stem+'_thermal.jsonl').read_text().splitlines() if line]
    peak=max(t['temperature'] for t in thermo if t['temperature'] is not None)
    limit=min(t['effective_limit'] for t in thermo)
    tel=run['perf'][0]
    stream=int(re.search(r'streamed_blocks=(\d+)',tel).group(1))
    rec=dict(id=sid,take=take,seconds=run['seconds'],max_temp=peak,min_effective_limit=limit,blocks_streamed=stream,report=runpath.name,manifest=str((bundle/'workflow.json').relative_to(o)),sha256_video=sha(p),sha256_prompt=m['prompt_sha256'],sha256_reference=m['references'][0]['sha256'],sha256_latent=m['latent_sha256'],perf=run['perf'])
    if delivery:
        idx=np.array(edl[p.name])
        assert idx.shape==(q['frames'],) and idx.min()>=0 and idx.max()<m['frames']
        start=q['start'];end=q['end']
        before=small(p)[idx];after=frames[start:end]
        errors=np.abs(before.astype('int16')-after.astype('int16')).mean(axis=(1,2))
        assert errors.max()<2.0,(sid,errors.max())
        assert qc['motion'][sid]>.01
        row=dict(id=sid,title=q['title'],in_frame=start,out_exclusive=end,in_tc=q['tc_in'],out_tc=q['tc_out'],frames=q['frames'],seconds=round(q['frames']/24,6),voice_in=q.get('voice_start'),voice_out=q.get('voice_end'),who=q['who'],line=q['line'],take=take,source_frames=m['frames'],source_min=int(idx.min()),source_max=int(idx.max()),native_seed=m['draft_seed'],edit_pts=json.dumps(cfg['map'] if 'map' in cfg else [[0,int(idx[0])],[len(idx)-1,int(idx[-1])]]))
        rows.append(row)
        rec.update(max_frame_luma_MAE=float(errors.max()),mean_frame_luma_MAE=float(errors.mean()))
    full.append(rec)
assert ptr==1665
print('Native bundles OK',len(full),'seconds',sum(x['seconds'] for x in full),'slowdown',min(x['min_effective_limit'] for x in full),'max_temp',max(x['max_temp'] for x in full))
if not delivery:sys.exit(0)
assert len(full)==len(edl)==len(rows)==20
assert all(k in ['target',*cuts] for k in project)
with (folder/'Cut.csv').open('w',encoding='utf-8-sig',newline='') as f:
    writer=csv.DictWriter(f,fieldnames=rows[0].keys(),delimiter=';')
    writer.writeheader();writer.writerows(rows)
save(folder/'Edit.json',project)
# Check every spoken interval, including pauses, against the source and muxed master.
signals=[]
for fn in ('Voice.mp3','Voice_level.wav','Music_edit.wav','Mix.wav'):
    a,r=sf.read(o/'Sound'/fn,always_2d=True)
    assert r==48000 and a.shape==(3328978,2)
    signals.append(a.mean(axis=1))
v,vl,bed,mix=signals
assert np.max(np.abs(vl+bed-mix))<.000001
assert np.max(np.abs(bed[round(43.22*r):round(58.39*r)]))==0
def stamp(x):
    h,m,ss=x.split(':')
    return round((int(h)*3600+int(m)*60+float(ss.replace(',','.')))*r)
intervals=[]
for block in (o/'Sound/FromTheDeep.srt').read_text(encoding='utf8').strip().split('\n\n'):
    number,t,line=block.splitlines()
    a,b=map(stamp,t.split(' --> '))
    assert a<b and (not intervals or a>=intervals[-1]['end_sample'])
    cc=float(np.corrcoef(v[a:b],vl[a:b])[0,1])
    assert cc>.9999
    intervals.append(dict(line=line,start_sample=a,end_sample=b,voice_correlation=cc))
assert len(intervals)==27
encoded={}
for out,expected in [(movie,mix),(folder/'Lower.mp4',vl+bed*10**(-5/20)),(folder/'Voice.mp4',vl)]:
    raw=sp.check_output([str(ff),'-v','error','-i',str(out),'-map','0:a','-ac','1','-ar','48000','-f','f32le','-'])
    aac=np.frombuffer(raw,dtype='float32')[:len(v)]
    corr=float(np.corrcoef(aac,expected)[0,1])
    min_cue=min(float(np.corrcoef(aac[x['start_sample']:x['end_sample']],expected[x['start_sample']:x['end_sample']])[0,1]) for x in intervals)
    assert corr>.99 and min_cue>.99
    loud=sp.run([str(ff),'-nostdin','-i',str(out),'-map','0:a','-af','ebur128=peak=true','-f','null','-'],capture_output=True).stderr.decode('utf8','replace').split('Summary:')[-1]
    integrated=float(re.search(r'I:\s+([-\d.]+) LUFS',loud).group(1))
    dbtp=float(re.search(r'Peak:\s+([-\d.]+) dBFS',loud).group(1))
    assert dbtp<0
    encoded[out.name]=dict(sha256=sha(out),zero_lag_mix_corr=corr,worst_cue_corr=min_cue,lufs=integrated,dbtp=dbtp)
print('Audio',encoded)
stats=dict(frames=ptr,fps=24,video_duration=ptr/24,audio_duration=len(v)/r,source_samples_per_channel=len(v),audio_end_padding_ms=round((ptr/24-len(v)/r)*1000,5),max_frame_luma_MAE=max(x['max_frame_luma_MAE'] for x in full),voice_sha256=sha(o/'Sound/Voice.mp3'),music_sha256=sha(o/'Sound/PorchBlues.flac'),native_settings=required,only_draft_rendered=True,native=full,voice_intervals=intervals,delivery_files=encoded)
print('Video frames checked',ptr,'max luma error',stats['max_frame_luma_MAE'])
save(folder/'Verification.json',stats)