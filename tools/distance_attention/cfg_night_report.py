"""Publish an offline report in the project folder. Fail if a linked file is missing."""
import cfg_night as standard
from cfg_night_review import read,movie,digest
from html import escape
from pathlib import Path
import os
import re

def clock(t):
    mins,s=divmod(round(t),60)
    return f"{mins} мин {s:02d} с"

def num(value,places=4):
    return f"{value:.{places}f}".replace(".",",")

def render(suite=standard):
    JOB,BASE,NAMES=suite.JOB,suite.BASE,suite.NAMES
    def link(p):
        return os.path.relpath(p,JOB).replace("\\","/")
    stats=read(JOB/"checked.json")
    off=stats[0]["mask"] is None
    notes=read(JOB/"notes.json")
    template=Path(__file__).with_name("cfg_night.html").read_text(encoding="utf8")
    rows=[]
    sources=[]
    names=["00 · Контроль","01 · YCNodes","02 · Постоянный"]
    for i,(short,item) in enumerate(zip(names,stats)):
        assert item["sha256"]==digest(movie(i,suite))
        vals=item["cfg"]
        pretty=num(vals[0],5) if i==2 else "1" if i==0 else num(vals[0])+" → "+num(vals[-1])
        path=link(movie(i,suite))
        rows.append(f'<tr><th><a href="{path}" class="id{i}">{short} ↗</a></th><td>{pretty}</td>'
                    f'<td>{clock(item["seconds_dit"])}</td><td>{clock(item["seconds_wall"])}</td>'
                    f'<td><a href="{NAMES[i]}.log">Журнал</a></td></tr>')
        sources.append(f'<button type="button" data-file="{path}">{short}</button>')
    points=[]
    for k,sigma in enumerate(stats[0]["steps"]):
        points.append(f'<tr><th>{k+1}</th><td>{num(sigma,6)}</td>'+''.join(
                  f'<td>{num(s["cfg"][k],6)}</td>' for s in stats)+'</tr>')
    findings=[]
    for block in notes["observations"]:
        assert len(block)==4
        findings.append("<tr><th>"+escape(block[0])+"</th>"+"".join(
            f'<td>{escape(text)}</td>' for text in block[1:])+"</tr>")
    ref_labels=["Робот, вид 1","Робот, вид 2","Портрет Софии","Пассажир","Дорога","София с моноциклом"]
    refs=" · ".join('<a href="'+link(BASE/"inputs"/ref["file"])+'">'+escape(title)+'</a>'
                    for ref,title in zip(stats[0]["refs"],ref_labels))
    jumps=[]
    for n,title in notes["jumps"]:
        assert 0<=n<240
        jumps.append(f'<button type="button" data-frame="{n}">{escape(title)} · {num(n/24,2)} с</button>')
    cross=""
    if off:
        cross="""<h2>Сколько роботов оказалось в кабриолетах</h2>
<p>""" + escape(notes["passengers"]) + """</p>
<a href="passengers.png"><img src="passengers.png" alt="Пассажиры при трёх настройках CFG с Distance Attention и без него"></a>
<p class="muted">Для каждого ролика выбран кадр с пассажиром. Подписи указывают реальное время. Для сравнения по одному таймкоду откройте видео ниже.</p>
<p><a href="six.mp4">Все шесть черновиков одновременно</a> · <a href="../Dynamic_CFG_Night/REPORT.html">Предыдущая серия с Distance Attention B</a></p>"""
    parts=dict(TIMES="".join(rows),JUMPS="".join(jumps),OBS="".join(findings),SOURCES="".join(sources),
               CROSS=cross,ORIGINAL=BASE.stem,MODE="без Distance Attention" if off else "с Distance Attention B",
               MASK="Distance Attention выключен" if off else "Distance Attention B на первых двух шагах",
               COST=num(stats[1]["seconds_dit"]/stats[0]["seconds_dit"],2),
               STEPS="".join(points),REFS=refs,PROMPT=link(BASE/"inputs/prompt.txt"),
               VERDICT=escape(notes["verdict"]),FACES=escape(notes["faces"]),EVIDENCE=escape(notes["evidence"]),
               CONTROL=link(BASE/"workflow.json"),CACHE=escape(notes["cache"]))
    for key,value in parts.items():
        token="@@"+key+"@@"
        assert token in template,token
        template=template.replace(token,value)
    assert "@@" not in template
    links=set(re.findall(r'(?:href|src|data-file)="([^"]+)"',template))
    for target in links:
        file=(JOB/target).resolve()
        assert file.is_file() and file.stat().st_size and JOB.parent in file.parents,target
    dest=JOB/"REPORT.html"
    tmp=JOB/"scratch"/dest.name
    tmp.write_text(template,encoding="utf8")
    tmp.replace(dest)
    print("Verified",len(links),"distinct local links.")
if __name__=="__main__":
    render()
