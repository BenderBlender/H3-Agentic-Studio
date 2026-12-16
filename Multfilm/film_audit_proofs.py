from pathlib import Path
import json,subprocess as sp,hashlib
import numpy as np
root=Path(r'V:\Tela_Output\FromTheDeep_Film_01')
dst=root/'Review/Audit_02'
movie=root/'FromTheDeep_v02.mp4'
ff=Path(__file__).absolute().parents[1]/'bin/ffmpeg.exe'
probe=ff.with_name('ffprobe.exe')
cache=Path(r'V:\Tela_Cache\FromTheDeep_Film_01\Audit_02')
def ffmpeg(*args,raw=False):
 cmd=[str(ff),'-nostdin','-loglevel','error','-y',*map(str,args)]
 if raw:return sp.check_output(cmd)
 sp.run(cmd,check=True)
def excerpt(key,start,end,parts):
 # Same dialogue for A and B. Only cuts, holds and crops of previously encoded material.
 audio=cache/(key+'.m4a')
 ffmpeg('-i',movie,'-vn','-af',f'atrim=start_sample={start*2000}:end_sample={end*2000},asetpts=PTS-STARTPTS','-c:a','aac','-b:a','256k',audio)
 fingerprints=[]
 desc=[]
 for label,edits in [('A',[(start,end)]),('B',parts)]:
    dest=dst/(key+'_'+label+'.mp4')
    blocks=[]; names=[]; length=0
    for i,seg in enumerate(edits):
        a,b=seg[:2];crop=seg[2] if len(seg)==3 else ''
        length+=b-a
        if label=='B':desc.append({'timeline_in':start+length-(b-a),'source_in':a,'source_out':b,'crop':crop})
        filt=f"crop={crop}," if crop else ""
        blocks.append(f"[0:v]trim=start_frame={a-start}:end_frame={b-start},setpts=PTS-STARTPTS,{filt}scale=800:450:flags=lanczos,setsar=1[v{i}]")
        names.append(f'[v{i}]')
    assert end-start==length
    blocks.append(''.join(names)+f'concat=n={len(names)}:v=1:a=0,settb=1/24,setpts=N[out]')
    ffmpeg('-ss',format(start/24,'.8f'),'-i',movie,'-i',audio,'-filter_complex',';'.join(blocks),'-map','[out]','-map','1:a','-c:v','libx264','-threads','5','-pix_fmt','yuv420p','-crf','14','-preset','fast','-r','24','-c:a','copy','-movflags','+faststart',dest)
    streams=json.loads(sp.check_output([str(probe),'-v','error','-show_entries','stream=nb_frames,avg_frame_rate,duration','-of','json',str(dest)]))['streams']
    print(dest.name,streams)
    assert int(streams[0]['nb_frames'])==length and abs(float(streams[1]['duration'])-length/24)<.001
    data=ffmpeg('-i',dest,'-map','0:a','-c:a','copy','-f','hash','-',raw=True)
    fingerprints.append(data.decode().strip())
 assert fingerprints[0]==fingerprints[1]
 return dict(start_frame=start,end_exclusive=end,audio_sha256=fingerprints[0],variant_B=desc)
scenes={}
scenes['Town']=excerpt('Town',798,960,[(798,868),(854,879,'544:306:0:152'),(893,960)])
scenes['Porch']=excerpt('Porch',1206,1458,[(1206,1269),(1268,1272),(1271,1274),(1273,1276),(1275,1290),(1294,1337,'592:334:752:106'),(1294,1323),(1323,1361,'800:450:12:12'),(1404,1458)])
(dst/'Examples.json').write_text(json.dumps(scenes,indent=2),encoding='utf-8')