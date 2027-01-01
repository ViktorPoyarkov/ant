"""N7.19 study. Observer checks matched prefixes, interventions and restoration."""
from .model import *
CORE=('symmetric','link','hist','contrast','pooled','pace','no_age','never','scramble','halt','link4','link32','backoff','union')
EXTRA=('spread','blind','fast','slow','stop')
DYNAMIC=('hidden','repair','broken','cycle')
BASELINE={'hidden':'off','repair':'off','broken':'live','cycle':'live'}
def modes(w):
    if w=='echo':return ['link','never']
    return list(CORE)+list(EXTRA)+(['tickets','short_shuffle','donor'] if w in DYNAMIC else [])
def budget(i,orders,span):
    q=orders.copy()
    for start in range(0,N,span):
        sim.generator(i,71980+span*10+start).shuffle(q[start:start+span])
    require(np.array_equal(orders.reshape(-1,span).sum(1),q.reshape(-1,span).sum(1)),'budget')
    return q
def valid(x,h,z,o,mode,mask):
    act=z[:,0];cost=z[:,2];pay=z[:,4];xx=x[WARM:]
    require(np.array_equal(pay,(z[:,6]%2==xx[:,5]).astype('u1')),'receipt')
    require(np.array_equal(z[:,3],pay*xx[:,3])and np.array_equal(z[:,9],cost+z[:,3]),'fees')
    if mode=='never':require(not pay.any(),'no orders')
    elif mask is not None:require(np.array_equal(pay,mask),'mask')
    else:require(np.array_equal(pay,z[:,5]*(1-o[:,2])),'veto cannot force purchases')
    block=xx[:,1];base=8-16*xx[:,0].astype('i4')
    same=act==xx[:,6]
    y=np.select([(block==2)|((block==1)&same),(block==3)&same],[0,-base],default=base)+xx[:,2]-8
    require(np.array_equal(16-y,cost),'observed physical cost')
    require((z[:h,7]==255).all() and np.array_equal(z[h:,7],z[:-h,6]) and np.array_equal(z[h:,8],z[:-h,3]),'lag')
    require(np.array_equal(o[:,0],(o[:,4]==12)&(o[:,5]==12)) and np.all(o[:,2]<=o[:,1]),'evidence state')
def bits(z):return np.packbits(z).tobytes().hex()
def unbits(s):return np.unpackbits(np.frombuffer(bytes.fromhex(s),'u1'))
def summarise(i,w,m,h,z,o):
    data=[]
    for window,(start,end) in windows(i,w).items():
        u=z[start:end];v=o[max(0,start-WARM):end-WARM]
        data.append(dict(seed=i,world=w,mode=m,window=window,start=start,n=len(u),h=h,loss8=int(u[:,9].sum()),
            physical8=int(u[:,2].sum()),fee8=int(u[:,3].sum()),orders=int(u[:,4].sum()),
            ready=int(v[:,0].sum()),low=int(v[:,1].sum()),veto=int(v[:,2].sum()),observed=len(v)))
    return data
ALL=WORLDS+['echo']
def worker(job):
    i,path=job;lib=load(path)
    data=[];traces=[];source={};mirror=None
    for w in ALL:
        if w!='echo':
            x,h,pre,sn,ctrl=setup(i,w,lib)
        else:
            # Diagnostic simulator frozen to the realized outcomes of mirror.link.
            # It cannot respond to any alternative movement.
            x=world(i,'mirror');x[WARM:,1]=0;x[WARM:,0]=(mirror[0][:,2]>16)
            h,pre,sn,ctrl=mirror[3:]
        tx=sha(x);pc=sha(ctrl);pj=sha(pre);ps=sha(sn)
        old=None
        for m in modes(w):
            mask=None;arm=m
            if m in ('tickets','short_shuffle','donor'):
                arm='symmetric'
                mask=source[BASELINE[w]][0][:,4] if m=='donor' else budget(i,link[:,4],128 if m=='short_shuffle' else N)
            z,o,ss=execute(lib,x,h,arm,mask)
            valid(x,h,z,o,m,mask)
            if m=='link':
                link=z
                other=execute(lib,x,h,arm,restore=0)
                require(all(np.array_equal(a,b) for a,b in zip((z,o,ss),other)),'restore')
                if w in ('live','off'):source[w]=(z,o,ss)
                if w=='mirror':mirror=z,o,ss,h,pre,sn,ctrl
                if w=='echo':require(all(np.array_equal(a,b) for a,b in zip((z,o,ss),mirror[:3])),'behavioral twin')
                if w in DYNAMIC:
                    t,a,b=dates(i);k=(a if w=='cycle' else t)-WARM
                    base=source[BASELINE[w]]
                    require(np.array_equal(z[:k],base[0][:k]) and np.array_equal(o[:k],base[1][:k]) and np.array_equal(ss[:k//64],base[2][:k//64]),'matched prefix')
            if w in ('off','off_fixed','off_fake','masked','echo'):
                if old is None:old=z[:,2].copy()
                require(np.array_equal(z[:,2],old),'no physical control')
            full=np.concatenate((pre,z))
            data.extend(summarise(i,w,m,h,full,o))
            traces.append(dict(seed=i,world=w,mode=m,h=h,tape=tx,calibration=pc,prefix=pj,prefix_states=ps,
               journal=sha(z),decision=sha(o),states=sha(ss),orders=bits(full[:,4]),actions=bits(full[:,0]),
               ready=bits(o[:,0]),low=bits(o[:,1]),veto=bits(o[:,2])))
    return data,traces
def output(path,blocks,idx):
    with path.open('xb') as f,gzip.GzipFile(fileobj=f,filename='',mode='wb',mtime=0,compresslevel=5) as g,io.TextIOWrapper(g,'ascii',newline='') as t:
        writer=csv.DictWriter(t,fieldnames=list(blocks[0][idx][0]),lineterminator='\n')
        writer.writeheader()
        for batch in blocks:writer.writerows(batch[idx])
def generate(dest,ids,workers):
    dest.mkdir(exist_ok=False,parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        path=build(tmp)
        with ProcessPoolExecutor(workers) as pool:
            blocks=list(pool.map(worker,[(i,path) for i in ids]))
    output(dest/'windows.csv.gz',blocks,0);output(dest/'traces.csv.gz',blocks,1)
    print('Generated',len(ids),'networks,',sum(len(b) for a,b in blocks),'trajectories,',sum(len(a) for a,b in blocks),'windows',flush=True)
