"""Additive split of realized trial minus half. Probes only on actual trial histories."""
import argparse, tempfile
from concurrent.futures import ProcessPoolExecutor
import ctypes as c
import numpy as np
from lab import (need,NAMES,DEV,tapes,library,compile_engine,MODES,STEPS,
                 N,LOG,SIZE,Path,save)
from run import PRIMARY,digest
from analyse import rows,group,collapse,resample,estimate
def one(arg):
    i,path,ref=arg
    lib=library(path)
    lib.monitor.argtypes=(*lib.simulate.argtypes,c.c_void_p);lib.monitor.restype=c.c_int
    out=[]
    for name,tape in tapes(i):
        obs=c.create_string_buffer(2*N)
        log=c.create_string_buffer(LOG.size*N);snaps=c.create_string_buffer(SIZE*32)
        vals={}
        for m in (PRIMARY,'half'):
            rc=lib.monitor(tape,MODES[m],bytes(N),-1,0,log,snaps,obs)
            need(rc==0 and ref[name,m]==(digest(tape),digest(log.raw),digest(snaps.raw)),'probe changed trajectory')
            z=np.frombuffer(log.raw,dtype='u1').reshape(N,28).astype(np.int64)
            r=np.frombuffer(obs.raw,dtype='u1').reshape(N,2).astype(np.int64)
            vals[m]=z,r
        z,r=vals[PRIMARY];qh,rh=vals['half']
        need(np.all(rh[:,0]==qh[:,1]) and np.all(rh[:,1]==qh[:,3]),'observer')
        x=z[:,2]-16;u=z[:,12]-16;v=z[:,13]-16
        sign=np.sign(z[:,7]-128)
        select=lambda weight:8*(16-x)-(8-weight)*u-weight*v
        L=8*(48-z[:,2]-z[:,3]);H=8*(48-qh[:,2]-qh[:,3])
        alt=8*(48-z[:,2]-r[:,1])
        expect=select(4+3*sign)
        hard=select(4+4*sign)
        other=(r[:,0]!=z[:,4])&(r[:,0]!=z[:,5])
        need(np.all((z[:,4]!=z[:,5])|(~other)),'consensus')
        for tag,(start,end) in STEPS.items():
            sm=lambda a:int(a[start:end].sum())
            out.append(dict(seed=i,world=name,window=tag,n=end-start,trial64=sm(L),avg64=sm(H),
                avg_here64=sm(alt),expect64=sm(expect),greedy64=sm(hard),third=sm(other),
                third_delta64=sm((hard-alt)*other)))
    return out
def aggregate(records):
    g={}
    for x in records:
        n=x['n'];u=64*n
        v=[x[k] for k in ('trial64','expect64','greedy64','avg_here64','avg64')]
        items=dict(total=(v[0]-v[4])/u,draw=(v[0]-v[1])/u,explore=(v[1]-v[2])/u,
           greedy=(v[2]-v[3])/u,history=(v[3]-v[4])/u,third=x['third']/n,third_part=x['third_delta64']/u)
        need(sum(list(items.values())[1:5])==items['total'],'additivity')
        g[x['seed'],x['world'],x['window']]=items
    take=resample(DEV);out=[]
    for w in (*NAMES,'tariffs','changes','six'):
        for t in STEPS:
            p=[collapse([g[i,n,t] for n in group(w)]) for i in DEV]
            for key in p[0]:
                out.append(dict(world=w,window=t,term=key,**estimate([r[key] for r in p],take)))
    return out
def main(data,out,jobs):
    ref={i:{} for i in DEV}
    for z in rows(data/'trace.csv.gz'):
        if z['mode'] in (PRIMARY,'half'):ref[int(z['seed'])][z['world'],z['mode']]=(z['tape'],z['journal'],z['states'])
    with tempfile.TemporaryDirectory() as td,ProcessPoolExecutor(jobs) as pool:
        so=compile_engine(td)
        records=[x for r in pool.map(one,[(i,so,ref[i]) for i in DEV]) for x in r]
    save(out/'decomposition_raw.csv',records);save(out/'decomposition.csv',aggregate(records))
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('data',type=Path);ap.add_argument('out',type=Path)
    ap.add_argument('--workers',type=int,default=4);a=ap.parse_args();main(a.data,a.out,a.workers)
