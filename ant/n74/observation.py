"""Frozen network measurements, matched shuffle control, and failure reconstruction."""
from copy import deepcopy
from statistics import fmean

from ant.n71.memory import DEPTH
from ant.n73.memory import addresses
from ant.n73.primary import fingerprint, wire_bytes
from ant.n73.world import packets, stream

from . import readout as ro


def address_records(cell, group, time, cache):
    return [cache[a] if a in cache else remember(cache,a,cell.records(a,time))
            for a,_ in addresses(group)]


def remember(cache, key, value):
    cache[key]=value
    return value


def cutoff(arm, w_threshold):
    return .15 if arm=="H15" else w_threshold if arm=="H_W" else .10


def rejected(z, effect, limit):
    return effect*z < limit if effect else abs(z)>=limit


def sign_wrong(z, effect):
    return effect*z<=0 if effect else z!=0


def network_mean(values):
    # Preserve the original N7.3 order and its rounding. Builtin sum on
    # recent CPython releases compensates roundoff.
    total=0.0
    for value in values:
        total+=value
    return total/16


def context_class(query, sample):
    if not query & 7:
        return "query_missing"
    if (query & 7)!=(sample & 7):
        return "own_mismatch"
    known = 0
    for shift in (3,6,9,12):
        a,b=(query>>shift)&7,(sample>>shift)&7
        if a and b:
            if a!=b:
                return "port_conflict"
            known+=1
    return "compatible" if known>=2 else "too_few_shared_ports"


def support(cell, number, query, record, history, recent):
    if record is None:
        return "no_measured_effect"
    when,_,frame=record
    original=frame[number]
    if not original:
        return "own_missing_when_measured"
    keys={a for a,_ in addresses(query)} & {a for a,_ in addresses(original)}
    if not keys:
        return context_class(query,original) if not query & 7 else "outside_current_addresses"
    present=any(cell.born[j]==when for a in keys for j in range(a*DEPTH,(a+1)*DEPTH))
    if not present:
        return "overwritten"
    if not any(r[0]==when for r in history):
        return "expired"
    status=context_class(query,original)
    if status!="compatible":
        return status
    return "one_of_two_latest" if when in recent else "older_compatible"


def explain(cells, snap, query, pred, released):
    """All these labels are added only after the forecasts have been saved."""
    now=snap.model.episode
    result=[]
    for index,(cell,group,taken) in enumerate(zip(cells,query,pred,strict=True)):
        live=ro.histories(cell,group,now)
        events=ro.chronological(live)
        context=[r for r in events if ro.compatible(group,r[2])]
        recent={r[0] for r in context[:2]}
        pair_evidence=[]
        for (_,port),records in zip(addresses(group)[1:],live[1:],strict=True):
            first,second=ro.latest_two(records)
            pair_evidence.append([port,*[[now-r[0],r[1]] for r in (first,second) if r]])
        h=taken.values[ro.INDEX["H"]]
        z=taken.values[ro.INDEX["tri"]]
        result.append(dict(cell=index,code=group,h=h,tri=z,pair_zero=int(taken.pair_zero),
                           gate=int(taken.gate), compatible=len(context),
                           newest=[(now-r[0],r[1]) for r in context[:2]],
                           pair_latest=pair_evidence,
                           first=support(cell,index,group,snap.first,events,recent),
                           first_single=support(cell,index,group,snap.first_single,events,recent),
                           release_this_cell=released[index]))
    return result


class OpenSnapshot:
    """External experiment bookkeeping. No cache or random state is stored by a cell."""
    def __init__(self, snap, w_threshold, archive_oracle=None):
        self.snap=snap
        self.model=snap.model
        self.time=self.model.episode
        self.threshold=w_threshold
        tag=f"{snap.case}/{snap.segment}/{snap.step}"
        self.shuffle=stream(self.model.w.seed,"N74/context-shuffle/"+tag)
        self.ties=stream(self.model.w.seed,"N74/matched-ties/"+tag)
        self.memo=[{} for _ in self.model.cells]
        self.live=[{} for _ in self.model.cells]
        self.archive_oracle=archive_oracle
        self.clone=None
        self.oracle_reads=0

    def read(self, sequence):
        row=[]
        for cell,q,cache,live in zip(self.model.cells,sequence,self.memo,self.live,strict=True):
            if q not in cache:
                states=address_records(cell,q,self.time,live)
                value=ro.study(cell,q,self.time,self.shuffle,states)
                if q and self.archive_oracle is not None:
                    if value.values != tuple(self.archive_oracle(cell,q,self.time)):
                        raise ValueError("N7.4 readout differs from the supplied pilot")
                    self.oracle_reads+=1
                cache[q]=value
            row.append(cache[q])
        return row

    def counterfactual(self, sequences):
        """Lift every gate on a read-only copy and use H on the same input."""
        if self.clone is None:
            self.clone=deepcopy(self.model.cells)
            if fingerprint(self.clone)!=fingerprint(self.model.cells):
                raise ValueError("counterfactual did not start on the original snapshot")
        from ant.n73.memory import read
        return [read(cell,group,self.time)[2] for cell,group in zip(self.clone,sequences,strict=True)]

    def measure(self, audit=True):
        m,snap=self.model,self.snap
        state=fingerprint(m.cells)
        initial=(m.history.hexdigest(),m.rng.getstate(),m.episode)
        stimuli=[]
        reads=[]
        for p in snap.probes:
            for rep,frame in enumerate(p.frames):
                commands=packets(frame,m.episode+1)
                stamp=m.history.copy()
                stamp.update(wire_bytes(("probe",m.episode,snap.step,rep,p.pattern,frame)))
                stimuli.append((p,rep,commands,stamp.hexdigest()))
                reads.append(self.read(commands))
        # Match the number of actual nonzero votes suppressed per cell on this checkpoint.
        h_idx=ro.INDEX["H"]
        next_matched=[set() for _ in self.model.cells]
        for cell,rows in enumerate(zip(*reads,strict=True)):
            eligible=[(not row.fake_gate,self.ties.random(),i) for i,row in enumerate(rows)
                      if row.pair_zero and row.values[h_idx]!=0]
            count=sum(row.gate and row.values[h_idx]!=0 for row in rows)
            if count>len(eligible):
                raise ValueError("unmatched local suppression")
            next_matched[cell].update(v[2] for v in sorted(eligible)[:count])
        outputs=[]
        errors=[]
        frame_stats=[]
        for j,((p,rep,commands,stamp),votes) in enumerate(zip(stimuli,reads,strict=True)):
            eff=[network_mean(z) for z in zip(*(row.values for row in votes),strict=True)]
            h=eff[h_idx]
            original=h
            fake=network_mean(r.values[h_idx] if not r.fake_gate else 0.0 for r in votes)
            matched=network_mean(r.values[h_idx] if j not in mask else 0.0
                                 for r,mask in zip(votes,next_matched,strict=True))
            eff.extend((fake,matched,original))
            out=dict(seed=m.w.seed,scenario=snap.case,segment=snap.segment,step=snap.step,pattern=p.pattern,
                     rep=rep,d=m.w.d,truth=p.effect,tape_sha256=stamp)
            out.update(zip(ro.ARMS,eff,strict=True))
            outputs.append(out)
            lost=bool(p.effect and not rejected(h,p.effect,.10)
                      and rejected(eff[ro.INDEX["tri"]],p.effect,.10))
            if audit and lost and snap.segment=="return":
                restored=self.counterfactual(commands)
                if network_mean(restored)!=h:
                    raise ValueError("lifting all gates differs from H")
                z=[v.values[ro.INDEX["tri"]] for v in votes]
                single=[network_mean(a if i==k else v for k,(a,v) in enumerate(zip(restored,z,strict=True)))
                        for i in range(16)]
                for c in explain(m.cells,snap,commands,votes,single):
                    row={k:v for k,v in out.items() if k not in ro.ARMS}
                    row.update(state_sha256=state,net_h=h,net_tri=out["tri"],net_released=network_mean(restored),
                               first_when=snap.first[0] if snap.first else None,
                               first_single_when=snap.first_single[0] if snap.first_single else None,
                               **c)
                    errors.append(row)
            frame_stats.append(dict(seed=m.w.seed,scenario=snap.case,segment=snap.segment,step=snap.step,
                          pattern=p.pattern,rep=rep,
                          p_cells=sum(r.pair_zero for r in votes),
                          tri_suppressed=sum(r.gate and r.values[h_idx]!=0 for r in votes),
                          shuffled_suppressed=sum(r.fake_gate and r.values[h_idx]!=0 for r in votes),
                          matched_suppressed=sum(j in ss for ss in next_matched),
                          eligible_with_first=sum(r.first_visible and r.values[h_idx]!=0 for r in votes),
                          suppressed_with_first=sum(r.first_visible and r.gate and r.values[h_idx]!=0 for r in votes),
                          H_hit=int(bool(p.effect) and not rejected(h,p.effect,.10)),
                          lost=int(lost)))
        if sum(v["tri_suppressed"] for v in frame_stats)!=sum(v["matched_suppressed"] for v in frame_stats):
            raise ValueError("matched control changed the total local suppression count")
        if self.clone is not None and fingerprint(self.clone)!=state:
            raise ValueError("counterfactual changed the snapshot copy")
        if fingerprint(m.cells)!=state or (m.history.hexdigest(),m.rng.getstate(),m.episode)!=initial:
            raise ValueError("evaluation changed the memory or learning streams")
        return outputs, errors, frame_stats


def group_stats(raw, w_threshold, with_segment=True):
    data={}
    for r in raw:
        key=r["seed"],r["scenario"],r["segment"],r["step"],r["pattern"]
        data.setdefault(key,[]).append(r)
    out=[]
    for (seed,case,segment,step,pattern),parts in data.items():
        if len(parts)!=32 or {r["rep"] for r in parts}!=set(range(32)) or len({r["truth"] for r in parts})!=1:
            raise ValueError("invalid frozen probe group")
        truth=parts[0]["truth"]
        for arm in ro.ARMS:
            z=[r[arm] for r in parts]
            if any(not -1<=v<=1 for v in z):
                raise ValueError("invalid forecast")
            cut=cutoff(arm,w_threshold)
            row=dict(seed=seed,scenario=case,step=step,pattern=pattern,arm=arm,
                     truth=truth,n=len(z),errors=sum(rejected(v,truth,cut) for v in z),
                     sign_errors=sum(sign_wrong(v,truth) for v in z),
                     mae=fmean(abs(v-truth) for v in z))
            if with_segment:
                row["segment"]=segment
                row["wrong_sign"]=sum(v*truth<0 for v in z) if truth else 0
            out.append(row)
    return out
