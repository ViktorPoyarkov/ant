"""Post-hoc probe on 64 reused pilot networks. Same frozen messages, 2x2 or 3x3 address grid."""
from signal_probe import mixed,two,IDS,contrast,readfile,FULL
from ant.n63.receiver import incoming
from array import array
from statistics import fmean
from itertools import product
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import csv,json,argparse

def levels(links,i,msg,n):
    for k,live in enumerate(incoming(links,i,msg)):
        if n==2:
            yield FULL^live,live
        else:
            many=two(*(msg[j][k] for j in links[i]))
            yield FULL^live,live^many,many

def score(prep,n):
    e=prep.env
    tables={i:array('H',[0])*(8*n*n) for i in prep.links[e.site]}
    losses=[0.,0.,0.]
    for t,(b,states) in enumerate(zip(e.calibration+e.future,prep.calibration+prep.baseline,strict=True)):
        msg=[r[1] if r else None for r in states]
        for i,table in tables.items():
            x,y=levels(prep.links,i,msg,n)
            offset=0
            for k in range(2):
                cue=states[i][0][k]
                for a,d,f in product(x,y,(FULL^cue,cue)):
                    mask=a&d&f
                    total=mask.bit_count()
                    hits=(mask&b.truth[k]).bit_count()
                    if t>=len(e.calibration):
                        p=(1+table[offset+1])/(2+table[offset])
                        pos=hits*(1-p)**2
                        neg=(total-hits)*p**2
                        losses[0]+=(pos+neg)/2
                        if k==0:
                            losses[1]+=pos
                            losses[2]+=neg
                    table[offset]+=total
                    table[offset+1]+=hits
                    offset+=2
            assert offset==len(table)
    support=sum(b.truth[0].bit_count() for b in e.future)
    return dict(brier=losses[0]/16384,positive=losses[1]/(4*support),negative=losses[2]/(4*(4096-support)))

def job(seed):
    p=mixed(seed)
    return [dict(seed=seed,model=m,tape_sha256=p.env.signature,**score(p,n)) for n,m in ((2,'or'),(3,'levels'))]

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('folder',type=Path)
    parser.add_argument('--workers',type=int,default=4)
    args=parser.parse_args()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        rows=[r for group in pool.map(job,IDS) for r in group]
    base={r['seed']:r for r in readfile(args.folder/'signal.csv') if r['model']=='fixed_or'}
    d={(r['seed'],r['model']):r for r in rows}
    keys=('positive','negative','brier')
    for s in IDS:
        assert d[s,'or']['tape_sha256']==base[s]['tape_sha256']
        assert all(abs(d[s,'or'][k]-base[s][k])<1e-12 for k in keys)
    res={'levels_minus_or':{k:contrast([d[s,'levels'][k]-d[s,'or'][k] for s in IDS]) for k in keys},
         'means':{m:{k:fmean(d[s,m][k] for s in IDS) for k in keys} for m in ('or','levels')}}
    print(res)
    with (args.folder/'levels.csv').open('w',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0],lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
    (args.folder/'levels.json').write_bytes((json.dumps(res,indent=2,sort_keys=True,allow_nan=False)+'\n').encode())
