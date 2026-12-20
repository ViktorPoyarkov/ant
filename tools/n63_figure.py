"""Generate the six safety intervals directly from the locked N6.3 report."""
from html import escape
from math import ceil, floor
from pathlib import Path

from ant.n2.readout_experiment import read

ROOT = Path("results/n6/guard-confirm")
FIGURE = ROOT/"safeguards.svg"
GROUPS = (
    ("Ошибка на истинных AC", "rare_margin", ("change_positive", "return_positive"),
     ("После смены", "После возврата")),
    ("Потеря полноты AC", "recall_margin", ("change_recall_loss", "return_recall_loss"),
     ("После смены", "После возврата")),
    ("Ошибка при шуме без смены", "noise_margin", ("noise_brier", "noise_late"),
     ("Все 4 096 тактов", "Последние 512")),
)


def number(x):
    return f"{x:.6f}".replace(".", ",").replace("-", "−")


def render(cfg, report):
    contrasts = report["contrasts"]
    values = [contrasts[key][side]/cfg[margin] for _, margin, names, _ in GROUPS
              for key in names for side in ("low", "high")]
    lo = min(0, floor(min(values)*2)/2)
    hi = max(1.5, ceil(max(values)*2)/2)

    def x(z):
        return round(365+515*(z-lo)/(hi-lo), 2)

    dark, muted = "#122f47", "#425c70"
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="1340" height="736" viewBox="0 0 1340 736" '
             'role="img" aria-labelledby="title desc">',
             '<title id="title">N6.3 · Проверка быстрой паузы</title>',
             '<desc id="desc">Точка показывает парное среднее. Весь интервал должен быть левее границы допуска.</desc>',
             '<rect width="1340" height="736" fill="#fafcfd"/>',
             '<g font-family="Arial, DejaVu Sans, sans-serif">']

    def text(x0, y, label, size=19, color=dark, weight=400, anchor="start"):
        parts.append(f'<text x="{x0}" y="{y}" fill="{color}" font-weight="{weight}" '
                     f'font-size="{size}" text-anchor="{anchor}">{escape(label)}</text>')

    def line(a, b, c, d, color, width=1):
        parts.append(f'<line x1="{a}" y1="{b}" x2="{c}" y2="{d}" stroke="{color}" stroke-width="{width}"/>')

    text(38, 43, "ANT  /  N6.3     •     256 НЕЗАВИСИМЫХ СЕТЕЙ", 16, muted, 700)
    text(38, 91, "Быстрая пауза и допустимый ущерб", 35, dark, 700)
    text(38, 127, "Для каждого показателя весь 95%-й интервал должен лежать левее 100% его допуска.", 21)
    text(38, 179, "Показатель и окно", 18, muted, 700)
    text(918, 179, "Среднее и 95%-й интервал", 18, muted, 700)
    parts.append(f'<rect x="{x(1)}" y="196" width="{880-x(1)}" height="445" fill="#fcece6"/>')
    step = 1 if hi-lo > 4 else .5
    ticks = {0, 1, lo, hi}
    ticks.update(step*i for i in range(ceil(lo/step), floor(hi/step)+1))
    for z in sorted(ticks):
        line(x(z), 196, x(z), 641, "#bd613a" if z == 1 else "#ccdae3", 2 if z in (0, 1) else 1)
        text(x(z), 179, f"{z*100:.0f}%", 17, "#963c1f" if z == 1 else muted, 700, "middle")

    for g, (title, margin, names, labels) in enumerate(GROUPS):
        top = 196+150*g
        line(36, top, 1302, top, "#cddae3")
        text(38, top+32, title, 20, dark, 700)
        text(918, top+32, "Допуск  "+number(cfg[margin]), 17, muted)
        for j, key in enumerate(names):
            y = top+71+45*j
            r = contrasts[key]
            color = "#007368" if report["checks"][key] else "#ae3c1b"
            left, center, right = [x(r[k]/cfg[margin]) for k in ("low", "mean", "high")]
            line(left, y, right, y, color, 4)
            for endpoint in (left, right):
                line(endpoint, y-7, endpoint, y+7, color, 2)
            parts.append(f'<circle cx="{center}" cy="{y}" r="7.5" fill="{color}" stroke="white" stroke-width="2"/>')
            text(52, y+7, labels[j])
            text(918, y+7, number(r["mean"])+"  ["+number(r["low"])+", "+number(r["high"])+"]", 18, color, 700)
    line(36, 641, 1302, 641, "#cddae3")
    text(38, 678, "Ошибка AC сравнивается с непрерывной передачей. Для полноты и шума база — исходная проверка N6.", 18, muted)
    text(38, 710, "На шкале показана доля допуска. Справа указаны исходные разности. Красные интервалы нарушают условие.", 18, muted)
    return "\n".join([*parts, "</g></svg>", ""])


if __name__ == "__main__":
    with FIGURE.open("x", encoding="utf8", newline="\n") as output:
        output.write(render(read(ROOT/"config.json"), read(ROOT/"summary.json")))
