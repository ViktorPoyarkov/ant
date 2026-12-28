"""Retrospective decomposition at fixed histories and by whole rollout."""
import argparse,math
from collections import Counter,defaultdict
from common710 import PAST,records,write,require,Path
from audit79 import HEADER,ARMS

EXPECTED={
    ('orig','cut'):(4.606,5903,882,2893,3646),
    ('orig','sign'):(4.610,14495,1387,10404,3067),
    ('orig','repeatW'):(4.652,9511,962,6379,3611),
    ('orig','repeat'):(4.716,8647,1072,5389,3592),
    ('act_swap','cut'):(7.335,3695,1626,0,8257),
    ('act_swap','repeat'):(4.595,6076,2229,0,5954),
    ('neutral','cut'):(1.031,9881,22,0,1210),
    ('neutral','repeat'):(.664,10411,82,0,585)
}
def measure(e,d,b,a,end):
    return dict(n=1,abs_sum=abs(end),taken=a,help=int(a and abs(end)<abs(e)),
       harm=int(a and abs(end)>abs(e)),empty=int(a and d==0),
       miss=int(not a and abs(e+d)<abs(e+b)),over_wait=abs(e+b)-abs(end),
       regret=abs(end)-min(abs(e+d),abs(e+b)))
def run(src,dest):
    frames=records(src,'history',HEADER)
    totals=defaultdict(Counter);gate=defaultdict(Counter)
    bynet=[]
    for seed in PAST:
        for world,modes in ARMS.items():
            start=65 if world=='orig' else 129
            common={}
            for mode in modes:
                temp=0
                phases=defaultdict(Counter)
                for t in range(1,257):
                    r=next(frames)
                    require((int(r['seed']),r['world'],r['mode'],int(r['t']))==(seed,world,mode,t),'audit pairing')
                    wind,e,d,b,forced,a,end=(int(r[k]) for k in 'wind e act passive force take end'.split())
                    shared=r['frame'],wind,d,r['delay']
                    require(common.setdefault(t,shared)==shared,'tape')
                    h,w=float(r['H']),float(r['W'])
                    require(math.isfinite(h) and math.isfinite(w) and (mode not in ('cut','sign') or w==0.),'H/W')
                    h0=h if e<0 else -h
                    cut=int(e!=0 and h0>=.10)
                    choice=int(e!=0 and (h0>0 if mode=='sign' else h0-w>=.10))
                    require(e==temp+wind and (world=='act_swap' or b==0) and end==e+(d if a else b),'audit physics')
                    require(choice==int(r['want']) and forced==int(world!='orig' and t in (8,16,24,32)) and a==int(forced or choice),'audit choice')
                    if t>=start:
                        phase=('familiar','swap','return','flip')[(t-1)//64] if world=='orig' else ('early' if t<=192 else 'late')
                        for key in ('all',phase):
                            x=phases[key]
                            final=256 if key=='all' else ((t-1)//64+1)*64
                            mult=final+1-t
                            if x['n']==0:x['start_sum']=mult*abs(temp)
                            x.update(measure(e,d,b,a,end))
                            x.update(wind_sum=mult*(abs(e)-abs(temp)),decision_sum=mult*(abs(end)-abs(e)))
                        if mode in ('repeat','repeatW'):
                            v=gate[world,mode,cut,a]
                            change=abs(e+b)-abs(e+d)
                            v.update(n=1,benefit=int(change>0),same=int(change==0),worse=int(change<0),
                                     no_direct_shift=int(d==0),zero_H=int(h==0.),
                                     gain_command_vs_wait=change,realized_vs_cut=(a-cut)*change)
                    temp=end
                for phase,x in phases.items():
                    require(x['start_sum']+x['wind_sum']+x['decision_sum']==x['abs_sum'],'exact trajectory sum')
                    require(x['taken']==x['help']+x['harm']+x['empty'],'partition')
                    bynet.append(dict(seed=seed,world=world,mode=mode,phase=phase,**x,cost=x['abs_sum']/x['n']))
                    totals[world,mode,phase].update(x)
    require(next(frames,None) is None,'extra rows')
    rows=[]
    for (world,mode,phase),x in totals.items():
        cost=x['abs_sum']/x['n']
        if phase=='all':
            require((round(cost,3),x['taken'],x['harm'],x['empty'],x['miss'])==EXPECTED[world,mode],str((world,mode,cost,x)))
        rows.append(dict(world=world,mode=mode,phase=phase,**x,cost=cost))
    write(dest/'audit_networks.csv',bynet)
    write(dest/'audit_summary.csv',rows)
    write(dest/'audit_decisions.csv',[dict(world=world,mode=m,cut=cut,actual=a,**z) for (world,m,cut,a),z in sorted(gate.items())])
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('src',type=Path);p.add_argument('dest',type=Path)
    a=p.parse_args();a.dest.mkdir(exist_ok=True,parents=True);run(a.src,a.dest)
