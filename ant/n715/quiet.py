"""Development-only suppression of age bonuses using a running estimate of absolute error."""
from .study import *
ARMS=('static50','quiet','thin','price','relative','permute','low','high','oppose','free_only','greedy','cost_always','cost_permute','cost_opposite')
EXTRA=('small','storm','storm_repair')
ALL=(*WORLDS,*EXTRA)
def worlds(i,*,ids=DEV):
    need(i in ids,'network outside the chosen roster')
    for wld,tape in tapes(i,ids=ids):
        yield wld,tape
        if wld=='off':off=tape
        if wld=='stable':stable=tape
        if wld=='repair':repair=tape
    alt=bytearray(off);alt[1::57]=bytes([128])*N
    yield 'small',bytes(alt)
    gen=w.stream(i,'715-weather')
    shock=bytes(129+gen.randrange(2) for j in range(N))
    for name,src in [('storm',stable),('storm_repair',repair)]:
        alt=bytearray(src);alt[1::57]=shock
        yield name,bytes(alt)
def masks(i,name,raw):
    v=list(raw[7::STR]);random.Random(f'ANT715-quiet/{i}/{name}').shuffle(v);return bytes(v)
def play(lib,tape,mode,plan=None,assign=-1):
    need(mode in ARMS and len(tape)==57*N and assign in (-1,0,3),'inputs')
    if plan is None:need(mode not in ('permute','cost_permute'),'missing flags');plan=bytes(N)
    need(len(plan)==N and max(plan)<=1,'flags')
    raw=c.create_string_buffer(N*STR);states=c.create_string_buffer(32*SIZE)
    lib.quiet715.argtypes=(c.c_char_p,c.c_int,c.c_char_p,c.c_int,c.c_void_p,c.c_void_p)
    lib.quiet715.restype=c.c_int
    t=lib.quiet715(tape,ARMS.index(mode),plan,assign,raw,states)
    return raw.raw,states.raw,t
def experiment(args,*,ids=DEV,record=None):
    i,path,refs=args;lib=library(path);rows=[];records=[];natural={}
    for name,tape in worlds(i,ids=ids):
        th=sha(tape)
        for m in ARMS:
            raw,img,t=play(lib,tape,m,plan if m=='permute' else (priceplan if m=='cost_permute' else None))
            if record is not None:record(name,m,tape,raw)
            if name=='tri' and m in ('quiet','thin','price','relative','free_only'):
                natural[m]=(raw,img)
            need(t==0,'no assignments')
            if m=='quiet':plan=masks(i,name,raw)
            if m=='free_only':
                flags=[1-v for v in raw[19::STR]]
                random.Random(f'ANT715-cost/{i}/{name}').shuffle(flags);priceplan=bytes(flags)
            if m=='permute':need(raw[7::STR]==plan,'mask')
            z=numbers(raw);q=metrics(raw)
            q['blocked']=(z[:,4]!=z[:,5])&(z[:,7]==0)
            q['denied_charge']=q['blocked']*(z[:,12]-z[:,13])
            if m in ('static50','greedy') and name in WORLDS:
                need(refs[name,m]==(th,sha(img)),'baseline state')
            choice=(z[:,0]+4*z[:,1]+16*z[:,4]+64*z[:,5]).astype('u1').tobytes()
            mask=np.packbits(z[:,[7,19]],axis=0,bitorder='little').tobytes()
            records.append((i,name,m,th,sha(raw),sha(img),choice.hex(),mask.hex()))
            for key,(lo,hi) in split_windows(i,'repair' if name=='storm_repair' else name).items():
                stats={k:int(v[lo:hi].sum()) for k,v in q.items()}
                need(stats['cost']==stats['physical']+stats['fee1']+stats['fee2'],'balance')
                rows.append(dict(seed=i,world=name,mode=m,window=key,start=lo,n=hi-lo,**stats))
    pair=[]
    name,tape=next(tapes(i,ids=ids))
    for opt in ('quiet','thin','price','relative','free_only'):
        cases=[]
        for k in (0,3):
            raw,img,t=play(lib,tape,opt,assign=k)
            if t==0 and i not in DEV:
                need((raw,img)==natural[opt],'no assignment')
                prefix=raw
            else:
                need(1<=t<=1760 and sum(raw[20::STR])==1 and raw[STR*(t-1)+9]==k,'trigger')
                prefix=raw[:(t-1)*STR]
                need(natural[opt][0].startswith(prefix),'natural prefix')
            cases.append((t,sum(v>0 for v in raw[1792*STR+10::STR]),sha(raw),sha(img),prefix))
        x,y=cases;need(x[0]==y[0] and x[4]==y[4],'prefix')
        pair.append(dict(seed=i,mode=opt,trigger=x[0],S=x[1],W=y[1],logS=x[2],logW=y[2],stateS=x[3],stateW=y[3]))
    return records,rows,pair
def main(data,jobs):
    refs={i:{} for i in DEV}
    for v in reader(data/'trace.csv.gz'):
        if v['mode'] in ('greedy','static50'):refs[int(v['seed'])][v['world'],v['mode']]=(v['tape'],v['states'])
    with tempfile.TemporaryDirectory() as td,ProcessPoolExecutor(jobs) as pool,ExitStack() as st:
        path=compile_lib(td)
        trace=d.writer(st,data/'quiet_trace.csv.gz','seed world mode tape journal states choices flags'.split())
        stats=None;forks=[]
        for j,(v,r,pair) in enumerate(pool.map(experiment,[(i,path,refs[i]) for i in DEV]),1):
            trace.writerows(v);forks.extend(pair)
            if stats is None:stats=d.writer(st,data/'quiet_windows.csv.gz',list(r[0]))
            stats.writerows(x.values() for x in r)
            if j%4==0:print(j,flush=True)
    save(data/'quiet_pairs.csv',forks)
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('data',type=Path);ap.add_argument('--workers',type=int,default=4)
    v=ap.parse_args();main(v.data,v.workers)
