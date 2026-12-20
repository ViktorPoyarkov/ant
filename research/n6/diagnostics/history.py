"""One decision before the evaluation period, based only on prior local transmissions."""
from copy import deepcopy
from random import Random
from statistics import quantiles
from probe import (CFG, PUBLISHED, W, Path, ProcessPoolExecutor, api, argparse, check, compare,
                   fmean, patch, require, save, sim, tape)
from ant.n4.common import interval

SEEDS = range(4600,4632)
CASES = ('clear25','noisy25')


def trial(job):
    seed,condition = job
    cfg = dict(CFG,flip=0.125 if condition=='noisy25' else 0,conditions=[condition])
    blocks, _, digest = tape(cfg,seed,condition)
    site = Random(f'n5repair:{seed}:grid:site').randrange(16)
    original = sim.sensor
    history=[]
    saved=[]
    def keep(cfg,cell,strong,block,i,learn=False,rng=None):
        result=original(cfg,cell,strong,block,i,learn,rng)
        if not learn and i==site and len(history)<cfg['calibration']:
            if not saved:
                saved.append((deepcopy(cell),bytearray(strong)))
            history.append((result[1],block))
        return result
    with patch.object(sim,'sensor',keep),patch.object(sim,'branch_rows',lambda *a:a):
        args=sim.simulate(cfg,seed,'grid',blocks,digest)
    _,_,_,links,position,initial,baseline,_,_,future,_=args
    require(position==site and len(history)==6 and
            all(b is blocks[16+j] for j,(_,b) in enumerate(history)), 'invalid calibration window')
    count=errors=0
    for msg,block in history:
        for pulse,label in zip(msg,block.outcomes,strict=True):
            count+=pulse.bit_count()
            errors+=(pulse & ~label).bit_count()
    # The policy can see only the two completed calibration counts.
    resume=int(count==0 or errors>0)
    cell,status=saved[0]
    rng=Random(f'n5repair:{seed}:{site}:post')
    active=[sim.sensor(cfg,cell,status,b,site,True,rng) for b in future]
    result=dict(seed=seed,condition=condition,site=site,calibration_pulses=count,
                calibration_errors=errors,resume=resume)
    curves={}
    for mode in ('fixed','on','history'):
        tables={i:initial[i][:] for i in links[site]}
        losses=[]
        for j,b in enumerate(future):
            replacement=active[j] if mode=='on' or (mode=='history' and resume) else baseline[j][site]
            wired,_=sim.wire(baseline[j],replacement,links,site,'live')
            losses.append(fmean(sim.read_block(tables[i],*wired[i],b.outcomes,True)[0]
                                for i in links[site]))
        curves[mode]=losses
        result[mode+'_late']=fmean(losses[12:])
        result[mode+'_cost8']=sum(losses[:8])*W
    compare(curves['history'],curves['on' if resume else 'fixed'])
    # Check against the original receiver path with no manipulation.
    ref=next(r for r in sim.branch_rows(*args) if r['model']=='intact-adaptive-neighbours')
    compare(curves['fixed'],[ref[k] for k in api.BLOCKS])
    return result


def mixture_gain(sample,metric):
    p=fmean(r['resume'] for r in sample)
    return fmean(r['fixed_'+metric]+p*(r['on_'+metric]-r['fixed_'+metric])-r['history_'+metric]
                 for r in sample)


def analyze(rows):
    output=[]
    for c in CASES:
        group=[r for r in rows if r['condition']==c]
        require([r['seed'] for r in group]==list(SEEDS),'incomplete series')
        for metric in ('late','cost8'):
            for mode in ('fixed','on','history','fixed_gain','on_gain','random_gain'):
                if mode=='random_gain':
                    rng=Random(CFG['bootstrap_seed'])
                    bs=[mixture_gain(rng.choices(group,k=len(group)),metric)
                        for _ in range(CFG['bootstrap_samples'])]
                    q=quantiles(bs,n=40,method='inclusive')
                    stats=dict(mean=mixture_gain(group,metric),low=q[0],high=q[-1])
                else:
                    data=[r[mode.split('_')[0]+'_'+metric] -
                          (r['history_'+metric] if mode.endswith('_gain') else 0) for r in group]
                    stats=interval(CFG,data)
                    del stats['differences']
                output.append(dict(condition=c,metric=metric,mode=mode,**stats,
                                   resume=sum(r['resume'] for r in group),n=len(group)))
    return output


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--workers',type=int,default=4)
    args=p.parse_args()
    api.validate(CFG)
    check(PUBLISHED,CFG,'n5repair')
    args.out.mkdir(parents=True,exist_ok=False)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        jobs=[(s,c) for s in SEEDS for c in CASES]
        rows=list(pool.map(trial,jobs))
    save(args.out/'histories.csv',rows)
    save(args.out/'summary.csv',analyze(rows))


if __name__=='__main__':
    main()
