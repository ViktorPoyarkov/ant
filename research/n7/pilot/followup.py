"""Post hoc diagnostics and separate paired trial. No change to the main pilot."""
import argparse
from bisect import bisect_left,bisect_right
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import fmean

from analyze import bootstrap
from n7pilot.tissue import Tissue
from n7pilot.consistency import Split,SplitCell
from n7pilot.world import World, BLOCKS, HOLD
from n7pilot.experiment import SPLITS,experience,csv_save,writejson

NEW = range(7102000,7102256)
STAGES = ('learn','link','reverse','relink','extinct')


def auc(positive,negative):
    """Probability of larger magnitude for signal than for noise, ties split."""
    neg=sorted(map(abs,negative))
    return fmean((bisect_left(neg,abs(v))+bisect_right(neg,abs(v)))/(2*len(neg))
                 for v in positive)


def measure(net,tests,w,stage):
    direction=-1 if stage in ('reverse','relink','extinct') else 1
    p,s,n=[[(net.predict(x),w.expected[i]*direction) for i in range(start,start+4)
             for x in tests[i]] for start in (0,4,8)]
    out={}
    for key,rows in zip(('P','S','N'),(p,s,n),strict=True):
        out[key+'_abs']=fmean(abs(v) for v,_ in rows)
        out[key+'_strong']=fmean(abs(v)>=.1 for v,_ in rows)
        if key!='N':
            out[key+'_accuracy']=fmean(1. if v*y>0 else .5 if v==0 else 0. for v,y in rows)
            out[key+'_contrast']=fmean(v*y for v,y in rows)
            out[key+'_auc']=auc([v for v,_ in rows],[v for v,_ in n])
    return out


def simulate(job):
    seed,audit=job
    world=World(seed)
    episodes=tuple(world.trials())
    probes=world.probes()
    branches=[('base',Tissue()),('split',Split())]
    if audit:
        branches.extend([('split_no_feedback',Split(feedback=False)),
                         ('split_shuffle_pair',Split())])
    rows=[]
    for arm,net in branches:
        r=dict(seed=seed,arm=arm)
        for stage,j,batch in episodes:
            for item in batch:
                experience(net,item,'shuffle_pair' if arm=='split_shuffle_pair' else 'full')
            if j==dict(BLOCKS)[stage]:
                r.update({stage+'_'+key:value for key,value in measure(net,probes,world,stage).items()})
                if stage=='learn':
                    net.wait(HOLD)
        rows.append(r)
    return rows


def summarize(rows,ids):
    table={(int(r['seed']),r['arm']):r for r in rows}
    arms=('base','split') if len(ids)==16 else ('base','split','split_no_feedback','split_shuffle_pair')
    if len(table)!=len(rows) or set(table)!={(s,a) for s in ids for a in arms}:
        raise ValueError('incomplete follow-up')
    def vec(a,k):
        return [float(table[s,a][k]) for s in ids]
    means={a:{k:fmean(vec(a,k)) for k in rows[0] if k not in ('seed','arm')} for a in arms}
    estimate=bootstrap(len(ids),seed=717172)
    fields=('learn_P_accuracy','learn_N_strong','learn_P_strong','learn_P_auc','learn_P_abs',
            'link_S_accuracy','link_S_auc','link_S_abs','reverse_P_accuracy','reverse_N_strong',
            'relink_S_accuracy','extinct_P_abs')
    effects={}
    for key in fields:
        effects[key]=estimate([x-y for x,y in zip(vec('split',key),vec('base',key),strict=True)])
    detail={k:estimate(vec('split',k)) for k in fields}
    for arm in arms[2:]:
        k='link_S_accuracy'
        detail[arm+'_margin']=estimate([x-y for x,y in zip(vec('split',k),vec(arm,k),strict=True)])
    return dict(n=len(ids),means=means,split=detail,split_minus_base=effects)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--workers',type=int,default=4)
    p.add_argument('--split',choices=('dev','fresh'),required=True)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    ids=SPLITS['dev'] if args.split=='dev' else NEW
    args.output.mkdir(parents=True,exist_ok=False)
    with ProcessPoolExecutor(args.workers) as pool:
        rows=[r for group in pool.map(simulate,[(s,args.split=='fresh') for s in ids]) for r in group]
    csv_save(args.output/'followup.csv',rows)
    summary=summarize(rows,ids)
    writejson(args.output/'summary.json',summary)
    print('bytes per split cell',SplitCell().nbytes())
    for field in summary['split_minus_base']:
        print(field,*(round(summary['means'][arm][field],5) for arm in summary['means']))
