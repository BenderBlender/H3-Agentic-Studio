from picture import *
labels={'R2':'RelayVSR ×2','IC':'Regenerate 2K','R4':'RelayVSR ×4','Seed':'SeedVR2 ×2','original':'исходный дубль','03.1':'рисунок из 03.1'}
marks=[[0,106,'Утро и голос рассказчика'],[106,185,'Капля и две улики',130],[185,254,'Глобус и паучок',248],[254,309,'Пруд и лодка',258],[309,441,'Головастик у крючка',387],[441,473,'Провал сапога',441],[473,562,'Из глубины',514],[562,629,'Шляпа',598],[629,731,'Кот из шахты',662],[731,798,'Полёт лодки'],[798,825,'Корова и колокольчик'],[825,893,'Пожар на улице',886],[893,960,'Посадка',917],[960,1038,'Шаг на крыльце',990],[1038,1056,'Первый окрик',1050],[1056,1101,'Телефон и шнур'],[1101,1167,'Гараж',1153],[1167,1234,'Взгляд мамки',1220],[1234,1294,'Дядя Эрл',1287],[1294,1329,'Крупный план',1310],[1329,1404,'Страшно даже гиганту',1377],[1404,1462,'Семейное сходство'],[1462,1572,'Оборот рамки',1492],[1572,1665,'Нимб']]
def write_ui(stem):
    edl=json.loads(read(rev/(stem+'_edl.json')))['segments']
    cuts=[]
    for q,e in zip(rows,edl):
        assert q['id']==e['id']
        prefix=labels[e['method']]
        if e['method']!='03.1':
            r=min(r[2] for r in e['rectangles'])
            prefix=f"{e['key']} · {prefix}"
            if r<.995:prefix+=' · увеличение до '+f'{1/r:.2f}'.replace('.',',')+'×'
            if e['key'].startswith('Proof'):prefix+=' · один рисунок на весь план'
        cuts.append(dict(id=q['id'],title=q['title'],start=q['start'],end=q['end'],note=prefix))
    ui=read(work/'player.html').replace('__CUTS__',json.dumps(cuts,ensure_ascii=False)).replace('__MARKS__',json.dumps(marks,ensure_ascii=False)).replace('FromTheDeep_032.mp4',stem+'.mp4')
    (dst/'Watch.html').write_text(ui,encoding='utf8')
if __name__=='__main__':write_ui('FromTheDeep_032')