"""Plot the prescribed N7.5 trajectories and N7.6 side/zero error curves."""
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

COLORS = {
    "H": "#526b62", "mixed": "#8c6b24", "ordered": "#15719a", "open_only": "#8d537d",
    "witness": "#137d6f", "clash": "#8f557f", "cover": "#a76c31",
}
PAPER = "#fbfbf7"
INK = "#263d36"
STEPS = (0, 1, 2, 4, 8, 16, 24, 32, 64)
plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "figure.facecolor": PAPER,
    "axes.facecolor": PAPER, "axes.spines.top": False, "axes.spines.right": False,
    "axes.edgecolor": "#c2cdc3", "axes.titleweight": "bold", "axes.labelcolor": "#4a665c",
    "grid.color": "#e0e9e1", "text.color": INK, "savefig.facecolor": PAPER,
    "svg.hashsalt": "ant-n75-n76",
})


def read(path):
    with path.open(encoding="utf8", newline="") as fp:
        yield from csv.DictReader(fp)


def axes_setup(ax, title, ylabel, xs, xlabel):
    ax.set_title(title, loc="left", fontsize=11, pad=8)
    if ylabel:
        ax.set_ylabel(ylabel)
    ax.set_ylim(0, 1.025)
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.set_xlabel(xlabel)
    ax.set_xticks(xs)
    ax.grid(axis="y")
    ax.set_axisbelow(True)


def heading(fig, title, caption, y):
    fig.suptitle(title, x=.08, y=.975, ha="left", fontsize=19, fontweight="bold")
    fig.text(.08, y, caption, ha="left", va="top", fontsize=10, color="#4a665c")


def legend(fig, ax):
    handles, names = ax.get_legend_handles_labels()
    fig.legend(handles, names, loc="lower left", bbox_to_anchor=(.074, .014),
               ncols=len(names), frameon=False, handlelength=2.3, columnspacing=1.7)


def line(ax, label, xs, ys, dotted=False):
    ax.plot(xs, ys, label=label, color=COLORS[label], marker="o", ms=3.7,
            lw=2, linestyle="--" if dotted else "-")


def n75(summary):
    arms = ("H", "mixed", "ordered", "open_only")
    bins = defaultdict(list)
    for row in read(summary / "curves.csv"):
        for field in ("ber", "rank", "signed_rank"):
            idx = row["arm"], row["path"], row["phase"], int(row["step"]), field
            bins[idx].append(float(row[field]))

    f, axes = plt.subplots(2, 3, figsize=(13, 7.8), sharey=True)
    f.subplots_adjust(left=.08, right=.97, bottom=.16, top=.825, wspace=.22, hspace=.44)
    heading(f, "Смена правила и два вида возврата",
            "Общая ошибка по 32 пробам каждого одиночного входа. Доля пропусков и доля ложных реакций имеют равный вес.", .913)
    titles = ("Первая смена", "Возврат того же знака", "Возврат с инверсией")
    for i, (path, label) in enumerate((("A_to_B", "A → B → A"), ("B_to_A", "B → A → B"))):
        for j, (phase, title) in enumerate(zip(("switch", "return", "flip"), titles, strict=True)):
            ax = axes[i, j]
            tag = f"{title} · {label}" if j else ("A → B" if i == 0 else "B → A")
            axes_setup(ax, tag, "Доля ошибок" if j == 0 else None,
                       (0, 8, 16, 24, 32, 64), "Эпизоды после смены")
            for a in arms:
                line(ax, a, STEPS, [fmean(bins[a, path, phase, k, "ber"]) for k in STEPS],
                     dotted=a == "open_only")
            ax.axvline(32, color="#b1beb4", lw=.9, ls=":")
    legend(f, axes[0, 0])

    g, ax = plt.subplots(1, 3, figsize=(13, 5.4), sharey=True)
    g.subplots_adjust(left=.08, right=.97, bottom=.23, top=.76, wspace=.22)
    heading(g, "Относительная сила вернувшегося сигнала",
            "Два направления с равным весом. В правой панели учитывается знак ответа на активный вход.", .868)
    for plot, (phase, field, title) in zip(ax, (
        ("return", "rank", "Обычный возврат"),
        ("flip", "rank", "Инверсия по модулю"),
        ("flip", "signed_rank", "Инверсия с учётом знака"),
    ), strict=True):
        axes_setup(plot, title, "Парный ранг" if plot is ax[0] else None,
                   (0, 8, 16, 24, 32, 64), "Эпизоды после возврата")
        for a in arms:
            ys = [fmean(x for path in ("A_to_B", "B_to_A") for x in bins[a, path, phase, k, field])
                  for k in STEPS]
            line(plot, a, STEPS, ys, dotted=a == "open_only")
        plot.axhline(.50, color="#8fa497", lw=1, ls=":")
        plot.axvline(8, color="#8fa497", lw=1, ls=":")
    legend(g, ax[0])
    return {"transitions": f, "return_rank": g}


def n76(summary):
    rows = {
        (r["mode"], r["branch"], int(r["k"]), r["pattern"], r["arm"]): float(r["error"])
        for r in read(summary / "fork_means.csv")
    }
    arms = ("H", "ordered", "clash", "cover", "witness")
    f, axes = plt.subplots(1, 2, figsize=(11.7, 5.4), sharey=True)
    f.subplots_adjust(left=.08, right=.97, bottom=.23, top=.75, wspace=.20)
    heading(f, "Узнавание AB после паузы и после опровержения",
            "Общий шумный снимок на +64. На каждом шаге используется одна панель из 32 запросов AB на сеть.", .866)
    for ax, (branch, title) in zip(axes, (
        ("side", "Пропуск AB при новых одиночных входах"),
        ("zero", "Ложный ответ при новом нуле AB"),
    ), strict=True):
        points = (0, 1, 2, 4, 8) if branch == "side" else (1, 2, 4, 8)
        axes_setup(ax, title, "Доля ошибок" if branch == "side" else None,
                   points, "Эпизоды после общего снимка")
        for a in arms:
            ys = [rows["noisy", branch if k else "start", k, "11", a] for k in points]
            line(ax, a, points, ys, dotted=a in ("H", "cover"))
    legend(f, axes[0])
    return {"side_zero": f}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("n75", "n76"))
    p.add_argument("analysis", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--preview", type=Path)
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    a.output.mkdir(parents=True, exist_ok=True)
    cards = n75(a.analysis) if a.stage == "n75" else n76(a.analysis)
    for name, fig in cards.items():
        buf = BytesIO()
        fig.savefig(buf, format="svg", metadata={"Date": None})
        image = b"\n".join(l.rstrip() for l in buf.getvalue().splitlines()) + b"\n"
        path = a.output / (name + ".svg")
        if a.check:
            if path.read_bytes() != image:
                raise ValueError(f"plot drift in {path}")
        else:
            path.write_bytes(image)
        if a.preview:
            a.preview.mkdir(parents=True, exist_ok=True)
            fig.savefig(a.preview / (name + ".png"), dpi=120)
        plt.close(fig)
    print(a.stage, "checked", len(cards), "figures")


if __name__ == "__main__":
    main()
