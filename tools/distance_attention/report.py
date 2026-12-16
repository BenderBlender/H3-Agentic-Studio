"""Rebuild the local report from verified runs. No network, no video processing."""
from pathlib import Path
from html import escape
import json
import re
import csv
import subprocess
from compare import CASES, JOB, video, load, sha, SOURCE, verify, faces, call

ORDER=[0,1,2,6,3,4,5]
NAMES=["Контроль · полный кадр без Spark","README · 15 / 2","⚠ Локальный вариант · 1 / 3",
       "Spark · ограничение на шагах 1–2","IC hf8 · контроль","IC hf8 · ограничение на шагах 1–2",
       "Spark · контроль"]
STYLES="""
:root{color-scheme:dark;--bg:#0c1319;--ink:#edf4f6;--muted:#abbec9;--blue:#9de6da;--edge:#2d414d;--card:#131f28;--amber:#ffcb8b}
*{box-sizing:border-box}
body{font:17px/1.57 'Segoe UI',system-ui,sans-serif;margin:0;background:var(--bg);color:var(--ink)}
main{max-width:1160px;padding:0 4vw 60px;margin:auto}
nav{display:flex;gap:20px;align-items:center;flex-wrap:wrap;margin:24px 0 32px;font-size:.92em}
nav span{margin-right:auto}h1,h2,h3{font-weight:650;line-height:1.13;letter-spacing:-.025em}
h1{font-size:clamp(30px,4.3vw,54px);margin:10px 0 18px;max-width:950px}h2{font-size:clamp(23px,3vw,34px);margin:8px 0 16px}
h3{font-size:20px;margin:20px 0 10px}p{max-width:920px;margin:11px 0}
a{color:var(--blue);text-decoration-color:#518e8b;text-underline-offset:4px}a:hover{color:white}
section{border-top:1px solid var(--edge);margin-top:34px;padding-top:30px}
small,figcaption,.note,td:nth-child(n+2){color:var(--muted);font-size:.9em}
.eyebrow{letter-spacing:.12em;color:var(--blue);font-weight:650;text-transform:uppercase;font-size:13px}
.lead{font-size:1.17em}.chip,button{display:inline-block;margin:4px 3px 4px 0;padding:8px 13px;background:#1b333b;border:1px solid #36515a;color:var(--blue);border-radius:7px;font:inherit;font-size:.93em;text-decoration:none;cursor:pointer}
button:hover,.chip:hover{background:#25434c;color:white}figure{margin:22px 0 12px}img{width:100%;height:auto;display:block;border-radius:10px}figcaption{margin:8px 0}
summary{cursor:pointer;font-weight:600;color:var(--blue)}details{margin:17px 0;padding:12px 16px;background:var(--card);border:1px solid var(--edge);border-radius:10px}
video{margin:14px auto 8px;display:block;max-height:75vh;width:100%;background:#000}
.warning{color:var(--amber);border-left:3px solid #c98c57;padding:6px 14px}
.grid{display:grid;grid-template-columns:128px 1fr;gap:24px;align-items:center;margin:18px 0}
.grid img{max-height:184px;object-fit:cover;object-position:50% 12%}
table{width:100%;border-collapse:collapse;white-space:nowrap;font-size:16px;font-variant-numeric:tabular-nums}
td,th{padding:12px 9px;border-bottom:1px solid var(--edge);text-align:right}td:first-child,th:first-child{text-align:left}
th{font-size:14px;color:var(--blue);font-weight:550}.scroller{overflow:auto}
code{overflow-wrap:anywhere;color:#d4e2ec;font-size:.88em}
@media(max-width:640px){body{font-size:16px}nav{gap:12px;margin-bottom:18px}nav span{width:100%}.grid{grid-template-columns:86px auto;gap:14px}.lead{font-size:1.06em}details{padding:10px}}
"""
JS="""
for(const area of document.querySelectorAll('.play')){
 const player=area.querySelector('video');
 for(const button of area.querySelectorAll('button')){
   button.onclick=()=>{
     if(button.dataset.rate){player.playbackRate=Number(button.dataset.rate);player.play();return;}
     player.pause();
     const seek=()=>{player.currentTime=(Number(button.dataset.frame)+0.15)/24};
     if(player.readyState>0)seek();
     else{player.addEventListener('loadedmetadata',seek,{once:true});player.load()}
   }
 }
}
"""
def duration(x):
    m,s=divmod(round(x),60)
    return f"{m} мин {s:02d} с"


def link(href,text,chip=False):
    extra=' class="chip"' if chip else ""
    return f'<a href="{escape(href)}"{extra}>{escape(text)}</a>'


def original(i,label):
    return link('videos/'+video(i).name,label,True)


def player(tag):
    url="compare_"+tag+".mp4"
    frames=[(18,"0,75 с"),(134,"5,58 с"),(192,"8 с"),(216,"9 с"),(232,"9,67 с"),(239,"Последний кадр")]
    buttons=" ".join(f'<button data-frame="{f}">{t}</button>' for f,t in frames)
    return f"""<details class="play"><summary>Смотреть синхронно и перейти к нужному кадру</summary>
    <video controls playsinline preload="none" src="{url}"></video>
    {buttons} <button data-rate=".25">▶ ¼×</button> <button data-rate="1">▶ 1×</button></details>"""


def sheet(tag):
    p="compare_"+tag+"_faces.jpg"
    return f"""<figure><a href="{p}"><img src="{p}" alt="Одинаковые моменты в сравниваемых роликах"></a>
    <figcaption>Центр кадра в 0,75 · 9,00 · 9,33 · 9,67 · 9,96 с. Нажмите, чтобы открыть крупнее.</figcaption></figure>"""


def ic_review(a,b):
    def step_timing(record):
        log=(JOB/(record["case"]+".log")).read_text(encoding="utf-8",errors="replace")
        matches=re.findall(r"window_step phase=joint step=(\d+)/8 windows=3 ms=([\d.]+)",log)
        assert [int(k) for k,_ in matches]==list(range(1,9))
        return [float(ms)/1000 for _,ms in matches]
    ta,tb=map(step_timing,[a,b])
    verdict="На этой сцене явного выигрыша для лица нет. Я оставила патч отдельной экспериментальной опцией. В черновике он меняет монтаж и может дублировать персонажей, а в IC hf8 результат почти совпадает с контролем."
    visual="На 9–10-й секунде у Софии в обеих версиях совпадают направление взгляда, форма улыбки, положение бровей и косынки. На стоп-кадре слегка различаются фактура кожи и мелкие блики. Уже в исходнике видна в основном часть косынки за головой. Патч этого не исправил. Исходное сходство в данном контроле достаточно хорошее, поэтому вывод относится к этому ролику и сиду."
    crop="trim=start_frame=216:end_frame=240,crop=768:768:(iw-768)/2:0"
    cmd=[str(JOB.parents[1]/"bin/ffmpeg.exe"),"-hide_banner","-nostats","-filter_complex_threads","2",
         "-threads","2","-i",str(video(4)),"-threads","2","-i",str(video(5)),
         "-filter_complex",f"[0:v]{crop}[a];[1:v]{crop}[b];[a][b]ssim","-an","-f","null","-"]
    raw=subprocess.run(cmd,check=True,capture_output=True).stderr.decode("utf8",errors="replace")
    assert re.search(r"frame=\s*24\s+",raw)
    score=float(re.search(r"SSIM Y:.*All:([\d.]+)",raw)[1])
    (JOB/"ic_face_ssim.log").write_text(raw,encoding="utf8")
    score_text=("%.3f" % score).replace(".",",")
    call("ffmpeg","-threads",2,"-i",JOB/"compare_ic_detail.mp4","-vf",
         "select='eq(n,120)',crop=1536:824:768:0","-frames:v",1,"-q:v",1,"-y",JOB/"ic_last_pair.jpg")
    delta=b["seconds"]-a["seconds"]
    change=sum(tb)-sum(ta)
    percent=("%.1f" % (change/sum(ta)*100)).replace(".",",")
    body=f"""<p>{visual}</p>
    {link("compare_ic_detail.mp4","Лицо в финале · ¼×",True)}{link("compare_ic.mp4","Смотреть весь ролик",True)}{original(4,"Контроль · 2K")}{original(5,"С патчем · 2K")}
    {player("ic")}{sheet("ic")}
    <p>{link("ic_last_pair.jpg","Последний кадр крупно")} · Контроль слева, патч справа. Индекс сходства SSIM двух фрагментов с лицом за последнюю секунду равен {link("ic_face_ssim.log",score_text)}. Сравнивались одинаковые области 768 × 768 в 24 кадрах. Метрика оценивает сходство изображения и не измеряет сходство с референсом Софии.</p>
    <p><b>Затраты времени.</b> Расчёт восьми шагов занял дополнительно {duration(change)} (+{percent}%). Вместе с подготовкой и экспортом разница составила {duration(delta)}. В первом запуске кодирование заняло 167 с, во втором с готовым кэшем около 2,5 с. Поэтому общий разрыв меньше.</p>
    <p>Первые два шага в контроле заняли {duration(sum(ta[:2]))}, с патчем — {duration(sum(tb[:2]))}.
    Остальные шесть заняли {duration(sum(ta[2:]))} и {duration(sum(tb[2:]))} соответственно. Время подготовки и экспорта здесь исключено.</p>
    <p class="note">Оба оригинала 2688 × 1152, звуковая дорожка совпадает с исходной. В общем сравнении кадры уменьшены. В замедленном фрагменте слева черновик, в центре контроль, справа патч. Оба фрагмента 2K показаны в масштабе 1:1, черновик увеличен вдвое. Последний кадр задержан на 1,5 с.</p>"""
    return verdict,body


def build():
    complete=(JOB/"compare_ic.json").is_file()
    data={}
    for name in ["dense","spark"]+(["ic"] if complete else []):
        for item in load(JOB/f"compare_{name}.json"):
            p=(JOB if item["file"].startswith("compare_") else JOB/"videos")/item["file"]
            assert sha(p)==item["sha256"]
            data[p.name]=item
    has_control=not complete and (JOB/"04_ic_control.json").exists() and load(JOB/"04_ic_control.json")["status"]=="done"
    if has_control:
        data[video(4).name]=verify(4)
        faces([7,4],"ic_control")
    ids=[i for i in ORDER if video(i).name in data]
    rows=[]
    temp=list(csv.reader((JOB/"temperature.csv").read_text().splitlines()))
    for i in ids:
        case=CASES[i]
        run=load(JOB/(case+".json"))
        assert run["status"]=="done" and run["thermal"]
        diag=" ".join(run["perf"])
        timing=re.search(r"\bdit=([\d.]+)s",diag)
        dit=duration(float(timing[1])) if timing else "—"
        samples=[int(x[2]) for x in temp if len(x)==4 and x[1]==case and x[2].isdigit()]
        name=link("videos/"+video(i).name,NAMES[i])
        rows.append(f'<tr><td>{name}</td><td>{len(run["events"])}</td><td>{duration(run["seconds"])}</td><td>{dit}</td>'
                    f'<td>{max(samples)} °C</td><td>{link(case+".jpg","Кадры")} · {link(case+".log","Лог")}</td></tr>')
    if complete:
        assert len(ids)==7
        a,b=(load(JOB/(CASES[i]+".json")) for i in [4,5])
        assert a["source_latent"]==b["source_latent"]==sha(SOURCE/"draft.safetensors")
        assert data[video(4).name]["audio"]==data[video(5).name]["audio"]
    title="Помогает ли Distance Attention сохранить лицо Софии?"
    verdict="Первые пять тестов не показали устойчивого улучшения. В работе две проверки IC hf8 на одном и том же черновике."
    ic='<p>Готовим два прогона в 2688 × 1152. Ход расчёта виден на странице очереди.</p>'
    if complete:
        verdict,ic=ic_review(a,b)
    elif has_control:
        verdict="Контрольный проход IC hf8 готов. Идёт проверка с патчем на первых двух шагах IC. В черновиках улучшение сходства пока не подтверждено."
        ic=original(4,"Контроль IC hf8 · 2K")+'<figure><a href="ic_control_faces.jpg"><img src="ic_control_faces.jpg" alt="Исходник и контроль IC"></a><figcaption>Сверху исходник из Studio, снизу контроль IC hf8. Время в секундах — 0,75 · 9,00 · 9,33 · 9,67 · 9,96.</figcaption></figure>'
    links=' '.join(link(s+'.log',t,True) for s,t in [('probe','Проверка формулы'),('wiring','Передача параметров'),('memcheck','Память'),('synccheck','Синхронизация'),('racecheck','Гонки данных')])
    status="Итог" if complete else "Предварительные результаты"
    html=f"""<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Tela · H3 Distance Attention</title><style>{STYLES}</style></head><body><main>
<nav><span class="eyebrow">TELA &nbsp; / &nbsp; MiniMax H3</span><a href="#ic">IC hf8</a><a href="#spark">Spark</a><a href="#dense">Без Spark</a><a href="#time">Замеры</a><a href="STATUS.html">Очередь</a></nav>
<div class="eyebrow">{status} · 12 декабря 2026 · {len(ids)} из 7</div><h1>{title}</h1>
<p class="lead">{verdict}</p><p class="note">Одна сцена, 10 секунд, 240 кадров, 24 кадра/с. Сравнения синхронизированы по времени и идут без звука. В отдельных MP4 звук сохранён.</p>
<section id="ic"><div class="eyebrow">01 &nbsp; / &nbsp; Второй проход · 2K</div><h2>Один черновик на оба варианта IC hf8</h2>
{ic}
<div class="grid"><a href="../Studio_HF8_AB/videos/01_turbo_v4_hf8.regenerate/inputs/reference_03.png"><img alt="Референс Софии крупно" src="../Studio_HF8_AB/videos/01_turbo_v4_hf8.regenerate/inputs/reference_03.png"></a>
<div><b>Референс Софии № 3</b><p>Сверяйте форму бровей, глаза, линию подбородка и красную косынку в горох. Изменение мимики и света само по себе не доказывает смену лица.</p></div></div>
<p>Для этого сравнения взят сохранённый в Studio черновик Turbo v4. Оба запуска получают его нативный латент, видеоконтекст, исходный промт в формате IC и все шесть изображений в одном порядке. IC hf8 начинает с шума, а латент задаёт видеореференс. Сид 1766580932, 8 шагов, 3 перекрывающихся окна по времени, без пространственного тайлинга.</p>
{original(7,"Исходный черновик Studio")}{link("../Studio_HF8_AB/videos/01_turbo_v4_hf8.regenerate/workflow.json","Манифест исходника",True)}</section>
<section id="spark"><div class="eyebrow">02 &nbsp; / &nbsp; Первый проход · 1344 × 576</div>
<h2>Ограничение только на первых двух шагах</h2>
<p>Вверху контроль. Внизу масштаб 15 и вес времени 2. В начале нижнего ролика пропадает общий план дороги. На 5–6-й секунде видны сразу два похожих жёлтых кабриолета с роботами. Крупный план в конце начинается позднее, на последнем кадре глаза закрыты. Часть косынки видна за головой в обоих роликах.</p>
{link("compare_spark.mp4","Смотреть сравнение",True)}{original(6,"Контроль Spark")}{original(3,"Spark с патчем")}{player("spark")}{sheet("spark")}
<p>Новый контрольный черновик и предыдущий из Studio получили одинаковые настройки, но их латенты по SHA-256 различаются. Поэтому выводы о первом проходе ограничены этой парой. Для 2K взят единый файл из Studio.</p></section>
<section id="dense"><div class="eyebrow">03 &nbsp; / &nbsp; Первый проход · все 7 шагов</div><h2>Что даёт полное ограничение внимания</h2>
<p>У всех трёх вариантов Spark отключён. Умеренный штраф по README заметно меняет монтаж. На 5–6-й секунде снова дублируются кабриолеты. Косынка видна на макушке примерно в 9,67 с, но к финалу виден в основном её хвост. Вариант с минимальным масштабом 1 теряет связность сцены уже в начале.</p>
<p class="warning"><b>Внимание, сильное мерцание.</b> Вариант C и тройное видео содержат резкие яркие вспышки. Без движения можно посмотреть стоп-кадры.</p>
{link("02_dense_local.jpg","Стоп-кадры варианта C",True)}{original(0,"A · контроль")}{original(1,"B · README")}{original(2,"⚠ C · локальный")}{link("compare_dense.mp4","⚠ Три ролика вместе",True)}{sheet("dense")}</section>
<section id="time"><div class="eyebrow">04 &nbsp; / &nbsp; RTX 4090</div><h2>Время каждого прогона</h2>
<div class="scroller"><table><thead><tr><th>Ролик</th><th>Вызовы с патчем</th><th>Весь запуск</th><th>Расчёт DiT</th><th>Макс. GPU</th><th>Проверить</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
<p class="note">Время округлено до секунды. Каждый вызов с патчем охватывает 50 блоков. У IC два шага по три окна дают шесть вызовов. Температура записана с интервалом около 5 с.</p>
<p>Сравнивайте строки внутри одной группы. Общее время включает загрузку и сохранение. В первом контроле кодирование заняло 284 с, а у следующих черновиков с кэшем около 1 с. Ограничитель менял паузы по температуре, план размещения в памяти тоже мог меняться. По одному замеру нельзя предсказать постоянную надбавку ко времени.</p>
<details><summary>Настройки, границы проверки и журналы</summary>
<p>Нативный эксперимент Tela для sm_89, без запуска ComfyUI. Рабочие пресеты Studio и штатные библиотеки сохранены. Турбо v4 на 100%, Sigma Refiner на последнем интервале (6 + 1), сид 24107. Ручной потолок 75% с автоматическим снижением по температуре.</p>
<p>Чем меньше масштаб, тем слабее влияние удалённых участков и других моментов видео. Патч уменьшает оценки внимания перед softmax для пар токенов генерируемого видео. Для текста, аудио и исходных референсов прямого штрафа нет. Нормировка и последующие слои могут менять их вклад. Это не блокировка лица.</p>
<p><code>−√(Δx² + Δy² + (вес времени × Δt)²) / масштаб</code></p>
<p>В README указаны 15 / 2 и интервал σ от 4,5 до 0. В локальной версии кода значения другие, 1 / 3 при σ от 2,5 до 0. В Tela оба интервала покрывают все шаги черновика. В штатном режиме Spark патч работает только на двух начальных шагах с полным вниманием, до σ 0,98 в черновике и до 0,99 в IC. Разреженные шаги не затрагиваются.</p>
<p>Тесты CUDA проверили вычисления на пяти наборах, включая обе рабочие сетки. В отдельной проверке передачи параметров для 10 сочетаний рендер был заменён тестовой функцией. Все ролики в таблице получены реальной генерацией и полностью декодированы при проверке.</p>
{links}
<p>{link("temperature.csv","Температура и лимит")} · {link("../../tools/distance_attention/README.md","Сборка и запуск")} · {link("https://github.com/yichengup/ComfyUI-YCNodes-MiniMax-H3","YCNodes на GitHub")}</p></details></section>
</main><script>{JS}</script></body></html>"""
    page=JOB/"REPORT.html"
    page.write_text(html,encoding="utf8")
    for href in re.findall(r'(?:href|src)="([^"]+)"',html):
        if not href.startswith(("#","https://")):
            assert (JOB/href).is_file(),href
    print(f"PASS: {len(ids)} verified videos and local report links")


if __name__=="__main__":
    build()
