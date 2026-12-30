"""Read complete trajectory tables. Aggregate differences within each network before uncertainty."""
from .quiet import *
from .effects import BANDS,pooled,boot,est,fmean,BRANCH_ARMS,EPOCHS
QF=('quiet','thin','price','relative','free_only')
def tags(name,i):
    return split_windows(i,'repair' if name=='storm_repair' else name)
def windows(data,ids=DEV):
    abc={};ids=set(ids)
    for basename,modes,names in [('',MODES,WORLDS),('quiet_',ARMS,ALL)]:
        seen=set()
        for r in reader(data/(basename+'windows.csv.gz')):
            i=int(r.pop('seed'));w=r.pop('world');m=r.pop('mode');t=r.pop('window')
            k=i,w,m,t;need(k not in seen and i in ids and w in names and m in modes,'key')
            seen.add(k);x={k:int(v) for k,v in r.items()};n=x['n']
            need((x['start'],x['start']+n)==tags(w,i)[t],'range')
            need(x['cost']==x['physical']+x['fee1']+x['fee2'] and 2*n<=x['physical']<=30*n,'balance')
            need(0<=x['first']<=n-x['junk']<=n and 0<=x['chain']<=x['first'] and
                0<=x['fee1']<=5*n and 0<=x['terminal']<=n and x['terminal']<=x['fee2']<=5*x['terminal'],'metrics')
            need(0<=x['tried']<=x['eligible']<=n and 0<=x['permit']<=n,'frequency')
            if m in ('early','lottery','ticket') and t=='full':
                need(x['eligible']//4<=x['tried']<=(x['eligible']+3)//4,'quota')
            out=dict(loss=x['cost']/(8*n),physical=x['physical']/(8*n),fee=(x['fee1']+x['fee2'])/(8*n),
                fee1=x['fee1']/(8*n),fee2=x['fee2']/(8*n),net=(x['first']-x['junk'])/n,
                error=x['error']/(n*1024),instant=x['instant']/(8*n),
                **{label:x[label]/n for label in ('first','junk','terminal','chain','eligible','tried','root_alt','permit','alarm','lock')})
            if k in abc:
                need(m in ('static50','greedy') and all(out[f]==abc[k][f] for f in out if f!='permit'),'shared anchor')
            else:abc[k]=out
        need(len(seen)==len(modes)*sum(len(tags(w,i)) for i in ids for w in names),'complete windows')
    return abc
def events(data,g,ids=DEV):
    roster=set(ids);expected_counts={}
    for prefix,modes,names in [('',MODES,WORLDS),('quiet_',ARMS,ALL)]:
        seen=set();tapes={};once={}
        for r in reader(data/(prefix+'trace.csv.gz')):
            i=int(r['seed']);name,m=r['world'],r['mode'];k=i,name,m
            need(i in roster and name in names and m in modes and k not in seen,'trace')
            seen.add(k)
            need(all(len(bytes.fromhex(r[x]))==32 for x in ('tape','journal','states')),'digests')
            need(tapes.setdefault((i,name),r['tape'])==r['tape'],'tape')
            code=np.frombuffer(bytes.fromhex(r['choices']),dtype='u1')
            flags=np.frombuffer(bytes.fromhex(r['flags']),dtype='u1')
            need(len(code)==N and len(flags)==N//4,'compressed sizes')
            permit,alarm=np.unpackbits(flags.reshape(-1,2),axis=0,bitorder='little').T
            a,b,u,v=[(code>>j)&3 for j in (0,2,4,6)]
            if name=='tri':need(max(x.max() for x in (a,b,u,v))<3,'tri')
            if m!='unit':need(np.array_equal(b,np.where(permit,v,u)),'branch')
            if m=='rise':need(np.array_equal(permit,alarm),'rise')
            if m=='quiet':need(np.array_equal(permit,1-alarm),'quiet')
            if m=='free_only':need(np.all(permit+alarm>=1),'cost')
            if m in ('rise','quiet'):once[i,name]=int(permit.sum())
            if m in ('shuffle','permute'):need(int(permit.sum())==once[i,name],'assigned quota')
            if m in ('ticket','lottery','early'):
                use=(b!=u)[v!=u]
                full=(len(use)//4)*4
                need(np.all(use[:full].reshape(-1,4).sum(axis=1)==1) and use[full:].sum()<=1,'tickets')
            if not prefix and m in BRANCH_ARMS:expected_counts[k]=int((v[:-64]!=u[:-64]).sum())
            for tag,(lo,hi) in tags(name,i).items():
                z=g[i,name,m,tag];n=hi-lo
                need(int((b[lo:hi]!=u[lo:hi]).sum())==round(z['tried']*n) and int((u[lo:hi]!=v[lo:hi]).sum())==round(z['eligible']*n)
                 and round(z['permit']*n)==int(permit[lo:hi].sum()) and round(z['alarm']*n)==int(alarm[lo:hi].sum()),'window')
        need(len(seen)==len(ids)*len(names)*len(modes),'roster')
    return expected_counts
def interventions(data,ids=DEV):
    k={}
    for prefix,modes in [('',FORKS),('quiet_',QF)]:
        for r in reader(data/(prefix+'pairs.csv')):
            i,m=int(r['seed']),r['mode']
            need(i in ids and m in modes and (i,m) not in k and 1<=int(r['trigger'])<=1760,'intervention')
            s=int(r['S']);t=int(r['W'])
            need(0<=s<=256 and 0<=t<=256 and all(len(bytes.fromhex(r[f]))==32 for f in ['logS','logW','stateS','stateW']),'fork data')
            k[i,m]=dict(buy=s/256,wait=t/256,gap=(s-t)/256,absolute=abs(s-t)/256)
    need(len(k)==len(ids)*(len(FORKS)+len(QF)),'pair count')
    return k
def vec(g,ids,w,m,t,k):
    return np.array([fmean(g[i,h,m,t][k] for h in pooled(w)) for i in ids])
def mean_dict(x):
    return {key:fmean(row[key] for row in x) for key in x[0]}
def main(data,out):
    g=windows(data);a=interventions(data);stats=[];q=boot()
    for w in (*ALL,*BANDS):
        slots=tags(w,DEV[0]) if w in ALL else {'full':0,'end':0}
        for tag in slots:
            for m in dict.fromkeys(MODES+ARMS):
                if (DEV[0],pooled(w)[0],m,tag) not in g:continue
                stats.append(dict(world=w,window=tag,mode=m,
                             **mean_dict([g[i,h,m,tag] for h in pooled(w) for i in DEV])))
    save(out/'pilot.csv',stats)
    pairs=[('rise','static50'),('rise','shuffle'),('rise','fall'),('ticket','lottery'),('ticket','early'),
           ('rise','greedy'),('quiet','static50'),('quiet','permute'),('quiet','greedy'),('free_only','static50'),
           ('free_only','quiet'),('free_only','cost_always'),('free_only','cost_permute'),('free_only','greedy'),
           ('free_only','parts'),('free_only','no_transfer'),('static50','parts')]
    diffs=[]
    for w in (*ALL,*BANDS):
        s=[('full','loss'),('full','fee'),('full','tried'),('end','first'),('end','net'),('end','loss')]
        if w in ALL:
            s.extend((t,'fee' if t=='disabled' else 'loss') for t in tags(w,DEV[0]) if t.startswith('after') or t=='disabled')
        for tag,k in s:
            for m,r in pairs:
                if any((DEV[0],pooled(w)[0],z,tag) not in g for z in (m,r)):continue
                vals=vec(g,DEV,w,m,tag,k)-vec(g,DEV,w,r,tag,k)
                diffs.append(dict(world=w,window=tag,metric=k,mode=m,ref=r,**est(vals,q)))
    save(out/'paired.csv',diffs)
    save(out/'pairs.csv',[dict(mode=m,**mean_dict([a[i,m] for i in DEV])) for m in (*FORKS,*QF)])
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('data',type=Path);ap.add_argument('out',type=Path)
    z=ap.parse_args();main(z.data,z.out)
