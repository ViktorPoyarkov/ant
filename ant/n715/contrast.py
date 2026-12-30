"""Additional within-network contrasts. Values here are oriented as effects on loss."""
from .analyse import *
from .mix import values
def contrast(data,ids):
    controls={}
    for r in reader(data/'switch.csv'):
        if int(r['n'])!=128:continue
        i,w,a,c0=int(r['seed']),r['world'],int(r['pre']),int(r['post'])
        controls[i,w,a,c0]=int(r['loss8'])/1024
    g={}
    for r in reader(data/'phases.csv'):
        i,w,a,b,c0=int(r['seed']),r['world'],int(r['before']),int(r['during']),int(r['after'])
        need(i in ids and w in ('repair','storm_repair') and {a,b,c0} <= {0,1} and (i,w,a,b,c0) not in g,'phase keys')
        need((int(r['start']),int(r['repair']))==times(i)[::2],'split')
        out=int(r['loss8'])/1024
        need(.25<=out<=4,'episode range')
        if a==b:need(out==controls[i,w,a,c0],'shared sequence')
        g[i,w,a,b,c0]=out
    need(len(g)==16*len(ids),'phases')
    subsets=values(data,ids)
    results=[]
    for i in ids:
        w='storm_repair'
        def delta(name):return controls[i,name,1,1]-controls[i,name,0,0]
        def phase(a,b):return (g[i,w,a,b,0]+g[i,w,a,b,1])/2
        initial=(phase(1,0)-phase(0,0)+phase(1,1)-phase(0,1))/2
        downtime=(phase(0,1)-phase(0,0)+phase(1,1)-phase(1,0))/2
        z=subsets[i,w,0];root=float(z['root_value'][0]);row=float(z['row_value'][0])
        results.append(dict(seed=i,noise_delta=delta(w)-delta('repair'),root=root,row=row,
               majority=root+row-float(z['all'][0])/2,initial=initial,downtime=downtime))
    return results
def main(data,out):
    res=contrast(data,DEV);q=boot()
    save(out/'contrast_raw.csv',res)
    save(out/'contrast.csv',[dict(term=k,**est([r[k] for r in res],q)) for k in list(res[0])[1:]])
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('data',type=Path);ap.add_argument('out',type=Path)
    args=ap.parse_args();main(args.data,args.out)
