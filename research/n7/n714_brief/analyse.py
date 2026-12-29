"""Compile tables on the pilot. Never treat episodes or environments as independent networks."""
import math, random, csv,gzip, argparse
from statistics import fmean
from pathlib import Path
import numpy as np
from lab import ROOT, DEV, NAMES, STEPS, need, save
from run import PRIMARY, ORDER
from retro import PAST
OLD=('no_transfer','parts','static50')
ALL=(*ORDER,*OLD)
MAIN=('stable','motor','cross')
CHANGE=('shift','return','reverse')
def rows(path):
    with (gzip.open if path.suffix=='.gz' else open)(path,'rt',encoding='ascii',newline='') as f:
        yield from csv.DictReader(f)
def group(ws):
    return {'tariffs':MAIN,'changes':CHANGE,'six':MAIN+CHANGE}.get(ws,(ws,))
def ledger(data,out,ids=DEV):
    res={}
    for p in (data/'windows.csv.gz',out/'anchors.csv',out/'static.csv'):
        for v in rows(p):
            k=int(v.pop('seed')),v.pop('world'),v.pop('mode',None) or v.pop('arm'),v.pop('window')
            i,w,m,window=k
            need(k not in res and i in ids and w in NAMES and m in ALL,'ledger key')
            sig=v.pop('state_digest',None)
            x={k:int(v) for k,v in v.items()}
            n=x.pop('n');lo,hi=STEPS[window];need(n==hi-lo,'window size')
            need(min(x['cost'],x['physical'])>=8*n and x['physical']<=24*n and 0<=x['cost']-x['physical']<=10*n,'cost bounds')
            need(0<=x['chain']<=x['signal']<=n-x['junk']<=n and 0<=x['terminal']<=n,'counts')
            u=dict(loss=x['cost']/(n*8),physical=x['physical']/(n*8),fee=(x['cost']-x['physical'])/(n*8),
             signal=x['signal']/n,junk=x['junk']/n,net=(x['signal']-x['junk'])/n,terminal=x['terminal']/n,chain=x['chain']/n)
            if m not in OLD:
                D=x['unlike'];need(0<=D<=n and x['fee1']+x['fee2']==x['cost']-x['physical'],'components')
                need((x['use1']+x['use0']==D and x['unforced']==0) if m!='half' else x['unforced']==n,'routing')
                need(0<=x['better1']+x['better0']<=D,'disagreements')
                need(2*x['cost']+x['gain8']==x['loss0']+x['loss1'],'return identity')
                u.update(diff=D/n,route1=x['use1']/n,follow1=x['follow1']/n,follow0=x['follow0']/n,
                    miss=x['miss']/n,adv=x['adv8']/(8*n),gain=x['gain8']/(16*n),
                    mse0=x['se0']/(n*1024**2),mse1=x['se1']/(n*1024**2),
                    probe_gap=(x['probe1_diff']-x['probe0_diff'])/(n*2*1024**2),
                    one_step0=x['loss0']/(n*8),one_step1=x['loss1']/(n*8),best_two=x['lossbest']/(n*8))
            else:need(sig and len(sig)==64,'anchor signature')
            res[k]=u
    need(len(res)==len(ids)*len(ALL)*len(NAMES)*len(STEPS),'all rows')
    return res
def common(data,ids=DEV):
    res={}
    for v in rows(data/'same_history.csv'):
        k=int(v.pop('seed')),v.pop('world'),v.pop('mode'),v.pop('window')
        i,w,m,t=k
        need(i in ids and w in NAMES and k not in res and m in (PRIMARY,'predict_by_first'),'common key')
        x={k:int(v) for k,v in v.items()}
        n=x['n'];need(n==STEPS[t][1]-STEPS[t][0],'n')
        d=x['disagree'];p=x['sum_p'];diff=x['diff8'];gain=x['gain64']
        need(sum(x[f'n{j}'] for j in range(4))==d and 0<=d<=n and abs(gain)<=x['best64'],'same paths')
        need(sum(x[f'p{j}'] for j in range(4))==p and sum(x[f'd{j}'] for j in range(4))==diff,'totals')
        by_first=0
        for j in range(4):
            a,b,c=(x[f'{k}{j}'] for k in ('n','p','d'))
            need(0<=a<=b<=7*a and abs(c)<=21*a,'bucket')
            by_first+=(b/max(a,1)-4)*c
        unit=64*n
        res[k]=dict(expected=(x['coin64']-gain)/unit,fair=x['coin64']/unit,
          vs_fair=gain/unit,vs_perm=(gain-(p/max(d,1)-4)*diff)/unit,
          vs_first_perm=(gain-by_first)/unit,best_gain=x['best64']/unit,diff=d/n,weight=p/(8*n))
    need(len(res)==len(ids)*len(NAMES)*len(STEPS)*2,'replay size')
    return res
def forkset(data,ids=DEV):
    res={}
    for v in rows(data/'fork.csv'):
        key=int(v['seed']),v['mode']
        need(key not in res and key[0] in ids and key[1] in (PRIMARY,'predict_by_first','one','zero'),'fork roster')
        s,q,t=(int(v[k]) for k in ('S','W','trigger'))
        need(0<=s<=256 and 0<=q<=256 and 1<=t<=1760,'fork')
        need(all(len(v[j])==64 for j in ('log_S','log_W','states_S','states_W')),'hash')
        res[key]=dict(buy=s/256,wait=q/256,gap=(s-q)/256,absolute=abs(s-q)/256,trigger=t)
    need(len(res)==4*len(ids),'fork size')
    return res
def collapse(items):
    return {k:fmean(x[k] for x in items) for k in items[0]}
def vector(g,ids,w,m,t,metric):
    return [fmean(g[i,env,m,t][metric] for env in group(w)) for i in ids]
def resample(ids,seed=714,draws=10000):
    rng=random.Random(seed)
    return np.array([rng.choices(range(len(ids)),k=len(ids)) for _ in range(draws)])
def estimate(v,take):
    arr=np.asarray(v);obs=np.sort(arr[take].mean(axis=1))
    return dict(mean=float(arr.mean()),lo=float(obs[249]),hi=float(obs[9749]),
          below=int(sum(arr<0)),equal=int(sum(arr==0)),above=int(sum(arr>0)))
def historical(out):
    old={(int(x['seed']),x['world'],x['arm']):int(x['cost8']) for x in rows(out/'historical.csv') if x['window']=='full'}
    take=resample(PAST,979432001,40000)
    results=[]
    for k,(w,m) in enumerate([(w,m) for m in ('joint','no_transfer') for w in ('motor','cross')],1):
        delta=np.array([old[i,w,'parts']-old[i,w,m] for i in PAST])
        upper=np.sort(delta[take].sum(axis=1))[math.ceil((1-.05/37)*40000)-1]/(256*16384)
        results.append(dict(id='K'+str(k),world=w,ref=m,mean=float(delta.mean()/16384),upper=float(upper),
                          below=int(sum(delta<0)),equal=int(sum(delta==0)),above=int(sum(delta>0))))
    return results
def alternatives(a):
    stats=[]
    pairs=(('static50','parts'),('static50','no_transfer'),('half','static50'),
           ('half','parts'),('half','no_transfer'))
    take=resample(DEV)
    for w in (*NAMES,'tariffs','changes','six'):
        for t,metric in (('full','loss'),('late','loss'),('late','net'),('full','fee')):
            for m,ref in pairs:
                d=np.array(vector(a,DEV,w,m,t,metric))-vector(a,DEV,w,ref,t,metric)
                stats.append(dict(world=w,window=t,metric=metric,arm=m,ref=ref,**estimate(d,take)))
    return stats
def main(src,out):
    a=ledger(src,out);b=common(src);f=forkset(src)
    table=[];control=[];paired=[];same=[]
    for name,ids in [('all',DEV),('screen',DEV[:8]),('rest',DEV[8:])]:
        take=resample(ids)
        for w in (*NAMES,'tariffs','changes','six'):
            for t in STEPS:
                for m in ALL:
                    r=collapse([a[i,env,m,t] for i in ids for env in group(w)])
                    if m not in OLD:r.update(follow1_d=r['follow1']/max(r['diff'],1e-12))
                    table.append(dict(subset=name,world=w,mode=m,window=t,**r))
                for m in (PRIMARY,'predict_by_first'):
                    r=collapse([b[i,env,m,t] for i in ids for env in group(w)])
                    control.append(dict(subset=name,world=w,mode=m,window=t,**r))
            for t in ('full','late'):
                v=np.array(vector(a,ids,w,PRIMARY,t,'loss'))
                for m in ALL:
                    if m==PRIMARY:continue
                    paired.append(dict(subset=name,world=w,window=t,arm=PRIMARY,ref=m,**estimate(v-vector(a,ids,w,m,t,'loss'),take)))
                for metric in ('vs_fair','vs_perm','vs_first_perm','expected'):
                    v=np.array(vector(b,ids,w,PRIMARY,t,metric))
                    if metric=='expected':v-=vector(b,ids,w,'predict_by_first',t,metric)
                    same.append(dict(subset=name,world=w,window=t,metric=metric,**estimate(v,take)))
    save(out/'pilot.csv',table);save(out/'paired.csv',paired);save(out/'common.csv',control);save(out/'common_intervals.csv',same)
    save(out/'intervention.csv',[dict(mode=m,**collapse([f[i,m] for i in DEV])) for m in (PRIMARY,'predict_by_first','one','zero')])
    save(out/'K_replay.csv',historical(out))
    save(out/'alternatives.csv',alternatives(a))
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('data',type=Path);ap.add_argument('out',type=Path)
    x=ap.parse_args();main(x.data,x.out)
