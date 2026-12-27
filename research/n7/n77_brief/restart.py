"""Exploratory continuation on DEV endpoints with no live nonzero measurement.
Run after scoring the main experiment. No selection uses a future result.
"""
import argparse, csv, gzip, hashlib, json
from itertools import groupby
from pathlib import Path
from common import DEV, require, intent
from simulate import tape, episode, q, digest, fork, live, predict

READERS=('H','witness')
TRIALS=('wait','withhold','reveal')
FIELDS=('seed','reader','variant','t','pre_shock','shock','before','pattern','frame','delay',
        'delta','z','intent','take','seen','after','active_boundary')

def recover(seed,reader,rows,meta):
    name=reader+'_cut_chosen'
    states={h['phase']:h for h in meta['history'] if name in h['branches']}
    if states['flip']['active_next']!=0:return
    w=q.w.World(seed)
    m=q.p.Trial(w,'N77')
    for e,_,_ in tape(w,'warm'):episode(m,e,True)
    for h in ('familiar','swap','return','flip'):
        require(digest(m)==states[h]['pre'],'Bad origin')
        for r in rows:
            if r['branch']!=name or r['phase']!=h:continue
            e=q.w.Event(r['pattern'],tuple(bytes.fromhex(r['frame'])),int(r['delta']),int(r['delay']))
            episode(m,e,r['observed']!='')
            last=int(r['after'])
        require(digest(m)==states[h]['post'],'Failed to reconstruct memory')
    require(live(m)==0,'Endpoint not depleted')
    # Three new independent tape segments in the final (inverted) regime.
    steps=[]
    for j in range(3):
        steps.extend((event._replace(delta=-event.delta),wind) for event,wind,_ in tape(w,'restart'+str(j)))
    opened=[]
    for variant in TRIALS:
        model=fork(m)
        temp=last
        for t,(event,wind) in enumerate(steps[:136],1):
            prior=temp
            before=prior+wind
            z=predict(model.cells,event.frame,model.episode+1)[reader]
            want=intent(before,z,'cut')
            if t<=8:
                take=int(variant!='wait')
                show=variant=='reveal'
            else:
                take=want
                show=bool(want)
            temp=before+take*event.delta
            episode(model,event,show)
            if variant!='reveal':
                require(z==0 and want==0,'Unexpected spontaneous prediction')
            if t==8:opened.append(temp)
            yield (seed,reader,variant,t,prior,wind,before,event.pattern,bytes(event.frame).hex(),
                   event.delay,event.delta,z,want,take,event.delta if show else '',temp,
                   live(model) if t in (8,104,136) else '')
    require(len(set(opened))==1,'Pulse block changed net temperature')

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
            for reader in READERS:writer.writerows(recover(seed,reader,rows,trace))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('repo','raw','out'):p.add_argument(k,type=Path)
    a=p.parse_args()
    run(a.repo.resolve(),a.raw,a.out)
