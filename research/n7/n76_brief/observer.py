"""Read-only validation and paired analyses. No simulation modules or project imports."""
import argparse,csv,gzip,json,math,re
from contextlib import contextmanager
from pathlib import Path
from statistics import fmean
from hashlib import sha256
import legacy
from schema import ARMS,CFG,HEADER,TRACE,TRIP_HEADER,FORK,MODES,PATTERNS,ROOT,check

R=CFG['probes']
K=CFG['k']
TH=CFG['theta']
OLD=9+10
IX={a:i for i,a in enumerate(ARMS)}

def layout():
    for mode in ('noisy','clean'):
        for pat in PATTERNS:
            yield mode,'start',0,pat
        branches=[(mode,b) for b in FORK]
        if mode=='noisy':
            branches.extend([('blind','side'),('blind','zero')])
        for source,b in branches:
            for k in K:
                for pat in PATTERNS:
                    yield source,b,k,pat

@contextmanager
def reader(path,fields,digest):
    with gzip.open(path,'rt',encoding='ascii',newline='') as f:
        def stream():
            for line in f:
                digest.update(line.encode('ascii'))
                yield line
        it=csv.reader(stream(),strict=True)
        check(next(it,None)==fields,'Invalid header '+path.name)
        yield it
        check(next(it,None) is None,'Trailing data '+path.name)

def decode(it,seed,key,rep,d,fork):
    r=next(it,None)
    check(r is not None and len(r)==len(HEADER),'Truncated/malformed probe data')
    sc,phase,k,pat=key
    check(r[:6]==[str(seed),sc,phase,str(k),pat,str(rep)],f'Wrong order near {seed}/{key}/{rep}')
    if d is None:
        d=int(r[6])
    check(d in (-1,1) and int(r[6])==d,'Inconsistent network direction')
    if fork:
        y=d*int(pat=='11')*{'side':1,'same':1,'start':1,'zero':0,'flip':-1}[phase]
    else:
        y=legacy.expected(sc,phase,pat,d)
    check(int(r[7])==y and re.fullmatch('[0-9a-f]{64}',r[8]),'Bad target or history')
    values=tuple(map(float,r[9:9+len(ARMS)]))
    check(all(math.isfinite(v) and abs(v)<=1 for v in values),'Bad predictions')
    stats=tuple(map(int,r[9+len(ARMS):-1]))
    a,b,c,f,h,t,cl,wit,live=stats
    check(0<=c<=b<=a<=live<=16 and 0<=t<=h<=f<=16 and t<=c and 0<=cl<=wit<=h,'Bad memory trace')
    check(re.fullmatch('(?:0[0-6]){16}',r[-1]),'Bad frame')
    # On the two flip paths both signs may coexist. Otherwise every local change
    # from ordered is positive in the original orientation.
    if phase!='flip':
        reference=values[IX['ordered']]
        for field,count in [('cover',h),('soft',f),('half',f/2),('clash',cl),('gap',h-cl),('witness',wit)]:
            check(abs((values[IX[field]]-reference)*d-count*5/576)<1e-13,'Vote decomposition')
    check(abs(values[IX['cover']]+values[IX['ordered']]-values[IX['gap']]-values[IX['clash']])<1e-13,
          'Clash and gap must partition the coverage correction')
    return d,y,values,stats,r

def legacy_net(it,seed,proj):
    d=None
    groups={}
    pairs={}
    review={}
    for key in legacy.GROUPS:
        sc,phase,k,p=key
        vals=[]
        for i in range(R):
            d,y,v,stats,r=decode(it,seed,key,i,d,False)
            proj.update((','.join(r[:OLD])+'\n').encode('ascii'))
            if k==0 and phase in ('return','flip'):
                check(pairs.setdefault((sc,p,i),r[8:])==r[8:],'Divergence before feedback')
            if phase=='shared':
                review[p,i]=(v,stats,r[-1])
            vals.append(v)
        groups[key]=(y,tuple(zip(*vals,strict=True)))
    result=legacy.summarize(seed,groups)
    return d,review,result

def rare_table(seed,d,review):
    hits=[]
    for i in range(R):
        v,stats,_=review['11',i]
        a,b,c,h,r,t,cl,wit,live=stats
        ok={name:int(v[IX[name]]*d>=TH) for name in ('ordered','mixed','cover','width','half','soft','gap','clash','witness')}
        tag=('lost' if ok['mixed'] else 'missed_both') if not ok['ordered'] else 'already_hit'
        check(ok['soft']==ok['mixed'] and ok['ordered']<=ok['clash']<=ok['witness']<=ok['cover']<=ok['soft'],'Non-monotone shared readout')
        hits.append(dict(seed=seed,rep=i,group=tag,d=d,**{x:v[IX[x]] for x in ok},
                         **{'hit_'+x:u for x,u in ok.items()},alive=live,**dict(zip(TRACE,stats[:-1],strict=True))))
        if tag=='lost':
            check(t==r and h>0 and c>0,'Unexpected missing anchor')
    return hits

def fork_net(it,seed,d,review,rows):
    saved={}
    matched={}
    at={}
    for key in layout():
        sc,phase,k,p=key
        vals=[]
        tr=[]
        for rep in range(R):
            _,y,v,stats,r=decode(it,seed,key,rep,d,True)
            mode=sc if sc!='blind' else 'noisy'
            check(saved.setdefault((mode,p,rep),r[-1])==r[-1],'Mismatched panel')
            if mode=='clean':
                check(saved.setdefault((mode,p,'fixed'),r[-1])==r[-1],'Noise in clean probe')
            if phase=='start' and sc=='noisy':
                check(review[p,rep]==(v,stats,r[-1]),'Different shared/start snapshot')
            if sc=='blind':
                check(matched.setdefault((k,p,rep),(v,stats,r[-1]))==(v,stats,r[-1]),'Leak in masked branches')
            vals.append(v)
            tr.append(stats)
        metrics={s:fmean(z) for s,z in zip(TRACE+['alive'],zip(*tr,strict=True),strict=True)}
        for arm,x in zip(ARMS,zip(*vals,strict=True),strict=True):
            wrong=fmean((y*z<TH if y else abs(z)>=TH) for z in x)
            item=dict(seed=seed,mode=sc,branch=phase,k=k,pattern=p,arm=arm,truth=y,
                      error=wrong,oriented=fmean(z*d for z in x),mae=fmean(abs(y-z) for z in x),
                      strong=fmean(abs(z)>=TH for z in x),wrong_sign=fmean(y*z<=-TH for z in x),
                      weak=fmean(abs(z)<TH for z in x),**metrics)
            rows.append(item)
            at[sc,phase,k,p,arm]=item
    return at

def arm_metrics(at,arm):
    def get(branch,k,p='11',col='error'):
        return at['noisy',branch,k,p,arm][col]
    def pair(k):
        return (get('side',k)+get('zero',k))/2
    result={b+'_err':fmean(get(b,k) for k in K) for b in FORK}
    result.update(zero1=get('zero',1),side1=get('side',1),contrast1=get('side',1,col='oriented')-get('zero',1,col='oriented'),
        joint1=pair(1),joint_err=fmean(pair(k) for k in K),
        single_fp=fmean(get(b,k,p) for b in FORK for k in K for p in ('10','01')))
    return result

def specificity(gs,gz,ws,wz):
    """Average per-probe counts, using exchangeability over gap votes within a seed and k."""
    check(0<=ws<=gs and 0<=wz<=gz,'Impossible correction counts')
    rho=(ws+wz)/(gs+gz) if gs+gz else 0.
    effect=(ws-wz)*5/576
    expected=rho*(gs-gz)*5/576
    return rho,effect,expected,effect-expected

def routing(seed,at):
    for k in K:
        def cell_stats(b):
            r=at['noisy',b,k,'11','witness']
            return r['changed']-r['clash_count'],r['witness_count']-r['clash_count']
        gs,ws=cell_stats('side')
        gz,wz=cell_stats('zero')
        rho,eff,null,adv=specificity(gs,gz,ws,wz)
        def gain(b):
            return at['noisy',b,k,'11','witness']['oriented']-at['noisy',b,k,'11','clash']['oriented']
        check(abs(gain('side')-gain('zero')-eff)<1e-13,'Routing mismatch')
        yield dict(seed=seed,k=k,gaps_side=gs,gaps_zero=gz,selected_side=ws,selected_zero=wz,
                   fraction=rho,effect=eff,expected=null,routing=adv)

def parse_triples(it,seed):
    out=[]
    for mode in MODES:
        r=next(it,None)
        check(r and len(r)==len(TRIP_HEADER) and r[:2]==[str(seed),mode],'Unexpected triplet key')
        total,m,d,s,b,n=map(int,r[2:])
        check(min(m,d,s,b,n)>=0 and total==16*CFG['triples'] and total>=m==d+s+b+n,'Bad triplets')
        if mode in ('blind','clean'):
            check(d==s==0,'Distinguished locally identical matched contexts')
        out.append(dict(zip(TRIP_HEADER,[seed,mode,total,m,d,s,b,n],strict=True),
                        selectivity=(d-s)/total,eligible_rate=m/total))
    return out

def average(rows,keys,fields):
    groups={}
    for r in rows:
        groups.setdefault(tuple(r[k] for k in keys),[]).append(r)
    return [dict(zip(keys,key,strict=True),**{k:fmean(row[k] for row in part) for k in fields})
            for key,part in groups.items()]

def run(source,out,split):
    check(not out.exists(),'Use a fresh results folder')
    lo,hi=CFG[split]
    projection=sha256((','.join(HEADER[:OLD])+'\n').encode('ascii'))
    digests={n:sha256() for n in ('legacy','fork','triplets')}
    def one(name):
        return reader(source/(name+'.csv.gz'),TRIP_HEADER if name=='triplets' else HEADER,digests[name])
    networks=[]; paths=[]; triples=[]; rare=[]; details=[]; routes=[]
    with one('legacy') as old,one('fork') as fork,one('triplets') as tri:
        for seed in range(lo,hi+1):
            d,review,(summary,curves,_)=legacy_net(old,seed,projection)
            e=rare_table(seed,d,review)
            rare.extend(e)
            data=fork_net(fork,seed,d,review,details)
            matched=parse_triples(tri,seed)
            route=list(routing(seed,data))
            routes.extend(route)
            matched[0]['routing']=fmean(e['routing'] for e in route)
            for other in matched[1:]:
                other['routing']=''
            triples.extend(matched)
            for row in summary:
                row.update(arm_metrics(data,row['arm']))
            networks.extend(summary)
            paths.extend(curves)
    if split=='dev':
        check(projection.hexdigest()==CFG['dev_parent_sha'],'Historical predictions differ')
        check(sum(z['group']=='lost' for z in rare)==47,'N7.5 audit failed')
    from limits import assess
    criteria=assess(networks,triples,split)
    out.mkdir(parents=True,exist_ok=False)
    def dump(name,v):
        (out/(name+'.json')).write_bytes((json.dumps(v,indent=2,allow_nan=False)+'\n').encode())
    def save(name,data):
        legacy.save(out/(name+'.csv'),data)
    save('networks',networks)
    save('means',average(networks,['arm'],list(networks[0])[2:]))
    save('fork_means',average(details,['mode','branch','k','pattern','arm'],list(details[0])[7:]))
    save('transition_means',average(paths,['arm','path','phase','step'],list(paths[0])[5:]))
    save('triplet_networks',triples)
    save('rare',rare)
    save('routing',routes)
    dump('criteria',criteria)
    dump('check',dict(split=split,networks=hi-lo+1,legacy_rows=len(legacy.GROUPS)*R*(hi-lo+1),
        fork_rows=len(list(layout()))*R*(hi-lo+1),arms=ARMS,original_projection=projection.hexdigest(),
        raw_sha256={k:h.hexdigest() for k,h in digests.items()},
        protocol_sha256=sha256((ROOT/'protocol.json').read_bytes()).hexdigest()))
    print('Scored',hi-lo+1,'networks in',split)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('raw',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--split',choices=('dev','confirm'),required=True)
    a=p.parse_args()
    run(a.raw,a.output,a.split)
