"""Plain Python check of the main rule. Recompute from wires. No calls to the C++ library."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import argparse,hashlib,gzip,csv,struct
from lab import DEV,ROOT,tapes,need,save
def nearest(x,k):
    q,rem=divmod(abs(x),k)
    return (q+int(2*rem>=k))*(1 if x>=0 else -1)
def clip(x,n,m):return min(m,max(x,n))
def pack(root,age,previous,counter,mem):
    start=b''.join(struct.pack('<hB',q,t) for q,t in zip(root,age))
    end=struct.pack('<8b',*previous,*counter)
    packed=bytearray()
    for i in range(16):
        packed.extend(start)
        for j in range(8):
            total=0
            for k,(lo,hi,t) in enumerate(mem[i][j]):
                total+=((lo%1024)+1024*(hi%1024)+1048576*t)*2**(26*k)
            packed.extend(total.to_bytes(13,'little'))
        packed.extend(end)
    need(len(packed)==1984,'size')
    return bytes(packed)
def replay(tape):
    digest=hashlib.sha256();states=hashlib.sha256()
    q=[0]*4;age=[0]*4;offset=[0]*4;h=[0]*4
    mem=[[[[0]*3 for _ in range(4)] for _ in range(8)] for _ in range(16)]
    for t,row in enumerate(struct.iter_unpack('57B',tape),1):
        n=row[3];roles=row[4:4+n];acts=range(n)
        a=max(row[40:40+n],key=lambda j:q[j]+12*age[j])
        start=8 if roles[a]==0 else 24
        active=[mem[i][2*a+x-1] for i,x in enumerate(row[start:start+16]) if x]
        m=len(active)
        b=[];f=[];agg=[]
        order=row[44:44+n]
        for l in (0,1):
            z=[4*sum(v[k][l] for v in active)+m*l*128*offset[k] for k in acts]
            b.append(max(order,key=lambda k:z[k]+2*sum(v[k][2] for v in active)))
            f.append([nearest(s,m or 1) for s in z])
            agg.append(z)
        chance=4 if not h[a] else (1 if h[a]<0 else 7)
        route=int(row[48]<chance)
        k=b[route]
        def final(j):
            change=0 if row[2] and 2 in (roles[a],roles[j]) else 8-16*row[0]
            return change-row[53+j]
        x=-row[49+a];y=final(k)
        digest.update(struct.pack('<8B2h6B4h2B',a,k,x+16,y+16,*b,route,h[a]+128,f[0][k],f[1][k],
            16+final(b[0]),16+final(b[1]),roles[a],roles[k],row[53+k],row[0],
            *(v[j] for v in f for j in b),m,0))
        if b[0]!=b[1]:
            contrast=2*128*y-(f[0][b[0]]+f[1][b[1]])
            sign,prop=(1,chance) if route else (-1,8-chance)
            h[a]=clip(h[a]-nearest(h[a],32)+nearest(7*sign*contrast,256*prop),-127,127)
        for l in (0,1):
            if not m:continue
            delta=128*m*y-agg[l][k]
            selected,other=nearest(delta,32*m),nearest(delta,64*m)
            for v in active:
                old=[v[j][l] for j in acts];total=sum(old)
                for j,s in enumerate(old):
                    value=s+(selected if j==k else other)-nearest(n*s-total,n*64)
                    v[j][l]=clip(value,-512,511)
        for v in active:
            for j in acts:v[j][2]=0 if j==k else min(v[j][2]+1,63)
        q[a]=clip(q[a]+nearest(128*(x+y)-q[a],12),-4096,4096)
        for j in acts:age[j]=0 if j==a else min(age[j]+1,255)
        offset[a]=x
        if t%64==0:states.update(pack(q,age,offset,h,mem))
    return digest.hexdigest(),states.hexdigest()
def one(i):
    return [(i,k,hashlib.sha256(tape).hexdigest(),*replay(tape)) for k,tape in tapes(i)]
def main(src,out,jobs):
    with gzip.open(src/'trace.csv.gz','rt') as f:
        ref={(int(v['seed']),v['world']):(v['tape'],v['journal'],v['states']) for v in csv.DictReader(f) if v['mode']=='trial_by_first'}
    check=[]
    with ProcessPoolExecutor(jobs) as p:
        for j,rows in enumerate(p.map(one,DEV),1):
            for i,k,th,jh,sh in rows:
                need(ref.pop((i,k))==(th,jh,sh),f'independent {i} {k}')
                check.append(dict(seed=i,world=k,tape=th,journal=jh,states=sh))
            if j%4==0:print(j,flush=True)
    need(not ref and len(check)==416,'coverage')
    save(out,check)
if __name__=='__main__':
    q=argparse.ArgumentParser()
    q.add_argument('data',type=Path);q.add_argument('out',type=Path);q.add_argument('--workers',type=int,default=4)
    o=q.parse_args();main(o.data,o.out,o.workers)
