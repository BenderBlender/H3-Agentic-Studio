"""Build Compare_Blind.html, key.json, Compare.html, synchronized 3x2 grid MP4s, and REPORT.md/.html.

Run with C:\\Python310 (uses stdlib + ffmpeg).
"""
from __future__ import annotations

import argparse
import html
import json
import random
import subprocess
from pathlib import Path

FFMPEG = r"M:\Neyrosety\Tela_MiniMax-H3\bin\ffmpeg.exe"
METHODS = [
    ("baseline", "Baseline"),
    ("x0", "X0 Control (no-holds)"),
    ("hyro", "A: HyRo34 V3"),
    ("retime", "B: Alex240z ReTime"),
    ("derope", "C: MAINodes De-RoPE"),
]
BLIND_LETTERS = ["V1", "V2", "V3", "V4", "V5"]
SETS = [
    ("R_raw", "Реализм (сырой черновик)"),
    ("R_lms", "Реализм (после LMS 1×)"),
    ("D_raw", "Анимация Дисней (сырой черновик)"),
    ("D_lms", "Анимация Дисней (после LMS 1×)"),
    ("L_raw", "Проход вдоль кадра с флагом (статичная камера, сырой черновик)"),
]


def load_json(p: Path) -> dict | None:
    return json.loads(p.read_text(encoding="utf-8-sig")) if p.is_file() else None


def build_grid(set_dir: Path, videos: dict[str, Path], out_mp4: Path, methods: list[tuple[str, str]] | None = None,
               tw: int = 640, th: int = 360) -> None:
    use_methods = methods if methods is not None else METHODS
    order = [k for k, _ in use_methods]
    labels = dict(use_methods)
    inputs, filters = [], []
    for i, key in enumerate(order):
        inputs += ["-i", str(videos[key])]
        lbl = labels[key].replace(":", "\\:")
        filters.append(
            f"[{i}:v]scale={tw}:{th}:force_original_aspect_ratio=decrease,pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2,"
            f"drawbox=x=0:y=0:w={tw}:h=30:color=black@0.65:t=fill,"
            f"drawtext=text='{lbl}  f%{{n}}':x=10:y=7:fontsize=18:fontcolor=white[v{i}]"
        )
    if len(order) == 5:
        filters.append(f"color=c=0x11151c:s={tw}x{th}:r=24:d=5.17,drawtext=text='Temporal De-Smear Compare':x=20:y={th//2-12}:fontsize=24:fontcolor=white[v5]")
    filters.append("[v0][v1][v2][v3][v4][v5]xstack=inputs=6:layout=0_0|w0_0|w0+w1_0|0_h0|w0_h0|w0+w1_h0[out]")
    cmd = [FFMPEG, "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filters),
           "-map", "[out]", "-map", "0:a:0?", "-c:v", "libx264", "-crf", "16", "-preset", "fast",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out_mp4)]
    subprocess.run(cmd, check=True)


def render_sync_html(title: str, subtitle: str, sections: list[dict], blind: bool) -> str:
    sec_html = []
    for si, sec in enumerate(sections):
        cards = []
        for ci, item in enumerate(sec["items"]):
            muted = "" if ci == 0 else "muted"
            cards.append(f"""
            <div class="card">
              <div class="label">{html.escape(item['label'])}</div>
              <video data-group="{si}" src="{html.escape(item['src'])}" preload="auto" playsinline loop {muted}></video>
              <div class="meta">{html.escape(item.get('meta',''))}</div>
            </div>""")
        img = f'<div class="sheet"><img src="{html.escape(sec["sheet"])}" alt="1:1 peaks"></div>' if sec.get("sheet") else ""
        sec_html.append(f"""
        <section>
          <h2>{html.escape(sec['title'])}</h2>
          <div class="controls">
            <button onclick="ctrl({si},'toggle')">▶/⏸ Play/Pause</button>
            <button onclick="ctrl({si},'restart')">⟲ Restart</button>
            <button onclick="ctrl({si},'step',-1)">⟨ -1f</button>
            <button onclick="ctrl({si},'step',1)">+1f ⟩</button>
            <button onclick="ctrl({si},'rate',0.25)">0.25×</button>
            <button onclick="ctrl({si},'rate',0.5)">0.5×</button>
            <button onclick="ctrl({si},'rate',1.0)">1×</button>
            <input type="range" min="0" max="1000" value="0" oninput="scrub({si},this.value)" class="scrub" id="s{si}">
            <span class="time" id="t{si}">0.00s</span>
          </div>
          <div class="grid">{''.join(cards)}</div>
          {img}
        </section>""")
    return f"""<!doctype html><html lang="ru"><head><meta charset="utf-8"><title>{html.escape(title)}</title>
<style>
body{{font-family:system-ui,Segoe UI,sans-serif;background:#0f1319;color:#e6edf3;margin:0;padding:20px}}
h1{{margin:0 0 6px;font-size:22px}} .sub{{color:#9aa4b2;margin-bottom:20px;font-size:14px}}
section{{background:#161b22;border:1px solid #2b323d;border-radius:10px;padding:14px;margin-bottom:22px}}
h2{{margin:0 0 10px;font-size:17px}}
.controls{{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-bottom:10px}}
button{{background:#232a35;color:#e6edf3;border:1px solid #39424f;border-radius:6px;padding:5px 10px;cursor:pointer}}
button:hover{{background:#2d3645}} .scrub{{flex:1;min-width:160px}} .time{{font-variant-numeric:tabular-nums;width:60px;font-size:13px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(360px,1fr));gap:10px}}
.card{{background:#0d1117;border:1px solid #2b323d;border-radius:8px;overflow:hidden}}
.label{{padding:6px 10px;font-weight:600;background:#1c222c;font-size:13px}}
video{{width:100%;display:block;background:#000}}
.meta{{padding:4px 10px;color:#8b949e;font-size:12px}}
.sheet img{{width:100%;border-radius:6px;margin-top:10px;border:1px solid #2b323d}}
</style></head><body>
<h1>{html.escape(title)}</h1><div class="sub">{html.escape(subtitle)}</div>
{''.join(sec_html)}
<script>
const grp = g => [...document.querySelectorAll(`video[data-group="${{g}}"]`)];
function ctrl(g, a, v) {{
  const vs = grp(g); if (!vs.length) return;
  if (a==='toggle') {{ const p = vs[0].paused; vs.forEach(x=>p?x.play():x.pause()); }}
  if (a==='restart') vs.forEach(x=>{{x.currentTime=0;x.play();}});
  if (a==='step') {{ vs.forEach(x=>{{x.pause();x.currentTime=Math.max(0,x.currentTime+v/24);}}); }}
  if (a==='rate') vs.forEach(x=>x.playbackRate=v);
}}
function scrub(g, val) {{
  const vs = grp(g); if (!vs.length || !vs[0].duration) return;
  const t = (val/1000)*vs[0].duration; vs.forEach(x=>x.currentTime=t);
}}
setInterval(()=>{{
  document.querySelectorAll('section').forEach((_,g)=>{{
    const vs = grp(g); if (!vs.length || !vs[0].duration) return;
    const r = vs[0].currentTime/vs[0].duration;
    const s = document.getElementById('s'+g), t = document.getElementById('t'+g);
    if (s) s.value = Math.round(r*1000); if (t) t.textContent = vs[0].currentTime.toFixed(2)+'s';
    vs.slice(1).forEach(x=>{{ if (Math.abs(x.currentTime-vs[0].currentTime)>0.06) x.currentTime=vs[0].currentTime; }});
  }});
}}, 120);
</script></body></html>"""


def fmt(v, nd=2):
    return "—" if v is None else f"{v:.{nd}f}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", required=True, type=Path)
    ap.add_argument("--seed", type=int, default=24124)
    ap.add_argument("--include-chrono", action="store_true", help="Build 6-way Compare_All6.html, grid6_*.mp4, key_all6.json.")
    args = ap.parse_args()
    S = args.session
    rng = random.Random(args.seed)

    use_methods = METHODS + ([("chrono", "D: Tela Chrono")] if args.include_chrono else [])
    use_letters = BLIND_LETTERS + (["V6"] if args.include_chrono else [])
    metrics_root = S / ("metrics_all6" if args.include_chrono else "metrics")
    grid_prefix = "grid6_" if args.include_chrono else "grid_"

    open_sections, blind_sections, key_map = [], [], {}
    md_tables = []

    for set_id, set_title in SETS:
        mdir = metrics_root / set_id
        m = load_json(mdir / "metrics.json")
        if not m:
            continue
        videos = {}
        run_info = {}
        for k, _ in use_methods:
            if k == "baseline":
                p = S / "00_drafts" / f"{set_id}_draft.mp4"
                videos[k] = p
                run_info[k] = {"stages": {"total_s": None}}
            else:
                p = S / "runs" / set_id / k / "final.mp4"
                videos[k] = p
                run_info[k] = load_json(p.parent / "run.json") or {}
        if not all(p.is_file() for p in videos.values()):
            continue

        grid_p = S / f"{grid_prefix}{set_id}.mp4"
        if not grid_p.is_file():
            build_grid(S / "runs" / set_id, videos, grid_p, methods=use_methods)

        def rel(p: Path) -> str:
            return str(p.relative_to(S)).replace("\\", "/")

        open_sections.append({
            "title": set_title,
            "sheet": rel(mdir / "peaks.jpg") if (mdir / "peaks.jpg").is_file() else "",
            "items": [{"label": lbl, "src": rel(videos[k]),
                       "meta": f"lap_mot={fmt(m['methods'][k]['lap_motion'],1)}  ghost={fmt(m['methods'][k]['ghost'],3)}  warp={fmt(m['methods'][k]['warp_err'],2)}  t={fmt(((run_info[k].get('stages') or {}).get('total_s') if (run_info[k].get('stages') or {}).get('total_s') is not None else (run_info[k].get('stages_s') or {}).get('total')),1)}s"}
                      for k, lbl in use_methods],
        })

        perm = [k for k, _ in use_methods]
        rng.shuffle(perm)
        mapping = {use_letters[i]: k for i, k in enumerate(perm)}
        key_map[set_id] = mapping
        blind_sheet = mdir / "peaks_blind.jpg"
        n_cols = len(use_methods)
        if not blind_sheet.is_file() and (mdir / "peaks.jpg").is_file():
            import cv2, numpy as np
            src_img = cv2.imread(str(mdir / "peaks.jpg"))
            if src_img is not None:
                H, W = src_img.shape[:2]
                cw = W // n_cols
                n_rows = max(1, len(m["peaks"]))
                rh = H // n_rows
                order_idx = {k: i for i, (k, _) in enumerate(use_methods)}
                cols = []
                for li, letter in enumerate(use_letters):
                    orig_i = order_idx[mapping[letter]]
                    col = src_img[:, orig_i * cw:(orig_i + 1) * cw].copy()
                    for r_i, pk in enumerate(m["peaks"]):
                        y0 = r_i * rh
                        cv2.rectangle(col, (0, y0), (cw - 1, y0 + 26), (0, 0, 0), -1)
                        cv2.putText(col, f"{letter}  f{pk}", (6, y0 + 19), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)
                    cols.append(col)
                cv2.imwrite(str(blind_sheet), np.concatenate(cols, axis=1), [cv2.IMWRITE_JPEG_QUALITY, 92])

        blind_sections.append({
            "title": set_title,
            "sheet": rel(blind_sheet) if blind_sheet.is_file() else "",
            "items": [{"label": letter, "src": rel(videos[mapping[letter]]), "meta": ""} for letter in use_letters],
        })

        rows = ["| Метод | `lap_motion` ↑ | `lap_fast` ↑ | `ten_motion` ↑ | `lap_static` | `warp_err` | `ghost` ↓ | `flicker_static` ↓ | `psnr_static` ↑ | `ΔE` ↓ | Время, с |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for k, lbl in use_methods:
            mm = m["methods"][k]
            ts = (run_info[k].get("stages") or {}).get("total_s")
            if ts is None:
                ts = (run_info[k].get("stages_s") or {}).get("total")
            rows.append(f"| {lbl} | {fmt(mm['lap_motion'],1)} | {fmt(mm['lap_motion_wfast'],1)} | {fmt(mm['ten_motion'],1)} | {fmt(mm['lap_static'],1)} | {fmt(mm['warp_err'],2)} | {fmt(mm['ghost'],3)} | {fmt(mm['flicker_static'],2)} | {fmt(mm['psnr_static'],2)} | {fmt(mm['dE_full'],2)} | {fmt(ts,1)} |")
        md_tables.append(f"### {set_title}\n\n" + "\n".join(rows) + f"\n\nПиковые кадры движения (по потоку Baseline): `{m['peaks']}` · Сетка: [{grid_prefix}{set_id}.mp4]({grid_prefix}{set_id}.mp4)\n")

    if args.include_chrono:
        (S / "key_all6.json").write_text(json.dumps(key_map, indent=2), encoding="utf-8")
        (S / "Compare_All6.html").write_text(render_sync_html(
            "Сравнение темпорального де-смира для MiniMax-H3 (6 систем, включая Tela Chrono)",
            "Одинаковые входы, 124 кадра, 24 fps, seed=24124, без ComfyUI. Звук из первого видео.",
            open_sections, blind=False), encoding="utf-8")
        (S / "Compare_Blind_All6.html").write_text(render_sync_html(
            "Слепое сравнение темпорального де-смира (V1–V6)",
            "Метки перемешаны независимо для каждого набора. Расшифровка сохранена отдельно в key_all6.json.",
            blind_sections, blind=True), encoding="utf-8")
        (S / "tables_all6.md").write_text("\n\n".join(md_tables), encoding="utf-8")
        print(f"[report] wrote Compare_All6.html, Compare_Blind_All6.html, key_all6.json, tables_all6.md ({len(open_sections)} sets)")
    else:
        (S / "key.json").write_text(json.dumps(key_map, indent=2), encoding="utf-8")
        (S / "Compare.html").write_text(render_sync_html(
            "Сравнение темпорального де-смира для MiniMax-H3 (открытое)",
            "Одинаковые входы, 124 кадра, 24 fps, seed=24124, референсы :max, без ComfyUI. Звук из первого видео.",
            open_sections, blind=False), encoding="utf-8")
        (S / "Compare_Blind.html").write_text(render_sync_html(
            "Слепое сравнение темпорального де-смира (V1–V5)",
            "Метки перемешаны независимо для каждого набора. Расшифровка сохранена отдельно в key.json.",
            blind_sections, blind=True), encoding="utf-8")
        (S / "tables.md").write_text("\n\n".join(md_tables), encoding="utf-8")
        print(f"[report] wrote Compare.html, Compare_Blind.html, key.json, tables.md ({len(open_sections)} sets)")


if __name__ == "__main__":
    main()
