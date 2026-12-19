"""Illustrate the locked N5-A2 decision and the post-hoc block replay."""
import argparse
from collections import Counter
import csv
from pathlib import Path

from ant.n2.readout_experiment import read


def plot(root, output):
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter

    decision = read(root/"a2-confirm"/"summary.json")["decision"]
    with (root/"a2-dynamics"/"dynamics.csv").open(encoding="utf-8", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["case"] == "clear"]
    ink, blue, green, orange, grey = "#172F47", "#456582", "#007978", "#B84D1C", "#DFE6EB"
    plt.rcParams.update({"font.family":"DejaVu Sans", "font.size":11, "text.color":ink,
                         "svg.fonttype":"none", "svg.hashsalt":"ANT-N5-A2"})
    fig = plt.figure(figsize=(14,6.4))
    fig.text(.04,.90,"ANT   /   Как меняются приоритеты клеток",size=22,weight="bold")
    fig.text(.04,.827,"200 решёток 4 × 4   ·   точные подсказки с пропусками   ·   независимая серия",
             color=blue,size=12)
    left = fig.add_axes([.184,.274,.298,.36])
    right = fig.add_axes([.59,.274,.37,.36])
    for ax in (left,right):
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.tick_params(colors=blue, length=0, labelsize=10, pad=6)
        ax.set_axisbelow(True)
    fig.text(.04,.70,"Выполнение критериев A2",size=14,weight="bold")
    fig.text(.55,.70,"Сколько раз клетка меняла выбор",size=14,weight="bold")
    labels = ["Выигрыш у flex","Избирательный ущерб","Польза расположения"]
    for i,key in enumerate(("flex","specificity","place")):
        point = decision["tests"][key]
        left.plot([point["low"]*1000,point["high"]*1000],[i,i],lw=3,color=green)
        left.scatter(point["mean"]*1000,i,color=green,s=70,zorder=3)
        left.scatter(point["threshold"]*1000,i,color=orange,s=80,marker="D")
    left.set_yticks(range(3),labels)
    left.set_ylim(2.55,-.55)
    left.set_xlim(-.24,.55)
    left.set_xticks([-.2,0,.25,.5],["−0,20","0","0,25","0,50"])
    left.grid(axis="x",color=grey)
    left.axvline(0,color=blue,lw=.9)
    left.set_xlabel("Разность Brier × 1 000",color=blue,labelpad=11)
    for model, label, color, marker in (("hybrid","Выбранная стратегия",green,"o"),
                                       ("inertia","Случайный пересмотр",orange,"x")):
        freq = Counter()
        for row in rows:
            if row["model"] == model:
                for seq in zip(*row["history"].split("|"),strict=True):
                    freq[sum(a != b for a,b in zip(seq,seq[1:]))] += 1
        xs = range(0,17)
        right.plot(xs,[100*freq[x]/sum(freq.values()) for x in xs],
                   label=label,color=color,marker=marker,lw=2,ms=5)
    right.set_xlim(-.2,16)
    right.set_ylim(-.5,21)
    right.set_xticks(range(0,17,2))
    right.set_yticks(range(0,21,5))
    right.yaxis.set_major_formatter(FuncFormatter(lambda n,_: f"{n:.0f}%"))
    right.grid(axis="y",color=grey)
    right.legend(loc="upper right",frameon=False,fontsize=9)
    right.set_xlabel("Число смен за 23 перехода между блоками",color=blue,labelpad=11)
    fig.text(.04,.106,"Круг — среднее и 95% интервал. Ромб — порог для нижней границы.",size=10)
    fig.text(.55,.106,"Распределение по 3 200 клеткам, восстановленное после опыта.",size=10)
    fig.text(.04,.049,"Интервалы рассчитаны по целым решёткам. Для каждой из трёх проверок "
             "нижняя граница должна была оказаться правее ромба.",size=10,color=blue)
    fig.savefig(output,dpi=110,metadata={"Date":None})
    plt.close(fig)
    if output.suffix == ".svg":
        lines = output.read_text(encoding="utf-8").splitlines()
        output.write_text("".join(line.rstrip()+"\n" for line in lines),encoding="utf-8",newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    plot(Path("results/n5"),args.output)
