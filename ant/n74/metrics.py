"""Per-network projection compatible with the supplied scorer."""
from statistics import fmean
from ant.n73 import world as w
from .readout import ARMS
from .scenarios import AGES, RETURN


def metrics(groups):
    index={(r["scenario"],r["segment"],r["step"],r["pattern"],r["arm"]):r for r in groups}
    if len(index)!=len(groups):
        raise ValueError("duplicate summary key")
    out=[]
    for a in ARMS:
        def row(case,part,k,pat):
            return index[case,part,k,pat,a]

        def err(case,part,k,pat,field="errors"):
            r=row(case,part,k,pat)
            return r[field]/r["n"]

        def switch(point, phase, active, field="errors"):
            return fmean(err(case,phase,point,p,field) for name in w.SWITCH for p in ("10","01")
                         for case in (name if phase=="post" else name+"_back",)
                         if bool(row(case,phase,point,p)["truth"])==active)
        off,on=switch(32,"post",False),switch(32,"post",True)
        values=dict(seed=groups[0]["seed"],arm=a,A5=(off+on)/2,old_fp=off,new_miss=on,
                    old_nonzero=switch(32,"post",False,"sign_errors"),
                    W=1-err("ONCE","age",64,"W"),
                    fp=(err("A","pre",64,"01")+err("B","pre",64,"10"))/2,
                    miss=fmean(err(name,"pre",64,p) for name,p in (("A","10"),("A","11"),("B","01"),("B","11"))),
                    AND=(err("AND","pre",64,"11")+fmean(err("AND","pre",64,p) for p in ("00","01","10")))/2,
                    MAE=fmean(row(case,"pre",64,pat)["mae"] for case in w.STABLE for pat in w.PATTERNS))
        for case in ("shared","isolated"):
            for k in AGES:
                recall=1-err(case,"stress",k,"11")
                fp=(err(case,"stress",k,"10")+err(case,"stress",k,"01"))/2
                values.update({f"{case}_{k}_recall":recall, f"{case}_{k}_fp":fp, f"{case}_{k}_ber":(1-recall+fp)/2})
        for label,part,points in (("switch","post",w.STEPS),("back","return",RETURN)):
            for k in points:
                missed=switch(k,part,True)
                false=switch(k,part,False)
                values.update({f"{label}_{k}_miss":missed,f"{label}_{k}_fp":false,f"{label}_{k}":(missed+false)/2})
        for field in ("","_miss","_fp"):
            values["back_mean"+field]=fmean(values[f"back_{k}"+field] for k in RETURN if k)
        out.append(values)
    return out
