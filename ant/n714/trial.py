"""Run or audit a complete network using the same fixed order of binary records."""
from hashlib import sha256
import json
from struct import Struct

import numpy as np

from ant.n712.world import WORLDS as N712_WORLDS
from . import legacy, world
from .reference import BRIEF, modules

SPEC = json.loads((BRIEF/"protocol.json").read_bytes())
STEPS = world.STEPS
BLOCK = world.BLOCK
SWITCH = world.SWITCH
SLOT = SPEC["bytes_per_cell"]
CELLS = 16
IMAGE = SLOT*CELLS
IMAGES = IMAGE*(STEPS//BLOCK)
ROW = 28
OLD_ROW = 4
PRIMARY = SPEC["candidate"]
MODES = tuple(SPEC["modes"][:-3])
CONTROLS = ("parts", "no_transfer")
ANCHOR_WORLDS = (*N712_WORLDS, "motor", "cross")
FORKS = (PRIMARY, "zero", "one", "predict_by_first")
EXTRA_FORKS = ("static50", "half")
TRACE = "seed world mode tape journal states choices routes".split()
TRIGGER = Struct("<H")


def seeds(split):
    lo, hi = SPEC[{"dev":"dev", "confirm":"reserved"}[split]]
    return range(lo, hi+1)


def need(ok, details):
    if not ok:
        raise ValueError(details)


def digest(data):
    return sha256(data).hexdigest()


class Records:
    def __init__(self, stream, reading):
        self.stream = stream
        self.reading = reading
        self.sha = sha256()
        self.size = 0

    def bytes(self, n, value=None):
        data = self.stream.read(n) if self.reading else value
        need(len(data)==n,"truncated record")
        if not self.reading:
            self.stream.write(data)
        self.sha.update(data)
        self.size += n
        return data

    def run(self, width, result=None):
        if self.reading:
            result = None,None,0
        log, images, trigger = result
        raw = self.bytes(STEPS*width, log)
        states = self.bytes(IMAGES, images)
        time, = TRIGGER.unpack(self.bytes(TRIGGER.size,TRIGGER.pack(trigger)))
        return raw,states,time


def image_check(images, legacy_layout):
    state = np.frombuffer(images,dtype="u1").reshape(-1,CELLS,SLOT)
    tail = 108 if legacy_layout else 116
    need(np.all(state[:, :, :12]==state[:, :1, :12]) and np.all(state[:, :, tail:]==state[:, :1, tail:]),
         "cell image replication")
    if legacy_layout:
        need(not state[:, :, 116:].any(),"legacy reserved bytes")


def settlements(tape, raw, width):
    e = np.frombuffer(tape,dtype="u1").reshape(STEPS,world.TAPE_ROW)
    m = np.frombuffer(raw,dtype="u1").reshape(STEPS,width)
    a,b,x,y = m[:,:4].astype(np.int16).T
    idx = np.arange(STEPS)
    risk = e[:,0].astype(np.int16)
    count = e[:,3]
    need(np.all(a<count) and np.all(b<count), "choice outside menu")
    role_a = e[idx,4+a]
    def result(choice):
        role_b = e[idx,4+choice]
        fee = e[idx,53+choice].astype(np.int16)
        hold = (e[:,2]!=0) & ((role_a==2) | (role_b==2))
        gain = np.where(hold,0,8-16*risk)
        return gain-fee,role_b,fee
    r2,role_b,fee = result(b)
    need(np.array_equal(x,16-e[idx,49+a]) and np.array_equal(y,16+r2),"action and reward ledger")
    if width==ROW:
        left,right = m[:,4:6].astype(np.int16).T
        need(np.all(left<count) and np.all(right<count),"recommendation outside menu")
        need(np.array_equal(m[:,12],16+result(left)[0]) and np.array_equal(m[:,13],16+result(right)[0]),
             "observer counterfactual rewards")
        need(np.array_equal(m[:,14],role_a) and np.array_equal(m[:,15],role_b) and
             np.array_equal(m[:,16],fee) and np.array_equal(m[:,17],risk),"observer roles and prices")
    correct = (role_a==0)&(role_b==np.where(risk!=0,2,3))
    return dict(cost=48-x-y,physical=32-y-fee,signal=role_a==0,junk=role_a==1,terminal=fee>0,chain=correct)


def old_table(seed,name,mode,raw,images,tape,tag):
    sums = settlements(tape,raw,OLD_ROW)
    state = digest(b"".join(sha256(images[i:i+IMAGE]).digest() for i in range(0,len(images),IMAGE))) if tag=="anchors" else digest(images)
    for k,(lo,hi) in SPEC["windows_halfopen_0"].items():
        yield dict(seed=seed,world=name,arm=mode,window=k,n=hi-lo,
                   **{key:int(value[lo:hi].sum()) for key,value in sums.items()},state_digest=state)


def trace_table(seed,name,mode,raw,images,tape_sha):
    m = np.frombuffer(raw,dtype="u1").reshape(STEPS,ROW)
    code = m[:,0]+4*m[:,1]+16*m[:,4]+64*m[:,5]
    return dict(zip(TRACE,(seed,name,mode,tape_sha,digest(raw),digest(images),code.tobytes().hex(),raw[6::ROW].hex()),strict=True))


def fork_result(seed, mode, ledgers, normal, tape):
    width = OLD_ROW if mode=="static50" else ROW
    details = []
    for role,(raw,images,t) in zip((0,3),ledgers,strict=True):
        counts = settlements(tape,raw,width)
        image_check(images,width==OLD_ROW)
        if 1<=t<=legacy.MAX_TRIGGER:
            start=(t-1)*width
            basis = (t-1)*world.TAPE_ROW
            first,last = raw[start:start+2]
            need(raw[:start]==normal[:start] and tape[basis]==0 and
                 tape[basis+4+first]==0 and tape[basis+4+last]==role, (seed,mode,"fork assignment"))
            if width==ROW:
                need(raw[start+27]==1 and sum(raw[27::ROW])==1,(seed,mode,"one intervention"))
        details.append((t,int(counts["terminal"][1792:].sum()),digest(raw),digest(images)))
    x,y = details
    need(x[0]==y[0],(seed,mode,"fork pair trigger"))
    return dict(seed=seed,mode=mode,trigger=x[0],S=x[1],W=y[1],log_S=x[2],log_W=y[2],states_S=x[3],states_W=y[3])


def conduct(seed, stream, execute=None):
    lab, common, run, _, _ = modules()
    need(tuple(lab.NAMES)==world.WORLDS and tuple(run.ORDER)==MODES,"world or mode order")
    archive = Records(stream, execute is None)
    tables = {k:[] for k in ("trace","windows","same_history","fork","extra_fork","anchors","static")}
    anchors = {}
    for name, rows, expected_tape in world.tapes(seed):
        tape = archive.bytes(STEPS*world.TAPE_ROW,expected_tape)
        need(tape==expected_tape,(seed,name,"tape changed"))
        tape_sha = digest(tape)
        normal = {}
        for mode in MODES:
            arm = PRIMARY if mode=="no_clock" else mode
            forced = plan if mode=="schedule" else None
            result = None if archive.reading else execute(tape,arm,forced,disable=int(mode=="no_clock"))
            raw,images,when = archive.run(ROW,result)
            need(when==0 and not any(raw[27::ROW]),(seed,name,mode,"unforced trajectory"))
            image_check(images,False)
            settlements(tape,raw,ROW)
            if mode==PRIMARY:
                r0,s0=raw,images
                plan=run.permuted(raw,seed,name)
            if mode in ("hold","no_clock"):
                need(raw[:SWITCH*ROW]==r0[:SWITCH*ROW] and images[:16*IMAGE]==s0[:16*IMAGE],(seed,name,mode,"prefix"))
            if mode=="schedule":
                need(raw[6::ROW]==plan,(seed,name,"scheduled routes"))
            if mode=="coin":
                tables["same_history"].extend(dict(seed=seed,world=name,**obj) for obj in common.fixed(raw))
            if name=="tri" and mode in (*FORKS,"half"):
                normal[mode]=raw
            tables["trace"].append(trace_table(seed,name,mode,raw,images,tape_sha))
            for key,m in lab.windows(raw):
                lo,hi = SPEC["windows_halfopen_0"][key]
                tables["windows"].append(dict(seed=seed,world=name,mode=mode,window=key,n=hi-lo,**m))
        old = ("static50", *CONTROLS)
        for mode in old:
            result = None if archive.reading else legacy.simulate(name,mode,rows)
            raw,images,when = archive.run(OLD_ROW,result)
            need(when==0,(seed,name,mode,"old trajectory"))
            image_check(images,True)
            if mode=="static50" or name in world.CHANGES:
                tables["static"].extend(old_table(seed,name,mode,raw,images,tape,"static"))
            else:
                anchors.setdefault(name,[]).extend(old_table(seed,name,mode,raw,images,tape,"anchors"))
            if name=="tri" and mode=="static50":
                normal[mode]=raw
        if name=="tri":
            for mode in (*FORKS,*EXTRA_FORKS):
                samples = []
                for role in (0,3):
                    result = None
                    if not archive.reading:
                        result = legacy.simulate(name,mode,rows,fork=role) if mode=="static50" else execute(tape,mode,fork=role)
                    samples.append(archive.run(OLD_ROW if mode=="static50" else ROW,result))
                out = "fork" if mode in FORKS else "extra_fork"
                tables[out].append(fork_result(seed,mode,samples,normal[mode],tape))
    if archive.reading:
        need(stream.read(1)==b"","trailing journal content")
    for name in ANCHOR_WORLDS:
        tables["anchors"].extend(anchors[name])
    return dict(tables=tables,ledger_sha256=archive.sha.hexdigest(),ledger_bytes=archive.size)
