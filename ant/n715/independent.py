"""Replay rise and quiet via the prior Python learner. No calls to the new C++ policy."""
from .quiet import *
def rounded(x,d):return ((-1 if x<0 else 1)*((abs(x)+d//2)//d))
def replay(tape,mode):
    need(mode in ('rise','quiet','free_only'),'candidate')
    net=p.empty();slow=fast=0;digest=hashlib.sha256();choices=bytearray()
    for t in range(N):
        e=tape[57*t:57*(t+1)];n=e[3];keys=e[4:4+n]
        first=p.choose(net,p.ROOT,n,e[40:40+n],12)
        obs=p.context(first,e[8:24] if keys[first]==w.S else e[24:40])
        order=e[44:44+n]
        greedy=a.choose_later(net,obs,n,order,0);aged=a.choose_later(net,obs,n,order,2)
        allow=(slow<512 if mode=='quiet' else fast>=slow+8)
        if mode=='free_only':allow=slow<512 or a.offset(net)[aged]>=0
        b=aged if allow else greedy
        choices.append(first+4*b+16*greedy+64*aged)
        votes=[p.TABLE.unpack_from(cell,12*idx)[2*b]+a.offset(net)[b] for cell,idx in zip(net,obs) if idx>=0]
        expectation=rounded(sum(votes),len(votes) or 1)
        x=-e[49+first]
        env=0 if e[2] and w.B in (keys[first],keys[b]) else 8-16*e[0]
        if e[1]==128:env//=2
        if e[1] in (129,130):env+=-6 if e[1]==129 else 6
        y=env-e[53+b]
        err=abs(128*y-expectation)
        if mode=='rise':
            signal=min(255,rounded(err,16))
            fast+=rounded(signal-fast,4);slow+=rounded(signal-slow,32)
            image=bytes([fast,slow])
        else:
            slow+=rounded(err-slow,32);image=slow.to_bytes(2,'little')
        a.update(net,n,first,obs,b,x,y,a.MAIN)
        offset=list(a.offset(net));offset[first]=64*x
        patch=a.BASIS.pack(*offset)+image
        for cell in net:cell[108:118]=patch
        if t%64==63:
            state=p.image(net);digest.update(state);net=p.restore(state)
            if mode=='rise':fast,slow=net[0][116:118]
            else:slow=int.from_bytes(net[0][116:118],'little')
    return choices.hex(),digest.hexdigest()
def test_one(arg,*,ids=DEV):
    i,ref=arg;out=[]
    for name,tape in worlds(i,ids=ids):
        for m in ('rise','quiet'):
            if m=='rise' and name not in WORLDS:continue
            x,states=replay(tape,m)
            need((sha(tape),x,states)==ref[name,m],(i,name,m))
            out.append(dict(seed=i,world=name,mode=m,tape=sha(tape),choices=sha(bytes.fromhex(x)),states=states))
    return out
def main(data,out,jobs):
    refs={i:{} for i in DEV}
    for file,arm in [('trace.csv.gz','rise'),('quiet_trace.csv.gz','quiet')]:
        for r in reader(data/file):
            if r['mode']==arm:refs[int(r['seed'])][r['world'],arm]=(r['tape'],r['choices'],r['states'])
    allrows=[]
    with ProcessPoolExecutor(jobs) as pool:
        for j,rows in enumerate(pool.map(test_one,[(i,refs[i]) for i in DEV]),1):
            allrows.extend(rows)
            if j%4==0:print(j,flush=True)
    need(len(allrows)==1248,'coverage')
    save(out/'independent.csv',allrows)
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('data',type=Path);ap.add_argument('out',type=Path)
    ap.add_argument('--workers',type=int,default=4);g=ap.parse_args();main(g.data,g.out,g.workers)
