"""Optional figure for the N3 return experiment, generated solely from published decisions."""
import argparse
from pathlib import Path
from statistics import fmean

from ant.n2.readout_experiment import read
from ant.n3.analysis import table


def decimal(x):
    return f"{x:.3f}".replace(".", ",")


def plot(directory, output):
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter, MultipleLocator

    report = read(directory / "summary.json")
    selected = report["selected"]
    records = table(directory / "recall.csv")
    pairs = [r for r in table(directory / "deletions.csv") if r["status"] == "matched"]
    if not pairs:
        raise ValueError("no comparable deletions")
    ink, muted, teal, orange, guide = "#152F44", "#465C71", "#007978", "#BE5317", "#DDE5EB"
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11, "text.color": ink,
                         "svg.fonttype": "none", "svg.hashsalt": "ANT-N3"})
    fig, (left, right) = plt.subplots(1, 2, figsize=(13.2, 6.6))
    fig.subplots_adjust(left=.075, right=.96, bottom=.254, top=.688, wspace=.31)
    fig.text(.049, .903, "ANT   /   Возврат к знакомому правилу", weight="bold", size=21)
    fig.text(.049, .835, "После 2 000 тактов с правилом BD снова действует AC. "
             "Чем меньше ошибка Brier, тем лучше прогноз.", color=muted, size=12)
    for ax in (left, right):
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.tick_params(length=0, pad=8, colors=muted, labelsize=10)
        ax.set_axisbelow(True)
        ax.grid(axis="y", color=guide, lw=.85)
        ax.yaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{x:.2f}".replace(".", ",")))
        ax.set_ylim(bottom=0)
    left.set_title("Как быстро снижается ошибка", size=13, loc="left", weight="bold", pad=22)
    for case, color, label in (("clean_CBA", orange, "Первое знакомство с A"),
                               ("clean_ABA", teal, "Возврат к A")):
        group = [r for r in records if r["case"] == case and r["branch"] == "intact"]
        xs = list(range(10, 101, 10))
        ys = [fmean((r["prediction"] - r["target"]) ** 2 for r in group if x - 10 < r["step"] <= x)
              for x in xs]
        left.plot(xs, ys, color=color, marker="o", ms=6, lw=2.4, label=label, clip_on=False)
    left.set_xticks(xs)
    left.set_ylim(0, max(max(line.get_ydata()) for line in left.lines) * 1.17)
    left.legend(framealpha=1, edgecolor="none", fontsize=10, loc="upper right")
    left.set_xlabel("Конец блока из 10 тактов", color=muted, labelpad=10)
    right.set_title("Что меняет удаление профиля", size=13, loc="left", weight="bold", pad=22)
    pairs.sort(key=lambda r: r["control"])
    xs = list(range(1, len(pairs) + 1))
    for x, row in zip(xs, pairs, strict=True):
        right.plot([x, x], [row["control"], row["target"]], lw=1.6, color="#ABC0CF")
    for key, color, label in (("target", orange, "Удалён AC"), ("control", teal, "Удалён другой профиль")):
        right.scatter(xs, [r[key] for r in pairs], color=color, s=38, label=label, zorder=3)
    right.set_ylim(0, max(r[k] for r in pairs for k in ("target", "control")) * 1.28)
    right.yaxis.set_major_locator(MultipleLocator(.04))
    right.legend(framealpha=1, edgecolor="none", fontsize=10, loc="upper left")
    right.set_xticks([])
    right.set_xlabel("Одна линия — один поток, первые 100 тактов", color=muted, labelpad=12)
    a, b = [report["cases"]["clean_" + s]["means"][selected]["return_brier"] for s in ("ABA", "CBA")]
    gap = report["intervention"]["target_minus_control"]
    fig.text(.075, .107, f"Среднее за 100 тактов   ·   ABA {decimal(a)}   /   CBA {decimal(b)}",
             weight="bold", size=10.5)
    fig.text(.576, .107, f"Разность {decimal(gap['mean'])}   ·   95% интервал "
             f"{decimal(gap['low'])}…{decimal(gap['high'])}", weight="bold", size=10.5)
    fig.text(.075, .048, f"Слева все {len(report['seeds'])} пар потоков. Справа {len(pairs)} случаев "
             "с подходящим контролем по возрасту. Сортировка по ошибке контроля.", color=muted, size=10)
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=125, metadata={"Date": None})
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
