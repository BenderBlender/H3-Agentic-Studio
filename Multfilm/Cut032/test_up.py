from refine import *
tests=dst/'Upscale'
tests.mkdir(exist_ok=True)
relay=root/'tools/relay_video.py'
def still(key):
    original=out/'Frames'/(key+'.png')
    dest=tests/(key+'.mp4')
    if not dest.exists():
        sp.run([str(root/'bin/ffmpeg.exe'),'-v','error','-nostdin','-loop','1','-framerate','24','-i',str(original),'-frames:v','12','-vf','pad=832:480:8:10,fillborders=left=8:right=8:top=10:bottom=10:mode=mirror','-pix_fmt','yuv420p','-c:v','libx264','-crf','0','-threads','3',str(dest)],check=True)
    return dest
def source(n):
    if n.startswith('Proof'):return still(n)
    return (old if n.startswith('S') else out)/'Drafts'/(n+'_draft.mp4')
def run_test(n,method):
    inp=source(n)
    scale=4 if method=='R4' else 2
    model='SeedVR2' if method=='Seed' else 'RelayVSR'
    name=n+'_'+method
    result=tests/(name+'.mp4')
    if result.exists():
        assert load(sorted(logs.glob(name+'_*.json'))[-1])['sha256']==sha(result)
        return
    src=probe(inp)
    cmd=[sys.executable,'-B','-X','utf8','-u',str(relay),str(inp),'--model',model,'--scale',str(scale),'--limit','75','--cache',str(tmp),'-o',str(result)]
    stamp=name+'_'+time.strftime('%Y%m%d_%H%M%S')
    log=logs/(stamp+'.log')
    info=logs/(stamp+'.json')
    env=dict(os.environ,TELA_MODELS=r'V:\Tela_Models',TELA_OUTPUT_DIR=str(tests),TELA_CACHE=str(tmp),PYTHONIOENCODING='utf-8',COMFYUI_MODELS='off',TEMP=str(tmp),TMP=str(tmp),TMPDIR=str(tmp),TELA_FLOW_RECORD='0',TELA_FLOW_EMBED_MP4='0')
    if not guard.clear_to_start(name,lambda s,n:dump(logs/'upsample.json',dict(state=s,current=n))):raise RuntimeError('paused by user')
    dump(logs/'upsample.json',dict(state='rendering',current=name))
    start=time.time()
    meta=dict(started=start,source=src,command=cmd,source_sha256=sha(inp),gpu_limit=75,thermal=load(root/'studio_config.json').get('gpu_auto_thermal',True))
    with log.open('xb') as f:
        pr=sp.Popen(cmd,stdout=f,stderr=sp.STDOUT,cwd=root,env=env)
        meta.update(status='render',pid=pr.pid);dump(info,meta)
        print(name,'PID',pr.pid,log,time.ctime(),flush=True)
        pr.wait()
    txt=log.read_text(encoding='utf8',errors='replace')
    meta.update(status=pr.returncode,seconds=round(time.time()-start,1),perf=[s for s in txt.splitlines() if '[tela:perf' in s])
    dump(info,meta)
    if pr.returncode:print(txt[-2200:]);raise RuntimeError('failed '+name)
    vid=probe(result)
    assert vid==dict(src,width=src['width']*scale,height=src['height']*scale),vid
    sp.run([str(root/'bin/ffmpeg.exe'),'-v','error','-nostdin','-xerror','-i',str(result),'-an','-f','null','-'],check=True)
    meta.update(probe=vid,sha256=sha(result),verified=True);dump(info,meta)
    print(name,meta['seconds'],vid,flush=True)
def main(args):
    if args==['--prepare']:
        for key in ('Proof2','Proof3','Proof4'):print(still(key),probe(still(key)))
        return
    with guard.exclusive():
        failures=[]
        for pair in args:
            n,method=pair.split('/')
            assert re.fullmatch('S[0-9]{2}|P[0-9]{2}(?:_B)?|Proof[234]',n) and method in ('R2','R4','Seed')
            try:run_test(n,method)
            except (RuntimeError,AssertionError,sp.CalledProcessError) as e:
                if (out/'PAUSE').exists():raise
                failures.append((n,method,str(e)));print('CHECK',failures[-1],flush=True)
        dump(logs/'upsample.json',dict(state='verified' if not failures else 'review',tasks=args,failures=failures))
if __name__=='__main__':main(sys.argv[1:])