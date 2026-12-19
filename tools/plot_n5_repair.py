"""Plot post-reset trajectories and paired uncertainty at the end of N5-B."""
import argparse
from pathlib import Path

from ant.n2.readout_experiment import read


def plot(output):
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter
    report = read("results/n5/repair/summary.json")
    ink, slate, teal, ochre, line = "#172F47", "#456582", "#007978", "#B84D1C", "#DFE6EB"
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10.5, "text.color": ink,
                         "svg.fonttype": "none", "svg.hashsalt": "ANT-N5-B"})
    fig = plt.figure(figsize=(14, 6.8))
    fig.text(.043, .91, "ANT   /   Что происходит после замены клетки", size=21, weight="bold")
    fig.text(.043, .845, "16 пар и 16 решёток   ·   128 прогнозов в блоке   ·   меньшая ошибка Brier лучше",
             color=slate, size=12)
    left = fig.add_axes([.083, .28, .406, .42])
    right = fig.add_axes([.657, .28, .30, .42])
    for ax in (left, right):
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0, pad=7, colors=slate)
        ax.set_axisbelow(True)
    left.set_title("Ошибка на заменённой позиции в сети 4 × 4", loc="left", pad=18, size=13, weight="bold")
    right.set_title("Избыток ошибки в блоках 13–16", loc="left", pad=18, size=13, weight="bold")
    left.axvspan(12.5, 16.3, color="#E8F3F2", zorder=0)
    for label, name, color, style in (("Без связи", "isolated", ochre, "-"),
                                      ("После замены", "live", teal, "-"),
                                      ("Без замены", "intact", slate, "--")):
        item = report["grid"]["means"][name+"-adaptive-cell"]
        left.plot(range(1, 17), [item[f"b{k:02d}"] for k in range(1, 17)], label=label, color=color,
                  linewidth=2.3, ls=style, marker="o" if name != "intact" else None, markersize=4)
    left.grid(axis="y", color=line)
    left.legend(loc="upper right", frameon=False)
    left.set_xlim(.7, 16.3)
    left.set_xticks([1, 2, 4, 6, 8, 10, 12, 14, 16])
    left.set_ylim(.0, .265)
    left.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.2f}".replace(".", ",")))
    left.set_xlabel("Блок после сброса памяти", labelpad=10, color=slate)
    right.grid(axis="x", color=line)
    right.axvline(.01, color=ochre, lw=1.8, ls="--")
    right.axvline(0, color=slate, lw=1)
    right.set_xticks([0, .005, .01, .015])
    right.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.3f}".replace(".", ",")))
    right.set_xlim(-.005, .018)
    right.set_yticks([3, 2, 1, 0], ["Пара, клетка", "4 × 4, клетка", "4 × 4, соседи", "4 × 4, вся сеть"])
    right.set_ylim(-.55, 3.55)
    for j, (case, area) in enumerate((("pair", "cell"), ("grid", "cell"),
                                      ("grid", "neighbours"), ("grid", "network"))):
        item = report[case]["means"][f"live-adaptive-{area}"]["final_excess"]
        p = item["mean"]
        right.errorbar([p], [3-j], xerr=[[p-item["low"]], [item["high"]-p]], capsize=5, lw=2.3,
                       fmt="o", markersize=7, color=teal if area == "cell" else slate)
    right.set_xlabel("Разность с неповреждённой сетью", labelpad=10, color=slate)
    fig.text(.043, .106, "Слева выделены последние четыре блока. Справа показаны средние разности и 95% интервалы по целым сетям.", size=11)
    fig.text(.043, .052, "Для заменённой клетки верхняя граница должна быть ниже 0,010. На решётке она равна 0,00962, в паре — 0,01305.", size=11, color=slate)
    fig.savefig(output, dpi=100, metadata={"Date": None})
    plt.close(fig)
    if output.suffix == ".svg":
        lines = output.read_text(encoding="utf8").splitlines()
        output.write_text("".join(s.rstrip()+"\n" for s in lines), encoding="utf8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    plot(parser.parse_args().output)
