"""Export N7.7 tables and plot the registered temperature and inactivity outcomes."""
import argparse
from collections import Counter, defaultdict
import csv
from io import BytesIO
from itertools import product
import json
from pathlib import Path
from shutil import copyfile, copyfileobj
from statistics import fmean

from ant.n73.experiment import compressed
from ant.n75.dataset import read_json
from ant.n77.design import LENGTH, PRIMARY, PROBES, READERS, RECOVERY, RESTART, TIMEOUT, TRIAL_WINDOW, branch
from tools.n77_audit import csv_rows

PHASES = ("familiar", *PRIMARY)
FACTORS = ("cut_chosen", "sign_chosen", "cut_full", "cut_blind", "cut_learn")
ARMS = tuple(f"{reader}_{factor}" for reader, factor in product(READERS, FACTORS))
COUNT_FIELDS = ("actions", "harms", "helps", "empty_actions", "skipped_help", "measured")
PHASE_LABELS = ("Знакомое правило", "Смена", "Возврат", "Инверсия")
STYLES = {
    "cut_chosen": ("Порог", "#a74b21", "-", "s"),
    "sign_chosen": ("По знаку", "#285588", "-", "D"),
    "cut_full": ("Порог, все измерения", "#555a64", "--", "o"),
    "cut_blind": ("96 + 8, исходы скрыты", "#80549a", ":", "x"),
    "cut_learn": ("96 + 8, исходы видны", "#007b71", "-.", "^"),
}


def measured_curves(raw, phase_rows, timeouts, n):
    primary = [b for b in ARMS if b.endswith(("_chosen", "_full"))]
    totals = {b: [0] * (LENGTH * len(PHASES)) for b in primary}
    prefix = {}
    offsets = {phase: i * LENGTH for i, phase in enumerate(PHASES)}
    for r in csv_rows(raw / "actions.csv.gz"):
        b, phase = r["branch"], r["phase"]
        if b in totals and phase in offsets:
            index = offsets[phase] + int(r["step"]) - 1
            cost = abs(int(r["after"]))
            totals[b][index] += cost
            if b.endswith("_cut_chosen"):
                prefix[r["seed"], b, index] = cost
    for reader, mode in product(READERS, RECOVERY):
        totals[f"{reader}_cut_{mode}"] = totals[f"{reader}_cut_chosen"].copy()
    for r in csv_rows(raw / "timeout.csv"):
        a, mode, index = r["reader"], r["variant"], int(r["k"]) - 1
        cost = abs(int(r["after"]))
        totals[f"{a}_cut_{mode}"][index] += cost - prefix[r["seed"], f"{a}_cut_chosen", index]

    inactive = Counter((r["branch"], r["phase"]) for r in phase_rows if int(r["active_end"]) == 0)
    inactive.update((r["branch"], "flip") for r in timeouts if int(r["live_end"]) == 0)
    boundary = {
        b: {phase: inactive[b, phase] for phase in (*PHASES, "unchanged")}
        if b in primary else {"flip": inactive[b, "flip"]}
        for b in ARMS
    }
    return {b: [x / n for x in v] for b, v in totals.items()}, boundary


def write_csv(out, fields, rows):
    with out.open("x", newline="", encoding="ascii") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(fields)
        writer.writerows(rows)


def paired_rows(contrasts, networks, timeouts):
    table = {(r["branch"], r["seed"]): r for r in (*networks, *timeouts)}
    seeds = sorted({seed for _, seed in table})
    for test in contrasts:
        left, right, metric = (test[k] for k in ("left", "right", "metric"))
        for seed in seeds:
            x, y = table[left, seed][metric], table[right, seed][metric]
            yield test["id"], seed, left, right, metric, x, y, float(x) - float(y)


def describe(phase_rows, timeouts, restarts, pairs):
    main, probe = defaultdict(Counter), defaultdict(Counter)
    short_branches = {branch(config) for config in PROBES}
    for r in phase_rows:
        b, h = r["branch"], r["phase"]
        counts = {k: int(r[k]) for k in (*COUNT_FIELDS, "cost")}
        if h in TRIAL_WINDOW:
            probe[b].update(counts)
        if h in PRIMARY and b not in short_branches:
            main[b].update(counts)

    alarm, restart, selected = {}, {}, {}
    for reader in READERS:
        for mode in RECOVERY:
            b = f"{reader}_cut_{mode}"
            rs = [r for r in timeouts if r["branch"] == b]
            signals = [r for r in rs if r["alarm"]]
            done = [r for r in signals if int(r["burst_steps"]) > 0]
            steps = len(rs) * LENGTH * len(PRIMARY)
            main[b].update({k: round(sum(float(r[f"main_{k}"]) for r in rs) * LENGTH * len(PRIMARY))
                            for k in (*COUNT_FIELDS, "cost")})
            alarm[b] = dict(
                networks=len(rs), triggered=len(signals), delivered=len(done),
                complete=sum(int(r["burst_steps"]) == TIMEOUT["burst"] for r in done),
                truncated=sum(int(r["burst_steps"]) < TIMEOUT["burst"] for r in done),
                no_burst=len(signals) - len(done),
                no_free_step=sum(int(r["free_steps"]) == 0 for r in signals),
                delivered_no_free_step=sum(int(r["free_steps"]) == 0 for r in done),
                resumed=sum(int(r["free_actions"]) > 0 for r in done),
                live_end_zero=sum(int(r["live_end"]) == 0 for r in rs),
                main_steps=steps, depleted_parent=sum(int(r["depleted_parent"]) for r in rs),
                depleted_parent_without_alarm=sum(int(r["depleted_parent"]) for r in rs if not r["alarm"]),
            )

        selected[reader] = {r["seed"] for r in restarts if r["reader"] == reader}
        chosen = {}
        for mode in RESTART:
            subset = [r for r in restarts if r["reader"] == reader and r["variant"] == mode]
            chosen[mode] = dict(
                networks=len(subset),
                **{k: fmean(float(r[k]) for r in subset) if subset else None
                   for k in ("burst_cost", "free_cost", "total_cost")},
                acted=sum(int(r["actions"]) > 0 for r in subset),
                acted_last32=sum(int(r["last32_actions"]) > 0 for r in subset),
                live_end_zero=sum(int(r["live_end"]) == 0 for r in subset),
            )
        scores = {(r["seed"], r["variant"]): float(r["free_cost"]) for r in restarts if r["reader"] == reader}
        deltas = [scores[s, "reveal"] - scores[s, "withhold"] for s in selected[reader]]
        restart[reader] = dict(variants=chosen, reveal_vs_withhold_free=dict(
            better=sum(x < 0 for x in deltas), tied=deltas.count(0), worse=sum(x > 0 for x in deltas),
        ))

    comparisons = defaultdict(Counter)
    for r in pairs:
        comparisons[f'{r["mode"]}_{r["policy"]}'].update(
            {k: int(r[k]) for k in ("steps", "score_diff", "fixed_choice_diff", "action_diff",
                                    "nonzero_action_diff", "temp_diff") if r[k] != ""}
        )
    return dict(main=main, probe=probe, alarm=alarm, restart=restart,
                restart_overlap=len(set.intersection(*selected.values())), witness_clash=comparisons)


def plot_curves(out, curves, boundary, n):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt
    from matplotlib.ticker import PercentFormatter

    plt.rcParams.update({"font.family": "DejaVu Sans", "svg.hashsalt": "ant-n77", "svg.fonttype": "none",
                         "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#a9b8c2",
                         "grid.color": "#e4e9ef", "text.color": "#1b2d41"})
    for thermal in (True, False):
        title = ("Отклонение температуры после действия" if thermal
                 else "Сети без действующих ненулевых записей")
        fig, axs = plt.subplots(1, 2, figsize=(12, 4.4), sharey=True)
        fig.subplots_adjust(left=.086, right=.975, bottom=.25, top=.74, wspace=.14)
        fig.suptitle(title, x=.086, y=.966, ha="left", fontweight="bold", fontsize=16)
        caption = ("Среднее |отклонение| по сетям в каждом эпизоде" if thermal
                   else "На границе каждой фазы. Для серий 96 + 8 нанесена конечная точка.")
        fig.text(.086, .865, f"{n} сетей · {caption}", fontsize=10)
        ends = [LENGTH * i for i in range(1, len(PHASES) + 1)]
        for reader, ax in zip(READERS, axs, strict=True):
            ax.set_title(reader, loc="left", fontweight="bold")
            for factor in FACTORS:
                arm, (label, col, style, marker) = f"{reader}_{factor}", STYLES[factor]
                if thermal:
                    ax.plot(range(1, len(curves[arm]) + 1), curves[arm],
                            label=label, color=col, linestyle=style, lw=1.65)
                else:
                    points = boundary[arm]
                    xy = [(div, points[h] / n) for div, h in zip(ends, PHASES, strict=True) if h in points]
                    ax.plot(*zip(*xy), label=label, color=col, linestyle=style, marker=marker,
                            ms=6 if len(xy) > 1 else 8, markerfacecolor="white", lw=1.65)
            for cut in ends[:-1]:
                if thermal:
                    ax.axvline(cut + .5, color="#b1bdca", linewidth=.85, zorder=0)
            if thermal:
                ax.set_xticks([k - LENGTH / 2 for k in ends], PHASE_LABELS, fontsize=9)
                ax.set_xlim(0, ends[-1] + 1)
            else:
                ax.set_xticks(ends, PHASE_LABELS, fontsize=9)
                ax.set_xlim(LENGTH * .65, ends[-1] + LENGTH * .32)
                ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
            ax.set_ylim(bottom=0)
            ax.grid(axis="y")
            ax.set_axisbelow(True)
        axs[0].set_ylabel("Условные единицы" if thermal else "Доля сетей")
        fig.legend(*axs[0].get_legend_handles_labels(), loc="lower left", bbox_to_anchor=(.076, .047),
                   ncols=len(FACTORS), frameon=False, fontsize=9, columnspacing=1.45)
        name = "temperature.svg" if thermal else "inactivity.svg"
        with BytesIO() as encoded:
            fig.savefig(encoded, format="svg", metadata={"Date": None, "Title": title})
            lines = encoded.getvalue().splitlines()
        (out / name).write_bytes(b"\n".join(line.rstrip() for line in lines) + b"\n")
        plt.close(fig)


def publish(raw, analysis, out):
    results = read_json(analysis / "results.json")
    phase, networks, alarms, restarts, pairs = (
        list(csv_rows(analysis / f"{name}.csv")) for name in ("phase", "networks", "timeouts", "restart", "pairs")
    )
    n = results["networks"]
    curves, boundary = measured_curves(raw, phase, alarms, n)
    out.mkdir(parents=True)
    write_csv(out / "temperature.csv", ("branch", "phase", "step", "mean_abs_error"), (
        (b, PHASES[k // LENGTH], k % LENGTH + 1, x) for b in ARMS for k, x in enumerate(curves[b])
    ))
    write_csv(out / "inactivity.csv", ("branch", "phase", "networks_without_nonzero", "networks", "fraction"), (
        (b, h, count, n, count / n) for b in ARMS for h, count in boundary[b].items()
    ))
    write_csv(out / "contrasts_by_network.csv", ("id", "seed", "left", "right", "metric", "x", "y", "x_minus_y"),
              paired_rows(results.get("contrasts", results.get("descriptive")), networks, alarms))
    for name in ("phase", "networks", "timeouts", "restart", "pairs", "contrasts_by_network"):
        fp = out / f"{name}.csv" if name == "contrasts_by_network" else analysis / f"{name}.csv"
        with fp.open("rb") as source, compressed(out / f"{name}.csv.gz") as destination:
            copyfileobj(source, destination)
        if fp.parent == out:
            fp.unlink()
    for name in ("means.csv", "results.json"):
        copyfile(analysis / name, out / name)
    summary = describe(phase, alarms, restarts, pairs)
    (out / "diagnostics.json").write_bytes((json.dumps(summary, indent=2, sort_keys=True) + "\n").encode())
    plot_curves(out, curves, boundary, n)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("raw", type=Path)
    p.add_argument("analysis", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    publish(a.raw, a.analysis, a.output)
