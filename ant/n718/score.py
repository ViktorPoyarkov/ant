"""Rescore saved logs. Does not simulate controllers or expose new IDs in DEV."""
from .study import *
from itertools import zip_longest
def config():
    cfg=json.loads((HOME/'protocol.json').read_text(encoding='utf8'))
    require(cfg['dev']==[DEV[0],DEV[-1]] and cfg['holdout']==[979931000,979931255],'range')
    require((cfg['lags'],cfg['q'],cfg['budget'],cfg['size'],cfg['fit'],cfg['block'])==([1,4,16],6,2,T,WARM,64),'setup')
    require(len(set(x[0] for x in cfg['checks']))==len(cfg['checks'])==51,'contrasts')
    return cfg
def cohort(confirm):
    cfg=config()
    if not confirm:return DEV
    a,b=cfg['holdout'];return range(a,b+1)
def checklogs(path,ids):
    result={}
    lines=zip_longest(records(path/'rows.csv'),records(path/'traces.csv.gz'))
    for i in ids:
        null={}
        for w in WORLDS:
            x=make(i,w);tape=sha(x);cache={}
            for m in modes(w):
                r,u=next(lines,(None,None))
                require(r is not None and u is not None and all((int(a['seed']),a['world'],a['mode'])==(i,w,m) for a in (r,u)),'row key')
                require(tape==u['tape'] and all(len(bytes.fromhex(u[k]))==32 for k in ('journal','states')),'fingerprint')
                a,b=unpack(u['orders']),unpack(u['actions'])
                require(len(a)==len(b)==T,'wire size')
                fee=x[:,3]*a
                y=(8-16*x[:,0].astype('i4'))*((x[:,1]==0)|((x[:,1]==1)&(b!=x[:,6])))+x[:,2].astype('i4')-8
                z=np.zeros((T,10),'u1');z[:,2]=16-y;z[:,3]=fee;z[:,4]=a;z[:,9]=16-y+fee
                (hat,s),(roll,_)=exp.infer(x,z)
                d=sim.delay(w);pair,_=pair_estimate(x,z);l,h=measured(z,d)
                which={'known':d,'pairs':pair,'probe_pairs':pair,'s_probe_pairs':pair,'rolled':roll,'s_rolled':roll}.get(m,hat)
                fields=dict(**phase_totals(z),d=d,n1=l,n2=h,hit=int(which==d),choice=which,both=int(min(l,h)>0),
                           s1=s[0],s4=s[1],s16=s[2],pair=pair,rolled=roll,fees8=int(fee.sum()),revealed=int((y[:WARM]!=0).sum()))
                if m in MASKS:require(np.array_equal(a[:WARM],cache['find'][0]),'fixed purchases')
                if m in ALIASES:
                    source=cache[ALIASES[m]]
                    require(np.array_equal(a[:WARM],source[0]) and np.array_equal(b[:WARM],source[1]),'calibration')
                if m in SHUFFLES:
                    orders,acts,proposed,_=cache[SHUFFLES[m]]
                    aux=np.stack((proposed,acts,acts,orders),axis=1)
                    require(np.array_equal(a[:WARM],orders) and np.array_equal(b[:WARM],shuffled(i,aux,not m.startswith('s_'))),'shuffle')
                need=(m in VARIANTS or m in ['fixed','fixed_coin','s_fixed','s_fixed_coin','budget','budget_coin','rolled','probe_pairs','s_rolled','s_probe_pairs'])
                require(bool(u['controller'])==need,'missing controller')
                if need:
                    prop,armed=unpack(u['proposed']),unpack(u['armed'])
                    require(len(prop)==len(armed)==WARM and len(bytes.fromhex(u['controller']))==32,'controller')
                    require(not ((prop!=b[:WARM])&(armed==0)).any(),'intervention')
                    if m=='budget_coin':require(np.array_equal(armed,cache['budget'][3]),'simultaneous')
                    fields.update(opportunities=int(armed.sum()),edits=int((prop!=b[:WARM]).sum()),informative=int(((armed==1)&(y[:WARM]!=0)).sum()))
                else:
                    prop=armed=None
                    require(not u['proposed'] and not u['armed'],'spurious controller')
                    fields.update(opportunities=-1,edits=-1,informative=-1)
                require(all(int(r[k])==v for k,v in fields.items()),'metrics '+str((i,w,m)))
                if w in ('reset','null4','null16'):
                    sig=u['journal'],u['states'],u['controller']
                    require(null.setdefault(m,sig)==sig,'latent label leaked')
                cache[m]=a[:WARM],b[:WARM],prop,armed
                metrics=dict(hit=fields['hit'],both=fields['both'],usable=l+h,orders=fields['orders'],loss=fields['loss8']/(8*T),
                       warm=fields['warm8']/(8*WARM),test=fields['test8']/(8*(T-WARM)),fees=fields['payments8']/8,
                       fee=fields['payments8']/(8*WARM),allfee=fields['fees8']/(8*T),visible=fields['revealed'])
                if need:metrics.update({k:fields[k] for k in ('opportunities','informative','edits')})
                for key,v in metrics.items():result.setdefault((w,m,key),[]).append(v)
    require(next(lines,None) is None,'trailing data')
    return {k:np.asarray(vals,dtype='f8') for k,vals in result.items()}
def cap(left,right):
    # Sharp deterministic per-network upper bounds. Same tape for both policies.
    w,m,key=(right if left=='0' else left).split('.')
    if key in ('hit','both'):return 1
    if key in ('opportunities','edits','informative','usable'):return 480
    fee=.75 if w=='dear' else .125
    if key in ('fee','allfee'):return fee
    require(key in ('test','loss','warm'),'cap metric')
    return fee+(0 if w in ('off','off_fixed') else 1)
def score(path,dest,confirm=False):
    cfg=config();ids=cohort(confirm);n=len(ids)
    data=checklogs(path,ids)
    for (w,m,k),v in list(data.items()):
        if w=='gap4':data['long',m,k]=(v+data['gap16',m,k])/2
    names=sorted({k for w,m,k in data})
    means=[]
    for w,m in sorted({(w,m) for w,m,k in data}):
        means.append(dict(world=w,mode=m,**{k:float(data[w,m,k].mean()) if (w,m,k) in data else '' for k in names}))
    def vec(expr):return np.zeros(n) if expr=='0' else data[tuple(expr.split('.'))]
    contrasts=[];cols=[]
    for name,left,right,limit in cfg['checks']:
        v=vec(left)-vec(right)
        require(len(v)==n and np.isfinite(v).all() and v.max()<=cap(left,right),'metric')
        cols.append(v)
        contrasts.append(dict(id=name,left=left,right=right,limit=limit,mean=float(v.mean()),
                           lower=int((v<0).sum()),equal=int((v==0).sum()),higher=int((v>0).sum())))
    draws=cfg['draws'] if confirm else 10000
    rng=random.Random(cfg['seed'] if confirm else 718)
    weights=np.stack([np.bincount(rng.choices(range(n),k=n),minlength=n) for _ in range(draws)])/n
    samples=weights@np.stack(cols,axis=1)
    tail=cfg['alpha']/len(cols)
    for j,(r,v) in enumerate(zip(contrasts,cols)):
        a=np.sort(samples[:,j])
        if not confirm:r.update(lo95=float(a[249]),hi95=float(a[9749]))
        else:
            upper=float(a[math.ceil((1-tail)*draws)-1])
            if np.ptp(v)==0:upper=float(v[0]+(cap(r['left'],r['right'])-v[0])*(1-tail**(1/n)))
            r.update(upper=upper,passed=int(upper<r['limit']))
    dest.mkdir(parents=True,exist_ok=True)
    write(dest/'means.csv',means)
    write(dest/('decisions.csv' if confirm else 'proposed_dev.csv'),contrasts)
    print('verified',n,'networks and',len(contrasts),'contrasts,',draws,'draws')
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('data',type=Path);p.add_argument('dest',type=Path);p.add_argument('--confirm',action='store_true')
    a=p.parse_args();score(a.data,a.dest,a.confirm)
