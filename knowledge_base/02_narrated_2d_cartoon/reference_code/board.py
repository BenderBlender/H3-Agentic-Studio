"""Check a shot map and render a static contact sheet. Standard library, Python 3.10+."""
from pathlib import Path
from html import escape as esc
import argparse, re, json
from urllib.parse import quote

def need(ok, message):
    if not ok:
        raise ValueError(message)

def build(plan, assets, portable=False):
    base = assets.resolve(strict=True)
    def asset(name):
        p = (base / name).resolve(strict=True)
        need(p.is_relative_to(base) and p.is_file(), f"Invalid asset {name}")
        return p
    def img(name, alt):
        p = asset(name)
        need(p.suffix.lower() in {".jpg",".png",".jpeg"} and p.stat().st_size, name)
        src = quote(p.relative_to(base).as_posix()) if portable else p.as_uri()
        return f'<figure><img src="{src}" alt="{esc(alt)}"><figcaption>{esc(alt)}</figcaption></figure>'
    fps, first, end = (plan[k] for k in ("fps","first","end"))
    need(all(type(x) is int for x in (fps,first,end)) and fps>0 and 0<=first<end, "Frame range")
    takes, prompts, blocks, ids = {}, [], [], set()
    for t in plan["takes"]:
        key = t["id"]
        need(key and key not in takes and type(t["frames"]) is int and 0<t["frames"]<=15*fps, f"{key}: take duration or duplicate")
        mode = t["voice_mode"]
        need(mode in {"offscreen","onscreen","silent"} and t["mouth"] in {"hidden","closed","speaking"},key)
        need((mode=="onscreen")== (t["mouth"]=="speaking"), f"{key}: verify speaker")
        txt = asset(t["prompt"]).read_text(encoding="utf-8-sig")
        refs = t["refs"]
        for f in refs: asset(f)
        numbers = {int(v) for v in re.findall(r"<Picture (\d+)>",txt)}
        need(refs and numbers==set(range(1,len(refs)+1)), f"{key}: Picture numbering")
        need(mode=="onscreen" or "<d>" not in txt, f"{key}: silent dialogue")
        takes[key] = t
        order=" · ".join(f"{i} — {esc(f)}" for i,f in enumerate(refs,1))
        prompts.append(f'<details id="t{len(takes)}"><summary>{esc(key)} · {t["frames"]} кадров · Промпт H3</summary><p>{order}</p><pre>{esc(txt)}</pre></details>')
    cursor = first
    for c in plan["cuts"]:
        sid,a,b=c["id"],c["start"],c["end"]
        need(sid and sid not in ids and type(a) is int and type(b) is int and a==cursor and a<b<=end and b-a<=15*fps,f"{sid}: timeline")
        ids.add(sid)
        t=takes[c["take"]]
        need(type(c["pose"]) is int and 1<=c["pose"]<=len(t["refs"]), f"{sid}: pose")
        pictures=img(t["refs"][c["pose"]-1],f'Ключ · Picture {c["pose"]}')
        pictures+=img(c["frame"],"Кадр монтажа") if c.get("frame") else '<div class="wait">Дубль ещё не снят</div>'
        idx=c.get("indices")
        if idx is not None:
            need(len(idx)==b-a and all(type(i) is int and 0<=i<t["frames"] for i in idx),f"{sid}: source frames")
        fields="".join(f'<p><b>{label}</b> {esc(c[k])}</p>' for k,label in (("action","Действие"),("camera","Камера"),("sound","Звук"),("check","Приёмка")))
        chosen=" · исходные кадры "+", ".join(map(str,idx)) if idx is not None else ""
        blocks.append(f'<article><small>{esc(sid)} / {esc(c["take"])} &nbsp; [{a}, {b}) · {a/fps:.3f}–{b/fps:.3f} с</small><h2>{esc(c["name"])}</h2><section>{pictures}</section>{fields}<footer>{b-a} кадр. на экране{chosen}</footer></article>')
        cursor=b
    need(cursor==end and set(takes)=={c["take"] for c in plan["cuts"]},"Missing coverage or unused take")
    title=esc(plan["title"])
    player=""
    if plan.get("movie"):
        media=Path(plan["movie"])
        need(media.is_absolute() and media.drive.upper()=="V:" and media.suffix.lower()==".mp4","Local MP4 on V: expected")
        info=dict(url=media.as_uri(),first=first,end=end,fps=fps,phases=[[c["start"],c["id"]+" · "+c["name"]] for c in plan["cuts"]])
        payload=json.dumps(info,ensure_ascii=True).replace("<",r"\u003c")
        player=Path(__file__).with_name("player.html").read_text("utf8").replace("__MEDIA__",payload)
    return """<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>"""+title+"""</title>
<style>*{box-sizing:border-box}body{margin:3% auto;padding:0 16px 4em;max-width:1030px;background:#f7f3eb;color:#202834;font:17px/1.45 'Segoe UI',sans-serif}h1,h2{margin:4px 0 12px}article,details{padding:22px;background:white;margin:18px 0;border-radius:14px;break-inside:avoid}section{display:grid;grid-template-columns:1fr 1fr;gap:12px}figure{margin:0}img{display:block;width:100%;border-radius:6px}figcaption,small,footer{color:#226456;font-weight:600;font-size:14px}figcaption{margin:5px 0 14px}p{margin:.36em 0}b{color:#a44420}summary{cursor:pointer;font-weight:700}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:15px/1.45 Consolas,monospace}.wait{background:#eee;display:grid;place-items:center}footer{margin-top:1em}@media(max-width:640px){section{grid-template-columns:1fr}article{padding:14px}}</style>
<body>"""+f'<small>02 &nbsp; / &nbsp; {fps} кадр/с &nbsp; / &nbsp; {(end-first)} кадр. на экране</small><h1>{title}</h1><p>{esc(plan["voice"])}</p>'+player+"".join(prompts+blocks)+"</body></html>"

if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("plan",type=Path)
    cli.add_argument("assets",type=Path)
    cli.add_argument("--html",type=Path)
    cli.add_argument("--portable",action="store_true",help="Use relative asset links for a page served next to its images.")
    args=cli.parse_args()
    html=build(json.loads(args.plan.read_text(encoding="utf-8-sig")),args.assets,args.portable)
    if args.html:
        need(args.html.suffix.lower()==".html" and args.html.resolve().drive.upper()=="V:", "Use a new HTML on V:")
        with args.html.open("x",encoding="utf-8") as dest: dest.write(html)
    print("OK",args.plan,args.html or "check only")

