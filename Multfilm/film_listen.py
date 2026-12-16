"""Make a local shot review with three synchronized music levels. Use 'test' for the timing proxy."""
from film_review import *
import base64,re
proxy='test' in sys.argv
base=folder/'Timing.mp4' if proxy else o/'FromTheDeep_v02.mp4'
dest=c/'listen_test' if proxy else folder
dest.mkdir(exist_ok=True)
master='Timing.mp4' if proxy else '../FromTheDeep_v02.mp4'
if proxy:
    import shutil
    shutil.copyfile(base,dest/'Timing.mp4')
src=(folder/'Timing.html').read_text(encoding='utf8')
src=re.sub(r'<audio .*?</audio>','',src)
l=src.index('const d=')+len('const d=')
r=src.index(';\nconst $=',l)
d=json.loads(src[l:r])
edl={} if proxy else read(folder/'FromTheDeep_v02_edl.json')
edit=read(w/'edit.json')
for q in d['shots']:
    name=edit.get(q['id'],{}).get('name',q['id'])
    x=edl.get(name+'_draft.mp4',list(range(q['frames'])))
    q['path']=name
    q['srcinfo']=f"В монтаж вошло {q['frames']} к. из дубля на {q['render_frames']} к. Диапазон исходных поз {min(x)}–{max(x)} включительно. Начало нумерации с нуля."
    if not proxy:
        mid=q['start']+int(q['frames']*.67)
        thumb=sp.check_output([str(ff),'-v','error','-ss',str(mid/24),'-i',str(base),'-frames:v','1','-vf','scale=288:162','-q:v','3','-f','image2pipe','-c:v','mjpeg','-'])
        q['img']='data:image/jpeg;base64,'+base64.b64encode(thumb).decode('ascii')
d['master']='Речь из Sound_New звучит в исходном темпе, с нулевым сдвигом. У всех трёх вариантов одинаковый уровень речи и одинаковое изображение.\n\n1   Блюз. Гитара и бас PorchBlues входят на первом кадре. В 00:43,22 музыка уступает место спору на крыльце и возвращается в 00:58,39. Бас ставит точку на 01:05,96.\n\n2   Тише. Тот же монтаж, музыка на 5 дБ тише на всей длине фильма.\n\n3   Голос. Можно проверить дикцию и паузы без музыкальной подложки.\n\nВыберите шот, нажмите «Повтор шота» и переключайте фонограммы во время просмотра. Клавиши 1, 2 и 3 работают и при просмотре на весь экран. На полной паузе клавиши «,» и «.» двигают курсор по кадрам. Для точной оценки используйте скорость 1×.'
src=src[:l]+json.dumps(d,ensure_ascii=False).replace('</','<\\/')+src[r:]
def rep(a,b):
    global src
    assert a in src,a
    src=src.replace(a,b)
rep('НОВЫЙ ЗВУК  /  02','МОНТАЖ   /   02')
rep('Раскадровка · речь 02 + PorchBlues','Три варианта звука · единый монтаж')
rep('О версии','О звуке')
rep('Замечания к раскадровке','Замечания к монтажу')
rep('deep_film_02','film_review_notes_v02')
rep('69.3537083333','69.375')
rep('01:09.354','01:09.375')
rep('<img id="picture" alt="">',f'<video id="sound" preload="auto" playsinline src="{master}"></video>')
rep('#picture','#sound')
rep('<div class="stage">','''<div class="variants"><div class="takes"><b>Фонограмма</b><button data-mix="0" aria-pressed="true">1　Блюз</button><button data-mix="1" aria-pressed="false">2　Музыка −5 дБ</button><button data-mix="2" aria-pressed="false">3　Только речь</button></div><span id="status" role="status">Голос во всех версиях одинаковый</span></div><div class="stage">''')
rep('<button id="repeat">','<button id="full" title="На весь экран">⛶</button><button id="repeat">')
rep('</style>','''#sound{cursor:pointer;background:#071618;object-fit:contain}.variants,.takes{display:flex;align-items:center;gap:8px;flex-wrap:wrap}.variants{margin:1px 0 14px;justify-content:space-between}.variants b{margin-right:7px;color:var(--paper);font-weight:600;font-size:14px}.takes button{padding:7px 13px}.takes button[aria-pressed=true]{background:#b3e2cb;color:#0b3329;border-color:#b3e2cb}.variants span{font-size:13px;color:var(--mut)}#full{font:21px/19px Arial}#info{line-height:1.6}#body a{display:inline-block;padding:10px;color:#1a4d4a}#sound:fullscreen{background:black}#sound::cue{font-size:1em}#cc{height:auto;min-height:50px}@media(max-width:690px){.takes b,.variants span{display:none}.takes button{padding:7px 6px;font-size:12px}.takes{gap:4px}.transport{position:static}}
</style>''')
rep('Генерация Tela здесь недоступна.','Клавиши 1, 2, 3 меняют звук. Запятая и точка перемещают на один кадр. Карточка справа показывает замысел и критерий проверки. Дубли могут отличаться от описания.')
src=src[:src.index(' const key=(i===3')] + src[src.index(" $('time').textContent=time(t)"):]
rep("info:q.in_time+' — '+q.out_time", "info:q.in_time+' — '+(i===19?'01:09.375':q.out_time)")
rep("$('time').textContent=time(t)", "$('time').textContent=time(t)")
rep("let t=a.currentTime;","let t=pend?.t??a.currentTime;")
rep("t>=s[idx].end/24-.003 && !a.paused","t>=s[idx].end/24-.003 && !a.paused && !pend")
rep('function loop(){render();if(!a.paused)requestAnimationFrame(loop)}',"let raf;function loop(){cancelAnimationFrame(raf);render();if(!a.paused)raf=requestAnimationFrame(loop)}")
rep("function seek(i){reset();a.currentTime=s[Math.min(19,Math.max(0,i))].start/24;render()}","function seek(i){reset();a.currentTime=(s[Math.min(19,Math.max(0,i))].start+.001)/24;render()}")
rep('let idx=-1',"""const variants=['"""+master+"""','Lower.mp4','Voice.mp4'], toggles=[...document.querySelectorAll('[data-mix]')];
let pend=null,activeMix=0;
function mix(n){
 if(n===activeMix)return;
 const t=pend?.t??a.currentTime,run=pend?.run??!a.paused;
 pend={t,run};activeMix=n;a.pause();
 toggles.forEach((e,i)=>e.setAttribute('aria-pressed',i===n?'true':'false'));
 a.src=variants[n];a.load()
}
a.onloadedmetadata=()=>{
 if(pend){
  const {t,run}=pend;pend=null;
  a.currentTime=Math.min(t,a.duration);a.playbackRate=Number($('speed').value);render();
  if(run)a.play().catch(()=>{})
 }
};
a.onerror=()=>{$('status').textContent='Не найден видеофайл. Откройте просмотр из папки Review рядом с фильмом.'};
a.onclick=()=>play();a.onseeked=()=>render();
$('full').onclick=()=>a.requestFullscreen().catch(()=>{});
toggles.forEach((b,i)=>b.onclick=()=>mix(i));
let idx=-1""")
rep("if(e.code==='Space')","""if(/^[123]$/.test(e.key))mix(+e.key-1);
 if(e.code==='Period'||e.code==='Comma'){
  reset();a.pause();a.currentTime=(Math.min(1664,Math.max(0,Math.floor(a.currentTime*24+.0001)+(e.code==='Period'?1:-1)))+.001)/24;render()
 }
 if(e.code==='Space')""")
src=src[:src.index("add('p','Дубль '+q.render_frames")]+"""add('p',q.srcinfo+' Монтажные кадры ['+q.start+', '+q.end+').');add('p','Шот '+q.path+' · 24 кадра/с. Звук из Sound_New. Временная озвучка Tela выключена.');const link=add('a','Открыть исходный рисунок');link.href='../'+q.refs[0];link.target='_blank';"""+src[src.index("copy(q.prompt);"):]
(dest/'Watch.html').write_text(src,encoding='utf8')
bed,sr=sf.read(o/'Sound'/'Music_edit.wav')
v,sr2=sf.read(o/'Sound'/'Voice_level.wav')
assert sr==sr2==48000
low=v+bed*10**(-5/20)
assert abs(low).max()<.99
sf.write(c/'Low.wav',low,sr,subtype='PCM_24')
sig=lambda p: sp.check_output([str(ff),'-v','error','-i',str(p),'-map','0:v','-c:v','copy','-f','hash','-'])
identity=sig(base)
for name,track,audio in [('Voice',o/'Sound'/'Voice_level.wav',v),('Lower',c/'Low.wav',low)]:
    p=dest/(name+'.mp4')
    call('-i',base,'-i',track,'-map','0:v','-map','1:a','-map','0:s?','-c:v','copy','-c:a','aac','-b:a','320k','-c:s','copy','-disposition:s:0','0','-movflags','+faststart',p)
    assert sig(p)==identity
    info=probe_file(p)
    assert int(info[0]['nb_frames'])==1665 and abs(float(info[1]['duration'])-len(v)/sr)<.000005
    out=np.frombuffer(sp.check_output([str(ff),'-v','error','-i',str(p),'-map','0:a','-ac','1','-ar','48000','-f','f32le','-']),dtype='float32')
    corr=float(np.corrcoef(out[:len(v)],audio.mean(axis=1))[0,1])
    assert corr>.99
    print(name,identity.decode().strip(),round(corr,7))
print(dest/'Watch.html')