"""Read-only post hoc diagnostics of ANT N7.1 at Git revision 355f126.

This independent replay follows the public stimulus schedule and evaluates
only the two existing branches 'fixed' and 'confirmed' in the original
task. The two rare cues are also tested on the original held-out probes. It does not run N7.2. No third-party dependencies are required.
Reference sources and scope are documented in ANT_N71_REVIEW.md.
"""
from collections import defaultdict, deque
from pathlib import Path
from random import Random
from statistics import fmean
from argparse import ArgumentParser
import csv
import json

SEEDS=range(7201000,7201256)
RARE=(4,7)
BRANCHES=('fixed','confirmed')
BLOCK=8
SCALE=16*60*840
GATES=('no_improvement','no_recent_repeat','candidate')

def links(i):
    row,col=divmod(i,4)
    return ((i-4)%16, (i+4)%16, 4*row+(col-1)%4, 4*row+(col+1)%4)

NEAR=[links(i) for i in range(16)]

def cycle_order(rng):
    cues=list(range(4))*6+list(RARE)+[rng.randrange(8,12) for _ in range(6)]
    rng.shuffle(cues)
    return cues

def inputs(seed):
    """Reconstruct N7.0 bit wiring, sensor streams, and N7.1 training dates."""
    rng=Random(f'ant-n7-map-{seed}')
    eyes=rng.sample([0,1]*8,16)
    symbols=[rng.sample(range(1,7),6) for _ in eyes]
    direction=rng.choice((-1,1))
    ordinary=(direction,-direction,-direction,direction)
    def frame(cue,noise):
        result=[]
        for eye,codes in zip(eyes,symbols):
            if noise.random()<1/8:
                result.append(0)
            else:
                value=((cue>>eye)&1)^int(noise.random()<1/16)
                result.append(codes[2*(cue//4)+value])
        return result
    def stream(label):
        return Random(f'n71:{label}:{seed}')
    roles=stream('roles')
    first,sign=roles.choice(RARE),roles.choice((-1,1))
    noise=stream('probe-noise')
    probes={x:[keys(frame(x,noise)) for _ in range(16)] for x in RARE}
    data=[]
    for label,active in [('before',first),('after',11-first)]:
        order,noise=stream('train-'+label),stream('noise-'+label)
        events=[]
        for cycle in range(8):
            cues=cycle_order(order)
            for j,cue in enumerate(cues,1):
                visible=frame(cue,noise)
                if cue<8 and order.random()<0.5:
                    frame(order.randrange(8,12),noise)
                initial=order.choice((-2,2))
                order.randint(2,4)  # all delays 2..4 fall inside the trace
                if cue<8:
                    delta=ordinary[cue] if cue<4 else sign if cue==active else 0
                    events.append((cycle*32+j,cue,keys(visible),delta,abs(initial)>abs(initial+delta)))
        offers=[]
        for mode in ('natural','stress'):
            rng=stream(mode+'-'+label)
            noise=stream('noise-'+mode+'-'+label)
            tape=[]
            for _ in range(8 if mode=='natural' else 32):
                if mode=='stress':
                    offer_ids=list(range(4))+list(RARE)+[rng.randrange(8,12),rng.randrange(8,12)]
                    rng.shuffle(offer_ids)
                else:
                    offer_ids=cycle_order(rng)
                for x in offer_ids:
                    image=frame(x,noise)
                    shock=rng.choice((-1,0,0,1))
                    rng.getrandbits(1)
                    effect=ordinary[x] if x<4 else sign if x==active else 0
                    tape.append((x,keys(image),shock,effect))
            offers.append(tape)
        data.append((label,active,events,offers))
    return first,sign,probes,data

def keys(frame):
    """Tuples are equivalent to dense local indices, including the input port."""
    out=[]
    for cell,own in enumerate(frame):
        if own:
            local=[(cell,own)]
            local.extend((cell,own,p,frame[k]) for p,k in enumerate(NEAR[cell]) if frame[k])
            out.append(local)
    return out

def opportunity(events,active):
    seq=[(t,good) for t,x,_,_,good in events if x==active]
    assert len(seq)==8
    last=seq[-1][0]
    ages=[(good,t-seq[j-1][0]) for j,(t,good) in enumerate(seq) if j and last+40-t<96]
    useful=any(g for g,d in ages)
    both=any(g and d<40 for g,d in ages)
    repeat=any(d<40 for g,d in ages)
    group=GATES[2 if both else 1 if useful else 0]
    return dict(group=group,last=last,any_recent=int(repeat),min_gap=min(d for g,d in ages))

def update(history,episode,addresses,delta,helped):
    local_repeats=0
    for group in addresses:
        for k in group:
            q=history[k]
            ok=bool(q and episode-q[-1][0]<40 and q[-1][1]==delta)
            local_repeats+=int(ok)
            q.append((episode,delta,ok and helped))
    return local_repeats

def scores(history,now,probes,sign,diagnose=False):
    """Calculate both branches, preserving exact integer thresholds."""
    cache={}
    vals=[[],[]]
    source=[[0,0,0,0],[0,0,0,0]]
    for query in probes:
        sums=[0,0]
        mask=[0,0]
        for group in query:
            for k in group:
                if k not in cache:
                    records=history.get(k,())
                    head=[d for t,d,g in records if now-t<40]
                    plus=[d for t,d,g in records if 40<=now-t<96 and g]
                    weights=[(sum(ls)*840//len(ls) if ls else 0) for ls in (head,head+plus)]
                    flags=[0,0]
                    if diagnose:
                        for stamp,d,extended in records:
                            if d:
                                assert d==sign
                                # No other nonzero source can share a rare-family address.
                                origin=1 if stamp<=256 else 2
                                if now-stamp<40:
                                    flags[0]|=origin
                                if now-stamp<40 or (extended and now-stamp<96):
                                    flags[1]|=origin
                    cache[k]=(weights,flags)
                (a,b),flags=cache[k]
                if diagnose:
                    mask[0]|=flags[0]
                    mask[1]|=flags[1]
                sums[0]+=a*(60//len(group))
                sums[1]+=b*(60//len(group))
        for j in range(2):
            vals[j].append(sums[j]*sign)
            if diagnose:
                assert (sums[j]*sign>0)==(mask[j]!=0)
                source[j][mask[j]]+=1
    return [dict(strong=sum(v>=SCALE//10 for v in seq),sign=sum(v>0 for v in seq),
                 old=source[i][1],new=source[i][2],both=source[i][3]) for i,seq in enumerate(vals)]

def decision_score(history,now,query):
    total=[0,0]
    for group in query:
        for address in group:
            fast=extra=n=m=0
            for t,delta,ext in history.get(address,()):
                age=now-t
                if age<40:
                    fast+=delta
                    n+=1
                elif age<96 and ext:
                    extra+=delta
                    m+=1
            w=60//len(group)
            if n:
                total[0]+=w*(840*fast//n)
            if n+m:
                total[1]+=w*(840*(fast+extra)//(n+m))
    return total

class Control:
    """Replay the published controllers. Background offers change no state."""
    def __init__(self):
        self.temp=[0,0]
        self.cost=[0,0]
        self.n=0
        self.nonzero=[0,0]
        self.take=[0,0]
        self.strong=[0,0]
        self.weak_taken=[0,0]
        self.useful=[0,0]
        self.rare_benefit=[0,0]

    def step(self,history,now,offer,old,test):
        cue,image,shock,effect=offer
        # 'now' is the block boundary used for all eight decisions.
        # Neither ignored N offers nor their acceptance affect future choices.
        scores=decision_score(history,now,image) if cue<8 else (0,0)
        check_old=test and cue==old
        if check_old:
            self.n+=1
        for j,v in enumerate(scores):
            error=self.temp[j]+shock
            accept=error*v<0
            if check_old:
                assert effect==0
                self.take[j]+=int(accept)
                self.weak_taken[j]+=int(accept and abs(v)<SCALE//10)
                self.nonzero[j]+=int(v!=0)
                self.strong[j]+=int(abs(v)>=SCALE//10)
            self.temp[j]=error+int(accept)*effect
            self.cost[j]+=abs(self.temp[j])
            if cue in RARE and effect:
                self.useful[j]+=1
                self.rare_benefit[j]+=abs(error)-abs(self.temp[j])

def simulate(seed):
    first,sign,probes,phases=inputs(seed)
    history=defaultdict(lambda:deque(maxlen=8))
    rows=[]
    for label,active,events,offers in phases:
        controls=[Control(),Control()]
        info=opportunity(events,active)
        offset=0 if label=='before' else 256
        rows.append(dict(seed=seed,phase=label,active=active,delta=sign,**info))
        if offset:
            stale=[[],[]]
            zero=[t for t,x,_,_,_ in events if x==first]
            rows[-1].update(first_zero=zero[0],second_zero=zero[1],
                    earliest_first=((zero[0]+7)//8+1)*8,earliest_second=((zero[1]+7)//8+1)*8)
        pos=0
        candidate=False
        for end in range(8,257,8):
            while pos<len(events) and events[pos][0]<=end:
                t,cue,addresses,delta,helped=events[pos]
                n=update(history,t+offset,addresses,delta,helped)
                if cue==active and info['last']+40-t<96 and n:
                    candidate=True
                pos+=1
            for ctl,tape in zip(controls,offers):
                for i in range(end-8,end):
                    ctl.step(history,end+offset,tape[i],first,offset and i>=96)
            if offset:
                responses=scores(history,end+offset,probes[first],sign,True)
                for j,col in enumerate(responses):
                    stale[j].append(col)
        rows[-1]['any_local_repeat']=int(candidate)
        r=scores(history,offset+info['last']+40,probes[active],sign)
        for j,arm in enumerate(BRANCHES):
            rows[-1][arm+'_retained']=r[j]['strong']
            rows[-1][arm+'_direction']=r[j]['sign']
            for mode,ctl in zip(('natural','stress'),controls):
                prefix=arm+'_'+mode+'_'
                rows[-1][prefix+'cost']=ctl.cost[j]/256
                rows[-1][prefix+'n']=ctl.n
                for metric in ('nonzero','strong','take','weak_taken','useful','rare_benefit'):
                    rows[-1][prefix+metric]=getattr(ctl,metric)[j]
            if offset:
                arr=stale[j]
                for test in ('strong','sign'):
                    idx=next((i for i in range(1,len(arr)) if max(arr[i-1][test],arr[i][test])<=1),None)
                    rows[-1][arm+'_'+test+'_time']=256 if idx is None else 8*(idx+1)
                    rows[-1][arm+'_'+test+'_reached']=int(idx is not None)
                    if test=='strong':
                        assert idx is not None
                        rows[-1][arm+'_sign_on_stop']=arr[idx]['sign']
                        rows[-1][arm+'_strong_on_stop']=arr[idx]['strong']
                        rows[-1][arm+'_old_before_zero2']=int(8*(idx+1)<zero[1])
                        rows[-1][arm+'_sign_over_limit']=int(max(arr[idx-1]['sign'],arr[idx]['sign'])>1)
                        for key in ('old','new','both'):
                            rows[-1][arm+'_'+key+'_support']=arr[idx][key]
                        late=arr[11:]  # checkpoints 96,104,...,256
                        assert len(late)==21 and all(z['old']==z['both']==0 for z in late)
                        rows[-1][arm+'_late_sign']=sum(z['sign'] for z in late)
                        rows[-1][arm+'_late_strong']=sum(z['strong'] for z in late)
                        rows[-1][arm+'_strong_return']=int(any(z['strong']>1 for z in arr[idx+1:]))
        for field in list(rows[-1]):
            if field not in rows[0]:
                rows[0][field]=''
    return rows

def check(condition,msg):
    if not condition:
        raise ValueError(msg)

def summarize(rows):
    after=[r for r in rows if r['phase']=='after']
    check(len(rows)==512 and len(after)==256,'incomplete')
    report={'revision':'355f126','scope':'descriptive replay of two existing N7.1 policies, no N7.2 trials',
            'networks':len(after),'phase_measurements':len(rows)}
    cohorts={}
    for g in GATES:
        sub=[r for r in rows if r['group']==g]
        cohorts[g]={'n':len(sub),'has_repeat_ignoring_benefit':sum(r['any_recent'] for r in sub),
                    'has_local_match_ignoring_benefit':sum(r['any_local_repeat'] for r in sub),
                    'blank':sum(r['confirmed_retained']==0 for r in sub)}
    report['cohorts']=cohorts
    report['all_zero_phases']=sum(r['confirmed_retained']==0 for r in rows)
    check([v['n'] for v in cohorts.values()]==[123,81,308],'training schedule mismatch')
    check(report['all_zero_phases']==205,'miss count mismatch')
    check([(r['seed'],r['phase'],r['confirmed_direction']) for r in rows if
           r['confirmed_retained']==0 and r['group']=='candidate']==[(7201025,'after',16)],'exception mismatch')
    for metric in ('first_zero','second_zero','earliest_first','earliest_second'):
        vals=[r[metric] for r in after]
        report[metric]=dict(mean=fmean(vals),minimum=min(vals),maximum=max(vals),at_most_48=sum(v<=48 for v in vals))
    for arm in BRANCHES:
        def arr(name):
            return [r[arm+'_'+name] for r in after]
        times=arr('strong_time')
        obj=dict(retained=fmean(r[arm+'_retained'] for r in rows)/16,
            strong_time=fmean(times),strong_passed_48=sum(t<=48 for t in times),
            strong_passed_96=sum(t<=96 for t in times),
            sign_time=fmean(arr('sign_time')),sign_reached=sum(arr('sign_reached')),
            over_sign_limit_at_stop=sum(arr('sign_over_limit')),
            sign_on_last_block=fmean(arr('sign_on_stop'))/16,
            strong_on_last_block=fmean(arr('strong_on_stop'))/16,
            old_only=fmean(arr('old_support'))/16,
            new_only=fmean(arr('new_support'))/16,
            both=fmean(arr('both_support'))/16,
            late_sign=fmean(arr('late_sign'))/(16*21),
            late_strong=fmean(arr('late_strong'))/(16*21),
            strong_return=sum(arr('strong_return')),
            stopped_before_second_zero=sum(arr('old_before_zero2')))
        for mode in ('natural','stress'):
            prefix=arm+'_'+mode+'_'
            detail=dict(cost=fmean(r[prefix+'cost'] for r in rows))
            for metric in ('n','nonzero','strong','take','weak_taken'):
                detail['late_'+metric]=sum(r[prefix+metric] for r in after)
            obj[mode]=detail
        report[arm]=obj
    for name,ret,delay,n48,n96 in [('fixed',0,39.84,231,255),('confirmed',59.51,65.47,109,226)]:
        a=report[name]
        check((round(100*a['retained'],2),round(a['strong_time'],2),
               a['strong_passed_48'],a['strong_passed_96'])==(ret,delay,n48,n96),'published checkpoint mismatch')
    for name,v,w in [('fixed',.81619,.98647),('confirmed',.79432,.96005)]:
        a=report[name]
        check((round(a['natural']['cost'],5),round(a['stress']['cost'],5))==(v,w),'cost mismatch')
        check((a['natural']['late_n'],a['stress']['late_n'])==(1280,5120),'missing offers')
    return report

def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path,help='new directory for results')
    args=parser.parse_args()
    rows=[r for seed in SEEDS for r in simulate(seed)]
    report=summarize(rows)
    args.output.mkdir(parents=True,exist_ok=False)
    with (args.output/'phases.csv').open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    text=json.dumps(report,indent=2,ensure_ascii=False)+'\n'
    (args.output/'summary.json').write_bytes(text.encode('utf8'))
    print(text,end='')

if __name__=='__main__':
    main()
