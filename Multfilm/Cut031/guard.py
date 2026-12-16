"""Read-only preflight. Wait for a quiet GPU and a clear Studio queue before every native take."""
from pathlib import Path
from datetime import datetime
import os,time,sys,json,subprocess,contextlib,shutil,msvcrt,psutil,http.client
import tempfile
out=Path(r'V:\Tela_Output\FromTheDeep_Film_03')
tmp=Path(r'V:\Tela_Cache\FromTheDeep_Film_03')
log=out/'Logs'
not_before=datetime.fromisoformat("2026-12-15T04:51:00+03:00")
for k in ['TEMP','TMP','TMPDIR']:os.environ[k]=str(tmp)
tempfile.tempdir=str(tmp)
def clock():return datetime.now().astimezone()
def check_dirs():
    for folder in (out,tmp):
        if not folder.is_dir() or folder.resolve().drive.upper()!='V:':raise RuntimeError(str(folder))
        with tempfile.NamedTemporaryFile(dir=folder,prefix="tela-probe-") as f:
            f.write(b'OK');f.flush();f.seek(0)
            assert f.read()==b'OK'
def report(data):
    with (log/'resources.jsonl').open('a',encoding='utf8') as f:f.write(json.dumps(data,ensure_ascii=False)+'\n')
def studio_queue(port):
    conn=http.client.HTTPConnection('127.0.0.1',port,timeout=3)
    try:
        conn.request('GET','/api/queue')
        response=conn.getresponse()
        if response.status!=200:raise RuntimeError('Studio HTTP '+str(response.status))
        data=json.loads(response.read())
        return dict(port=port,active=bool(data['active']),system_busy=bool(data['system_busy']),pending=int(data["pending_count"]),paused=bool(data["paused"]))
    finally:conn.close()
def other_jobs():
    jobs=[];studio=set()
    for p in psutil.process_iter(['pid','name']):
        if p.pid==os.getpid():continue
        name=(p.info['name'] or '').lower()
        if name.startswith(('tela.exe','tela_','tela_ic','tela_h3','h3_draft','tela_worker','tela-render','tela_cli','tela-swap','h3_worker')):
            jobs.append([p.pid,name])
        if not name.startswith(('python','uvicorn')):continue
        try:args=' '.join(p.cmdline()[1:]).lower().replace('/','\\')
        except (psutil.NoSuchProcess,psutil.AccessDenied):continue
        if any(t in args for t in ['run_tela.py','studio.app','studio\\app.py','studio\\__main__.py']):
            studio.add(p.pid)
        elif any(t in args for t in ['tela_flow run','tela_flow batch','tela_flow render','tela_thermal.exe','h3_regenerate_workflow.py','open_h3_regenerate.py','h3_regenerate_tiles.py','film_batch.py','film_run.py','tela_batch.py','tela_render.py','_draft_worker.py']):
            jobs.append([p.pid,'other Tela job'])
    q=[]
    if studio:
        ports={c.laddr.port for c in psutil.net_connections(kind='tcp') if c.status=='LISTEN' and c.pid in studio and c.laddr.ip in ('127.0.0.1','0.0.0.0')}
        if not ports:raise RuntimeError('Studio is starting or its queue cannot be inspected yet')
        for port in sorted(ports):q.append(studio_queue(port))
    return jobs,q
def nvidia(query,fields):
    return subprocess.check_output(['nvidia-smi','-i','0','--query-'+query+'='+fields,'--format=csv,noheader,nounits'],timeout=10,text=True,errors='replace').strip()
def gpu_python():
    result=[]
    for ln in nvidia('compute-apps','pid,process_name').splitlines():
        pid,sep,name=ln.partition(',')
        if not sep or not pid.strip().isdigit():continue
        exe=Path(name.strip()).name.lower()
        if exe.startswith(('python','tela.exe','tela_','tela_ic','h3_draft','tela_worker','tela_cli','tela_h3','comfyui','ollama_llama_server','llama-server','blender','nvenc','torchrun')):
            result.append([int(pid),exe])
    return result
def reasons(s):
    r=[]
    if s.get('workers') or s.get('gpu_jobs'):r.append('other worker')
    if any(q['active'] or q['system_busy'] or (q['pending'] and not q['paused']) for q in s['studio']):r.append('Studio active or queued')
    if s['busy']>15:r.append('GPU utilization')
    if s['free_mib']<18432:r.append('VRAM')
    if s['temp_c']>=79:r.append('GPU temperature')
    if s['ram_gib']<36:r.append('RAM')
    if s['disk_gib']<24:r.append('disk space')
    return r
def sample(name):
    s=dict(at=clock().isoformat(timespec='seconds'),take=name)
    try:
        busy,free,temp=map(int,nvidia('gpu','utilization.gpu,memory.free,temperature.gpu').split(','))
        jobs,q=other_jobs()
        s.update(busy=busy,free_mib=free,temp_c=temp,workers=jobs,studio=q,gpu_jobs=gpu_python(),ram_gib=round(psutil.virtual_memory().available/2**30,1),disk_gib=shutil.disk_usage(out).free//2**30)
        s['wait']=reasons(s)
    except Exception as exc:
        s['wait']=['Preflight uncertainty: '+str(exc)]
    if clock()<not_before:s['wait'].append('scheduled for '+not_before.isoformat())
    report(s)
    return s
@contextlib.contextmanager
def exclusive():
    with (log/'worker.lock').open('a+b') as f:
        f.seek(0)
        try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError as exc:raise RuntimeError("Another FromTheDeep worker is running") from exc
        try:yield
        finally:f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
def clear_to_start(name,update):
    count=0;printed=None;watch=time.monotonic()
    while True:
        if (out/'PAUSE').exists():update('paused',name);return False
        state=sample(name);issues=state['wait']
        if issues!=printed:
            print(name, state,flush=True)
            update('waiting' if issues else 'checking',name)
            printed=issues
        if issues:
            count=0
            if 'disk space' in issues:raise RuntimeError("Insufficient free space on V:")
            if time.monotonic()-watch>10800:raise RuntimeError("Still busy after 3 h. Review the most recent resource samples.")
            time.sleep(45)
        else:
            count+=1
            if count==5:
                check_dirs()
                return True
            time.sleep(8)
if __name__=='__main__':
    check_dirs()
    with exclusive():print(json.dumps(sample("preflight"),indent=2))
