from finish import *
import soundfile as sf
def verify_film(stem):
    film=o/(stem+'.mp4')
    fta=load(o/'Review'/(stem+'_verified.json'))
    src=load(o/'Review'/(stem+'_sources.json'))
    from collections import Counter
    streams=fta['streams']
    assert sha(film)==fta['sha256']
    assert len(src)==19 and (streams[0]['width'],streams[0]['height'],streams[0]['nb_frames'])==(1344,756,'1665')
    assert sum(len(s['indices']) for s in src.values())==592
    pcm=run('-xerror','-i',film,'-map','0:a','-ac',1,'-ar',48000,'-f','f32le','-',ret=True)
    y=np.frombuffer(pcm,dtype='float32')
    mix,rate=sf.read(old/'Sound/Mix.wav',dtype='float32')
    if mix.ndim==2:mix=mix.mean(axis=1)
    assert rate==48000 and len(mix)==3328978 and len(y)>=len(mix)
    corr=float(np.corrcoef(mix,y[:len(mix)])[0,1]);assert corr>.99
    samples=[json.loads(l) for l in read(o/'Logs/resources.jsonl').splitlines() if l.strip()]
    data=[]
    for logfile in sorted((o/'Logs').glob('P*_2*.json')):
        q=load(logfile)
        if not q.get('verified'):continue
        nm=q['shot']
        mem=[s for s in samples if s['take']==nm and not s['wait']]
        peaks=[json.loads(l)['temperature'] for l in read(logfile.with_name(logfile.stem+'_thermal.jsonl')).splitlines() if l.strip()]
        wf=load(o/f'Drafts/{nm}.regenerate/workflow.json')
        assert not wf['draft_spark'] and wf['refine_spark'] and not wf['draft_sigma_refiner']
        assert wf['draft_profile']=='turbo_8step_dynamic_cfg' and wf['draft_vae_encode']=='fp16'
        assert len(mem)>=5
        data.append(dict(id=nm,selected=src[nm[:3]]['take']==nm,seed=wf['draft_seed'],seconds=q['seconds'],started=q['started'],preflight_free_mib=min(p['free_mib'] for p in mem[-5:]),temperature_max=max([p for p in peaks if p is not None] or [0]),warnings=[a for a in q['perf'] if '[tela:perf:warn]' in a]))
    data.sort(key=lambda a:a['started'])
    assert sum(q['selected'] for q in data)==19
    report=dict(sha256=fta['sha256'],aac_packets=fta['original_audio_packets'],srt=fta['subtitles_equal'],audio_correlation_at_zero=corr,selected_frames=592,reused_frames=922,photo_frames=151,generated=len(data),selected=sum(q['selected'] for q in data),temperature_max=max(q['temperature_max'] for q in data),seconds=sum(q['seconds'] for q in data),takes=data)
    save(o/'Review'/'Verification.json',report)
    print({k:v for k,v in report.items() if k!='takes'})
    print(Counter(a for q in data for a in q['warnings']))
    return src
def player(stem,src):
    im=read(o/'REVIEW.html')
    rows=json.loads(im.split('const data=',1)[-1].split(',q=data.shots',1)[0])
    new=rows['shots'];actions=[]
    for x in new:
        if x['id']=='C45':
            x.update(origin=[993,1038],source='@993',move='1.32,.52,.97>1.52,.49,.1',camera='От опорной ноги к глазам. 45 исходных кадров сжаты до 34.')
        if x['id']=='C44':x['flip_x']=True
        if x['kind']=='new':
            tag=x['key'];v=src[tag];name=v['take']; t=takes[tag]
            x['key']=name;x['action']=v['notes']
            a=x['start']-t['start'];idx=v['indices'][a:a+x['frames']]
            x['camera']=f"Кадры {idx[0]}–{idx[-1]} из {name}. В монтаж вошло {len(idx)} к."
            if x['id']=='C09':x['camera']+=' Укрупнение на глаза паучка.'
            p=inputs(name)
            x['refs']=p[0]['refs'];rows['prompts'][name]=read(p[1])
        actions.append([x['id'],x['at'],x['out'],x['start'],x['end'],x['frames'],x['title'],x['key'],x['role'],x['cue'],x['action'],x['camera']])
    with (o/'Review'/'FinalCut.csv').open('w',encoding='utf-8-sig',newline='') as f:
        csvout=csv.writer(f,delimiter=';')
        csvout.writerow(['№','Вход','Выход','Первый кадр','Первый кадр следующего плана','Кадров','Событие','Выбранный материал','Голос','Текст','Действие','Монтаж'])
        csvout.writerows(actions)
    save(o/'Review/FinalTimeline.json',new)
    html=read(w/'viewer.html')
    html=html.replace('Из глубины · Режиссёрская раскадровка 03','Из глубины · Монтаж 03.1').replace('Раскадровка 03.1<br>Аниматик','Монтаж 03.1<br>Фильм').replace('FromTheDeep_031_Animatic.mp4',stem+'.mp4')
    html=html.replace('Bubba_031.mp4','Bubba_Final.mp4').replace('Новая сцена ↗','Провал сапога ↗').replace('Review/Board/','Review/'+stem+'/').replace('href="Cut.csv"','href="Review/FinalCut.csv"').replace('href="Text/H3.md">Промпты','href="Review/QC.md">Отчёт')
    html=re.sub('<p class="note">Жёлтые.*?</p>','<p class="note">Жёлтым отмечены новые дубли, бирюзовым — материал из версии 02, коралловым — фотографии. Фрагменты одного дубля могут идти подряд без склейки. Выберите план для повтора или сравните его с аниматиком.</p>',html)
    html=html.replace('Новые рисунки','Новые дубли').replace('>Анимация</button>','>Из версии 02</button>').replace("new:'Рисунок',reuse:'Анимация'","new:'Новый дубль',reuse:'Из версии 02'").replace('19 новых дублей в плане','19 новых дублей в фильме')
    html=html.replace('Дубль на 4 секунды. При монтаже берём нужные фазы. Референсы приведены в порядке подачи в H3.','Исходник длится четыре секунды. Ниже показаны рисунки в порядке подачи в H3.').replace('>Камера и монтаж<','>Монтаж<')
    html=html.replace('<div class="row reg"><select','<div class="row reg"><button id="switch">Показать аниматик</button><select')
    js="""let prev=false;
$('switch').onclick=()=>{if(v.readyState<1)return;const at=v.currentTime,playing=!v.paused;v.pause();clearLimit();prev=!prev;v.src=prev?'FromTheDeep_031_Animatic.mp4':'MOVIE';$('switch').textContent=prev?'Вернуться к фильму':'Показать аниматик';$('switch').classList.toggle('on',prev);v.addEventListener('loadedmetadata',()=>{v.currentTime=at;if(playing)v.play().catch(()=>{});},{once:true})};"""
    html=html.replace('</script>',js.replace('MOVIE',stem+'.mp4')+'\n</script>').replace('__DATA__',json.dumps(rows,ensure_ascii=False).replace('</','<\\/'))
    (o/'FILM.html').write_text(html,encoding='utf8')
    run('-ss','12.875','-i',o/(stem+'.mp4'),'-t','10.541666667','-map','0:v','-map','0:a','-c:v','libx264','-threads',4,'-crf',14,'-preset','fast','-c:a','aac','-b:a','256k','-movflags','+faststart',o/'Bubba_Final.mp4')
    assert metadata(o/'Bubba_Final.mp4')[0]['nb_frames']=='253'
if __name__=='__main__':
    target=sys.argv[1];player(target,verify_film(target))
