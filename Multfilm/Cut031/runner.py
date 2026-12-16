from pathlib import Path
import guard
import subprocess as sp, time, os, json, sys, hashlib, shutil, re
root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root/'studio'))
from thermal import ThermalController, temperatures
out=Path(r'V:\Tela_Output\FromTheDeep_Film_03')
tmp=Path(r'V:\Tela_Cache\FromTheDeep_Film_03')
logs=out/'Logs'
dst=out/'Drafts'
python=root/'work/regenerate/python/python.exe'
workflow=root/'tools/h3_regenerate_workflow.py'
def load(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def inputs(name):
    assert re.fullmatch('P[0-9][0-9](?:_[A-Za-z0-9]+)?',name)
    v=load(out/'Takes.json')
    assert v['mode']=='draft_only' and not v['draft']['spark'] and v['refine']['spark']
    assert not v['draft']['distance_attention'] and not v['refine']['distance_attention']
    shot=next(s for s in v['shots'] if s['id']==name[:3]).copy()
    if name!=name[:3]:
        shot.update(load(out/'Prompts'/f'{name}.json'))
    assert shot['id']==name
    prompt=out/shot['prompt']
    refs=[out/p for p in shot['refs']]
    assert sha(prompt)==shot['prompt_sha256']
    assert [sha(p) for p in refs]==shot['ref_sha256']
    assert 1<=len(refs)<=9 and shot['render_frames']==96
    assert all('<Picture '+str(i+1)+'>' in prompt.read_text('utf8') for i in range(len(refs)))
    return shot,prompt,refs
def execute(name,ctrl,channel):
    shot,prompt,refs=inputs(name)
    frames=shot['render_frames']
    if guard.clock()<guard.not_before:raise RuntimeError('Not scheduled to start yet')
    prefix=dst/name
    if prefix.with_suffix('.regenerate').exists() or (dst/f'{name}_draft.mp4').exists():
        raise FileExistsError(prefix)
    if shutil.disk_usage(dst).free < 20*1024**3:
        raise RuntimeError('Low free space on V')
    cmd=[str(python),'-B','-X','utf8','-u',str(workflow),'--models',r'M:\Models','--bin',str(root/'bin'),'--draft-lora-dir',r'V:\Tela_Models\loras','--draft-only','--prompt-file',str(prompt),'--aspect','16:9','--frames',str(frames),'--seed',str(shot['seed_proposed']),*[arg for r in refs for arg in ('--ref',str(r))],'--output',str(prefix.with_suffix('.mp4'))]
    env=dict(os.environ,TELA_MODELS=r'V:\Tela_Models',TELA_OUTPUT_DIR=str(dst),TELA_CACHE=str(tmp),TELA_GPU_LIMIT='75',TELA_VRAM_BUDGET='17gb',PYTHONIOENCODING='utf-8',COMFYUI_MODELS='off',TEMP=str(tmp),TMP=str(tmp),TMPDIR=str(tmp),TELA_FLOW_RECORD='0',TELA_FLOW_EMBED_MP4='0',**channel)
    tag=f'{name}_{time.strftime("%Y%m%d_%H%M%S")}'
    log=logs/f'{tag}.log'
    info=logs/f'{tag}.json'
    meta=dict(shot=name,command=cmd,started=time.time(),sha256_prompt=sha(prompt),sha256_refs=[sha(p) for p in refs],sha256_workflow=sha(workflow),gpu_limit=75,vram='17gb',thermal=ctrl.enabled)
    def record():
        info.write_text(json.dumps(meta,indent=2,ensure_ascii=False),encoding='utf-8')
    with log.open('xb') as f,(logs/(tag+'_thermal.jsonl')).open('x') as t:
        pr=sp.Popen(cmd,stdout=f,stderr=sp.STDOUT,cwd=root,env=env)
        meta.update(pid=pr.pid,status='running');record()
        print(name,'PID',pr.pid,log,time.ctime(),flush=True)
        while pr.poll() is None:
            print(json.dumps(dict(time=time.time(),**ctrl.snapshot(0,75))),file=t,flush=True)
            try: pr.wait(timeout=3)
            except sp.TimeoutExpired: pass
    txt=log.read_text(encoding='utf8',errors='replace')
    meta.update(status=pr.returncode,seconds=round(time.time()-meta['started'],1),perf=[s for s in txt.splitlines() if '[tela:perf' in s])
    record()
    if pr.returncode:
        print(txt[-2600:],flush=True)
        raise SystemExit(1)
    bundle=prefix.with_suffix('.regenerate')
    m=load(bundle/'workflow.json')
    req=dict(draft_seed=shot['seed_proposed'],draft_dynamic_cfg=True,draft_cfg_base=1.1,draft_cfg_schedule='0.9 1.1 3.0 0.0',cfg=1,refine_steps=8,draft_profile='turbo_8step_dynamic_cfg',draft_steps=8,draft_lora_strength=0.8,draft_spark=False,refine_spark=True,draft_distance_attention=False,refine_distance_attention=False,draft_sigma_refiner=False,draft_vae_encode='fp16',refine_vae_encode='fp16',frames=frames,fps=24,draft_size='1344x768',ic_sampler='hf8',prompt_sha256=meta['sha256_prompt'])
    errs=[k for k,v in req.items() if m.get(k)!=v]
    if [r['sha256'] for r in m['references']]!=meta['sha256_refs'] or sha(bundle/'draft.safetensors')!=m['latent_sha256']:errs.append('hash')
    if not (dst/f'{name}_draft.mp4').is_file():errs.append('preview_missing')
    meta.update(errors=errs,verified=not errs)
    record()
    print(name,meta['seconds'],meta['perf'][-2:],errs,flush=True)
    if errs:raise RuntimeError(errs)
def board(name):
    src=dst/f'{name}_draft.mp4'
    folder=out/'Review'/'Takes'
    folder.mkdir(parents=True,exist_ok=True)
    meta=json.loads(sp.check_output([str(root/'bin/ffprobe.exe'),'-v','error','-select_streams','v','-show_entries','stream=nb_frames,width,height,avg_frame_rate','-of','json',str(src)]))['streams'][0]
    if meta.get('nb_frames')!='96' or meta.get('avg_frame_rate')!='24/1' or meta['width']!=1344 or meta['height']!=768:raise RuntimeError(meta)
    sp.run([str(root/'bin/ffmpeg.exe'),'-v','error','-nostdin','-y','-i',str(src),'-an','-vf',"select='not(mod(n,4))',crop=1344:756,scale=264:148,tile=4x6:padding=3:margin=3",'-q:v','2','-frames:v','1',str(folder/f'{name}.jpg')],check=True)
def run(names):
    logs.mkdir(exist_ok=True);dst.mkdir(exist_ok=True)
    def status(state,name):
        (logs/'queue.json').write_text(json.dumps(dict(state=state,current=name,order=names,completed=[s for s in names if (dst/f'{s}_draft.mp4').is_file()],updated=time.strftime('%Y-%m-%d %H:%M:%S')),indent=2),encoding='utf8')
    for n in names:inputs(n)
    enabled=load(root/'studio_config.json').get('gpu_auto_thermal',True)
    for name in names:
        if (out/'PAUSE').exists():status('paused',name);return
        records=sorted(logs.glob(name+'_2*.json'))
        last=load(records[-1]) if records else {}
        if last.get('status')=='running':raise RuntimeError('Pending check for '+name)
        if last.get('verified'):
            assert last['sha256_prompt']==inputs(name)[0]['prompt_sha256']
            assert [sha(r) for r in inputs(name)[2]]==last['sha256_refs']
            if not (out/'Review'/'Takes'/f'{name}.jpg').exists():board(name)
            continue
        if not guard.clear_to_start(name,status):return
        status('rendering',name)
        ctrl=ThermalController(lambda:temperatures(shutil.which('nvidia-smi')))
        ctrl.start(enabled)
        try:
            channel=ctrl.connect(0,tmp)
            if not channel:raise RuntimeError('No thermal channel')
            execute(name,ctrl,channel)
            status('review',name)
            board(name)
        except BaseException:
            status('stopped',name);raise
        finally:ctrl.close()
    status('verified',None)
if __name__=='__main__':
    order=['P19','P05','P06','P07','P09','P10','P04','P01','P02','P03','P08','P11','P12','P13','P14','P15','P16','P17','P18']
    if sys.argv[1:]==['--validate']:
        assert sorted(order)==[s['id'] for s in load(out/'Takes.json')['shots']]
        assert workflow.is_file() and python.is_file() and tmp.is_dir()
        r=[inputs(n) for n in order]
        print('Inputs verified',len(r),'references',sum(len(x[2]) for x in r),'thermal',load(root/'studio_config.json').get('gpu_auto_thermal',True),'free GiB',shutil.disk_usage(out).free//(1024**3))
    elif len(sys.argv)>1:
        with guard.exclusive():run(order if sys.argv[1:]==['--all'] else sys.argv[1:])
    else:print('Supply --validate or an explicit take selection.')
