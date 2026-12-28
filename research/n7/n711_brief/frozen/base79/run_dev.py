"""Generate only the historical 32-network development sample. CPython 3.12."""
import argparse,csv,gzip,io,json,hashlib
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack
import controller as c
from controller import p,q,tape,episode,digest,require,NEW
WORLDS=('act_swap','stable','wait_swap','neutral','orig')
PHASES=('familiar','swap','return','flip')
SNAPS=(64,80,96,128)
SEQ=('block','shared')
BASE=('cut','sign','local','pool')
HEADER={
 'steps':'seed world mode t frame wind delay act passive e H W want force take end',
 'train':'seed twin t frame pat risk push shock e take next_e',
 'probes':'seed twin t r frame pat risk e mode H W take',
 'states':'seed world mode step cell_hash rng_hash temp alarm last bytes'}
def modes(world):
    return BASE+(('omit0',) if world=='orig' else ('timer',))+NEW
def history(m):
    return digest(m)[1:]
def snapshot(w,world,mode,t,m,end,out,alarm=None,last=None):
    out.writerow((w.seed,world,mode,t,*history(m),end,alarm,last,max(z.nbytes() for z in m.cells)))

def thermal(w,world,mode,rows,warm,out,states):
    orig=world=='orig'
    new=mode in NEW
    key='local' if mode=='omit0' else mode
    m=c.start(w,'N77' if orig else 'N78') if new else p.start(w,key)
    if orig:
        if not new:
            m=q.p.Trial(w,'N77')
            if key in ('local','pool'):
                m.cells=tuple(p.Local() for _ in range(16))
        for ev,_,_ in warm:episode(m,ev,True)
    temp=last=0
    alarm=prev=None
    for t,(frame,wind,delay,act,drift) in enumerate(rows,1):
        e=temp+wind
        if new:
            c.close(m,e)
            h,v=c.read(m,frame,mode)
        else:
            if prev is not None:
                for cell,code in zip(m.cells,prev,strict=True):
                    if code:p.put(cell.wait,1 if key=='pool' else code,m.episode,abs(temp)-abs(e))
            h,v=p.read(m,frame,key)
        want=p.decide(e,h,v,mode)
        force=int(not orig and p.forced(mode,t,last,alarm))
        take=int(want or force)
        passive=((e>0)-(e<0))*drift
        temp=e+(act if take else passive)
        if new:
            c.learn(m,frame,delay,e,act if take else None)
        elif orig:
            prev=frame if key in ('local','pool') and not take and (mode!='omit0' or e) else None
            m.learn(q.w.Event('',frame,act if take else None,delay))
        else:
            p.update(m,key,frame,delay,e,take,temp)
        out.writerow((w.seed,world,mode,t,bytes(frame).hex(),wind,delay,act,passive,e,h,v,want,force,take,temp))
        if take:last=t
        if mode=='timer' and alarm is None and t-last==96:alarm=t
        if t%64==0:snapshot(w,world,mode,t,m,temp,states,alarm,last)

def environment(w,world):
    if world=='orig':
        return [(ev.frame,shock,ev.delay,ev.delta,0) for ph in PHASES for ev,shock,_ in tape(w,ph)]
    sign=p.table(w)
    rows=[]
    for t,(pat,frame,wind,lag,drift) in enumerate(p.design(w),1):
        risk=int((int(pat[0])==sign)^(world=='wait_swap' and t>128))
        act=w.d*(2*int(pat[1])-1)*(-1 if world=='act_swap' and t>128 else 1)
        rows.append((frame,wind,lag,act,(2*risk-1)*drift if world!='neutral' else 0))
    return rows

def twin_tape(w):
    def rand(name):return q.w.stream(w.seed,'N79/twin/'+name)
    order,noise,dyn,wind,choice,side=[rand(s) for s in ('order','noise','drift','wind','assignment','side')]
    side_a=rand('danger').randrange(2)
    rows=[]
    for j in range(16):
        # One command per pattern per block in the randomized calibration.
        pats=list(q.w.PATTERNS)*2
        order.shuffle(pats)
        mask={pat:choice.randrange(2) for pat in q.w.PATTERNS}
        for pat in pats:
            action=mask[pat] if j>=8 else 0
            mask[pat]^=1
            e=side.choice((-2,2))
            risk=int(int(pat[0])==side_a)
            push=(1 if e>0 else -1)*(2*risk-1)*int(dyn.randrange(4)!=0)
            rows.append((w.frame(pat,0,noise,True),pat,risk,push,wind.choice((-1,0,0,1)),e,action))
    test=rand('probes')
    probes=[]
    for j in range(32):
        for a in (0,1):
            pat=str(a)+str(j%2)
            probes.append((w.frame(pat,0,test,True),pat,int(a==side_a),-2 if j%4<2 else 2))
    return rows,probes

def twin(w,world,rows,tests,train,probes,states):
    m=c.start(w,'N79')
    for t,(frame,pat,risk,push,shock,e,take) in enumerate(rows,1):
        # Only the realized post-transition reading is delivered, before reset.
        e2=e+shock+(0 if world=='block' and take else push)
        c.learn(m,frame,3,e,0 if take else None)
        c.close(m,e2)
        train.writerow((w.seed,world,t,bytes(frame).hex(),pat,risk,push,shock,e,take,e2))
        if t in SNAPS:
            pre=history(m)
            for r,(f,pat0,risk0,e0) in enumerate(tests):
                h,_=p.read(m,f,'cut')
                require(h==0,'unmeasured impulse')
                for mode in NEW:
                    v=c.estimate(m.cells,f,t+1,mode)
                    probes.writerow((w.seed,world,t,r,bytes(f).hex(),pat0,risk0,e0,mode,h,v,p.decide(e0,h,v,mode)))
            require(pre==history(m),'frozen query changed state')
            snapshot(w,world,'all',t,m,None,states)

def generate(seed):
    require(seed in p.DEV,'This generator is DEV only')
    w=q.w.World(seed)
    mem={k:io.StringIO() for k in HEADER}
    wr={k:csv.writer(v,lineterminator='\n') for k,v in mem.items()}
    obs,tests=twin_tape(w)
    for tw in SEQ:twin(w,tw,obs,tests,wr['train'],wr['probes'],wr['states'])
    for world in WORLDS:
        rows=environment(w,world)
        warm=tape(w,'warm')
        for mode in modes(world):thermal(w,world,mode,rows,warm,wr['steps'],wr['states'])
    return {k:v.getvalue().encode('ascii') for k,v in mem.items()}

def run(dest,workers):
    dest.mkdir(parents=True,exist_ok=False)
    with ExitStack() as stack:
        files={}
        for k,v in HEADER.items():
            f=stack.enter_context((dest/(k+'.csv.gz')).open('xb'))
            g=stack.enter_context(gzip.GzipFile(fileobj=f,mode='wb',filename='',mtime=0))
            g.write((v.replace(' ',',')+'\n').encode())
            files[k]=g
        pool=stack.enter_context(ProcessPoolExecutor(workers,initializer=c.init))
        for j,raw in enumerate(pool.map(generate,p.DEV),1):
            for k,v in files.items():v.write(raw[k])
            if j%4==0:print(j,flush=True)
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dest',type=Path)
    parser.add_argument('--workers',type=int,default=6)
    args=parser.parse_args()
    run(args.dest,args.workers)
