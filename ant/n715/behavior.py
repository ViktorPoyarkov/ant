"""Auxiliary outcome table for the factorial experiment. No effect on the 46 tests."""
import argparse
from pathlib import Path
import numpy as np
from .score import roster,reader,need,boot,est,RESTORES
def read(data,ids):
    records={}
    for r in reader(data/'switch.csv'):
        size=int(r['n'])
        i,w,a,b=int(r['seed']),r['world'],int(r['pre']),int(r['post'])
        key=i,w,size,a,b
        need(i in ids and w in RESTORES and a in (0,1) and b in (0,1) and
             size in (32,128,256) and key not in records,'unexpected switch key')
        s,q=int(r['signal']),int(r['trials'])
        fee,L=int(r['fee8']),int(r['loss8'])
        need(0<=s<=size and 0<=q<=size and 0<=fee<=2*size and
             2*size<=L-fee<=30*size,'unexpected count')
        records[key]=np.array([s/size,q/size,(L-fee)/(8*size),fee/(8*size),L/(8*size)])
    need(len(records)==len(ids)*len(RESTORES)*3*4,'missing cell')
    return records
def report(data,ids,world,n):
    d=read(data,ids)
    def arr(a,b):return np.stack([d[i,world,n,a,b] for i in ids])
    x=arr(0,0)
    print('arm,first_S,trials,physical,fee,loss')
    for label,a,b in [('base',0,0),('pre',1,0),('post',0,1),('both',1,1)]:
        print(label,*[f'{v:.9f}' for v in arr(a,b).mean(axis=0)],sep=',')
    idx=boot(ids)
    print('pre_minus_base,mean,lo95,hi95,negative,tied,positive')
    for key,col in zip(('first_S','trials','physical','fee','loss'),(arr(1,0)-x).T,strict=True):
        row=est(col,idx)
        print(key,*[f'{v:.9f}' if isinstance(v,float) else v for v in row.values()],sep=',')
if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('data',type=Path)
    ap.add_argument('--mode',choices=('dev','confirm'),default='dev')
    ap.add_argument('--world',choices=RESTORES,default='storm_repair')
    ap.add_argument('--window',choices=(32,128,256),type=int,default=128)
    args=ap.parse_args()
    report(args.data,roster(args.mode),args.world,args.window)
