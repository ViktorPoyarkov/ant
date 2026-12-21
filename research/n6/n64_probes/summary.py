"""Paired network statistics. All reported deltas are first loss minus second loss."""
import csv,json,argparse
from pathlib import Path
from statistics import fmean
from probe import CFG,HISTORY,PILOT,MODELS
from source import FRESH,ARMS,size
from ant.n64.analysis import bootstrap

def load(path):
    with path.open(encoding='utf8') as f:
        return list(csv.DictReader(f))

def analyze(folder,stage,ids):
    rows=load(folder/(stage+'.csv'))
    d={(int(r['seed']),r['case'],r['model']):r for r in rows}
    cases={'history':['balanced_ABA'],'pilot':['balanced_ABA','balanced_AAA','mixed_ABA','mixed_AAA','rare_ABA','equal_ABA'],
           'fresh':['balanced_ABA','mixed_ABA','balanced_AAA']}[stage]
    def models(c):
        if stage=='fresh':return ARMS
        return MODELS+ (('sham',) if c.startswith('mixed') else ())
    assert len(rows)==len(d) and set(d)=={(s,c,m) for s in ids for c in cases for m in models(c)}
    est=bootstrap(dict(CFG,seeds=[ids.start,ids.stop-1]))
    result={}
    for c in cases:
        for s in ids:
            for k in ('wires_sha256','cues_sha256','or_sha256','messages_sha256','support','change_n','return_n'):
                assert len({d[s,c,m][k] for m in models(c)})==1
        keys=['brier','positive','negative','change_positive','return_positive','change_negative','return_negative']
        if stage=='fresh':keys+=['ac_brier','bd_brier']
        series={(m,k):[float(d[s,c,m][k]) for s in ids] for m in models(c) for k in keys}
        means={m:{k:fmean(series[m,k]) for k in keys} for m in models(c)}
        def diff(a,b,k):
            return est([x-y for x,y in zip(series[a,k],series[b,k],strict=True)])
        pairs=[('levels','or'),('parent2','levels'),('parent2','or'),('port','levels'),('port','rotated')]
        if stage=='fresh':
            pairs+=[('trust','levels'),('trust','port'),('trust','port2'),('trust','or'),('trust_single','trust'),('port','or')]
        elif c.startswith('balanced'):
            pairs+=[('own','levels'),('other','or'),('parent32','or'),('half','levels')]
        elif c.startswith('mixed'):
            pairs+=[('parent2','sham')]
        contrasts={a+'_minus_'+b:{k:diff(a,b,k) for k in keys} for a,b in pairs}
        result[c]=dict(means=means,deltas=contrasts)
    if stage=='fresh':
        checks={c+'_'+m:result[c]['deltas']['port_minus_'+m]['brier']['high']<0 for m in ('levels','rotated') for c in ('balanced_ABA','mixed_ABA')}
        result['checks']=checks
        result['memory']=size()
    return result

def contributors(folder):
    rows=load(folder/'source_bins.csv')
    est=bootstrap(dict(CFG,seeds=[FRESH.start,FRESH.stop-1]))
    report={}
    for c in ('balanced_ABA','balanced_AAA','mixed_ABA'):
        for w in ('change','return'):
            total={}
            delta={s:0. for s in FRESH}
            for origin in ('focal','rest'):
                part=[r for r in rows if r['case']==c and r['window']==w and r['origin']==origin]
                def add(key):
                    return sum(float(r[key]) for r in part)
                n=add('total')
                count={m:add(m+'_sum')/n for m in ARMS}
                effect={m:sum(float(r[m+'_pos'])/int(r['support']) for r in part)/len(FRESH) for m in ARMS}
                total[origin]=dict(n=int(n),false=int(n-add('hits')),rate=add('hits')/n,mean_forecasts=count,positive_loss_contribution=effect)
                if origin=='focal':
                    for r in part:delta[int(r['seed'])]=(int(r['total'])-int(r['hits']))/4
            total['focal_false_fraction']=total['focal']['false']/(total['focal']['false']+total['rest']['false'])
            if c.startswith('balanced'):
                report.setdefault('base',{})[c+w]=delta
            report[c+'_'+w]=total
    bag=report.pop('base')
    report['extra_focal_false_per_receiver']={w:est([bag['balanced_ABA'+w][s]-bag['balanced_AAA'+w][s] for s in FRESH]) for w in ('change','return')}
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('folder',type=Path)
    f=p.parse_args().folder
    for stage,ids in [('fresh',FRESH),('history',HISTORY),('pilot',PILOT)]:
        result=analyze(f,stage,ids)
        if stage=='fresh':result['singletons']=contributors(f)
        (f/(stage+'.json')).write_bytes((json.dumps(result,indent=2,sort_keys=True,allow_nan=False)+'\n').encode())
        print(stage, result.get('checks','OK'),flush=True)
