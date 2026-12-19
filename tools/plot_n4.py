"""Optional static figure, built entirely from the published N4 measurements."""
import argparse
from pathlib import Path
from statistics import fmean

from ant.n4.common import load_rows


def plot(pair, grid, output):
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter

    a, b = load_rows(pair), load_rows(grid)
    ink, muted, teal, orange = "#142F45", "#486279", "#007A75", "#BF541F"
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11, "text.color": ink,
                         "svg.fonttype": "none", "svg.hashsalt": "ANT-N4"})
    fig = plt.figure(figsize=(14.4, 6.5))
    fig.text(.04, .90, "ANT   /   Что даёт сигнал соседа", size=22, weight="bold")
    fig.text(.04, .826, "Ошибка прогноза у получателей, Brier. Чем ближе к нулю, тем точнее прогноз.",
             size=13, color=muted)

    def panel(x, title, sub, rows, spec, key, limit, ticks):
        fig.text(x, .705, title, size=14, weight="bold")
        fig.text(x, .65, sub, color=muted)
        ax = fig.add_axes([x + .152, .222, .248, .375])
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.tick_params(length=0, colors=muted, labelsize=10, pad=7)
        ax.set_axisbelow(True)
        ax.grid(axis="x", color="#DBE5E8", lw=.8)
        ax.set_xticks(ticks)
        ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.2f}".replace(".", ",")))
        ax.set_xlim(0, limit)
        ax.set_ylim(len(spec) - .45, -.55)
        ax.set_yticks(range(len(spec)), labels=[name for _, name in spec])
        for i, (model, _) in enumerate(spec):
            values = [r[key] for r in rows if r["model"] == model]
            mean = fmean(values)
            color = teal if i < 2 else orange
            ax.hlines(i, 0, mean, color=color, lw=2, alpha=.6)
            offsets = [(j / (len(values)-1) - .5)*.43 for j in range(len(values))]
            ax.scatter(values, [i+y for y in offsets], s=10, alpha=.42, color=color, linewidths=0)
            ax.scatter(mean, i, s=68, color=color, edgecolors="white", linewidths=1, zorder=3, clip_on=False)
            ax.text(1.02, i, f"{mean:.4f}".replace(".", ","), color=color, weight="bold",
                    transform=ax.get_yaxis_transform(), va="center", size=10)

    panel(.04, "Две клетки", "30 потоков  ·  последние 512 тактов",
          [r for r in a if r["case"] == "linked"],
          [("live", "Задержка 1 такт"), ("replay", "Запись"), ("cut", "Разрыв"),
           ("lag2", "Задержка 2 такта"), ("shuffle", "Перестановка битов")],
          "brier", .16, [0, .04, .08, .12, .16])
    panel(.522, "Решётка 32 × 32", "16 решёток  ·  128 тактов после обучения",
          [r for r in b if r["case"] == "32"],
          [("trained", "После обучения"), ("within", "Сдвиг внутри групп"),
           ("fixed", "Фиксированное правило"), ("swap_sources", "Обмен источников"),
           ("swap_receivers", "Обмен приёмников")],
          "receiver_brier", .24, [0, .06, .12, .18, .24])
    fig.text(.04, .105, "Крупная точка и число показывают среднее. Малые точки — отдельные запуски.",
             size=11, weight="bold")
    fig.text(.04, .052, "Масштабы осей различаются. При обмене между группами переносили память клеток, "
             "сохраняя внешние условия на месте.", color=muted, size=10.5)
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=110, metadata={"Date": None})
    plt.close(fig)
    if output.suffix == ".svg":
        lines = output.read_text(encoding="utf-8").splitlines()
        output.write_text("".join(line.rstrip() + "\n" for line in lines), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pair", type=Path)
    parser.add_argument("grid", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    plot(args.pair, args.grid, args.output)
