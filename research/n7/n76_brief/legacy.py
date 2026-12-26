"""N7.5 metrics retained for direct comparison, applied to all N7.6 readings."""
from statistics import fmean
from bisect import bisect_left,bisect_right
import csv
from schema import CFG,ARMS,check
STEPS=CFG["steps"]
TH=CFG["theta"]
PAT=("00","10","01","11")
STABLE=("A","B","AND","NONE")
PATHS={"A_to_B":("A","B"),"B_to_A":("B","A")}
PHASES=("switch","return","flip")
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


