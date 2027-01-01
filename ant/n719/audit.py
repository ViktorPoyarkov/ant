"""Replay on the published N7.18 cohort only. No N7.19 confirmation IDs."""
from pathlib import Path
from ant.n718 import study as st
ROOT=Path(__file__).resolve().parent
from ant.n718.study import sim,exp,DEV,np,C,sha,make,write,require,records,T,WARM,Path,ProcessPoolExecutor,hashlib,tempfile,shutil,subprocess,math,csv,argparse,json,random,gzip,io
OLD=range(979931000,979931256)
def calibrate(lib,x):
    a=st.prefix(lib,x,6,5)
    z=np.zeros((WARM,5),'u1');z[:,4]=a[:,3];z[:,2]=a[:,4]
    (h,_),_=exp.infer(x,z)
    return st.assign(x,a[:,1]),h,a
def one(item):
    i,path=item;lib=st.load(path)
    x,h,a=calibrate(lib,make(i,'off'))
    rows=[];saved={}
    for label in ('symmetric','no_age','no_variation','no_variation_no_age','sham','never'):
        xx=x.copy();mask=None;rule='credit'
        if label.endswith('no_age'):rule=(0,0,12,WARM,0)
        if label.startswith('no_variation'):xx[WARM:,1]=2
        if label=='sham':xx[WARM:,16:32]=xx[WARM:,48:64]
        if label=='never':
            mask=np.zeros(T,'u1');mask[:WARM]=2
        z,s=sim.run(lib,xx,h,rule,mask,restart=WARM,motor_end=WARM)
        require(np.array_equal(z[:WARM,[0,4,2]],a[:,[1,3,4]]),'calibration')
        require(np.array_equal(saved.setdefault('prefix',z[:WARM]),z[:WARM]),'shared history')
        if label in ('symmetric','no_age','sham','never'):
            require(np.array_equal(saved.setdefault('physical',z[:,2]),z[:,2]),'ineffective action')
        if label in ('symmetric','sham'):
            require(np.array_equal(saved.setdefault('orders',z[:,4]),z[:,4]),'sham')
        rows.append(dict(seed=i,mode=label,lag=h,early=int(z[:WARM,4].sum()),later=int(z[WARM:,4].sum()),
            late=int(z[-256:,4].sum()),fee8=int(z[:,3].sum()),loss8=int(z[:,9].sum()),tape=sha(xx),log=sha(z),states=sha(s)))
    return rows
def audit(dest,workers):
    dest.mkdir(parents=True,exist_ok=False)
    with tempfile.TemporaryDirectory() as tmp:
        path=st.build(tmp)
        with ProcessPoolExecutor(workers) as pool:
            rows=[r for block in pool.map(one,[(i,path) for i in OLD]) for r in block]
    out=[]
    for m in dict.fromkeys(r['mode'] for r in rows):
        a=[r for r in rows if r['mode']==m]
        def mean(k):return sum(r[k] for r in a)/len(a)
        out.append(dict(mode=m,n=len(a),correct=sum(r['lag']==1 for r in a),warm_buy=mean('early')/WARM,
              test_buy=mean('later')/(T-WARM),end_buy=mean('late')/256,fee=mean('fee8')/T/8,loss=mean('loss8')/8/T,
              silent_end=sum(r['late']==0 for r in a)))
    require(round(out[0]['fee'],5)==.03625,'Published K8')
    write(dest/'rows.csv',rows);write(dest/'summary.csv',out)
    print('N7.18 audit',len(rows),'trajectories')
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('dest',type=Path);p.add_argument('--workers',type=int,default=5)
    a=p.parse_args();audit(a.dest,a.workers)
