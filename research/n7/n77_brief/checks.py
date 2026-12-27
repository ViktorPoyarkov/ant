"""Checks using only recorded observations, actions and temperatures. No model code."""
from collections import defaultdict,Counter
from itertools import groupby
import csv
from common import require, SPEC, TH, N, key
from math import isfinite

T=SPEC['timeout']
READERS=T['readers']
MODES=T['variants']
PHASES=('familiar','swap','return','flip')

def sparse_rows(path):
    index=defaultdict(list)
    with path.open(newline='') as fp:
        rd=csv.DictReader(fp)
        require(rd.fieldnames=='seed reader variant k alarm before z intent take observed after live_end'.split(),'Timeout schema')
        for r in rd:
            index[int(r['seed']),r['reader'],r['variant']].append(r)
    return index

def detect(seq):
    last=0
    for k,r in enumerate(seq,1):
        if r[5] not in ('0',''):last=k
        if k-last==T['duration']:return k
    return None

def audit_timeout(seed,log,snaps,index):
    for reader in READERS:
        src=key(reader,'cut','chosen')
        seq=[v for ph in PHASES for v in log[src,ph]]
        at=detect(seq)
        n=len(seq)
        if at is not None:
            require(all(v[2]==0 and not v[4] and v[5]=='' for v in seq[at:]),'Unexpected action after depletion')
            require(snaps[src,'flip']['active_next']==0,'Timeout without depletion')
        for mode in MODES:
            tail=index.pop((seed,reader,mode),[])
            start=at if at is not None else n
            require(len(tail)==n-start,'Timeout trajectory length')
            new=seq[:start]
            last_live=snaps[src,'flip']['active_next']
            for k,r in enumerate(tail,start+1):
                x=seq[k-1][0]
                before=new[-1][-1]+x[2]
                z=float(r['z'])
                require(int(r['alarm'])==at and int(r['k'])==k and int(r['before'])==before,'Wrong alarm or clock')
                require(isfinite(z) and abs(z)<=1 and (mode!='blind' or z==0),'Invalid prediction')
                if k==at+1:require(z==0,'Alarm forecast')
                want=int(before*z<0 and abs(z)>=TH)
                pulse=k<=at+T['burst']
                take=1 if pulse else want
                reveal=mode=='learn' if pulse else bool(want)
                seen=str(x[4]) if reveal else ''
                after=before+take*x[4]
                require((int(r['intent']),int(r['take']),r['observed'],int(r['after']))==(want,take,seen,after),
                        'Bad timeout action or measurement')
                if k==n:
                    last_live=int(r['live_end'])
                    require(0<=last_live<=16 and (mode!='blind' or last_live==0),'Bad final count')
                else:require(r['live_end']=='','Wrong endpoint')
                new.append((x,before,z,want,take,seen,after))
            w=new[N:]
            def mean(k):return sum(k(v) for v in w)/len(w)
            free=new[start+T['burst']:]
            yield dict(seed=seed,branch=key(reader,'cut',mode),alarm=at or '',delivered=len(tail)>0,
                burst_steps=min(len(tail),T['burst']),free_steps=len(free),free_actions=sum(v[4] for v in free),
                first_free_action=next((j for j,v in enumerate(free,1) if v[4]),''),
                depleted_parent=int(snaps[src,'flip']['active_next']==0),live_end=last_live,
                main_cost=mean(lambda v:abs(v[-1])),main_actions=mean(lambda v:v[4]),
                main_harms=mean(lambda v:abs(v[-1])>abs(v[1])),main_helps=mean(lambda v:abs(v[-1])<abs(v[1])),
                main_empty_actions=mean(lambda v:v[4] and v[0][4]==0),
                main_skipped_help=mean(lambda v:not v[4] and v[1]*v[0][4]<0),
                main_measured=mean(lambda v:v[5]!=''))

def audit_pairs(seed,log):
    # Only full feedback supports a common-state contrast after diverging decisions.
    for mode in ('full','chosen'):
        for policy in ('sign','cut'):
            x,y=(key(a,policy,mode) for a in ('witness','clash'))
            pairs=[(v,w) for ph in SPEC['primary_window'] for v,w in zip(log[x,ph],log[y,ph],strict=True)]
            def frozen(z,e):
                return int(e*z<0 and (policy=='sign' or abs(z)>=TH))
            yield dict(seed=seed,mode=mode,policy=policy,steps=len(pairs),
                score_diff=sum(v[2]!=w[2] for v,w in pairs),
                fixed_choice_diff=(sum(frozen(v[2],e)!=frozen(w[2],e) for v,w in pairs for e in (-2,2))
                                  if mode=='full' else ''),
                action_diff=sum(v[4]!=w[4] for v,w in pairs),
                nonzero_action_diff=sum(v[4]!=w[4] and v[0][4]!=0 for v,w in pairs),
                temp_diff=sum(v[-1]!=w[-1] for v,w in pairs))

def audit_restart(raw,phases):
    # A separate, post-hoc, matched continuation at the end of flip.
    endpoints={(int(r['seed']),r['branch'].split('_')[0]):r['end_error'] for r in phases
              if r['branch'] in ('H_cut_chosen','witness_cut_chosen') and r['phase']=='flip' and r['active_end']==0}
    seqs=defaultdict(list)
    with (raw/'restart.csv').open(newline='') as fp:
        for r in csv.DictReader(fp):seqs[int(r['seed']),r['reader'],r['variant']].append(r)
    outputs=[]
    for (seed,reader),init in endpoints.items():
        ref=None
        for variant in ('wait','withhold','reveal'):
            seq=seqs.pop((seed,reader,variant))
            require(len(seq)==136,'Continuation length')
            exo=[tuple(r[c] for c in ('shock','pattern','frame','delta','delay')) for r in seq]
            if ref is None:ref=exo
            require(exo==ref,'Unpaired restart')
            prior=init
            for k,r in enumerate(seq,1):
                z=float(r['z'])
                b=prior+int(r['shock'])
                y=int(r['delta'])
                want=int(b*z<0 and abs(z)>=TH)
                take=int(variant!='wait') if k<=8 else want
                show=variant=='reveal' if k<=8 else bool(want)
                require(0<=abs(z)<=1 and (variant=='reveal' or z==0),'Bad reset score')
                require((int(r['t']),int(r['pre_shock']),int(r['before']),int(r['intent']),int(r['take']),
                    r['seen'],int(r['after']))==(k,prior,b,want,take,str(y) if show else '',b+take*y),'Bad continuation')
                prior=b+take*y
                if k in (8,104,136):
                    require(0<=int(r['active_boundary'])<=16,'Invalid active count')
                if k==8:require(prior==init+sum(int(v['shock']) for v in seq[:8]),'Nonzero initial budget')
            require(Counter(v['pattern'] for v in seq[:8])==SPEC['cue_multiplicities'] and
                    sorted(int(v['delta']) for v in seq[:8])==[-1]+[0]*6+[1],'Unbalanced start')
            outputs.append(dict(seed=seed,reader=reader,variant=variant,start_error=init,
                post_block_error=seq[7]['after'],post_block_live=seq[7]['active_boundary'],
                burst_cost=sum(abs(int(r['after'])) for r in seq[:8])/8,
                free_cost=sum(abs(int(r['after'])) for r in seq[8:])/128,
                total_cost=sum(abs(int(r['after'])) for r in seq)/136,
                actions=sum(int(r['take']) for r in seq[8:]),
                last32_actions=sum(int(r['take']) for r in seq[-32:]),live_end=seq[-1]['active_boundary']))
    require(not seqs,'Extra cases')
    return outputs
