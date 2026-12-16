from pathlib import Path
import json, csv, hashlib, base64, math, shutil, html, re
W=Path(__file__).resolve().parent
O=Path(r'V:\Tela_Output\FromTheDeep_Previs_01')
T=Path(r'V:\Tela_Cache\FromTheDeep_Previs_01')
L=78.8035625
FPS=24
def save(p,t):
    p.write_text(t,encoding='utf-8')
def read(name):
    return (W/name).read_text(encoding='utf-8')
def data(p,m='image/jpeg'):
    return 'data:'+m+';base64,'+base64.b64encode(p.read_bytes()).decode()
def stamp(t):
    ms=round(t*1000)
    return f'{ms//60000:02}:{ms//1000%60:02}.{ms%1000:03}'
def tc(n):
    return f'{n//1440:02}:{n//24%60:02}:{n%24:02}'
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
for f in ('MASTER_PROMPT.md','ImageGen_prompts.md'):
    shutil.copyfile(W/f,O/'Text'/f)
exec(read("subjects.py"))
rows=[l.split('|') for l in read('shots.txt').strip().splitlines()]
picks=[l.split('|') for l in read('choices.txt').strip().splitlines()]
assert len(picks)==9 and len(rows)==20
decision_intro='Восемь раундов по фрагментам и отдельная контрольная тройка для коды. Один отдельный агент той же модельной среды видел обезличенные варианты без указания лидера. Это редакторская оценка, без зрительского теста. Дальнейшие раунды учитывали уже выбранные решения. Варианты ниже даны в сокращении.'
rubric='Ритм и читаемость 30%  ·  Юмор 25%  ·  Визуальные рифмы 20%  ·  Верность материалу 15%  ·  Естественность 10%'
protocol=['# Отбор постановки по C+',decision_intro,rubric,'Текст и фонограмма зафиксированы. Рифмы из песенной методики заменены повтором жестов и форм. При ничьей сохраняется исходная версия. Сравнивались локальные постановки, числовой рейтинг фильму не присваивался.']
for i,(topic,old,a,b,c,v,why) in enumerate(picks,1):
    protocol += ['## '+(f'{i:02}  ' if i<9 else 'Отдельная проверка  ')+topic, '\n'.join('- '+s for s in (a,b,c)), f'**Выбор {v}.** {why}']
save(O/'Text'/'C_plus.md','\n\n'.join(protocol))
acts=['Две идеи','Годзилла','Кто здесь главный','Вторая догадка']
shots=[]
voice={'Мамка':('S2','shouts in a raspy, clipped adult female voice'),'Сын':('S1','answers in an unhurried young adult male voice')}
script=['# Из глубины  /  Режиссёрский сценарий','В мелком пруду за домом встаёт Годзилла, подтверждая первую бредовую идею покойного отца. Всего один мамкин окрик подтверждает вторую.','Место действия — Восточный Техас. От рассвета до позднего утра. Весь фильм звучит исходная запись. Голос рассказчика принадлежит сыну. S13–S17 исполняются в кадре. Текст коды S20 — монтажная ремарка. Таймкод приведён в минутах, секундах и миллисекундах.']
cues=[]
for i,fields in enumerate(rows):
    start,title,who,line,cam,action,check,sub,aim,motion,foley=fields
    a=int(start)
    b=int(rows[i+1][0]) if i<19 else math.ceil(L*24)
    dur=b-a
    sec=max(4,math.ceil(dur/24))
    sid=f'S{i+1:02}'
    act=acts[0 if i<4 else 1 if i<11 else 2 if i<17 else 3]
    if i in [0,4,11,17]: script+=['## '+act]
    if who in voice:
        sp,delivery=voice[who]
        motion=motion.replace('{D}',f'<Subject 1> ({sp}) {delivery}, saying <d>[Russian] {line}</d>')
        sound='Only the indicated speaker articulates the line. All other mouths remain silent.'
    else:
        assert '{D}' not in motion
        sound='This is a silent acting beat. No speaking, singing or imitation of the external narrator.'
    ext=''
    if sec*24>dur: ext=f' Resolve the action by {dur/24:.3f} seconds and hold that final pose through {sec}.00 seconds for the edit. Do not repeat the action.'
    ref='Frames/'+sid+'.png'
    assert (O/ref).exists()
    defs,keeps,joined=labels(sid,sub)
    prompt=f"""subject_definitions:
{defs}
<Picture 1> is the pose and layout guide for [Shot 1]. It shows a key beat within the action.

summary:
[reference generation] {aim} in one {sec}-second widescreen animated take. Use {joined} from <Picture 1> for the design, proportions and staging.

retention_analysis:
{keeps}
<Picture 1> ([Shot 1] staging guide): partially_preserved - match the featured pose at its described beat. Surround it with the earlier and later poses in the action below.

detailed_description:
Classic hand-inked 1940s American cel animation in warm Technicolor, with firm tapered contour lines, clear silhouettes and two-tone painted cels over a softly brushed gouache background. Warm morning light comes from upper left, with cool teal shade and golden edges.
[Shot 1] Preserve {joined} as shown in <Picture 1>, animating toward the guide pose. {motion}{ext} {sound} Keep all timing relative to the start of this take. Use clear anticipation, weight and a delayed settle. Preserve anatomy and prop continuity. One uninterrupted full-bleed frame, without lettering, subtitles, paper edges, panel divisions or camera cuts.

overall_soundscape:
{foley}

non_diegetic_music:
N/A"""
    assert 4<=sec<=15 and 0<dur<=360
    save(O/'Tela'/f'{sid}.txt',prompt+'\n')
    q=dict(id=sid,act=act,title=title,who=who,line=line,camera=cam,action=action,check=check,start=a,end=b,frames=dur,seconds=round(dur/24,6),render_frames=sec*24,keep=[0,dur],discard_tail=sec*24-dur,tc_in=tc(a),tc_out=tc(b),in_time=stamp(a/24),out_time=stamp(min(b/24,L)),seed_proposed=582600+i+1,refs=[ref],ref_sha256=sha(O/ref),prompt_file='Tela/'+sid+'.txt',prompt=prompt)
    shots.append(q)
    script+=[f"### {sid}  ·  {title}  /  {q['in_time']} – {q['out_time']}",f"**{who}**  {line}",f"**{cam}**  {action}",f"*Контроль.* {check}",f"В монтаж идут первые {dur} кадр. из {sec*24}. [Ключевая поза](../{ref})  ·  [Промпт H3](../Tela/{sid}.txt)"]
    if i<19:
        split={0:[(1.55,'Мамка говорила, что у покойного папаши'),(4.19,'на почве самогона развились две бредовые идеи.')],3:[(16.03,'был по яйца моему брату Буббе.'),(19.80,'А Бубба у нас коротконогий.')],4:[(22.76,'Так что, когда из этого пруда'),(24.40,'добрых две минуты вставал Годзилла,')],6:[(30.33,'Видать, японский сукин сын'),(33.25,'пробурился к нам снизу!')],12:[(51.08,'Бубба!'),(52.10,'Звони шерифу!')],14:[(56.45,'Мам,'),(57.35,'папка ж три года как помер.')],16:[(61.86,'Господи Иисусе!'),(63.63,'Нашёл время придуриваться!')]}
        aa={1:8.08,2:11.84,5:27.3,7:35.65,8:39.63,9:41.32,10:44.32,11:47.77,13:53.62,15:59.32,17:66.90,18:71.06}
        en=[7.47,10.19,15.57,21.96,26.87,29.35,34.98,39.34,41.05,44.03,46.75,50.51,53.39,56.05,58.80,61.39,65.59,70.64,74.61]
        parts=split.get(i,[(aa.get(i,a/24),line)])
        assert ' '.join(z[1] for z in parts)==line
        for j,(t,st) in enumerate(parts):
            y=parts[j+1][0]-.035 if j+1<len(parts) else en[i]
            assert a/24<=t<y<=b/24,(i,t,y)
            cues.append(dict(start=t,end=y,text=st,shot=sid))
srt='\n\n'.join(f"{i}\n00:{stamp(c['start'])} --> 00:{stamp(c['end'])}\n{c['text']}".replace('.',',',2) for i,c in enumerate(cues,1))
save(O/'Text'/'FromTheDeep.srt',srt+'\n')
save(O/'Text'/'Scenario.md','\n\n'.join(script))
save(O/'Text'/'Transcript.txt','\n'.join(q['in_time']+'   '+q['who']+'   '+q['line'] for q in shots[:-1]))
save(O/'Text'/'H3_all.md','# Из глубины · H3\n\n'+'\n\n'.join(f"## {q['id']} · {q['title']}\n\n{q['refs'][0]} · {q['render_frames']} кадров · оставить первые {q['frames']}\n\n"+chr(96)*3+'text\n'+q['prompt']+'\n'+chr(96)*3 for q in shots))
plan=dict(status='AWAITING_OWNER_REVIEW',executable=False,master='FromTheDeep.mp3',sha256=sha(O/'FromTheDeep.mp3'),sample_rate=48000,samples=3782571,audio_seconds=L,master_audio='Keep the original track at 0. Mute all synthetic audio.',fps=24,timeline_frames=1892,range='start inclusive, end exclusive',aspect='16:9',draft=dict(profile='turbo_8step_dynamic_cfg',steps=8,weight=.8,cfg=1.1,schedule=[.9,1.1,3,0],spark=False,distance_attention=False,sigma_refiner=False,B32=False,x2=False,vae_encode='fp16',size=[1344,768],ref_tokens='full',ref_max_mp=1.5),refine=dict(profile='IC hf8',start_sigma=1,cfg=1,steps=8,spark=True,distance_attention=False,vae_encode='fp16',size=[2560,1440]),shots=shots)
save(O/'plan.json',json.dumps(plan,ensure_ascii=False,indent=2))
with (O/'Text'/'Timeline.csv').open('w',encoding='utf-8-sig',newline='') as f:
    cols='id title tc_in tc_out in_time out_time start end frames render_frames discard_tail who line camera action check prompt_file seed_proposed'.split()
    writer=csv.DictWriter(f,fieldnames=cols,extrasaction='ignore',delimiter=';')
    writer.writeheader()
    writer.writerows(shots)
assert all(x['end']==y['start'] for x,y in zip(shots,shots[1:])) and sum(q['frames'] for q in shots)==1892
print('Shots',len(shots),'draft',sum(q['render_frames'] for q in shots)/24,'seconds. Cues',len(cues))
if (W/'viewer.html').exists():
    ui=dict(shots=[dict(**s,img=data(T/(s['id']+'.jpg'))) for s in shots],boots=data(T/'boots.jpg'),dock=data(T/'dock.jpg'),model=data(T/'Godzilla.jpg'),picks=picks,cues=cues,decision=decision_intro,rubric=rubric,master=read('MASTER_PROMPT.md'))
    page=read('viewer.html').replace('___DATA___',json.dumps(ui,ensure_ascii=False).replace('</','<\\/')).replace('___SOUND___',data(O/'FromTheDeep.mp3','audio/mpeg'))
    save(O/'PREVIS.html',page)
if (W/'book.py').exists():
    exec(read('book.py'))
