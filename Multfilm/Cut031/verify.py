from montage import *
import numpy as np
dest=o/'FromTheDeep_031_Animatic.mp4'
rows=json.loads(read(o/'Timeline.json'))
takes=json.loads(read(o/'Takes.json'))['shots']
def verify():
 shotsdata=read(o/'REVIEW.html')
 assert len(rows)==64 and len(takes)==19
 inp=json.loads(shotsdata.split('const data=',1)[-1].split(',q=data.shots',1)[0])
 assert inp['shots']==rows
 for x in rows:
  assert (o/'Review'/f"Board/{x['id']}.jpg").exists()
  assert x['frames']<=360
  if x['kind']=='new': assert read(o/f"Prompts/{x['key']}.txt")==inp['prompts'][x['key']]
  elif x['kind']=='reuse':assert read(o/f"Prompts/Archive/{x['key']}.txt")==inp['prompts'][x['key']]
 for x in takes:
  assert x['segments']==[r['id'] for r in rows if r['key']==x['id']]
  assert x['screen_frames']==x['end']-x['start']
  for p,h in zip(x['refs'],x['ref_sha256']):assert hashlib.sha256((o/p).read_bytes()).hexdigest()==h
 raw=run('-xerror','-i',dest,'-an','-sn','-vf','scale=128:72:flags=area,format=gray','-f','rawvideo','-',ret=True)
 mat=np.frombuffer(raw,dtype=np.uint8).reshape(-1,72,128).astype('float32')
 assert len(mat)==1665 and mat.mean(axis=(1,2)).min()>10
 diff=np.abs(mat[:-1]-mat[1:]).mean(axis=(1,2))
 cuts=[x['start'] for x in rows[1:]]
 wanted=[j for i in cuts for j in range(i-3,i+3)]
 sel='+'.join(f'between(n,{t-3},{t+2})' for t in cuts)
 run('-i',dest,'-an','-sn','-vf',f"select='{sel}',scale=164:92,tile=6x10:padding=2:margin=2:color=0x12292c",'-fps_mode','vfr','-q:v',2,c/'joins_%02d.jpg')
 checkdata=dict(verified_frames=len(mat),verified_segments=len(rows),verified_takes=len(takes),black_frames=int((mat.mean(axis=(1,2))<10).sum()),join_frames=cuts,checked_reference_count=sum(len(x['refs']) for x in takes),source_frame_counts={k:sum(x['frames'] for x in rows if x['kind']==k) for k in ['new','reuse','photo']},largest_internal_changes=[(int(t+1),round(float(diff[t]),3)) for t in np.argsort(-diff)[:20] if t+1 not in cuts])
 save(o/'Review'/'Board_QC.json',checkdata);print(checkdata)
verify()
