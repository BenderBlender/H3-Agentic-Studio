from film_review import *
def section(start,end,filename,config='edit.json'):
    edit=read(w/config)
    shots=list(cuts.values())[start-1:end]
    a,b=shots[0]['start'],shots[-1]['end']
    count=b-a
    path=folder/filename
    output=c/filename
    args=[str(ff),'-v','error','-y','-f','rawvideo','-video_size','1344x756','-pix_fmt','yuv420p','-framerate','24','-i','-','-ss',str(a/24),'-t',str(count/24),'-i',str(o/'Sound/Mix.wav'),'-map','0:v','-map','1:a','-c:v','libx264','-crf','14','-preset','veryfast','-threads','6','-c:a','aac','-b:a','256k','-movflags','+faststart',str(output)]
    with sp.Popen(args,stdin=sp.PIPE) as enc:
        for q in shots:
            sid=q['id']
            cfg=edit.get(sid,{})
            name=cfg.get('name',sid)
            p=o/'Drafts'/(name+'_draft.mp4')
            n=int(probe_file(p)[0]['nb_frames'])
            first=cfg.get('first',0);last=cfg.get('last',min(n,first+q['frames']))
            pts=cfg.get('map',[[0,first],[q['frames']-1,last-1]])
            assert pts[0][0]==0 and pts[-1][0]==q['frames']-1
            ix=np.rint(np.interp(np.arange(q['frames']),*zip(*pts))).astype(int)
            assert 0<=ix.min() and ix.max()<n
            raw=sp.check_output([str(ff),'-v','error','-i',str(p),'-an','-vf','scale=1344:756:flags=lanczos,setsar=1','-pix_fmt','yuv420p','-f','rawvideo','-'])
            size=1344*756*3//2
            assert len(raw)==n*size
            for i in ix:
                enc.stdin.write(raw[i*size:(i+1)*size])
            del raw
        enc.stdin.close()
        if enc.wait():raise RuntimeError(filename)
    st=probe_file(output)
    assert int(st[0]['nb_frames'])==count
    assert abs(float(st[1]['duration'])-min(count/24,plan['audio_seconds']-a/24))<0.001
    print(filename,count,st[1]['duration'])
    output.replace(path)
if __name__=='__main__':
    section(int(sys.argv[1]),int(sys.argv[2]),sys.argv[3])
