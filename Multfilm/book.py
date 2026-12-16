from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import simpleSplit
from pypdf import PdfReader
for key,file in [('roman','georgia'),('hero','georgiab'),('quote','georgiai'),('text','segoeui'),('bold','segoeuib'),('tc','consolab')]:
    fm.registerFont(TTFont(key,'C:/Windows/Fonts/'+file+'.ttf'))
ink='#112b2c'
sea='#204347'
paper='#FFF5DE'
rust='#9B3B29'
gold='#FFC662'
slate='#42605B'
white='#FFFFF0'
def box(x,y,w,h,color):
    c.setFillColor(HexColor(color));c.rect(x,H-y-h,w,h,fill=1,stroke=0)
def line(x,y,t,f='text',s=17,col=ink,right=False):
    c.setFillColor(HexColor(col));c.setFont(f,s)
    (c.drawRightString if right else c.drawString)(x,H-y,t)
def para(x,y,w,t,f='text',s=17,col=ink,ld=None,maxrows=99):
    parts=simpleSplit(t,f,s,w)
    assert len(parts)<=maxrows,(t,len(parts))
    for row in parts:
        line(x,y,row,f,s,col)
        y+=ld or s*1.33
    return y
def pic(file,x,y,w,h):
    c.drawImage(str(T/(file+'.jpg')),x,H-y-h,w,h)
def bar(title):
    box(0,0,X,H,paper)
    box(0,0,X,62,ink)
    line(32,40,'Из глубины','hero',24,paper)
    line(236,39,title.upper(),'bold',13,gold)
    line(X-32,40,f'{c.getPageNumber():02}    /    24','tc',16,paper,True)
X,H=1280,800
path=O/'Storyboard.pdf'
c=canvas.Canvas(str(path),pagesize=(X,H),pageCompression=1)
c.setTitle('Из глубины  •  Сценарий и раскадровка')
c.setAuthor('Multfilm  /  Режиссёрский превиз')
box(0,0,X,H,ink)
pic('S17',0,0,X,720)
box(0,532,X,268,ink)
line(42,578,'РИСОВАННАЯ КОМЕДИЯ      /      ВОСТОЧНЫЙ ТЕХАС      /      ВЕРСИЯ 01','bold',15,gold)
line(39,669,'Из глубины','hero',86,paper)
line(45,723,'Папаша оставил после себя две бредовые идеи. Для доказательства первой понадобился Годзилла.','quote',22,paper)
line(45,760,'Для второй хватило одной мамкиной фразы.','quote',22,paper)
line(1232,602,'01:18.804','tc',31,gold,True)
line(1232,640,'20 ШОТОВ     /     24 КАДРА В СЕКУНДУ','bold',15,paper,True)
line(1232,670,'СТАТИЧНЫЙ ПРЕВИЗ     /     ДО TELA','bold',15,paper,True)
c.showPage()
bar('Режиссёрское решение')
line(32,125,'У кого в Техасе громче голос?','hero',41)
pic('Godzilla',32,154,710,473)
line(32,671,'Две крайние позы Годзиллы','hero',25)
para(32,706,692,'Силуэт взят с афиши, характер — с листа поз. Годзиллу выдают вертикальная посадка, мощные руки, короткая морда, ломаный гребень и синий выдох. Лодка слетает в S08 и больше не появляется.',s=17,maxrows=4)
for i,(a,b) in enumerate([('01–04    Две идеи','Зритель видит два пальца, но узнаёт лишь первую теорию. Бытовая мера глубины работает ровно до того, как в кадр попадают сапоги Буббы.'),('05–11    Годзилла','Привычная лодка вдруг становится головным убором. После медленного выхода из пруда монтаж ускоряется до четырёх ударов подряд.'),('12–17    Кто здесь главный','Музыка уступает голосу мамки. На имени Эрла смотрим на сына, а на последнем окрике — на Годзиллу за его спиной.'),('18–20    Вторая догадка','Сходство сына и Эрла замечает сам зритель. Затем два пальца становятся итогом опыта, а папаша возвращает сыну салют.')]):
    y=184+i*142
    line(778,y,a,'hero',23,rust)
    para(778,y+32,459,b,s=17,ld=23,maxrows=5)
c.showPage()
for q in shots:
    bar(q['id']+'     /     '+q['act'])
    line(32,124,q['title'],'hero',36)
    line(1248,122,q['in_time']+'  —  '+q['out_time']+'    /    '+str(round(q['seconds'],3)).replace('.',',')+' с','tc',21,rust,True)
    pic(q['id'],32,155,784,441)
    box(32,596,784,138,ink)
    line(54,626,q['who'].upper() if q['who']!='Кода' else 'МУЗЫКАЛЬНАЯ КОДА  /  БЕЗ РЕПЛИКИ','bold',13,gold)
    para(54,661,737,q['line'],'quote',21,paper,26,3)
    line(848,174,'КАМЕРА','bold',14,rust)
    y=para(848,207,393,q['camera'],'bold',19,ink,25,2)
    line(848,y+24,'ДЕЙСТВИЕ','bold',14,rust)
    y=para(848,y+56,392,q['action'],s=18,ld=24,maxrows=9)
    line(848,y+22,'ПРОВЕРИТЬ НА ЧЕРНОВИКЕ','bold',14,rust)
    y=para(848,y+52,395,q['check'],s=17,col=slate,ld=22,maxrows=6)
    assert y<622,(q['id'],y)
    box(848,625,399,2,'#CCBFA6')
    line(848,658,f"Монтаж  [{q['start']}, {q['end']})  ·  {q['frames']} кадр.",'tc',17)
    line(848,687,f"Дубль  {q['render_frames']} кадр.   /   Запас  {q['discard_tail']}",'tc',17)
    line(848,720,f"Frames/{q['id']}.png   +   Tela/{q['id']}.txt",'tc',16,rust)
    line(32,774,'Ключевая поза внутри шота. Вход и выход указаны по фонограмме, граница выхода исключается.','text',14,slate)
    line(1248,774,'ПРЕВИЗ   /   01','bold',13,slate,True)
    c.showPage()
bar('Выбор постановки')
line(32,124,'Восемь раундов C+ и проверка финала','hero',34)
para(32,164,1204,decision_intro,s=16,ld=20,maxrows=3)
line(32,226,rubric,'bold',16,rust)
for i,(topic,old,u,v,t,pick,why) in enumerate(picks):
    y=255+i*57
    if i%2==0:box(32,y,1216,55,'#F2E5CB')
    line(46,y+34,str(i+1).zfill(2) if i<8 else '+','tc',19,rust)
    line(96,y+34,topic,'bold',17)
    line(312,y+34,pick,'hero',19,rust)
    para(370,y+23,863,why,'text',16,ink,20,2)
c.showPage()
bar('Монтажный лист')
line(32,118,'На проверку режиссёру','hero',33)
line(1242,115,'24 кадра/с    ·    1892 кадра    ·    78,804 с звука','tc',17,rust,True)
for i,q in enumerate(shots):
    col=i%5;row=i//5
    x=32+col*245;y=143+row*154
    pic(q['id'],x,y,230,129.375)
    line(x,y+146,q['id']+'   '+q['in_time'],'tc',15)
line(32,780,'Для просмотра со звуком откройте PREVIS.html. Все тексты для Tela находятся в папке Tela.','text',14,slate)
c.save()
rr=PdfReader(path)
assert len(rr.pages)==24 and all(q['title'] in rr.pages[i+2].extract_text() for i,q in enumerate(shots))
print('Book',len(rr.pages))
# Static review plates for the timing reel
X,H=1600,900
c=canvas.Canvas(str(T/'tmp/pdfs/reel.pdf'),pagesize=(X,H))
segments=[]
for i,q in enumerate(shots):
    phases=[(q['id'],q['frames'])]
    if i==3:phases=[('boots',95),('S04',q['frames']-95)]
    if i==4:phases=[('dock',65),('S05',q['frames']-65)]
    for im,n in phases:
        segments.append(n)
        box(0,0,X,H,ink)
        line(33,53,'Из глубины','hero',33,paper)
        line(297,51,'ПРЕВИЗ     /     '+q['act'].upper(),'bold',17,gold)
        line(1565,52,q['in_time']+'   —   '+q['out_time'],'tc',23,paper,True)
        pic(im,32,82,1088,612)
        box(1120,82,448,612,paper)
        line(1147,130,q['id']+'    /    20','tc',23,rust)
        y=para(1147,181,392,q['title'],'hero',31,ink,39,2)
        y=para(1147,y+22,394,q['camera'],'bold',19,rust,27,2)
        y=para(1147,y+36,391,q['action'],'text',23,ink,32,10)
        assert y<695,(i,y)
        line(35,752,('БЕЗ РЕПЛИКИ' if q['who']=='Кода' else q['who'].upper()),'bold',18,gold)
        para(35,804,1510,q['line'],'quote',34,paper,44,2)
        box(32,881,1536,4,sea)
        box(32,881,1536*(i+1)/20,4,gold)
        c.showPage()
c.save()
save(T/'segments.txt','\n'.join(map(str,segments)))
