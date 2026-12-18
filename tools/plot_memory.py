"""Optional forest plot of paired Brier differences for the section 9 study."""
import argparse
import json
from pathlib import Path

from ant.n2.experiment import paired_interval


def comparisons(directory):
    config = json.loads((directory / "config.json").read_text(encoding="utf-8"))
    data = json.loads((directory / "summary.json").read_text(encoding="utf-8"))["results"]
    maps = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    changed = {item["seed"] for item in maps if item["condition"] == "shuffle"
               and item["weights"][0] != config["proposal_weights"][0]}
    for key, label in (("load", "16 входов под нагрузкой"), ("small", "8 входов"),
                       ("shuffle", "Перестановка весов"), ("changed", "Только изменённые веса¹"),
                       ("random", "Случайные карты"), ("random_visible", "Только с видимой парой²")):
        group = data["shuffle" if key == "changed" else key]
        if not group.get("rare_seeds"):
            continue
        estimate = group["contrasts"]["L-G minus P-G"]["rare_brier"]
        if key == "changed":
            subset = [d for s, d in zip(group["rare_seeds"], estimate["differences"], strict=True)
                      if s in changed]
            if not subset:
                continue
            estimate = paired_interval(subset, config["bootstrap_samples"], config["bootstrap_seed"])
        yield label, estimate


def number(value):
    return f"{value:+.3f}".replace("-", "−").replace(".", ",")


def plot(directory, output):
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter, MultipleLocator

    rows = list(comparisons(directory))
    ink, muted, teal = "#192F45", "#485F73", "#006C74"
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11, "text.color": ink,
                         "svg.fonttype": "none", "svg.hashsalt": "ANT-fields"})
    fig = plt.figure(figsize=(13.2, 6.4))
    fig.text(.045, .905, "Квоты памяти и точность на редких событиях", size=21, weight="bold")
    fig.text(.045, .843, "Разность Brier на тактах с активной парой BD в фазе B. "
             "Отрицательные значения в пользу локальных квот.", color=muted, size=12)
    ax = fig.add_axes([.36, .255, .35, .48])
    ax.set_ylim(len(rows) - .5, -.5)
    ax.set_xlim(min(-.01, min(v["low"] for _, v in rows) - .018),
                max(.026, max(v["high"] for _, v in rows) + .012))
    ax.set_yticks([])
    ax.xaxis.set_major_locator(MultipleLocator(.05))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda x, _: "0" if not x else f"{x:.2f}".replace(
        "-", "−").replace(".", ",")))
    ax.tick_params(colors=muted, labelsize=10, length=0, pad=6)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.grid(axis="x", color="#DDE6EC")
    ax.set_axisbelow(True)
    ax.axvline(0, color="#657D90", lw=1.4)
    for x, label in ((.045, "Условие"), (.295, "Пар"), (.36, "Локальные квоты минус общий пул"),
                     (.733, "Среднее"), (.829, "95% интервал")):
        fig.text(x, .753, label, size=10, color=muted, weight="bold")
    for i, (label, result) in enumerate(rows):
        y = .255 + .48 * (1 - (i + .5) / len(rows))
        lo, mid, hi = (result[k] for k in ("low", "mean", "high"))
        color = muted if lo <= 0 <= hi else teal
        ax.plot([lo, hi], [i, i], lw=3.2, color=color, solid_capstyle="round")
        ax.scatter([mid], [i], s=96, color=color, edgecolors="white", linewidths=1.3, zorder=4)
        fig.text(.045, y, label, va="center", size=11, weight="bold" if i == 0 else "normal")
        fig.text(.307, y, str(len(result["differences"])), va="center", ha="center", color=muted)
        fig.text(.734, y, number(mid), va="center", color=color, weight="bold")
        fig.text(.823, y, f"{number(lo)} … {number(hi)}", va="center", size=10)
    fig.text(.045, .127, "По 125 мест и общий запрет дубликатов в обоих вариантах. "
             "Интервалы рассчитаны парным бутстрэпом по seed.", color=muted, size=10)
    fig.text(.045, .073, "¹ Участок с парой BD сменил вес с 1 на 4. Этот разрез добавлен после опыта.    "
             "² Хотя бы один участок видит оба входа.", color=muted, size=10)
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
