"""Optional Matplotlib figure for a completed M3-F run with resource samples."""
import argparse
import csv
import json
from pathlib import Path


def read_rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def plot(directory, output):
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter

    config = json.loads((directory / "config.json").read_text(encoding="utf-8"))
    probes = json.loads((directory / "summary.json").read_text(encoding="utf-8"))["results"]
    online = read_rows(directory / "metrics.csv")
    resources = read_rows(directory / "resources.csv")
    if len(online) != config["steps"] or probes[-1]["step"] != config["steps"]:
        raise ValueError("expected a complete run")
    ends, f1 = [], []
    for start in range(0, len(online), 200):
        batch = online[start:start + 200]
        tp, fp, fn = (sum(int(row[k]) for row in batch) for k in ("tp", "fp", "fn"))
        ends.append(int(batch[-1]["step"]))
        f1.append(2 * tp / max(1, 2 * tp + fp + fn))

    ink, blue, orange = "#192F45", "#126D86", "#C45D12"
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11, "text.color": ink,
                         "svg.fonttype": "none", "svg.hashsalt": "ANT-M3-F", "path.simplify": True})
    fig, ((accuracy, memory), (rss, history)) = plt.subplots(2, 2, figsize=(13, 8))
    fig.subplots_adjust(left=.075, right=.975, top=.81, bottom=.085, wspace=.19, hspace=.48)
    fig.text(.075, .932, "ANT  ·  Обучение на тексте", weight="bold", size=21)
    fig.text(.075, .878, f"{config['points']:,} точек   /   seed {config['seed']}   /   "
             f"после шага {config['create_until']:,} создание кластеров отключено".replace(",", " "),
             color="#41586A", size=12)
    for ax in fig.axes:
        ax.set_xlim(-100, config["steps"] + 100)
        ax.set_xticks([0, 1000, 2500, 5000, 7500, 10000])
        ax.xaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{x:,.0f}".replace(",", " ")))
        ax.yaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{x:g}".replace(".", ",")))
        ax.tick_params(length=0, pad=8, colors="#435B71", labelsize=10)
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.grid(axis="y", color="#DAE4EB", linewidth=.8)
        ax.set_axisbelow(True)
        ax.axvline(config["create_until"], color="#71849A", ls="--", lw=1.2)
    steps = [row["step"] for row in probes]
    accuracy.set_title("Micro-F1", loc="left", weight="bold", pad=12)
    accuracy.plot(ends, f1, lw=2.2, color=blue, label="Поток, блоки по 200 шагов")
    accuracy.scatter(steps, [r["f1"] for r in probes], s=48, color=orange, zorder=3,
                     label=f"Контроль, {config['validation_windows']} окон", clip_on=False)
    accuracy.set_ylim(-.03, 1.04)
    accuracy.legend(frameon=False, loc="lower right", fontsize=10)
    memory.set_title("Кластеры, тыс.", loc="left", weight="bold", pad=12)
    memory.plot(range(1, len(online) + 1), [int(r["clusters"]) / 1000 for r in online],
                lw=2.2, color=blue, label="Всего")
    memory.scatter(steps, [r["by_status"].get("permanent_2", 0) / 1000 for r in probes],
                   s=48, color=orange, zorder=3, label="Закреплены", clip_on=False)
    memory.legend(framealpha=1, edgecolor="white", loc="upper right", fontsize=10)
    rss.set_title("Пиковая память процесса, МиБ", loc="left", weight="bold", pad=12)
    rss.plot([int(r["step"]) for r in resources], [int(r["peak_rss_bytes"]) / 2**20 for r in resources],
             color=blue, lw=2.3)
    rss.set_ylim(bottom=0)
    history.set_title("Записи в истории активаций, млн", loc="left", weight="bold", pad=12)
    samples = [row for row in resources if row["activation_history"]]
    history.plot([int(r["step"]) for r in samples],
                 [int(r["activation_history"]) / 1e6 for r in samples], color=blue, lw=2.3)
    history.set_ylim(bottom=0)
    if samples and int(samples[0]["step"]) > 0:
        history.text(.03, .86, f"Замеры с шага {samples[0]['step']}", transform=history.transAxes,
                     fontsize=10, color="#435B71")
    for ax in (rss, history):
        ax.set_xlabel("Шаг обучения", labelpad=8, color=ink)
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=145, metadata={"Date": None})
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
