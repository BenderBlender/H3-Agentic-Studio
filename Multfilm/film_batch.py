"""Continue the approved series in order, without overlapping native jobs."""
from film_run import out, logs, root, load, dst, execute, ThermalController, temperatures, shutil, tmp
from pathlib import Path
import json, time, os, sys
from film_review import review, assemble
order=['S05','S16','S18','S17','S15','S13','S14','S12','S01','S02','S03','S04','S06','S07','S08','S09','S10','S11','S19','S20']
def latest(name):
    records=sorted(logs.glob(name+'_2*.json'))
    return load(records[-1]) if records else {}
def note(msg):
    print(msg,flush=True)
    with (logs/'queue.log').open('a',encoding='utf8') as log:
        print(time.strftime('%Y-%m-%d %H:%M:%S'),msg,file=log)
def update(n,status):
    job=dict(time=time.strftime('%Y-%m-%d %H:%M:%S'),current=n,state=status,completed=[s for s in order if (dst/(s+'_draft.mp4')).exists()],queue=order)
    (logs/'queue.json').write_text(json.dumps(job,indent=2),encoding='utf8')
def run():
    for sid in order:
        if (out/'PAUSE').exists():
            note('Paused before '+sid);update(sid,'paused');return
        record=latest(sid)
        if record.get('status')=='running':
            note('Waiting for active '+sid)
            update(sid,'waiting')
            while record.get('status')=='running':
                if (out/'PAUSE').exists():return
                time.sleep(10)
                try:record=latest(sid)
                except json.JSONDecodeError:continue
            time.sleep(1)
            record=latest(sid)
            if record.get('status')!=0:raise RuntimeError((sid,record.get('status')))
        if not record.get('verified'):
            if (dst/(sid+'_draft.mp4')).exists():raise RuntimeError('Check existing '+sid)
            update(sid,'rendering')
            note('Rendering '+sid)
            ctrl=ThermalController(lambda:temperatures(shutil.which('nvidia-smi')))
            ctrl.start(load(root/'studio_config.json').get('gpu_auto_thermal',True))
            try:
                channel=ctrl.connect(0,tmp)
                if not channel:raise RuntimeError('No thermal channel')
                execute(sid,ctrl,channel)
            finally:ctrl.close()
            record=latest(sid)
        assert record['verified'] and record['status']==0
        update(sid,'checking')
        if not (out/'Review'/(sid+'_sound.mp4')).exists():review(sid)
        note('Ready '+sid+' in '+str(record['seconds'])+' s')
    update('all','assembling')
    if not (out/'Film_Draft_01.mp4').exists():assemble({})
    update('all','done')
    note('Assembly ready')
if __name__=='__main__':
    try:run()
    except BaseException as e:
        note('Stopped '+repr(e));raise
