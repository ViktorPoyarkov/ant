"""Plot the independent N2 forecast calibration and rare-event trade-off."""
import argparse
from pathlib import Path
from statistics import fmean

from ant.n2.readout_analysis import table
from ant.n2.readout_experiment import read


def plot(directory, output):
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter

    report = read(directory / "summary.json")
    data = report["results"]
    chosen = report["selected"]
    clean = data["standard/0.0/ABA"]
    groups = clean["strata"]["end"]
    rare = [r for r in table(directory / "strata.csv") if r["case"] == "rare" and r["sequence"] == "ABA"
            and r["window"] == "full" and r["active_bd"] == 2]
    ink, muted, gray, teal, orange = "#142E43", "#465E71", "#8399AB", "#006F74", "#BE551C"
    plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": ink, "font.size": 11,
                         "svg.fonttype": "none", "svg.hashsalt": "ANT-readout"})
    fig = plt.figure(figsize=(13.6, 6.4))
    fig.text(.052, .90, "ANT   /   Как изменился прогноз следующего бита", weight="bold", size=21)
    fig.text(.052, .838, "Независимая проверка   ·   по 30 потоков   ·   ABA с правилом B AND D и контроль со случайным F",
             size=12, color=muted)
    left, right = fig.add_axes([.075, .218, .36, .46]), fig.add_axes([.647, .218, .31, .46])
    left.set_title("Вероятность единицы без шума", loc="left", size=13, pad=22, weight="bold")
    fig.text(.494, .728, "Ошибка Brier по условиям", size=13, weight="bold")
    for ax in (left, right):
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.tick_params(length=0, colors=muted, pad=8, labelsize=10)
        ax.set_axisbelow(True)

    left.set_ylim(0, 1.05)
    left.yaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{x:.0%}"))
    left.grid(axis="y", lw=.7, color="#DEE6EB")
    left.set_xticks(range(3), ["Оба выключены", "Один активен", "Оба активны"])
    for name, color, dx in (("active", gray, -.19), (chosen, teal, .19)):
        values = [g["pooled"][name + "_p"] for g in groups]
        xs = [i + dx for i in range(3)]
        left.bar(xs, values, width=.32, color=color)
        for x, value in zip(xs, values):
            left.text(x, value + .024, f"{value:.1%}".replace(".", ","), size=10, ha="center",
                      weight="bold", color=ink if color == gray else color)
    conditions = [("Без шума", clean),
                  ("Инверсии 5%", data["standard/0.05/ABA"]),
                  ("Инверсии 10%", data["standard/0.1/ABA"]),
                  ("Случайный F", data["standard/0.0/000"]),
                  ("Редкие события¹", None)]
    right.set_xlim(0, .253)
    right.set_ylim(4.55, -.55)
    right.set_yticks([])
    right.set_xticks([0, .05, .10, .15, .20, .25])
    right.xaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{x:.2f}".replace(".", ",")))
    right.grid(axis="x", lw=.7, color="#DEE6EB")
    for i, (label, stats) in enumerate(conditions):
        a, b = [(stats["means"][key]["brier"] if stats else fmean(r[key + "_brier"] for r in rare))
                for key in ("active", chosen)]
        right.text(-.02, i, label, transform=right.get_yaxis_transform(), ha="right", va="center", size=10.8)
        right.plot([a, b], [i, i], lw=2, color="#BECFD7")
        for x, marker, color in ((a, "o", gray), (b, "D", teal if b < a else orange)):
            right.scatter([x], [i], marker=marker, s=68, c=color, zorder=3)
            right.text(x, i - .2 if marker == "D" else i + .28,
                       f"{x:.3f}".replace(".", ","), ha="center", va="center", weight="bold",
                       color=ink if color == gray else color, size=9.5)
    fig.text(.069, .096, "●  Исходный прогноз", weight="bold", color="#566E80")
    fig.text(.276, .096, "◆  Новый прогноз", weight="bold", color=teal)
    fig.text(.492, .096, "◆  Ошибка выросла", weight="bold", color=orange)
    fig.text(.69, .096, "Чем меньше Brier, тем лучше", color=muted)
    fig.text(.069, .038, "Оценки за последние 500 тактов B.    ¹ Только совместные активации BD за всю фазу B "
             "в серии с редким входом и шумом 5%.", size=10, color=muted)
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=128, metadata={"Date": None})
    plt.close(fig)
    if output.suffix == ".svg":
        lines = output.read_text(encoding="utf-8").splitlines()
        output.write_text("".join(line.rstrip() + "\n" for line in lines), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    plot(args.directory, args.output)
