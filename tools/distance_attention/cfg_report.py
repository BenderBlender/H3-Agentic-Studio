"""Publish a self-contained relative-link index of the draft CFG study and its logs."""
from html import escape
import re
from cfg_review import JOB,read,NAMES,movie

def fmt(v,n=3):
    return f"{v:.{n}f}".replace(".",",")

def duration(s):
    t=round(s)
    return f"{t//60} мин {t%60:02d} с"

def report():
    records=read(JOB/"checked.json")
    labels=["Контроль","YCNodes","Среднее","По шагам черновика"]
    notes=read(JOB/"notes.json")
    colors=["#C3D3DE","#71EACB","#FFC474","#BFABFF"]
    rows=[]
    plot=[]
    for j,(name,r,c,tag) in enumerate(zip(NAMES,records,colors,labels)):
        line=r["cfg"]
        log="verification/B.log" if j==0 else name+".log"
        coords=[(77+k*125,255-2100*(v-1)) for k,v in enumerate(line)]
        points=" ".join(f"{x},{y:.1f}" for x,y in coords)
        plot.append(f'<polyline points="{points}" fill="none" stroke="{c}" stroke-width="3"/>')
        for z,(x,y) in enumerate(coords):
            plot.append(f'<circle cx="{x}" cy="{y:.1f}" r="4" fill="{c}"><title>{tag} · {z+1} · {fmt(line[z],6)}</title></circle>')
        val=fmt(line[0],5) if len(set(line))==1 else f"{fmt(line[0],4)} → {fmt(line[-1],4)}"
        rows.append(f'<tr><td><a style="color:{c}" href="videos/{movie(name).name}">0{j} · {tag} ↗</a></td><td>{val}</td>'
                    f'<td>{duration(r["seconds_dit"])}</td><td>{fmt(r["seconds_dit"]/records[0]["seconds_dit"],2)}×</td>'
                    f'<td><a href="{log}">Журнал</a> · <a href="{name}.jpg">Кадры</a></td></tr>')
    labels_y="".join(f'<path d="M70 {y}H839" stroke="#355063"/><text x="6" y="{y+5}">{fmt(1+i*.02,2)}</text>' for i,y in enumerate([255,213,171,129,87,45]))
    labels_x="".join(f'<text x="{77+k*125}" y="285" text-anchor="middle">{k+1}</text>' for k in range(7))
    page=f"""<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Tela · Dynamic CFG на черновике</title>
<style>:root{{color-scheme:dark}}*{{box-sizing:border-box}}body{{margin:4vh auto 84px;max-width:1130px;padding:16px 20px;font:17px/1.52 "Segoe UI",sans-serif;background:#101923;color:#dfedf3}}
h1{{font-size:clamp(30px,4vw,48px);line-height:1.1;margin:12px 0}}h2{{margin:34px 0 12px;line-height:1.22}}p{{max-width:960px}}a{{color:#83dece;text-underline-offset:3px}}aside{{padding:16px 22px;border-left:4px solid #71eacb;background:#18353d;margin:22px 0;font-size:19px}}
small{{color:#abc2d3}}table{{border-collapse:collapse;width:100%}}td,th{{padding:12px 8px;text-align:left;border-bottom:1px solid #304756;white-space:nowrap}}th{{font-size:14px;color:#a9bed0}}.scroll{{overflow:auto}}
img,video,svg{{display:block;width:100%;border-radius:6px;background:#101b27}}button{{font:inherit;font-size:15px;padding:8px 14px;cursor:pointer;background:#1a3245;color:#e8fffb;border:1px solid #477287;border-radius:6px}}
nav{{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:10px 0 16px}}output{{margin-left:auto;font-variant-numeric:tabular-nums}}svg{{max-width:880px}}details{{padding:12px 0}}summary{{cursor:pointer;color:#9adec9}}
</style>
<small>TELA &nbsp; / &nbsp; TURBO V4 &nbsp; / &nbsp; 12.12.2026</small>
<h1>Что меняет Dynamic CFG на черновике</h1>
<p>София на набережной · 5 с · 24 кадра/с · 1344 × 576 · сид 24107. Все четыре ролика используют пресет B, Turbo v4 при 100%, Sigma Refiner 6 + 1 и Distance Attention на первых двух шагах. Regenerate 2K в этом тесте не запускался.</p>
<aside>{escape(notes["verdict"])}</aside>
<div class="scroll"><table><thead><tr><th>Исходные MP4 со звуком</th><th>Фактический CFG</th><th>Расчёт DiT</th><th>К контролю</th><th>Проверка</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
<p><small>Указано время диффузии. Загрузка весов, кодирование текста и экспорт сюда не входят. Значение выше 1 требует расчёта с промтом и без него. На время также влияют нагрев и распределение памяти. Один замер на режим.</small></p>
<h2>Лицо при отъезде камеры</h2>
<p>{escape(notes["faces"])}</p>
<video id="v" controls preload="metadata" playsinline src="faces.mp4"></video>
<nav><button id="prev">← Кадр</button><button id="next">Кадр →</button><button id="speed">0,5×</button><button id="whole">Весь кадр</button><output id="pos"></output></nav>
<p><a href="faces.mp4">Сравнение лиц</a> · <a href="full.mp4">Полные кадры</a> · <a href="faces.png">Открыть PNG</a></p>
<a href="faces.png"><img src="faces.png" alt="Сравнение черновиков в одинаковые моменты"></a>
<p><small>Приближение без дорисовки и повышения резкости. Каждый столбец показывает одинаковую область и время. Разница в положении или размере головы отражает отличия движения камеры.</small></p>
<h2>Как менялась сила подсказки</h2>
<p>В <a href="https://github.com/yichengup/ComfyUI-YCNodes-MiniMax-H3">YCNodes</a> сила подсказки растёт по мере снижения сигмы. Авторы задали диапазон от 0,9 до 1,1 для σ от 3 до 0. У Turbo v4 семь вычислений приходятся на σ от 1 до 0,577. До нуля модель доходит после последнего вычисления. Поэтому в 01 используется только часть исходного диапазона.</p>
<p>Сравните 01 и 02, чтобы оценить влияние изменения CFG при одинаковом среднем значении. В 03 диапазон от 1 до 1,1 растянут на все семь вычислений. В этом варианте меняется и средняя сила.</p>
<svg viewBox="0 0 874 304" role="img" aria-label="Фактический CFG по шагам с первого по седьмой" fill="#bdcfda" font-size="15">{labels_y}{labels_x}{''.join(plot)}</svg>
<nav>{' &nbsp; '.join(f'<span style="color:{c}">0{j} · {label}</span>' for j,(c,label) in enumerate(zip(colors,labels)))}</nav>
<details><summary>Фактические значения по шагам</summary><div class="scroll"><table><thead><tr><th>Шаг</th><th>σ</th><th>00</th><th>01</th><th>02</th><th>03</th></tr></thead><tbody>{''.join('<tr><td>'+str(n+1)+'</td><td>'+fmt(s,6)+'</td>'+''.join('<td>'+fmt(r['cfg'][n],6)+'</td>' for r in records)+'</tr>' for n,s in enumerate(records[0]['sigmas']))}</tbody></table></div></details>
<h2>Что проверено</h2>
<p>В прошлом опыте на втором проходе отдельные вызовы семплера влияли на картинку. Здесь каждый ролик рассчитан непрерывно в одном временном окне. Для 01–03 использована отдельная сборка. Проверены порядок шагов, значения CFG, две ветви внимания и переданные материалы. Все MP4 декодированы. Итог относится к одной сцене и одному сиду. Длинные ролики с несколькими окнами не проверялись, движок ограничивает CFG выше 1 для такого режима.</p>
<p>В штатной Studio включён вариант B. В меню «Видео» галочка Distance Attention расположена под Sigma Refiner. Она управляет только черновиком. Реальные прогоны с галочкой и без дали два и ноль срабатываний соответственно. Повторная генерация с тем же сидом не дала побайтного совпадения с предыдущей серией.</p>
<p><a href="../Distance_Faces/Studio_B.png">Скриншот</a> · <a href="verification/ui_history.log">Тест кнопок и истории</a> · <a href="verification/native_test.log">Проверка движка</a> · <a href="checked.json">Параметры</a> · <a href="videos/00_control_B.regenerate/inputs/prompt.txt">Промт</a> · <a href="videos/00_control_B.regenerate/inputs/reference_01.png">Портрет</a></p>
<script>
const v=document.getElementById('v'),btn=id=>document.getElementById(id);
function step(delta){{v.pause();v.currentTime=Math.max(0,Math.min(119,Math.floor(v.currentTime*24+.0001)+delta)+.05)/24}}
btn('prev').onclick=()=>step(-1);btn('next').onclick=()=>step(1);
btn('speed').onclick=()=>{{v.playbackRate=v.playbackRate === 1 ? 0.5 : 1;btn('speed').textContent=v.playbackRate===1?'0,5×':'1×'}};
btn('whole').onclick=()=>{{let t=v.currentTime,play=!v.paused,rate=v.playbackRate,detail=v.getAttribute('src')==='faces.mp4';v.src=detail?'full.mp4':'faces.mp4';btn('whole').textContent=detail?'Показать лица':'Весь кадр';v.onloadedmetadata=()=>{{v.currentTime=t;v.playbackRate=rate;if(play)v.play()}}}};
v.ontimeupdate=()=>btn('pos').textContent='Кадр '+Math.min(120,Math.floor(v.currentTime*24+.0001)+1)+' / 120';
</script></html>"""
    links=[s for s in re.findall(r'(?:href|src)="([^"]+)"',page) if not s.startswith('https://')]
    for target in links:assert (JOB/target).is_file(),target
    (JOB/"REPORT.html").write_text(page,encoding="utf8")
    print("PASS",len(links),"links")
if __name__=="__main__":
    report()
