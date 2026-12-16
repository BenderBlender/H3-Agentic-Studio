"""Prepare a new name for an unsuccessful take without replacing any earlier version."""
import argparse
from runner import inputs, out, sha, load
from montage import save,read
import re
def create(name,seed,why,prompt=None,refs=None):
    if not re.fullmatch('P[01][0-9]_[A-Za-z0-9]+',name):raise ValueError('Use a new name, for example P19_B')
    shot,p,rr=inputs(name[:3]);shot=shot.copy()
    tag=out/'Prompts'/name
    if tag.with_suffix('.txt').exists() or tag.with_suffix('.json').exists():raise FileExistsError(tag)
    if not seed or seed==shot['seed_proposed'] or not why.strip():raise ValueError('Use a different positive seed and explain the concrete issue')
    if (out/'Drafts'/(name+'_draft.mp4')).exists():raise FileExistsError(name)
    text=read(p) if not prompt else read(prompt)
    if refs:rr=[out/'Frames'/(r+'.png') for r in refs]
    assert 1<=len(rr)<=9 and all(f.is_file() and f.resolve().parent==out/'Frames' for f in rr)
    assert {int(x) for x in re.findall(r'<Picture (\d+)>',text)}==set(range(1,len(rr)+1))
    assert all(k+':' in text for k in ['subject_definitions','summary','retention_analysis','detailed_description','overall_soundscape','non_diegetic_music'])
    p=tag.with_suffix('.txt');p.write_text(text,encoding='utf8')
    shot.update(id=name,reason=why,seed_proposed=seed,refs=[f.relative_to(out).as_posix() for f in rr],ref_sha256=[sha(f) for f in rr],prompt=p.relative_to(out).as_posix(),prompt_sha256=sha(p))
    save(tag.with_suffix('.json'),shot);inputs(name)
    print('Prepared alternative',name)
if __name__=='__main__':
    from pathlib import Path
    ap=argparse.ArgumentParser()
    ap.add_argument('name');ap.add_argument('seed',type=int);ap.add_argument('reason')
    ap.add_argument('--prompt',type=Path);ap.add_argument('--refs',nargs='+')
    p=ap.parse_args()
    create(p.name,p.seed,p.reason,p.prompt,p.refs)
