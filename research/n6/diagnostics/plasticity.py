"""A separate diagnostic for mature vs replacement transmitters on new N5-B grids."""
from copy import deepcopy
from probe import (CFG, PUBLISHED, W, Path, ProcessPoolExecutor, api, argparse, check,
                   compare, fields, fmean, patch, require, save, sim, tape)
from random import Random
from ant.n4.common import interval

SEEDS = range(4500,4532)
MODES = ('intact','mute','old_on','new_on','old_stop','new_stop')


def branch(sensor_state, reliability, blocks, site, seed, stop):
    cell = deepcopy(sensor_state)
    status = bytearray(reliability)
    rng = Random(f'n5repair:{seed}:{site}:post')
    return [sim.sensor(CFG,cell,status,b,site,j < stop,rng)[1] for j,b in enumerate(blocks)]


def trial(seed):
    blocks, _, digest = tape(CFG,seed,'clear25')
    old = {}
    sensor = sim.sensor
    def capture(cfg,cell,strong,block,site,learn=False,rng=None):
        if not learn and site not in old:
            old[site] = (deepcopy(cell),bytes(strong))
        return sensor(cfg,cell,strong,block,site,learn,rng)
    with patch.object(sim,'sensor',capture), patch.object(sim,'branch_rows',lambda *a:a):
        args = sim.simulate(CFG,seed,'grid',blocks,digest)
    _,_,_,links,site,initial,baseline,reset,_,future,_ = args
    ref = {r['model']:r for r in sim.branch_rows(*args)}
    messages={'intact':[f[site][1] for f in baseline], 'mute':[(0,0)]*16}
    for age,(cell,status) in [('old',old[site]),('new',(sim.Pair(CFG['policy'],'split'),bytes(2)))]:
        for rule,count in [('on',16),('stop',8),('fixed',0)]:
            path = branch(cell,status,future,site,seed,count)
            if rule=='fixed':
                if age=='old':
                    require(path==messages['intact'],'failed to copy intact sender')
                continue
            messages[age+'_'+rule] = path
        require(messages[age+'_on'][:8]==messages[age+'_stop'][:8], 'prefix changed')
    require(messages['new_on']==[r[1] for r in reset],'failed to replay reset sender')
    rows=[]
    for mode in MODES:
        decoders = {i:initial[i][:] for i in links[site]}
        losses=[]
        pulses=hits=changes=true=0
        for j,b in enumerate(future):
            u,v = messages[mode][j]
            current=[]
            if j>=12:
                pulses += (u|v).bit_count()
                true += (u & b.outcomes[0]).bit_count() + (v & b.outcomes[1]).bit_count()
            for i in links[site]:
                x,y = fields(baseline[j], [s for s in links[i] if s!=site])
                score,_ = sim.read_block(decoders[i],baseline[j][i][0],(x|u,y|v),b.outcomes,True)
                current.append(score)
                if j>=12:
                    for pulse,other,outcome in zip((u,v),(x,y),b.outcomes,strict=True):
                        extra = pulse & ~other
                        changes += extra.bit_count()
                        hits += (extra & outcome).bit_count()
            losses.append(fmean(current))
        control = {'intact':'intact','mute':'isolated','new_on':'live'}.get(mode)
        if control:
            compare(losses,[ref[control+'-adaptive-neighbours'][k] for k in api.BLOCKS])
        rows.append(dict(seed=seed,site=site,mode=mode,cost8=sum(losses[:8])*W,late=fmean(losses[12:]),
                         pulses=pulses,hits_all=true,changes=changes,hits=hits,
                         **dict(zip(api.BLOCKS,losses,strict=True))))
    return rows


def analyze(rows):
    data = {(r['seed'],r['mode']):r for r in rows}
    require(len(data)==len(rows)==len(SEEDS)*len(MODES),'incomplete cohort')
    summaries=[]
    def add(label,metric,v):
        q=interval(CFG,v)
        values=q.pop('differences')
        summaries.append(dict(comparison=label,metric=metric,**q,positive=sum(x>0 for x in values),n=len(values)))
    for m in MODES:
        for key in ('cost8','late','pulses'):
            add(m,key,(data[s,m][key] for s in SEEDS))
        if m!='mute':
            for num,den in (('hits_all','pulses'),('hits','changes')):
                add(m,num+'/'+den,(data[s,m][num]/data[s,m][den] for s in SEEDS))
    contrasts=[('mute',m) for m in MODES if m!='mute']
    contrasts += [('old_on','intact'),('new_on','old_on'),('new_on','intact'),
                  ('old_on','old_stop'),('new_on','new_stop')]
    for left,right in contrasts:
        for key in ('cost8','late'):
            add(left+' minus '+right,key,(data[s,left][key]-data[s,right][key] for s in SEEDS))
    return summaries


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--workers',type=int,default=4)
    args=parser.parse_args()
    api.validate(CFG)
    check(PUBLISHED,CFG,'n5repair')
    args.out.mkdir(parents=True,exist_ok=False)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        rows=[]
        for group in pool.map(trial,SEEDS):
            rows.extend(group)
            print(group[0]['seed'],flush=True)
    save(args.out/'trajectories.csv',rows)
    save(args.out/'summary.csv',analyze(rows))


if __name__=='__main__':
    main()
