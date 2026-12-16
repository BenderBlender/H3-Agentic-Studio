"""Package a narrated storyboard as one offline HTML file, with no render or network."""
from pathlib import Path
import argparse, base64, json, math, re, shutil, subprocess

def check(ok, message):
    if not ok:
        raise ValueError(message)

def read_srt(text):
    def seconds(s):
        h,m,n,ms=map(int,re.split(r'[:,.]',s))
        return h*3600+m*60+n+ms/1000
    cues=[]
    for block in re.split(r'\n\s*\n',text.strip().replace('\r','')):
        number,timing,*lines=block.splitlines()
        start,end=map(seconds,timing.split('-->'))
        check(number.isdigit() and lines and start>=(cues[-1]['end'] if cues else 0) and start<end, "Check subtitles near "+number)
        cues.append(dict(start=start,end=end,text=' '.join(lines)))
    return cues

def build(plan):
    home=plan.resolve().parent
    d=json.loads(plan.read_text('utf-8-sig'))
    check(re.fullmatch(r'[a-zA-Z0-9_.-]{1,80}',d['project']),"Use a unique project ID and version")
    fps=d['fps']
    check(isinstance(fps,(float,int)) and math.isfinite(fps) and 0<fps<=120,"FPS")
    check(d['shots'] and d['title'].strip(),"Title and shots required")
    def local(key):
        p=(home/key).resolve(strict=True)
        check(p.is_relative_to(home) and p.is_file(),f"Asset outside project: {key}")
        return p
    def text(name):
        path=local(name)
        check(path.suffix.lower() in {'.md','.txt','.srt'},str(path))
        return path.read_text('utf-8-sig')
    def embed(path,mime):
        check(path.stat().st_size>0,str(path))
        return 'data:'+mime+';base64,'+base64.b64encode(path.read_bytes()).decode()
    pictures={}
    def picture(name):
        p=local(name)
        mime={'.jpg':'image/jpeg','.jpeg':'image/jpeg','.png':'image/png','.webp':'image/webp'}.get(p.suffix.lower())
        check(mime,str(p))
        if name not in pictures:pictures[name]=embed(p,mime)
    cursor=0
    ids=set()
    for shot in d['shots']:
        key=shot['id']
        check(re.fullmatch(r'[a-zA-Z0-9_-]+',key) and key not in ids, f"Invalid or duplicate ID {key}")
        ids.add(key)
        start,end=shot['start'],shot['end']
        check(type(start) is int and type(end) is int and start==cursor and start<end and end-start<=15*fps,f"Check cut {key} at {cursor}")
        for field in ('title','who','line','camera','action','check'):
            check(isinstance(shot.get(field),str) and shot[field].strip(),key+' needs '+field)
        picture(shot['image'])
        last=start
        for pose in shot.get('poses',[]):
            check(type(pose['frame']) is int and last<pose['frame']<end,f"Pose order in {key}")
            picture(pose['image'])
            last=pose['frame']
        if shot.get('prompt_file'):shot['prompt']=text(shot['prompt_file'])
        check(shot.get('prompt','').strip() or shot.get('edit','').strip(),f"{key} needs a prompt or an editing note")
        refs=shot.get('refs',[])
        check(isinstance(refs,list) and all(isinstance(x,str) for x in refs),key+' refs')
        for img in shot.get('gallery',[]):picture(img)
        if 'render_frames' in shot:
            check(type(shot['render_frames']) is int and 0<shot['render_frames']<=fps*15,key+' take duration')
        cursor=end
    audio=local(d['audio'])
    mime={'.mp3':'audio/mpeg','.wav':'audio/wav','.m4a':'audio/mp4'}.get(audio.suffix.lower())
    check(mime,"Use MP3, WAV or AAC in M4A")
    binary=Path(__file__).resolve().parents[3]/'bin'/'ffprobe.exe'
    tool=str(binary) if binary.is_file() else shutil.which('ffprobe')
    check(tool,'ffprobe required')
    probe=json.loads(subprocess.check_output([tool,'-v','error','-select_streams','a:0','-show_entries','stream=codec_name:format=duration,start_time','-of','json',str(audio)]))
    check(probe.get('streams'),"No audio track")
    fmt=probe['format']
    runtime=float(fmt['duration'])-max(float(fmt.get('start_time',0)),0)
    check(abs(runtime-cursor/fps)<=1/fps+.035, f"Audio {runtime:.4f} s, timeline {cursor/fps:.4f} s. Check zero and tail")
    d['cues']=read_srt(text(d['srt'])) if d.get('srt') else []
    check(not d['cues'] or d['cues'][-1]['end']<=cursor/fps+.04,"Subtitles beyond the last frame")
    for key in ('master','selection'):
        if d.get(key+'_file'):d[key]=text(d[key+'_file'])
    if d.get('model'):picture(d['model'])
    d['pictures']=pictures
    template=Path(__file__).with_name('previs.html').read_text('utf-8')
    data=json.dumps(d,ensure_ascii=False,separators=(',',':'),allow_nan=False).replace('<',r'\u003c')
    return template.replace('___SOUND___',embed(audio,mime)).replace('___DATA___',data)

if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('plan',type=Path)
    a.add_argument('output',type=Path)
    args=a.parse_args()
    if args.output.resolve().drive.upper()!='V:' or args.output.suffix.lower()!='.html':
        a.error("Specify a new HTML path on V:")
    page=build(args.plan)
    with args.output.open('x',encoding='utf8',newline='\n') as f:f.write(page)
    print(args.output,args.output.stat().st_size,'bytes')

