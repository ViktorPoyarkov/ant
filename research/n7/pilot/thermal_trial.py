"""Sensory preconditioning, changed physics, and closed-loop thermal regulation."""
from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from random import Random
from statistics import fmean
from analyze import bootstrap
from followup import auc
from n7pilot.experiment import csv_save, writejson
from n7pilot.world import World
from n7pilot.thermal import Local,Thermostat,value,act

IDS=range(7103000,7103256)
ARMS=('full','shuffle','isolated','no_links')

def inputs(w,seed):
    rng=Random('thermal-pairs-'+str(seed))
    eyeballs=Random('thermal-bits-'+str(seed))
    pairs=[]
    # For each cycle all S and N are seen once; each group leads to all four P.
    for _ in range(24):
        bogus=rng.sample(range(4),4)
        scramble=rng.sample(range(4),4)
        for j in rng.sample(range(8),8):
            s=w.frame(4+j,eyeballs)
            second=(j^w.pair) if j<4 else bogus[j-4]
            state=eyeballs.getstate()
            p=w.frame(second,eyeballs)
            other=Random(0)
            other.setstate(state)
            alt=w.frame(scramble[j] if j<4 else second,other)
            pairs.append((s,p,alt))
    physical=[]
    for direction in (1,-1):
        physical.append([(w.frame(i,eyeballs),direction*w.sign[i])
                         for _ in range(32) for i in rng.sample(range(4),4)])
    scenarios=[]
    for direction in (1,-1):
        scenario=[]
        for _ in range(128):
            i=rng.randrange(4)
            scenario.append((rng.choice([-1,0,0,1]),w.frame(i+4,eyeballs),
                              w.expected[i+4]*direction,rng.random()<.5))
        scenarios.append(scenario)
    return pairs,physical,scenarios

def rollout(reader,scenario):
    states={k:0 for k in ('learned','stay','blind','oracle','fixed_cold')}
    totals=dict.fromkeys(states,0)
    accepted=0
    for shift,frame,change,coin in scenario:
        pred=reader(frame)
        for k in states:
            error=states[k]+shift
            choose={'learned':act(pred,error),'stay':False,'blind':coin and error!=0,
                    'oracle':abs(error+change)<abs(error),'fixed_cold':act(pred,-1)}[k]
            states[k]=error+int(choose)*change
            totals[k]+=abs(states[k])
            if k=='learned':
                accepted+=int(choose)
    return {**{'cost_'+k:v/len(scenario) for k,v in totals.items()},'accepted':accepted/len(scenario)}

def evaluate(reader,probes,w,direction,scenario):
    scores=[]
    for group in range(3):
        vals=[]
        for j in range(4*group,4*group+4):
            for f in probes[j]:
                dist=reader(f)
                v=value(dist,-1)
                assert abs(v+value(dist,1))<1e-12 and not act(dist,0)
                vals.append(v*(w.expected[j]*direction if group<2 else 1))
        scores.append(vals)
    p,s,n=scores
    return dict(P_both=fmean(v>1e-12 for v in p),S_both=fmean(v>1e-12 for v in s),
                S_zero=fmean(abs(v)<=1e-12 for v in s),S_auc=auc(s,n),S_amp=fmean(map(abs,s)),
                N_amp=fmean(map(abs,n)),**rollout(reader,scenario))

def simulate(seed):
    w=World(seed)
    probes=w.probes()
    pairs,blocks,scenarios=inputs(w,seed)
    rows=[]
    for arm in ARMS:
        model=Thermostat(contacts=arm!='isolated')
        for a,b,alt in pairs:
            model.see(a)
            if arm=='no_links':
                model.tick()
            model.see(alt if arm=='shuffle' else b)
            model.tick()
        assert all(not any(cell.changes) for cell in model.cells)
        row={'seed':seed,'arm':arm}
        for phase,direction,batch,scenario in zip(('first','reverse'),(1,-1),blocks,scenarios,strict=True):
            for frame,delta in batch:
                model.see(frame)
                model.tick(delta)
            result=evaluate(model.reader(),probes,w,direction,scenario)
            row.update({phase+'_'+k:v for k,v in result.items()})
        rows.append(row)
    return rows

def summarize(rows):
    rec={(int(r['seed']),r['arm']):r for r in rows}
    if len(rec)!=len(rows) or set(rec)!={(s,k) for s in IDS for k in ARMS}:
        raise ValueError('invalid records')
    est=bootstrap(len(IDS),seed=717173)
    def col(arm,key):
        return [rec[s,arm][key] for s in IDS]
    means={a:{k:fmean(col(a,k)) for k in rows[0] if k not in ('seed','arm')} for a in ARMS}
    estimates={}
    for stage in ('first_','reverse_'):
        for metric in ('P_both','S_both','S_auc','cost_learned','cost_stay','cost_oracle','cost_blind'):
            key=stage+metric
            estimates[key]=est(col('full',key))
        for a in ('shuffle','isolated'):
            key=stage+'S_both'
            estimates[key+'_over_'+a]=est([x-y for x,y in zip(col('full',key),col(a,key),strict=True)])
        for other in ('stay','blind','fixed_cold','shuffle','isolated'):
            values=col(other,stage+'cost_learned') if other in ARMS else col('full',stage+'cost_'+other)
            estimates[stage+'saving_vs_'+other]=est([x-y for x,y in zip(values,col('full',stage+'cost_learned'),strict=True)])
    return dict(n=len(IDS),means=means,estimates=estimates)

if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--workers',type=int,default=4)
    args=p.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    with ProcessPoolExecutor(args.workers) as pool:
        rows=[r for batch in pool.map(simulate,IDS) for r in batch]
    csv_save(args.output/'thermal.csv',rows)
    summary=summarize(rows)
    writejson(args.output/'summary.json',summary)
    print('Bytes per local cell',Local().nbytes())
    for k in summary['means']['full']:
        print(k,*(round(summary['means'][arm][k],5) for arm in ARMS))
