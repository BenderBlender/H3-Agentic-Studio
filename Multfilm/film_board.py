from pathlib import Path
import base64, json, subprocess as sp, re
w=Path(__file__).resolve().parent
o=Path(r'V:\Tela_Output\FromTheDeep_Film_01')
c=Path(r'V:\Tela_Cache\FromTheDeep_Film_01')
old=Path(r'V:\Tela_Cache\FromTheDeep_Previs_01')
plan=json.loads((o/'timing.json').read_text(encoding='utf8'))
def data(p,m='image/jpeg'):
    return 'data:'+m+';base64,'+base64.b64encode(p.read_bytes()).decode()
def t(s):
    h,m,v=s.replace(',','.').split(':')
    return int(m)*60+float(v)
timing=(o/'Sound'/'FromTheDeep.srt').read_text(encoding='utf8').strip().split('\n\n')
cues=[]
for block in timing:
    _,a,b=block.splitlines()
    x,y=a.split(' --> ')
    cues.append(dict(start=t(x),end=t(y),text=b))
ui=dict(shots=[dict(**s,img=data(old/(s['id']+'.jpg'))) for s in plan['shots']],boots=data(old/'boots.jpg'),dock=data(old/'dock.jpg'),model=data(old/'Godzilla.jpg'),picks=[l.split('|') for l in (w/'choices.txt').read_text(encoding='utf8').splitlines()],cues=cues,decision='Восемь этапов и отдельная проверка финала. Сценарный отбор исходной версии. Реплики и музыкальные акценты перенесены на новый хронометраж.',rubric='Синхрон 30%, юмор 25%, визуальная рифма 20%, точность 15%, естественность 10%.',master='Версия звука 02. Новая речь без растяжения, PorchBlues смонтирован вокруг диалога. Текст и компоновка сохранены. Для генерации используются новые длительности и промпты из карточек S01–S20. Исходный мастер-промпт доступен отдельно в Multfilm.')
page=(w/'viewer.html').read_text(encoding='utf8')
for a,b in [('ПРЕВИЗ  /  01','НОВЫЙ ЗВУК  /  02'),('Статичные позы · оригинальный звук','Раскадровка · речь 02 + PorchBlues'),('78.8035625','69.3537083333'),('01:18.804','01:09.354'),('t<19.8','t<16.458333'),('t<25.36','t<21.625'),('deep_previs_01','deep_film_02'),('Мастер-промпт','О версии'),('Режиссёрский мастер-промпт','Монтаж звука'),('использовать исходную запись','использовать новый микс'),('___SOUND___',data(o/'Sound/Mix.mp3','audio/mpeg')),('___DATA___',json.dumps(ui,ensure_ascii=False).replace('</','<\\/'))]:
    assert a in page
    page=page.replace(a,b)
(o/'Review'/'Timing.html').write_text(page,encoding='utf8')
ns=list(map(int,(c/'segments.txt').read_text().split()))
assert len(ns)==22 and sum(ns)==1665
lines=['ffconcat version 1.0']
for i,n in enumerate(ns,1):
    f=(old/f'screen{i}.png').as_posix()
    lines.extend([f"file '{f}'",'option framerate 24',f'duration {n/24:.9f}'])
lines.extend([f"file '{f}'",'option framerate 24'])
(c/'updated.ffconcat').write_text('\n'.join(lines)+'\n',encoding='ascii')
sp.run([w.parent/'bin/ffmpeg.exe','-v','error','-y','-f','concat','-safe','0','-i',c/'updated.ffconcat','-i',o/'Sound/Mix.wav','-i',o/'Sound/FromTheDeep.srt','-map','0:v','-map','1:a','-map','2:s','-vf','fps=24,format=yuv420p','-frames:v','1665','-c:v','libx264','-preset','veryfast','-crf','14','-threads','5','-c:a','aac','-b:a','256k','-c:s','mov_text','-metadata:s:s:0','language=rus','-disposition:s:0','0','-movflags','+faststart',o/'Review'/'Timing.mp4'],check=True)
