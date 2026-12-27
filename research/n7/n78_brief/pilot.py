"""ANT N7.8 exploratory pilot. Only old N7.3 development networks."""
import argparse,csv,io,gzip,json,hashlib,sys,copy
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from audit77 import q,initialize,live,digest,fork
from common import require
ROOT=Path(__file__).resolve().parent
D=json.loads((ROOT/'design.json').read_text(encoding='utf-8'))
DEV=range(973030000,973030032)
TRACES=('seed','world','policy','t','pattern','risk','wind','frame','delay','act_effect','passive','before',
        'H','W','want','forced','take','observed','wait_gain','after')
FROZEN=('seed','group','t','cue','trial','temp','frame','H','W','take')
LIFETIME=96
DEPTH=8

def init():
    initialize()
    global Local
    # Add exactly one buffer per cell. Cell.state knows only the original seven fields.
    fields=q.m.Cell.__slots__
    def ctor(self):
        q.m.Cell.__init__(self)
        self.wait=bytearray(96)
    def nbytes(self):
        return sys.getsizeof(self)+sum(sys.getsizeof(getattr(self,k)) for k in fields+('wait',))
    def state(self):
        return b"".join(bytes(getattr(self,k)) if k!='last' else self.last.to_bytes(2,'little') for k in fields)+bytes(self.wait)
    Local=type('Local',(q.m.Cell,),dict(__slots__=('wait',),__init__=ctor,nbytes=nbytes,state=state))
    require(D['lifetime']==q.m.LONG==96 and D['depth']==8,'storage spec')

def put(buf,code,t,gain):
    require(1<=t<=16383 and gain in (-1,0,1) and 0<=code<=6,'storage value')
    if not code:return
    p=(code-1)*16
    buf[p+2:p+16]=buf[p:p+14]
    buf[p:p+2]=((t<<2)|(gain+1)).to_bytes(2,'little')

def value(buf,code,t):
    if not code:return 0.
    p=(code-1)*16
    s=n=0
    for j in range(p,p+16,2):
        x=buf[j]+256*buf[j+1]
        if not x:break
        age=t-(x>>2)
        require(age>0,'non-causal wait read')
        if age>=LIFETIME:break
        n+=1;s+=(x&3)-1
    return s/n if n else 0.

def start(w,policy):
    m=q.p.Trial(w,'N78')
    if policy in ('local','free','pool'):
        m.cells=tuple(Local() for _ in range(16))
    return m

def read(m,frame,policy):
    t=m.episode+1
    h=q.p.Reader(m.cells,t,None)(q.w.packets(frame,t),3)[2]
    w=0.
    if policy in ('local','free','pool'):
        w=sum(value(c.wait,1 if policy=='pool' else v,t) if v else 0.
              for c,v in zip(m.cells,frame,strict=True))/16
    return h,w

def decide(e,h,w,policy):
    if not e:return 0
    expected=-h if e>0 else h
    return int(expected>0 if policy=='sign' else expected-w>=.1)

def update(m,policy,frame,delay,e,take,actual):
    # The learner only ever receives the realized transition. No labels or regime.
    y=actual-e
    m.learn(q.w.Event('',frame,y if take else None,delay))
    if not take and policy in ('local','free','pool'):
        for c,v in zip(m.cells,frame,strict=True):
            if v:put(c.wait,1 if policy=='pool' else v,m.episode,abs(e)-abs(actual))

def stream(w,name):return q.w.stream(w.seed,'N78/'+name)
def design(w):
    order,noise,wind,lag,dyn=[stream(w,l) for l in ('order','noise','wind','delay','drift')]
    result=[]
    for _ in range(32):
        batch=['00','01','10','11']*2
        order.shuffle(batch)
        for pat in batch:
            result.append((pat,w.frame(pat,0,noise,True),wind.choice((-1,0,0,1)),lag.randint(2,4),int(dyn.randrange(4)!=0)))
    return result

def table(w):
    return stream(w,'polarity').randrange(2)
def forced(policy,t,last,alarm):
    if policy=='free':return False
    return t in (8,16,24,32) or (policy=='timer' and alarm is not None and alarm<t<=alarm+8)

def trajectory(w,rows,world,policy,writer):
    memory=start(w,policy)
    sign=table(w)
    temp=last=0;alarm=None
    flags=[]
    for t,(pat,frame,wind,delay,drift) in enumerate(rows,1):
        e=temp+wind
        h,b=read(memory,frame,policy)
        choice=decide(e,h,b,policy)
        pulse=int(forced(policy,t,last,alarm))
        take=int(pulse or choice)
        # Environment alone knows these physical rules. Both paces are available to the logger.
        risk=int((int(pat[0])==sign)^(world=='wait_swap' and t>128))
        act=w.d*(2*int(pat[1])-1)*(-1 if world=='act_swap' and t>128 else 1)
        passive=((e>0)-(e<0))*(2*risk-1)*drift if world!='neutral' else 0
        temp=e+(act if take else passive)
        update(memory,policy,frame,delay,e,take,temp)
        if take:last=t
        if policy=='timer' and alarm is None and t-last==96:alarm=t
        writer.writerow((w.seed,world,policy,t,pat,risk if world!='neutral' else '',wind,bytes(frame).hex(),delay,
            act,passive,e,h,b,choice,pulse,take,act if take else '',abs(e)-abs(temp) if not take else '',temp))
        if t in (32,128,160,256):
            flags.append([t,*digest(memory)[1:],temp,last,alarm,live(memory)])
    return (max(c.nbytes() for c in memory.cells),flags)

def frozen(w,writer):
    # Calibration by observation only. Every trial is externally reset to |error|=2.
    sign=table(w)
    ms={k:start(w,'local' if k!='pool' else 'pool') for k in ('learn','counter','pool','blank')}
    train,order,dyn=[stream(w,l) for l in ('train','expose','chances')]
    seq=[]
    for _ in range(8):
        b=['00','01','10','11']*2;order.shuffle(b);seq.extend(b)
    for t in range(65):
        if t in (0,32,40,48,64):
            before={k:digest(m) for k,m in ms.items()}
            test=stream(w,'frozen')
            for r in range(32):
                for a in (0,1):
                    pat=str(a)+str(r%2)
                    temp=-2 if r%4<2 else 2
                    frame=w.frame(pat,0,test,True)
                    for k,m in ms.items():
                        h,p=read(m,frame,'pool' if k=='pool' else 'local')
                        require(h==0,'Command measurement leak')
                        writer.writerow((w.seed,k,t,a,r,temp,bytes(frame).hex(),h,p,decide(temp,h,p,'local')))
            require(before=={k:digest(m) for k,m in ms.items()},'probe modified state')
        if t==64:break
        pat=seq[t];frame=w.frame(pat,0,train,True);move=int(dyn.randrange(4)!=0)
        e=2 if t%2==0 else -2
        risky=(int(pat[0])==sign)^(t>=32)
        change=(1 if e>0 else -1)*(1 if risky else -1)*move
        for k,m in ms.items():
            if k=='blank':m.learn(q.w.Event('',frame,None,3))
            else:update(m,'pool' if k=='pool' else 'local',frame,3,e,0,e+(-change if k=='counter' else change))
    return sign

def generate(seed):
    require(seed in DEV,'old DEV only')
    w=q.w.World(seed)
    tape=design(w);art=io.StringIO();test=io.StringIO()
    a=csv.writer(art,lineterminator='\n');f=csv.writer(test,lineterminator='\n')
    states={}
    for world in D['worlds']:
        for policy in D['policies']:
            states[world+'_'+policy]=trajectory(w,tape,world,policy,a)
    flag=frozen(w,f)
    return art.getvalue().encode(),test.getvalue().encode(),dict(seed=seed,d=w.d,risk=flag,states=states)
def run(dest,workers):
    require(D['dev']==[DEV.start,DEV.stop-1],'development IDs')
    dest.mkdir(parents=True,exist_ok=False)
    with ProcessPoolExecutor(workers,initializer=init) as pool, (dest/'steps.csv.gz').open('xb') as af, (dest/'frozen.csv.gz').open('xb') as bf, \
         gzip.GzipFile(filename='',fileobj=af,mode='wb',mtime=0) as ag, gzip.GzipFile(filename='',fileobj=bf,mode='wb',mtime=0) as bg, \
         (dest/'states.jsonl').open('xb') as sf:
        ag.write((','.join(TRACES)+'\n').encode());bg.write((','.join(FROZEN)+'\n').encode())
        for i,(a,b,meta) in enumerate(pool.map(generate,DEV),1):
            ag.write(a);bg.write(b)
            sf.write((json.dumps(meta,sort_keys=True,separators=(',',':'))+'\n').encode())
            if i%4==0:print(i,flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('dest',type=Path)
    p.add_argument('--workers',type=int,default=5);a=p.parse_args();run(a.dest,a.workers)
