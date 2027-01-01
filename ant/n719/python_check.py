"""Pure Python reference for the decision, delayed assignment, wire log and state."""
import struct
from .model import *
from ant.n718.independent import Policy,streaming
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
def replay(x,d=1,rule='credit',mask=None,receipt=0,freeze=T,restart=0,motor_end=0,policy=None,gate=None):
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
        if r[1]==3:y+=(8-16*r[0])*(1 if b!=r[6] else -1)
        elif r[1]!=2 and (not r[1] or b!=r[6]):y+=8-16*r[0]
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
        if t>=WARM and gate is not None:
            labels=[cell[h]%4 for cell in mem] if price else None
            action=gate.decide(proposed,b,y,labels)
            buy=(action==m)
        which=context+(m if buy else 1-m)
        bill=r[3]*buy
        if policy is not None and t<WARM:policy.record(t,b,y,buy)
        if t>=WARM and gate is not None:gate.accept(which%2,bill)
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
        if t%64==63:
            images.extend(save(q,age,root,wait,e,h,mem))
            if t>=WARM and gate is not None:images.extend(gate.snapshot())
    return bytes(journal),bytes(images)

class Link:
    """Independent integer implementation for the main rule, no access to environment labels."""
    def __init__(self):
        self.slots=np.zeros((2,12,16),dtype=np.int64)
        self.count=[0,0];self.token=2;self.age=255;self.streak=0
        self.log=bytearray();self.dot=0;self.hist=0
    def decide(self,proposed,b,y,labels):
        if labels is not None:
            self.slots[b,self.count[b]%12]=[(0,-y,y)[z] for z in labels]
            self.count[b]+=1
        ready=min(self.count)>=12
        if labels is not None and ready:
            diff=(self.slots[0]-self.slots[1]).reshape(6,2,16).sum(axis=0)
            self.dot=int(diff[0]@diff[1])
            amp=np.abs(self.slots).max(axis=2)
            freq=np.eye(17,dtype='i8')[amp]
            hist=(freq[0]-freq[1]).reshape(6,2,17).sum(axis=0)
            self.hist=int(hist[0]@hist[1])
        low=ready and self.dot<4608 and self.hist<18
        deny=low and self.age<11
        veto=deny and proposed==self.token
        self.streak=min(5,self.streak+int(labels is not None)) if low else 0
        self.log.extend(struct.pack('<8BiBBH',ready,low,veto,self.age,min(12,self.count[0]),min(12,self.count[1]),
              self.token,deny,self.dot,self.hist+128,self.streak,12))
        return 1-proposed if veto else proposed
    def accept(self,a,bill):
        if bill:
            self.token=a;self.age=0
        else:self.age=min(255,self.age+1)
    def snapshot(self):
        encoded=self.slots.copy()+16
        for b,n in enumerate(self.count):encoded[b,n:]=0
        return encoded.astype('u1').tobytes()+bytes([self.count[0]%12,self.count[1]%12,
           min(12,self.count[0]),min(12,self.count[1]),self.token,self.age,self.streak,0])
CASES=['live','off','gap4','gap16','masked','storm','lamp','mirror','hidden','repair','broken','cycle','echo']
def onecheck(job):
    i,logs=job
    for w in CASES:
        r=logs[w];p=Policy('symmetric');g=Link()
        if w=='echo':
            x=world(i,'mirror');x[WARM:,1]=0;x[WARM:,0]=mirror
        else:x=world(i,w)
        h=int(r['h'])
        j,s=replay(x,d=h,restart=WARM,policy=p,gate=g)
        z=np.frombuffer(j,dtype='u1').reshape(T,24)
        if w=='mirror':mirror=z[WARM:,2]>16
        require(streaming(x,z)[0]==h,'Python lag')
        for k,y in [('tape',x),('calibration',p.log),('prefix',j[:24*WARM]),('prefix_states',s[:2240*8]),
                    ('journal',j[24*WARM:]),('decision',g.log),('states',s[2240*8:])]:
            require(sha(y)==r[k],'independent replay '+str((i,w,k)))
        policy_log=np.frombuffer(g.log,dtype='u1').reshape(N,16)
        for key, column in (('orders',z[:,4]),('actions',z[:,0]),('ready',policy_log[:,0]),
                            ('low',policy_log[:,1]),('veto',policy_log[:,2])):
            require(np.packbits(column).tobytes().hex()==r[key],('independent bits',i,w,key))
    return len(CASES)
def verify_python(folder,ids,workers):
    logs={i:{} for i in ids}
    for r in records(folder/'traces.csv.gz'):
        if r['mode']=='link' and r['world'] in CASES:
            i=int(r['seed']);require(i in logs and r['world'] not in logs[i],'cohort')
            logs[i][r['world']]=r
    with ProcessPoolExecutor(workers) as pool:
        count=sum(pool.map(onecheck,logs.items()))
    print('Verified with Python',count,'trajectories,',count*32,'snapshots',flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('data',type=Path);p.add_argument('--workers',type=int,default=5);p.add_argument('--confirm',action='store_true')
    a=p.parse_args()
    from .run import guard
    guard('confirm' if a.confirm else 'dev')
    if a.confirm:
        from .score import cohort
        ids=cohort(True)
    else:ids=DEV
    verify_python(a.data,ids,a.workers)
