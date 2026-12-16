"""Build a local, self-refreshing status page without starting a server."""
from pathlib import Path
import csv
import json
import re
import html
import time
from datetime import datetime

JOB=Path(__file__).resolve().parents[2]/"Monociclo_Compare/Distance_Attention"
CASES={
    "00_dense_control":"Без Spark · контроль",
    "01_dense_readme":"Без Spark · параметры README",
    "02_dense_local":"Без Spark · сильное ограничение ⚠ мерцание",
    "06_spark_control":"Spark · контроль",
    "03_spark_early":"Spark · первые два шага",
    "04_ic_control":"IC hf8 · 2K · контроль",
    "05_ic_early":"IC hf8 · 2K · первые два шага",
}


def update():
    beat=list(csv.reader((JOB/"temperature.csv").read_text().splitlines()))
    stamp,active,temp,limit=next(row for row in reversed(beat) if len(row)==4 and row[-1].isdigit())
    age=(datetime.now()-datetime.fromisoformat(stamp)).total_seconds()
    lines=[]
    done=0
    running=False
    for name,title in CASES.items():
        state=JOB/(name+".json")
        log=JOB/(name+".log")
        info=json.loads(state.read_text(encoding="utf8")) if state.is_file() else {}
        label="В очереди"
        note=""
        kind=info.get("status","")
        if kind=="running":
            running=True
            raw=log.read_text(encoding="utf8",errors="replace")
            steps=re.findall(r"(?:Draft step |window_step .*?step=)([0-9]+/[0-9]+)",raw)
            label="В работе" if age<150 else "Журнал не обновляется"
            note="Готово шагов "+steps[-1] if steps else "Подготовка или первый шаг"
            if "Exporting" in raw or "decode video_vae:" in raw:
                note="Сохранение видео"
        if kind=="done":
            done+=1
            file=Path(info["file"])
            label=f'<a href="videos/{file.name}">Смотреть ↗</a>'
            note=f'{int(info["seconds"]//60)} мин {int(info["seconds"]%60):02d} с'
        if kind=="check":
            label="Нужна проверка"
        if log.is_file():
            title=f'<a href="{name}.log">{html.escape(title)}</a>'
        lines.append(f'<tr class="{kind}"><td>{title}</td><td>{note}</td><td>{label}</td></tr>')
    live=running and age<150
    reload='<meta http-equiv="refresh" content="15">' if live else ''
    intro="Идёт генерация" if live else ("Очередь завершена" if done==len(CASES) else "Проверьте журнал")
    review='<p><a href="REPORT.html">Открыть итоговый отчёт ↗</a></p>' if (JOB/"REPORT.html").is_file() else ''
    output=f"""<!doctype html><html lang="ru"><meta charset="utf-8">{reload}<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Очередь · Tela</title><style>body{{background:#0a131a;color:#daf0f2;font:17px/1.5 Segoe UI,sans-serif;max-width:920px;margin:6vh auto;padding:16px}}
a{{color:#8ee0d9;text-decoration:none}}a:hover{{text-decoration:underline}}h1{{font-size:clamp(22px,4vw,36px);margin:.2em 0}}
table{{width:100%;border-collapse:collapse}}td{{padding:12px;border-bottom:1px solid #254356}}tr.running{{background:#144343}}
p,small{{color:#9cb1c3}}b{{color:#ffa86c}}@media(max-width:640px){{td{{padding:6px}}body{{font-size:14px}}}}</style>
<small>TELA &nbsp; / &nbsp; H3 DISTANCE ATTENTION</small><h1>{intro} · {done} из {len(CASES)}</h1>
<p>Последняя запись в {stamp[11:]} МСК &nbsp; · &nbsp; GPU {temp} °C &nbsp; · &nbsp; Лимит {limit}%</p>
<table>{''.join(lines)}</table>{review}<p>Название открывает журнал прогона. <b>В третьем видео сильное мерцание.</b>
Откройте <a href="02_dense_local.jpg">стоп-кадры</a>, чтобы посмотреть его без движения.</p>
<small>При активной очереди страница обновляется каждые 15 секунд. Если время записи долго не меняется, проверьте процесс.</small></html>"""
    tmp=JOB/"STATUS.tmp"
    tmp.write_text(output,encoding="utf8")
    tmp.replace(JOB/"STATUS.html")
    return live


if __name__=="__main__":
    while True:
        try:
            if not update():
                break
        except (PermissionError, json.JSONDecodeError,StopIteration):
            pass
        time.sleep(10)
