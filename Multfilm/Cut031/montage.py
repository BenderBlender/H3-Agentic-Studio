from pathlib import Path
import sys, re, json, subprocess as sp, hashlib,csv,os,math
w=Path(__file__).absolute().parent
o=Path(r'V:\Tela_Output\FromTheDeep_Film_03')
old=Path(r'V:\Tela_Output\FromTheDeep_Film_01')
c=Path(r'V:\Tela_Cache\FromTheDeep_Film_03')
ff=w.parents[1]/'bin/ffmpeg.exe'
probe=ff.with_name('ffprobe.exe')
source=old/'FromTheDeep_v02.mp4'
def read(p): return p.read_text(encoding='utf-8-sig')
def save(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
def run(*args,ret=False):
 cmd=[str(ff),'-nostdin','-loglevel','error','-y',*map(str,args)]
 return sp.check_output(cmd) if ret else sp.run(cmd,check=True)
def metadata(p):
 return json.loads(sp.check_output([str(probe),'-loglevel','error','-show_entries','stream=codec_name,width,height,start_time,duration,nb_frames,avg_frame_rate','-of','json',str(p)]))['streams']
def tc(n):
 ms=round(n*1000/24)
 return f'{ms//60000:02d}:{ms//1000%60:02d}.{ms%1000:03d}'
def parse(t):
 h,m,s=t.replace(',','.').split(':')
 return float(s)+60*int(m)+3600*int(h)
def extract():
 for p in (o/'Art').glob('Fall.png'):
  st=metadata(p)[0]; width=st['width'];height=st['height']
  for i in range(4):
   x=round((2*(i%2)+1)*width/4)-408;y=round((2*(i//2)+1)*height/4)-230
   run('-i',p,'-vf',f'crop=816:460:{x}:{y}','-frames:v',1,o/f'Frames/{p.stem}{i+1}.png')
def plan():
 sub=[]
 for section in read(old/'Sound/FromTheDeep.srt').strip().split('\n\n'):
  _,ts,*words=section.splitlines()
  a,b=ts.split(' --> ')
  sub.append([parse(a),parse(b),' '.join(words)])
 fields=[x.split('|') for x in read(w/'cuts.txt').splitlines() if x]
 shots=[]
 for i,(start,title,src,move,descr,cam,task) in enumerate(fields):
  a=int(start);b=int(fields[i+1][0]) if i+1<len(fields) else 1665
  phrases=[t for l,r,t in sub if min(b/24,r)-max(a/24,l)>.067]
  txt=' '.join(phrases) if phrases else ('Последняя нота и пауза' if a>=1572 else 'Музыка и пауза')
  assert 0<b-a<=24*15
  shots.append(dict(id=f'C{i+1:02}',title=title,start=a,end=b,frames=b-a,at=tc(a),out=tc(b),source=src,move=move,action=descr,camera=cam,task=task,cue=txt))
 assert shots[0]['start']==0 and sum(x['frames'] for x in shots)==1665
 return shots
shots=plan()
def inputclip(q):
 if q['source'].startswith('@'):
  return ['-ss',format(int(q['source'][1:])/24,'.9f'),'-i',source]
 return ['-i',o/f"Frames/{q['source']}.png"]
def cut(q):
 n=q['frames']; video=q['source'].startswith('@')
 a,b=[tuple(map(float,p.split(','))) for p in q['move'].split('>')]
 ease=f'(0.5-0.5*cos(PI*on/{n-1}))'
 # Only the taking window changes. Cels and their proportions never bend.
 def at(i):
  return f'({a[i]}+({b[i]-a[i]})*{ease})'
 if a[0]==b[0]==1: vf='setsar=1,format=yuv420p'
 else:
  vf="scale=4032:2268:flags=bicubic,format=yuv444p,zoompan=z='"+at(0)+"':x='(iw-iw/zoom)*"+at(1)+"':y='(ih-ih/zoom)*"+at(2)+"':d="+str(1 if video else n)+":s=1344x756:fps=24,setsar=1,format=yuv420p"
 if not video and a[0]==b[0]==1:raise ValueError(q)
 if q["id"]=="C14":vf+=",hflip"
 return run(*inputclip(q),'-an','-sn','-filter_threads','4','-vf',vf,'-frames:v',n,'-pix_fmt','yuv420p','-f','rawvideo','-',ret=True)
def compose(dest,fn=cut):
 if dest.exists():raise FileExistsError(dest)
 pre=c/(dest.stem+'_mux.mp4')
 cmd=[str(ff),'-v','error','-y','-f','rawvideo','-pix_fmt','yuv420p','-video_size','1344x756','-framerate','24','-i','-','-i',str(source),'-map','0:v','-map','1:a','-map','1:s','-c:v','libx264','-crf','13','-threads','7','-preset','fast','-c:a','copy','-c:s','copy','-disposition:s:0','0','-metadata:s:s:0','language=rus','-movflags','+faststart',str(pre)]
 with sp.Popen(cmd,stdin=sp.PIPE) as enc:
  for q in shots:
   raw=fn(q)
   assert len(raw)==1344*756*3//2*q['frames'],(q['id'],len(raw))
   enc.stdin.write(raw)
   del raw
   if int(q['id'][1:])%10==0:print(q['id'],q['out'],flush=True)
  enc.stdin.close()
  if enc.wait():raise RuntimeError('mux')
 check(pre)
 pre.replace(dest)
def check(movie):
 st=metadata(movie)
 assert st[0]['nb_frames']=='1665' and st[0]['avg_frame_rate']=='24/1'
 def digest(p,k):return run('-i',p,'-map','0:'+k,'-c','copy','-f','hash','-',ret=True).decode().strip()
 def subs(p):return run('-i',p,'-map','0:s','-f','srt','-',ret=True)
 assert digest(source,'a')==digest(movie,'a') and st[1]==metadata(source)[1]
 assert subs(source)==subs(movie)
 info=dict(streams=st,segments=len(shots),original_audio_packets=digest(movie,'a'),subtitles_equal=True,sha256=hashlib.sha256(movie.read_bytes()).hexdigest())
 print(info)
 save(o/'Review'/(movie.stem.replace('_mux','')+'_verified.json'),info)
def samples(movie,folder):
 folder.mkdir(parents=True,exist_ok=True)
 idx=[(q['start']+q['end'])//2 for q in shots]
 sel='+'.join('eq(n,'+str(n)+')' for n in idx)
 run('-i',movie,'-an','-vf',f"select='{sel}',scale=400:225:flags=lanczos",'-fps_mode','vfr','-q:v',2,folder/'C%02d.jpg')
 run('-i',folder/'C%02d.jpg','-vf','scale=248:140,tile=8x8:padding=3:margin=5:color=0x15282f','-frames:v',1,'-q:v',2,folder/'Contact.jpg')
if __name__=='__main__':
 if not (o/'Frames'/'Fall1.png').exists():extract()
 save(o/'Review'/'plan.json',shots)
 dest=o/'FromTheDeep_031_Animatic.mp4'
 compose(dest)
 samples(dest,o/'Review'/'Board')