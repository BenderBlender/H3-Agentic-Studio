"""Original, frame-scored animation effects. Timebase 24fps, 48kHz stereo."""
from probe_audio import *
from functools import lru_cache
from scipy.ndimage import maximum_filter1d, uniform_filter1d
import json,csv,math
rng=np.random.default_rng(583032)
sr=48000
dest=o/'Cut032/Sound'
audio=old/'Sound'
voice,s=sf.read(audio/'Voice_level.wav',dtype='float32')
music,s=sf.read(audio/'Music_edit.wav',dtype='float32')
assert voice.shape==music.shape==(3328978,2) and s==sr
n=len(voice)
banks={name:np.zeros_like(voice) for name in ['Air','Foley','Gags']}
notes=[]
cache=lru_cache(None)(wav)
def amp(x):return 10**(np.float32(x)/20)
def N(t):return round(t*sr)
def tvec(d):return np.arange(N(d))/sr
def filt(y,f,kind='lowpass',order=2):
    return signal.sosfilt(signal.butter(order,f,btype=kind,fs=sr,output='sos'),y,axis=0)
def band(y,a,b):return filt(y,[a,b],'bandpass')
def unit(y):return y/(rms(y)+1e-9)
def noise(d,lo,hi):
    y=band(rng.normal(size=N(d)),lo,hi)
    return unit(y)
def env(t,attack=.002,release=.01):
    return np.sin(np.pi*.5*np.clip(t/attack,0,1))**2*np.sin(np.pi*.5*np.clip((t[-1]-t)/release,0,1))**2
def fade(y,attack=.002,release=.01):
    t=np.arange(len(y))/sr
    return y*env(t,attack,release)
def tone(d,freq,coefs=(1,),vib=0,vibrato=6,shape=0):
    t=tvec(d)
    f=np.interp(t,np.linspace(0,d,len(freq)),freq) if np.ndim(freq) else np.ones_like(t)*freq
    ph=np.cumsum((2*np.pi/sr)*f*(1+vib*np.sin(2*np.pi*vibrato*t)))
    z=sum(g*np.sin(ph*(i+1)) for i,g in enumerate(coefs))
    if shape:z=np.tanh(shape*z)
    return z
def roll(y,level):
    # Match each sound by its loudest 65ms, keep very short attacks in check.
    r=uniform_filter1d(y*y,min(N(.065),len(y)),mode='constant').max()**.5
    return y*amp(level)/max(r,np.max(np.abs(y))*.15,1e-8)
def add(frame,y,dbv,pan=0,desc='',bank='Gags',src='synth'):
    if not len(y):raise RuntimeError(desc)
    st=round(frame*2000)
    if st<0:y=y[-st:];st=0
    y=roll(y[:n-st],dbv)
    p=np.linspace(*pan,len(y)) if isinstance(pan,tuple) else pan
    a=(1+p)*np.pi/4
    banks[bank][st:st+len(y)]+=np.c_[np.cos(a)*y,np.sin(a)*y]*2**.5
    if desc:notes.append(dict(frame=round(frame,2),at=round(frame/24,4),duration=round(len(y)/sr,4),bus=bank,action=desc,source=src))
def take(f,key,a,b,level,p=0,speed=1,desc='',attack=.004,tail=.028,bus='Foley',hz=(43,12200)):
    z=cache(key)[N(a):N(b)].astype('float64')
    if speed!=1:z=signal.resample(z,round(len(z)/speed))
    z=fade(band(z,*hz),attack,tail)
    add(f,z,level,p,desc,bus,f'{key} {a:g}–{b:g} ×{speed:g}')
def slide(f,d,fr,level,pan=0,desc='',instrument='flute',atk=.02,rel=.05):
    t=tvec(d)
    h={'flute':(1,.13,.055,.017),'reed':(1,.34,.58,.15,.26,.09,.06,.04),'toot':(1,.86,.41,.26,.23,.13,.11,.08,.04,.03),'bass':(1,.34,.16,.14,.06,.04)}[instrument]
    z=tone(d,fr,h,.012,6)
    z+=noise(d,680,4300)*(.033 if instrument=='flute' else .052)*(.5+np.exp(-24*t))
    add(f,env(t,atk,rel)*z,level,pan,desc)
def impulse(d,hz,partials=(1,2.04,3.5),damping=7,hit=.15,lo=800,hi=6800,bend=0):
    t=tvec(d);z=np.zeros_like(t)
    for j,k in enumerate(partials):
        phi=2*np.pi*hz*k*(t+bend*(1-np.exp(-32*t))/32)
        z+=np.cos(phi+rng.uniform(-.3,.3))*np.exp(-damping*(1+j*.26)*t)/(1+j*.43)
    return fade(z+hit*noise(d,lo,hi)*np.exp(-190*t),.00045,min(.06,d*.36))
def hit(f,hz,lv,pan=0,desc='',kind='wood',d=None,bus='Gags'):
    h,r,dec,nz,lo,hi,b={
        'wood':(.24,(1,1.48,2.54,3.4),29,.78,520,5100,.12),
        'block':(.27,(1,2.23,3.8),22,.28,1300,5200,.1),
        'chime':(1.13,(1,2.01,2.73,3.92,4.53,6.05),4.5,.036,2600,6800,0),
        'tin':(.55,(1,1.51,1.89,2.55,3.74,4.15,5.7),10,.52,630,9200,.01),
        'cowbell':(.37,(1,1.37,2.6,2.85,3.3,4.6),14,.18,1800,6800,.007),
        'bass':(.63,(1,1.71,2.16,3.64),10,.29,150,1700,1.7),
        'pluck':(.55,(1,2.005,3.01,4.06,5.065,6.11),10,.12,310,1650,.09),
        'pop':(.105,(1,1.8,2.36),55,.1,600,2400,-.82),
        'glass':(.73,(1,1.011,2.54,2.49,3.8),6.5,.09,1200,7900,.001)
    }[kind]
    add(f,impulse(d or h,hz,r,dec,nz,lo,hi,b),lv,pan,desc,bus)
def swoop(f,d,lv,p=(0,0),desc='',base=570):
    t=tvec(d);u=t/d
    z=noise(d,160,750)+.53*noise(d,930,5000)*u+.28*tone(d,[2.4*base,1.7*base,.87*base,.4*base],(1,.24))
    z*=np.sin(np.pi*u)**2.7
    add(f,z,lv,p,desc,'Foley')
def spring(f,d,hz,lv,pan,desc=''):
    t=tvec(d)
    freq=hz*(1+.93*np.exp(-10*t)+.51*np.exp(-t*3.9)*np.cos(2*np.pi*(6.9*t-1.6*t*t)))
    phi=2*np.pi*np.cumsum(freq)/sr
    z=np.sin(phi)+.43*np.sin(phi*2.027)+.2*np.sin(phi*3.22)+.1*np.sin(phi*6.72)
    z=fade(z*np.exp(-4*t/d),.0018,.05)
    add(f,z,lv,pan,desc)
def pop(f,hz,lv,p=0,desc=''):
    t=tvec(.094)
    z=tone(.094,[hz*.43,hz*.83,hz*1.2,hz*1.33],(1,.12,.04))
    add(f,z*np.exp(-t*48)*env(t,.002,.014),lv,p,desc,'Foley')
def bubbles(f,d,count,lo,hi,lv,p1,p2):
    for u in np.sort(rng.uniform(0,d,count)):
        pop(f+u*24,rng.uniform(lo,hi),lv+rng.uniform(-6,1),rng.uniform(p1,p2))
def crunch(f,d,count,lv,p1,p2):
    for u in rng.uniform(0,d,count):
        tt=tvec(.06)
        hz=rng.uniform(300,2300)
        z=(noise(.06,640,7200)*.6+np.sin(2*np.pi*hz*tt))*np.exp(-tt*110)
        add(f+u*24,fade(z,.0005,.014),lv+rng.uniform(-6,2)-5*u/d,rng.uniform(p1,p2),bank='Foley')
def bed(f,end,bandpass,lv,desc,slow=1,fadein=.3,fadeout=.33):
    d=(end-f)/24
    for k in (-1,1):
        t=tvec(d)
        gain=np.interp(t,np.linspace(0,d,int(4+d*slow)),rng.uniform(.22,1.,int(4+d*slow)))
        z=noise(d,*bandpass)
        add(f,z*gain*env(t,fadein,fadeout),lv,k*.74,desc if k==-1 else '','Air')
def sky():
    bed(0,262,(270,1650),-48,'Лёгкий ветер в листве')
    take(0,'P01_B',.04,3.95,-32,(-.52,-.2),1.02,'Птицы в саду',.12,.38,'Air',(720,8400))
    take(78,'P18_B',1.03,3.45,-43,.46,.86,'Дальний ответ',.28,.34,'Air',(910,7500))
    bed(218,375,(125,1300),-44,'Пруд и ветер сквозь траву')
    take(252,'S03',.24,3.98,-34,(-.36,.18),.85,'Вода у борта',.16,.19,'Air')
    take(264,'P01_B',.21,3.85,-35,.47,.85,'Сверчки на берегу',.22,.4,'Air',(920,8000))
    bed(369,422,(87,450),-37,'Под водой',1.8,.08,.1)
    bed(415,448,(380,1800),-43,'Камыши',1.1,.12,.14)
    bed(439,508,(54,336),-34,'Гул под песком',2,.11,.45)
    bed(498,629,(120,1640),-37,'Брызги на берегу',3,.12,.25)
    take(564,'S03',.4,2.53,-39,.46,.86,'Мелкая рябь',.4,.5,'Air')
    bed(626,676,(82,370),-37,'Эхо глубокой шахты',1.4,.08,.2)
    bed(674,715,(183,1710),-42,'Поверхность пруда',1.8,.06,.17)
    bed(712,734,(65,284),-36,'Снова под водой',1.5,.08,.09)
    bed(728,799,(210,1000),-40,'Ветер над водой',1.5,.09,.3)
    bed(817,962,(96,1000),-43,'Главная улица')
    bed(878,965,(550,4300),-45,'Шипение обугленных досок',8,.08,.34)
    bed(954,1037,(350,2600),-43,'Воздух на крыльце',1.7,.12,.36)
    bed(1055,1406,(190,1350),-46,'Тихий двор во время ссоры',1.37,.05,.24)
    take(1138,'P01_B',.18,3.62,-42,(-.31,-.64),.92,'В паузе слышны птицы',.24,.34,'Air',(1030,8700))
    take(1341,'P18_B',1.19,3.47,-45,-.62,.93,'Далёкий пересвист',.12,.35,'Air',(950,7000))
    bed(1400,1478,(240,1300),-44,'Деревянный гараж')
    bed(1460,1664,(350,2100),-49,'Возвращение под дерево',1.2,.36,.69)
    take(1587,'P01_B',.17,3.36,-38,(.32,.55),1.045,'Возвращение утренних птиц',.69,.82,'Air',(810,8400))
def garden():
    take(1,'P05',.23,1.27,-34,(-.7,.08),.81,'Ветки расходятся',.1,.27,'Foley',(900,9600))
    hit(27,1567.98,-35,.05,'Блик на нимбе','chime',.6)
    hit(52,196,-32,-.12,'Папаша косится','pluck')
    hit(83,146.83,-32,.17,'Взгляд опускается','pluck')
    slide(108,.49,[760,710,580,435,330],-33,(.15,-.1),'Капля сползает по кувшину')
    pop(123.2,797,-24,.04,'Капля повисла')
    hit(127.8,784,-29,0,'Блик становится носом','glass',.4)
    hit(151,392,-29,-.32,'Глобус','block')
    hit(156.5,493.88,-29,.33,'Рамка','block')
    hit(188,146.83,-33,0,'Пружина взведена','pluck')
    take(188,'P04',.24,1.36,-33,.14,1.19,'Скрип шарнира')
    hit(201,1568,-34,0,'Звёздочка на шве','chime',.46)
    take(209.8,'P04',1.379,1.83,-22,0,1.16,'Щелчок замка')
    swoop(212,.36,-31,(-.1,-.68),'Левая половинка')
    swoop(212.2,.38,-32,(.12,.68),'Правая половинка',700)
    take(220,'P04',1.96,2.51,-25,.1,1.3,'Корпус открылся')
    spring(222,.75,161,-25,0,'Гамак пружинит')
    hit(243.8,784,-28,-.065,'Один глаз','block')
    hit(245.4,1046.5,-26,.08,'Второй глаз','block')
    slide(245.6,.22,[1120,1530,1460],-29,0,'Писк проснувшегося паучка',atk=.006)
    take(281,'P07',2.7,3.51,-35,-.18,.88,'Волна у лодки')
    take(308,'P05',.03,1.42,-26,(-.19,.44),1.12,'Бубба раздвигает камыш')
    take(326,'P07',2.45,3.77,-32,.23,.84,'Сапоги в воде')
    take(351,'P05',1.773,2.225,-28,(.32,-.14),1.19,'Потрескивает катушка')
    pop(364,711,-29,-.39,'Поплавок')
    pop(367,516,-31,-.38)
    bubbles(371,1.72,12,620,2200,-39,-.59,.66)
    slide(377,.47,[510,620,784,900],-34,(-.45,0),'Подплывает головастик')
    hit(391.6,1174.66,-30,-.04,'Звон крючка','glass',.34)
    take(401,'P06',3.035,3.63,-28,(.22,-.26),1.36,'Головастик разворачивается')
    take(415,'P07',2.7,3.68,-33,.18,1.23,'Поднялся поплавок')
    take(432,'S04',.22,1.34,-27,.04,1.29,'Две короткие ноты тубы',.025,.13,'Gags')

def pond():
    take(444,'P19',.36,3.74,-23,(-.25,-.14),2.07,'Рассыпается край шахты, нога уходит в воду')
    crunch(447,.63,27,-31,-.5,.07)
    hit(448,318,-26,-.27,'Трещина под носком','wood')
    hit(452,168,-27,-.21,'Ломается корка','wood')
    slide(450.7,.65,[735,704,616,525,380,266,198],-23,(-.27,-.22),'Провал сапога, свист вниз',rel=.1)
    bubbles(455,.86,13,230,1180,-29,-.47,.11)
    hit(463,61,-24,-.22,'Первый толчок снизу','bass')
    take(468,'P14_B',.17,1.9,-31,0,1.11,'Глубокий рокот',.18,.3,'Foley',(39,408))
    take(473,'S08',1.18,2.53,-27,(-.32,.09),1.38,'Лодку приподняло')
    take(480,'P04',.39,1.29,-33,.12,.66,'Борт скрипит')
    take(484,'P08',1.51,3.38,-26,0,1.44,'Под лодкой сопит что-то огромное',.08,.25)
    hit(496,244,-25,.15,'Зрачок','pluck')
    take(500,'S05',.62,3.15,-25,(-.21,.12),1.14,'Вода обрушивается с плеч',.11,.44)
    take(507,'P10',.34,1.7,-31,.55,.78,'Каскад брызг',.08,.41)
    take(515,'S08',1.53,2.4,-31,-.42,.52,'Волна у берега',.12,.4)
    # A bass-reed growl and slow, throaty brassy sweep.
    d=1.16;t=tvec(d)
    base=91+47*np.sin(t*2.8)+9*np.sin(2*np.pi*18*t)
    p=2*np.pi*np.cumsum(base)/sr
    z=np.tanh(2*np.sin(p)+.94*np.sin(2.03*p)+.45*np.sin(.49*p))*noise(d,73,330)
    z=band(z,90,1700)+.41*np.cos(p)+.28*np.sin(3*p)
    add(542,z*env(t,.092,.34),-21,(.08,.18),'Годзилла открывает пасть','Foley')
    slide(545,.83,[117,165,151,123,85],-26,.13,'Медный рык','toot',.09,.13)
    take(572,'S06',1.06,1.8,-32,-.22,1.16,'Рука к полям шляпы')
    swoop(584,.43,-34,(-.25,-.46),'Взмах шляпой',380)
    take(599,'S06',1.14,1.64,-30,-.2,1.31,'Шорох соломы')
    hit(607,219,-27,-.25,'Шляпа к груди','block')
    hit(614,110,-30,-.16,'Ответная нота','pluck')
    take(628,'S07',.807,1.83,-28,0,1.12,'Камешек идёт вниз')
    slide(630,.55,[645,570,418,270,170],-31,0,'Падение в шахту')
    take(641,'S07',3.009,4.95,-25,(-.02,.2),1.27,'Навстречу поднимаются пузыри')
    bubbles(647,1.31,14,570,1920,-33,-.15,.28)
    slide(649,1.23,[143,167,214,266,353,418,489,639,930],-29,(0,.18),'Подъём фигурки, свист навстречу')
    take(675,'P10',.331,1.49,-25,(.13,-.24),1.56,'Выстрел из воды')
    pop(677,675,-22,.03,'Пробка')
    for f,hz,p in [(682,784,-.08),(685,880,.02),(689,1174.66,.16)]:hit(f,hz,-27,p,'Фарфоровый перезвон' if f==682 else '','chime',.4)
    take(698,'P10',1.85,2.96,-24,(-.04,.19),1.36,'Кот шлёпнулся в воду')
    hit(705,1568,-28,.09,'Кивок лапкой','glass',.48)
    hit(709.4,1174,-30,.11,'','glass',.47)
    take(715,'P19',2.24,3.46,-28,.16,1.67,'Водоворот закрывает кадр')
    slide(716,.57,[209,162,119,87],-27,0,'Последняя нота из глубины','reed',.05,.13)
def street():
    take(730,'P08',1.54,3.51,-25,-.08,1.68,'Сердитое сопение',.05,.13)
    take(748,'S08',1.177,2.67,-24,(-.52,.62),1.3,'Стряхивает лодку с водой')
    swoop(747.3,.42,-23,(-.46,.76),'Рывок головой',320)
    hit(752.2,287,-24,.17,'Днище отрывается','wood')
    slide(754,.99,[350,454,784,989,1050,1002],-26,(.06,.68),'Полёт лодки','flute',.04,.17)
    take(775,'P11',.26,2.68,-28,(.55,-.49),2.11,'Свист над бортом',.19,.23,'Foley',(130,2650))
    swoop(781,.6,-27,(-.44,.6),'Верёвка хлещет вправо',1010)
    hit(791,355,-25,.22,'Швартов натянут','pluck',.21)
    # Compressed open vowel via shifting harmonics, for the abrupt end of the cow's moo.
    t=tvec(.61);hz=np.interp(t,[0,.07,.24,.42,.61],[139,205,218,165,108])
    phase=2*np.pi*np.cumsum(hz+3.2*np.sin(t*48))/sr
    z=sum(np.sin(i*phase)*(.22/i+.73*np.exp(-((hz*i-498)/147)**2)+.47*np.exp(-((hz*i-888)/190)**2)) for i in range(1,14))
    add(798.2,fade(z,.06,.047),-26,(-.55,.2),'Оборванное мычание')
    hit(800,703,-27,-.45,'Колокольчик коровы','cowbell')
    hit(807,742,-30,-.06,'','cowbell')
    take(814,'P04',1.376,1.66,-23,.23,.78,'Челюсти захлопнулись')
    hit(817,121,-23,.12,'Челюсти','wood')
    slide(818,.27,[367,303,175,108,164],-24,.11,'Глоток','reed',.009,.045)
    pop(821,330,-26,.1)
    hit(823.2,701,-26,.09,'Колокольчик запоздал','cowbell')
    take(826.5,'P12',.71,2.55,-29,.12,2.26,'Набирает воздух',.08,.18)
    slide(830,.75,[175,196,251,350,477,595],-29,.08,'Заряд по гребню','reed',.16,.06)
    take(845,'S10',.72,3.3,-25,(.35,-.5),1.33,'Выдох слева от башни',.07,.25)
    take(862,'P13',.28,2.25,-28,(.11,-.63),1.51,'Вихрь у карниза',.09,.29)
    hit(871,95,-25,-.45,'Удар в край крыши','bass')
    crunch(873,.87,46,-31,-.7,.23)
    for j,h in enumerate((453,320,171,122)):hit(874+j*2,h,-31+j*.65,-.55+j*.1,'Щепки' if not j else '','wood')
    take(876,'P14_B',3.45,3.98,-25,-.37,.88,'Обрушение крыши')
    hit(890,600,-31,-.63,'Упал обломок','tin')
    crunch(888,1.3,31,-39,-.76,-.21)
    take(901,'P04',.32,1.36,-29,.39,1.24,'Кряхтит крыша')
    slide(909,.41,[116,134,178,239],-28,.14,'Подготовка прыжка','bass',.071,.048)
    swoop(916.5,.39,-26,(-.32,.1),'Обратный замах',240)
    slide(919.4,.57,[431,512,659,564,323,167,84],-21,.19,'Подошвы вверх, посадка вниз','flute',.035,.055)
    take(925.8,'P14_B',3.46,3.999,-21,.24,1.06,'Басовый удар посадки')
    hit(931,59,-23,.14,'Большой барабан','bass',.65)
    take(929,'P15',2.41,2.87,-22,.13,.84,'Удар о доски')
    crunch(930,.92,57,-31,-.19,.76)
    for i,k in enumerate([113,184,232,105,181,131]):hit(931+i*1.44,k,-26-i*.98,.48-i*.1,'Дерево трещит' if not i else '','wood')
    take(933.2,'P14_B',1.64,3.16,-29,.24,1.4,'После удара',.07,.29,'Foley',(43,470))
    slide(938,.67,[316,291,246,176,146,126],-26,.43,'Башня кренится','toot',.064,.11)
    hit(952,677,-26,.52,'Звездочка на башне','tin',.29)
    hit(956,462,-30,.52,'','tin',.19)

def porch():
    take(966.3,'P04',1.358,1.825,-24,.06,.98,'Щёлкнула дверная щеколда')
    take(968,'P17',.25,.95,-24,(.1,-.46),1.38,'Петли сетчатой двери')
    swoop(968,.38,-28,(.07,-.43),'Рывок двери',345)
    hit(974.1,160,-24,-.45,'Дверь в стену','wood')
    for j,h in enumerate([777,585,640,849,551,863,682,593,840]):
        hit(975+j**1.19*1.35,h,-29-j*.83,.52+.1*(j%2),'Связка жестянок' if not j else '','tin',.28)
    hit(981,99,-25,-.1,'Первый шаг','bass',.31)
    swoop(986,.38,-24,(.52,-.04),'Подошва идёт к зрителю',272)
    take(991.5,'P15',.53,1.55,-20,.09,1.25,'Тапок обрушивается на крыльцо')
    hit(995,66,-21,.05,'Бочка на удар тапка','bass')
    hit(995.4,155,-22,.02,'Доска','wood')
    spring(996,.39,151,-26,.04,'Розовый тапок сжат')
    hit(999,501,-26,.56,'Взлетевший бидон','tin')
    hit(1005,347,-25,.64,'Бидон об пол','tin',.36)
    hit(1009,465,-31,.59,'','tin',.29)
    hit(1014,103,-25,-.24,'Второй шаг','wood')
    hit(1022,86,-26,.21,'Стоп','bass',.34)
    # Clear space before and during the first shout.
    take(1026,'P12',.9,1.77,-33,0,2.31,'Вдох',.06,.09)
    swoop(1053.3,.21,-29,(.44,-.23),'Палец указывает на Буббу',850)
    hit(1056.3,438,-28,-.16,'Испуг','block')
    take(1067,'P16',1.236,1.86,-23,.27,1.42,'Схватил трубку')
    take(1076,'P17',.21,.86,-30,(.33,-.25),1.48,'Скрип трубки')
    spring(1086.6,.45,259,-22,(.34,-.16),'Провод натянулся')
    take(1093.2,'P17',1.587,2.39,-21,.05,1.74,'Телефон падает на ящик')
    for k in range(2):hit(1096.5+k*1.05,1168+k*267,-27-k*1.1,.17,'Звонки дрогнули' if not k else '','chime',.27)
    swoop(1112.4,.29,-30,(.4,-.5),'Нацелилась на гараж',708)
    hit(1133,245,-32,-.34,'Указание','pluck',.3)
    take(1155,'P04',.33,1.11,-32,0,1.3,'Скрип ворот в паузе',.08,.12)
    take(1180,'S06',1.15,1.61,-39,-.09,1.09,'Разводит руками')
    hit(1216,131,-31,.17,'Мамка замерла','pluck',.29)
    slide(1227,.29,[122,150,160],-33,.03,'Закипает','reed',.03,.035)
    swoop(1240.4,.22,-26,(.56,-.34),'Рука вылетает',760)
    hit(1244,362,-31,-.12,'Второй приказ','wood')
    hit(1279,597,-30,-.28,'Зажмурился','block')
    spring(1283.3,.45,355,-25,-.26,'До него дошло')
    swoop(1295.7,.2,-30,(.41,-.07),'Взмах бигуди',880)
    hit(1299,623,-35,.27,'Щелчок бигуди','tin',.18)
    take(1330,'S06',1.103,1.761,-33,-.27,.78,'Отшатнулся')
    take(1352,'P04',.31,1.09,-36,-.4,.99,'Присел от страха',.055,.1)
    slide(1372,.77,[145,134,119,91],-30,.06,'Уже страшно и Годзилле','bass',.1,.14)
    take(1387,'S04',.19,1.365,-25,.14,1.65,'Басовый ответ труса',.039,.112,'Gags')
def family():
    take(1405,'S06',1.067,1.74,-35,-.23,1.13,'Оба поднимают руки')
    swoop(1419,.29,-34,(-.3,.17),'Двойной жест',452)
    slide(1426,.16,[340,502,452],-27,-.23,'Нос сына','reed',.016,.034)
    slide(1430.8,.18,[254,377,339],-27,.23,'Нос Эрла','reed',.017,.036)
    hit(1441,392,-31,-.08,'Одинаковое выражение','pluck')
    hit(1459,294,-32,.18,'Шутка на повторе','pluck')
    hit(1462,784,-32,-.14,'Тот же блик на старой фотографии','glass',.51)
    take(1490.6,'P18_B',.36,.92,-26,-.2,1.29,'Фиксатор рамки')
    swoop(1493,.47,-25,(-.45,.47),'Рамка вращается',1270)
    hit(1500,2349.32,-30,0,'Блик на ребре','chime',.39)
    take(1505.5,'P18_B',3.59,3.958,-24,.07,1.05,'Рамка защёлкивается')
    hit(1508.4,196,-26,0,'Оборот','wood')
    for j,hz in enumerate([392,493.88,587.33]):hit(1511+j*2.28,hz,-32+j*.82,(-.13+.12*j),'Ответ на две ноты пролога' if not j else '','pluck')
    hit(1572,783.99,-29,.12,'Нимб','glass',.71)
    take(1580.4,'S20',1.07,1.7,-28,-.1,1.05,'Палец тронул нимб')
    slide(1588,.54,[505,480,415,390,362],-32,-.13,'Приподнял как шляпу')
    hit(1604,783.99,-27,-.14,'Возвращение на место','chime',1.57)
    hit(1606.2,1174.66,-31,.04,'','chime',1.24)
    hit(1608.5,1567.98,-33,.11,'','chime',1.45)
def space(y,d,amt):
    # Short diffuse returns behind the direct hits. Keep transients in the centre.
    t=tvec(d)
    result=np.empty_like(y)
    for k in range(2):
        ir=band(rng.normal(size=len(t)),265,6100)*np.exp(-7*t/d)
        ir[:N(.016+k*.004)]=0
        ir/=np.linalg.norm(ir)
        result[:,k]=signal.oaconvolve(.75*y[:,k]+.25*y[:,1-k],ir,mode='full')[:len(y)]
    return y+amt*result
def export(name,z):
    assert np.max(abs(z))<1,name
    sf.write(dest/(name+'.wav'),z,sr,subtype='PCM_24')
    print(name,'rms',round(float(db(rms(z))),1),'peak',round(float(db(np.abs(z).max())),1))
def master():
    sky();garden();pond();street();porch();family();sweeten()
    # Smooth dialogue-dependent attenuation, only on the effects and never on the voice.
    v=uniform_filter1d(np.mean(voice**2,axis=1),N(.068))**.5
    env_voice=uniform_filter1d(maximum_filter1d(np.clip((db(v)+37)/17.,0,1),N(.056)),N(.097))
    for key,raw in banks.items():
        z=filt(raw,42,'highpass')
        if key!='Air':
            z=space(z,.41 if key=='Gags' else .35,.138 if key=='Gags' else .084)
            z=z-band(z,1200,4150)*.22*env_voice[:,None]
            z=amp(-2.15*env_voice[:,None])*z
        else:z*=amp(-.65*env_voice[:,None])
        z=filt(z,13800)
        z*=amp({'Air':1.15,'Foley':.4,'Gags':1.55}[key])
        z[-N(.32):]*=np.linspace(1,0,N(.32))[:,None]
        banks[key]=z.astype(np.float32)
        export(key,banks[key])
    sfx=sum(banks.values())
    export('Effects',sfx)
    export('Voice',voice)
    bg=music*amp(-.85)
    export('Music',bg)
    for name,g in [('Mix',0),('Mix_soft',-3.8)]:
        z=voice+bg+amp(g)*sfx
        export(name,z)
    ls=sorted(notes,key=lambda k:k['frame'])
    with (dest/'Cues.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f,delimiter=';')
        w.writerow(['Кадр от нуля','Секунда','Длительность','Слой','Событие','Источник'])
        w.writerows([list(i.values()) for i in ls])
    (dest/'Cues.json').write_text(json.dumps(ls,ensure_ascii=False,indent=1),encoding='utf8')
    print(len(ls),'cues')

def sweeten():
    # The two tiny ascending notes answer each other across the cut.
    slide(62,.102,[586,490],-35,.04,'Короткий скос глаз','reed',.005,.028)
    hit(170,392,-34,.16,'Рамка и глобус вместе','pluck',.23)
    hit(202,2349,-38,.02,'','glass',.39)
    d=.43;t=tvec(d)
    add(227.3,fade(noise(d,169,790)*(.5+.5*np.sin(2*np.pi*t*28)) + .72*tone(d,[102,134,178,155],(1,.41,.27)),.1,.081),-32,0,'Тихий храп жильца')
    hit(488,143,-30,-.18,'Борт вздрогнул','wood')
    hit(517,74,-28,.17,'Грудь вышла из воды','bass')
    # Articulated, very short snarl without a quoted film recording.
    d=.77;t=tvec(d)
    f=np.interp(t,[0,.1,.3,.56,.77],[84,162,212,126,74])*(1+.11*np.sin(2*np.pi*(20*t-6*t*t)))
    ph=2*np.pi*np.cumsum(f)/sr
    growl=np.tanh(1.3*np.sin(ph)+.48*np.sin(3.043*ph)+.25*noise(d,100,760))
    res=band(growl,390,1150)+.3*band(growl,1810,2300)
    add(545.5,env(t,.07,.14)*res,-28,(.03,.23),'Хрип в рыке','Foley')
    # Two tin ticks on the waving paw.
    hit(696,926,-32,.03,'Шарнир кошачьей лапки','block',.078)
    hit(711,931,-33,.04,'','block',.078)
    # A little pile of clapboards lands after the weight. Match the planks to the next step.
    for j in range(4):
        hit(934.9+2.73*j,194-j*22,-29-j*1.3,.38-.05*j,'Доски осыпаются после удара' if j==0 else '','block',.152)
    take(993,'P15',2.415,2.9,-25,.08,.86,'Тяжесть шага на том же звуке досок')
    hit(1003.5,953,-30,.53,'Звенит ручка','cowbell',.19)
    for j in range(4):
        hit(1082+1.18*j,379+j*61,-31+j,.26-.047*j,'Витки провода' if j==0 else '','pluck',.11)
    for j in range(3):
        hit(1093.9+j*1.1,1078+256*(j%2),-31+j*.65,.12+j*.09,'Молоточек звонка' if not j else '','chime',.19)
    hit(1219.3,519,-33,.21,'Ответный прищур','block',.16)
    hit(1279.4,455,-32,-.2,'','wood',.16)
    take(1371,'S06',1.131,1.51,-33,.11,.73,'Шорох при отступлении')
    hit(1431.7,294,-32,.15,'Нос в унисон жесту','block',.127)
if __name__=='__main__':master()