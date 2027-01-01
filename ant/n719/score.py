"""Score N7.19 paired data, cross-check actions and payments from stored traces."""
from .generate import *
def config():
    c=json.loads((ROOT/'protocol.json').read_text(encoding='utf8'))
    require(c['dev']==[DEV[0],DEV[-1]] and c['holdout']==[980031000,980031255],'cohorts')
    require([c[k]for k in ('fit','episodes','candidate','history','period','signed_threshold','histogram_threshold')]==[512,2048,'link',12,12,4608,18],'kernel')
    require(len(c['checks'])==len({r[0] for r in c['checks']})==52,'contrast count')
    return c
def cohort(confirm):
    c=config()
    if not confirm:return DEV
    a,b=c['holdout'];return range(a,b+1)
def physics(x,moves):
    bit=8-16*x[:,0].astype('i4');mode=x[:,1];button=moves==x[:,6]
    signal=np.select([(mode==2)|((mode==1)&button),(mode==3)&button],[0,-bit],default=bit)
    return 16-signal-x[:,2].astype('i4')+8
def check(folder,ids):
    tr=records(folder/'traces.csv.gz');ww=records(folder/'windows.csv.gz')
    result={}
    for i in ids:
        sources={}
        for w in ALL:
            if w=='echo':
                x=world(i,'mirror');x[WARM:,1]=0;x[WARM:,0]=mirror[0]
            else:x=world(i,w)
            fingerprint=sha(x)
            baseline=None;common=None
            for m in modes(w):
                r=next(tr,None);key=(i,w,m)
                require(r and key==(int(r['seed']),r['world'],r['mode']),'key '+str(key))
                require(r['tape']==fingerprint and int(r['h']) in (1,4,16),'tape')
                sig=[r[k] for k in ('calibration','prefix','prefix_states','journal','decision','states')]
                require(all(len(bytes.fromhex(d))==32 for d in sig),'signature')
                u,b,ready,low,veto=[unbits(r[k]) for k in ('orders','actions','ready','low','veto')]
                require([len(a) for a in (u,b,ready,low,veto)]==[T,T,N,N,N],'length')
                require((veto<=low).all() and (low<=ready).all() and not (veto&u[WARM:]).any(),'flags')
                identity=(sig[:3],r['h'],u[:WARM].tobytes(),b[:WARM].tobytes())
                if common is None:common=identity
                require(common==identity,'common prefix')
                if m=='never':require(not u[WARM:].any(),'skip')
                phy=physics(x,b);fee=x[:,3]*u
                if m=='link':
                    link=u.copy()
                    if w in ('live','off'):sources[w]=[u,b,ready,low,veto]
                    if w in BASELINE:
                        switch,a,_=dates(i);t=a if w=='cycle' else switch
                        for j,(arr,base) in enumerate(zip([u,b,ready,low,veto],sources[BASELINE[w]])):
                            end=t if j<2 else t-WARM
                            require(np.array_equal(arr[:end],base[:end]),'early leakage')
                    if w=='mirror':mirror=(phy[WARM:]>16,sig)
                    if w=='echo':require(sig==mirror[1],'replay twin')
                if m=='donor':require(np.array_equal(u,sources[BASELINE[w]][0]),'donor')
                if m in ('tickets','short_shuffle'):
                    require(np.array_equal(u[WARM:],budget(i,link[WARM:],N if m=='tickets' else 128)),'shuffle')
                if w in ('echo','off','off_fixed','off_fake','masked'):
                    if baseline is None:baseline=phy
                    require(np.array_equal(phy,baseline),'off')
                for name,(l,t) in windows(i,w).items():
                    line=next(ww,None)
                    require(line and key+(name,)==(int(line['seed']),line['world'],line['mode'],line['window']),'window')
                    start=max(WARM,l)-WARM;end=t-WARM;n=t-l
                    expected=dict(start=l,n=n,h=int(r['h']),physical8=int(phy[l:t].sum()),fee8=int(fee[l:t].sum()),
                       orders=int(u[l:t].sum()),ready=int(ready[start:end].sum()),low=int(low[start:end].sum()),
                       veto=int(veto[start:end].sum()),observed=end-start)
                    expected['loss8']=expected['physical8']+expected['fee8']
                    require(all(int(line[k])==v for k,v in expected.items()),'values '+str(key))
                    metrics=dict(loss=expected['loss8']/8/n,physical=expected['physical8']/8/n,fee=expected['fee8']/8/n,
                                 buy=expected['orders']/n,**{k:expected[k]/(end-start) for k in ('low','ready','veto')})
                    for k,v in metrics.items():result.setdefault((w,m,name,k),[]).append(v)
    require(next(tr,None) is None and next(ww,None) is None,'trailing data')
    return {key:np.array(v,dtype='f8') for key,v in result.items()}
def bound(a,b,c):
    # Per-seed upper bound for identical observations, using shared prefix and identical tape.
    w,_,win,k=a.split('.')
    if k=='buy':return 1.
    fee=.75 if w=='dear' else .125
    if k=='fee':return fee*(.75 if win=='full' and b!='0' else 1.)
    require(k=='loss' and b!='0','unsupported bound')
    return max((0 if world in ('off','off_fake','off_fixed','masked') else 2 if world in ('mirror','hidden') else 1)+fee
               for world in c['groups'].get(w,[w]))*(.75 if win=='full' else 1.)
def score(folder,dest,confirm=False):
    cfg=config();ids=cohort(confirm);n=len(ids);data=check(folder,ids)
    ms=sorted(set(k[3]for k in data))
    means=[dict(world=w,mode=m,window=win,**{k:float(data[w,m,win,k].mean())for k in ms})
           for w,m,win in sorted({k[:3] for k in data})]
    def vec(s):
        if s=='0':return np.zeros(n)
        w,m,win,k=s.split('.')
        return np.mean([data[j,m,win,k]for j in cfg['groups'].get(w,[w])],axis=0)
    out=[];cols=[];caps=[]
    for name,a,b,t in cfg['checks']:
        v=vec(a)-vec(b);cap=bound(a,b,cfg) if a!='0' else 1.
        require(len(v)==n and np.isfinite(v).all()and v.max()<=cap,'metric '+name)
        cols.append(v);caps.append(cap)
        out.append(dict(id=name,left=a,right=b,limit=t,mean=float(v.mean()),lower=int((v<0).sum()),equal=int((v==0).sum()),higher=int((v>0).sum())))
    draws=cfg['draws'] if confirm else 10000
    rng=random.Random(cfg['seed'] if confirm else 719)
    weights=np.stack([np.bincount(rng.choices(range(n),k=n),minlength=n) for _ in range(draws)])/n
    sample=weights@np.stack(cols,axis=1);alpha=cfg['alpha']/len(cols)
    for j,(row,v) in enumerate(zip(out,cols)):
        dist=np.sort(sample[:,j])
        if confirm:
            upper=float(dist[math.ceil((1-alpha)*draws)-1])
            if np.ptp(v)==0:upper=float(v[0]+(caps[j]-v[0])*(1-alpha**(1/n)))
            row.update(upper=upper,passed=int(upper<row['limit']))
        else:row.update(lo95=float(dist[249]),hi95=float(dist[9749]))
    dest.mkdir(exist_ok=True,parents=True)
    write(dest/'means.csv',means);write(dest/('decisions.csv' if confirm else 'proposed_dev.csv'),out)
    print('Scored',n,'networks,',len(means),'means and',len(out),'contrasts',flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('data',type=Path);p.add_argument('out',type=Path);p.add_argument('--confirm',action='store_true')
    a=p.parse_args();score(a.data,a.out,a.confirm)
