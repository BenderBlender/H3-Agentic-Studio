from pathlib import Path
import subprocess as sp, numpy as np,soundfile as sf
from scipy import signal
o=Path(r'V:\Tela_Output\FromTheDeep_Film_03')
old=o.with_name('FromTheDeep_Film_01')
ff=Path(__file__).resolve().parents[2]/'bin/ffmpeg.exe'
rate=48000
def wav(name):
    return np.frombuffer(sp.check_output([str(ff),'-nostdin','-v','error','-i',str((o if name.startswith('P') else old)/'Drafts'/(name+'_draft.mp4')),'-vn','-map','0:a','-ar','48000','-ac','1','-f','f32le','-']),dtype=np.float32)
def db(x):return 20*np.log10(np.maximum(1e-8,x))
def rms(x):return np.mean(x**2)**.5
if __name__=='__main__':
    for name in 'P01_B P04 P05 P06 P07 P08 P10 P11 P12 P13 P14_B P15 P16 P17 P18_B P19 S03 S04 S05 S06 S07 S08 S09 S10 S11 S20'.split():
        y=wav(name)
        a=y[:len(y)//480*480].reshape(-1,480)
        vol=db(np.mean(a**2,axis=1)**.5)
        peak=lambda x:signal.find_peaks(x,distance=18,prominence=4)[0]
        print(name,'peak',round(db(np.abs(y).max())), 'rms',round(db(rms(y))), 'hits',*[f'{i/100:.2f}/{vol[i]:.0f}' for i in peak(vol) if vol[i]>max(vol)-22])
    for k in ['Voice_level','Music_edit','Mix']:
        x,sr=sf.read(old/f'Sound/{k}.wav')
        print(k,db(rms(x)),db(np.abs(x).max()))
        if k=='Music_edit':
            a=x[:(len(x)//24000)*24000].mean(axis=-1).reshape(-1,24000)
            powers=abs(np.fft.rfft(a*np.hanning(24000)))**2
            f=np.arange(12001)*2
            notes=np.round(12*np.log2(np.maximum(f,1)/440)+69).astype(int)
            p=np.array([powers[:,(notes%12==i)&(f>=55)&(f<900)].sum()**.5 for i in range(12)])
            print('pitch classes',np.round(p/p.max()*100))
            print(' '.join(str(t*.5)+'/'+str(2*powers[t,25:100].argmax()+50) for t in range(len(powers)) if t<87 or t>116))