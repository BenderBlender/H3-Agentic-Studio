from pathlib import Path
import re
d=Path(__file__).resolve().parent
base=d.parent/'Cut03'
def read(n):return (base/n).read_text(encoding='utf-8-sig')
def write(n,s):(d/n).write_text(s,encoding='utf8')
def paths(s):return s.replace('FromTheDeep_Cut03','FromTheDeep_Film_03')
cuts="""441|До дна|Fall1|1.013,.5,.5>1.016,.5,.5|Под водой на мгновение видны две опоры. Головастик замечает дрожание песчинок у левого края кадра.|Низкая деталь. Песок ещё цел. Держать правый сапог на месте.|19
447|Трещина|Fall2|1.016,.5,.5>1.025,.42,.55|Под носком сапога слева начинает расходиться песок. Прорываются первые пузырьки.|Лёгкое снижение за носком. Вторая нога служит ориентиром.|19
454|Ушло из-под ног|Fall3|1.025,.42,.55>1.048,.36,.73|Край осыпается, носок летит в чёрную дыру. Пятка запаздывает, резина собирается гармошкой.|Вдоль ноги к провалу, оставить видимым край шахты.|19
462|Пруд стал глубже|Fall4|1.048,.36,.73>1.057,.30,.76|Сапог слева скрылся до голени, правый упёрся в песок. Головастик удирает. Вниз уходит галька, вверх рвутся пузыри.|На потоке пузырей перенестись к лодке. Буббу целиком не затягивает.|19
473|Подсекает весь пруд|@473|"""
write('cuts.txt',read('cuts.txt').replace('454|Подсекает весь пруд|@454|',cuts))
write("takes.txt",read('takes.txt').rstrip()+"""
19|Fall1,Fall2,Fall3,Fall4|the two short legs of one standing angler, sealed inside glossy dark bottle-green rubber chest waders with integrated boots|One underwater close shot. At 0.00 both heavy boots are planted side by side on solid golden sand as in <Picture 1>, shins entering from above. Keep the boot on the RIGHT of the screen firmly grounded at this exact spot for the entire shot. At 0.23 the ground cracks only under the boot on the LEFT of the screen, granular sand crumbles inward with bubbles as in <Picture 2>. At 0.55 this boot loses support and drops abruptly toe first into the widening dark circular shaft, heel following, as in <Picture 3>. Track down a handspan with the falling leg while keeping both legs visible. By 0.94 the boot on the LEFT is hidden up to the shin by the near lip of the deep opening as in <Picture 4>. The shin remains attached and visible above the rim, rubber folds compress, weight transfers onto the stationary right boot. The leg stops there. Tiny stones tumble down into the dark, bubbles surge up past the green shin and the black tadpole darts off left by 1.30. Hold the precarious stance. No stepping, jumping, walking or climbing out, no detached shoe, no additional legs. Stay below water. No people visible above the knees.|A muffled sandy rumble and a rising stream of bubbles.
""")
write("prepare.py",read('prepare.py').replace('matching pair of noses"""','matching pair of noses\nLet the shallow bottom suddenly give way under just one planted boot"""').replace('the back print"""','the back print\nthe initial planted feet|the sand cracking|the sudden slip|the arrested fall"""').replace('))==18','))==19').replace("else 'Музыка и пауза'","else 'Музыка и пауза'"))
s=paths(read('montage.py')).replace("glob('*.png')","glob('Fall.png')").replace("if not (o/'Frames'/'Fish1.png').exists()","if not (o/'Frames'/'Fall1.png').exists()").replace("tile=6x10:","tile=8x8:").replace("scale=288:162","scale=248:140").replace("FromTheDeep_03_Animatic","FromTheDeep_031_Animatic")
write("montage.py",s)
s=read('viewer.html').replace('FromTheDeep_03_Animatic','FromTheDeep_031_Animatic').replace('Раскадровка 03','Раскадровка 03.1').replace('18 новых','19 новых').replace('>60<','>64<').replace('<a href="Compare_02_03.mp4">Сравнить 02 и 03 ↗</a>','<a href="Bubba_031.mp4">Новая сцена ↗</a>')
s=re.sub(r'option value="(\d+)"',lambda m:f'option value="{int(m[1])+(4 if int(m[1])>15 else 0)}"',s)
write("viewer.html",s)
write("test.cjs",read('test.cjs').replace(',60)',',64)').replace('all 60','all 64').replace("'21'","'25'").replace("'C22'","'C26'"))
write("verify.py",read('verify.py').replace('03_Animatic','031_Animatic').replace('==60 and len(takes)==18','==64 and len(takes)==19'))
s=read('notes.py').replace("original=c/'Director_Proposal.md'",r"original=Path(r'V:\Tela_Cache\FromTheDeep_Cut03\Director_Proposal.md')").replace('03_Animatic','031_Animatic').replace('[Сравнение](../Compare_02_03.mp4)','[Провал сапога](../Bubba_031.mp4)').replace('постановка версии 03. В ней 60','постановка версии 03.1. В ней 64').replace('941 кадр взят','922 кадра взяты').replace('573 кадров','592 кадров').replace('18 отдельных','19 отдельных').replace('16:\'Поклёвка\',22:','16:\'Внезапная глубина\',20:\'Поклёвка\',26:').replace("28:'Лодка","32:'Лодка").replace("39:'Кто","43:'Кто").replace("48:'Оговорка","52:'Оговорка").replace("55:'Семейный","59:'Семейный").replace('Из этой же воды поднимается глаз','Короткие ноги объясняют глубину пруда, и тут же дно уходит из-под одного сапога. Движение вниз даёт встречный толчок вверх. Из этой же воды поднимается глаз').replace('- **P08–P10.**','- **P19.** Под сапогом слева проваливается дно, носок исчезает первым. Левая часть кадра уходит вниз, правая служит опорой. Не принять дубль с шагом в готовую яму, оторванной ступнёй или провалом обеих ног.\n- **P08–P10.**')
write('notes.py',s)
