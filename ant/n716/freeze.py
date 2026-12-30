"""Halfway snapshot -> 1024 future episodes, no learning. Separate Python monitor."""
from .pilot import *
PAIRS={'live':'live','sham':'live','live_noise':'live_noise','sham_noise':'live_noise',
       'mirror':'mirror','mirror_sham':'mirror'}
def modes(world):
    return ('twin','twin_fake','twin_blind','matched') if world in ('live_noise','mirror') else ('twin',)
def rnd(x,k):return (1 if x>=0 else -1)*((abs(x)+k//2)//k)
def cap(x):return max(-127,min(127,x))
def parity(i,j):return 1 if j==0 or j==i%3+1 else -1
def verify_sensor(tape,mode,raw,images):
    # Pure Python. No rows or policy output consumed as inputs.
    kind=FROZEN[mode][1]; dual=kind>=3
    m=[[0]*4 for _ in range(16)];v=[[0]*4 for _ in range(2)]
    for t in range(1024):
        e=tape[t*65:t*65+65];r=raw[t*LEN:t*LEN+LEN]
        a=e[59];b=e[61] if e[58] else e[60]
        value=[min(x,y) for x,y in zip(*v)] if dual else v[0]
        winner=max(e[40:44],key=lambda k:value[k])
        check((r[0],r[1],r[9],r[10])==(a,b,winner,128+value[winner]),'python detection')
        c=e[62] if kind%3==1 else b
        keys=e[4:8]
        frame=e[8:24] if keys[a]==w.S else e[24:40]
        if e[2]==2: y=(8-16*e[0])*(-1 if keys[e[60]]==w.B else 1)
        else:y=0 if e[2] and w.B in (keys[a],keys[e[60]]) else 8-16*e[0]
        y+=e[57]-16
        check(y==r[3]-32 and r[2]==16,'physical')
        signal=0
        for i,k in enumerate(frame):
            x=0 if not k else 1 if k==2 or kind%3==2 else -1
            drift=x*parity(i,c)*y
            old=m[i][a];signal+=((old>0)-(old<0))*drift
            m[i][a]=cap(old-rnd(old,32)+drift)
        bank=v[e[48] if dual else 0];bank[a]=cap(bank[a]-rnd(bank[a],64)+rnd(signal,16))
        if t%64==63:
            snap=images[(t//64)*STATE:((t//64)+1)*STATE]
            for i in range(16):
                cell=snap[i*124+116:i*124+122]
                check(list(cell)==[j+128 for j in m[i]+[v[0][i%4],v[1][i%4]]],'snapshot')
def winner(scores,order):
    order=np.asarray(order,dtype=int)
    options=np.take_along_axis(np.broadcast_to(scores,order.shape),order,axis=1)
    return order[np.arange(len(order)),options.argmax(axis=1)]
def frozen(tape,mode,image):
    env=np.frombuffer(tape,'u1').reshape(N,65)[1024:].astype(np.int64)
    n=len(env);idx=np.arange(n)
    check(not env[:,58].any() and not env[:,49:57].any(),'evaluation on live zero-fee task')
    z=np.frombuffer(image,'u1').reshape(16,124).astype(np.int64)
    v=z[:4,120]-128
    if FROZEN[mode][1]>=3:v=np.minimum(v,z[:4,121]-128)
    m=z[:,116:120]-128
    # int16 Q followed by age in the historical layout.
    q=np.frombuffer(image,dtype=np.dtype({'names':['q'],'formats':[('<i2',(1,))],'offsets':[0],'itemsize':3}),count=36)['q'][:,0]
    raw=z[:,:108].reshape(16,9,4,3)
    table=(raw[:,:,:,0]+256*raw[:,:,:,1]+32768)%65536-32768
    check(np.array_equal(table[0].ravel(),q),'q decode')
    gate=int(max(v)>=24)
    actions={}
    # Strong comparator. Which first token makes the relative action values
    # most dependent on the sign of the local signal? No extra persistent state.
    d=table[:,2::2]-table[:,1::2]
    spread=((4*d-d.sum(2,keepdims=True))**2).sum((0,2))
    for read,root,use_q in [('table',table[0,0],True),('projection',v,False),
                            ('pq',v,True),('qp',table[0,0],False),
                            ('spread',spread,True),('sp',spread,False)]:
        a=winner(root,env[:,40:44])
        ra=env[idx,4+a]
        frame=np.where((ra==0)[:,None],env[:,8:24],env[:,24:40])
        if use_q:
            rows=2*a[:,None]+frame
            scores=(table[np.arange(16),rows,:]*(frame!=0)[:,:,None]).sum(1)
        else:
            signal=np.where(frame==0,0,np.where((frame==2)|(FROZEN[mode][1]%3==2),1,-1))
            proj=np.array([[parity(i,j) for j in range(4)] for i in range(16)])
            scores=(m[:,a].T*signal)@proj
        b=winner(scores,env[:,44:48]);rb=env[idx,4+b]
        y=np.where(env[:,2]==2,(8-16*env[:,0])*np.where(rb==2,-1,1),
                   np.where((ra==2)|(rb==2),0,8-16*env[:,0]))+env[:,57]-16
        fee=(ra<2).astype(int)+(rb<2).astype(int)
        actions[read]=dict(physical8=int((16-y).sum()),fee8=int(fee.sum()),first=int(sum(ra==0)),
           actions=digest((a+4*b).astype('u1').tobytes()),high=gate,n=n)
    actions['guard']=actions['projection' if gate else 'table']
    return actions
def worker(params):
    i,path,refs,cohort=params;lib=library(path)
    envs={name:x for stage,name,x in tapes(i,cohort) if stage=='assay' and name in PAIRS}
    out=[]
    for name,x in envs.items():
        for m in modes(name):
            log,img=run(lib,x,FROZEN[m])
            check((digest(log),digest(img))==refs[name,m],'training trace')
            verify_sensor(x,m,log,img)
            snap=img[15*STATE:16*STATE]
            for key,v in frozen(envs[PAIRS[name]],m,snap).items():
                out.append(dict(seed=i,train=name,test=PAIRS[name],mode=m,read=key,snapshot=digest(snap),**v))
    return out
def generate_frozen(data,workers,cohort=DEV):
    refs={i:{} for i in cohort}
    with gzip.open(data/'paths.csv.gz','rt',encoding='ascii') as f:
        for r in csv.DictReader(f):
            if r['stage']=='assay':
                refs[int(r['seed'])][r['world'],r['mode']]=r['journal'],r['snapshots']
    with tempfile.TemporaryDirectory() as tmp:
        path=build(tmp)
        with ProcessPoolExecutor(workers) as pool:
            rows=[r for x in pool.map(worker,[(i,path,refs[i],cohort) for i in cohort]) for r in x]
    write(data/'frozen.csv',rows);print(len(rows),'frozen replays',flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('data',type=Path);p.add_argument('--workers',type=int,default=4);args=p.parse_args()
    generate_frozen(args.data,args.workers)
