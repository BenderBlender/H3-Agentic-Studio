from pathlib import Path
import json,re,subprocess as sp
import numpy as np,soundfile as sf
from scipy.signal import correlate,correlation_lags
root=Path(r'V:\Tela_Output\FromTheDeep_Film_01')
dest=root/'Review/Audit_02'
mp4=root/'FromTheDeep_v02.mp4'
ff=Path(__file__).absolute().parents[1]/'bin/ffmpeg.exe'
w=48000
def track(p):
 return np.frombuffer(sp.check_output([str(ff),'-loglevel','error','-i',str(p),'-map','0:a','-ar','48000','-ac','2','-f','f32le','-']),dtype='float32').reshape(-1,2).mean(axis=1).astype(float)
raw=track(root/'Sound/Voice.mp3')
orig=track(root/'Sound/Mix.wav')
movie=track(mp4)[:len(raw)]
bed=track(root/'Sound/Music_edit.wav')
rms=lambda x:round(float(10*np.log10(1e-14+np.mean(x*x))),1)
def delta(a,b):
 cc=correlate(a,b,mode='full',method='fft')
 return int(correlation_lags(len(a),len(b))[np.argmax(cc)])
def levels(st,en):
 s=sp.run([str(ff),'-nostdin','-loglevel','info','-ss',str(st),'-t',str(en-st),'-i',str(mp4),'-vn','-af','ebur128=peak=true','-f','null','-'],capture_output=True).stderr.decode('utf8','replace').split('Summary:')[-1]
 return float(re.search(r'I:\s+([-\d.]+) LUFS',s).group(1)),float(re.search(r'Peak:\s+([-\d.]+) dBFS',s).group(1))
times=[(0,69.375),(1.53,7.51),(18.99,25.62),(30.66,39.27),(40.22,42.86),(43.36,45.68),(45.90,48.31),(48.77,51.11),(51.55,53.64),(54.07,57.76),(58.98,65.43)]
print('audio lags',delta(movie,orig),delta(movie,raw))
out=[]
for st,en in times:
 i,j=round(st*w),round(en*w)
 lu,tp=levels(st,en)
 lag=delta(movie[i:j],raw[i:j])
 row=[st,en,lu,tp,lag,rms(movie[i:j]),rms(bed[i:j])]
 print(row);out.append(row)
def gaps(st,en,threshold=-55):
 a,b=round(st*100),round(en*100)
 arr=movie[a*480:b*480];arr=arr[:len(arr)//480*480].reshape(-1,480)
 lo=10*np.log10(1e-14+np.mean(arr*arr,axis=1))<threshold
 x=np.diff(np.r_[0,lo,0])
 return [[round((int(u)+a)/100,2),round((int(v)+a)/100,2)] for u,v in zip(np.where(x==1)[0],np.where(x==-1)[0]) if v-u>=7]
pauses=gaps(0,69.35)
print('pauses',pauses)
for a,b in [(1267,1294),(1325,1340),(1365,1396),(1083,1101),(1153,1167),(1214,1234)]:
 print('frames dB',[(k,rms(movie[2000*k:2000*k+2000])) for k in range(a,b)])
edl=json.loads((root/'Review/FromTheDeep_v02_edl.json').read_text())
cuts={}
for k,ids in edl.items():
 deltaf=np.diff(ids)
 change=np.flatnonzero(deltaf!=0)+1
 indexes=np.r_[0,change,len(ids)]
 longest=np.diff(indexes).argmax()
 cuts[k[:3]]=dict(N=len(ids),unique=len(set(ids)),repeats=int(np.sum(deltaf==0)),maxHold=int(np.max(np.diff(indexes))),startHold=int(indexes[longest]),back=int(np.sum(deltaf<0)),maxSkip=int(deltaf.max()))
print([(k,v['N'],v['unique'],v['maxHold'],v['back'],v['maxSkip']) for k,v in cuts.items()])
save=dict(lags_samples=[delta(movie,orig),delta(movie,raw)],levels=out,columns=['from','to','LUFS-I','truePeak_dBTP','lag_samples_vs_voice','mono_dBFS','bed_mono_dBFS'],pauses_10ms_under_minus55=pauses,cadence=cuts)
(dest/'Measures.json').write_text(json.dumps(save,indent=2),encoding='utf8')