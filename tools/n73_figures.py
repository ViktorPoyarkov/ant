"""Build the requested N7.3 figures from the released summary and traces (Matplotlib)."""
import argparse
from collections import defaultdict
import csv
from io import BytesIO
from pathlib import Path
from statistics import fmean

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.ticker import PercentFormatter

from ant.n2.readout_experiment import read

INK = "#193833"
DARK = "#465e57"
ARM = {"N":"#66796f","G":"#336a8c","H":"#0e785f"}
LAMPS = {"separated":"#0e785f","masked":"#66796f","frequency":"#854b2b","mixed":"#336a8c"}
GREEN, BLUE, BROWN = "#0e785f", "#336a8c", "#a64a33"
RULE_KW = dict(zorder=0, color="#8f9f94", lw=1)
plt.rcParams.update({
    "font.family":"DejaVu Sans", "font.size":10, "text.color":INK,
    "axes.labelcolor":DARK, "axes.titlecolor":INK, "axes.edgecolor":"#c0cec6",
    "axes.titleweight":"bold", "axes.spines.top":False, "axes.spines.right":False,
    "xtick.color":DARK, "ytick.color":DARK, "grid.color":"#dfe9e1",
    "figure.facecolor":"#f8faf6", "axes.facecolor":"#f8faf6",
    "savefig.facecolor":"#f8faf6", "svg.hashsalt":"ant-n73-release-1",
    "path.simplify":False, "axes.formatter.use_locale":False,
})


def decorate(ax, title, label=None, percent=False):
    ax.set_title(title,loc="left",pad=10)
    if label:
        ax.set_ylabel(label)
    if percent:
        ax.yaxis.set_major_formatter(PercentFormatter(1,decimals=0))
    ax.grid(axis="y",alpha=.9)
    ax.set_axisbelow(True)


def figure(title, note, figsize=(11.3,4.2)):
    f, axs = plt.subplots(1,2,figsize=figsize)
    f.subplots_adjust(top=.75,left=.095,right=.975,bottom=.22,wspace=.28)
    f.suptitle(title,x=.092,ha="left",y=.96,fontsize=19,fontweight="bold")
    f.text(.093,.038,note,fontsize=9,color=DARK,va="bottom")
    return f, axs


def lookup(rows, *keys):
    return {tuple(r[k] for k in keys):r for r in rows}


def switch(s):
    records = lookup(s["primary_means"],"scenario","segment","step","pattern","arm")
    f, axs=figure("Ошибки после смены правила",
        "Сравниваются одиночные входы 10 и 01. На каждой точке 32 пробы каждого входа на сеть. A5 измеряется на 32-м эпизоде.")
    steps=(8,16,32,64)
    for ax, scenario, title in zip(axs,("A_to_B","B_to_A"),("A → B","B → A"),strict=True):
        decorate(ax,title,"Доля ошибок",True)
        peak=.56
        for j,(arm,color) in enumerate(ARM.items()):
            y=[fmean(records[scenario,"post",t,p,arm]["error"] for p in ("10","01")) for t in steps]
            ax.plot(steps,y,marker=("s","^","o")[j],lw=2,color=color,label=arm)
            peak=max(peak,max(y)+.024)
        ax.axvline(32,linestyle=":",**RULE_KW)
        ax.axhline(.15,linestyle="--",**RULE_KW)
        ax.set_ylim(0,peak)
        ax.set_xticks(steps)
        ax.set_xlabel("Эпизоды после смены")
    axs[1].legend(frameon=False,ncols=3,loc="upper right",columnspacing=1.1)
    return f


def ages(s):
    records=lookup(s["primary_means"],"scenario","segment","step","pattern","arm")
    marks=[39,40,64,95,96]
    f,axs=figure("Сколько живёт первое наблюдение W",
        "У W одно предъявление. Верная сильная проба требует |прогноз| ≥ 0,10. Проба нового образа использует другой алфавит.")
    ax,b=axs
    decorate(ax,"Сильный верный ответ","Доля проб",True)
    y=[[records["ONCE","age",k,"W",arm]["hit"]/32 for k in marks] for arm in ARM]
    if y[0]==y[1]==y[2]:
        ax.plot(marks,y[2],lw=2.5,marker="o",color=GREEN,label="N, G, H")
    else:
        for arm,values in zip(ARM,y,strict=True):
            ax.plot(marks,values,lw=2,marker="o",color=ARM[arm],label=arm)
    ax.plot(marks,[records["ONCE","age",k,"unseen","H"]["strong"]/32 for k in marks],
            lw=1.5,ls="--",color=BROWN,label="Новый образ, ложный ответ")
    ax.set_ylim(-.025,1.05)
    ax.legend(frameon=False)
    decorate(b,"Живые записи о W","На одну сеть")
    r=lookup(s["alive"],"age")
    vals=[r[(k,)]["survived"] for k in marks]
    base=b.bar(range(5),vals,color=[BLUE,GREEN,GREEN,GREEN,"#dbe6dd"],width=.68)
    b.bar_label(base,labels=[f"{v:.1f}".replace(".",",") for v in vals],padding=4)
    b.set_xticks(range(5),marks)
    b.set_ylim(0,max(vals)*1.24)
    for v in axs:
        v.set_xlabel("Возраст в эпизодах")
    return f


def lamp(s):
    rec=lookup(s["lamp"],"noisy","phase","window","arm")
    f,axs=figure("Успевает ли лампа предупредить о нагреве",
         "В каждой фазе показаны первые и последние 32 внешних наблюдения. Команды оцениваются отдельно. Меньшая ошибка лучше.",
         figsize=(11.8,4.8))
    f.subplots_adjust(top=.71)
    labels=["Связь\nначало","Связь\nконец","Обращение\nначало","Обращение\nконец","Фон\nначало","Фон\nконец"]
    names={"separated":"Лампа и происхождение","masked":"Лампа скрыта",
           "frequency":"Общая частота","mixed":"Без происхождения"}
    for noisy,ax in enumerate(axs):
        decorate(ax,"Без шума" if noisy==0 else "С шумом датчика","Средний квадрат ошибки")
        for j,(arm,color) in enumerate(LAMPS.items()):
            y=[rec[noisy,p,win,arm]["brier"] for p in range(1,4) for win in ("early","late")]
            ax.plot(range(6),y,marker=("o","s","D","^")[j],lw=1.8,color=color,label=names[arm])
        for k in (1.5,3.5):
            ax.axvline(k,linestyle=":",**RULE_KW)
        ax.plot(range(6),[.09,.09,.09,.09,.25,.25],lw=1,ls="--",color="#727e75")
        ax.set_xticks(range(6),labels,fontsize=8)
        ax.set_ylim(.055,.33)
    handles,labels=axs[0].get_legend_handles_labels()
    f.legend(handles,labels,frameon=False,ncols=4,loc="upper left",bbox_to_anchor=(.084,.875))
    return f


def context(s):
    table=lookup(s["context"],"phase","arm","window")
    r=lookup(s["context_frozen"],"phase","common","e","x")
    f,axs=figure("Ожидаемость X и выбор при двух температурах",
        "Правая панель проверяет одно и то же воздействие X на замороженных снимках. Для Y физический эффект равен нулю.",
        figsize=(11.3,4.6))
    ax,b=axs
    decorate(ax,"Ошибка прогноза появления X","Средний квадрат ошибки")
    arms=("local","frequency","shuffled")
    for j,arm in enumerate(arms):
        ix=[(p-1)+(j-1)*.22 for p in (1,2)]
        vals=[table[p,arm,"all"]["brier"] for p in (1,2)]
        ax.bar(ix,vals,width=.19,color=(GREEN,BLUE,"#8c795e")[j],label=(
            "С контекстом","Общая частота","Контекст перемешан")[j])
    ax.axhline(.16,linestyle="--",**RULE_KW)
    ax.set_xticks([0,1],["Исходная фаза","После обмена"])
    ax.set_ylim(0,.41)
    ax.legend(frameon=False,fontsize=9,loc="upper left")
    decorate(b,"Принятие X при двух температурах","Доля проб",True)
    combos=[(1,-2),(0,-2),(1,2),(0,2)]
    choices=[fmean(r[p,common,e,1]["take"] for p in (1,2)) for common,e in combos]
    occurrence=[fmean(r[p,common,e,1]["occurrence"] for p in (1,2)) for common,e in combos]
    b.bar(range(4),choices,color=GREEN,width=.52,label="Принятие X")
    b.plot(range(4),occurrence,lw=1.6,linestyle="--",color=BLUE,marker="o",label="Ожидание X")
    b.set_xticks(range(4),["Частый\nхолод","Редкий\nхолод","Частый\nжара","Редкий\nжара"])
    b.set_ylim(0,1.12)
    b.legend(frameon=False,fontsize=9)
    return f


def trust(s, folder):
    with (folder/"extremes.csv").open(encoding="utf8",newline="") as fp:
        series=defaultdict(list)
        for row in csv.DictReader(fp):
            series[row["extreme"]].append(row)
    f,axs=figure("Как меняется доверие к локальным объяснениям",
          "Мир A → B. Средний вес по запрошенным парам, нули включены. До первого результата проверок нет.", figsize=(11.5,4.5))
    top=0.05
    for ax,label,name in zip(axs,("min","max"),("Наименьший A4","Наибольший A4"),strict=True):
        v=s["extremes"][label]
        n=v["seed"]
        points=series[label]
        x=[int(r["episode"]) for r in points]
        decorate(ax,f"{name} · сеть {n}","Средний вес")
        for j,p in enumerate(("short_weight","pair_weight")):
            y=[fmean(float(z[f"{p}_{k}"]) for k in ("10","01")) for z in points]
            top=max(top,max(y)+.015)
            ax.plot(x,y,lw=2.0,color=(GREEN,BLUE)[j],label=("Короткое правило","Расширенное правило")[j])
        ax.axvline(64,linestyle=":",**RULE_KW)
        ax.set_xticks([0,32,64,96,128])
        ax.set_xlabel("Эпизоды после первого наблюдения")
        ax.legend(frameon=False,fontsize=9)
    for ax in axs:
        ax.set_ylim(-.005,top)
    return f


def cli():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("summary",type=Path)
    p.add_argument("trace",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--check",action="store_true")
    p.add_argument("--preview",type=Path)
    args=p.parse_args()
    s=read(args.summary)
    args.out.mkdir(exist_ok=True,parents=True)
    for name,f in (("switch",switch(s)),("memory_age",ages(s)),("lamp",lamp(s)),
                   ("context",context(s)),("comparison_trace",trust(s,args.trace))):
        dest=args.out/(name+".svg")
        buf=BytesIO()
        f.savefig(buf,format="svg",metadata={"Date":None})
        # Matplotlib terminates each SVG path segment with a space before the newline.
        svg=b"\n".join(line.rstrip() for line in buf.getvalue().splitlines())+b"\n"
        if args.check:
            if dest.read_bytes()!=svg:
                raise ValueError(f"figure differs: {dest}")
        else:
            dest.write_bytes(svg)
        if args.preview:
            args.preview.mkdir(exist_ok=True,parents=True)
            f.savefig(args.preview/(name+".png"),dpi=115)
        plt.close(f)
    print("Verified" if args.check else "Generated","five N7.3 figures")


if __name__=="__main__":
    cli()
