"""Plot the ten paired criteria in the two experiments, from their summaries."""
from html import escape
from math import ceil, floor, log10
from pathlib import Path

from ant.n2.readout_experiment import read

ROOT = Path("results/n6")
FIGURE = ROOT/"port_comparisons.svg"


def render(confirm, network):
    ink, muted, a, b = "#102d40", "#486376", "#006d61", "#994318"
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1360 1220" width="1360" height="1220" '
           'role="img" aria-labelledby="title description">',
           '<title id="title">ANT N6.5 · адрес и надёжность входа</title>',
           '<desc id="description">Парные интервалы 256 сетей и 64 сетей с обучением всех клеток. '
           'В первых двух группах правее нуля лучше. В третьей группе проверяется верхняя граница ущерба.</desc>',
           '<rect width="1360" height="1220" fill="#f8fafb"/>',
           '<g font-family="Arial, DejaVu Sans, sans-serif">']

    def text(x, y, label, size=18, color=ink, weight=400, anchor="start"):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{weight}" '
                   f'text-anchor="{anchor}">{escape(label)}</text>')

    def line(x, y, x2, y2, stroke, w=1):
        svg.append(f'<line x1="{x}" y1="{y}" x2="{x2}" y2="{y2}" stroke="{stroke}" stroke-width="{w}"/>')

    def number(x):
        return f"{1000*x:.3f}".replace(".", ",").replace("-", "−")

    def group(y, heading, rows, bound=0.):
        text(40, y, heading, 23, ink, 700)
        values = [[report["effects"][case][pair][metric] for report in (confirm, network)]
                  for _, case, pair, metric in rows]
        left = min([0.]+[v["low"] for pair in values for v in pair])
        right = max([bound]+[v["high"] for pair in values for v in pair])
        unit = 10**floor(log10((right-left)/5))
        step = next(j*unit for j in (1, 2, 2.5, 5, 10) if j*unit >= (right-left)/6)
        lo, hi = min(-1, floor(left/step)), max(1, ceil(right/step))
        def x(value):
            return round(355+548*(value/step-lo)/(hi-lo), 2)
        start = y+52
        stop = start+len(rows)*70
        for tick in range(lo, hi+1):
            z = x(tick*step)
            label = f"{1000*tick*step:g}".replace(".", ",").replace("-", "−")
            text(z, y+41, label, 16, muted, anchor="middle")
            line(z, start, z, stop, "#d5e2e8")
        line(x(bound), start, x(bound), stop, "#506779", 2)
        text(952, y+41, "Среднее и 95%-й интервал", 17, muted, 700)
        for j, ((label, *_), pairs) in enumerate(zip(rows, values, strict=True)):
            cy = start+35+70*j
            if j:
                line(40, cy-35, 1312, cy-35, "#dce5e9")
            text(40, cy+6, label, 18)
            for i, (v, color) in enumerate(zip(pairs, (a, b), strict=True)):
                z = cy-13+26*i
                low, mean, high = (x(v[k]) for k in ("low", "mean", "high"))
                line(low, z, high, z, color, 4)
                for side in (low, high):
                    line(side, z-5, side, z+5, color, 2)
                if i:
                    svg.append(f'<rect x="{mean-6}" y="{z-6}" width="12" height="12" fill="{color}"/>')
                else:
                    svg.append(f'<circle cx="{mean}" cy="{z}" r="7" fill="{color}"/>')
                txt = number(v["mean"])+"   ["+number(v["low"])+"   …   "+number(v["high"])+"]"
                text(952, z+6, txt, 18, color, 600)

    text(40, 40, "ANT   /   N6.5      •      ПАМЯТЬ О ЛОКАЛЬНОМ ВХОДЕ", 16, muted, 700)
    text(40, 88, "Где помогает постоянный адрес и сколько стоит доверие", 32, ink, 700)
    text(40, 127, "Разности Brier × 1 000. В первых двух группах положительный результат означает выигрыш.", 20)
    svg.append(f'<circle cx="49" cy="163" r="7" fill="{a}"/>')
    text(69, 170, "Один отправитель учится · 256 сетей", 19, a, 700)
    svg.append(f'<rect x="540" y="157" width="12" height="12" fill="{b}"/>')
    text(567, 170, "Учатся все 16 клеток · 64 сети", 19, b, 700)
    group(222, "01    Выигрыш port за все 4 096 тактов по двум каналам", [
        (case+"  /  "+label, case+"_ABA", ref+"_minus_port", "brier")
        for case in ("balanced", "mixed") for ref, label in (("levels", "уровни"), ("rotated", "перемешивание"))])
    group(608, "02    Выигрыш trust на истинных AC в balanced", [
        (label+"  /  "+ref, "balanced_ABA", ref+"_minus_trust", window+"_positive")
        for window, label in (("change", "После смены"), ("return", "После возврата")) for ref in ("or", "port2")])
    group(992, "03    Дополнительная ошибка trust без AC в balanced. Интервал должен быть левее черты 0,977", [
        (label+"  /  уровни", "balanced_ABA", "trust_minus_levels", window+"_negative")
        for window, label in (("change", "После смены"), ("return", "После возврата"))], 1/1024)
    return "\n".join([*svg, "</g></svg>", ""])


if __name__ == "__main__":
    content = render(*(read(ROOT/f"port-{name}"/"summary.json") for name in ("confirm", "network")))
    with FIGURE.open("x", encoding="utf8", newline="\n") as f:
        f.write(content)
