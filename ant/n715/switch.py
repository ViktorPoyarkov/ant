"""Factorial replay. Change use of a cost veto before and/or after a hidden repair."""
from .quiet import *
from .effects import est,boot
RESTORES=('repair','wake','storm_repair')
def intervene(lib,tape,t0,pre,post):
    schedule=bytes([pre])*t0+bytes([post])*(N-t0)
    # The API is identical to the other policies. Mode 14 is observer-only.
    log=c.create_string_buffer(N*STR);images=c.create_string_buffer(SIZE*32)
    lib.quiet715.argtypes=(c.c_char_p,c.c_int,c.c_char_p,c.c_int,c.c_void_p,c.c_void_p)
    rc=lib.quiet715(tape,14,schedule,-1,log,images)
    need(rc==0,'assignment')
    return log.raw,images.raw
def worker(args,*,ids=DEV):
    i,path,refs=args;lib=library(path);out=[]
    for name,tape in worlds(i,ids=ids):
        if name not in RESTORES:continue
        t0=times(i)[1 if name=='wake' else 2]
        for pre in (0,1):
            for post in (0,1):
                raw,states=intervene(lib,tape,t0,pre,post)
                if not post:before=raw[:t0*STR]
                else:need(before==raw[:t0*STR],'matched prefix')
                z=numbers(raw)
                if pre==post:
                    u=(z[:,0]+4*z[:,1]+16*z[:,4]+64*z[:,5]).astype('u1').tobytes().hex()
                    ref=refs[name,('static50','free_only')[pre]]
                    need(u==ref[0] and (not pre or sha(states)==ref[1]),'endpoints')
                for k in (32,128,256):
                    q=totals(z[t0:t0+k])
                    out.append(dict(seed=i,world=name,pre=pre,post=post,until=t0,n=k,loss8=q['cost'],
                      signal=q['first'],fee8=q['fee1']+q['fee2'],trials=q['tried'],states=sha(states),journal=sha(raw)))
    return out
def reduce(rows,out):
    g={(r['seed'],r['world'],r['n'],r['pre'],r['post']):r for r in rows};res=[];take=boot()
    for name in RESTORES:
        for n in (32,128,256):
            def vals(pre,post):
                return np.array([g[i,name,n,pre,post]['loss8']/(8*n) for i in DEV])
            a,b,c,d=vals(0,0),vals(1,0),vals(0,1),vals(1,1)
            for k,v in [('base',a),('pre',b),('post',c),('both',d),('both_minus_base',d-a),
                        ('pre_minus_base',b-a),('both_minus_pre',d-b),('post_minus_base',c-a),
                        ('both_minus_post',d-c),('interaction',d-b-c+a)]:
                res.append(dict(world=name,n=n,measure=k,**est(v,take)))
    save(out/'switch.csv',res)
def main(data,out,jobs):
    ref={i:{} for i in DEV}
    for r in reader(data/'quiet_trace.csv.gz'):
        if r['world'] in RESTORES and r['mode'] in ('static50','free_only'):
            ref[int(r['seed'])][r['world'],r['mode']]=(r['choices'],r['states'])
    with tempfile.TemporaryDirectory() as td,ProcessPoolExecutor(jobs) as pool:
        path=compile_lib(td)
        rows=[r for batch in pool.map(worker,[(i,path,ref[i]) for i in DEV]) for r in batch]
    save(data/'switch.csv',rows);reduce(rows,out)
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('data',type=Path);a.add_argument('out',type=Path);a.add_argument('--workers',type=int,default=4)
    v=a.parse_args();main(v.data,v.out,v.workers)
