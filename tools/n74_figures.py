"""Requested N7.4 trajectories and the distribution of rare recognitions."""
import argparse
from io import BytesIO
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.ticker import PercentFormatter

from ant.n2.readout_experiment import read

PALETTE={"H":"#48685f","tri":"#106a99","recent":"#a56426","pair2":"#a34448","protect":"#735a91"}
MUTED="#4c625b"
plt.rcParams.update({"font.family":"DejaVu Sans","font.size":10,
                     "axes.spines.top":False,"axes.spines.right":False,
                     "axes.labelcolor":MUTED,"text.color":"#203830","axes.titleweight":"bold",
                     "figure.facecolor":"#fafbf7","axes.facecolor":"#fafbf7",
                     "savefig.facecolor":"#fafbf7","axes.edgecolor":"#bbc9c0",
                     "grid.color":"#dce7dc","svg.hashsalt":"ant-n74-1"})


def heading(fig,title,caption,caption_y=.918):
    fig.suptitle(title,x=.09,y=.97,fontsize=19,ha="left",fontweight="bold")
    fig.text(.09,caption_y,caption,ha="left",color=MUTED,fontsize=10)


def grid(ax,title,ylabel):
    ax.set_title(title,loc="left",pad=9)
    ax.set_ylabel(ylabel)
    ax.set_axisbelow(True)
    ax.grid(axis="y",linewidth=.8)
    ax.yaxis.set_major_formatter(PercentFormatter(1,decimals=0))
    ax.set_ylim(0,1.025)


def curve_index(s):
    return {(r["scenario"],r["segment"],int(r["step"]),r["pattern"],r["arm"]):r for r in s["curves"]}


def draw_trajectory(s):
    f,axes=plt.subplots(2,2,figsize=(11.5,7.6),sharey=True)
    f.subplots_adjust(top=.835,left=.09,right=.975,bottom=.10,hspace=.48,wspace=.23)
    heading(f,"Ошибка при смене и возврате правила",
            "По 32 пробы каждого образа (10, 01) на сеть. У активного и нейтрального входов равный вес.")
    data=curve_index(s)
    for row,(part,steps) in enumerate((("post",(0,8,16,32,64)),("return",(0,1,2,4,8,16,24,32)))):
        for col,case in enumerate(("A_to_B","B_to_A")):
            ax=axes[row,col]
            label=(("A → B","B → A") if row==0 else ("A → B → A","B → A → B"))[col]
            grid(ax,label, "Доля ошибок" if col==0 else None)
            scenario=case if part=="post" else case+"_back"
            for a in ("H","tri","recent"):
                line=[]
                for t in steps:
                    r=[data[scenario,part,t,p,a] for p in ("10","01")]
                    line.append(sum(x["errors"] for x in r)/sum(x["n"] for x in r))
                ax.plot(steps,line,lw=2,color=PALETTE[a],marker="o",ms=4,label=a,
                        ls="--" if a=="recent" else "-")
            ax.axhline(.15,color="#738981",lw=1,ls=":")
            ax.axvline(32,color="#aab9b0",lw=.8,ls=":")
            ax.set_xticks(steps,labels=[str(k) if k!=1 or part!="return" else "" for k in steps])
            ax.set_xlabel("Эпизоды после смены" if row==0 else "Эпизоды после возврата")
    h,labels=axes[0,1].get_legend_handles_labels()
    f.legend(h,labels,loc="upper right",bbox_to_anchor=(.969,.90),ncols=3,frameon=False)
    return f


def draw_errors(s):
    f,axs=plt.subplots(1,2,figsize=(11.3,4.9),sharey=True)
    f.subplots_adjust(top=.768,left=.09,right=.975,bottom=.18,wspace=.20)
    heading(f,"После возврата. Пропуски и ложные ответы",
            "Объединены два направления возврата. Пунктир на восьмом эпизоде отмечает проверку T6.",caption_y=.865)
    marks=(0,1,2,4,8,16,24,32)
    for ax,field,label in zip(axs,("miss","fp"),("Пропуск вернувшегося источника","Ответ на утративший эффект источник"),strict=True):
        grid(ax,label,"Доля проб" if field=="miss" else None)
        for a in ("H","tri","recent"):
            ax.plot(marks,[s["arms"][a][f"back_{k}_{field}"] for k in marks],color=PALETTE[a],
                    lw=2,marker="o",ms=4,label=a,ls="--" if a=="recent" else "-")
        ax.axvline(8,color="#738981",lw=1,ls=":")
        ax.set_xticks(marks,labels=[str(k) if k!=1 else "" for k in marks])
        ax.set_xlabel("Эпизоды после возврата")
    axs[1].legend(frameon=False,loc="lower left",ncols=3)
    return f


def draw_rare(s):
    f,axs=plt.subplots(1,2,figsize=(11.3,4.9))
    f.subplots_adjust(top=.765,left=.09,right=.975,bottom=.22,wspace=.26)
    heading(f,"Редкое 11 среди похожих входов",
            "Слева изменение узнавания с возрастом. Справа распределение узнавания через 64 эпизода.",caption_y=.865)
    a,b=axs
    grid(a,"После одного измеренного эффекта","Доля распознанных предъявлений 11")
    ages=(8,32,64)
    for model in ("H","tri","pair2","protect"):
        a.plot(ages,[s["arms"][model][f"shared_{k}_recall"] for k in ages],color=PALETTE[model],
               linewidth=2,marker="o",ms=4,label=model)
    a.plot(ages,[s["arms"]["tri"][f"isolated_{k}_recall"] for k in ages],color="#8a9b80",
           lw=1.8,ls="--",marker="o",ms=3,label="tri, отдельный алфавит")
    a.set_xticks(ages)
    a.set_xlabel("Возраст первого события")
    handles,labels=a.get_legend_handles_labels()
    f.legend(handles,labels,frameon=False,ncols=5,fontsize=9,loc="lower left",bbox_to_anchor=(.086,.013))
    b.set_axisbelow(True)
    b.set_title("Сети по числу распознанных проб",loc="left",pad=9)
    b.set_ylabel("Число сетей")
    b.set_xlabel("Распознано из 32")
    b.grid(axis="y",linewidth=.8)
    for i,model in enumerate(("H","tri")):
        hist={round(32*float(k)):v for k,v in s["distributions"][model]["shared_64_recall"].items()}
        b.bar([k+(.22 if i else -.22) for k in range(33)],[hist.get(k,0) for k in range(33)],
              width=.42,color=PALETTE[model],label=model)
    b.set_xticks(range(0,33,4))
    b.legend(frameon=False)
    return f


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("summary",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--check",action="store_true")
    p.add_argument("--preview",type=Path)
    a=p.parse_args()
    s=read(a.summary)
    a.out.mkdir(parents=True,exist_ok=True)
    for name,f in (("trajectories",draw_trajectory(s)),("return_errors",draw_errors(s)),("rare_11",draw_rare(s))):
        buf=BytesIO()
        f.savefig(buf,format="svg",metadata={"Date":None})
        body=b"\n".join(line.rstrip() for line in buf.getvalue().splitlines())+b"\n"
        name_svg=a.out/(name+".svg")
        if a.check:
            if name_svg.read_bytes()!=body:
                raise ValueError("changed plot "+str(name_svg))
        else:
            name_svg.write_bytes(body)
        if a.preview:
            a.preview.mkdir(parents=True,exist_ok=True)
            f.savefig(a.preview/(name+".png"),dpi=120)
        plt.close(f)
    print("Verified three figures for four trajectories and rare-event recall")


if __name__=="__main__":
    main()
