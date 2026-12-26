"""Two post hoc explanations. The model never sees the event labels recorded by this script."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from schema import ARMS,check
from readout import q,clashes,cell_votes
from replay_dev import fork,intervention

CASES=((973030000,'start',0,12),(973030002,'zero',1,7))
def fields(g):
    return [(g>>s)&7 for s in (0,3,6,9,12)]
def explain(seed,phase,k,rep):
    w=q.w.World(seed)
    events=[w.first(),*q.background(w),*intervention(w,'noisy',phase if k else 'side')]
    m,_,_,_,specs=next(t for t in fork(w) if t[1:4]==('noisy',phase,k))
    pat,y,frames=specs[0]
    check(pat=='11','Unexpected probe')
    result=dict(seed=seed,phase=phase,k=k,rep=rep,d=w.d,truth=y,changes=[])
    sums=[0.]*len(ARMS)
    def describe(rec):
        t,a,g=rec
        return dict(event=t,local=fields(g),outcome=a,observer_pattern=events[t-1].pattern)
    for i,(c,g) in enumerate(zip(m.cells,q.w.packets(frames[rep],m.episode+1),strict=True)):
        if not g:
            continue
        vs,_=cell_votes(c,g,m.episode)
        for j,v in enumerate(vs):
            sums[j]+=v
        row=dict(zip(ARMS,vs,strict=True))
        if row['ordered']==row['witness']:
            continue
        records=q.unique_records([c.records(a,m.episode) for a,_ in q.m.addresses(g)])
        new,old=[r for r in records if q.compatible(g,r[2])][:2]
        others=[r for r in records if r[0]<new[0] and r[1]==0 and q.compatible(new[2],r[2])
                and clashes(old[2],r[2])]
        changed=clashes(old[2],new[2])
        check(changed or others,'Unjustified output')
        result['changes'].append(dict(cell=i,query=fields(g),old=describe(old),new=describe(new),
            clash=changed,example=describe(others[0]) if others else None,
            ordered=row['ordered'],witness=row['witness']))
    result['z']={name:total/16 for name,total in zip(ARMS,sums,strict=True)}
    return result

def run(repo,out):
    for name,digest in q.SOURCE.items():
        check(sha256((repo/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==digest,name)
    q.initialize(repo)
    cases=[explain(*a) for a in CASES]
    with out.open('xb') as f:
        f.write((json.dumps(cases,indent=2)+'\n').encode())
if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('repo',type=Path)
    p.add_argument('output',type=Path)
    opt=p.parse_args()
    run(opt.repo.resolve(),opt.output)
