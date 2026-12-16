from picture import *
from collections import Counter
import re
def cached(path):return json.loads(read(path))
big=dst/'FromTheDeep_032_2K.mp4'
small=dst/'FromTheDeep_032.mp4'
def results():
    q=[cached(rev/x) for x in ('Verification.json','Verification_2K.json')]
    takes=[]
    for p in sorted((dst/'Logs').glob('*_2*.json')):
        meta=cached(p)
        if not meta.get('verified'):continue
        method=p.stem.split('_')[-3] if not p.stem.startswith('S17_2026') else 'IC'
        path_out=Path(meta['command'][-1])
        assert sha(path_out)==meta['sha256']
        if method!='IC':assert sha(Path(meta['command'][6]))==meta['source_sha256']
        takes.append(dict(source=path_out.stem,method=method,elapsed=meta['seconds'],dim=meta['probe'],thermal=meta['thermal'],perf=meta['perf'],sha256=meta['sha256']))
    assert Counter(x['method'] for x in takes)==dict(IC=1,R4=38,R2=2,Seed=2),Counter(x['method'] for x in takes)
    assert all(x['thermal'] and x['perf'] for x in takes)
    for k in ['S17','Proof3']:
        entries=[cached(next((dst/'Logs').glob(k+'_'+m+'_2*.json'))) for m in ('R4','R2','Seed')]
        assert len({v['source_sha256'] for v in entries})==1
    logs=[json.loads(l) for l in read(o/'Logs/resources.jsonl').splitlines() if l.strip()]
    for t in takes:
        name=t['source'] if t['method']!='IC' else '2K_S17'
        startcheck=[x for x in logs if x['take']==name]
        assert len(startcheck)>=5 and all(x['wait']==[] for x in startcheck[-5:])
        t['min_free_mib']=min(v['free_mib'] for v in startcheck[-5:])
    save(rev/'Takes.json',takes)
    e1=cached(rev/'FromTheDeep_032_edl.json')['segments']
    e2=cached(rev/'FromTheDeep_032_2K_edl.json')['segments']
    assert len(e1)==len(e2)==64
    assert q[0]['sound']==q[1]['sound']
    assert all(x['subtitles_equal'] and x['measured_frames']==1665 for x in q)
    assert sum(x['count'] for x in e1 if x['method']=='R4')==919
    assert all(x['method']=='R4' for x in e2)
    assert len({x['key'] for x in e2})==38
    for x,y in zip(e1,e2):
        assert x['id']==y['id'] and x['start']==y['start']
        if x['method']=='R4':assert x['indices']==y['indices'] and x['rectangles']==y['rectangles']
    n=len(cached(sound/'Cues.json'))
    assert n==189
    with (rev/'Edit.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f,delimiter=';')
        writer.writerow(['План','Начало','До','Кадров','Действие','Исходник','1344 × 756','2560 × 1440','Увеличение до','Первый кадр исходника','Последний кадр исходника'])
        for x,y,z in zip(rows,e1,e2):
            writer.writerow([y['id'],y['at'],y['end'],y['count'],x['title'],y['key'],'RelayVSR ×4' if y['method']=='R4' else '03.1','RelayVSR ×4',round(max(1/r[2] for r in z['rectangles']),3),z['indices'][0],z['indices'][-1]])
    print(len(takes),'jobs. Tests and source hashes OK',len(e1),len(e2))
    report=read(work/'report.md').replace('@@V1@@',str(round(small.stat().st_size/1e6))).replace('@@V2@@',str(round(big.stat().st_size/1e6)))
    (rev/'QC.md').write_text(report,encoding='utf8')
    for fn in re.findall(r'\]\(([^)]+)\)',report):
        assert (rev/fn).is_file(),fn
    for fn in re.findall(r'(?:href|src)="([^"]+)"',read(dst/'Watch.html')):
        assert (dst/fn).is_file(),fn
    print('Verified links')
if __name__=='__main__':results()