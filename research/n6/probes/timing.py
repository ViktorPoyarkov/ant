"""Post-hoc timing and evaluator-only AC muting on the exact rare_probe.py streams."""
from random import Random
from statistics import median
from rare_probe import (CFG, SEEDS, PATHS, NAMES, ROOT, Path, ProcessPoolExecutor, argparse,
                        calibration, check, ci, controls, csv, fields, fmean, json, local_score,
                        prepare, span, trace)

WINDOW = 1024
DURATION = 128
SHAMS = 32
BINS = [(0,64),(64,128),(128,256),(256,512),(512,1024)]


def analyze(prep, path):
    env, peers = prep.env, prep.links[prep.env.site]
    pick = CFG['selection']
    x = trace(env,prep.banks[env.site],path)
    arms = controls(x,pick['parameters'],env.seed,pick['rate'])
    start = env.back
    site = env.site
    gate = arms['gate'].messages
    direct = arms['always'].messages
    first_new = next(((i+1)*64-start for i,b in enumerate(arms['gate'].decisions)
                      if b and i*64>start), WINDOW)
    boundary = min(first_new, WINDOW)
    spans = BINS + [(0, boundary), (boundary,WINDOW)]
    keys = [f'{lo}_{hi}' for lo,hi in BINS]+['pre_accept','post_accept']
    counts = {f'{m}_{tag}_{k}':0 for m in NAMES for tag in ('tp','fp') for k in keys}
    events=[]
    for t,b in enumerate(env.future):
        for m,msg in [('a',direct[t]),('g',gate[t])]:
            for key,(lo,hi) in zip(keys,spans):
                bits = msg[0] & span(t,start+lo,hi-lo)
                counts[f'{m}_tp_{key}'] += (bits&b.truth[0]).bit_count()
                counts[f'{m}_fp_{key}'] += (bits&~b.truth[0]).bit_count()
        marks = gate[t][0] & span(t,start,WINDOW)
        events.extend((t,j) for j in range(128) if marks & (1<<j))
    remove=[(t,j) for t,j in events if t*128+j<start+DURATION]
    rng=Random(f'ANT-rare-timing:{env.seed}')
    shams=[rng.sample(events,len(remove)) for _ in range(SHAMS)]
    tables=calibration(prep,prep.calibration)[0]
    base={i:tables[i][:] for i in peers}
    n=0
    for t in range(start//128):
        series = prep.baseline[t]
        values=[m for _,m in series]
        values[site]=gate[t]
        seen=fields(values,prep.links)
        for i in peers:
            local_score(base[i],series[i][0],seen[i],env.future[t].truth,(0,0))
    blockdata=[]
    for t in range(start//128,(start+WINDOW+127)//128):
        b,series=env.future[t],prep.baseline[t]
        evaluation=span(t,start,WINDOW)
        early=span(t,start,DURATION)
        n+=(b.truth[0]&evaluation).bit_count()
        sources=[m for _,m in series]
        sources[site]=(0,0)
        rest=fields(sources,prep.links)
        blockdata.append((t,b,series,evaluation,early,rest))

    def read(omit):
        erased={}
        for t,j in omit:
            erased[t]=erased.get(t,0) | 1<<j
        copies={i:base[i][:] for i in peers}
        total=positive=first_pos=0.0
        for t,b,series,evaluation,early,rest in blockdata:
            a=gate[t][0] & ~erased.get(t,0)
            y=gate[t][1]
            for i in peers:
                heard=rest[i][0]|a, rest[i][1]|y
                scores=local_score(copies[i],series[i][0],heard,b.truth,(evaluation,early))
                total+=scores[1]
                positive+=scores[3]
                first_pos+=scores[4]
        return dict(pos=positive/(n*4),cost=total/4,early=first_pos/(n*4),
                    later=(positive-first_pos)/(n*4))

    factual=read([])
    muted=read(remove)
    shadow=[read(sham) for sham in shams]
    row=dict(seed=env.seed,path=path,first_new_censored=boundary,removed=len(remove),
             source_ac=len(events),**counts)
    for k in factual:
        row['base_'+k]=factual[k]
        row['muted_'+k]=muted[k]
        row['random_'+k]=fmean(v[k] for v in shadow)
    return row


def job(seed):
    prep=prepare(CFG,seed,'rare')
    return [analyze(prep,path) for path in PATHS]


def summarize(rows):
    with (ROOT/'results/n6/confirm/metrics.csv').open(encoding='utf8',newline='') as f:
        published={(int(r['seed']),r['case']):r for r in csv.DictReader(f) if r['model']=='gate'}
    out={}
    for path in PATHS:
        part=[r for r in rows if r['path']==path]
        check([r['seed'] for r in part]==list(SEEDS),'incomplete')
        for r in part:
            base=published[r['seed'],'rare_'+path]
            check(abs(r['base_pos']-float(base['ac_return']))<1e-12,'positive loss mismatch')
            check(abs(r['base_cost']-float(base['return_cost']))<1e-10,'overall loss mismatch')
            check(r['removed']==sum(r[f'g_{tag}_{lo}_{hi}'] for tag in ('tp','fp')
                                    for lo,hi in BINS[:2]),'removal count mismatch')
        stats={k:fmean(r[k] for r in part) for k in part[0] if k not in ('seed','path')}
        stats['delay_median']=median(r['first_new_censored'] for r in part)
        stats['delay_censored']=sum(r['first_new_censored']==WINDOW for r in part)
        for control in ('base','random'):
            for metric in ('pos','cost','early','later'):
                delta=[r[control+'_'+metric]-r['muted_'+metric] for r in part]
                stats[control+'_minus_muted_'+metric]={**ci(CFG,delta),'positive':sum(v>0 for v in delta)}
        out[path]=stats
    return out


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--workers',type=int,default=4)
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        rows=[r for pair in pool.map(job,SEEDS) for r in pair]
    report=summarize(rows)
    with (args.out/'timing.csv').open('w',newline='',encoding='utf8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
    (args.out/'timing.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n',encoding='utf8')
    print('All timing controls match original gate trajectories.')
