"""Pure Python reference for the decision, delayed assignment, wire log and state."""
import struct
from .study import *
from ant.n717.sim import IMAGE, RULES
def rnd(a,k):return (1 if a>=0 else -1)*((abs(a)+k//2)//k)
def bound(a):return min(4096,max(-4096,a))
def pick(q,tie):return tie if q[0]==q[1] else int(q[1]>q[0])
def blank():
    return [[0]*9*4 for _ in range(16)],[[0]*9*4 for _ in range(16)],[0]*4,[0]*4,0,0,[[128]*16 for _ in range(16)]
def save(q,age,root,wait,e,h,mem):
    result=bytearray(IMAGE)
    for i in range(16):
        at=i*140
        for j in range(36):
            v,d=(root[j],wait[j]) if j<4 else (q[i][j],age[i][j])
            struct.pack_into('<hB',result,at+3*j,v,d)
        struct.pack_into('<hB',result,at+116,e,h);result[at+124:at+140]=bytes(mem[i])
    return bytes(result)
def replay(x,d=1,rule='credit',mask=None,receipt=0,freeze=T,restart=0,motor_end=0,policy=None):
    credit,bonus,weight,fade,pooled=RULES[rule]
    data=x.tolist();forced=[2]*T if mask is None else mask.tolist()
    journal=bytearray();images=bytearray()
    q,age,root,wait,e,h,mem=blank()
    for t,r in enumerate(data):
        if t==restart:q,age,root,wait,e,h,mem=blank()
        lag=1 if t<restart else d
        prev=mem[0][h];a=(prev//4)%4;price=prev//16 if prev<128 else 0
        active=[(i,4*(2*a+v[h]%4)) for i,v in enumerate(mem) if v[h]%4]
        n=len(active);live=t<freeze
        values=[sum(q[i][j+b] for i,j in active) for b in range(2)]
        scores=values[:]
        if live and e<512:scores=[p+2*sum(age[i][j+b] for i,j in active) for b,p in enumerate(values)]
        ordinary=pick(scores,r[7])
        b=r[12] if t<motor_end else ordinary
        if policy is not None and t<WARM:
            b=policy.command(t,ordinary,r[12])
        y=r[2]-8
        if r[1]!=2 and (not r[1] or b!=r[6]):y+=8-16*r[0]
        forecast=rnd(values[b],n) if n else 0
        def post(k,z):
            root[k]=bound(root[k]+rnd(128*z-root[k],12))
        if prev<128 and live:
            delta=n*y*128-values[b]
            for i,j in active:
                u,v=q[i][j:j+2];s=u+v
                for index in (j,j+1):
                    chosen=index==j+b
                    rate=8 if chosen else 16
                    q[i][index]=bound(q[i][index]+rnd(delta,n*rate)-rnd(2*q[i][index]-s,128))
                    age[i][index]=0 if chosen else min(255,age[i][index]+1)
            e+=rnd(abs(128*y-forecast)-e,32)
            if credit==0:post(a,y-price)
        context=0 if pooled else r[4]*2
        info=[]
        for k in [context,context+1]:
            offset=4*(2*k+1);s=0
            for row in q:
                u,v=row[offset:offset+2];a1,b1=row[offset+4:offset+6]
                # Equivalent to the value formula for binary commands.
                if (u-v)*(a1-b1)<0:s+=min(abs(u-v),abs(a1-b1))
            info.append(rnd(s,32))
        raw=[root[context+j]+(weight*wait[context+j] if t<fade and live else 0)
             +(info[j if bonus==1 else 1-j] if bonus else 0) for j in range(2)]
        m=r[5];proposed=pick(raw,r[8]);buy=(proposed==m) if forced[t]==2 else bool(forced[t])
        which=context+(m if buy else 1-m)
        bill=r[3]*buy
        if policy is not None and t<WARM:policy.record(t,b,y,buy)
        if live:
            for k in [context,context+1]:wait[k]=0 if k==which else min(255,wait[k]+1)
            if credit:post(which,(y if credit==2 else 0)-bill)
        packet=r[32:48]
        if buy:
            if receipt==0:packet=r[16:32]
            elif receipt==2:packet=r[48:]
            elif receipt==3 and t:packet=data[t-1][16:32]
        for i in range(16):mem[i][h]=(0 if receipt==4 else packet[i])+4*which+16*bill
        h=(h+1)%lag
        journal.extend(struct.pack('<12B5h2B',b,b==r[6],16-y,bill,buy,proposed==m,which,a if prev<128 else 255,
                price,16-y+bill,n,forced[t],raw[m]-raw[1-m],info[m],info[1-m],forecast,e,live,(h-1)%lag))
        if t%64==63:images.extend(save(q,age,root,wait,e,h,mem))
    return bytes(journal),bytes(images)
class Policy:
    """Separate Python motor controller, no hidden state and no foreknowledge."""
    def __init__(self,kind):
        self.kind=kind
        self.lags=(1,4,16)
        self.limit=2 if kind in ('budget','budget_coin') else 6
        self.hist=[[],[]]
        self.paid=[];self.log=bytearray()
    def command(self,t,proposal,random_bit):
        if t%256==0:self.vis={h:0 for h in self.lags}
        self.due=[h for h in self.lags if t%256>=16 and self.paid[t-h]]
        attempt=any(self.vis[h]<self.limit for h in self.due)
        if all(self.hist):
            means=[sum(x)/len(x) for x in self.hist]
            selected=proposal if means[0]==means[1] else means.index(max(means))
        elif any(self.hist):selected=self.hist.index([])
        else:selected=proposal
        action=(random_bit if self.kind.endswith('coin') else selected) if attempt else proposal
        self.line=(proposal,action,int(attempt),self.vis[4],self.vis[16],selected)
        return action
    def record(self,t,b,y,buy):
        a,b0,e,l,r,h=self.line
        require(b==b0,'replay action')
        self.log.extend(bytes((a,b,e,int(buy),16-y,l,r,h)))
        self.hist[b].append(abs(y))
        self.paid.append(buy)
        if y or self.kind in ('budget','budget_coin'):
            for lag in self.due:self.vis[lag]+=1

def streaming(x,z):
    # Only 16 paid packets and six signed sums. Read y before the current order.
    memory=[[0]*16 for _ in range(16)]
    sums=[[[0]*16 for d in HORIZONS] for _ in range(2)]
    for t in range(WARM):
        y=16-int(z[t,2])
        if t%256>=16 and y:
            for k,d in enumerate(HORIZONS):
                frame=memory[(t-d)%16]
                target=sums[t//256][k]
                for j,v in enumerate(frame):target[j]+=v if y>0 else -v
        memory[t%16]=[(0,-1,1)[a] for a in x[t,16:32]] if z[t,4] else [0]*16
    score=[sum(a*b for a,b in zip(u,v)) for u,v in zip(*sums)]
    return HORIZONS[score.index(max(score))],score
CASES=[(w,'symmetric') for w in WORLDS]+[(w,m) for w in ('gap4','gap16') for m in ('s_fixed','s_coin','budget','budget_coin')]
def verify_one(task):
    i,logs,rows=task
    for w,m in CASES:
        x=make(i,w);row=logs[w,m];entry=rows[w,m]
        override=fix(unpack(logs[w,'find']['orders'])[:WARM]) if m in MASKS else None
        policy=Policy(m)
        j,s=replay(x,d=int(entry['choice']),mask=override,restart=WARM,policy=policy)
        z=np.frombuffer(j,dtype='u1').reshape(T,24)
        h,score=streaming(x,z)
        require(h==int(entry['choice']) and score==[int(entry['s'+str(d)]) for d in HORIZONS],'independent lag')
        require(sha(j)==row['journal'] and sha(s)==row['states'] and sha(policy.log)==row['controller'],'Python divergence '+str((i,w,m)))
        controls=np.frombuffer(policy.log,dtype='u1').reshape(WARM,8)
        require(sha(x)==row['tape'] and bits(z[:,4])==row['orders'] and bits(z[:,0])==row['actions']
                and bits(controls[:,0])==row['proposed'] and bits(controls[:,2])==row['armed'],
                ('Python trace',i,w,m))
    return len(CASES)
def independent(path,ids,workers):
    keep=set(CASES)|{('gap4','find'),('gap16','find')}
    def take(name):
        result={i:{} for i in ids}
        for r in records(path/name):
            i=int(r['seed']);k=r['world'],r['mode']
            if i in result and k in keep:
                require(k not in result[i],'duplicate')
                result[i][k]=r
        require(all(set(v)==keep for v in result.values()),'coverage')
        return result
    logs,rows=take('traces.csv.gz'),take('rows.csv')
    with ProcessPoolExecutor(workers) as pool:
        count=sum(pool.map(verify_one,[(i,logs[i],rows[i])for i in ids]))
    print('Python independently verified',count,'controllers and trajectories,',count*32,'network snapshots')
if __name__=='__main__':
    from . import score
    from .run import guard
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('data',type=Path);p.add_argument('--workers',type=int,default=5);p.add_argument('--confirm',action='store_true')
    a=p.parse_args();guard('confirm' if a.confirm else 'dev')
    independent(a.data,score.cohort(a.confirm),a.workers)
