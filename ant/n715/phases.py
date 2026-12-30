"""Factor the history before repair into operation and downtime. Diagnostics only."""
from .quiet import *
from .effects import est,boot
from itertools import product
def worker(arg,*,ids=DEV):
    i,libname=arg;lib=library(libname)
    lib.quiet715.argtypes=(c.c_char_p,c.c_int,c.c_char_p,c.c_int,c.c_void_p,c.c_void_p)
    k,_,l=times(i);out=[]
    for w,tape in worlds(i,ids=ids):
        if w not in ('repair','storm_repair'):continue
        for a,b,c0 in product((0,1),repeat=3):
            plan=bytes([a])*k+bytes([b])*(l-k)+bytes([c0])*(N-l)
            raw=c.create_string_buffer(N*STR);img=c.create_string_buffer(SIZE*32)
            need(lib.quiet715(tape,14,plan,-1,raw,img)==0,'assigned')
            z=numbers(raw.raw)
            current=totals(z[l:l+128])
            cost=totals(z[k:l])
            out.append(dict(seed=i,world=w,start=k,repair=l,before=a,during=b,after=c0,loss8=current['cost'],
                       first=current['first'],off8=cost['fee1']+cost['fee2'],journal=sha(raw.raw),states=sha(img.raw)))
    return out
def main(data,out,jobs):
    with tempfile.TemporaryDirectory() as td,ProcessPoolExecutor(jobs) as pool:
        so=compile_lib(td)
        records=[r for b in pool.map(worker,[(i,so) for i in DEV]) for r in b]
    g={};checks={(int(r['seed']),r['world'],int(r['pre']),int(r['post'])):r for r in reader(data/'switch.csv') if int(r['n'])==128}
    for r in records:
        i,w,a,b,j=[r[k] for k in ('seed','world','before','during','after')]
        if a==b:
            need(r['journal']==checks[i,w,a,j]['journal'] and r['states']==checks[i,w,a,j]['states'],'prefix replay')
        g[i,w,a,b,j]=r['loss8']/1024
    res=[];q=boot()
    for name in ('repair','storm_repair'):
        for post in range(2):
            def vals(a,b):return np.array([g[i,name,a,b,post] for i in DEV])
            a,b,c0,v=vals(0,0),vals(1,0),vals(0,1),vals(1,1)
            for key,vs in [('neither',a),('initial',b),('downtime',c0),('both',v),
                       ('initial_avg',(b-a+v-c0)/2),('downtime_avg',(c0-a+v-b)/2),('interaction',v-b-c0+a)]:
                res.append(dict(world=name,post=post,component=key,**est(vs,q)))
    save(data/'phases.csv',records);save(out/'phases.csv',res)
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('data',type=Path);ap.add_argument('out',type=Path)
    ap.add_argument('--workers',type=int,default=4);v=ap.parse_args();main(v.data,v.out,v.workers)
