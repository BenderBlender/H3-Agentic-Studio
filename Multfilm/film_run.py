from pathlib import Path
import subprocess as sp, time, os, json, sys, hashlib, shutil, re
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'studio'))
from thermal import ThermalController, temperatures
out=Path(r'V:\Tela_Output\FromTheDeep_Film_01')
prev=Path(r'V:\Tela_Output\FromTheDeep_Previs_01')
tmp=Path(r'V:\Tela_Cache\FromTheDeep_Film_01')
logs=out/'Logs'
dst=out/'Drafts'
python=root/'work/regenerate/python/python.exe'
workflow=root/'tools/h3_regenerate_workflow.py'
def load(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def execute(name,ctrl,channel):
    assert re.fullmatch('S[0-9][0-9](?:_[A-Za-z0-9]+)?',name)
    base=name[:3]
    if not (out/'timing.json').exists() and name=='S05':
        shot=dict(render_frames=120,seed_proposed=582605)
    else:
        shot=next(s for s in load(out/'timing.json')['shots'] if s['id']==base)
    prompt=out/'Prompts'/f'{name}.txt'
    ref=prev/'Frames'/f'{base}.png'
    if (out/'Prompts'/f'{name}.json').exists():
        shot.update(load(out/'Prompts'/f'{name}.json'))
    frames=shot['render_frames']
    assert 96<=frames<=360 and ref.exists() and prompt.exists()
    prefix=dst/name
    if prefix.with_suffix('.regenerate').exists() or (dst/f'{name}_draft.mp4').exists():
        raise FileExistsError(prefix)
    if shutil.disk_usage(dst).free < 20*1024**3:
        raise RuntimeError('Low free space on V')
    cmd=[str(python),'-B','-X','utf8','-u',str(workflow),'--models',r'M:\Models','--bin',str(root/'bin'),'--draft-lora-dir',r'V:\Tela_Models\loras','--draft-only','--prompt-file',str(prompt),'--aspect','16:9','--frames',str(frames),'--seed',str(shot['seed_proposed']),'--ref',str(ref),'--output',str(prefix.with_suffix('.mp4'))]
    env=dict(os.environ,TELA_MODELS=r'V:\Tela_Models',TELA_OUTPUT_DIR=str(dst),TELA_CACHE=str(tmp),TELA_GPU_LIMIT='75',TELA_VRAM_BUDGET='17gb',PYTHONIOENCODING='utf-8',COMFYUI_MODELS='off',TEMP=str(tmp),TMP=str(tmp),TMPDIR=str(tmp),TELA_FLOW_RECORD='0',TELA_FLOW_EMBED_MP4='0',**channel)
    tag=f'{name}_{time.strftime("%Y%m%d_%H%M%S")}'
    log=logs/f'{tag}.log'
    info=logs/f'{tag}.json'
    meta=dict(shot=name,command=cmd,started=time.time(),sha256_prompt=sha(prompt),sha256_ref=sha(ref),sha256_workflow=sha(workflow),gpu_limit=75,vram='17gb',thermal=ctrl.enabled)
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
    req=dict(draft_profile='turbo_8step_dynamic_cfg',draft_steps=8,draft_lora_strength=0.8,draft_spark=False,refine_spark=True,draft_distance_attention=False,refine_distance_attention=False,draft_sigma_refiner=False,draft_vae_encode='fp16',refine_vae_encode='fp16',frames=frames,fps=24,draft_size='1344x768',ic_sampler='hf8',prompt_sha256=meta['sha256_prompt'])
    errs=[k for k,v in req.items() if m.get(k)!=v]
    if m['references'][0]['sha256']!=sha(ref) or sha(bundle/'draft.safetensors')!=m['latent_sha256']:errs.append('hash')
    if not (dst/f'{name}_draft.mp4').is_file():errs.append('preview_missing')
    meta.update(errors=errs,verified=not errs)
    record()
    print(name,meta['seconds'],meta['perf'][-2:],errs,flush=True)
    if errs:raise RuntimeError(errs)
if __name__=='__main__':
    enabled=load(root/'studio_config.json').get('gpu_auto_thermal',True)
    ctrl=ThermalController(lambda:temperatures(shutil.which('nvidia-smi')))
    ctrl.start(enabled)
    try:
        channel=ctrl.connect(0,tmp)
        if not channel:raise RuntimeError('No thermal channel')
        for name in sys.argv[1:]:
            if (out/'PAUSE').exists():break
            execute(name,ctrl,channel)
    finally:ctrl.close()
