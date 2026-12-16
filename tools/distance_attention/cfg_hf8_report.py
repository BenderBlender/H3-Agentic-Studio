"""Local review page for the complete night IC test, keeping the archive separate."""
from html import escape
import os
from pathlib import Path
import re
from cfg_hf8 import JOB,VIDEO,DRAFT,OLD,LOG,BUNDLE,read,RECIPE,digest
from face_review import call
from face_compare import DARK,label,stack

def rel(p):
    return os.path.relpath(p,JOB).replace("\\","/")

def sec(t):
    m,s=divmod(round(t),60)
    if m>=60:
        return f"{m//60} ч {m%60:02d} мин {s:02d} с"
    return f"{m} мин {s:02d} с"

def sheet(name,items,side=None):
    both=[DRAFT,VIDEO] if side else [OLD,DRAFT,VIDEO]
    titles=["Черновик   /   Turbo v4 + CFG","Новый финал   /   IC hf8"]
    if not side:titles.insert(0,"Архив 07   /   IC hf8")
    graph=[]
    args=["-y","-filter_complex_threads",2]
    for i,(source,title) in enumerate(zip(both,titles)):
        args+=["-threads",2,"-i",source]
        graph.append(f"[{i}:v]split={len(items)}"+"".join(f"[s{i}_{j}]" for j in range(len(items))))
        for j,mark in enumerate(items):
            if side:
                n,cx,cy,w=mark
                # One field of view with no learned enhancement.
                ratio=1 if source==DRAFT else 2
                x=max(0,min(1344-w,cx-w//2))//2*2
                y=max(0,min(576-w,cy-w//2))//2*2
                filt=f"crop={w*ratio}:{w*ratio}:{x*ratio}:{y*ratio},format=rgb24,scale={side}:{side}:flags=neighbor"
                width=height=side
                suffix=f"    /    {w*ratio} px"
            else:
                n=mark
                width,height=490,210
                filt=f"scale={width}:{height}:flags=lanczos"
                suffix=""
            assert 0<=n<240
            cap=f"{n/24:.2f} c".replace(".",",")+suffix
            graph.append(f"[s{i}_{j}]trim=start_frame={n}:end_frame={n+1},setpts=PTS-STARTPTS,{filt},setsar=1,"
                         f"pad={width+8}:{height+32}:4:28:color={DARK},"+label(cap,6,5,16,"0xB9CDDC")+f"[t{i}_{j}]")
        graph.append(stack([f"[t{i}_{j}]" for j in range(len(items))])+f",pad=iw:ih+40:0:40:color={DARK},"+
                     label(title,6,10,19,"0x71EACB" if source==VIDEO else "0xD4E3EF")+f"[r{i}]")
    graph.append(stack([f"[r{i}]" for i in range(len(both))],True)+"[out]")
    path=JOB/"scratch"/name
    call("ffmpeg",*args,"-filter_complex",";".join(graph),"-map","[out]","-an","-threads",3,"-frames:v",1,"-update",1,path)
    path.replace(JOB/name)
    print("Saved",name,flush=True)

def render():
    data=read(JOB/"checked.json")
    notes=read(JOB/"notes.json")
    assert data["original"]==digest(OLD)
    assert data["output"]["sha256"]==digest(VIDEO)
    assert data["draft"]["sha256"]==digest(DRAFT)
    targets=[(VIDEO,"Новый 2K"),(DRAFT,"Новый черновик"),(OLD,"Архив 07"),
             (JOB/"draft_final.mp4","Черновик и 2K"),(JOB/"old_new.mp4","Архив и новый 2K")]
    buttons="".join(f'<button data-file="{rel(p)}" aria-pressed="{str(i==0).lower()}">{title}</button>' for i,(p,title) in enumerate(targets))
    anchors=" · ".join(f'<a href="{rel(p)}">{title} ↗</a>' for p,title in targets)
    events="".join(f'<button data-frame="{n}">{escape(title)} · {n/24:.2f} с</button>'.replace(".",",") for n,title in notes["jumps"])
    wf=read(BUNDLE/"workflow.json")
    prompt=rel(BUNDLE/"inputs/prompt.txt")
    refined=rel(BUNDLE/"inputs/ic_prompt.txt")
    references=" · ".join(f'<a href="{rel(BUNDLE/"inputs"/item["file"])}">{idx+1:02d}</a>' for idx,item in enumerate(wf["references"]))
    base=Path(__file__).with_name("cfg_night.html").read_text(encoding="utf8")
    style=base.split("<style>")[1].split("</style>")[0]
    script=base.split("<script>")[1].split("</script>")[0]
    comments="".join(f"<li>{escape(p)}</li>" for p in notes["observations"])
    times=data["seconds_dit"]
    resources=""
    journals='<a href="workflow.log">Журнал первого запуска</a> · <a href="thermal.csv">Температура при первом запуске</a>'
    if data.get("resumed"):
        min_free=f'{data["min_free_mib"]/1024:.1f}'.replace(".",",")
        budget=escape(data["ic_memory_budget"]).replace("gb"," ГБ")
        resources=f"""<p>После перезагрузки второй проход запущен с уже сохранённого латента. Первая прерванная попытка IC и перерыв не входят в сумму. Бюджет видеопамяти для повторного IC составил {budget}, лимит времени вычислений — {data["ic_duty_ceiling"]}%. Минимум свободной видеопамяти по замерам — {min_free} ГиБ, максимальная температура GPU — {data["peak_temp_c"]} °C.</p>"""
        journals+='<br><a href="resume.log">Журнал второго прохода</a> · <a href="resume_thermal.csv">Температура и свободная видеопамять при IC</a>'
    page=f"""<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Tela · Ночная сцена 07 · IC hf8 и Dynamic CFG</title><style>{style}</style></head>
<body><main><header><div class="top">TELA &nbsp; / &nbsp; НОЧНАЯ СЦЕНА 07 &nbsp; / &nbsp; 21:9 &nbsp; / &nbsp; 10 СЕКУНД</div>
<h1>Ночной заезд с Dynamic CFG и IC hf8</h1>
<aside>{escape(notes["summary"])}</aside>
<p>Промт черновика, промт IC, порядок шести изображений и оба сида совпадают с архивным 07. Тогда использовался Turbo 8step 80%. Здесь выбран Turbo v4 100% с Distance Attention B и Dynamic CFG 01. Разницу между этими двумя версиями нельзя приписать только CFG.</p>
</header>
<nav id="picks">{buttons}</nav>
<video id="player" controls playsinline preload="metadata" src="{rel(VIDEO)}"></video>
<nav><button id="back">← Кадр</button><button id="forward">Кадр →</button><button id="slow">Замедлить до 0,5×</button>
<button id="big">Во весь экран</button><output id="counter">1 / 240</output></nav>
<nav id="events">{events}</nav>
<p>{anchors}</p>
<p class="muted">При переключении сохраняется время. Сравнения по вертикали уменьшены до ширины 1344 пикселя и используют звук нового прогона. Одиночные MP4 сохранены с исходными разрешением и звуком.</p>
<h2>Что видно в ролике</h2><ul>{comments}</ul>
<h2>Лицо до и после IC hf8</h2><p>Одна область кадра в двух разрешениях. Подписи показывают исходную ширину фрагмента. Приближение без фильтра резкости.</p>
<a href="faces.png"><img src="faces.png" alt="София до и после второго прохода"></a>
<h2>Сравнение по времени</h2>
<a href="timeline.png"><img src="timeline.png" alt="Архив, черновик, результат IC hf8" loading="lazy"></a>
<h2>Проверенные настройки</h2>
<div class="scroll"><table class="times"><thead><tr><th>Этап</th><th>Разрешение</th><th>Сид</th><th>Шаги</th><th>Диффузия</th></tr></thead>
<tbody><tr><th>Turbo v4 · 100%</th><td>1344 × 576</td><td>{wf["draft_seed"]}</td><td>6 + 1</td><td>{sec(times[0])}</td></tr>
<tr><th>IC hf8 · Ref2VA</th><td>2688 × 1152</td><td>{wf["refine_seed"]}</td><td>8</td><td>{sec(times[1])}</td></tr></tbody></table></div>
<p>С учётом загрузки моделей, экспорта и пауз на черновик ушло {sec(data["draft_seconds"])}, на IC hf8 — {sec(data["refine_seconds"])}. Итого за оба завершённых этапа — {sec(data["seconds_wall"])}. У обоих файлов 240 кадров и 24 кадра/с. Проверены все кадры и совпадение звуковой дорожки.</p>
{resources}
<p>В черновике включены Sigma Refiner, Spark и Distance Attention на шагах 1 и 2. Фактический CFG по шагам — {" → ".join(f"{float(x[2]):.5f}".replace(".",",") for x in data["cfg"])}.</p>
<p>IC hf8 получил новый латент, визуальный контекст черновика, шесть исходных изображений и отдельный текст. Во втором проходе CFG равен 1, начальная сигма равна 1. Три перекрывающихся временных окна, без пространственного разбиения и без дополнительной маски Distance Attention.</p>
<details><summary>Промты, материалы и журнал</summary>
<p><a href="{prompt}">Промт черновика</a> · <a href="{refined}">Промт IC</a></p>
<p>Референсы &nbsp; {references}</p><p><a href="{rel(BUNDLE/"workflow.json")}">Параметры</a> · <a href="checked.json">Результат проверки</a><br>{journals}</p></details>
<footer><a href="../Dynamic_CFG_Night_Off/REPORT.html">Отдельный тест с шестью дублями и сравнением Distance Attention</a></footer>
<script>{script}</script></main></body></html>"""
    links=set(re.findall(r'(?:href|src|data-file)="([^"]+)"',page))
    for link in links:
        p=(JOB/link).resolve()
        assert p.is_file() and p.stat().st_size and JOB.parent in p.parents,link
    tmp=JOB/"scratch/report.html"
    tmp.write_text(page,encoding="utf8")
    tmp.replace(JOB/"REPORT.html")
    print(len(links),"links checked")

if __name__=="__main__":
    import sys
    if "stills" in sys.argv[1:]:
        marks=read(JOB/"marks.json")
        sheet("faces.png",marks["faces"],444)
        sheet("timeline.png",marks["timeline"])
    else:
        render()
