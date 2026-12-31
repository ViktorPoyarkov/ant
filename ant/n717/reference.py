"""Pure Python reference for the decision, delayed assignment, wire log and state."""
import struct
from .sim import *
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
def replay(x,d=1,rule='credit',mask=None,receipt=0,freeze=T,restart=0,motor_end=0):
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
        b=r[12] if t<motor_end else pick(scores,r[7])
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
CASES=[('live','credit'),('lamp','value'),('reverse','immediate'),('off','fee'),('gap4','shift'),
       ('gap16','agedown'),('storm','noage'),('dear','fee_value'),('outage','cold'),('lamp_null','flat')]
def one(pair):
    i,path=pair;lib=load(path)
    for w,rule in CASES:
        x=make(i,w)
        z,s=run(lib,x,delay(w),rule)
        j,m=replay(x,delay(w),rule)
        require(z.tobytes()==j and s.tobytes()==m,'python replay '+str((i,w,rule)))
    return len(CASES)
def check(ids=DEV,workers=4):
    with tempfile.TemporaryDirectory() as tmp:
        lib=build(tmp)
        with ProcessPoolExecutor(workers) as pool:
            count=sum(pool.map(one,[(i,lib) for i in ids]))
    print('Python / C++ matched',count,'trajectories,',count*32,'snapshots',flush=True)
if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--workers',type=int,default=4);args=a.parse_args()
    check(DEV,args.workers)
