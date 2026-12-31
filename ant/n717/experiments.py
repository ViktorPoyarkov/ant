"""ANT N7.17 generation. The default is always the 32 reused development ids."""
from .sim import *
import gzip,io,sys,platform
BOTH=('credit','value')
LEARN=('live','gap4','gap16','reset','null4','null16','fake','storm','off','off_fake')
CALIB=512
NORMAL=('never','all','all_drop','all_fake','all_stale','all_empty','coin')+tuple(RULES)+tuple(a+'_'+b for a in BOTH for b in ('erase','sham','jitter','shuffle'))
LOOK=('find','one','known','null_fit','open','matched')
def modes(w):
    return NORMAL+(('wrong',) if delay(w)>1 else ())+ (LOOK if w in LEARN else ())
def ranges(i,w,m):
    out={'full':(0,T),'late':(T-512,T)}
    if m in LOOK:out.update(fit=(0,CALIB),test=(CALIB,T))
    r,k,l=dates(i)
    if w=='reverse':out.update(before=(r-256,r),early=(r,r+128),after=(r,T))
    if w=='outage':out.update(before=(k-256,k),down=(k,l),early=(l,l+128),after=(l,T))
    return out
def estimate(receipts,orders,y):
    # No role, latent event or switch marker. Two disjoint calibration segments.
    require(receipts.shape==(CALIB,16) and len(orders)==len(y)==CALIB,'calibration')
    feat=np.array([0,-1,1],dtype='i8')[receipts]*orders[:,None]
    signed=np.sign(y.astype('i8'))
    scores=[]
    for d in (1,4,16):
        parts=[signed[p+16:p+256]@feat[p+16-d:p+256-d] for p in (0,256)]
        scores.append(int(parts[0]@parts[1]))
    return (1,4,16)[int(np.argmax(scores))],scores
def infer(x,z):
    orders=z[:CALIB,4].copy()
    seen=x[:CALIB,16:32]*orders[:,None]
    signed=16-z[:CALIB,2].astype('i4')
    return estimate(seen,orders,signed),estimate(seen,orders,np.roll(signed,73))
def assignments(i,w,x,parent,lib):
    d=delay(w);zeros=np.zeros(T,'u1');ones=np.ones(T,'u1')
    yield 'never',d,'credit',zeros,0,0
    for k,name in enumerate(('all','all_drop','all_fake','all_stale','all_empty')):
        yield name,d,'credit',ones,k,0
    yield 'coin',d,'credit',x[:,9],0,0
    for m in RULES:yield m,d,m,None,0,0
    for m in BOTH:
        orders=parent[m][:,4].copy()
        for label,code in [('erase',1),('sham',2)]:
            yield m+'_'+label,d,m,orders,code,0
        for label,span in [('jitter',64),('shuffle',T)]:
            yield m+'_'+label,d,m,tickets(i,w,orders,span),0,0
    if d>1:yield 'wrong',1,'credit',None,0,0
    if w in LEARN:
        calibration=parent['credit'] if d==1 else parent['wrong']
        (hat,_),(rolled,_)=infer(x,calibration)
        for m,h in zip(LOOK[:4],(hat,1,d,rolled),strict=True):yield m,h,'credit',None,0,CALIB
        for m in ('open','matched'):
            mask=None
            if m=='matched':
                mask=np.full(T,2,dtype='u1')
                mask[:CALIB]=calibration[:CALIB,4]
            tmp=run(lib,x,1,'credit',mask,motor_end=CALIB)[0]
            (fit,_),_=infer(x,tmp)
            yield m,fit,'credit',mask,0,CALIB
def validate(x,z,h,mask,restart):
    a=z[:,6];buy=z[:,4];b=z[:,0]
    require(np.array_equal(a%2==x[:,5],buy) and np.array_equal(z[:,1],b==x[:,6]),'roles')
    if mask is None:require(np.array_equal(buy,z[:,5]) and np.all(z[:,11]==2),'free')
    else:require(np.array_equal(buy,np.where(mask==2,z[:,5],mask)) and np.array_equal(z[:,11],mask),'assignment')
    require(np.array_equal(z[:,3],buy*x[:,3]) and np.array_equal(z[:,9],z[:,2]+z[:,3]),'cost')
    closed=(x[:,1]==2)|((x[:,1]==1)&(b==x[:,6]))
    physical=np.where(closed,16,8+16*x[:,0])+8-x[:,2]
    require(np.array_equal(z[:,2],physical),'world outcome')
    for lo,hi,d in ([(0,restart,1),(restart,T,h)] if restart else [(0,T,h)]):
        require((z[lo:lo+d,7]==255).all() and (z[lo:lo+d,10]==0).all(),'empty')
        require(np.array_equal(z[lo+d:hi,7],a[lo:hi-d]) and np.array_equal(z[lo+d:hi,8],z[lo:hi-d,3]),'maturity')
def worker(item):
    i,path=item;lib=load(path)
    data=[];logs=[];timing=[];base={};xbase=None
    for w in WORLDS:
        x=make(i,w);parent={};fingerprint=sha(x)
        if w=='live':xbase=x
        if w in ('fake','reset'):
            require(np.array_equal(x[:,:10],xbase[:,:10]) and np.array_equal(x[:,32:],xbase[:,32:]),'common drives')
        done=[]
        for name,h,rule,mask,rc,restart in assignments(i,w,x,parent,lib):
            done.append(name)
            nrd=CALIB if name in ('open','matched') else 0
            z,imgs=run(lib,x,h,rule,mask,rc,restart=restart,motor_end=nrd)
            if nrd:require(np.array_equal(z[:nrd,0],x[:nrd,12]),'assigned acts')
            validate(x,z,h,mask,restart);key=(sha(z),sha(imgs))
            if name in ('credit','value','wrong')+LOOK:parent[name]=z
            if w in ('live','reset','fake') and name in ('never','all_drop','all_fake','all_empty'):
                require(base.setdefault(name,key)==key,'matched negative control')
            if w in ('off','off_fake','off_fixed'):require(np.array_equal(z[:,2],base.setdefault('dead_'+w,z[:,2])),'no control')
            if name in BOTH:
                rz,rs=run(lib,x,h,rule,restore=0)
                require(sha(rz)==key[0] and sha(rs)==key[1],'restore')
                rz,rs=run(lib,x,h,rule,z[:,4])
                require(np.array_equal(rz[:,:11],z[:,:11]) and np.array_equal(rz[:,12:],z[:,12:]) and sha(rs)==key[1],'forced own mask')
            if name.endswith('_jitter') or name.endswith('_shuffle'):
                span=64 if name.endswith('_jitter') else T
                orig=parent[rule][:,4]
                require(np.array_equal(z[:,4].reshape(-1,span).sum(1),orig.reshape(-1,span).sum(1)),'budget')
            logs.append(dict(seed=i,world=w,mode=name,h=h,tape=fingerprint,journal=key[0],states=key[1],
                   orders=np.packbits(z[:,4]).tobytes().hex(),moves=np.packbits(z[:,0]).tobytes().hex()))
            for t,(lo,hi) in ranges(i,w,name).items():
                a=z[lo:hi];ok=x[lo:hi,10].astype(bool)
                risk=x[lo:hi,0].astype(bool)
                data.append(dict(seed=i,world=w,mode=name,window=t,start=lo,n=hi-lo,loss8=int(a[:,9].sum()),
                    physical8=int(a[:,2].sum()),fee8=int(a[:,3].sum()),paid=int(a[:,4].sum()),valid=int(ok.sum()),
                    paid_valid=int(a[ok,4].sum()),button=int(a[:,1].sum()),right=int((a[:,1]==risk).sum()),
                    proposed=int(a[:,5].sum()),lag_match=int(h==delay(w))))
        require(tuple(done)==modes(w),'mode coverage')
        if w in LEARN:
            initial=parent['credit'] if delay(w)==1 else parent['wrong']
            (fit,score),(ctrl,null)=infer(x,initial)
            for m in LOOK[:4]:require(np.array_equal(parent[m][:CALIB],initial[:CALIB]),'calibration mismatch')
            if fit==delay(w):require(np.array_equal(parent['find'],parent['known']),'adaptive identity')
            require(np.array_equal(parent['matched'][:CALIB,4],initial[:CALIB,4]),'order match')
            for arm in ('find','open','matched'):
                observed=parent[arm];d=delay(w)
                (fit,score),(ctrl,null)=infer(x,observed)
                require(np.all(observed[CALIB:CALIB+fit,7]==255) and observed[CALIB+fit,7]!=255,'detector read length')
                counts=[int(((observed[u+16-d:u+256-d,4]==1)&(observed[u+16:u+256,2]!=16)).sum()) for u in (0,256)]
                timing.append(dict(seed=i,world=w,arm=arm,lag=d,query_count=int(observed[:CALIB,4].sum()),
                   picked=fit,sham_picked=ctrl,c1=score[0],c4=score[1],c16=score[2],r1=null[0],r4=null[1],r16=null[2],
                   events0=counts[0],events1=counts[1]))
    return data,logs,timing
def generate(out,ids,workers):
    out.mkdir(parents=True,exist_ok=False);data=[];traces=[];lag=[]
    with tempfile.TemporaryDirectory() as tmp:
        lib=build(tmp)
        with ProcessPoolExecutor(workers) as pool:
            for windows,logs,time in pool.map(worker,[(i,lib) for i in ids]):
                data.extend(windows);traces.extend(logs);lag.extend(time)
    write(out/'windows.csv',data);write(out/'delay.csv',lag)
    with (out/'paths.csv.gz').open('xb') as f,gzip.GzipFile(filename='',fileobj=f,mode='wb',mtime=0) as gz,io.TextIOWrapper(gz,encoding='ascii',newline='') as text:
        wr=csv.DictWriter(text,fieldnames=list(traces[0]),lineterminator='\n');wr.writeheader();wr.writerows(traces)
    print(len(traces),'trajectories,',len(data),'windows,',len(lag),'lag fits',flush=True)
if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('out',type=Path);a.add_argument('--workers',type=int,default=4)
    k=a.parse_args();generate(k.out,DEV,k.workers)
