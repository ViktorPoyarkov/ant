"""New mixed networks. Shuffled multiplicity is an offline diagnostic only."""
import csv,json,argparse
from pathlib import Path
from random import Random
from itertools import product
from statistics import fmean
from array import array
from concurrent.futures import ProcessPoolExecutor
from signal_probe import mixed,contrast,FULL,CFG
from levels import levels
from pilot import trace,send
from ant.n63.receiver import measure,calibrate
from ant.n6.policy import guarded
from ant.n6.evaluation import span

SEEDS=range(95000,95064)
ARMS=('fixed_AAA','gate_ABA','three_ABA')
FIELDS=('brier','positive','negative','return_positive','change_positive')

def permute(x,y,rng):
    """Move joint multiplicities among live ticks of the same binary OR address."""
    a,b=0,0
    for i,j in ((0,1),(1,0),(1,1)):
        live=(~x[0] if i else x[0])&(~y[0] if j else y[0])&FULL
        idx=[]
        while live:
            bit=live&-live
            idx.append(bit)
            live^=bit
        order=idx.copy()
        rng.shuffle(order)
        for u,v in zip(idx,order):
            if u&x[2]:a|=v
            if u&y[2]:b|=v
    xx=(x[0],FULL^(x[0]|a),a)
    yy=(y[0],FULL^(y[0]|b),b)
    assert all((x[i]&y[j]).bit_count()==(xx[i]&yy[j]).bit_count() for i,j in product(range(3),repeat=2))
    return xx,yy

def score(p,stream,mode,rng=None):
    e=p.env
    n=2 if mode=='or' else 3
    tables={i:array('H',[0])*(8*n*n) for i in p.links[e.site]}
    loss=[0.]*5
    count=[0]*5
    for t,(b,states) in enumerate(zip(e.calibration+e.future,p.calibration+p.baseline,strict=True)):
        j=t-len(e.calibration)
        msg=[r[1] if r else None for r in states]
        masks=(span(j,e.back,1024),span(j,e.start,1024))
        if j>=0:
            msg[e.site]=stream[j]
            tp=b.truth[0].bit_count()
            for h,v in enumerate((128,tp,128-tp,*[(m&b.truth[0]).bit_count() for m in masks])):
                count[h]+=v
        for i,q in tables.items():
            x,y=levels(p.links,i,msg,n)
            if mode=='sham':
                x,y=permute(x,y,rng)
            idx=0
            for k,cue in enumerate(states[i][0]):
                for a,z,own in product(x,y,(FULL^cue,cue)):
                    mask=a&z&own
                    if mask:
                        total=mask.bit_count()
                        hits=mask&b.truth[k]
                        pos=hits.bit_count()
                        if j>=0:
                            prob=(1+q[idx+1])/(2+q[idx])
                            u,v=(1-prob)**2,prob**2
                            loss[0]+=(pos*u+(total-pos)*v)/2
                            if k==0:
                                loss[1]+=pos*u
                                loss[2]+=(total-pos)*v
                                for w,m in enumerate(masks):
                                    loss[w+3]+=(hits&m).bit_count()*u
                        q[idx]+=total
                        q[idx+1]+=pos
                    idx+=2
            assert idx==len(q)
    return {k:a/(4*b) for k,a,b in zip(FIELDS,loss,count,strict=True)}

def job(seed):
    p=mixed(seed)
    e=p.env
    i=e.site
    rec=trace(e,p.banks[i],'ABA')
    g=guarded(rec,CFG['selection']['parameters'])
    outputs=([r[i][1] for r in p.baseline],g.messages,send(p,g,rec,'three'))
    rows=[]
    for arm,stream in zip(ARMS,outputs,strict=True):
        ref,digest=measure(p,calibrate(p),{},{i:stream},1)
        old=score(p,stream,'or')
        assert all(abs(ref[k]-old[k])<1e-12 for k in ('brier','return_positive','change_positive'))
        real=score(p,stream,'levels')
        shams=[score(p,stream,'sham',Random(f'votes:{seed}:{j}')) for j in range(4)]
        fake={k:fmean(d[k] for d in shams) for k in FIELDS}
        for name,values in [('or',old),('levels',real),('sham',fake)]:
            rows.append(dict(seed=seed,case=arm,model=name,tape_sha256=e.signature,messages_sha256=digest,**values))
    return rows

def summary(rows):
    d={(r['case'],r['model'],r['seed']):r for r in rows}
    assert len(d)==len(rows)==len(SEEDS)*9
    result={}
    for arm in ARMS:
        means={m:{k:fmean(d[arm,m,s][k] for s in SEEDS) for k in FIELDS} for m in ('or','levels','sham')}
        gains={m+'_minus_levels':{k:contrast([d[arm,m,s][k]-d[arm,'levels',s][k] for s in SEEDS])
                                   for k in FIELDS} for m in ('or','sham')}
        result[arm]=dict(means=means,**gains)
    result['both_primary']=all(result['fixed_AAA'][m+'_minus_levels']['brier']['low']>0 for m in ('or','sham'))
    result['three_minus_gate_levels']={k:contrast([d['three_ABA','levels',s][k]-d['gate_ABA','levels',s][k] for s in SEEDS]) for k in FIELDS}
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('folder',type=Path)
    parser.add_argument('--workers',type=int,default=6)
    args=parser.parse_args()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        rows=[r for group in pool.map(job,SEEDS) for r in group]
    with (args.folder/'replication.csv').open('w',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0],lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
    res=summary(rows)
    (args.folder/'replication.json').write_bytes((json.dumps(res,indent=2,sort_keys=True,allow_nan=False)+'\n').encode())
    print('Primary checks',res['both_primary'])
