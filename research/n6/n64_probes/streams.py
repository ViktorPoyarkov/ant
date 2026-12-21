"""Recreate the unchanged N6.4 gate and expose ports to diagnostic receivers only."""
from pathlib import Path
import sys,json
sys.path.insert(0,str(Path.cwd()))
from ant.n64.world import prepare,worlds
from ant.n63.world import prepare as original
from ant.n6.world import trace
from ant.n6.policy import guarded
from ant.n64.receiver import tape

CFG=json.loads(Path('configs/n6/field-confirm.json').read_text())
PILOT=range(98000,98064)
HISTORY=range(96000,96256)

def stream(p,path):
    e=p.env
    i=e.site
    rec=trace(e,p.banks[i],path)
    sent=guarded(rec,(64,4,0)).messages
    frames,info=tape(p,p.links,{i:rec},{i:sent})
    info.update(tape_sha256=e.signature,inputs_sha256=rec.digest,site=i,switch=e.start,back=e.back)
    result=[]
    for t,(group,truth,masks) in enumerate(frames):
        j=t-len(e.calibration)
        states=p.baseline[j] if j>=0 else p.calibration[t]
        expanded=[]
        for (field,flags),r in zip(group,p.links[i],strict=True):
            wires=tuple(sent[j] if j>=0 and q==i else states[q][1] for q in p.links[r])
            expanded.append((field,flags,wires))
        result.append((expanded,truth,masks))
    return result,info

def generate(seed):
    if seed in HISTORY:
        p=original(CFG,seed,'balanced')
        return {'balanced_ABA':stream(p,'ABA')}
    envs=worlds(CFG,seed)
    out={}
    for name in ('balanced','mixed','rare','equal'):
        p=prepare(CFG,envs[name])
        for path in (('ABA','AAA') if name in ('balanced','mixed') else ('ABA',)):
            out[name+'_'+path]=stream(p,path)
    return out
