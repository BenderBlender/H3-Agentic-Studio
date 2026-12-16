import json, subprocess, pathlib, hashlib, wave, re
import numpy as np
P=pathlib.Path
home=P(__file__).resolve().parent
out=P(r'V:\Tela_Output\FromTheDeep_Previs_01')
temp=P(r'V:\Tela_Cache\FromTheDeep_Previs_01')
src=P(r'R:\_Music_Ai\Albom_01\MP\Art\!_Art\Новая папка (58)\Новая папка (56)\Multfilm\Refs')
ff=home.parent/'bin'/'ffmpeg.exe'
fp=ff.with_name('ffprobe.exe')
plan=json.loads((out/'plan.json').read_text(encoding='utf8'))
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
assert digest(src/'FromTheDeep.mp3')==digest(out/'FromTheDeep.mp3')==plan['sha256']
names=['subject_definitions','summary','retention_analysis','detailed_description','overall_soundscape','non_diegetic_music']
for q in plan['shots']:
    text=(out/q['prompt_file']).read_text(encoding='utf8').strip()
    assert text==q['prompt']
    assert re.findall('^([a-z_]+):$',text,re.M)==names
    assert set(re.findall(r'<Picture (\d+)>',text))=={'1'}
    assert '{D}' not in text and len(q['refs'])==1 and digest(out/q['refs'][0])==q['ref_sha256']
    if q['who'] in ['Мамка','Сын']:
        assert '<d>[Russian] '+q['line']+'</d>' in text
    else: assert '<d>' not in text
    assert 96<=q['render_frames']<=360 and q['render_frames']-q['discard_tail']==q['frames']
    assert '||' not in text
counts=list(map(int,(temp/'segments.txt').read_text().split()))
expected=list(np.cumsum(counts)[:-1])
report={'source_inputs':[{'name':p.name,'sha256':digest(p)} for p in src.iterdir() if p.is_file()],'shots':20,'total_frames':sum(counts),'sections':names,'shots_with_delayed_reveal':['S04','S05'],'cuts_including_reveals':list(map(int,expected)),'files':{}}
with wave.open(str(temp/'track.wav'),'rb') as w:
    x=np.frombuffer(w.readframes(w.getnframes()),dtype='<i2')
for video in ['SCREEN.mp4','PREVIS.mp4']:
    p=out/video
    info=json.loads(subprocess.check_output([str(fp),'-v','error','-show_entries','stream=codec_name,duration,nb_frames,width,height,avg_frame_rate','-of','json',str(p)]))['streams']
    assert int(info[0]['nb_frames'])==1892 and info[0]['avg_frame_rate']=='24/1'
    assert abs(float(info[1]['duration'])-plan['audio_seconds'])<.000002
    audio=np.frombuffer(subprocess.check_output([str(ff),'-v','error','-i',str(p),'-map','0:a:0','-ar','48000','-ac','1','-f','s16le','-']),dtype='<i2')
    corr=float(np.corrcoef(x,audio[:len(x)])[0,1])
    assert corr>.99
    pixels=subprocess.check_output([str(ff),'-v','error','-i',str(p),'-map','0:v:0','-vf','scale=80:45:flags=area','-f','rawvideo','-pix_fmt','gray','-'])
    vid=np.frombuffer(pixels,dtype=np.uint8).reshape(-1,45,80).astype('int16')
    change=np.abs(np.diff(vid,axis=0)).mean(axis=(1,2))
    cuts=list(np.where(change>3)[0]+1)
    print(video,len(vid),round(corr,6),cuts)
    assert expected==cuts,(expected,cuts)
    report['files'][video]=dict(hash=digest(p),streams=info,audio_correlation_at_zero_lag=round(corr,6),cuts_verified=True)
for n in ['PREVIS.html','Storyboard.pdf','plan.json']:
    report['files'][n]=dict(hash=digest(out/n))
(out/'Text'/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')