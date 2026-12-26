"""Independent N7.5 observer. Only the standard library and protocol.json are needed.
Wide raw predictions for each single probe are mandatory. All ranks are computed here.
"""
from pathlib import Path
from argparse import ArgumentParser
from bisect import bisect_left,bisect_right
from statistics import fmean
from itertools import groupby
from hashlib import sha256
from math import isfinite
import csv, gzip, json, re

ROOT=Path(__file__).resolve().parent
CFG=json.loads((ROOT/'protocol.json').read_text(encoding='utf8'))
ARMS=CFG['arms']
STEPS=CFG['steps']
TH=CFG['theta']
PAT=('00','10','01','11')
STABLE=('A','B','AND','NONE')
PATHS={'A_to_B':('A','B'),'B_to_A':('B','A')}
PHASES=('switch','return','flip')
HEADER=['seed','scenario','phase','step','pattern','rep','d','truth','tape',*ARMS]


def check(ok,msg):
    if not ok:
        raise ValueError(msg)


def layout():
    for sc in STABLE:
        for p in PAT:
            yield sc,'stable',64,p
    yield 'ONCE','once',64,'W'
    for p in ('11','10','01'):
        yield 'shared','shared',64,p
    for sc in PATHS:
        for phase in PHASES:
            for step in STEPS:
                for p in ('10','01'):
                    yield sc,phase,step,p

GROUPS=tuple(layout())


def expected(sc,phase,p,d):
    if sc=='ONCE':
        return d
    rule=PATHS[sc][int(phase=='switch')] if sc in PATHS else sc
    active={'A':p[0]=='1','B':p[1]=='1','AND':p=='11','NONE':False,'shared':p=='11'}[rule]
    return (-d if phase=='flip' else d)*active


def parse_seed(seed,iterator):
    direction=None
    tokens={}
    batch={}
    for key in GROUPS:
        sc,phase,k,p=key
        probes=[]
        for rep in range(CFG['probes']):
            line=next(iterator,None)
            check(line is not None and len(line)==len(HEADER),'Truncated or malformed data')
            sid,name,st,step,pat,number,sign,truth,tape,*arm_values=line
            check((int(sid),name,st,int(step),pat,int(number))==(seed,sc,phase,k,p,rep),
                  f'Unexpected order or key at {seed} {key} {rep}')
            d=int(sign)
            if direction is None:
                direction=d
            check(d==direction and d in (-1,1) and int(truth)==expected(sc,phase,p,d),'Bad target')
            check(re.fullmatch(r'[0-9a-f]{64}',tape),'Invalid tape signature')
            x=tuple(map(float,arm_values))
            check(all(isfinite(v) and -1<=v<=1 for v in x),'Bad prediction')
            if phase=='return' and k==0:
                tokens[sc,p,rep]=(tape,x)
            if phase=='flip' and k==0:
                check(tokens[sc,p,rep]==(tape,x),'Different predictions or histories before feedback')
            probes.append(x)
        batch[key]=(expected(sc,phase,p,direction),tuple(zip(*probes,strict=True)))
    check(next(iterator,None) is None,'Extra rows in a network')
    return batch


def rank(yes,no):
    other=sorted(abs(x) for x in no)
    return sum(bisect_left(other,abs(v))+bisect_right(other,abs(v)) for v in yes)/(2*len(yes)*len(no))


def confusion(active,neutral,d):
    y=[v*d for v in active]
    m=fmean(v<TH for v in y)
    f=fmean(abs(v)>=TH for v in neutral)
    wrong=fmean(v<=-TH for v in y)
    weak=fmean(abs(v)<TH for v in y)
    check(abs(m-wrong-weak)<1e-12,'Inconsistent miss')
    return dict(miss=m,fp=f,ber=(m+f)/2,wrong=wrong,weak=weak,
                rank=rank(active,neutral),signed_rank=oriented_rank(y,neutral),
                nonzero=fmean(v!=0 for v in neutral),bad_sign=fmean(v<=0 for v in y))


def oriented_rank(active_aligned,neutral):
    other=sorted(abs(x) for x in neutral)
    return sum(bisect_left(other,v)+bisect_right(other,v) for v in active_aligned)/(2*len(active_aligned)*len(neutral))


def crossing(rows):
    return next((a['step'] for a,b in zip(rows,rows[1:]) if a['rank']>.5 and b['rank']>.5),None)


def summarize(seed,batch):
    out=[]
    curves=[]
    events=[]
    for j,arm in enumerate(ARMS):
        def get(key):
            y,probes=batch[key]
            return y,probes[j]
        def err(sc,p,phase='stable'):
            y,vals=get((sc,phase,64,p))
            return fmean(y*v<TH if y else abs(v)>=TH for v in vals)
        s=dict(seed=seed,arm=arm)
        s['fp']=fmean([err('A','01'),err('B','10')])
        s['miss']=fmean(err(n,p) for n,p in [('A','10'),('A','11'),('B','01'),('B','11')])
        s['AND']=(err('AND','11')+fmean(err('AND',p) for p in ('00','10','01')))/2
        s['MAE']=fmean(fmean(abs(v-y) for v in col) for sc in STABLE for pat in PAT
                       for y,col in [get((sc,'stable',64,pat))])
        s['W']=1-err('ONCE','W','once')
        rm=err('shared','11','shared')
        s['shared_64_recall']=1-rm
        s['shared_64_fp']=fmean(err('shared',p,'shared') for p in ('10','01'))
        s['shared_64_ber']=(rm+s['shared_64_fp'])/2
        for phase in PHASES:
            by_direction=[]
            for sc in PATHS:
                direction=[]
                for k in STEPS:
                    pairs=[get((sc,phase,k,p)) for p in ('10','01')]
                    (d,yes),(_,no)=sorted(pairs,key=lambda x: abs(x[0]),reverse=True)
                    direction.append(dict(seed=seed,arm=arm,path=sc,phase=phase,step=k,**confusion(yes,no,d)))
                curves.extend(direction)
                step=crossing(direction)
                events.append(dict(seed=seed,arm=arm,path=sc,phase=phase,observed=int(step is not None),
                                  start=step if step is not None else '',verified_at=STEPS[STEPS.index(step)+1] if step is not None else ''))
                by_direction.append(direction)
            for k in (8,32):
                for field in ('miss','fp','ber','rank','nonzero','signed_rank','wrong','weak','bad_sign'):
                    s[f'{phase}{k}_{field}']=fmean(r[STEPS.index(k)][field] for r in by_direction)
        s.update(A5=s['switch32_ber'],new_miss=s['switch32_miss'],old_nonzero=s['switch32_nonzero'],
                 back_8_miss=s['return8_miss'],back_8_fp=s['return8_fp'],back_8=s['return8_ber'],
                 back_32_miss=s['return32_miss'],back_32_fp=s['return32_fp'],back_32=s['return32_ber'])
        out.append(s)
    return out,curves,events


def save(path,rows):
    with path.open('x',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


def run(source,output,split):
    check(not output.exists(),'Use a new output path')
    start,stop=CFG[split]
    rows,curves,events=[],[],[]
    op=gzip.open if source.suffix=='.gz' else open
    digest=sha256()
    with op(source,'rt',encoding='utf-8',newline='') as f:
        def feed():
            for line in f:
                digest.update(line.encode('utf8'))
                yield line
        rd=csv.reader(feed(),strict=True)
        check(next(rd)==HEADER,'Incorrect header')
        for seed,group in groupby(rd,key=lambda v:int(v[0])):
            check(seed==start+len(rows)//len(ARMS) and seed<=stop,'Unexpected seed')
            per,history,times=summarize(seed,parse_seed(seed,group))
            rows.extend(per)
            curves.extend(history)
            events.extend(times)
    check(len(rows)==(stop-start+1)*len(ARMS),'Missing seeds')
    means=[]
    for arm in ARMS:
        group=[r for r in rows if r['arm']==arm]
        means.append(dict(arm=arm,**{k:fmean(r[k] for r in group) for k in group[0] if k not in ('seed','arm')}))
    from limits import assess
    decisions=assess(rows,split)
    output.mkdir(parents=True,exist_ok=False)
    (output/'criteria.json').write_bytes((json.dumps(decisions,indent=2)+'\n').encode())
    for name,table in [('networks',rows),('means',means),('curves',curves),('crossings',events)]:
        save(output/(name+'.csv'),table)
    metadata=dict(split=split,seed_range=[start,stop],raw_sha256=digest.hexdigest(),
                  raw_rows=(stop-start+1)*len(GROUPS)*CFG['probes'],arms=ARMS,
                  protocol_sha256=sha256((ROOT/'protocol.json').read_bytes()).hexdigest())
    (output/'check.json').write_bytes((json.dumps(metadata,indent=2)+'\n').encode())
    print(split,metadata['raw_rows'],'frames')


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('input',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--split',choices=('dev','confirm'),required=True)
    args=p.parse_args()
    run(args.input,args.output,args.split)
