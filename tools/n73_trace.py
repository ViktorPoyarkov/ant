"""Reproduce the two A4 extremes and log changes in local comparative confidence."""
import argparse
import csv
from pathlib import Path

from ant.n2.readout_experiment import read as json_read
from ant.n4.common import compare
from ant.n73.memory import LOSS_SCALE, addresses, read
from ant.n73.primary import Trial
from ant.n73.world import World, packets
from ant.pilot import dump

WORLD = "A_to_B"


def trace(seed):
    w = World(seed)
    trial = Trial(w, WORLD)
    events = [w.first(), *w.sequence(WORLD+"/stable", "A"), *w.sequence(WORLD+"/switch","B")]
    frames = {pat:tuple(packets(frame,0) for frame in w.probes(WORLD+"/trace",pat)) for pat in ("10","01")}
    points = []
    example = {"first":None,"shorter":None}
    for step, event in enumerate(events):
        n=step+1
        local=packets(event.frame,n)
        tickets=[c.begin(g,n,n*8) for c,g in zip(trial.cells,local,strict=True)]
        prediction=trial.reader()(local,3)
        tests=supported=opposed=0
        target=LOSS_SCALE*event.delta
        for ticket in tickets:
            if not ticket.predictions or ticket.predictions[0] is None:
                continue
            for guess in ticket.predictions[1:]:
                if guess is not None:
                    tests += 1
                    supported += abs(target-guess)<abs(target-ticket.predictions[0])
                    opposed += abs(target-guess)>abs(target-ticket.predictions[0])
        trial.learn(event)
        row=dict(seed=seed, episode=step, event=n, pattern=event.pattern, delay=event.delay,
                 effect=event.delta, pre_N=w.d*prediction[0], pre_G=w.d*prediction[1],
                 pre_H=w.d*prediction[2], compared=tests, pair_better=supported, short_better=opposed)
        for pat, visible in frames.items():
            eligible, short, pair, all_votes = 0, 0.0, 0.0, 0
            for frame in visible:
                for i,(c,g) in enumerate(zip(trial.cells,frame,strict=True)):
                    _, observed=read(c,g,n,diagnostics=True)
                    for address, enabled, count, advantage, confidence in observed:
                        all_votes+=1
                        eligible+=enabled
                        short+=confidence if advantage<0 else 0
                        pair+=confidence if advantage>0 else 0
                        if enabled and advantage<0 and example["shorter"] is None:
                            example["shorter"]=dict(seed=seed, episode=step, query=pat,
                                  cell=i, address=address, compared=count, advantage=advantage,
                                  weight=confidence, prior_group=g,
                                  short_events=[t for t,_,_,_ in c.records((g&7)-1,n)],
                                  pair_events=[t for t,_,_,_ in c.records(address,n)])
            row[f"eligible_{pat}"]=eligible
            row[f"candidates_{pat}"]=all_votes
            row[f"short_weight_{pat}"]=short/max(1,all_votes)
            row[f"pair_weight_{pat}"]=pair/max(1,all_votes)
        if step==0:
            example["first"]=dict(row, addresses=sum(len(addresses(g)) for g in local),
                                  issued_nonempty=sum(p is not None for t in tickets for p in t.predictions))
        points.append(row)
    return points,example


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("summary",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--check",action="store_true")
    args=p.parse_args()
    selected=json_read(args.summary)["extremes"]
    results=[]
    examples={}
    for label in ("min","max"):
        seed=selected[label]["seed"]
        detail, notes=trace(seed)
        examples[label]=dict(seed=seed,A4=selected[label]["A4"],**notes)
        results.extend(dict(extreme=label,**r) for r in detail)
    if args.check:
        with (args.out/"extremes.csv").open(encoding="utf8",newline="") as f:
            loaded=list(csv.DictReader(f))
        compare([{k:str(v) for k,v in r.items()} for r in results],loaded)
        compare(examples,json_read(args.out/"extremes.json"))
    else:
        args.out.mkdir(exist_ok=False,parents=True)
        with (args.out/"extremes.csv").open("x",encoding="utf8",newline="") as f:
            writer=csv.DictWriter(f,fieldnames=list(results[0]),lineterminator="\n")
            writer.writeheader()
            writer.writerows(results)
        dump(args.out/"extremes.json",examples)
    print("Explained two A4 extremes on their original timeline,",len(results),"episodes")


if __name__=="__main__":
    main()
