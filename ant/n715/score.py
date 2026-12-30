"""Score already created, complete tables. This program does not generate new tapes."""
from .analyse import *
from .effects import branch_rows
from .switch import RESTORES
from .contrast import contrast
import json,math
SPEC=json.loads((ROOT/'protocol.json').read_text(encoding='ascii'))
def roster(mode):
    need(mode in ('dev','confirm'),'mode')
    if mode=='dev':return DEV
    first,end=SPEC['reserved'];ids=range(first,end+1)
    need(len(ids)==SPEC['n']==256 and not set(ids).intersection((*DEV,*PAST)),'allocation')
    return ids
def switches(data,ids,g):
    table={};names={(0,0):'base',(0,1):'post',(1,0):'pre',(1,1):'both'}
    for v in reader(data/'switch.csv'):
        i,w,n=int(v['seed']),v['world'],int(v['n'])
        a,b=int(v['pre']),int(v['post'])
        need(i in ids and w in RESTORES and n in (32,128,256) and (a,b) in names,'intervention')
        k=i,w,n,names[a,b]
        need(k not in table and int(v['until'])==times(i)[1 if w=='wake' else 2],'edge')
        u=int(v['loss8'])/(8*n);need(.25<=u<=4.5,'cost')
        table[k]=u
        if a==b and n==128:need(u==g[i,w,('static50','free_only')[a],'after1' if w=='wake' else 'after2']['loss'],'endpoint')
    need(len(table)==len(ids)*36,'switch coverage')
    return table
def limits(rows,cols):
    B=SPEC['draws'];alpha=SPEC['alpha']/len(rows);size=len(cols[0])
    indices=boot(range(size),B,SPEC['rng']);loc=math.ceil((1-alpha)*B)-1
    for r,v in zip(rows,cols):
        if min(v)==max(v):
            cap=400 if r['left'].startswith('fork.') or r['right'].startswith('fork.') else 4.5
            if r['right'].startswith('contrast.'):cap=12
            if r['id'] in ('R13','R15','R16','R17','R18','Q1','Q2','P1','P2','P3'):cap=1
            upper=v[0]+(cap-v[0])*(1-alpha**(1/size))
        else:
            upper=np.partition(v[indices].mean(axis=1),loc)[loc]
        r.update(upper=float(upper),passed=int(upper<r['limit']))
def compute(mode,data):
    need(tuple(SPEC['original_modes'])==MODES and tuple(SPEC['additional_modes'])==ARMS
       and tuple(SPEC['original_worlds'])==WORLDS and tuple(SPEC['additional_worlds'])==ALL
       and SPEC['bands']=={k:list(v) for k,v in BANDS.items()},'protocol')
    ids=roster(mode);g=windows(data,ids);cnt=events(data,g,ids);pairs=interventions(data,ids)
    z=switches(data,ids,g);f=branch_rows(data,ids)
    need(len(cnt)==len(f) and all(f[k][64]['count']==n for k,n in cnt.items()),'branches')
    extra=contrast(data,ids)
    def get(key):
        if key=='zero':return np.zeros(len(ids))
        v=key.split('.')
        if v[0]=='contrast':return np.array([r[v[1]] for r in extra])
        if v[0]=='early':return np.array([pairs[i,v[1]]['gap'] for i in ids])
        if v[0]=='fork':
            return np.array([fmean(f[i,w,v[2]][64][v[3]] for w in pooled(v[1])) for i in ids])
        if v[0]=='switch':return np.array([z[i,v[1],128,v[2]] for i in ids])
        return vec(g,ids,*v)
    rows=[];cols=[]
    for block,k,left,right,limit in SPEC['comparisons']:
        x=get(left)-get(right);cols.append(x)
        rows.append(dict(block=block,id=k,left=left,right=right,limit=limit,mean=float(x.mean()),
            below=int(sum(x<0)),equal=int(sum(x==0)),above=int(sum(x>0))))
    need(len(rows)==len({r['id'] for r in rows})==46,'comparisons')
    if mode=='confirm':limits(rows,cols)
    return rows
if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('mode',choices=('dev','confirm'))
    ap.add_argument('data',type=Path);ap.add_argument('dest',type=Path)
    v=ap.parse_args();save(v.dest,compute(v.mode,v.data))
