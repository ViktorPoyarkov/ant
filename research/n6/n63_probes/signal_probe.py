"""Exploratory factorial, reusing the pilot only. All learned sender banks stay frozen."""
import argparse,csv,json
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from statistics import fmean
from types import SimpleNamespace
from pilot import CFG,IDS,crossed
from summarize import contrast,readfile
from ant.n6.world import world,message,FULL
from ant.n63.sender import table
from ant.n63.receiver import incoming,block_score
from ant.n5repair.simulation import read_block
from ant.n5.a1.core import neighbours

def mixed(seed):
    links=neighbours(CFG['side'])
    # crossed only needs the set of trained sites, links and the raw environments.
    views={k:SimpleNamespace(env=world(CFG,seed,k)) for k in ('rare','clear','noisy')}
    r=views['rare']
    r.links=links
    sites=set(links[r.env.site])
    sites.update(j for i in links[r.env.site] for j in links[i])
    r.banks=[True if i in sites else None for i in range(len(links))]
    return crossed(seed,views)

def two(a,b,c,d):
    return (a&b)|(c&d)|((a|b)&(c|d))

def trial(seed):
    prep=mixed(seed)
    env=prep.env
    receivers=prep.links[env.site]
    sources=sorted({i for r in receivers for i in prep.links[r]})
    periods=env.calibration+env.future
    original=prep.calibration+prep.baseline
    limit=[min(.5,2*(1+sum(b.truth[k].bit_count() for b in env.train))/(2+len(env.train)*128)) for k in range(2)]
    rows=[]
    for mode in ('fixed','relative'):
        streams=[]
        caches={i:{} for i in sources}
        pulses=[0,0]
        for t,(b,states) in enumerate(zip(periods,original,strict=True)):
            msg=[None]*len(prep.links)
            for i in sources:
                bank,strong=prep.banks[i]
                if mode=='fixed':
                    msg[i]=states[i][1]
                else:
                    cache=caches[i]
                    flags=[0,0]
                    for j,code in enumerate(b.inputs[i]):
                        if code not in cache:
                            cache[code]=tuple(int(p>=v) for p,v in zip(bank.predict_frozen(code),limit,strict=True))
                        x,y=cache[code]
                        flags[0]|=x<<j
                        flags[1]|=y<<j
                    msg[i]=message(flags,strong,b.ties[i])
                if t>=len(env.calibration):
                    for k in (0,1):
                        pulses[k]+=msg[i][k].bit_count()
            streams.append(msg)
        for readout in ('or','two'):
            tables={r:table(False) for r in receivers}
            total=pos=neg=0.
            for t,(b,states,msg) in enumerate(zip(periods,original,streams,strict=True)):
                for r in receivers:
                    heard=incoming(prep.links,r,msg) if readout=='or' else tuple(two(*(msg[i][k] for i in prep.links[r])) for k in (0,1))
                    if t<len(env.calibration):
                        read_block(tables[r],states[r][0],heard,b.truth,True)
                    else:
                        v=block_score(tables[r],states[r][0],heard,b.truth,(FULL,0),1)
                        total+=v[0]
                        pos+=v[3]
                        neg+=v[5]
            n=sum(b.truth[0].bit_count() for b in env.future)
            rows.append(dict(seed=seed,model=mode+'_'+readout,tape_sha256=env.signature,
                             brier=total/(4*4096),positive=pos/(4*n),negative=neg/(4*(4096-n)),
                             ac=pulses[0]/len(sources),bd=pulses[1]/len(sources),n=n))
    return rows

def analyze(rows,folder):
    d={(r['seed'],r['model']):r for r in rows}
    assert len(d)==len(rows)==4*len(IDS)
    base={r['seed']:r for r in readfile(folder/'pilot.csv') if r['case']=='mixed_AAA' and r['model']=='fixed'}
    for s in IDS:
        r=d[s,'fixed_or']
        assert abs(base[s]['brier']-r['brier'])<1e-12 and base[s]['tape_sha256']==r['tape_sha256']
    names=['fixed_or','fixed_two','relative_or','relative_two']
    metrics=['brier','positive','negative','ac','bd']
    means={m:{k:fmean(d[s,m][k] for s in IDS) for k in metrics} for m in names}
    delta={m+'_minus_'+b:{k:contrast([d[s,m][k]-d[s,b][k] for s in IDS]) for k in metrics[:3]}
           for m,b in [('relative_two','fixed_or'),('relative_two','relative_or'),('relative_or','fixed_or'),('fixed_two','fixed_or')]}
    return dict(means=means,deltas=delta)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('folder',type=Path)
    parser.add_argument('--workers',type=int,default=4)
    args=parser.parse_args()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        rows=[r for group in pool.map(trial,IDS) for r in group]
    summary=analyze(rows,args.folder)
    print(summary['means'])
    with (args.folder/'signal.csv').open('w',encoding='utf8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0].keys(),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    (args.folder/'signal.json').write_bytes((json.dumps(summary,indent=2,allow_nan=False,sort_keys=True)+'\n').encode())
