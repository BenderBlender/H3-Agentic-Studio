from montage import *
import shutil
hist=json.loads(read(old/'timing.json'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
focus="""Let the camera find two clues at a silent man's feet
Compare two objects below the camera with a silent shift of the eyes
Follow one amber bead to a match on the shape of a nose
Open an empty world and wake its smallest tenant
Find the angler and follow a tug into the pond
Let a curious tadpole lead the eye to a gigantic boot
Reveal how little distance separates the fisherman from the bottom
Reveal the eye of the giant underneath the skiff
Follow a Japanese souvenir up out of the shaft
Give the violent splash a comically polite ending
Ride the skiff as the giant sends it flying
Establish the two halves of the street and the first target
Take the blue blast from the point of view of the eaves
Show what the doomed roof sees
Make a fuzzy slipper land harder than the giant
Transfer the force of an order to a telephone receiver
Let the telephone base follow the listener a beat late
Turn one photograph over to show the matching pair of noses
Let the shallow bottom suddenly give way under just one planted boot""".splitlines()
labels="""the graveside reveal
his silent reaction
the drop on the jug
the closed globe|the open globe and sleeping spider|the waking spider
the angler by the reeds
the approach to the hook|the relative position of the hook and boot beneath the surface
the split-level reveal
the rising eye
the dark shaft with the small toy|the same toy near the surface
the airborne pose|the buoyant final pose
the tilted horizon from inside the boat
the high view of the street
the left roof under fire
the foreshortened soles
the slipper touching the floor
the startled fisherman|the receiver at his ear
the suspended base
the front print|the edge-on frame|the back print
the initial planted feet|the sand cracking|the sudden slip|the arrested fall""".splitlines()
def prompt(no,refs,sub,body,sound):
 ids=[f'<Picture {i+1}>' for i in range(len(refs))]
 link=' and '.join(ids)
 pictures='\n'.join(f'{k} is the visual guide to {ref} in [Shot 1].' for k,ref in zip(ids,refs))
 ret='\n'.join(f'{k} ([Shot 1] pose guide): partially_preserved - retain the design, materials and staging at this beat. Animate the actions connecting the poses.' for k in ids)
 return f"""subject_definitions:
<Subject 1> is {sub} as shown in {link}.
{pictures}

summary:
[reference generation] {focus[int(no)-1]} in one continuous four-second widescreen animated take of <Subject 1>. Use {link} as visual guidance.

retention_analysis:
<Subject 1> (appears in [Shot 1]): fully_preserved - preserve the identity, proportions, colours and silhouette of {sub}.
{ret}

detailed_description:
Classic hand-inked 1940s American theatrical cel animation, tapered ink strokes, expressive silhouettes, two-tone cel shadows, painted gouache background, warm sunlight from upper left, golden highlights and cool turquoise shade. Clear foreground, middle distance and background.
[Shot 1] Animate <Subject 1> according to {link}. {body} All times are in seconds from the start of this take. Stage the motion with a precise onset, weight, follow-through and a readable finish. Let the final action settle with only residual motion until 4.00. No repeat. Keep any printed portraits rigid and silent. No speech, singing, or mouthing an off-screen voice. One full-bleed image throughout. No cuts, lettering, captions, panel dividers or borders.

overall_soundscape:
{sound}

non_diegetic_music:
N/A
"""
def stage():
 d=o/'Text';t=o/'Prompts'
 (t/'Art').mkdir(exist_ok=True)
 (t/'Archive').mkdir(exist_ok=True)
 for f in w.glob('img_*.json'):shutil.copyfile(f,t/'Art'/f.name)
 shutil.copyfile(old/'Sound/FromTheDeep.srt',o/'Sound/FromTheDeep.srt')
 tasks=[];used={};prompts={}
 full=['# Из глубины · Дубли H3','Порядок изображений соответствует номерам Picture. Таймкод относится к полному фильму, секунды в тексте промпта отсчитываются от начала дубля. Сгенерированный звук в фильм не попадает.']
 for line in read(w/'takes.txt').strip().splitlines():
  no,ns,sub,body,sound=line.split('|');ref=ns.split(','); tag='P'+no
  names=labels[int(no)-1].split('|')
  assert len(names)==len(ref)
  s=[x for x in shots if x['task']==no]
  assert s and sum(v['frames'] for v in s)==s[-1]['end']-s[0]['start']<=96
  refs=[f'Frames/{stem}.png' for stem in ref]
  sub=sub.replace("the owner's","the established")
  p=prompt(no,names,sub,body,sound).replace('’',"'")
  assert p.isascii() and len(set(re.findall(r'<Picture (\d+)>',p)))==len(refs),no
  prompts[tag]=p
  f=t/(tag+'.txt')
  f.write_text(p,encoding='utf8')
  tasks.append(dict(id=tag,segments=[v['id'] for v in s],start=s[0]['start'],end=s[-1]['end'],screen_frames=sum(v['frames'] for v in s),render_frames=96,seed_proposed=583000+int(no),refs=refs,ref_sha256=[sha(o/r) for r in refs],prompt='Prompts/'+f.name,prompt_sha256=sha(f)))
  full.extend(['',f"## {tag} · {s[0]['at']}–{s[-1]['out']} · "+' / '.join(v['title'] for v in s),'\n'.join(f"{idx}. [{Path(r).stem}](../{r})" for idx,r in enumerate(refs,1)),'~~~text',p.strip(),'~~~'])
  for v in s:v.update(key=tag,kind='new',refs=refs)
 assert len(tasks)==len(set(q['id'] for q in tasks))==19
 for x in shots:
  if x['task']=='V':
   a=int(x['source'][1:]);b=a+x['frames'];h=next(s for s in hist['shots'] if s['start']<=a<s['end'])
   assert b<=h['end'],(b,h)
   tag=h['id'];p=old/'Prompts'/(tag+'.txt')
   if tag not in used:
    used[tag]=1;prompts[tag]=read(p);shutil.copyfile(p,t/'Archive'/p.name)
   x.update(key=tag,kind='reuse',refs=[],origin=[a,b])
  elif x['task']=='PHOTO':
   tag='F'+x['id'][1:]
   prompts[tag]="Монтажная вставка из готового рисунка. Генератор не используется.\n\n"+x['action']+' '+x['camera']+'\n\nКадрирование от начала до конца (масштаб, доля смещения по X и Y)\n'+x['move']+'. Плавный разгон и торможение по косинусной кривой.'
   x.update(key=tag,kind='photo',refs=['Frames/'+x['source']+'.png'])
  x['role']='Рассказчик'
  if x['start']>=1572 or x['cue']=='Музыка и пауза':x['role']='Музыка'
  elif 1038<=x['start']<1167 or 1234<=x['start']<1404:x['role']='Мамка'
  elif 1167<=x['start']<1234:x['role']='Сын'
  if x['id']=='C14':x['previs_flip_x']=True
 save(o/'Timeline.json',shots)
 save(o/'Takes.json',dict(draft=hist['draft'],refine=hist['refine'],fps=24,mode='draft_only',shots=tasks))
 (d/'H3.md').write_text('\n\n'.join(full),encoding='utf8')
 with (o/'Cut.csv').open('w',encoding='utf-8-sig',newline='') as f:
  csvout=csv.writer(f,delimiter=';')
  csvout.writerow(['№','Вход','Выход не включён','Первый кадр','Первый кадр за планом','Длина в кадрах','Событие','Голос','Текст целой фразы','Действие','Камера','Материал','Исходник превиза','Дубль или фото','Файлы в порядке привязки'])
  for x in shots:csvout.writerow([x[k] for k in ['id','at','out','start','end','frames','title','role','cue','action','camera','kind','source','key']]+[', '.join(x['refs'])])
 print('Cut',len(shots),max(v['frames'] for v in shots),'takes',len(tasks),'reused',len(used),'sums',{k:sum(v['frames'] for v in shots if v['kind']==k) for k in ['new','photo','reuse']})
 return prompts
if __name__=='__main__':
 prompts=stage()
 if (w/'viewer.html').exists():
  html=read(w/'viewer.html').replace('__DATA__',json.dumps(dict(shots=shots,prompts=prompts),ensure_ascii=False).replace('</','<\\/'))
  (o/'REVIEW.html').write_text(html,encoding='utf-8')
