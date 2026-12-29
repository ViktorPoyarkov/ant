"""Controlled intervention with the same pre-intervention state for both branches."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
import argparse,hashlib
from dev import DEV,p,w,need,tape,episode,RULES
from analyse import save,paired
ARMS=('joint','parts','tempo','no_transfer','transfer_only')
def one(i):
    need(i in DEV,'development only')
    rows=tape(i,'tri');out=[]
    for arm in ARMS:
        rule=RULES[arm];net=p.empty()
        for t,row in enumerate(rows,1):
            a=p.choose(net,p.ROOT,3,row.coins[0][0],rule.bonus_first)
            if row.roles[a]==w.S and not row.risk:break
            episode(net,'tri',arm,row,t)
        else:raise ValueError('no safe opportunity')
        need(t<1761,'overlap')
        s=p.image(net)
        rec=dict(seed=i,arm=arm,fork=t,state=hashlib.sha256(s).hexdigest())
        for label,role in [('buy',w.S),('wait',w.W)]:
            test=p.restore(s);cmd=row.roles.index(role)
            u,b,_,_,_=episode(test,'tri',arm,row,t,forced_last=cmd)
            need(u==a and b==cmd,'override')
            last=early=cost=0
            for j,r in enumerate(rows[t:],t+1):
                _,b,x,y,_=episode(test,'tri',arm,r,j)
                if j<=t+32:early+=r.roles[b]==w.S
                if j>1792:last+=r.roles[b]==w.S;cost+=16-x-y
            rec[label+'_early']=early;rec[label+'_last']=last;rec[label+'_cost8']=cost
        out.append(rec)
    return out
def main(path,workers):
    path.mkdir(exist_ok=True,parents=True)
    with ProcessPoolExecutor(workers) as pool:r=[v for rows in pool.map(one,DEV) for v in rows]
    save(path/'challenge.csv',r);entries=[];cols=[]
    for arm in ARMS:
        arr=[x for x in r if x['arm']==arm]
        for key,n in [('early',32),('last',256),('cost8',2048)]:
            entries.append(dict(arm=arm,metric=key,buy=sum(x['buy_'+key] for x in arr)/32/n,wait=sum(x['wait_'+key] for x in arr)/32/n))
            cols.append(tuple((x['buy_'+key]-x['wait_'+key])/n for x in arr))
    paired(entries,cols,seed=713015)
    save(path/'challenge_means.csv',entries)
if __name__=='__main__':
    q=argparse.ArgumentParser();q.add_argument('dest',type=Path);q.add_argument('--workers',type=int,default=4)
    a=q.parse_args();main(a.dest,a.workers)
