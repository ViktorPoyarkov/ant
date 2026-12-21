"""Slow independent scalar replay of selected forks including the split block."""
import argparse
import json
from pathlib import Path
from types import SimpleNamespace
from analyze import read
from ant.n67.sender import play
from ant.n6.gate import mistakes
from forks import MASK,Prefix

def direct(data,row,decision):
    t=int(row["first_end"])//64+int(row["action"]=="rescue")
    s=int(row["source"])
    chunks=data["chunks"][str(s)]
    # Reset the sender to the forced rule in the first chunk, but preserve that
    # chunk's actual candidate by prepending a no-op comparison.
    start=int(decision["candidate"])
    artificial=(start,[0]*8,0,(0,0))
    rec=SimpleNamespace(chunks=[artificial]+chunks[t:t+16]+[artificial])
    packed=play(rec,"repeat").messages
    alt=[tuple((x>>(64*(i%2)))&MASK for x in packed[i//2]) for i in range(1,17)]
    base=play(SimpleNamespace(chunks=chunks),"repeat").messages
    local=0
    for i,msg in enumerate(alt):
        y=chunks[t+i][3]
        old=tuple((x>>(64*((t+i)%2)))&MASK for x in base[(t+i)//2])
        local+=mistakes(old,y)-mistakes(msg,y)
    assert local==int(row["local"])
    targets=[(i,line.index(s)) for i,line in enumerate(data["links"]) if s in line]
    results=[]
    for change in (False,True):
        brier=pos=neg=0.
        for i,k in targets:
            r=Prefix()
            for j,(group,y) in enumerate(data["seq"]):
                block=j-6
                if 128*block>=64*t+1024:
                    break
                wires,cues=group[i]
                wires=[list(p) for p in wires]
                r.reset()
                if 2*block+1>=t:
                    for bit in range(128):
                        u=128*block+bit-64*t
                        if u>=1024:
                            break
                        if change and u>=0:
                            for c,v in enumerate(alt[u//64]):
                                wires[k][c]=(wires[k][c]&~(1<<bit))|(((v>>(u%64))&1)<<bit)
                        single=[[(x>>bit)&1 for x in p] for p in wires]
                        values=r.tick(single,[(x>>bit)&1 for x in cues])
                        if u>=0:
                            for c,p in enumerate(values):
                                hit=(y[c]>>bit)&1
                                error=(p-hit)**2
                                brier+=error
                                if c==0:
                                    if hit:
                                        pos+=error
                                    else:
                                        neg+=error
                r.update_counts(r.forecast(wires,cues,8),wires,y)
        results.append((brier/2048,pos,neg))
    for x,y,key in zip(*results,("brier","pos_sum","neg_sum"),strict=True):
        assert abs((x-y)/len(targets)-float(row[key]))<1e-10

if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("cache",type=Path)
    cli.add_argument("out",type=Path)
    args=cli.parse_args()
    def key(r):
        return tuple(r[k] for k in ("seed","world","source","first_end"))
    d={key(r):r for r in read(args.out/"decisions.csv")}
    covered=set()
    for r in read(args.out/"effects.csv"):
        tag=(r["world"],r["action"],(int(r["first_end"])//64+int(r["action"]=="rescue"))%2,r["focus"])
        if tag in covered or r["horizon"]!="1024" or abs(float(r["brier"]))<1e-8:
            continue
        data=json.loads((args.cache/(r["seed"]+"_"+r["world"]+".json")).read_text())
        direct(data,r,d[key(r)])
        covered.add(tag)
    assert len(covered)==16
    print("Matched 16 scalar forks")
