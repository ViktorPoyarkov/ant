"""N7.15 fixed development split. New tariffs and switch dates are hidden from the controller."""
import csv,gzip,io,random,argparse
from contextlib import ExitStack
from concurrent.futures import ProcessPoolExecutor
from .worlds import *
NEW=('wake','sleep','repair','prices','wiring')
WORLDS=(*OLD,*NEW)
MODES=('static50','greedy','unit','rise','fall','shuffle','level','ticket','lottery','early','quarter','parts','no_transfer','no_first')
FORKS=('static50','unit','rise','ticket','greedy')
def times(i):
    rng=w.stream(i,'715-boundaries')
    return (rng.randint(273,520),rng.randint(752,1000),rng.randint(1249,1520))
def tapes(i,*,ids=DEV):
    need(i in ids,'network outside the chosen roster')
    for name,tape in wires(i,OLD,ids=ids):
        if name=='stable':stable=tape
        if name=='motor':motor=tape
        if name=='cross':cross=tape
        if name=='off':off=tape
        if name=='remap':remap=tape
        if name=='swap':swap=tape
        yield name,tape
    k,j,l=times(i)
    def splice(*arr):
        edges=(0,k,j,l,N)
        return b''.join(a[57*edges[t]:57*edges[t+1]] for t,a in enumerate(arr))
    # Reassign original roles and both tariffs without touching any messages or coins.
    def relabel(mut):
        alt=bytearray(stable)
        for col in [*range(4,8),*range(49,57)]:
            alt[col::57]=bytes([mut[1024*57+col]])*N
        return bytes(alt)
    yield 'wake',splice(off,off,stable,stable)
    yield 'sleep',splice(stable,stable,off,off)
    yield 'repair',splice(stable,off,off,stable)
    yield 'prices',splice(stable,motor,cross,stable)
    yield 'wiring',splice(stable,relabel(swap),relabel(remap),stable)
def split_windows(i,name):
    z={'full':(0,N),'start':(0,256),'end':(1792,2048)}
    k,j,l=times(i)
    if name in ('wake','sleep'):steps=(j,)
    elif name=='repair':steps=(k,l);z['disabled']=(k,l)
    elif name in ('prices','wiring'):steps=(k,j,l)
    elif name in ('swap','remap','weak','shift','return','reverse'):steps=(1024,)
    else:steps=()
    for t,b in enumerate(steps,1):
        z[f'before{t}']=(b-128,b);z[f'after{t}']=(b,b+128)
    return z
def simulate_new(lib,tape,m,plan=None,fork=-1):
    need(m in MODES and len(tape)==N*57 and fork in (-1,0,3),'input')
    if plan is None:need(m!='shuffle','plan needed');plan=bytes(N)
    need(len(plan)==N and max(plan)<=1,'invalid plan')
    lib.run715.argtypes=(c.c_char_p,c.c_int,c.c_char_p,c.c_int,c.c_void_p,c.c_void_p)
    lib.run715.restype=c.c_int
    log=c.create_string_buffer(N*STR);s=c.create_string_buffer(SIZE*32)
    t=lib.run715(tape,MODES.index(m),plan,fork,log,s)
    return log.raw,s.raw,t
def shuffle(i,name,raw):
    flags=list(raw[7::STR]);random.Random(f'ANT715/shuffle/{i}/{name}').shuffle(flags)
    return bytes(flags)
def metrics(raw):
    z=numbers(raw);q=summarize(z)
    q.update(permit=z[:,7],alarm=z[:,19],error=np.abs((z[:,3]-16)*128-(z[:,16]+256*z[:,17]+32768)%65536+32768),
         backup=z[:,4]!=z[:,1],only_rise=(z[:,4]!=z[:,5])&(z[:,19]==1))
    return q
def reader(path):
    with (gzip.open if path.suffix=='.gz' else open)(path,'rt',encoding='ascii',newline='') as stream:
        yield from csv.DictReader(stream)
def fixtures():
    return {(int(v['seed']),v['world'],v['arm']):v for f in ('anchors','static') for v in reader(ROOT/'ref'/'checks'/(f+'.csv')) if v['window']=='full'}
def run_one(args,*,ids=DEV,record=None):
    i,path=args;need(i in ids,'network outside the chosen roster')
    ref=fixtures() if i in DEV else None
    lib=library(path);rows=[];ledger=[];pairs=[]
    for name,tape in tapes(i,ids=ids):
        digest=sha(tape)
        for m in MODES:
            raw,s,t=simulate_new(lib,tape,m,plan if m=='shuffle' else None)
            if record is not None:record(name,m,tape,raw)
            need(not t,'fork');q=metrics(raw)
            if m=='rise':plan=shuffle(i,name,raw)
            if m=='shuffle':need(plan==raw[7::STR],'shuffle')
            if m in ('ticket','lottery','early'):need(0<=int(q['tried'].sum())-int(q['eligible'].sum())//4<=1,'budget')
            if ref is not None and m in ('static50','no_transfer','parts') and name in OLD:
                r=ref[i,name,m];hash0=sha(s)
                if m!='static50' and name not in ('shift','return','reverse'):
                    hash0=sha(b''.join(hashlib.sha256(s[j:j+SIZE]).digest() for j in range(0,len(s),SIZE)))
                need(hash0==r['state_digest'] and int(q['cost'].sum())==int(r['cost']),'N714 mismatch')
            z=numbers(raw)
            code=(z[:,0]+4*z[:,1]+16*z[:,4]+64*z[:,5]).astype('u1').tobytes()
            masks=np.packbits(z[:,[7,19]],axis=0,bitorder='little').tobytes()
            ledger.append((i,name,m,digest,sha(raw),sha(s),code.hex(),masks.hex()))
            for tag,(lo,hi) in split_windows(i,name).items():
                stat={k:int(v[lo:hi].sum()) for k,v in q.items()}
                need(stat['cost']==stat['physical']+stat['fee1']+stat['fee2'],'account')
                rows.append(dict(seed=i,world=name,mode=m,window=tag,start=lo,n=hi-lo,**stat))
            if name=='tri' and m in FORKS:
                runs=[]
                for alt in (0,3):
                    x,im,t=simulate_new(lib,tape,m,fork=alt)
                    if t==0 and i not in DEV:
                        need((x,im)==(raw,s),'no assignment')
                    else:
                        need(0<t<=1760 and x[:(t-1)*STR]==raw[:(t-1)*STR] and sum(x[20::STR])==1 and x[(t-1)*STR+9]==alt,'assignment')
                    runs.append((t,sum(v>0 for v in x[1792*STR+10::STR]),sha(x),sha(im)))
                s1,s2=runs;need(s1[0]==s2[0],'time')
                pairs.append(dict(seed=i,mode=m,trigger=s1[0],S=s1[1],W=s2[1],logS=s1[2],logW=s2[2],stateS=s1[3],stateW=s2[3]))
    return rows,ledger,pairs
def main(dest,jobs):
    dest.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory() as td,ProcessPoolExecutor(jobs) as pool,ExitStack() as stack:
        path=compile_lib(td)
        trace=d.writer(stack,dest/'trace.csv.gz','seed world mode tape journal states choices flags'.split())
        stats=None;forks=[]
        for j,(r,v,f) in enumerate(pool.map(run_one,[(i,path) for i in DEV]),1):
            if stats is None:stats=d.writer(stack,dest/'windows.csv.gz',list(r[0]))
            stats.writerows(x.values() for x in r);trace.writerows(v);forks.extend(f)
            if j%4==0:print(j,flush=True)
    save(dest/'pairs.csv',forks)
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('out',type=Path);a.add_argument('--workers',type=int,default=4)
    v=a.parse_args();main(v.out,v.workers)
