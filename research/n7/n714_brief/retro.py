"""N7.13 fixed historical networks. Compare real vs instantaneous change of the transferred term."""
import sys,csv,argparse,statistics,hashlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'ref713'))
import dev as d
import agent as a
from dev import p,w,need
PAST=range(979431000,979431256)
def save(path,data):
    with path.open('x',encoding='ascii',newline='') as f:
        wr=csv.DictWriter(f,fieldnames=list(data[0]),lineterminator='\n')
        wr.writeheader()
        for row in data:wr.writerow({k:format(v,'.10f') if type(v) is float else v for k,v in row.items()})
def run(i):
    need(i in PAST,'old IDs only')
    rows=w.tape(i,'stable')
    results=[]
    for name in ('motor','cross'):
        for arm in ('parts','joint','no_transfer'):
            net=p.empty();rule=a.RULES[arm];counters={k:Counter() for k in ('full','early','late')}
            digest=hashlib.sha256()
            for t,r in enumerate(rows,1):
                first=p.choose(net,p.ROOT,4,r.coins[0][0],rule.bonus_first)
                frame,_=w.first(r,first)
                obs=p.context(first,frame)
                b=a.choose_later(net,obs,4,r.coins[1][0],rule.bonus_second)
                alt=p.choose(net,obs,4,r.coins[1][0],rule.bonus_second) if arm=='parts' else b
                fee=d.fees(name,r,first,1);f2=d.fees(name,r,b,2)
                y=d.outcome(name,r,first,b);other=d.outcome(name,r,first,alt)
                best=max(d.outcome(name,r,first,x) for x in range(4))
                best_all=max(d.outcome(name,r,x,z)-d.fees(name,r,x,1) for x in range(4) for z in range(4))
                s,l=r.roles[first],r.roles[b]
                danger=r.risk and s!=w.B
                hist=dict(n=1,cost8=16+fee-y,physical8=16-y-f2,fee8=fee+f2,
                    best8=16-best_all,first_gap8=best_all-best+fee,last_gap8=best-y,
                    swap_cost8=16+fee-other,changed=int(b!=alt),cheaper=int(other>y),worse=int(other<y),
                    first_S=int(s==w.S),danger=int(danger),miss=int(danger and l!=w.B),
                    safe_wait=int(not r.risk and s!=w.B and l==w.W),
                    needless_lock=int((not r.risk or s==w.B) and l==w.B),last_SX=int(l<=w.X))
                for tag in ('full','early' if t<=256 else 'late' if t>1792 else None):
                    if tag:counters[tag].update(hist)
                a.update(net,4,first,obs,b,-fee,y,rule)
                if t%64==0:
                    buf=p.image(net);digest.update(buf);net=p.restore(buf)
            for k,c in counters.items():
                need(c['cost8']==c['best8']+c['first_gap8']+c['last_gap8']==c['fee8']+c['physical8'],'regret')
                results.append(dict(seed=i,world=name,arm=arm,window=k,**c,states=digest.hexdigest()))
    return results
def main(out,jobs):
    out.mkdir(exist_ok=True,parents=True)
    total=[]
    with ProcessPoolExecutor(jobs) as pool:
        for j,x in enumerate(pool.map(run,PAST),1):
            total+=x
            if j%32==0:print(j,flush=True)
    avg=[]
    for name in ('motor','cross'):
        for arm in ('parts','joint','no_transfer'):
            for tag in ('full','early','late'):
                subset=[v for v in total if (v['world'],v['arm'],v['window'])==(name,arm,tag)]
                n=sum(x['n'] for x in subset)
                avg.append(dict(world=name,arm=arm,window=tag,n=n,**{k:sum(x[k] for x in subset)/n/(8 if k.endswith('8') else 1) for k in list(subset[0])[5:-1]}))
    save(out/'historical.csv',total);save(out/'historical_means.csv',avg)
    print('N7.13 replay done')
if __name__=='__main__':
    q=argparse.ArgumentParser();q.add_argument('out',type=Path);q.add_argument('--workers',type=int,default=4)
    x=q.parse_args();main(x.out,x.workers)
