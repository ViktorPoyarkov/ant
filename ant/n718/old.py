from pathlib import Path
from ant.n717 import sim
from ant.n717 import experiments as exp
HOME=Path(__file__).resolve().parent
from ant.n717.sim import DEV, T, make, require, sha, write, np, tempfile, ProcessPoolExecutor
import csv, argparse, json, math, hashlib, shutil, subprocess, random, gzip, io
HORIZONS=(1,4,16)
WARM=512
def records(path):
    with (gzip.open if path.suffix=='.gz' else open)(path,'rt',encoding='ascii',newline='') as f:
        yield from csv.DictReader(f)
def measured(z,d):
    # Observer only. Never called during a decision.
    p=z[:WARM,4].astype('i4');q=(z[:WARM,2]!=16).astype('i4')
    return tuple(int(q[lo+16:lo+256]@p[lo+16-d:lo+256-d]) for lo in (0,256))
def pair_estimate(x,z):
    # Pairwise products over the SAME observation windows as the split estimator.
    feat=np.array([0,-1,1],dtype='i8')[x[:WARM,16:32]]*z[:WARM,4:5]
    y=np.sign(16-z[:WARM,2].astype('i8'))
    scores=[]
    for h in HORIZONS:
        X=np.concatenate([y[p+16:p+256,None]*feat[p+16-h:p+256-h] for p in (0,256)])
        scores.append(int((X.sum(0)**2).sum()-(X*X).sum()))
    return HORIZONS[int(np.argmax(scores))],scores
def phase_totals(z):
    return dict(loss8=int(z[:,9].sum()),warm8=int(z[:WARM,9].sum()),test8=int(z[WARM:,9].sum()),
                payments8=int(z[:WARM,3].sum()),orders=int(z[:WARM,4].sum()))
def audit_one(args):
    i,path=args;lib=sim.load(path);rows=[]
    for w in ['live','gap4','gap16']:
        d=sim.delay(w);x=make(i,w)
        base=sim.run(lib,x,1,'credit')[0]
        for arm in ('find','matched','open','known'):
            mask=None;e=0 if arm in ('find','known') else WARM
            if arm=='matched':
                mask=np.full(T,2,'u1');mask[:WARM]=base[:WARM,4]
            z=sim.run(lib,x,1,'credit',mask,motor_end=e)[0] if e else base
            (h,s),_=exp.infer(x,z)
            hp,_=pair_estimate(x,z)
            if arm=='known':h=d
            b,imgs=sim.run(lib,x,h,'credit',mask,restart=WARM,motor_end=e)
            require(np.array_equal(z[:WARM],b[:WARM]),'prefix')
            a,c=measured(z,d)
            if a*c==0:require(s[HORIZONS.index(d)]==0,'zero term')
            rows.append(dict(seed=i,world=w,lag=d,mode=arm,chosen=h,pairs=hp,n1=a,n2=c,hit=int(h==d),both=int(a*c>0),
                  tie=int(s.count(max(s))>1),zeros=int(s==[0,0,0]),s1=s[0],s4=s[1],s16=s[2],
                  **phase_totals(b),log=sha(b),snap=sha(imgs)))
    return rows
def summarise(rows):
    lines=[]
    for w in ['live','gap4','gap16','long']:
        for m in ('find','matched','open','known'):
            q=[r for r in rows if r['mode']==m and (r['world']==w or (w=='long' and r['world']!='live'))]
            def total(field):return sum(int(r[field]) for r in q)
            n=len(q)
            def count(f):return sum(int(f({k:int(r[k]) for k in ['n1','n2','both','hit','chosen','lag','pairs','zeros','tie']}))for r in q)
            lines.append(dict(world=w,mode=m,n=n,hits=total('hit'),both=total('both'),both_hits=count(lambda r:r['hit'] and r['both']),
                 missing_failures=count(lambda r:not r['both'] and not r['hit']),ties=total('tie'),
                 tied_errors=count(lambda r:r['tie'] and not r['hit']),allzero=total('zeros'),pooled_hits=count(lambda r:r['pairs']==r['lag']),
                 usable=(total('n1')+total('n2'))/n,cal_fee=total('payments8')/(8*n),full=total('loss8')/(8*n*T),
                 test=total('test8')/(8*n*(T-WARM))))
    sub={(r['world'],r['mode']):r for r in lines}
    require(sub['long','find']['hits']==289 and sub['long','matched']['hits']==512,'published I2/O')
    require(round(sub['long','find']['test']-sub['long','known']['test'],5)==.14272,'published I7')
    require(abs(sub['live','open']['full']-sub['live','find']['full']-.07811)<.000006,'O7 within last reported digit')
    return lines
def audit(out,workers):
    with tempfile.TemporaryDirectory() as tmp:
        lib=sim.build(tmp)
        with ProcessPoolExecutor(workers) as pool:
            rows=[row for block in pool.map(audit_one,[(i,lib) for i in range(979831000,979831256)]) for row in block]
    out.mkdir(exist_ok=False,parents=True)
    write(out/'rows.csv',rows);write(out/'summary.csv',summarise(rows))
    print('Replayed',len(rows),'old calibration trajectories')
if __name__=='__main__':
    p=argparse.ArgumentParser(description='Only published ANT N7.17 networks')
    p.add_argument('out',type=Path);p.add_argument('--workers',type=int,default=5)
    a=p.parse_args();audit(a.out,a.workers)
