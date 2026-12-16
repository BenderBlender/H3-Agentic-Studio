from pathlib import Path
import csv,hashlib,json,math,re,shutil
p=Path(r'V:\Tela_Output\FromTheDeep_Previs_01')
o=Path(r'V:\Tela_Output\FromTheDeep_Film_01')
c=Path(r'V:\Tela_Cache\FromTheDeep_Film_01')
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def ts(s):
    t=round(1000*s)
    return f'{t//60000:02}:{t//1000%60:02}.{t%1000:03}'
def tc(f):return f'{f//1440:02}:{f//24%60:02}:{f%24:02}'
def save(p,t):p.write_text(t,encoding='utf-8')
plan=json.loads((p/'plan.json').read_text(encoding='utf8'))
marks=[0,185,254,325,454,562,629,731,798,825,893,960,1038,1101,1167,1234,1294,1404,1492,1572,1665]
spans=[(1.53,7.51),(7.945,10.015),(10.84,13.44),(13.68,18.28),(18.99,23.355),(23.52,25.62),(26.40,29.96),(30.66,33.21),(33.30,34.35),(34.39,36.98),(37.43,39.27),(40.22,42.86),(43.36,45.68),(45.90,48.31),(48.77,51.11),(51.55,53.64),(54.07,57.76),(58.98,62.10),(62.25,65.43)]
split={0:(4.65,'на почве'),3:(16.47,'А Бубба'),4:(20.92,'добрых две'),6:(28.41,'пробурился'),12:(44.33,'Звони'),14:(49.38,'папка ж'),16:(55.81,'Нашёл время'),17:(60.90,'покойный папаша')}
audio_length=3328978/48000
plan.update(status='DRAFT_PRODUCTION',master='Sound/Voice.mp3',sha256=sha(o/'Sound/Voice.mp3'),music='Sound/PorchBlues.flac',music_sha256=sha(o/'Sound/PorchBlues.flac'),samples=3328978,audio_seconds=audio_length,timeline_frames=1665,master_audio='Voice at 0. Music cut around dialogue. Discard generated audio.',audio_mix='Sound/Mix.wav')
assert math.ceil(audio_length*24)==marks[-1]
(o/'Frames').mkdir(exist_ok=True)
edits={
1:{'4.30':'4.75','5.90':'6.05','6.15':'6.26'},
2:{'0.95':'0.87','1.60':'1.42','2.10':'1.75'},
3:{'3.40':'2.55'},
4:{'3.85':'2.88','5.25':'3.96'},
6:{'0.75':'0.54','1.95':'1.60','2.80':'2.38'},
7:{'2.55':'1.98','4.35':'3.50'},
8:{'1.65':'1.05','2.45':'1.72','3.70':'2.50'},
9:{'0.85':'0.52','1.15':'0.72','1.50':'1.01'},
10:{'0.60':'0.40','1.25':'0.95','2.35':'2.14'},
11:{'1.85':'1.71','2.80':'2.53'},
12:{'0.35':'0.27','1.40':'1.24','2.25':'2.12'},
13:{'0.15':'0.11','1.15':'1.06','2.15':'2.02'},
14:{'0.80':'0.85','1.55':'1.63','2.05':'2.12'},
15:{'0.20':'0.14','1.10':'0.76','2.55':'2.37'},
16:{'1.25':'1.38'},
17:{'2.05':'1.92','2.95':'2.66','3.95':'3.83'},
18:{'1.30':'1.05','2.05':'1.80'},
19:{'1.35':'1.09','2.30':'1.85'},
20:{'0.40':'0.25','0.60':'0.46','1.15':'1.05'}}
cues=[]
plate=[]
for k,q in enumerate(plan['shots']):
    sid=q['id'];a,b=marks[k:k+2];n=b-a
    assert 0<n<=360
    sec=max(4,math.ceil(n/24))
    q['old_in']=q['in_time'];q['old_out']=q['out_time']
    q['shift']=round((a-q['start'])/24,3)
    q.update(start=a,end=b,frames=n,seconds=round(n/24,6),tc_in=tc(a),tc_out=tc(b),in_time=ts(a/24),out_time=ts(min(audio_length,b/24)),keep=[0,n],render_frames=sec*24,discard_tail=sec*24-n)
    if k<19:
        x,y=spans[k]
        assert a/24<=x<y<=b/24,(k,a/24,x,y,b/24)
        q.update(voice_start=x,voice_end=y)
        t=q['line']
        if k in split:
            z,label=split[k];pos=t.index(label)
            cues.extend([(x,z-.03,t[:pos].rstrip()),(z,y,t[pos:])])
        else:cues.append((x,y,t))
    v=q['prompt']
    if k!=4:
        v=re.sub(r'one [0-9]+-second widescreen',f'one {sec}-second widescreen',v)
        v=re.sub(r' Resolve the action by .*?Do not repeat the action\.','',v)
        v=re.sub(r'\b\d+\.\d{2}\b',lambda m:edits.get(k+1,{}).get(m[0],m[0]),v)
        tail=f' Resolve the action by {n/24:.3f} seconds and hold that final pose through {sec}.00 seconds for the edit. Do not repeat the action.' if n<sec*24 else ''
        marker=' Only the indicated' if q['who'] in ('Сын','Мамка') else ' This is a silent'
        assert marker in v
        if q['who'] in ('Сын','Мамка'):
            speech=f' The speaking interval is {x-a/24:.2f} to {y-a/24:.2f} seconds. Close the speaker’s lips after the last syllable.'
            v=v.replace(marker,speech+marker)
        v=v.replace(marker,tail+marker)
    q.update(prompt=v,prompt_file=f'Prompts/{sid}.txt')
    fp=o/q['prompt_file']
    if fp.exists():
        assert fp.read_text(encoding='utf-8').strip()==v
    else:save(fp,v+'\n')
    rp=q['refs'][0]
    if not (o/rp).exists():shutil.copyfile(p/rp,o/rp)
    assert sha(o/rp)==q['ref_sha256']
    if k==3:plate.extend([70,n-70])
    elif k==4:plate.extend([65,n-65])
    else:plate.append(n)
assert sum(plate)==1665 and len(plate)==22
save(c/'segments.txt','\n'.join(map(str,plate)))
save(o/'timing.json',json.dumps(plan,ensure_ascii=False,indent=2))
save(o/'Sound'/'FromTheDeep.srt','\n\n'.join(f"{i}\n00:{ts(x)} --> 00:{ts(y)}\n{t}".replace('.',',',2) for i,(x,y,t) in enumerate(cues,1))+'\n')
with (o/'Review'/'Timing.csv').open('w',encoding='utf-8-sig',newline='') as f:
    cols='id title old_in in_time shift out_time start end frames render_frames discard_tail voice_start voice_end who line'.split()
    writer=csv.DictWriter(f,fieldnames=cols,extrasaction='ignore',delimiter=';')
    writer.writeheader()
    writer.writerows(plan['shots'])
for q in plan['shots']:print(q['id'],q['in_time'],q['frames'],q['render_frames'],q['line'][:20])
