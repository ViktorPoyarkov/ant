"""Shadow evaluation on shared random histories. Only past selected returns enter the monitors."""
import numpy as np
from lab import N, LOG, STEPS, need

def rnd(v,n):
    return (v+n//2)//n if v>=0 else -((-v+n//2)//n)
def inc(h,v):
    return max(-127,min(127,h-rnd(h,32)+v))
def prob(h):
    return 7 if h>0 else (1 if h<0 else 4)

def weights(raw):
    """Log policy was exactly 1/2. Do not inspect unrealized costs."""
    p,t=[0]*4,[0]*4
    for a,b,x,y,b0,b1,r,_,q0,q1,_,_,_,_,_,_,u,_,_,v,_,_ in LOG.iter_unpack(raw):
        need(r<2 and b==(b0,b1)[r],'random paths only')
        yield prob(p[a]),prob(t[a])
        y-=16
        p[a]=inc(p[a],rnd((128*y-q0)**2-(128*y-q1)**2,8192))
        if b0!=b1:
            t[a]=inc(t[a],rnd((7 if r else -7)*(256*y-u-v),256*4))
def fixed(raw):
    ps=np.array(list(weights(raw)),dtype=np.int64).T
    z=np.frombuffer(raw,dtype='u1').reshape(N,28).astype(np.int64)
    for tag,(start,end) in STEPS.items():
        x,u,v=z[start:end,[2,12,13]].T-16
        D=z[start:end,4]!=z[start:end,5]
        base=(16-x)*8-4*(u+v)
        for mode,probs in zip(('predict_by_first','trial_by_first'),ps,strict=True):
            plan=probs[start:end]
            group={}
            a=z[start:end,0]
            for k in range(4):
                mask=D & (a==k)
                group.update({f'n{k}':int(mask.sum()),f'p{k}':int(plan[mask].sum()),
                              f'd{k}':int((v-u)[mask].sum())})
            yield dict(window=tag,mode=mode,n=end-start,disagree=int(D.sum()),
                  coin64=int(base.sum()),diff8=int((v-u).sum()),sum_p=int(plan[D].sum()),
                  gain64=int(((plan-4)*(v-u)).sum()),best64=int((4*abs(v-u)).sum()),**group)
