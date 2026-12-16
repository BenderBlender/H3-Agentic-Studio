from pathlib import Path
import json,base64
w=Path(__file__).resolve().parent
o=Path(r'V:\Tela_Output\FromTheDeep_Film_01')
dest=o/'Review'/'InProgress.html'
source=(o/'Review'/'Timing.html').read_text(encoding='utf8')
def replace(a,b):
    global source
    assert a in source,a
    source=source.replace(a,b)
replace('<title>Из глубины • Режиссёрский просмотр','<title>Из глубины • Монтажная')
replace('НОВЫЙ ЗВУК  /  02','МОНТАЖНАЯ  /  TELA')
replace('Раскадровка · речь 02 + PorchBlues','Проверка готовых шотов')
replace('</style>','''figure{position:relative}#motion{position:absolute;inset:0 0 auto 0;display:block;width:100%;aspect-ratio:16/9;object-fit:fill;visibility:hidden}#motion.show{visibility:visible}.thumb.complete b{background:#9beaaf;color:#103527}.thumb.complete.on b{background:#ffc55b}#label{font:600 13px "Segoe UI";padding:5px 8px;color:#ffe4ac;background:#183c41;border-radius:4px}#label.ok{background:#9beaaf;color:#103527}figcaption{font-size:12px}header nav{gap:5px}#refresh{font-size:12px}#details{font-size:13px}</style>''')
replace('<nav><button id="model">','<nav><button id="refresh">Обновить дубли</button><button id="model">')
replace('<img id="picture" alt="">','<img id="picture" alt=""><video id="motion" muted playsinline preload="auto"></video>')
replace('<button id="details">Промпт Tela и кадры дубля ↗</button>','<div class="row"><span id="label">Эскиз</span><button id="details">Промпт Tela ↗</button></div>')
replace('Генерация Tela здесь недоступна.','Зелёные номера — готовые дубли. Остальные планы показаны эскизами. Для проверки новых дублей нажмите «Обновить дубли». Звучит единая дорожка. Используйте файл в папке Review рядом с видео.')
replace("let idx=-1,lock=false,seen='',notes={};","""let idx=-1,lock=false,seen='',notes={};
const mv=$('motion'),ready=new Set(),available=new Map();
let at=-1;
function showState(){
 $('mode').textContent='Готово '+ready.size+' / 20  ·  единая фонограмма';
 $('label').textContent=ready.has(idx)?'Дубль Tela':'Эскиз';
 $('label').classList.toggle('ok',ready.has(idx));
}
function watch(){
 if(idx<0)return;
 const time=Math.max(0,a.currentTime-s[idx].start/24);
 if(at!==idx){
   at=idx;mv.pause();mv.classList.remove('show');
   if(ready.has(idx)){mv.src=available.get(idx);mv.load();mv.playbackRate=a.playbackRate}
   else{mv.removeAttribute('src');mv.load()}
   showState()
 }
 if(!ready.has(idx)||mv.readyState<1)return;
 if(Math.abs(mv.currentTime-time)>(a.paused?.015:.095)){mv.currentTime=Math.min(time,Math.max(0,mv.duration-.026))}
 if(a.paused){mv.pause()}else if(mv.paused&&!mv.ended){mv.play().catch(()=>{})}
}
mv.onloadeddata=()=>{if(ready.has(idx)){watch();mv.classList.add('show')}};
function probeAll(){
 s.forEach((q,i)=>{
  if(ready.has(i))return;
  const test=document.createElement('video');
  test.preload='metadata';test.muted=true;
  const url=q.id+'_sound.mp4';
  test.onloadedmetadata=()=>{if(test.duration>=q.seconds-.045){
   available.set(i,url);ready.add(i);menu[i].classList.add('complete');
   if(idx===i)at=-1;
   showState();watch()
  }test.onloadedmetadata=null;test.removeAttribute('src');test.load()};
  test.src=url;
 })
}
$('refresh').onclick=()=>{if(ready.size<20)probeAll();else location.reload()};
""")
replace('if($(\'sub\').checked)$(\'cc\')','watch();if($(\'sub\').checked)$(\'cc\')')
replace("a.playbackRate=Number(e.target.value);","mv.playbackRate=a.playbackRate=Number(e.target.value);")
replace('render();\n</script>',"render();probeAll();setInterval(()=>{if(!document.hidden&&ready.size<20)probeAll()},90000);\n</script>")
dest.write_text(source,encoding='utf8')
