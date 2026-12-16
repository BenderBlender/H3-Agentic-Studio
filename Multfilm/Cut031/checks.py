"""CPU-only smoke tests for the queue interlock, editorial selection, and retake metadata."""
from unittest.mock import patch
import tempfile
from pathlib import Path
import json
import guard,finish,runner,retake
g=dict(studio=[],gpu_jobs=[],workers=[],busy=7,free_mib=21500,temp_c=53,ram_gib=70,disk_gib=140)
assert guard.reasons(g)==[]
for reason in [dict(gpu_jobs=[[1,'tela_thermal.exe']]),dict(workers=[[2,'tela_flow run']]),dict(busy=67),dict(temp_c=80),dict(ram_gib=19),dict(free_mib=8000),dict(disk_gib=10),dict(studio=[dict(active=False,system_busy=False,paused=False,pending=2)])]:
    assert guard.reasons({**g,**reason})
with guard.exclusive():
    try:
        with guard.exclusive():raise AssertionError('second lock accepted')
    except RuntimeError:pass
series=[{'wait':[]}]*3+[{'wait':['other worker']}]+[{'wait':[]}]*5
statuses=[]
with patch.object(guard,'sample',side_effect=series) as clips,patch.object(guard.time,'sleep'),patch.object(guard,'check_dirs') as checks:
    assert guard.clear_to_start('check',lambda st,z:statuses.append(st))
    assert clips.call_count==9 and checks.call_count==1 and statuses==['checking','waiting','checking']
with tempfile.TemporaryDirectory(dir=guard.tmp,prefix='retake-check-') as folder:
    tmp=Path(folder)
    (tmp/'Frames').mkdir();(tmp/'Prompts').mkdir()
    for f in [guard.out/'Takes.json',guard.out/'Prompts/P19.txt',*(guard.out/'Frames').glob('Fall*.png')]:
        (tmp/f.relative_to(guard.out)).write_bytes(f.read_bytes())
    with patch.object(runner,'out',tmp),patch.object(retake,'out',tmp):
        retake.create('P19_TEST',584119,'Retake path test')
        x,p,refs=runner.inputs('P19_TEST')
        assert x['seed_proposed']==584119 and len(refs)==4 and x['id']=='P19_TEST'
        assert runner.inputs('P19')[0]['seed_proposed']==583019
        try:
            retake.create('P19_TEST',584119,'collision')
            raise AssertionError('overwrite')
        except FileExistsError:pass
selection=json.loads((guard.out/'Review/Selection.json').read_text('utf8'))
for tag,t in finish.takes.items():
    ix=finish.order(t,selection['takes'][tag])
    assert len(ix)==t['screen_frames'] and all(0<=x<96 for x in ix)
assert len(finish.order(finish.takes['P19'],dict(map=[[0,3],[5,20],[31,57]])))==32
print('PASS: wait thresholds, lock, clock-independent five sample check, retake isolation, selection and retime')
