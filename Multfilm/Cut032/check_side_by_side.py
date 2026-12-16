from pathlib import Path
import json, subprocess as sp, numpy as np
ff = Path('bin/ffmpeg.exe').resolve()
probe=ff.with_name('ffprobe.exe')
out=Path('V:/Tela_Output/FromTheDeep_Film_03/Cut032')
old=Path('V:/Tela_Output/FromTheDeep_Film_01/Film_Draft_01.mp4')
new=out/'FromTheDeep_032_2K.mp4'
film=out/'FromTheDeep_01_vs_032.mp4'
tmp=Path('V:/Tela_Cache/FromTheDeep_Film_03/Join032_01')
def extract(src,stream,cmd):
    return sp.check_output([ff,'-nostdin','-loglevel','error','-xerror','-threads','5','-i',src,'-map',stream,*cmd,'-'])
def hash_stream(src, stream):
    return extract(src,stream,['-c','copy','-f','hash','-hash','sha256']).decode().strip()
def luminance(src):
    is_comp=src==film
    w=384 if is_comp else 192
    filters=('crop=3840:1080:0:72,' if is_comp else '')+f'extractplanes=y,scale={w}:108:flags=area'
    values=extract(src,'0:v:0',['-filter_threads','2','-vf',filters,'-pix_fmt','gray','-fps_mode','passthrough','-f','rawvideo'])
    return np.frombuffer(values,np.uint8).reshape(1665,108,w)
def verify_movie():
    streams=json.loads(sp.check_output([probe,'-v','error','-show_streams','-of','json',film]))['streams']
    assert [s['codec_name'] for s in streams]==['h264','aac','aac','mov_text']
    v,a,b,s=streams
    assert (v['width'],v['height'],v['nb_frames'],v['avg_frame_rate'],v['duration'])==(3840,1152,'1665','24/1','69.375000')
    assert all(float(item['start_time'])==0 for item in streams)
    assert a['disposition']['default']==1 and b['disposition']['default']==s['disposition']['default']==0
    assert a['duration']==b['duration']=='69.353708'
    assert hash_stream(film,'0:a:0')==hash_stream(new,'0:a:0')
    assert hash_stream(film,'0:a:1')==hash_stream(old,'0:a:0')
    assert hash_stream(film,'0:s:0')==hash_stream(new,'0:s:0')
    sp.run([ff,'-v','error','-xerror','-nostdin','-i',film,'-map','0:a','-f','null','-'],check=True)
    print('Both audio bitstreams and subtitle stream identical to sources. Audio decodes OK.',flush=True)
    combined=luminance(film)
    qc={'filename':film.name,'bytes':film.stat().st_size,'audio_streams_verified': True,'subtitles_verified':True, 'frames':1665, 'seconds':69.375, 'fps':24}
    for i,src in enumerate([old,new]):
        diff=np.abs(combined[:,:,i*192:i*192+192].astype(np.int16)-luminance(src)).mean(axis=(1,2))
        result={'file':src.name,'mean_absolute_luma_error':float(np.mean(diff)),'worst_frame_error':float(np.max(diff)),'worst_frame':int(np.argmax(diff))}
        qc[['left','right'][i]]=result
        print(result,flush=True)
        assert np.max(diff)<3.0
    (out/'Review'/'Compare_01_vs_032_QC.json').write_text(json.dumps(qc,indent=2),encoding='utf8')
    sp.run([ff,'-nostdin','-v','error','-y','-ss','1.5','-i',film,'-frames:v','1','-vf','scale=1600:480:flags=lanczos','-q:v','2','-update','1',out/'Review'/'Compare_01_vs_032.jpg'],check=True)
    print('Verified',film,film.stat().st_size)
if __name__=='__main__':verify_movie()
