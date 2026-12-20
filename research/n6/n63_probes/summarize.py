"""Paired summaries. Use exactly N6.3's whole-network resampling."""
import argparse
from pathlib import Path
from statistics import fmean
from concurrent.futures import ProcessPoolExecutor
import json, csv, sys
sys.path.insert(0,str(Path.cwd()))
from ant.n6.experiment import ci
from pilot import CFG,IDS,RULES,SCENARIOS,RARE
from visibility import CASES,FIRST

def readfile(f):
    with f.open('r',encoding='utf8') as file:
        return [{k:(v if k in ('case','model') or k.endswith('sha256') else int(v) if v.isdecimal() else float(v))
                 for k,v in row.items()} for row in csv.DictReader(file)]

def contrast(x):
    stats=ci(CFG,x)
    stats.update(n=len(x),positive=sum(v>0 for v in x),negative=sum(v<0 for v in x))
    return stats

def replay(rows):
    assert [(r['seed'],r['case']) for r in rows]==[(s,c) for s in range(90000,90256) for c in CASES]
    result={}
    for c in CASES:
        group=[r for r in rows if r['case']==c]
        counts={}
        for w,windows in [('change',['change']),('return',['return']),('both',['change','return']),('all',['all'])]:
            counts[w]={}
            for channel in ('ac','bd'):
                for kind in ('tp','fp'):
                    for rank in FIRST:
                        key=f'{channel}_{rank}_{kind}'
                        cnt={stat:sum(r[f'{t}_{key}_{stat}'] for t in windows for r in group)
                             for stat in ('sent','any','flips')}
                        assert cnt['any']<=cnt['sent'] and cnt['any']<=cnt['flips']<=4*cnt['any']
                        counts[w][key]=cnt
        changes={}
        for k in (('change_positive','return_positive') if c=='rare_ABA' else ('brier','late')):
            changes[k]={}
            for m in ('fast','only_first','only_later'):
                changes[k][m+'_minus_gate']=contrast([r[m+'_'+k]-r['gate_'+k] for r in group])
            changes[k]['only_later_minus_fast']=contrast([r['only_later_'+k]-r['fast_'+k] for r in group])
        result[c]=dict(counts=counts,contrasts=changes)
    return result

def pilot(rows):
    d={(r['case'],r['model'],r['seed']):r for r in rows}
    cases=[c+'_'+p for c,paths in SCENARIOS.items() for p in paths]
    def models(c):
        names=['gate','fixed','always',*RULES]
        if c in RARE:
            names+=['random_'+m for m in RULES]
        if c=='clear_ABA':
            names+=['coin','calendar']
        return names
    assert len(d)==len(rows) and set(d)=={(c,m,s) for c in cases for m in models(c) for s in IDS}
    for s in IDS:
        for c in cases:
            for k in ('site','switch','back','tape_sha256','inputs_sha256','change_n','return_n'):
                assert len({d[c,m,s][k] for m in models(c)})==1
            for m in RULES:
                for k in ('pulses_ac','pulses_bd'):
                    assert d[c,m,s][k]<=d[c,'gate',s][k]
                    if c in RARE:
                        assert d[c,m,s][k]==d[c,'random_'+m,s][k]
        for key in ('site','switch','back','change_n','return_n'):
            assert len({d[c,'gate',s][key] for c in ('rare_ABA','balanced_ABA','mixed_ABA') if c in cases})==1
        for c in ('clear','noisy','rare','mixed'):
            assert d[c+'_ABA','gate',s]['tape_sha256']==d[c+'_AAA','gate',s]['tape_sha256']
    def delta(c,a,b,k):
        return contrast([d[c,a,s][k]-d[c,b,s][k] for s in IDS])
    keys=list(rows[0])[9:]
    avgs={c:{m:{k:fmean(d[c,m,s][k] for s in IDS) for k in keys} for m in models(c)} for c in cases}
    checks={}
    extra={}
    for m in RULES:
        report={}
        def upper(label,c,a,b,k,threshold):
            q=delta(c,a,b,k)
            report[label]=dict(**q,limit=threshold,inside=q['high']<threshold)
        def gain(label,c,a,b,k):
            q=delta(c,a,b,k)
            report[label]=dict(**q,limit=0,inside=q['low']>0)
        for w in ('change','return'):
            upper(w+'_positive','rare_ABA',m,'always',w+'_positive',CFG['rare_margin'])
            upper(w+'_recall_loss','rare_ABA','gate',m,w+'_recall',CFG['recall_margin'])
        upper('stationary','clear_AAA',m,'fixed','brier',CFG['stationary_margin'])
        for k in ('brier','late'):
            upper('noise_'+k,'noisy_AAA',m,'gate',k,CFG['noise_margin'])
        for b in ('gate','random_'+m):
            gain('gain_vs_'+b.split('_')[0],'rare_ABA',b,m,'return_positive')
        for b in ('fixed','always','calendar','coin'):
            gain('gain_vs_'+b,'clear_ABA',b,m,'change_cost')
        assert len(report)==13
        checks[m]=report
        extra[m]={}
        for c in cases:
            fields=['brier','late','change_cost','return_cost','change_positive','return_positive']
            extra[m][c]={k:delta(c,m,'gate',k) for k in fields}
        if m!='fast':
            extra[m]['minus_fast']={c+'_'+k:delta(c,m,'fast',k) for c in ('noisy_AAA','rare_ABA')
                                    for k in (('brier','late') if c=='noisy_AAA' else ('change_positive','return_positive'))}
    return dict(means=avgs,checks=checks,model_minus_gate=extra)

def save(job):
    path,stem=job
    rows=readfile(path/(stem+'.csv'))
    result=(pilot if stem=='pilot' else replay)(rows)
    (path/(stem+'.json')).write_bytes((json.dumps(result,indent=2,sort_keys=True,allow_nan=False)+'\n').encode())
    print(stem,len(rows),'rows checked')

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('folder',type=Path)
    a=p.parse_args()
    with ProcessPoolExecutor(max_workers=2) as pool:
        list(pool.map(save,((a.folder,stem) for stem in ('pilot','replay'))))
