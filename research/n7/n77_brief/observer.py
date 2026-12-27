"""Independent N7.7 observer for the compact pilot log, with no imports from the model."""
import argparse,csv,gzip,hashlib,json,math,re
from itertools import groupby
from pathlib import Path
from statistics import fmean
from common import CORE,BASELINES,EXTRA,PLAN,COLUMNS,TH,N,STAGES,SPEC,ROOT,DEV,require,key

def phases(branch):
    return ('swap','return') if PLAN[branch] in EXTRA else STAGES
def parent(br,ph):
    a,p,m=PLAN[br]
    if ph=='familiar':return None
    if ph in ('swap','unchanged'):
        return key(a,p,'chosen' if (a,p,m) in EXTRA else m),'familiar'
    return br,('swap' if ph=='return' else 'return')
def parse(raw):
    seed,name,phase,k,d,pat,shock,slot,delta,frame,delay,before,z,intent,take,obs,after=raw
    s,k,d,w,l,y,t,e,u,a,f=map(int,(seed,k,d,shock,slot,delta,delay,before,intent,take,after))
    require(name in PLAN and phase in phases(name) and k in range(1,N+1),'Unexpected key')
    require(pat in SPEC['cue_multiplicities'] and d in (-1,1) and w in (-1,0,1) and l in (0,1)
            and 2<=t<=4 and re.fullmatch('(?:0[0-6]){16}',frame),'Bad exogenous row')
    direction=-d if phase=='flip' else d
    expected={'10':-direction,('00' if phase=='swap' else '11'):direction}.get(pat,0)
    require(y==expected and f==e+a*y,'Bad causal order or outcome')
    reader,policy,mode=PLAN[name]
    if mode=='base':
        require(z=='' and a==u==int(reader=='oracle' and e*y<0) and obs=='','Bad control')
        v=None
    else:
        v=float(z)
        require(math.isfinite(v) and -1<=v<=1,'Prediction out of range')
        want=(e>0 and v<0) or (e<0 and v>0)
        if policy=='cut' and abs(v)<TH:want=False
        mark=phase=='swap' and l==1
        require(u==int(want) and a==int(want or (mark and mode in ('force','sham'))),'Choice mismatch')
        admit=mode=='full' or want or (mark and mode in ('force','watch'))
        require(obs==(str(y) if admit else ''),'Unobserved delta must be blank')
    return s,name,phase,k,(d,pat,w,l,y,frame,t),e,v,u,a,obs,f

def read_network(seed,rows,trace,extra):
    log={}; plans={}; signs=set()
    for raw in rows:
        s,b,h,k,x,e,v,u,a,obs,f=parse(raw)
        require(s==seed,'Bad network')
        signs.add(x[0])
        require(plans.setdefault((h,k),x)==x,'Divergent exogenous data')
        seq=log.setdefault((b,h),[])
        require(len(seq)==k-1,'Missing or repeated step')
        seq.append((x,e,v,u,a,obs,f))
    expected={(b,h) for b in PLAN for h in phases(b)}
    require(len(signs)==1 and set(log)==expected,'Incomplete branches')
    for h in STAGES:
        for base in range(0,N,8):
            block=[plans[h,i] for i in range(base+1,base+9)]
            require(sum(v[3] for v in block)==1,'Probe quota')
            require(all(sum(v[1]==cue for v in block)==n for cue,n in SPEC['cue_multiplicities'].items()),'Cue balance')
    for k in range(1,N+1):
        x,y=plans['swap',k],plans['unchanged',k]
        require(x[:4]+x[5:]==y[:4]+y[5:],'Non-paired fork')
    require(trace['seed']==seed and trace['cell_bytes']<=8192 and trace['warm'][0]==64,'Metadata mismatch')
    snaps={}
    for t in trace['history']:
        for b in t['branches']:
            tag=b,t['phase']
            require(tag not in snaps and 0<=t['active_next']<=16,'Invalid state key')
            snaps[tag]=t
    require(set(snaps)=={(b,h) for b,h in expected if PLAN[b] not in BASELINES},'Missing state')
    for (b,h),state in snaps.items():
        prev=parent(b,h)
        origin=trace['warm'] if prev is None else snaps[prev]['post']
        require(state['pre']==origin and state['post'][0]-origin[0]==64,'Broken state continuity')
    for arm in ('H','witness'):
        branches=[key(arm,'cut',mode) for mode in ('chosen','watch','force','sham')]
        for k in range(N):
            visits=[log[b,'swap'][k] for b in branches]
            require(all(r[:4]==visits[0][:4] for r in visits),'Diverged before treatment')
            if visits[0][0][3] and not visits[0][3]:
                require(visits[2][4]==visits[3][4]==1 and visits[2][6]==visits[3][6] and
                    visits[2][5]!='' and visits[3][5]=='' and visits[1][4]==0 and visits[1][5]!='','Wrong intervention')
                break
    for a in SPEC['readings']:
        for h in STAGES:
            x=log[key(a,'sign','full'),h]
            y=log[key(a,'cut','full'),h]
            require(all(m[2]==n[2] for m,n in zip(x,y,strict=True)),'Full feedback leak')
    from checks import audit_pairs, audit_timeout
    extra["pairs"].extend(audit_pairs(seed,log))
    extra["alarms"].extend(audit_timeout(seed,log,snaps,extra["index"]))
    results=[]
    for b in PLAN:
        for h in phases(b):
            seq=log[b,h]; prev=parent(b,h)
            prior=log[prev][-1][-1] if prev else 0
            require(len(seq)==N,'Partial chain')
            vals={k:0 for k in ('cost','early_cost','late_cost','peak','actions','measured','extra_seen',
                'extra_taken','helps','harms','empty_actions','skipped_help','ignored_nonzero','weak_veto','frozen_diff')}
            for j,(x,e,v,u,a,obs,f) in enumerate(seq):
                _,_,w,slot,delta,_,_=x
                require(e==prior+w,'Broken temperature chain')
                prior=f
                vals['cost']+=abs(f)
                vals['early_cost']+=abs(f)*(j<16)
                vals['late_cost']+=abs(f)*(j>=48)
                vals['peak']=max(vals['peak'],abs(f))
                vals['actions']+=a
                vals['measured']+=obs!=''
                vals['extra_seen']+=int(obs!='' and not u)
                vals['extra_taken']+=a-u
                vals['helps']+=abs(f)<abs(e)
                vals['harms']+=abs(f)>abs(e)
                vals['empty_actions']+=a and delta==0
                vals['skipped_help']+=not a and e*delta<0
                vals['ignored_nonzero']+=obs=='' and delta!=0
                if v is not None:
                    vals['weak_veto']+=0<abs(v)<TH and v*e<0
                    vals['frozen_diff']+=int(0<abs(v)<TH)
            require(vals['actions']==vals['helps']+vals['harms']+vals['empty_actions'],'Action balance')
            vals['active_end']=snaps[b,h]['active_next'] if (b,h) in snaps else -1
            vals['end_error']=prior
            results.append(dict(seed=seed,branch=b,phase=h,**vals))
    return results

def save(path,rows):
    with path.open('x',encoding='utf-8',newline='') as fp:
        w=csv.DictWriter(fp,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)

def summarize(rows):
    tab={(r['seed'],r['branch'],r['phase']):r for r in rows}
    result=[]
    for seed in sorted({r['seed'] for r in rows}):
        for b in PLAN:
            r=dict(seed=seed,branch=b)
            for phase in phases(b):
                x=tab[seed,b,phase]
                r[phase]=x['cost']/N
                r[phase+'_early']=x['early_cost']/16
                r[phase+'_late']=x['late_cost']/16
                r[phase+'_inactive']=int(x['active_end']==0)
            for label,window in (('main',SPEC['primary_window']),('probe',SPEC['trial_window'])):
                if not set(window).issubset(phases(b)):continue
                group=[tab[seed,b,ph] for ph in window]
                for col in ('cost','actions','measured','helps','harms','empty_actions','skipped_help','ignored_nonzero',
                            'extra_taken','extra_seen','weak_veto','frozen_diff'):
                    r[label+'_'+col]=sum(g[col] for g in group)/(N*len(group))
            result.append(r)
    keys=list(result[0])
    wide=[{k:r.get(k,'') for k in keys} for r in result]
    means=[]
    for branch in PLAN:
        group=[r for r in result if r['branch']==branch]
        means.append(dict(branch=branch,**{k:fmean(r[k] for r in group) if k in group[0] else '' for k in keys[2:]}))
    return wide,means

def run(raw,out,split):
    require(not out.exists(),'Output exists')
    lo,hi=SPEC['dev' if split=='dev' else 'confirm_proposed']
    from checks import sparse_rows,audit_restart
    yy=[]
    extra=dict(index=sparse_rows(raw/'timeout.csv'),pairs=[],alarms=[])
    digest=hashlib.sha256()
    with gzip.open(raw/'actions.csv.gz','rt',encoding='ascii',newline='') as fp,(raw/'states.jsonl').open() as tf:
        def lines():
            for line in fp:
                digest.update(line.encode('ascii'))
                yield line
        rd=csv.reader(lines(),strict=True)
        require(tuple(next(rd))==COLUMNS,'Schema')
        groups=groupby(rd,key=lambda r:int(r[0]))
        for seed,(sid,rows),meta in zip(range(lo,hi+1),groups,tf,strict=True):
            require(seed==sid,'Network order')
            yy.extend(read_network(seed,rows,json.loads(meta),extra))
    networks,means=summarize(yy)
    from decision import assess
    require(not extra["index"],"Unpaired timeout row")
    results=assess(networks+extra["alarms"],split)
    out.mkdir(parents=True)
    for name,table in [('phase',yy),('networks',networks),('means',means)]:
        save(out/(name+'.csv'),table)
    save(out/'pairs.csv',extra['pairs'])
    save(out/'timeouts.csv',extra['alarms'])
    if split=='dev':save(out/'restart.csv',audit_restart(raw,yy))
    data=dict(sha256_timeout=hashlib.sha256((raw/'timeout.csv').read_bytes()).hexdigest(),split=split,networks=hi-lo+1,records=len(yy)*N,sha256_actions=digest.hexdigest(),
              sha256_states=hashlib.sha256((raw/'states.jsonl').read_bytes()).hexdigest(),
              protocol=hashlib.sha256((ROOT/'protocol.json').read_bytes()).hexdigest(),**results)
    (out/'results.json').write_bytes((json.dumps(data,indent=2,allow_nan=False)+'\n').encode())
    print('Recomputed',data['records'],'records')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('raw',type=Path); p.add_argument('output',type=Path)
    p.add_argument('--split',choices=('dev','confirm'),required=True)
    args=p.parse_args()
    run(args.raw,args.output,args.split)
