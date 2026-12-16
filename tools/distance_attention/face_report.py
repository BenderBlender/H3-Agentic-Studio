"""Local, offline report for the Sofia distance study. Rebuild from checked originals and FFmpeg crops."""
from html import escape
import json
from pathlib import Path
import re
from face_review import NAMES, JOB, digest, path, read, status, ORDER, LABELS
from face_compare import TITLES, SETS

def duration(t):
    t=round(t)
    return f"{t//60} мин {t%60:02d} с"

def inspect(i):
    stem=NAMES[i]
    m=read(JOB/(stem+".json"))
    checked=read(JOB/(stem+".checked.json"))
    assert m["status"]=="done" and m["rc"]==0 and digest(path(i))==checked["sha256"]
    perf=re.search(r"\bdit=(\d+\.?\d*)s"," ".join(m["perf"]))
    timing=duration(float(perf[1])) if perf else "—"
    href=f'videos/{path(i).name}'
    proof=""
    if m["stage"]=="ic":
        evidence=read(JOB/(stem+".proof.json"))
        assert evidence["source_video"]==evidence["ic_draft"]
        assert evidence["parent"]==checked["parent"] and checked["ic_prompt"]==evidence["prompt"]
        assert checked["latent"]==m["source_latent"] and evidence["reference"]==m["refs"][0]["sha256"]
        assert evidence["seed"]==m["seed"] and evidence["mask"]==(" ".join(map(str,m["mask"])) if m["mask"] else None)
        proof=f' · <a href="{stem}.proof.json">Вход IC</a>'
    return (f'<tr><td><a href="{href}">{TITLES[i]}</a><br><small>{checked["width"]} × {checked["height"]}</small></td>'
            f'<td>{duration(m["seconds"])}</td><td>{timing}</td><td><a href="{stem}.log">Журнал</a>{proof} · '
            f'<a href="{stem}.jpg">Кадры</a></td></tr>')

def section(tag,title,comment):
    records=read(JOB/(tag+".compared.json"))
    matched=(JOB/(tag+"_matched.json")).exists()
    if matched:
        records.append(read(JOB/(tag+"_matched.json"))["output"])
    for r in records:
        assert digest(JOB/r["file"])==r["sha256"]
    links="".join(f'<a class="pill" href="videos/{path(i).name}">{TITLES[i]} ↗</a>' for i in SETS[tag])
    panel=""
    if matched:
        panel=f"""<details><summary>При близком размере головы</summary>
        <p>Для каждого ролика выбраны кадры, где голова вместе с косынкой занимает примерно одинаковое число пикселей. Подписаны время и оценка ширины силуэта. Это ориентир для сопоставления масштаба, а не оценка сходства с портретом.</p>
        <a href="{tag}_matched.png"><img loading="lazy" src="{tag}_matched.png" alt="Голова в одинаковом масштабе"></a></details>"""
    if tag=="2k":
        panel+='<details open><summary>Дальний план от 3 до 5 секунд</summary><p>В каждой строке окно 64 × 64 пикселя зафиксировано в одной точке. Можно оценить, меняются ли глаза, рот и косынка к концу ролика.</p><a href="2k_end_faces.png"><img loading="lazy" src="2k_end_faces.png" alt="Финальные две секунды"></a></details>'
    return f"""<section id="g{tag}"><h2>{title}</h2><p>{escape(comment)}</p>
    <nav>{links}</nav><div class="vid"><video controls playsinline preload="metadata" src="{tag}_zoom.mp4"></video>
    <div class="controls"><button data-f="-1">← Кадр</button><button data-f="1">Кадр →</button>
    <button data-sec="1.5">1,5 с</button><button data-sec="2">2 с</button><button data-sec="2.5">2,5 с</button><button data-sec="4">4 с</button><output></output></div></div>
    <p><a href="{tag}_zoom.mp4">Приближение 0,5×</a> &nbsp; · &nbsp; <a href="{tag}_full.mp4">Полный кадр 1×</a> &nbsp; · &nbsp; <a href="{tag}_faces.png">Открыть PNG</a></p>
    <details open><summary>В один момент времени</summary><p>В каждой колонке одинаковый масштаб. Подписаны время и ширина вырезанного фрагмента в пикселях. Нажмите на изображение, чтобы открыть его целиком.</p>
    <a href="{tag}_faces.png"><img loading="lazy" src="{tag}_faces.png" alt="Увеличение исходных кадров"></a></details>{panel}</section>"""

PAGE="""<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Дальний план · София · Tela</title><style>
:root{color-scheme:dark}*{box-sizing:border-box}body{margin:0 auto;padding:38px 22px 90px;max-width:1230px;background:#101923;color:#e7eff4;font:17px/1.55 "Segoe UI",sans-serif}
h1{font-size:clamp(28px,4vw,50px);line-height:1.14;max-width:960px;letter-spacing:-.035em;margin:17px 0 24px}h2{font-size:clamp(24px,3.1vw,32px);margin:0 0 .6em;line-height:1.2}
a{color:#95edd8;text-underline-offset:3px}a:hover{color:white}small,th,output{color:#a8bfd1}p{margin:10px 0 18px;max-width:1030px}
section{margin-top:36px;padding:28px 0 0;border-top:1px solid #395061}summary{color:#bfe6e3;font-weight:600;padding:10px 0;cursor:pointer}
aside{background:#19343c;border-left:4px solid #91ecd9;padding:18px 22px;margin:20px 0;font-size:19px}
nav,.controls{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:16px 0}
.pill,button{border-radius:6px;border:1px solid #3b596b;padding:8px 12px;background:#182f3d;color:#cef4ec;text-decoration:none;cursor:pointer;font:inherit;font-size:15px}
button:hover,.pill:hover{background:#264c56}output{font-size:15px;margin-left:auto}video,img{background:#101b27;width:100%;display:block;border-radius:6px}
table{border-collapse:collapse;width:100%}th,td{padding:12px 10px;text-align:left;border-bottom:1px solid #2a3c4a;vertical-align:top}th{font-weight:500}
.scroll{overflow:auto}td{min-width:112px}.kicker{color:#8bd7c9;letter-spacing:.12em;font-size:13px}strong{color:#f5c085}
@media(max-width:650px){body{padding:22px 12px;font-size:15px}td,th{font-size:14px;padding:8px 5px}aside{font-size:16px}output{width:100%}}
</style><body>
<div class="kicker">TELA &nbsp; / &nbsp; H3 DISTANCE ATTENTION &nbsp; / &nbsp; 12.12.2026</div>
<h1>Как меняется лицо Софии при отъезде камеры</h1>
<p>Один непрерывный план на набережной, от портрета до маленькой фигуры вдалеке. 5 секунд, 120 кадров, 24 кадра/с, 21:9.</p>
<aside>@conclusion</aside>
<p><b>Сначала сравните A и B.</b> Так виден итог включения патча на черновике. При этом меняются и движение камеры, и мимика.
<b>Затем сравните B и C.</b> Оба получают один и тот же черновик с патчем, поэтому эта пара показывает, что добавляет его повторное включение в IC.</p>
<nav>@nav<a href="#data">Исходники и время</a> · <a href="YCNodes.html">Этапы YCNodes</a> · <a href="STATUS.html">Очередь</a></nav>
<p><small>В окне приближения показаны секунды 1–5 на половинной скорости. Увеличение ступенчатое, ближайшим соседом, без фильтров резкости и нейросетевой дорисовки. Для оценки мелких деталей лучше открыть PNG или исходные MP4 со звуком.</small></p>
@sections
<section id="data"><h2>Исходники и замеры</h2>
<div class="scroll"><table><thead><tr><th>Оригинал MP4</th><th>Весь этап</th><th>Из него DiT</th><th>Проверка</th></tr></thead><tbody>@rows</tbody></table></div>
<p><small>Время дано за один законченный запуск. Оно включает загрузку, расчёт и сохранение. В колонке DiT указана только работа модели диффузии. Прерванный перед паузой контроль исключён. Кэш, температура и автоматические паузы влияют на замеры. По одному запуску нельзя оценить постоянную надбавку во времени.</small></p>
<p>В первом проходе использованы Turbo v4 100%, Sigma Refiner (6 + 1), сид 24107. Regenerate IC hf8 использует 8 шагов с фиксированной сеткой сигм, сид 1766580932, целый кадр. Во всех проходах один и тот же портрет Софии. В IC к промту сцены добавлена штатная инструкция обработки.</p>
<p>В основной паре черновиков и в IC со Spark маска действует на шагах 1 и 2 при включённом патче. Пара без Spark проверяет действие на всех 7 шагах черновика. В обоих режимах пространственный масштаб равен 15, временной коэффициент равен 2. Настройки основного пресета не менялись.</p>
<p>@proof</p>
<p><a href="scene/inputs/reference_01.png">Референс Софии</a> · <a href="scene/inputs/prompt.txt">Промт</a> · <a href="videos/03_draft_early.regenerate/inputs/ic_prompt.txt">Промт IC</a></p>
</section><section id="previous"><h2>Прошлая сцена · оригиналы</h2>
<p>В прошлой серии два финала IC были построены из одного черновика без патча. Эту пару можно использовать для оценки эффекта только на этапе 2K.</p>
<nav><a href="../Distance_Attention/videos/04_ic_control.mp4" class="pill">2K без патча</a><a href="../Distance_Attention/videos/05_ic_early.mp4" class="pill">Патч только в 2K</a><a href="../Distance_Attention/videos/ic_source_draft.mp4" class="pill">Общий черновик</a></nav>
<p>Отдельная пара первого этапа &nbsp;·&nbsp; <a href="../Distance_Attention/videos/06_spark_control_draft.mp4">без патча</a> &nbsp;·&nbsp; <a href="../Distance_Attention/videos/03_spark_early_draft.mp4">с патчем</a> &nbsp;·&nbsp; <a href="../Distance_Attention/REPORT.html">Вся прошлая серия</a></p>
</section>
<script>
for(const box of document.querySelectorAll('.vid')){
 const video=box.querySelector('video'), out=box.querySelector('output');
 function frame(){return Math.min(119,24+Math.floor(video.currentTime*12+.00005))}
 function show(){out.textContent='В исходнике '+(frame()/24).toFixed(2).replace('.',',')+' с · кадр '+(frame()+1)+' / 120'}
 for(const button of box.querySelectorAll('button')) button.addEventListener('click',()=>{
 video.pause();const f=button.dataset.sec?Math.round(Number(button.dataset.sec)*24):frame()+Number(button.dataset.f);
 video.currentTime=(Math.max(24,Math.min(119,f))-24+.05)/12;show()})
 video.addEventListener('timeupdate',show);video.addEventListener('seeked',show);show()
}
</script></body></html>"""

def main():
    info=read(JOB/"observations.json")
    tags=[t for t in ("2k","drafts","dense") if (JOB/(t+".compared.json")).exists() and t in info]
    titles={"drafts":"Черновики со Spark","dense":"Черновики без Spark","2k":"Три варианта Regenerate 2K"}
    items=[i for i in ORDER if (JOB/(NAMES[i]+".checked.json")).exists()]
    values=dict(conclusion=escape(info["conclusion"]),nav=" &nbsp;·&nbsp; ".join(f'<a href="#g{t}">{titles[t]}</a>' for t in tags)+" · ",
                sections="".join(section(t,titles[t],info[t]) for t in tags),rows="".join(inspect(i) for i in items),
                proof="Проверка второго этапа продолжается.")
    if 7 in items:
        a,b,c=[read(JOB/(NAMES[i]+".proof.json")) for i in (1,6,7)]
        assert b["ic_draft"]==c["ic_draft"]!=a["ic_draft"] and b["guide"]==c["guide"]
        for k in ("reference","prompt","knots","seed"):
            assert a[k]==b[k]==c[k]
        values["proof"]="Внутри каждого запущенного IC проверено побайтное совпадение видеотензора с исходным латентом. У B и C совпали также видеоподсказка, портрет, текст, сид и сетка сигм."
    page=PAGE
    for k,x in values.items():
        page=page.replace("@"+k,x)
    local=[s for s in re.findall(r'(?:href|src)="([^"]+)"',page) if not s.startswith("#")]
    for s in local:
        assert (JOB/s).is_file(),s
    tmp=JOB/"REPORT.tmp"
    tmp.write_text(page,encoding="utf8")
    tmp.replace(JOB/"REPORT.html")
    print("OK",len(items),"originals",len(local),"relative paths",tags)
    if len(items)==len(ORDER):
        status()

if __name__=="__main__":
    main()
