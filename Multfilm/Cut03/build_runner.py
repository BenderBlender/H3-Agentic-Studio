from pathlib import Path
w=Path(__file__).absolute().parent
src=(w.parent/'film_run.py').read_text('utf-8-sig')
src=src.replace('parents[1]','parents[2]').replace('FromTheDeep_Film_01','FromTheDeep_Cut03')
src=src[:src.index('prev=')]+src[src.index('tmp='):]
src=src[:src.index('def execute(')]+'''def inputs(name):
    assert re.fullmatch('P[0-9][0-9](?:_[A-Za-z0-9]+)?',name)
    v=load(out/'Takes.json')
    assert v['mode']=='draft_only' and not v['draft']['spark'] and v['refine']['spark']
    assert not v['draft']['distance_attention'] and not v['refine']['distance_attention']
    shot=next(s for s in v['shots'] if s['id']==name[:3]).copy()
    if name!=name[:3]:
        shot.update(load(out/'Prompts'/f'{name}.json'))
    prompt=out/shot['prompt']
    refs=[out/p for p in shot['refs']]
    assert sha(prompt)==shot['prompt_sha256']
    assert [sha(p) for p in refs]==shot['ref_sha256']
    assert 1<=len(refs)<=9 and shot['render_frames']==96
    assert all('<Picture '+str(i+1)+'>' in prompt.read_text('utf8') for i in range(len(refs)))
    return shot,prompt,refs
def execute(name,ctrl,channel):
    shot,prompt,refs=inputs(name)
    frames=shot['render_frames']
'''+src[src.index('    prefix=dst/name'):]
src=src.replace("'--ref',str(ref)","*[arg for r in refs for arg in ('--ref',str(r))]").replace("sha256_ref=sha(ref)","sha256_refs=[sha(p) for p in refs]")
src=src.replace("m['references'][0]['sha256']!=sha(ref)","[r['sha256'] for r in m['references']]!=meta['sha256_refs']")
src=src.replace("req=dict(draft_profile=", "req=dict(draft_seed=shot['seed_proposed'],draft_dynamic_cfg=True,draft_cfg_base=1.1,draft_cfg_schedule='0.9 1.1 3.0 0.0',cfg=1,refine_steps=8,draft_profile=")
src=src[:src.index("if __name__=='__main__':")]
(w/'runner.py').write_text(src+(w/'runner_tail.txt').read_text('utf8'),encoding='utf8')
