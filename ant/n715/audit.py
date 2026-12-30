"""Replay published networks. B5, S2, A7 and follow-up interventions on off."""
from .worlds import *
import argparse
from concurrent.futures import ProcessPoolExecutor
from statistics import fmean
import random,math
MODES={'static50':(12,2,64),'no_first':(0,2,64),'no_last':(12,0,64),'neither':(0,0,64),
       'parts':(12,2,128),'no_transfer':(12,2,0)}
def worker(args):
    i,path=args;need(i in PAST,'N714 only')
    lib=library(path);rows=[]
    for name,tape in wires(i,('off','shift','return','reverse')):
        if name=='off':
            for mode,par in MODES.items():
                log,img=simulate(lib,tape,*par)
                z=numbers(log);q=totals(z)
                need(q['physical']==int((8+16*z[:,11]).sum()),'off')
                rows.append(dict(seed=i,world=name,mode=mode,tape=sha(tape),journal=sha(log),states=sha(img),**q))
        for m in (('trial_by_first','half') if name=='off' else ('trial_by_first','hold')):
            log,img,_=lab.execute(lib,tape,m);z=lab.numbers(log)
            q={k:int(z[k].sum()) for k in ('cost','physical','fee1','fee2','terminal','junk','chain')}
            q['first']=int(z['signal'].sum())
            rows.append(dict(seed=i,world=name,mode=m,tape=sha(tape),journal=sha(log),states=sha(img),**q))
    return rows
def reduce_table(items,out):
    tab={(r['seed'],r['world'],r['mode']):r for r in items}
    need(len(tab)==len(items)==len(PAST)*14,'size')
    rng=random.Random(979532001);take=np.array([rng.choices(range(256),k=256) for _ in range(40000)])
    checks=[]
    for code,m,ref in [('B5','static50',(.06923,.07111)),('S2','trial_by_first',(.07072,.07293)),('A7',None,(-.00255,-.00158))]:
        def delta(i):
            if m:
                x=tab[i,'off',m];return (x['fee1']+x['fee2'])/16384
            return sum(tab[i,w,'trial_by_first']['cost']-tab[i,w,'hold']['cost'] for w in SIX[3:])/(3*16384)
        v=np.array([delta(i) for i in PAST]);mean=float(v.mean());upper=float(np.sort(v[take].mean(axis=1))[39949])
        need((round(mean,5),round(upper,5))==ref,(code,mean,upper,ref))
        checks.append(dict(code=code,mean=mean,upper=upper,below=int(sum(v<0)),above=int(sum(v>0))))
    save(out/'published.csv',items);save(out/'replay.csv',checks)
    agg=[]
    for m in (*MODES,'trial_by_first','half'):
        group=[tab[i,'off',m] for i in PAST]
        def total(k):return sum(r[k] for r in group)
        agg.append(dict(mode=m,fee=(total('fee1')+total('fee2'))/(256*16384),first=total('fee1')/(256*16384),
               last=total('fee2')/(256*16384),first_age_share=total('fee1_alt')/total('fee1') if m in MODES else '',
               last_age_share=total('fee2_alt')/total('fee2') if m in MODES else '',
               last_instant=total('instant')/(256*16384) if m in MODES else ''))
    save(out/'audit.csv',agg)
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('out',type=Path);ap.add_argument('--workers',type=int,default=4)
    g=ap.parse_args();g.out.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory() as td,ProcessPoolExecutor(g.workers) as pool:
        path=compile_lib(td)
        items=[x for batch in pool.map(worker,[(i,path) for i in PAST]) for x in batch]
    reduce_table(items,g.out)
