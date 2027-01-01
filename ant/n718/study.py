"""Independent free calibration, plus interventions replaying logged decisions."""
from .old import *
C=sim.C
WORLDS=('live','gap4','gap16','reset','null4','null16','off','off_fixed','weak','storm','dear','lamp')
MAIN=('live','gap4','gap16')
VARIANTS={'probe':(6,0),'coin':(6,1),'opposite':(6,2),'unprotected':(6,3),'short':(2,0),'more':(12,0),'symmetric':(6,5),'s_coin':(6,6)}
def build(tmp):
    lib=Path(tmp)/'probe.so'
    subprocess.run([shutil.which('g++') or 'clang++','-std=c++17','-O3','-shared','-fPIC',str(HOME/'probe.cpp'),'-o',str(lib)],check=True)
    return str(lib)
def load(path):
    lib=sim.load(path)
    lib.prefix718.argtypes=[C.c_void_p,C.c_int,C.c_int,C.c_void_p,C.c_void_p]
    lib.prefix718.restype=C.c_int
    return lib
def prefix(lib,x,limit=6,mode=0,mask=None):
    out=np.zeros((WARM,8),'u1')
    require(x.flags.c_contiguous and x.dtype==np.uint8 and x.shape==(T,64),'wire')
    require(mask is None or mask.shape==(T,) and mask.dtype==np.uint8 and mask.flags.c_contiguous and mask.max()<=2,'orders')
    require(lib.prefix718(x.ctypes.data,limit,mode,None if mask is None else mask.ctypes.data,out.ctypes.data)==0,'prefix controller')
    return out
def validate_prefix(a,x,limit,mode):
    n=[0,0];mag=[0,0];past=[0]*16
    for t,(base,b,armed,paid,loss,u,v,learned) in enumerate(a.tolist()):
        if t%256==0:c=[0,0,0]
        move=base
        if n[0] and n[1]:
            gain=mag[1]/n[1]-mag[0]/n[0]
            if gain:move=int(gain>0)
        elif sum(n):move=n.index(0)
        signalled=t%256>=16 and ((mode==3 or mode>=5) or not past[-1]) and any(past[-d] and c[j]<limit for j,d in enumerate((4,16,1) if mode>=5 else (4,16)))
        expect=base if not signalled or mode==4 else (int(x[t,12]) if mode in (1,6,8) else move^(mode==2))
        require((move,expect,c[:2],signalled)==(learned,b,[u,v],armed),'policy replay')
        n[b]+=1;mag[b]+=abs(16-loss)
        if (loss!=16 or mode>=7) and t%256>=16:
            c[0]+=past[-4];c[1]+=past[-16];c[2]+=past[-1]
        past.append(paid)
def shuffled(i,a,protect=True):
    # Offline reference. Same opportunities, including protection of previous purchase.
    base,act,_,paid=a[:,:4].T
    changed=base^act
    keep=np.arange(WARM)%256>=16
    if protect:keep&=np.roll(paid,1)==0
    require(not changed[~keep].any(),'protected steps')
    g=np.random.Generator(np.random.PCG64(np.random.SeedSequence([i,718,571])))
    result=base.copy()
    for start in range(0,WARM,64):
        block=np.arange(start,start+64)
        for token in (0,1):
            idx=block[keep[block]&(base[block]==token)]
            result[idx]^=g.permutation(changed[idx])
            require(int((result[idx]!=base[idx]).sum())==int(changed[idx].sum()),'edit count')
    require(np.array_equal(act.reshape(-1,64).sum(1),result.reshape(-1,64).sum(1)),'motor count')
    return result
def fix(paid):
    mask=np.full(T,2,'u1');mask[:WARM]=paid
    return mask
def assign(x,acts):
    xx=x.copy();xx[:WARM,12]=acts
    return xx
def plans(i,w,x,lib):
    # First run the autonomous policy through episode 511. No suffix outcomes enter infer.
    z=sim.run(lib,x,1,'credit')[0]
    h=exp.infer(x,z)[0][0]
    p=pair_estimate(x,z)[0]
    yield 'find',x,h,None,0,None
    yield 'pairs',x,p,None,0,None
    if w in MAIN:
        yield 'known',x,sim.delay(w),None,0,None
        for key,mask in [('open',None),('matched',fix(z[:WARM,4]))]:
            tmp=sim.run(lib,x,1,'credit',mask,motor_end=WARM)[0]
            yield key,x,exp.infer(x,tmp)[0][0],mask,WARM,None
        for tag,mode in [('fixed',0),('fixed_coin',1),('s_fixed',5),('s_fixed_coin',6),('budget',7),('budget_coin',8)]:
            mask=fix(z[:WARM,4])
            q=2 if mode>=7 else 6
            a=prefix(lib,x,q,mode,mask)
            validate_prefix(a,x,q,mode)
            partial=np.zeros((WARM,5),'u1');partial[:,4]=a[:,3];partial[:,2]=a[:,4]
            yield tag,assign(x,a[:,1]),exp.infer(x,partial)[0][0],mask,WARM,a
            if tag in ('fixed','s_fixed'):
                alt=assign(x,shuffled(i,a,tag=='fixed'))
                tmp=sim.run(lib,alt,1,'credit',mask,motor_end=WARM)[0]
                yield tag+'_shuffle',alt,exp.infer(x,tmp)[0][0],mask,WARM,None
    for name,(limit,mode) in VARIANTS.items():
        if name not in ('probe','symmetric','unprotected') and w not in MAIN:continue
        a=prefix(lib,x,limit,mode)
        validate_prefix(a,x,limit,mode)
        xx=assign(x,a[:,1])
        # Use only paid frames and realized selected movement outcomes.
        partial=np.zeros((WARM,5),'u1');partial[:,4]=a[:,3];partial[:,2]=a[:,4]
        (h,_),(roll,_)=exp.infer(x,partial)
        yield name,xx,h,None,WARM,a
        if name in ('probe','symmetric'):
            pre='s_' if name=='symmetric' else ''
            yield pre+'probe_pairs',xx,pair_estimate(x,partial)[0],None,WARM,a
            if w in MAIN:
                yield pre+'rolled',xx,roll,None,WARM,a
                mask=fix(a[:,3])
                alt=assign(x,shuffled(i,a,name=='probe'))
                tmp=sim.run(lib,alt,1,'credit',mask,motor_end=WARM)[0]
                yield pre+'shuffle',alt,exp.infer(x,tmp)[0][0],mask,WARM,None
SHUFFLES={'shuffle':'probe','fixed_shuffle':'fixed','s_shuffle':'symmetric','s_fixed_shuffle':'s_fixed'}
MASKS=['fixed','fixed_coin','fixed_shuffle','matched','s_fixed','s_fixed_coin','s_fixed_shuffle','budget','budget_coin']
ALIASES={'pairs':'find','known':'find','probe_pairs':'probe','rolled':'probe','s_probe_pairs':'symmetric','s_rolled':'symmetric'}
def modes(w):
    if w in MAIN:
        return ['find','pairs','known','open','matched','fixed','fixed_shuffle','fixed_coin',
                's_fixed','s_fixed_shuffle','s_fixed_coin','budget','budget_coin',
                'probe','probe_pairs','rolled','shuffle','coin','opposite','unprotected','short','more',
                'symmetric','s_probe_pairs','s_rolled','s_shuffle','s_coin']
    return ['find','pairs','probe','probe_pairs','unprotected','symmetric','s_probe_pairs']
def bits(a):return np.packbits(a).tobytes().hex()
def unpack(s):return np.unpackbits(np.frombuffer(bytes.fromhex(s),'u1'))
def worker(job):
    i,path=job;lib=load(path);out=[];traces=[]
    for w in WORLDS:
        x=make(i,w);d=sim.delay(w);tape=sha(x);keys=[];cache={}
        for m,xx,h,mask,end,a in plans(i,w,x,lib):
            keys.append(m)
            z,images=sim.run(lib,xx,h,'credit',mask,restart=WARM,motor_end=end)
            exp.validate(x,z,h,mask,WARM)
            if a is not None:
                require(np.array_equal(a[:,[1,3,4]],z[:WARM,[0,4,2]]),'on-policy replay')
            if end:require(np.array_equal(xx[:WARM,12],z[:WARM,0]),'motor')
            if m in ('probe','find','fixed','symmetric','s_fixed'):
                z2,j2=sim.run(lib,xx,h,'credit',mask,restart=WARM,motor_end=end,restore=0)
                require(np.array_equal(z2,z) and np.array_equal(images,j2),'restored')
                cache[m]=z
            if m in MASKS:
                require(np.array_equal(z[:WARM,4],cache['find'][:WARM,4]),'original schedule')
            if m in SHUFFLES:
                parent=cache[SHUFFLES[m]]
                require(np.array_equal(z[:WARM,4],parent[:WARM,4]),'fees')
                require(np.array_equal(z[:WARM,0].reshape(-1,64).sum(1),parent[:WARM,0].reshape(-1,64).sum(1)),'commands')
            if m in ALIASES:
                require(np.array_equal(z[:WARM],cache[ALIASES[m]][:WARM]),'history')
            if m=='budget':days=a[:,2].copy()
            if m=='budget_coin':require(np.array_equal(a[:,2],days),'same moments')
            (orig,s),(roll,rs)=exp.infer(x,z)
            hp,ps=pair_estimate(x,z)
            require(h==({'known':d,'pairs':hp,'probe_pairs':hp,'rolled':roll,'s_rolled':roll,'s_probe_pairs':hp}.get(m,orig)),'estimate')
            c1,c2=measured(z,d)
            out.append(dict(seed=i,world=w,mode=m,d=d,choice=h,hit=int(d==h),both=int(min(c1,c2)>0),n1=c1,n2=c2,
                       s1=s[0],s4=s[1],s16=s[2],pair=hp,rolled=roll,
                       opportunities=int(a[:,2].sum()) if a is not None else -1,
                       edits=int((a[:,0]!=a[:,1]).sum()) if a is not None else -1,
                       informative=int(((z[:WARM,2]!=16)&(a[:,2]==1)).sum()) if a is not None else -1,
                       **phase_totals(z),fees8=int(z[:,3].sum()),revealed=int((z[:WARM,2]!=16).sum())))
            traces.append(dict(seed=i,world=w,mode=m,tape=tape,journal=sha(z),states=sha(images),
                   orders=bits(z[:,4]),actions=bits(z[:,0]),controller=sha(a) if a is not None else '',
                   proposed=bits(a[:,0]) if a is not None else '',armed=bits(a[:,2]) if a is not None else ''))
        require(keys==modes(w),'coverage')
    return out,traces
def generate(dest,ids,workers):
    dest.mkdir(exist_ok=False,parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        path=build(tmp)
        with ProcessPoolExecutor(workers) as pool:
            blocks=list(pool.map(worker,[(i,path) for i in ids]))
    write(dest/'rows.csv',[row for rows,_ in blocks for row in rows])
    with (dest/'traces.csv.gz').open('xb') as f,gzip.GzipFile(fileobj=f,filename='',mode='wb',mtime=0,compresslevel=6) as z,io.TextIOWrapper(z,'ascii',newline='') as t:
        writer=csv.DictWriter(t,fieldnames=list(blocks[0][1][0]),lineterminator='\n')
        writer.writeheader()
        for _,rr in blocks:writer.writerows(rr)
    print('generated',len(ids),'networks,',sum(len(a) for a,b in blocks),'trajectories')
