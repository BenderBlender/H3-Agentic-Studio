from pathlib import Path
import time, hashlib, psutil, json, mmap
job=Path(r'V:\Tela_Output\FromTheDeep_Film_01')
root=Path(r'M:\Models')
sources=['text_encoders/H3/qwen3vl_32b_minimax_h3_int8_convrot.safetensors','diffusion_models/H3/minimax_h3_fl2va_pruned_int8_convrot.safetensors','loras/H3/Minimax-h3-Turbo/minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors']
def read_weights():
    buf=bytearray(8*1024*1024)
    info={}
    for rel in sources:
        f=root/rel
        if psutil.virtual_memory().available < 48*1024**3 or (job/'PAUSE').exists():break
        t=time.monotonic()
        digest=hashlib.sha256()
        print('begin',f.name,time.ctime(),flush=True)
        with f.open('rb',buffering=0) as src:
            block=0
            while (n:=src.readinto(buf)):
                digest.update(memoryview(buf)[:n])
                block+=1
                if block%512==0:
                    if psutil.virtual_memory().available<36*1024**3 or (job/'PAUSE').exists():return
                    print(f.name,block//128,'GiB',round(time.monotonic()-t,2),flush=True)
            with mmap.mmap(src.fileno(),0,access=mmap.ACCESS_READ) as view:
                start=len(view)//2
                tick=time.perf_counter()
                dest=view[start:start+1048576]
                ms=(time.perf_counter()-tick)*1000
        info[rel]=dict(sha256=digest.hexdigest(),seconds=round(time.monotonic()-t,2),read_probe_ms=round(ms,4))
        print(info[rel],flush=True)
        (job/'Logs'/'weight_read.json').write_text(json.dumps(info,indent=2),encoding='utf-8')
if __name__=='__main__':
    first=job/'Logs'/'S05_20261214_193004.log'
    while 'dit_stream' not in first.read_text(encoding='utf8',errors='replace'):
        state=json.loads(first.with_suffix('.json').read_text(encoding='utf8'))['status']
        if state!='running' or (job/'PAUSE').exists():break
        time.sleep(8)
    if not (job/'PAUSE').exists():read_weights()
