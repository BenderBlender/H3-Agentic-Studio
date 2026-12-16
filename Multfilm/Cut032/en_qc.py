import en_caption as c
import numpy as np
import json, subprocess as sp
from pathlib import Path
def probe(path):
    return json.loads(sp.check_output([c.fp,'-v','error','-show_streams','-show_format','-of','json',path]))
def ahash(path):
    return sp.check_output([c.ff,'-nostdin','-v','error','-xerror','-i',path,'-map','0:a:0','-c:a','copy','-f','hash','-hash','sha256','-']).decode().strip()
def audit(h):
    movie=c.dst/f'{c.name}_X_{h}p.mp4'
    meta=probe(movie)
    w=h*16//9
    v,a=meta['streams']
    assert (v['codec_name'],v['profile'],v['pix_fmt'],v['field_order'])==('h264','High','yuv420p','progressive')
    assert (v['width'],v['height'],v['sample_aspect_ratio'],v['avg_frame_rate'],int(v['nb_frames']))==(w,h,'1:1','24/1',1665)
    assert (v['duration'],v['start_time'],a['start_time'])==('69.375000','0.000000','0.000000')
    assert (a['codec_name'],a['profile'],a['channels'],a['sample_rate'])==('aac','LC',2,'48000')
    assert ahash(movie)==ahash(c.source)
    assert float(meta['format']['bit_rate'])<25e6 and movie.stat().st_size<512000000
    assert (c.dst/f'{c.name}.srt').read_text('utf8')==c.subtitle()
    pk=json.loads(sp.check_output([c.fp,'-v','error','-select_streams','v:0','-show_packets','-show_entries','packet=pts,size,flags','-of','json',movie]))['packets']
    assert len(pk)==1665
    times=np.sort([int(p['pts']) for p in pk])
    assert len(set(np.diff(times)))==1
    maxMbps=(np.convolve(np.array([int(p['size']) for p in pk]),np.ones(24),mode='valid').max()*8+int(a['bit_rate']))/1e6
    assert maxMbps<25
    cmd=[c.ff,'-nostdin','-v','error','-xerror','-threads','5']
    end=['-fps_mode','passthrough','-f','rawvideo','-pix_fmt','gray','-']
    band=f'crop={w}:{h//9}:0:{h*4//5},extractplanes=y,scale=640:40:flags=area'
    ref=c.stack(w).replace('scale='+str(w)+':'+str(h)+':flags=lanczos,','')
    mids='+'.join('eq(n,'+str((a+b)//2)+')' for a,b,_ in c.cues)
    ref=ref+f",select='{mids}',"+band
    r=sp.check_output(cmd+['-f','lavfi','-i',f'color=c=gray:s={w}x{h}:r=24:d=69.375','-filter_threads','3','-vf',ref,*end])
    refs=np.frombuffer(r,dtype=np.uint8).reshape(len(c.cues),40,640)
    data=sp.check_output(cmd+['-i',movie,'-map','0:v:0','-vf',band,'-filter_threads','2',*end,'-map','0:a:0','-f','null','-'])
    frames=np.frombuffer(data,dtype=np.uint8).reshape(1665,40,640)
    low=[]; absent=[]
    for (start,stop,txt),im in zip(c.cues,refs):
        bright=im>202
        dark=im<58
        assert bright.sum()>60 and dark.sum()>60
        def contrast(arr):return arr[:,bright].mean(axis=1)-arr[:,dark].mean(axis=1)
        low.append(round(float(contrast(frames[start:stop]).min()),2))
        absent.append(round(float(contrast(frames[[start-1,stop]]).max()),2))
    print(h,'min contrast on text',min(low),'max off text',max(absent),'peak over one second',maxMbps,flush=True)
    assert min(low)>120 and max(absent)<100
    report={'filename':movie.name,'frames':1665,'seconds':69.375,'rate':24,'bytes':movie.stat().st_size,'max_mbps_1s':round(maxMbps,3),'audio_matches_source':True,'english_cues':len(c.cues),'minimum_caption_luma_contrast':min(low),'max_cps':round(max(len(t)*24/(b-a) for a,b,t in c.cues),2)}
    (c.out/'Review'/f'EN_X_{h}_QC.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    print(report,flush=True)
    selection='+'.join(f'eq(n,{k})' for k in (128,207,466,534,689,852,1048,1284,1534,1613))
    sp.run(cmd+['-y','-i',movie,'-an','-vf',f"select='{selection}',scale=528:298:flags=lanczos,tile=2x5:padding=2",'-frames:v','1','-q:v','2','-update','1',c.temp/f'check{h}.jpg'],check=True)
if __name__=='__main__':
    import sys
    for s in sys.argv[1:]:audit(int(s))
