"""Burn the US-English captions into the 03.2 animated short, original audio intact."""
import os, sys, subprocess as sp, json
from pathlib import Path
from PIL import ImageFont
ff=Path('bin/ffmpeg.exe').resolve()
fp=ff.with_name('ffprobe.exe')
out=Path('V:/Tela_Output/FromTheDeep_Film_03/Cut032')
source=out/'FromTheDeep_032_2K.mp4'
temp=Path('V:/Tela_Cache/FromTheDeep_Film_03/En_Sub')
dst=out/'X_EN'
temp.mkdir(exist_ok=True)
dst.mkdir(exist_ok=True)
name='FromTheDeep_032_EN'
fontpath=Path(os.environ['WINDIR'])/'Fonts'/'segoeuib.ttf'
font=fontpath.as_posix().replace(':',r'\:')
def read():
    prev=0
    for line in Path(__file__).with_name('en_us.txt').read_text('utf8').splitlines():
        a,b,line=line.strip().split(' ',2)
        a,b=int(a),int(b)
        assert prev<=a<b<=1665 and (b-a)>=24 and len(line)*24/(b-a)<17
        assert not set(line).intersection("'\\:%")
        prev=b
        yield a,b,line
cues=list(read())
def srt_time(f):
    v=(1000*f)//24
    return f'00:{v//60000:02d}:{v//1000%60:02d},{v%1000:03d}'
def subtitle():
    return ''.join(f'{i}\n{srt_time(a)} --> {srt_time(b)}\n{line}\n\n' for i,(a,b,line) in enumerate(cues,1))
def stack(w=1920):
    h=w*9//16
    px=round(78*w/1920)
    edge=round(5*w/1920)
    shadow=round(3*w/1920)
    fontface=ImageFont.truetype(str(fontpath),px)
    filters=[f'scale={w}:{h}:flags=lanczos,setsar=1,format=yuv420p']
    for i,(a,b,line) in enumerate(cues,1):
        assert fontface.getlength(line)<.83*w,(i,line)
        filters.append(f"drawtext=fontfile='{font}':text='{line}':fontsize={px}:fontcolor=0xfffbeb:"
                       f"borderw={edge}:bordercolor=0x100d10@0.97:shadowcolor=0x090306@0.68:shadowx=1:shadowy={shadow}:"
                       f"x=(w-text_w)/2:y={round(h*0.87)}:y_align=baseline:enable='between(n,{a},{b-1})'")
    return ','.join(filters)
def render(preview=False):
    base=[ff,'-hide_banner','-v','error','-xerror','-nostdin','-threads','5','-i',source,'-filter_threads','5']
    if preview:
        sample=[(a+b)//2 for a,b,_ in cues]+[1564,1614]
        choose='+'.join(f'eq(n,{f})' for f in sample)
        vf=stack()+f",select='{choose}',scale=448:252:flags=lanczos,tile=4x7:padding=2:color=0x444444"
        sp.run(base+['-y','-an','-sn','-vf',vf,'-frames:v','1','-fps_mode','vfr','-q:v','2','-update','1',temp/'draft.jpg'],check=True)
        return
    srt=dst/f'{name}.srt'
    if srt.exists():assert srt.read_text('utf8')==subtitle()
    else:srt.write_text(subtitle(),encoding='utf8')
    for w,cap,buf,crf in [(1920,'16M','9M','15'),(1280,'8500k','5500k','15')]:
        h=w*9//16
        target=dst/f'{name}_X_{h}p.mp4'
        sp.run(base+['-n','-map','0:v:0','-map','0:a:0','-sn','-map_metadata','-1','-map_chapters','-1',
           '-vf',stack(w),'-c:v','libx264','-preset','fast','-threads:v','7','-profile:v','high','-level:v','4.1',
           '-crf',crf,'-maxrate',cap,'-bufsize',buf,'-g','48','-keyint_min','12','-x264-params','open-gop=0',
           '-pix_fmt','yuv420p','-fps_mode','passthrough','-c:a','copy','-disposition:a:0','default',
           '-metadata','title=From the Deep','-metadata:s:a:0','language=rus','-metadata:s:a:0','handler_name=Russian stereo',
           '-metadata:s:v:0','handler_name=From the Deep (English subtitles)','-movflags','+faststart',
           '-stats_period','4','-progress',temp/f'encode_{h}.log',target],check=True)
        print(target,target.stat().st_size,flush=True)
if __name__=='__main__':render('--preview' in sys.argv)
