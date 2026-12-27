"""Audit the original N7.7 window, then split interventions by time relative to inversion."""
from pathlib import Path
import csv,gzip,json,statistics,sys
def read(path):
    with gzip.open(path,'rt') as f: return [json.loads(x) for x in f]
def stats(seq):
    return [sum(abs(v[0]) for v in seq)]+[sum(t[i] for t in seq) for i in (1,2,3,4)]
def tally(x):
    out=dict(arm=x['arm'],seed=x['seed'],alarm=x['alarm'] or 0)
    t=x['alarm'] or 256
    rows=x['post'].get('actual',[])
    parent=x['early']
    assert len(parent)==t
    tracks=[(parent+[p[j] for p in rows[:256-t]])[64:] for j in range(3)]
    for label,seq in zip(('wait','blind','learn'),tracks):
        assert len(seq)==192
        for tag,value in zip(('cost','take','harm','empty','skip'),stats(seq)):out[label+'_'+tag]=value
    out.update(end_empty=int(x['end']==0),resumed=int(any(p[2][1] for p in rows[8:256-t])))
    if rows:
        assert all(p[2]==p[1] for p in rows[:8])
        def delta(chunk,u=2,v=1):return sum(abs(p[u][0])-abs(p[v][0]) for p in chunk)
        out.update(preflip=int(t<192),n_after=max(248-t,0),resumed128=int(any(p[2][1] for p in rows[8:136])),
            delta_burst=delta(rows[:min(8,256-t)],2,0),delta_phys=delta(rows[:256-t],1,0),
            delta_info=delta(rows[:256-t]),delta_info_pre=delta(rows[:max(0,192-t)]),
            delta_info_flip=delta(rows[max(0,192-t):256-t]),delta_info_128=delta(rows[8:136]),
            delta_total_136=delta(rows[:136],2,0),delta_total_128=delta(rows[8:136],2,0),
            offset8=rows[7][1][0]-rows[7][0][0],
            delta_info_128_no_flip=delta(x['post'].get('no_flip',rows)[8:136]))
        assert out['delta_info']==out['delta_info_pre']+out['delta_info_flip']
        assert out['delta_phys']+out['delta_info']==out['learn_cost']-out['wait_cost']
        if t<192:assert rows[:192-t]==x['post']['no_flip'][:192-t]
    return out
def score(path,outfile):
    data=read(path)
    assert [(r['seed'],r['arm']) for r in data]==[(i,a) for i in range(977031000,977031256) for a in ('H','witness')]
    result=[tally(r) for r in data]
    keys=list(max(result,key=len))
    for a in ('H','witness'):
        rows=[r for r in result if r['arm']==a]
        print(a,'alarm/resumed/empty',sum(bool(r['alarm']) for r in rows),sum(r['resumed'] for r in rows),sum(r['end_empty'] for r in rows))
        for b in ('wait','blind','learn'):
            print(b, *[sum(r[b+'_'+m] for r in rows)/(49152 if m=='cost' else 1) for m in ('cost','take','harm','empty','skip')])
        for t in ('wait','blind'):
            d=[r['learn_cost']-r[t+'_cost'] for r in rows]
            print(t,sum(d)/49152,sum(x<0 for x in d),d.count(0),sum(x>0 for x in d))
        selected=[r for r in rows if r['alarm']]
        for label,sub in [('any',selected),('before',[r for r in selected if r['preflip']]),('during',[r for r in selected if not r['preflip']])]:
            print(label,len(sub),'observed free steps',sum(r['n_after'] for r in sub),'resumed',sum(r['resumed'] for r in sub),'128',sum(r['resumed128'] for r in sub))
            print('old sums',*[str(k)+' '+str(sum(r[k] for r in sub)) for k in ['delta_phys','delta_info_pre','delta_info_flip','delta_info']])
            for k in ('delta_info_128','delta_info_128_no_flip','delta_total_136'):
                vals=[r[k] for r in sub]
                print(k,round(statistics.fmean(vals)/(136 if k.endswith('136') else 128),5),sum(x<0 for x in vals),sum(x>0 for x in vals))
    with Path(outfile).open('x',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=keys,lineterminator='\n');w.writeheader();w.writerows(result)
if __name__=='__main__':score(*sys.argv[1:])
