"""Exploratory channel-level pause. Run from ANT revision c0319b7. See design.md."""
from random import Random
from rare_probe import (CFG, Path, ProcessPoolExecutor, argparse, calibration, check,
                        ci, controls, csv, fmean, json, prepare, span, trace)
from ant.n6.policy import Output
from ant.n6.evaluation import score
from ant.n6.experiment import validate

PILOT_SEEDS = range(88000,88032)
CONDITIONS = ('clear','noisy','rare')
PATHS = ('AAA','ABA')
REPEATS = 8


class Pause:
    """The zero-based tick is local. The output precedes the current feedback."""
    def __init__(self):
        self.previous = [-100,-100]
        self.through = [-1,-1]

    def permit(self, tick, channel):
        return tick > self.through[channel]

    def observe(self, tick, channel, hit):
        if hit:
            self.previous[channel] = -100
            self.through[channel] = -1
        elif self.permit(tick,channel):
            if tick-self.previous[channel] <= 32:
                self.through[channel] = tick+64
                self.previous[channel] = -100
            else:
                self.previous[channel] = tick


def pause(env, original):
    state = Pause()
    result = []
    for t,(block,msg) in enumerate(zip(env.future,original.messages,strict=True)):
        sent = [0,0]
        check(not (msg[0] & msg[1]), 'simultaneous proposals')
        for j in range(128):
            tick=128*t+j
            if tick and tick%64==0 and original.decisions[tick//64-1]:
                state=Pause()
            for c in (0,1):
                if (msg[c]>>j)&1:
                    if state.permit(tick,c):
                        sent[c] |= 1<<j
                    state.observe(tick,c,(block.truth[c]>>j)&1)
        result.append(tuple(sent))
    return Output(result)


def thinned(original, modified, rng):
    result = [list(pair) for pair in original.messages]
    for c in (0,1):
        bits = [(i,j) for i,pair in enumerate(result) for j in range(128) if pair[c] & (1<<j)]
        keep = sum(pair[c].bit_count() for pair in modified.messages)
        for i,j in rng.sample(bits,len(bits)-keep):
            result[i][c] &= ~(1<<j)
        check(sum(pair[c].bit_count() for pair in result)==keep, 'unmatched sham')
    return Output(list(map(tuple,result)))


def one(seed):
    rows = []
    for condition in CONDITIONS:
        prep = prepare(CFG,seed,condition)
        env = prep.env
        cal = calibration(prep,prep.calibration)
        pick = CFG['selection']
        for path in PATHS:
            rec = trace(env,prep.banks[env.site],path)
            full = controls(rec,pick['parameters'],seed,pick['rate'])
            guarded = pause(env,full['gate'])
            check(all(not (u & ~v) for x,y in zip(guarded.messages,full['gate'].messages)
                      for u,v in zip(x,y)), 'pulse added')
            rng=Random(f'pause-sham:{seed}:{condition}:{path}')
            def measure(out):
                all_scores=score(CFG,prep,cal,condition+'_'+path,'probe',path,rec,out)
                result={k:all_scores[k] for k in ('ac_cost','ac_return','cost','return_cost','brier',
                                                  'late','network','pulses','ac_return_n','ac_n')}
                tp=fp=0
                for i,msg in enumerate(out.messages):
                    ac = msg[0] & span(i,env.back,1024)
                    tp += (ac&env.future[i].truth[0]).bit_count()
                    fp += (ac&~env.future[i].truth[0]).bit_count()
                return dict(**result,tp=tp,fp=fp,recall=tp/result['ac_return_n'],
                            fpr=fp/(1024-result['ac_return_n']))
            tests={m:measure(full[m]) for m in ('gate','always','fixed')}
            tests['pause']=measure(guarded)
            shams=[measure(thinned(full['gate'],guarded,rng)) for _ in range(REPEATS)]
            tests['random']={k:fmean(r[k] for r in shams) for k in shams[0]}
            for m,results in tests.items():
                rows.append(dict(seed=seed,condition=condition,path=path,arm=m,**results))
    return rows


def analyze(rows):
    data={(r['seed'],r['condition'],r['path'],r['arm']):r for r in rows}
    check(len(data)==len(rows)==960,'unpaired arms')
    summary={}
    for c in CONDITIONS:
        for p in PATHS:
            key=c+'_'+p
            def series(m,k):
                return [data[s,c,p,m][k] for s in PILOT_SEEDS]
            metrics=('ac_cost','ac_return','cost','return_cost','brier','late','network',
                     'pulses','tp','fp','recall','fpr')
            stats={m:{k:fmean(series(m,k)) for k in metrics}
                   for m in ('gate','pause','random','always','fixed')}
            comparisons={}
            for m in ('gate','random','always','fixed'):
                keys=['ac_return','brier'] if m!='gate' else ['ac_return','ac_cost','return_cost',
                                                           'cost','brier','network','fp','tp','recall','fpr']
                if m=='always':
                    keys.append('ac_cost')
                for k in keys:
                    values=[a-b for a,b in zip(series(m,k),series('pause',k),strict=True)]
                    comparisons[m+'_minus_pause_'+k]={**ci(CFG,values),'positive':sum(v>0 for v in values)}
            summary[key]=dict(means=stats,paired=comparisons)
    return summary


def checks():
    p=Pause()
    p.observe(0,0,False)
    check(p.permit(32,0),'blocked too early')
    p.observe(32,0,False)
    check(not p.permit(33,0) and p.permit(33,1),'channel isolation')
    check(not p.permit(96,0) and p.permit(97,0),'cooldown length')
    p.observe(45,0,True)
    check(p.permit(46,0),'early reset')
    p.observe(48,0,False)
    p.observe(81,0,False)
    check(p.permit(82,0),'long interval incorrectly blocked')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--workers',type=int,default=4)
    args=parser.parse_args()
    checks()
    validate(CFG)
    args.out.mkdir(parents=True,exist_ok=False)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        rows=[]
        for r in pool.map(one,PILOT_SEEDS):
            rows.extend(r)
            print(r[0]['seed'],flush=True)
    summary=analyze(rows)
    with (args.out/'pilot.csv').open('w',newline='',encoding='utf8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
    (args.out/'pilot.json').write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n',encoding='utf8')
