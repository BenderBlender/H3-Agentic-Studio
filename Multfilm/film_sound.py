from pathlib import Path
import json,subprocess as sp, numpy as np,soundfile as sf
root=Path(__file__).resolve().parents[1]
o=Path(r'V:\Tela_Output\FromTheDeep_Film_01')
path=o/'Sound'
voice,sr=sf.read(path/'Voice.mp3',dtype='float32',always_2d=True)
music,s=sf.read(path/'PorchBlues.flac',dtype='float32',always_2d=True)
spec=json.loads((o/'timing.json').read_text(encoding='utf8'))
assert voice.shape==(spec['samples'],2) and sr==s==48000
def frame(t):return round(t*sr)
def gain(points):
    x,y=zip(*points)
    d=np.interp(np.arange(len(voice))/sr,x,y)
    return np.power(10,d/20,dtype='float32')[:,None]
# Preserve the opening. Cut before the downbeat at 43.32. The original outro kick at 75.33 lands at 65.96.
bed=music[:len(voice)].copy()
bed[frame(43.22):frame(58.39)]=0
j=frame(58.39);m=frame(67.76)
bed[j:]=music[m:m+len(bed)-j]
moves=[(0,-5.2),(1.05,-6),(1.51,-14),(7.48,-14),(7.79,-12.2),(8,-14),(9.98,-14),(10.24,-9.5),(10.55,-10),(10.85,-14.4),(18.23,-14.4),(18.6,-8.5),(18.82,-10),(19.08,-13),(23.3,-13),(23.56,-14),(25.62,-14),(25.93,-9),(26.17,-9.8),(26.47,-14.6),(30,-14.6),(30.26,-10),(30.65,-13),(39.27,-13),(39.6,-8),(39.94,-8),(40.21,-14),(42.70,-14),(42.95,-10),(43.04,-10),(43.18,-48),(43.22,-92),(58.39,-92),(58.52,-17),(58.62,-7),(58.81,-7),(59.03,-13.8),(64.40,-13.8),(65.39,-12.2),(65.74,-6),(65.91,-4.6),(69.23,-4.6),(69.35,-100)]
bed*=gain(moves)
# Keep the recorded dynamics and headroom. The two shouts are already above the narration.
speech=voice*gain([(0,.7),(43,.7),(43.28,-.65),(48.39,-.65),(48.65,.7),(51.26,.7),(51.49,-.65),(57.94,-.65),(58.50,.7)])
mix=speech+bed
print('sample count',len(mix),'peak',np.max(np.abs(mix)),'pause',np.max(abs(bed[frame(43.22):frame(58.39)])))
assert np.max(np.abs(mix))<.94
for name,t in [('Mix',mix),('Music_edit',bed),('Voice_level',speech)]:
    sf.write(path/(name+'.wav'),t,sr,subtype='PCM_24')
(path/'mix.json').write_text(json.dumps(dict(sample_rate=sr,samples=len(mix),voice_offset=0,voice_speed=1,music_intervals=[[0,43.22,0],[67.76,67.76+(len(mix)-j)/sr,58.39]],music_gain_db=moves),indent=2))
sp.run([root/'bin/ffmpeg.exe','-v','error','-y','-i',path/'Mix.wav','-codec:a','libmp3lame','-b:a','320k',path/'Mix.mp3'],check=True)
