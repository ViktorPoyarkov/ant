"""ANT N7.10 exploratory study. Only 32 historical DEV networks."""
import argparse
from common710 import (Path,DEV,q,p,c,tape,digest,ref,require,
                        batch,open_csv,output)
from policy import read,choose,learn,close_control
TWINS=('block','shared')
CONDITIONS={'warm':('free','ask','blind','shuffle','count','fixed'),
            'cold':('free','ask','blind','shuffle','count')}
WORLDS=('act_swap','stable','wait_swap','neutral','orig')
THERMAL=('cut','sign','repeat','scramble','free','ask','count')
SNAPS={'warm':(64,80,96,128),'cold':(16,32,64,128)}
HEADER={
'rooms':'seed initial twin policy t frame pat danger drift wind e H W need deficit default request take hidden end',
'tests':'seed initial twin policy t j frame danger e H W take',
'thermal':'seed world policy t frame wind delay delta passive coin e H W need deficit default request forced take end',
'states':'seed task initial world policy t cells rng size'}
def mark(w,task,initial,world,policy,t,m,f):
    size=max(x.nbytes() for x in m.cells)
    require(size<=8192,'budget')
    f.writerow((w.seed,task,initial,world,policy,t,*digest(m)[1:],size))
def shuffled(w,initial,twin,takes):
    rng=q.w.stream(w.seed,'N710/shuffle/'+initial+'/'+twin)
    out=[]
    for j in range(0,len(takes),8):
        b=takes[j:j+8];rng.shuffle(b);out.extend(b)
    return out
def room(w,initial,twin,policy,tape0,tests,wr,yoked=None):
    m=c.start(w,'N79')
    decisions=[];requests=[]
    for t,(frame,pat,danger,push,wind,e,assigned) in enumerate(tape0,1):
        values=read(m,frame,e)
        require(values[0]==0.,'direct impulse leak')
        default,request=choose(e,values,policy)
        hidden=0
        if initial=='warm' and t<=64:take=request=0
        elif policy=='fixed':take=assigned
        elif policy in ('blind','shuffle'):
            take=yoked[0][t-1]
            if policy=='blind':hidden=yoked[1][t-1]
        else:take=int(default or request)
        end=e+wind+(0 if take and twin=='block' else push)
        learn(m,frame,3,e,0 if take else None,hidden)
        c.close(m,end)
        decisions.append(take);requests.append(request)
        wr['rooms'].writerow((w.seed,initial,twin,policy,t,bytes(frame).hex(),pat,danger,push,wind,e,*values,default,request,take,hidden,end))
        if t in SNAPS[initial]:
            pre=digest(m)
            for j,(f,_,risk,x) in enumerate(tests):
                h,v=c.read(m,f,'repeat')
                require(h==0,'unexpected H')
                wr['tests'].writerow((w.seed,initial,twin,policy,t,j,bytes(f).hex(),risk,x,h,v,p.decide(x,h,v,'repeat')))
            require(digest(m)==pre,'state changed')
            mark(w,'rooms',initial,twin,policy,t,m,wr['states'])
    return decisions,requests

def thermal(w,world,policy,rows,warm,coins,wr):
    orig=world=='orig'
    label='N77' if orig else 'N78'
    normal=policy in ('cut','sign')
    m=q.p.Trial(w,label) if normal else c.start(w,label)
    if orig:
        for ev,_,_ in warm:ref.episode(m,ev,True)
    end=0
    for t,(frame,wind,delay,d,drift) in enumerate(rows,1):
        e=end+wind
        coin=coins[t-1] if policy=='scramble' else 1
        if normal:
            h,v=p.read(m,frame,policy)
            values=(h,v,0.,0)
            want,ask=p.decide(e,h,v,policy),0
        else:
            close_control(m,e,coin)
            values=read(m,frame,e)
            want,ask=choose(e,values,policy)
        forced=int(not orig and policy in ('cut','sign','repeat','scramble') and t in (8,16,24,32))
        take=int(want or ask or forced)
        b=((e>0)-(e<0))*drift
        end=e+(d if take else b)
        if normal:p.update(m,policy,frame,delay,e,take,end)
        else:learn(m,frame,delay,e,d if take else None)
        wr['thermal'].writerow((w.seed,world,policy,t,bytes(frame).hex(),wind,delay,d,b,coin,e,*values,want,ask,forced,take,end))
        if t%64==0:mark(w,'thermal','x',world,policy,t,m,wr['states'])

def run(seed):
    require(seed in DEV,'DEV only')
    w=q.w.World(seed)
    mem,wr=open_csv(HEADER)
    obs,tests=ref.twin_tape(w)
    for initial,arms in CONDITIONS.items():
        for world in TWINS:
            saved=None
            for arm in arms:
                yoke=saved if arm=='blind' else ((shuffled(w,initial,world,saved[0]),None) if arm=='shuffle' else None)
                result=room(w,initial,world,arm,obs,tests,wr,yoke)
                if arm=='ask':saved=result
    warm=tape(w,'warm')
    for world in WORLDS:
        rows=ref.environment(w,world)
        rng=q.w.stream(w.seed,'N710/coin/'+world)
        coins=[rng.choice((-1,1)) for _ in rows]
        for mode in THERMAL:
            thermal(w,world,mode,rows,warm,coins,wr)
    return output(mem)
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dest',type=Path)
    parser.add_argument('--workers',type=int,default=6)
    a=parser.parse_args()
    batch(a.dest,a.workers,HEADER,run,DEV)
