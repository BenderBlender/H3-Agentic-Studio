"""Replay selected original H3 bundles into a fresh directory with normal Studio thermal pacing."""
from pathlib import Path
import os,sys,time,shutil,subprocess as sp,json,re,hashlib
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent/'Cut031'))
import guard
from runner import ThermalController,temperatures,load,sha,root,python,tmp,out
dst=out/'Cut032'
logs=dst/'Logs'
video=dst/'2K'
old=out.with_name('FromTheDeep_Film_01')
script=root/'tools/open_h3_regenerate.py'
def bundle(n):
    assert re.fullmatch('S[0-9]{2}|P04',n)
    base=(old if n[0]=='S' else out)/'Drafts'
    b=base/(n+'.regenerate')
    m=load(b/'workflow.json')
    checks=dict(draft_profile='turbo_8step_dynamic_cfg',draft_size='1344x768',fps=24,draft_steps=8,draft_dynamic_cfg=True,draft_cfg_base=1.1,draft_cfg_schedule='0.9 1.1 3.0 0.0',draft_lora_strength=0.8,draft_spark=False,draft_distance_attention=False,draft_sigma_refiner=False,draft_window_frames=0,draft_vae_encode='fp16',refine_spark=True,refine_distance_attention=False,refine_steps=8,refine_vae_encode='fp16',start_sigma=1.0,cfg=1,ic_sampler='hf8',output_size='2560x1440')
    for k,v in checks.items(): assert m.get(k)==v,(n,k,m.get(k))
    p=b/'inputs/prompt.txt'
    refs=[b/'inputs'/r['file'] for r in m['references']]
    assert sha(p)==m['prompt_sha256']
    assert sha(b/'draft.safetensors')==m['latent_sha256']
    assert sha(b/'draft.mp4')==sha(base/(n+'_draft.mp4'))
    assert [sha(r) for r in refs]==[r['sha256'] for r in m['references']]
    assert all('<Picture '+str(i+1)+'>' in p.read_text('utf8') for i in range(len(refs)))
    return m,b,p,refs
def probe(p):
    return json.loads(sp.check_output([str(root/'bin/ffprobe.exe'),'-v','error','-select_streams','v','-show_entries','stream=width,height,avg_frame_rate,nb_frames','-of','json',str(p)]))['streams'][0]
def dump(p,obj):
    temp=p.with_suffix('.tmp')
    temp.write_text(json.dumps(obj,indent=2,ensure_ascii=False),encoding='utf8')
    temp.replace(p)
def check(n,m,d):
    meta=probe(d)
    assert (meta['width'],meta['height'],meta['avg_frame_rate'],int(meta['nb_frames']))==(2560,1440,'24/1',m['frames']),meta
    ff=str(root/'bin/ffmpeg.exe')
    sp.run([ff,'-v','error','-nostdin','-xerror','-i',str(d),'-an','-f','null','-'],check=True)
    sp.run([ff,'-v','error','-nostdin','-y','-i',str(d),'-an','-vf',f"select='not(mod(n,{m['frames']//24}))',scale=320:180,tile=4x6:padding=2:margin=2",'-frames:v','1','-q:v','2',str(dst/f'Review/{n}_phases.jpg')],check=True)
    return meta
def render(n,ctrl):
    m,b,p,refs=bundle(n)
    d=video/(n+'.mp4')
    if d.exists():raise FileExistsError(d)
    cmd=[str(python),'-B','-X','utf8','-u',str(script),'--input',str(b/'draft.mp4'),'--latent',str(b/'draft.safetensors'),'--prompt-file',str(p),*[arg for r in refs for arg in ('--ref',str(r))],'--models',r'M:\Models','--bin',str(root/'bin'),'--size',m['output_size'],'--window-frames',str(m['refine_window_frames']),'--seed',str(m['refine_seed']),'--ic-sampler',m['ic_sampler'],'--output',str(d)]
    channel=ctrl.connect(0,tmp)
    assert channel
    env=dict(os.environ,TELA_MODELS=r'V:\Tela_Models',TELA_OUTPUT_DIR=str(video),TELA_CACHE=str(tmp),TELA_GPU_LIMIT='75',TELA_VRAM_BUDGET='17gb',PYTHONIOENCODING='utf-8',COMFYUI_MODELS='off',TEMP=str(tmp),TMP=str(tmp),TMPDIR=str(tmp),TELA_FLOW_RECORD='0',TELA_FLOW_EMBED_MP4='0',**channel)
    stamp=n+'_'+time.strftime('%Y%m%d_%H%M%S')
    log=logs/(stamp+'.log')
    info=logs/(stamp+'.json')
    meta=dict(name=n,command=cmd,started=time.time(),thermal=ctrl.enabled,script=sha(script),manifest=sha(b/'workflow.json'),latent=m['latent_sha256'],input_sha256=sha(b/'draft.mp4'),draft_spark=False,refine_spark=True,refine_cfg=1)
    with log.open('xb') as f,(logs/(stamp+'_thermal.jsonl')).open('x') as thermal:
        pr=sp.Popen(cmd,stdout=f,stderr=sp.STDOUT,cwd=root,env=env)
        meta.update(status='render',pid=pr.pid);dump(info,meta)
        print(n,'PID',pr.pid,log,time.ctime(),flush=True)
        while pr.poll() is None:
            print(json.dumps(dict(time=time.time(),**ctrl.snapshot(0,75))),file=thermal,flush=True)
            try: pr.wait(timeout=4)
            except sp.TimeoutExpired: pass
    txt=log.read_text(encoding='utf8',errors='replace')
    meta.update(status=pr.returncode,seconds=round(time.time()-meta['started'],1),perf=[s for s in txt.splitlines() if '[tela:perf' in s])
    dump(info,meta)
    if pr.returncode:print(txt[-2800:]);raise RuntimeError(n+' failed')
    meta.update(probe=check(n,m,d),sha256=sha(d),verified=True)
    dump(info,meta)
    print(n,meta['seconds'],meta['perf'][-3:],flush=True)
def run(names):
    def status(state,n):
        dump(logs/'queue.json',dict(updated=guard.clock().isoformat(timespec='seconds'),state=state,current=n,order=names,completed=[k for k in names if (video/(k+'.mp4')).exists()]))
    for n in names:
        m,*_=bundle(n)
        if (video/(n+'.mp4')).exists():
            last=load(sorted(logs.glob(n+'_*.json'))[-1])
            assert last['verified'] and last['sha256']==sha(video/(n+'.mp4'))
            continue
        if not guard.clear_to_start('2K_'+n,status):return
        status('refining',n)
        ctrl=ThermalController(lambda:temperatures(shutil.which('nvidia-smi')))
        ctrl.start(load(root/'studio_config.json').get('gpu_auto_thermal',True))
        try:render(n,ctrl)
        except BaseException:status('stopped',n);raise
        finally:ctrl.close()
    status('verified',None)
if __name__=='__main__':
    if sys.argv[1]=='--check':
        for n in sys.argv[2:]:
            m,b,p,refs=bundle(n)
            print(n,m['frames'],len(refs),'verified')
    else:
        with guard.exclusive():run(sys.argv[1:])