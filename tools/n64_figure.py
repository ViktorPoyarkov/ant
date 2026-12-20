"""Render paired N6.4 intervals as accessible SVG from verified summaries."""
from html import escape
from math import ceil, floor
from pathlib import Path
from ant.n2.readout_experiment import read

ROOT = Path("results/n6")
FIGURE = ROOT/"field_comparisons.svg"


def number(v):
    return f"{v:.5f}".replace(".", ",").replace("-", "−")


def render(confirm, network):
    def get(report, case, key="brier", baseline="or"):
        return report["effects"][case][key][baseline+"_minus_levels"]
    main = [
        ("Со сменой · общая ошибка", get(confirm, "mixed_ABA")),
        ("Со сменой · AC после смены", get(confirm, "mixed_ABA", "change_positive")),
        ("Со сменой · AC после возврата", get(confirm, "mixed_ABA", "return_positive")),
        ("Со сменой · перемешивание", get(confirm, "mixed_ABA", baseline="sham")),
        ("Без смены · общая ошибка", get(confirm, "mixed_AAA")),
        ("Без смены · перемешивание", get(confirm, "mixed_AAA", baseline="sham"))]
    other = [(label, get(network, case+"_ABA")) for label, case in (
        ("Независимый шум", "mixed"), ("Общий шум", "shared"),
        ("Один вход отключён", "drop"), ("Вместо него копия другого", "duplicate"))]
    ink, muted = "#142d43", "#425f72"
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1320 922" width="1320" height="922" '
           'role="img" aria-labelledby="title caption">',
           '<title id="title">ANT N6.4 · выигрыш от трёх уровней сигнала</title>',
           '<desc id="caption">Показаны средние и парные интервалы. Положительный знак означает '
           'снижение ошибки по сравнению с контролем.</desc>',
           '<rect width="1320" height="922" fill="#f8fafc"/>',
           '<g font-family="Arial, DejaVu Sans, sans-serif">']

    def text(x, y, label, size=19, color=ink, weight=400, anchor="start"):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{weight}" '
                   f'text-anchor="{anchor}">{escape(label)}</text>')

    def line(a, b, c, d, color, width=1):
        svg.append(f'<line x1="{a}" y1="{b}" x2="{c}" y2="{d}" stroke="{color}" stroke-width="{width}"/>')

    text(40, 43, "ANT   /   N6.4     •     РЕДКИЕ СОБЫТИЯ И ШУМ", 16, muted, 700)
    text(40, 90, "Как меняется ошибка, когда слышно число голосов", 34, ink, 700)
    text(40, 128, "Справа от нуля три уровня точнее. Точка — среднее снижение Brier, отрезок — парный 95%-й интервал.", 20)
    for rows, y, heading in ((main, 182, "Один отправитель учится   /   256 сетей"),
                             (other, 577, "Учатся все 16 клеток   /   32 сети")):
        text(40, y, heading, 23, ink, 700)
        text(923, y, "Среднее и границы интервала", 18, muted, 700)
        # Independent ranges, explicitly labelled on both panels.
        step = .0025
        lo = min(-1, floor(min(v["low"] for _, v in rows)/step))
        hi = max(1, ceil(max(v["high"] for _, v in rows)/step))
        def pos(value):
            return round(394+471*(value/step-lo)/(hi-lo), 2)
        for tick in range(lo, hi+1):
            x = pos(tick*step)
            if tick % (2 if hi-lo <= 12 else 4) == 0:
                text(x, y+37, "0" if tick == 0 else f"{tick*step:.3f}".replace(".", ","), 16, muted, 400, "middle")
                line(x, y+48, x, y+48+len(rows)*48, "#7e96a6" if not tick else "#dde6ed", 2 if not tick else 1)
        for j, (label, v) in enumerate(rows):
            cy = y+72+j*48
            a, m, b = [pos(v[k]) for k in ("low", "mean", "high")]
            color = "#007669" if v["low"] > 0 else ("#ae4427" if v["high"] < 0 else "#51677b")
            line(a, cy, b, cy, color, 4)
            for x in (a, b):
                line(x, cy-6, x, cy+6, color, 2)
            svg.append(f'<circle cx="{m}" cy="{cy}" r="7" fill="{color}" stroke="white" stroke-width="2"/>')
            text(40, cy+7, label, 19)
            text(923, cy+7, number(v["mean"])+"  ["+number(v["low"])+", "+number(v["high"])+"]", 19, color, 700)
    line(40, 837, 1275, 837, "#bfceda")
    text(40, 869, "База — OR, кроме строк с перемешиванием. В них сохранены биты OR и распределение числа голосов.", 18, muted)
    text(40, 899, "AC — только истинные события за 1 024 такта. Остальные строки — обе цели за 4 096 тактов. Шкалы панелей различны.", 18, muted)
    return "\n".join([*svg, "</g></svg>", ""])


if __name__ == "__main__":
    content = render(*(read(ROOT/f"field-{name}"/"summary.json") for name in ("confirm", "network")))
    with FIGURE.open("x", encoding="utf8", newline="\n") as f:
        f.write(content)
