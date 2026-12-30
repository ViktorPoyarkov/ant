"""Rebuild estimates from logs. A network, with all its worlds, is the sampling unit."""
from .freeze import *
import json,random,math
BANDS={'main':('stable','storm','off','offstorm','repair','storm_repair','weather','weather_off','recover'),
       'recoveries':('repair','storm_repair','recover'),'mapping':('swap','weak','remap'),
       'tariffs':('motor','cross'),'working':('stable','storm')}
READS=('table','projection','pq','qp','spread','sp','guard')
def records(file):
    with (gzip.open if file.suffix=='.gz' else open)(file,'rt',encoding='ascii',newline='') as f:
        yield from csv.DictReader(f)
def load_data(folder,ids):
    table={};traces=set();digest_map={};prior={}
    for r in records(folder/'windows.csv'):
        i=int(r['seed']);s,wld,m,t=r['stage'],r['world'],r['mode'],r['window'];k=(i,s,wld,m,t)
        check(i in ids and k not in table and ((s=='assay' and wld in ASSAY and m in FROZEN) or
              (s=='policy' and wld in TASKS and m in POLICY)),'window key')
        lo,hi=windows(i,s,wld)[t];n=hi-lo
        check(int(r['start'])==lo and int(r['n'])==n,'window bounds')
        vals={}
        for key,scale in [('loss8',8),('physical8',8),('fee8',8),('abs_error',1024),('advantage32',32),
                          ('evidence',128),('peak',1)]:
            vals[key.replace('8','').replace('32','')]=int(r[key])/(n*scale)
        for key in ('detected','sensor','identified','use_s','probes','spontaneous','free_n','eligible','changed','allowed'):
            v=int(r[key]);check(0<=v<=n,'counter')
            vals[key]=v/n
        check(int(r['loss8'])==int(r['physical8'])+int(r['fee8']) and .25<=vals['physical']<=3.75 and
              0<=vals['fee']<=.5 and vals['identified']<=min(vals['detected'],vals['sensor']),'domain')
        check(vals['free_n']+vals['probes']==1 and vals['spontaneous']<=min(vals['free_n'],vals['use_s'])
            and vals['changed']<=vals['free_n'],'event counts')
        table[k]=vals
    check(len(table)==len(ids)*sum(len(windows(ids[0],s,n))*len(modeset) for s,names,modeset in
       [('assay',ASSAY,FROZEN),('policy',TASKS,POLICY)] for n in names),'window coverage')
    for r in records(folder/'paths.csv.gz'):
        i=int(r['seed']);s,wld,m=r['stage'],r['world'],r['mode'];k=(i,s,wld,m)
        check(k not in traces and (*k,'full') in table,'trace key');traces.add(k)
        check(all(len(bytes.fromhex(r[j]))==32 for j in ['tape','journal','snapshots']),'digest')
        check(digest_map.setdefault(k[:3],r['tape'])==r['tape'],'common tape')
        code=np.frombuffer(bytes.fromhex(r['commands']),dtype='u1')
        check(len(code)==2048 and code.max()<128,'trace length')
        act=code&15;randomized=(code&32)>0
        p=(FROZEN if s=='assay' else POLICY)[m][0]
        if p:
            check(np.all(randomized.reshape(-1,abs(p)).sum(axis=1)==1),'quota')
        else:check(not randomized.any(),'quota')
        # Only second choices are yoked for interventions on b alone.
        if p:
            b=act[randomized] if p>0 else act[randomized]>>2
            signature=randomized.tobytes(),b.tobytes()
            check(prior.setdefault((i,s,wld,p),signature)==signature,'common schedule')
        for tag,(l,h) in windows(i,s,wld).items():
            v=table[(*k,tag)]
            for bit,name in [(16,'allowed'),(32,'probes'),(64,'detected')]:
                check(np.count_nonzero(code[l:h]&bit)==round(v[name]*(h-l)),'flags')
    check(len(traces)==len(ids)*(len(ASSAY)*len(FROZEN)+len(TASKS)*len(POLICY)),'trace coverage')
    frozen={};images={}
    for r in records(folder/'frozen.csv'):
        i=int(r['seed']);env,m,read=r['train'],r['mode'],r['read'];n=int(r['n'])
        k=i,'freeze',env,m,read
        check(i in ids and r['test']==PAIRS[env] and m in modes(env) and read in READS and k not in frozen and n==1024,'frozen')
        check(images.setdefault((i,env,m),r['snapshot'])==r['snapshot'] and
            len(bytes.fromhex(r['snapshot']))==len(bytes.fromhex(r['actions']))==32,'snapshot')
        u,p=int(r['physical8'])/(8*n),int(r['fee8'])/(8*n)
        check(.25<=u<=3.75 and 0<=p<=.25 and 0<=int(r['first'])<=n and int(r['high']) in (0,1),'held-out bounds')
        frozen[k]=dict(physical=u,loss=u+p,fee=p,use_s=int(r['first'])/n,high=int(r['high']))
    check(len(frozen)==len(ids)*sum(len(modes(e)) for e in PAIRS)*len(READS),'freeze coverage')
    table.update(frozen)
    return table
def vector(data,ids,expr):
    if expr=='0':return np.zeros(len(ids))
    s,wld,m,t,metric=expr.split('.')
    return np.array([math.fsum(data[i,s,e,m,t][metric] for e in BANDS.get(wld,(wld,)))/len(BANDS.get(wld,(wld,))) for i in ids])
def summarize(table,ids):
    out=[]
    for i,s,wld,m,t in table:
        if i!=ids[0]:continue
        metrics=table[i,s,wld,m,t]
        row=dict(stage=s,world=wld,mode=m,window=t)
        for name in metrics:row[name]=float(np.mean([table[j,s,wld,m,t][name] for j in ids]))
        out.append(row)
    return out
def take(size,draws,seed):
    g=random.Random(seed)
    return np.stack([np.bincount(g.choices(range(size),k=size),minlength=size) for _ in range(draws)])/size
def proposal(table,ids,spec,confirm):
    rows=[];cols=[]
    for name,a,b,limit in spec['checks']:
        x=vector(table,ids,a)-vector(table,ids,b)
        rows.append(dict(id=name,left=a,right=b,limit=limit,mean=float(x.mean()),
             lower=int(sum(x<0)),equal=int(sum(x==0)),higher=int(sum(x>0))))
        cols.append(x)
    check(len(rows)==len(set(z['id'] for z in rows))==spec['n_checks'],'count')
    n=spec['draws'] if confirm else 10000
    sample=take(len(ids),n,spec['seed'] if confirm else 716)
    estimates=sample@np.stack(cols,axis=1)
    alpha=spec['alpha']/len(rows)
    for j,row in enumerate(rows):
        x=cols[j];dist=np.sort(estimates[:,j])
        if confirm:
            upper=float(dist[math.ceil((1-alpha)*n)-1])
            if max(x)==min(x):
                cap=1 if all(k=='0' or k.split('.')[-1] in ('detected','sensor','use_s','fee','identified') for k in (row['left'],row['right'])) else 5
                upper=float(x[0]+(cap-x[0])*(1-alpha**(1/len(ids))))
            row.update(upper=upper,passed=int(upper<row['limit']))
        else:row.update(lo95=float(dist[249]),hi95=float(dist[9749]))
    return rows
def score(mode,folder,dest):
    spec=json.loads((ROOT/'protocol.json').read_text(encoding='utf-8'))
    check([DEV[0],DEV[-1]]==spec['dev'] and spec['threshold']==24 and spec['tau']==[32,64] and N==spec['T'] and
          spec['freeze']==PAIRS and list(READS)==spec['frozen_reads'] and spec['draws']==40000 and
          spec['seed']==979732001 and spec['alpha']==.05 and spec['n_checks']==81 and
          spec['inference']['upper_order_1based']==math.ceil((1-spec['alpha']/spec['n_checks'])*spec['draws']),'protocol')
    check(mode in ('dev','confirm'),'stage')
    ids=DEV if mode=='dev' else range(spec['holdout'][0],spec['holdout'][1]+1)
    check(mode=='dev' or (len(ids)==256 and min(ids)>979631255),'split')
    check({k:list(v) for k,v in BANDS.items()}==spec['bands'] and spec['modes']=={k:list(v) for k,v in POLICY.items()}
       and spec['detectors']=={k:list(v) for k,v in FROZEN.items()} and spec['assay']==list(ASSAY) and spec['tasks']==list(TASKS),'config')
    table=load_data(folder,ids)
    dest.mkdir(exist_ok=True,parents=True)
    summary=summarize(table,ids)
    for name in ('assay','policy','freeze'):write(dest/(name+'_means.csv'),[r for r in summary if r['stage']==name])
    rows=proposal(table,ids,spec,mode=='confirm')
    write(dest/('decisions.csv' if mode=='confirm' else 'proposed_dev.csv'),rows)
    print('scored',len(ids),'networks and',len(rows),'contrasts',flush=True)
if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('mode',choices=('dev','confirm'));a.add_argument('data',type=Path);a.add_argument('out',type=Path)
    args=a.parse_args();score(args.mode,args.data,args.out)
