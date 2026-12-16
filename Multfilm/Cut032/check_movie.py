from picture import *
import soundfile as sf
def loudness(p,index=0):
    r=sp.run([str(ff),'-nostdin','-v','info','-i',str(p),'-map',f'0:a:{index}','-af','ebur128=peak=true','-vn','-sn','-f','null','-'],capture_output=True)
    assert r.returncode==0
    lines=r.stderr.decode('utf8',errors='replace').split('Summary:')[-1]
    return dict(lufs=float(lines.split('I:')[1].strip().split()[0]),true_peak=float(lines.split('Peak:')[-1].strip().split()[0]),range_lu=float(lines.split('LRA:')[-1].strip().split()[0]))
def decode(p,idx):
    return np.frombuffer(run('-v','error','-xerror','-i',p,'-map','0:a:'+str(idx),'-f','f32le','-ar','48000','-ac','2','-',ret=True),dtype=np.float32).reshape(-1,2)
def audio(p):
    voice=sf.read(old/'Sound/Voice_level.wav',dtype='float32')[0]
    bed=sf.read(sound/'Music.wav',dtype='float32')[0]
    stems=[sf.read(sound/(a+'.wav'),dtype='float32')[0] for a in ['Air','Foley','Gags']]
    fx=sf.read(sound/'Effects.wav',dtype='float32')[0]
    assert np.max(abs(fx-sum(stems)))<1e-6
    assert np.array_equal(voice,sf.read(sound/'Voice.wav',dtype='float32')[0])
    data=[]
    for j,(name,k) in enumerate([('Mix',0),('Mix_soft',-3.8)]):
        x=sf.read(sound/(name+'.wav'),dtype='float32')[0]
        clean=x-bed-fx*10**(k/20)
        assert np.max(abs(voice-clean))<1e-6
        pcm=decode(p,j)[:len(x)]
        assert pcm.shape==voice.shape==(3328978,2)
        st=loudness(p,j)
        assert st['true_peak']<=-1
        corr=np.corrcoef(pcm.ravel(),x.ravel())[0,1]
        assert corr>.994
        def parsetime(t):
            h,m,s=t.replace(',','.').split(':')
            return round(48000*(int(h)*3600+int(m)*60+float(s)))
        from scipy.signal import correlate
        offsets=[]
        for line in read(old/'Sound/FromTheDeep.srt').splitlines():
            if ' --> ' not in line:continue
            a,b=map(parsetime,line.split(' --> '))
            a=max(a,4800);b=min(b,len(pcm)-4800)
            ref=voice[a:b].mean(1);s=pcm[a-4800:b+4800].mean(1)
            lag=int(correlate(s,ref,mode='valid',method='fft').argmax())-4800
            offsets.append(lag)
        assert len(offsets)==27 and max(map(abs,offsets))<=1,offsets
        data.append(dict(index=j,samples=len(pcm),matching_stem=name,correlation=round(float(corr),7),voice_offset_samples=offsets,**st))
    print('Sound',data,flush=True)
    return data
def verify(stem):
    movie=dst/(stem+'.mp4')
    m=json.loads(read(rev/(stem+'_edl.json')))
    s=metadata(movie)
    assert sha(movie)==m['video_sha256']
    large=stem.endswith('_2K')
    assert s[0]==(dict(metadata(base)[0],width=2560,height=1440) if large else metadata(base)[0])
    assert s[1]['start_time']==s[2]['start_time']=='0.000000'
    assert s[1]['duration']==s[2]['duration']=='69.353708'
    def subs(p):return run('-i',p,'-map','0:s','-f','srt','-',ret=True)
    assert subs(movie)==subs(base)
    audio_out=audio(movie)
    def down(p):
        h=run('-xerror','-i',p,'-an','-sn','-vf','scale=256:144:flags=area,format=gray','-f','rawvideo','-',ret=True)
        return np.frombuffer(h,np.uint8).reshape(-1,144,256)
    a=down(base);b=down(movie)
    assert a.shape==b.shape==(1665,144,256)
    means=b.mean(axis=(1,2))
    assert means.min()>15
    score=[]
    for q in m['segments']:
        i=q['start'];j=i+q['count'];aa=a[i:j].astype('float32');bb=b[i:j].astype('float32')
        mae=np.abs(aa-bb).mean(axis=(1,2))
        c0=aa-aa.mean(axis=(1,2))[:,None,None]
        c1=bb-bb.mean(axis=(1,2))[:,None,None]
        coef=(c0*c1).sum(axis=(1,2))/np.sqrt((c0*c0).sum(axis=(1,2))*(c1*c1).sum(axis=(1,2)))
        d=np.abs(np.diff(bb,axis=0)).mean(axis=(1,2))
        if q['method']=='03.1':assert mae.max()<1.5,(q['id'],mae.max())
        score.append(dict(id=q['id'],source=q['key'],method=q['method'],frame_mae=round(float(mae.mean()),3),lowest_correlation=round(float(coef.min()),5),worst=int(i+coef.argmin()),motion=round(float(d.mean()),4)))
    vals=[r for r in score if r['method']!='03.1']
    print('Visual checks',len(vals),sorted(vals,key=lambda a:a['lowest_correlation'])[:6],flush=True)
    folder=rev/('QC_2K' if large else 'QC')
    samples(movie,folder)
    sel='+'.join(f"between(n,{q['start']-2},{q['start']+1})" for q in rows[1:])
    run('-i',movie,'-an','-sn','-vf',f"select='{sel}',scale=232:130,tile=4x11:padding=2:margin=2:color=0x162328",'-fps_mode','vfr','-q:v',2,folder/'Join_%02d.jpg')
    save(rev/('Verification_2K.json' if large else 'Verification.json'),dict(video_sha256=m['video_sha256'],streams=s,sound=audio_out,subtitles_equal=True,measured_frames=len(a),min_luma=float(means.min()),segments=score))
if __name__=='__main__':
    if sys.argv[1]=='audio':audio(dst/'Sound_Preview_031.mp4')
    else:verify(sys.argv[1])