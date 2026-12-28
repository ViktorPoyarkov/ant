"""Fresh partial replay on 256 previously disclosed N7.7 networks.
Also fork a fixed 128-step follow-up after the burst and suppress only future flip.
These post-hoc diagnostics are separate from N7.8 DEV.
"""
from pathlib import Path
import sys,csv,json,hashlib,gzip,io,argparse
from concurrent.futures import ProcessPoolExecutor
BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE/'ref77'))
from simulate import q,tape,fork,episode,live,predict,digest,intent
from common import require
OLD=range(977031000,977031256)
PIN=BASE/'ref77'/'pinned'
READ=('H','witness')
def initialize():
    for file,sha in q.SOURCE.items():
        require(hashlib.sha256((PIN/file).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==sha,'hash '+file)
    q.initialize(PIN)
def update(err,ev,wind,take):
    before=err+wind
    after=before+take*ev.delta
    return (after,take,int(abs(after)>abs(before)),int(take and ev.delta==0),int(not take and before*ev.delta<0))
def forecast(m,arm,ev,err,wind):
    t=m.episode+1
    if arm=='H':
        return q.p.Reader(m.cells,t,None)(q.w.packets(ev.frame,t),3)[2]
    return predict(m.cells,ev.frame,t)[arm]
def summary(steps):
    return [sum(abs(t[0]) for t in steps)]+[sum(t[j] for t in steps) for j in range(1,5)]
def sim(seed):
    require(seed in OLD,'previous N7.7 seeds only')
    w=q.w.World(seed);warm=q.p.Trial(w,'N77')
    for ev,_,_ in tape(w,'warm'):episode(warm,ev,True)
    seq=[(ev,x) for h in ('familiar','swap','return','flip') for ev,x,_ in tape(w,h)]
    for j in range(3):
        seq.extend((ev._replace(delta=-ev.delta),x) for ev,x,_ in tape(w,'restart'+str(j)))
    report=[]
    for arm in READ:
        m=fork(warm);parent=[];last=0;trig=None;err=0
        for i,(ev,x) in enumerate(seq[:256],1):
            z=forecast(m,arm,ev,err,x)
            act=intent(err+x,z,'cut')
            r=update(err,ev,x,act)
            err=r[0];parent.append(r)
            episode(m,ev,bool(act))
            if act and ev.delta:last=i
            if i-last==96:
                require(live(m)==0,'premature')
                trig=i; origin=fork(m)
                break
        out=dict(seed=seed,arm=arm,alarm=trig,post={},early=parent)
        if trig is not None:
            mark=err
            for scenario in (['actual','no_flip'] if trig<192 else ['actual']):
                m=fork(origin)
                wait=blind=learn=mark
                rows=[]
                for k in range(1,max(136,256-trig)+1):
                    i=trig+k
                    ev,x=seq[i-1]
                    if scenario=='no_flip' and i>192:ev=ev._replace(delta=-ev.delta)
                    z=forecast(m,arm,ev,learn,x)
                    a=1 if k<=8 else intent(learn+x,z,'cut')
                    paths=[update(wait,ev,x,0),update(blind,ev,x,int(k<=8)),update(learn,ev,x,a)]
                    wait,blind,learn=[r[0] for r in paths]
                    episode(m,ev,bool(a))
                    rows.append(paths)
                    if k<=8:require(blind==learn,'unmatched physical actions')
                    if i==256 and scenario=='actual':out['end']=live(m)
                out['post'][scenario]=rows
        else:out['end']=live(m)
        report.append(out)
    return report
def dump(path,workers):
    with ProcessPoolExecutor(workers,initializer=initialize) as pool, path.open('xb') as f, gzip.GzipFile(fileobj=f,filename='',mode='wb',mtime=0) as g:
        for j,results in enumerate(pool.map(sim,OLD),1):
            for t in results:g.write((json.dumps(t,separators=(',',':'))+'\n').encode('ascii'))
            if j%32==0:print(j,flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('output',type=Path); p.add_argument('--workers',type=int,default=5)
    a=p.parse_args();dump(a.output,a.workers)
