from pathlib import Path
import os, subprocess, sys
ff=Path('bin/ffmpeg.exe').resolve()
out=Path('V:/Tela_Output/FromTheDeep_Film_03/Cut032')
old=Path('V:/Tela_Output/FromTheDeep_Film_01/Film_Draft_01.mp4')
new=out/'FromTheDeep_032_2K.mp4'
tmp=Path('V:/Tela_Cache/FromTheDeep_Film_03/Join032_01')
movie=out/'FromTheDeep_01_vs_032.mp4'
font=(Path(os.environ['WINDIR'])/'Fonts/seguisb.ttf').as_posix().replace(':',r'\:')
def title(text,x,color,size=38):
    return f"drawtext=fontfile='{font}':text='{text}':fontcolor={color}:fontsize={size}:x={x}:y=48:y_align=baseline"
layout=','.join([
    '[0:v]scale=1920:1080:flags=lanczos,setsar=1,setpts=PTS-STARTPTS[l];[1:v]scale=1920:1080:flags=lanczos,setsar=1,setpts=PTS-STARTPTS[r];[l][r]hstack=inputs=2:shortest=1',
    'pad=3840:1152:0:72:color=0x151c27',
    'drawbox=x=1919:y=0:w=2:h=72:c=0x425064:t=fill',
    title('01','806-text_w','0xffc674'),
    'drawbox=x=832:y=19:w=2:h=35:c=0x606b76:t=fill',
    title('Первый монтаж','860','0xfff6de'),
    title('03.2','2778-text_w','0x82dfd3'),
    'drawbox=x=2804:y=19:w=2:h=35:c=0x606b76:t=fill',
    title('После правок','2832','0xfff6de'),
    'format=yuv420p[v]'])
preview='--test' in sys.argv
seek=['-ss','1.5'] if preview else []
cmd=[ff,'-nostdin','-v','error','-xerror','-filter_complex_threads','4',*seek,'-threads','3','-i',old,*seek,'-threads','4','-i',new,'-filter_complex',layout,'-map','[v]']
if preview:
    cmd+=['-y','-frames:v','1','-update','1',tmp/'proof.png']
else:
    cmd+=['-n','-map','1:a:0','-map','0:a:0','-map','1:s:0','-map_metadata','-1',
        '-c:v','libx264','-threads:v','7','-crf','13','-preset','fast','-pix_fmt','yuv420p',
        '-c:a','copy','-c:s','copy','-metadata','title=Из глубины — первый монтаж и версия 03.2',
        '-metadata:s:a:0','language=rus','-metadata:s:a:0','handler_name=03.2 — После правок (справа)',
        '-metadata:s:a:1','language=rus','-metadata:s:a:1','handler_name=01 — Первый монтаж (слева)',
        '-metadata:s:s:0','language=rus','-metadata:s:s:0','handler_name=Русские субтитры',
        '-disposition:a:0','default','-disposition:a:1','0','-disposition:s:0','0',
        '-movflags','+faststart','-stats_period','5','-progress',tmp/'progress.txt',movie]
subprocess.run(cmd,check=True)
if preview:
    subprocess.run([ff,'-nostdin','-loglevel','error','-i',tmp/'proof.png','-vf','scale=1536:-2','-update','1','-y',tmp/'small.png'],check=True)
