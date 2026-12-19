"""Independent checks for ANT 0.2 (2978181) and a small, separate research pilot.

Python 3.11+, standard library only.  Run: python ant_v03_probe.py
Optional: python ant_v03_probe.py --csv per_seed.csv
This file neither imports nor modifies ANT. The pilot uses an exhaustive
candidate set and an external ideal decoder, not the original N3 learner.
"""
from collections import defaultdict, Counter
from fractions import Fraction as Q
from itertools import product, combinations
from random import Random
from statistics import mean
from argparse import ArgumentParser
import csv


def all_masks(n, width):
    return [sum(1 << i for i in ii)
            for k in range(1, width+1) for ii in combinations(range(n), k)]


def name(m):
    return ''.join(chr(65+i) for i in range(8) if (m>>i)&1)


def risk(data):
    """Exact mean binary Brier of an optimal decoder, given a discrete code.
    data is an iterable of (code, tuple of binary outcomes, integer mass).
    """
    groups = defaultdict(Counter)
    for code, y, mass in data:
        groups[code]['total'] += mass
        for i,b in enumerate(y):
            groups[code][i] += b*mass
    den = sum(g['total'] for g in groups.values())
    return sum(Q(g[i]*(g['total']-g[i]),g['total']) for g in groups.values()
               for i in range(len(y))) / (len(y)*den)


def check_multi():
    for a,b in ((5,80),(10,129)):
        scores = {}
        for m in all_masks(8,4):
            scores[name(m)] = risk(((x&m)==m, ((x&a)==a or (x&b)==b,),
                                    7 if x&32 else 9) for x in range(256))
        r=min(scores.values())
        winners=sorted(k for k,v in scores.items() if v==r)
        assert len(scores)==162 and r==Q(9,64) and winners==sorted([name(a),name(b)])
        print('N3 multi |',len(scores),'masks | best',winners,'|',r,float(r))


def check_fields():
    # P=K/16. All entries are nonnegative and every K row sums to four.
    # For any allowed pulse history with support S, the tail starting at
    # P^2 is bounded uniformly by max(K^2 1_S) / 256 / (1-1/4).
    for n in (2,8,32):
        nbrs=[tuple(y*n+x for y,x in ((r-1,c),(r+1,c),(r,c-1),(r,c+1))
                    if 0<=y<n and 0<=x<n)
              for r,c in product(range(n),repeat=2)]
        def K(x):
            return [(4-len(ns))*x[i]+sum(x[j] for j in ns) for i,ns in enumerate(nbrs)]
        for channel in (0,1):
            S=[int(r%2==c%2==channel) for r,c in product(range(n),repeat=2)]
            h=max(K(K(S)))
            bound=Q(h,256)/Q(3,4)
            assert bound<Q(1,16)
            print('N4 |',n,'field','XY'[channel],'| max K^2 S',h,'| tail <=',bound)
            # Cross-check all sites for a range of intermittent and dense pulses.
            rng=Random(100*n+channel)
            y=[0.0]*(n*n)
            prev=older=[0]*(n*n)
            for t in range(160):
                emitted=[on*int(rng.random() < (0, .25, .8, 1)[t//40]) for on in S]
                pred=[int(a>0 or b>0) for a,b in zip(prev,K(older))]
                assert pred==[int(v>=.0625) for v in y]
                y=[a/16+b for a,b in zip(K(y),emitted)]
                older,prev=prev,emitted


def check_one_bit():
    vals=[]
    for m in product((0,1),repeat=4):
        vals.append(risk((z,y,3**(2-sum(y))) for y,z in zip(product((0,1),repeat=2),m)))
    assert min(vals)==Q(3,32)
    print('Ideal single bit, two independent Ber(1/4) events |',min(vals),float(min(vals)))

# New exploratory pilot. No ANT results or trained parameters are loaded.
# Current A-D are fair and independent. At time t+1 E and F report two
# independent events from time t. G,H are distractors with the same rate.
# The agents observe the same 8-bit sensory stream. Both search ALL 8 targets.
WIDTH, BLOCKS = 128, 24
MASKS=all_masks(8,2)
MODES=('cut','rolled','live','sync','random_roles','first_only','one_way','inertia')
SERIES={'pilot': (900,1000), 'noisy':(1000,1200), 'null':(1200,1400)}


def stimuli(seed, series='pilot'):
    r=Random('ant-probe-env-%d'%seed)
    past=r.getrandbits(4)
    for _ in range(WIDTH*BLOCKS+1):
        a=r.getrandbits(4)
        if series=='pilot':
            yield (a | (int(past&5==5)<<4) | (int(past&10==10)<<5)
                   | ((r.getrandbits(2)==0)<<6) | ((r.getrandbits(2)==0)<<7))
        else:
            # With 10% flips, the two predictive outputs have marginal p=.30.
            e,f = (bool(past&m==m) ^ (r.random()<0.1) for m in (5,10))
            if series=='null':
                e,f = r.random()<.3,r.random()<.3
            yield a | e<<4 | f<<5 | (r.random()<.3)<<6 | (r.random()<.3)<<7
        past=a


def tape(xs):
    """Column bitsets for completed (past inputs, now known outcomes)."""
    for k in range(BLOCKS):
        start=k*WIDTH
        chunk=xs[start:start+WIDTH+1]
        cols=[sum(((x>>j)&1)<<i for i,x in enumerate(chunk)) for j in range(8)]
        flags={m:cols[m.bit_length()-1] & ((1<<WIDTH)-1) for m in MASKS}
        for m in MASKS:
            if m&(m-1):
                flags[m] &= flags[m & -m]
        yield flags,[c>>1 for c in cols]


def score(mask, outcome):
    """Fit on first half, measure Brier gain on second half. No future reads."""
    h=WIDTH//2
    lo=(1<<h)-1
    n=(mask&lo).bit_count()
    s=(outcome&lo).bit_count()
    k=(mask&outcome&lo).bit_count()
    p=(s+1)/(h+2)
    p1=(k+1)/(n+2)
    p0=(s-k+1)/(h-n+2)
    x,y=mask>>h,outcome>>h
    n,s,k=x.bit_count(),y.bit_count(),(x&y).bit_count()
    return (h*p*p-2*p*s - n*p1*p1+2*p1*k - (h-n)*p0*p0+2*p0*(s-k))/h


def review(evidence, flags, peer, jitter, kept=0):
    """Use only local evidence and the single bit observed AFTER each action."""
    def merit(m):
        echo=0 if peer is None else max(0,score(flags[m],peer))
        return evidence[m][0] - 0.5*echo + jitter[m] + 0.08*(m==kept)
    best=max(MASKS,key=merit)
    return best if merit(best)>0.02 else 0


def split(choices):
    return set(choices)=={5,10}


def ideal_error(pair,series):
    # Evaluate loss on the two clean hidden events. Flips affect learning only.
    if series=='null':
        return ''

    def samples():
        for x in range(256):
            bits=tuple(bool(m and x&m==m) for m in pair)
            ones=(x>>4).bit_count()
            mass=3**(4-ones) if series=='pilot' else 3**ones * 7**(4-ones)
            yield bits, (x&5==5, x&10==10), mass
    return float(risk(samples()))


def external_reader(old, flags, labels, fit):
    """Diagnostic listener only. No access to masks, past task ID or sensor inputs
    beyond two output bits. Fits one 4-row probability table on each completed
    block of (two bits, two next outcomes). Predicts with prior block estimates.
    'flags[old]' here is the transmitted spike bitset, never passed back.
    """
    x,y=(flags.get(m,0) for m in old)
    full=(1<<WIDTH)-1
    groups=(full & ~(x|y),x&~y,y&~x,x&y)
    loss=0.0
    updated={}
    for z,g in enumerate(groups):
        n=g.bit_count()
        for j,out in enumerate(labels):
            p=fit.get((z,j),.5)
            count=(out & g).bit_count()
            loss+=count*(1-p)**2+(n-count)*p**2
            updated[z,j]=(count+1)/(n+2)
    return loss/(2*WIDTH),updated


def run(seed,series):
    # Same permutation for inputs and outcomes. Only diagnostics and the
    # deliberately privileged random_roles reference know the original labels.
    perm=list(range(8))
    if series!='pilot':
        Random('ant-probe-perm-%d'%seed).shuffle(perm)
    encode=[sum(1<<perm[i] for i in range(8) if x&(1<<i)) for x in range(256)]
    decode={new:raw for raw,new in enumerate(encode)}
    assert len(decode)==256
    xs=[encode[x] for x in stimuli(seed,series)]
    clocks=[Random('ant-probe-clock-%d-%d'%(seed,i)) for i in range(2)]
    pair={mode:(0,0) for mode in MODES}
    history={mode:[] for mode in MODES}
    reader={mode:{} for mode in MODES}
    losses={mode:[] for mode in MODES}
    for b,(flags,targets) in enumerate(tape(xs)):
        # Both agents get identical evidence. Compute the common terms once.
        evidence={m:max((score(x,y),i) for i,y in enumerate(targets)) for m,x in flags.items()}
        switches=[r.random()<0.5 for r in clocks]
        jitter=[{m:r.uniform(-0.015,0.015) for m in MASKS} for r in clocks]
        for mode in MODES:
            old=pair[mode]
            observed=[targets[perm[i]] for i in (4,5)]
            loss,reader[mode]=external_reader(old,flags,observed,reader[mode])
            losses[mode].append(loss)
            new=list(old)
            for i in (0,1):
                j=0 if mode=='sync' else i
                if b and not switches[j]:
                    continue
                if mode=='first_only' and b:
                    continue
                if mode=='random_roles':
                    # Deliberately strong reference. Knows the two true masks.
                    if not b:
                        new[i]=encode[5 if jitter[j][1]>0 else 10]
                    continue
                # The learner receives only past spike bits, not the peer mask.
                peer=flags.get(old[1-i],0)
                if mode=='rolled':
                    d=WIDTH//4
                    peer=(peer>>d)|((peer&((1<<d)-1))<<(WIDTH-d))
                if mode in ('cut','first_only','inertia') or (mode=='one_way' and i==0):
                    peer=None
                new[i]=review(evidence,flags,peer,jitter[j],old[i] if mode=='inertia' else 0)
            pair[mode]=tuple(new)
            history[mode].append(tuple(new))
    for mode in MODES:
        if series=='null' and mode=='random_roles':
            continue
        a,b=map(decode.get,pair[mode])
        recent=history[mode][-8:]
        fixed=len(set(recent))==1
        yield dict(series=series,seed=seed,mode=mode,cell_1=name(a) or '-',cell_2=name(b) or '-',
                   complementary=int(split((a,b))) if series!='null' else '',
                   stable_last8=int(split((a,b)) and fixed) if series!='null' else '',
                   stable_distinct=int(bool(a and b and a!=b and fixed)),
                   active_last=(int(bool(a))+int(bool(b)))/2,
                   ideal_brier=ideal_error((a,b),series),
                   reader_last8=mean(losses[mode][-8:]),
                   changes=sum(u!=v for u,v in zip(recent,recent[1:])))


def bootstrap(diff):
    r=Random(91627)
    ys=sorted(sum(r.choices(diff,k=len(diff)))/len(diff) for _ in range(10000))
    return mean(diff),ys[249],ys[9749]


def summarize(rows,series):
    base=[v for v in rows if v['series']==series]
    print(series.upper(),SERIES[series],'(end exclusive)')
    for mode in MODES:
        same=[v for v in base if v['mode']==mode]
        if not same:
            continue
        if series=='null':
            print(mode,'| reader',mean(v['reader_last8'] for v in same),'| stable distinct',sum(v['stable_distinct'] for v in same),
                  '| final active fraction',mean(v['active_last'] for v in same))
            continue
        print(mode, '| reader',mean(v['reader_last8'] for v in same),'| final split',sum(v['complementary'] for v in same),
              '| stable split',sum(v['stable_last8'] for v in same),
              '| mean ideal Brier',mean(v['ideal_brier'] for v in same),
              '| most common',Counter((v['cell_1'],v['cell_2']) for v in same).most_common(3))
    if series!='null':
        for mode in ('cut','rolled','one_way','inertia'):
            for key in ('stable_last8','reader_last8'):
                diffs=[a[key]-b[key] for a,b in zip((v for v in base if v['mode']=='live'),
                                                    (v for v in base if v['mode']==mode),strict=True)]
                print('live minus',mode,key,bootstrap(diffs))


def main():
    args=ArgumentParser(description=__doc__)
    args.add_argument('--csv',help='optional new file, refuses overwrite')
    opt=args.parse_args()
    check_multi()
    check_fields()
    check_one_bit()
    selftest()
    rows=[]
    for series,(start,stop) in SERIES.items():
        rows.extend(v for seed in range(start,stop) for v in run(seed,series))
        summarize(rows,series)
    if opt.csv:
        with open(opt.csv,'x',encoding='utf-8',newline='') as f:
            w=csv.DictWriter(f,list(rows[0]))
            w.writeheader()
            w.writerows(rows)


def selftest():
    # Compare optimized bitsets with the scalar definitions, including timing.
    xs=list(stimuli(900))
    for b,(flags,targets) in enumerate(tape(xs)):
        assert flags[5]==targets[4] and flags[10]==targets[5]
        for i in range(WIDTH):
            u=xs[b*WIDTH+i]
            v=xs[b*WIDTH+i+1]
            assert all((x>>i)&1 == int(u&m==m) for m,x in flags.items())
            assert all((x>>i)&1 == (v>>k)&1 for k,x in enumerate(targets))
    # Check conditional probabilities and loss independently, one step at a time.
    for seed,series in ((900,'pilot'),(1048,'noisy'),(1259,'null')):
        seq=list(stimuli(seed,series))
        lookup={}
        for block,(flags,yy) in enumerate(tape(seq)):
            pair=(5,10) if block%2 else (10,1)
            observed,updated=external_reader(pair,flags,yy[4:6],lookup)
            errors=[]
            counts=Counter()
            hits=Counter()
            for t in range(block*WIDTH,(block+1)*WIDTH):
                u=seq[t]
                z=int(u&pair[0]==pair[0])+2*int(u&pair[1]==pair[1])
                counts[z]+=1
                for i in (0,1):
                    y=(seq[t+1]>>(4+i))&1
                    hits[z,i]+=y
                    errors.append((lookup.get((z,i),.5)-y)**2)
            assert abs(mean(errors)-observed)<1e-12
            lookup={(z,i):(hits[z,i]+1)/(counts[z]+2) for z in range(4) for i in (0,1)}
            assert lookup==updated
    # Numerical cross-check of Brier gain against independent scalar predictions.
    r=Random(9228)
    for _ in range(48):
        a,b=r.getrandbits(WIDTH),r.getrandbits(WIDTH)
        h=WIDTH//2
        pairs=[((a>>i)&1,(b>>i)&1) for i in range(WIDTH)]
        p=(sum(y for _,y in pairs[:h])+1)/(h+2)
        pp={}
        for i in (0,1):
            sub=[y for x,y in pairs[:h] if x==i]
            pp[i]=(sum(sub)+1)/(len(sub)+2)
        diff=mean((p-y)**2-(pp[x]-y)**2 for x,y in pairs[h:])
        assert abs(diff-score(a,b))<1e-12
    assert ideal_error((5,10),'pilot')==0
    assert ideal_error((5,5),'noisy')==3/32
    assert ideal_error((0,0),'pilot')==3/16

if __name__=='__main__':
    main()
