from montage import *
rows=json.loads(read(o/'Review/FinalTimeline.json'))
os.chdir(c)
sub=c/'compare.ass'
def ts(f):
 t=round(f*100/24)
 return f'0:{t//6000:02d}:{t//100%60:02d}.{t%100:02d}'
def line(a,b,style,content,align,x,y):
 return 'Dialogue: 0,'+ts(a)+','+ts(b)+','+style+',,0,0,0,,{\\an'+str(align)+'\\pos('+str(x)+','+str(y)+')}'+content+'\n'
s="""[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 684
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Head,Segoe UI,28,&H00D3D8FF,&H00000000,&H00000000,&H00000000,-1,0,0,0,100,100,1,0,1,0,0,5,0,0,0,1
Style: Mark,Segoe UI,23,&H00C6D4A0,&H00000000,&H00000000,&H00000000,-1,0,0,0,100,100,1,0,1,0,0,5,0,0,0,1
Style: Note,Segoe UI,28,&H00EAFAFF,&H00000000,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1
[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
s+=line(0,1665,'Head','02    /    Первый монтаж',4,32,30)
s+=line(0,1665,'Head',r'{\c&H65BFFF&}03.1    /    Новый монтаж',4,992,30)
s+=line(0,1665,'Mark','ИЗ ГЛУБИНЫ',6,928,30)
for x in rows:
 a,b=x['start'],x['end']
 label={'new':'НОВЫЙ ДУБЛЬ','reuse':'АНИМАЦИЯ','photo':'ФОТОГРАФИЯ'}[x['kind']]
 s+=line(a,b,'Mark',label+'    '+x['key'],6,1888,30)
 s+=line(a,b,'Mark',x['id']+'    /    '+x['at'],4,32,641)
 s+=line(a,b,'Note',x['title'],4,313,640)
 s+=line(a,b,'Note',x['cue'],4,992,640)
sub.write_text(s,encoding='utf-8-sig')
mov=o/'FromTheDeep_Compare_02_03.mp4'
tmp=c/'comp.mp4'
vf="[0:v]scale=960:540:flags=lanczos,setsar=1[l];[1:v]scale=960:540:flags=lanczos,setsar=1[r];[l][r]hstack=inputs=2,pad=1920:684:0:60:color=0x102126,drawbox=x=958:y=60:w=4:h=540:color=0x102126:t=fill,ass=compare.ass[v]"
run('-i',source,'-i',o/'FromTheDeep_03.mp4','-filter_complex_threads',4,'-filter_complex',vf,'-map','[v]','-map','0:a','-map','0:s','-c:v','libx264','-crf',17,'-preset','veryfast','-threads',6,'-c:a','copy','-c:s','copy','-disposition:s:0','0','-movflags','faststart',tmp)
if mov.exists():raise FileExistsError(mov)
tmp.replace(mov)
check(mov)
run('-ss','19.40','-i',mov,'-an','-frames:v',1,'-vf','scale=1390:-2','-q:v',2,c/'compare_qc.jpg')
