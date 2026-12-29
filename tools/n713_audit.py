"""Validate settled actions, complete snapshots and paired interventions independently of scoring."""
import argparse
from base64 import b64decode
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from itertools import repeat
from pathlib import Path

from ant.n5run import atomic
from ant.n73.experiment import canonical
from ant.n713 import agent, world
from ant.n713.experiment import table_sha, unpack, verify
from ant.n713.trial import BLOCK, FORKS, LAST_TRIGGER, STEPS, SWITCH, WORLDS, episode, need, seeds


def decoded(trace, tri, size):
    a, b = (c.encode("ascii") for c in trace[:2])
    r1, r2 = (bytes.fromhex(c) for c in trace[2:])
    need(len(a)==len(b)==len(r1)==len(r2)==size and set(a+b)<=set(b"012" if tri else b"0123"), "action ledger")
    return a,b,r1,r2


def settle(name, row, a, b, u, v):
    fee = world.fee(name,row,b,2)
    need(u == 16-world.fee(name,row,a,1) and v == 16+world.outcome(name,row,a,b), "recorded rewards")
    A,B = row.roles[a], row.roles[b]
    risk = row.risk
    signal, latch, wait = A==world.S, B==world.B, B==world.W
    return (48-u-v,32-v-fee,16-u,fee,16 if name=="flat" else 8+16*risk,
            int(signal),int(A==world.X),int(fee>0),int(u<16 and fee>0),int(signal and (latch if risk else wait)),
            int(signal and risk),int(signal and risk and latch),int(signal and not risk),int(signal and not risk and wait),
            int(a==b and fee>0),int(not risk and fee>0),int(latch))


def trace_audit(offers, label, trace, blocks):
    seed, name, arm = label
    need(tuple(trace[:3])==label, ("ledger key", label))
    a,b,r1,r2 = decoded(trace[3:], name=="tri", STEPS)
    sums = []
    for i,row in enumerate(offers):
        sums.append(settle(name,row,a[i]-48,b[i]-48,r1[i],r2[i]))
        if (i+1) % BLOCK == 0:
            k = blocks[i//BLOCK]
            need(tuple(k[:4])==(*label,i+1), ("block key",label,i+1))
            need(tuple(map(sum,zip(*sums)))==tuple(k[4:14]+k[15:22]), ("block ledger",label,i+1))
            sums.clear()
    return a,b,r1,r2


def fork_audit(seed,tape,signature,traces,counts,forks,signer):
    missing = []
    for arm, counter, log in zip(FORKS,counts,forks,strict=True):
        first, second, r1, r2 = traces[arm]
        trigger = next((j for j,e in enumerate(tape[:LAST_TRIGGER],1)
                        if e.roles[first[j-1]-48]==world.S and not e.risk),0)
        need(tuple(counter[:3])==(seed,arm,trigger) and tuple(log[:4])==(seed,arm,trigger,signature), "trigger location")
        if not trigger:
            need(not any(counter[3:]) and not any(log[4:]), "unexpected result for an unavailable intervention")
            missing.append((seed,arm))
            continue
        net = agent.p.empty()
        for t,e in enumerate(tape[:trigger-1],1):
            result = episode(net,"tri",arm,e,t,observe=False)
            i = t-1
            need(result[:4]==(first[i]-48,second[i]-48,r1[i]-16,r2[i]-16), (seed,arm,"natural prefix",t))
        image = b64decode(log[5], validate=True)
        sha = sha256(image).hexdigest()
        need(image==agent.p.image(net) and str(counter[3])==sha==log[4], (seed,arm,"fork image"))
        totals = []
        for (name, role),(flag,*ledger,final_sha) in zip((("buy",world.S),("wait",world.W)),log[6],strict=True):
            need(name==flag and len(final_sha)==64,"fork label")
            a,b,u,v = decoded(ledger,True,STEPS-trigger+1)
            e = tape[trigger-1]
            need(a[0]==first[trigger-1] and e.roles[b[0]-48]==role, "forced second choice")
            early = late = cost = 0
            for i,e in enumerate(tape[trigger-1:]):
                metrics = settle("tri",e,a[i]-48,b[i]-48,u[i],v[i])
                hit = e.roles[b[i]-48]==world.S
                early += int(0<i<=32 and hit)
                if i+trigger>1792:
                    late += hit
                    cost += metrics[0]
            totals.extend((early,late,cost))
            signer.update(canonical((seed,arm,trigger,sha,flag,final_sha))+b"\n")
        need(totals==counter[4:], (seed,arm,"fork counters"))
    return missing


def worker(seed, folder):
    rows = unpack(folder/"checkpoints"/f"{seed}.json.gz",seed)
    blocks, traces, images, tapes = (iter(rows[k]) for k in ("blocks","decisions","snapshots","tapes"))
    proof = sha256()
    missing = []
    for name,arms in WORLDS.items():
        offers = world.tape(seed,name)
        packed = canonical(offers)
        sig = sha256(packed).hexdigest()
        rec = next(tapes)
        need(tuple(rec[:3])==(seed,name,sig) and canonical(rec[3])==packed, (seed,name,"tape"))
        proof.update(canonical(rec[:3])+b"\n")
        selected = {}
        for arm in arms:
            label = seed,name,arm
            windows = [next(blocks) for _ in range(STEPS//BLOCK)]
            trace = trace_audit(offers,label,next(traces),windows)
            if name=="tri" and arm in FORKS:
                selected[arm] = trace
            if arm=="parts":
                parent = trace,windows
            if arm in ("hold","no_clock"):
                need([r[3:] for r in windows[:16]]==[r[3:] for r in parent[1][:16]] and
                     all(x[:SWITCH]==y[:SWITCH] for x,y in zip(trace,parent[0],strict=True)), (label,"prefix"))
            if arm=="hold":
                need(len({r[-1] for r in windows[15:]})==1, (label,"held writes"))
            if arm=="yoked":
                need(trace[0]==parent[0][0] and trace[2]==parent[0][2], (label,"first commands and fees"))
            for b in windows:
                snap = next(images)
                need(tuple(snap[:6])==(*label,b[3]+1,sig,b[-1]), (label,"snapshot index",b[3]))
                raw = agent.p.image(agent.restore(b64decode(snap[6],validate=True)))
                need(sha256(raw).hexdigest()==b[-1], (label,"snapshot image",b[3]))
                proof.update(canonical(snap[:6])+b"\n")
        if name=="tri":
            missing.extend(fork_audit(seed,offers,sig,selected,rows["challenge"],rows["forks"],proof))
    need(all(next(it,None) is None for it in (blocks,traces,images,tapes)), "unpaired records")
    return proof.digest(),missing


def run(folder,out,split,archive,workers):
    logs = verify(folder,split)
    if archive:
        for f in ("blocks.csv.gz","decisions.csv.gz","challenge.csv"):
            original = archive/("results" if f=="challenge.csv" else "data")/f
            need(table_sha(original)==logs[f]["sha256"], ("archive differs",f))
    need(not out.exists(),"use a new audit output")
    proof = sha256()
    missing = []
    with ProcessPoolExecutor(workers) as pool:
        for n,(h,unavailable) in enumerate(pool.map(worker,seeds(split),repeat(folder)),1):
            proof.update(h)
            missing.extend(unavailable)
            if n%8==0:
                print("Audited",n,flush=True)
    atomic(out,dict(split=split,journals=logs,restored_sha256=proof.hexdigest(),
                    episodes=logs["blocks.csv.gz"]["rows"]*BLOCK,snapshots=logs["snapshots.jsonl.gz"]["rows"],
                    fork_pairs=logs["challenge.csv"]["rows"]-len(missing),missing=missing))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--split",required=True,choices=("dev","confirm"))
    p.add_argument("--archive",type=Path)
    p.add_argument("--workers",type=int,default=6)
    a = p.parse_args()
    run(a.folder,a.out,a.split,a.archive,a.workers)
