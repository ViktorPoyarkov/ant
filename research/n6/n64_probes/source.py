"""Confirm port effect on fresh streams. Focal indices enter diagnostics only."""
from probe import (CFG,FULL,Path,ProcessPoolExecutor,argparse,Random,array,addr,paddr,
                   estimate,single,regions,stats,loss_update,score,write,Local)
from streams import worlds,prepare,stream
from ant.n64.sender import sizes
from ant.n5sensor.cell import Pair
from sys import getsizeof

FRESH=range(99000,99064)
ARMS=('or','levels','parent2','port','rotated','trust','trust_single','port2')

def fresh_tapes(s):
    es=worlds(CFG,s)
    out={}
    for c in ('balanced','mixed'):
        p=prepare(CFG,es[c])
        ids=[p.links[r].index(p.env.site) for r in p.links[p.env.site]]
        out[c+'_ABA']=(stream(p,'ABA'),ids)
        if c=='balanced':
            out[c+'_AAA']=(stream(p,'AAA'),ids)
    return out

def size():
    base=sizes(Pair(CFG['policy'],'split'))['gate']
    return {key:base+getsizeof(array('H',[0])*n)-getsizeof(Local().counts)
            for key,n in [('levels',80),('port',144),('trust',160)]}

def trust(tab,k,f,a,b,port,only):
    j=paddr(k,f,a,b,port)
    if only:
        idx=[paddr(k,flag,1,other,port) for flag in (0,1) for other in range(3)]
        prior=(1+sum(tab[i+1] for i in idx))/(2+sum(tab[i] for i in idx))
    else:
        prior=single(tab,144+2*(4*k+port))
    return (tab[j+1]+2*prior)/(tab[j]+2)

def evaluate(frames,info,seed,focal):
    q=[Local().counts for _ in range(4)]
    banks=[[array('H',[0])*160 for _ in range(4)] for _ in range(2)]
    loss={m:[0.]*10 for m in ARMS}
    bins={}
    rng=Random(f'n64-local:{seed}:shuffle')
    for t,(group,truth,masks) in enumerate(frames):
        before={m:v[0] for m,v in loss.items()}
        for r,(fields,cues,wires) in enumerate(group):
            tab=q[r]
            labels=list(range(4))
            rng.shuffle(labels)
            pending=[]
            for k,cue in enumerate(cues):
                for port,w in enumerate(wires):
                    pending.append((banks[0][r],144+2*(4*k+port),w[k].bit_count(),(w[k]&truth[k]).bit_count()))
                for a,x in enumerate(regions(fields[k],3)):
                    for b,y in enumerate(regions(fields[1-k],3)):
                        for f,mask in enumerate((x&y&~cue,x&y&cue)):
                            if not mask:continue
                            hit=mask&truth[k]
                            pending.append((tab,addr(k,f,a,b),mask.bit_count(),hit.bit_count()))
                            pred=estimate(tab,k,f,a,b)[:3]
                            pieces=[(i,mask&w[k]) for i,w in enumerate(wires)] if a==1 else [(0,mask)]
                            for port,piece in pieces:
                                if not piece:continue
                                good=hit&piece
                                values=list(pred)
                                for v in range(2):
                                    memory=banks[v][r]
                                    j=paddr(k,f,a,b,labels[port] if v else port)
                                    pending.append((memory,j,piece.bit_count(),good.bit_count()))
                                    values.append((memory[j+1]+8*pred[1])/(memory[j]+8) if a==1 else pred[1])
                                if masks is None:continue
                                for only in (False,True):
                                    values.append(trust(banks[0][r],k,f,a,b,port,only) if a==1 else pred[1])
                                jj=paddr(k,f,a,b,port)
                                data=banks[0][r]
                                values.append((data[jj+1]+2*pred[1])/(data[jj]+2) if a==1 else pred[1])
                                counts=stats(piece,good,masks)
                                for m,p in zip(ARMS,values,strict=True):
                                    loss_update(loss[m],p,counts,k)
                                if k==0 and a==1:
                                    for w,start in (('change',2),('return',4)):
                                        pos,neg=counts[start:start+2]
                                        row=bins.setdefault((w,'focal' if port==focal[r] else 'rest'),{'hits':0,'total':0})
                                        row['hits']+=pos
                                        row['total']+=pos+neg
                                        for m,p in zip(ARMS,values,strict=True):
                                            for label,num in [('sum',p*(pos+neg)),('pos',pos*(1-p)**2),('neg',neg*p*p)]:
                                                key=m+'_'+label
                                                row[key]=row.get(key,0.)+num
            for ar,j,n,h in pending:
                ar[j]+=n
                ar[j+1]+=h
        if t>=len(frames)-4:
            for m,v in loss.items():v[9]+=v[0]-before[m]
    d,a,b=(info[k] for k in ('support','change_n','return_n'))
    out={}
    for m,v in loss.items():
        ac=(v[1]+v[2])/16384
        out[m]=dict(brier=v[0]/16384,ac_brier=ac,bd_brier=2*v[0]/16384-ac,positive=v[1]/(4*d),negative=v[2]/(4*(4096-d)),
             change_positive=v[5]/(4*a),return_positive=v[6]/(4*b),change_negative=v[7]/(4*(1024-a)),return_negative=v[8]/(4*(1024-b)))
    ref,_=score(frames,info,seed)
    for m in ARMS[:5]:
        assert all(abs(out[m][k]-ref[m][k])<1e-12 for k in out[m] if k in ref[m])
    return out,bins

def process(s,tapes):
    rows,bins=[],[]
    for case,((frames,info),focal) in tapes.items():
        values,details=evaluate(frames,info,s,focal)
        rows.extend(dict(seed=s,case=case,model=m,**info,**v) for m,v in values.items())
        for (w,origin),v in sorted(details.items()):
            bins.append(dict(seed=s,case=case,window=w,origin=origin,support=4*info[w+'_n'],**v))
    return rows,bins

def trial(s):
    return process(s,fresh_tapes(s))
def collect(groups,folder):
    rows,bins=[],[]
    for a,b in groups:
        rows+=a
        bins+=b
    assert len(rows)==len(FRESH)*3*len(ARMS)
    write(folder/'fresh.csv',rows)
    write(folder/'source_bins.csv',bins)
    print(len(rows),'rows',size())

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--workers',type=int,default=6)
    a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        collect(pool.map(trial,FRESH),a.out)
