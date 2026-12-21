"""Local predictors. For all back-off estimates read counts before any block updates."""
from streams import CFG,HISTORY,PILOT,generate
from ant.n64.receiver import regions,read,shuffled
from ant.n64.analysis import STATS
from ant.n6.world import FULL
from ant.n5sensor.contact import Local
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from random import Random
from array import array
import argparse,csv

MODELS=('or','levels','parent2','parent32','half','own','other','port','rotated')
def addr(k,f,a,b):
    # a always denotes the channel currently scored. b denotes its partner.
    return 2*((2*k+f)*9+3*a+b)
def paddr(k,f,a,b,q):
    # 6 x 3: silence, four distinct singleton ports, multiple.
    return 2*((2*k+f)*18+3*(0 if a==0 else 5 if a==2 else q+1)+b)
def members(k,f,a,b,mode):
    aa=[a] if mode=='own' or not a else (1,2)
    bb=[b] if mode=='other' or not b else (1,2)
    return tuple(addr(k,f,x,y) for x in aa for y in bb)
INDEX={(k,f,a,b,m):members(k,f,a,b,m) for k in range(2) for f in range(2)
       for a in range(3) for b in range(3) for m in ('or','own','other')}

def single(counts,j):
    return (counts[j+1]+1)/(counts[j]+2)
def pool(counts,indices):
    return (1+sum(counts[j+1] for j in indices))/(2+sum(counts[j] for j in indices))
def estimate(q,k,f,a,b):
    j=addr(k,f,a,b)
    n,h=q[j],q[j+1]
    coarse,own,other=(pool(q,INDEX[k,f,a,b,m]) for m in ('or','own','other'))
    return (coarse,(h+1)/(n+2),(h+2*coarse)/(n+2),(h+32*coarse)/(n+32),
            (h+.5)/(n+1),own,other)
def raw(frame):
    return [( [(fields,flags) for fields,flags,wires in group],truth,masks) for group,truth,masks in frame]
def loss_update(v,p,stat,k):
    pos,neg,c1,c0,r1,r0=stat
    u,z=(1-p)**2,p*p
    v[0]+=(pos*u+neg*z)/2
    v[3]+=(c1*u+c0*z)/2
    v[4]+=(r1*u+r0*z)/2
    if k==0:
        v[1]+=pos*u
        v[2]+=neg*z
        v[5]+=c1*u
        v[6]+=r1*u
        v[7]+=c0*z
        v[8]+=r0*z
def stats(mask,hit,masks):
    v=[]
    for t in (FULL,*masks):
        h=(hit&t).bit_count()
        v.extend((h,(mask&t).bit_count()-h))
    return v
def score(frames,info,seed):
    q=[Local().counts for _ in range(4)]
    ports=[[array('H',[0])*144 for _ in range(4)] for _ in range(2)]
    loss={m:[0.]*10 for m in MODELS}
    rng=Random(f'n64-local:{seed}:shuffle')
    bins={}
    for t,(group,truth,masks) in enumerate(frames):
        before={m:v[0] for m,v in loss.items()}
        for r,(fields,cues,wires) in enumerate(group):
            table=q[r]
            pending=[]
            labels=list(range(4))
            rng.shuffle(labels)
            for k,cue in enumerate(cues):
                for a,x in enumerate(regions(fields[k],3)):
                    for b,y in enumerate(regions(fields[1-k],3)):
                        for f,mask in enumerate((x&y&~cue,x&y&cue)):
                            if not mask:continue
                            j=addr(k,f,a,b)
                            hit=mask&truth[k]
                            pending.append((table,j,mask.bit_count(),hit.bit_count()))
                            if masks:
                                pred=estimate(table,k,f,a,b)
                                st=stats(mask,hit,masks)
                                for m,p in zip(MODELS[:7],pred,strict=True):
                                    loss_update(loss[m],p,st,k)
                                if not k:
                                    for w,at in (('change',2),('return',4)):
                                        yes,no=st[at:at+2]
                                        key=(w,a,'low' if table[j]<32 else 'high')
                                        row=bins.setdefault(key,[0.]*8)
                                        row[0]+=yes+no
                                        row[1]+=yes
                                        for h,prob in enumerate(pred[:3]):
                                            row[2+h]+=prob*(yes+no)
                                            row[5+h]+=yes*(1-prob)**2
                            pieces=[(i,mask&wire[k]) for i,wire in enumerate(wires)] if a==1 else [(0,mask)]
                            assert sum(piece.bit_count() for _,piece in pieces)==mask.bit_count()
                            for port,piece in pieces:
                                if not piece: continue
                                good=piece&hit
                                for v,name in enumerate(('port','rotated')):
                                    memory=ports[v][r]
                                    key=paddr(k,f,a,b,labels[port] if v else port)
                                    pending.append((memory,key,piece.bit_count(),good.bit_count()))
                                    if masks:
                                        prob=(memory[key+1]+8*pred[1])/(memory[key]+8) if a==1 else pred[1]
                                        loss_update(loss[name],prob,stats(piece,good,masks),k)
            for tab,j,n,h in pending:
                tab[j]+=n
                tab[j+1]+=h
        if t>=len(frames)-4:
            for m,v in loss.items():v[9]+=v[0]-before[m]
    d,a,b=(info[k] for k in ('support','change_n','return_n'))
    out={m:dict(brier=v[0]/16384,late=v[9]/2048,positive=v[1]/(4*d),negative=v[2]/(4*(4096-d)),
        change_cost=v[3]/4,return_cost=v[4]/4,change_positive=v[5]/(4*a),return_positive=v[6]/(4*b),
        change_negative=v[7]/(4*(1024-a)),return_negative=v[8]/(4*(1024-b))) for m,v in loss.items()}
    for m in ('or','levels'):
        base=read(raw(frames),info,m)
        for key in STATS:
            assert abs(out[m][key]-base[key])<(1e-9 if key.endswith('cost') else 1e-12),(m,key)
    return out,bins

def process(s,tapes):
    rows=[]
    bins=[]
    for case,(frames,info) in tapes.items():
        values,details=score(frames,info,s)
        if case.startswith('mixed'):
            values['sham']=shuffled(raw(frames),info,CFG['permutations'],s)
        for m,v in values.items():
            rows.append(dict(seed=s,case=case,model=m,**info,**v))
        if case=='balanced_ABA':
            for (w,a,group),v in sorted(details.items()):
                bins.append(dict(seed=s,window=w,ac=a,history=group,total=int(v[0]),hits=int(v[1]),
                    support=4*info[w+'_n'],sum_or=v[2],sum_levels=v[3],sum_parent2=v[4],
                    loss_or=v[5],loss_levels=v[6],loss_parent2=v[7]))
    return rows,bins

def trial(s):
    return process(s,generate(s))
def write(path,rows):
    with path.open('w',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0],lineterminator='\n')
        w.writeheader()
        w.writerows(rows)

def collect(groups,folder):
    folder.mkdir(parents=True,exist_ok=True)
    rows,bins=[],[]
    for a,b in groups:
        rows+=a
        bins+=b
    ref=Path('results/n6/field-confirm/metrics.csv')
    with ref.open(encoding='utf8') as f:
        old={(int(r['seed']),r['model'][5:]):r for r in csv.DictReader(f) if r['case']=='balanced_ABA' and r['model'] in ('gate_or','gate_levels')}
    n=0
    for r in rows:
        if r['seed'] in HISTORY and r['model'] in ('or','levels'):
            v=old[r['seed'],r['model']]
            for k,x in r.items():
                if k=='model':continue
                if isinstance(x,str):assert x==v[k],k
                else:assert abs(x-float(v[k]))<(1e-9 if k.endswith('cost') else 1e-12),k
            n+=1
    assert n==len(old)==512
    print('Matched',n,'N6.4 rows, including hashes and scores.')
    for name,ids in (('history',HISTORY),('pilot',PILOT)):
        part=[r for r in rows if r['seed'] in ids]
        write(folder/(name+'.csv'),part)
        write(folder/(name+'_bins.csv'),[r for r in bins if r['seed'] in ids])
        print(name,len(part))
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--workers',type=int,default=6)
    a=p.parse_args()
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        collect(pool.map(trial,[*HISTORY,*PILOT]),a.out)
