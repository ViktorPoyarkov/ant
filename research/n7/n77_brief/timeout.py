"""Proof of concept. Count only elapsed episodes and actually observed effects.
For DEV only. Generate a sparse log. All rows up to and including alarm are identical
to their parent trajectory in raw/actions.csv.gz, as are all steps in the absence of alarm.
"""
import argparse, csv, gzip, hashlib, json
from itertools import groupby
from pathlib import Path
from common import DEV, require, intent
from simulate import tape, episode, q, digest, fork, live, predict
from restart import READERS

HORIZON=96
BURST=8
TRIALS=('blind','learn')
FIELDS=('seed','reader','variant','k','alarm','before','z','intent','take','observed','after','live_end')

def onset(rows):
    stale=0
    for j,r in enumerate(rows,1):
        stale=0 if r['observed'] in ('1','-1') else stale+1
        if stale==HORIZON:return j
    return None

def process(seed,reader,rows,meta):
    name=reader+'_cut_chosen'
    seq=[r for r in rows if r['branch']==name and r['phase']!='unchanged']
    require(len(seq)==256,'Incomplete parent')
    when=onset(seq)
    if when is None or when>=256:return
    w=q.w.World(seed)
    m=q.p.Trial(w,'N77')
    require(q.m.LONG==HORIZON and q.m.BLOCK==BURST,'Lifetime or block mismatch')
    for e,_,_ in tape(w,'warm'):episode(m,e,True)
    require(digest(m)==meta['warm'],'Warm start')
    def event(r):
        return q.w.Event(r['pattern'],tuple(bytes.fromhex(r['frame'])),int(r['delta']),int(r['delay']))
    for r in seq[:when]:episode(m,event(r),r['observed']!='')
    require(live(m)==0,'Timeout too short')
    for variant in TRIALS:
        model=fork(m)
        temp=int(seq[when-1]['after'])
        for k,r in enumerate(seq[when:],when+1):
            ev=event(r)
            before=temp+int(r['shock'])
            z=predict(model.cells,ev.frame,model.episode+1)[reader]
            want=intent(before,z,'cut')
            forced=k<=when+BURST
            take=int(forced or want)
            show=variant=='learn' if forced else bool(want)
            if variant=='blind':
                require(z==0 and not want,'Unexpected recovery')
            temp=before+take*ev.delta
            episode(model,ev,show)
            yield (seed,reader,variant,k,when,before,z,want,take,ev.delta if show else '',temp,
                   live(model) if k==256 else '')

def run(repo,raw,out):
    require(not out.exists(),'Output exists')
    for f,h in q.SOURCE.items():
        require(hashlib.sha256((repo/f).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==h,f)
    q.initialize(repo)
    with gzip.open(raw/'actions.csv.gz','rt',encoding='ascii',newline='') as afp, \
         (raw/'states.jsonl').open() as sfp,out.open('x',newline='') as fp:
        writer=csv.writer(fp,lineterminator='\n')
        writer.writerow(FIELDS)
        groups=groupby(csv.DictReader(afp),key=lambda r:int(r['seed']))
        for seed,(sid,records),doc in zip(DEV,groups,sfp,strict=True):
            trace=json.loads(doc)
            require(seed==sid==trace['seed'],'DEV networks expected')
            rows=[r for r in records if r['branch'] in ('H_cut_chosen','witness_cut_chosen')]
            for reader in READERS:writer.writerows(process(seed,reader,rows,trace))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('repo','raw','out'):p.add_argument(k,type=Path)
    a=p.parse_args()
    run(a.repo.resolve(),a.raw,a.out)
