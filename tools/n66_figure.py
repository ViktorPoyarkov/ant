"""Render all predeclared contrasts on their original Brier scale, in millionths."""
from html import escape
from math import ceil, floor, log10
from pathlib import Path

from ant.n2.readout_experiment import read

ROOT = Path("results/n6")
FIGURE = ROOT/"prefix_intervals.svg"


def panels(summary):
    e, r = summary["effects"], summary["retention"]
    mixed = e["all_mixed_ABA"]
    gains = [(title, mixed[name]["brier"], 0.) for name, title in (
        ("levels", "ABA   ·   уровни"), ("quarter", "ABA   ·   четверть поправки"),
        ("half", "ABA   ·   половина поправки"), ("rotated", "ABA   ·   случайный адрес"))]
    gains.append(("AAA   ·   уровни", e["all_mixed_AAA"]["levels"]["brier"], 0.))
    retain = [(label, r[key+"_ABA"], 0.) for key, label in (
        ("all_balanced", "Все   ·   balanced"), ("focal_balanced", "Один   ·   balanced"),
        ("focal_mixed", "Один   ·   mixed"))]
    harm = {"positive": [], "negative": []}
    for sub, rows in harm.items():
        margin = .001 if sub == "positive" else 1/1024
        for condition in ("mixed", "balanced"):
            estimates = e["all_"+condition+"_ABA"]["harm"]
            for key, label in (("change", "смена"), ("return", "возврат")):
                rows.append((condition+"   ·   "+label, estimates[key+"_"+sub], margin))
    return [
        ("01    Все учатся, mixed. Выигрыш над каждым контролем", gains),
        ("02    Сколько осталось сверх половины выигрыша port", retain),
        ("03    Все учатся. Дополнительная ошибка AC за весь период и на истинных AC",
         [("mixed   ·   весь канал AC", mixed["harm"]["ac_brier"], .00005)]+harm["positive"]),
        ("04    Все учатся. Дополнительная ошибка при отсутствии AC", harm["negative"])]


def render(summary):
    ink, muted, ok, miss = "#142e43", "#4a6478", "#006d61", "#ac431b"
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1400 1560" width="1400" height="1560" '
           'role="img" aria-labelledby="title desc">',
           '<title id="title">ANT N6.6 · проверка короткой памяти</title>',
           '<desc id="desc">17 сравнений с парными интервалами на 256 сетях. Вертикальная черта '
           'отмечает требуемую границу для каждой строки. Рядом указаны результаты проверок.</desc>',
           '<rect width="1400" height="1560" fill="#f8fafc"/>',
           '<g font-family="Arial, DejaVu Sans, sans-serif">']

    def text(x, y, label, size=18, color=ink, weight=400, anchor="start"):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{weight}" '
                   f'text-anchor="{anchor}">{escape(label)}</text>')

    def line(x, y, u, v, color, width=1):
        svg.append(f'<line x1="{x}" y1="{y}" x2="{u}" y2="{v}" stroke="{color}" stroke-width="{width}"/>')

    def number(x):
        return f"{x*1e6:.1f}".replace(".", ",").replace("-", "−")

    def plot(top, title, rows, upper):
        text(40, top, title, 23, ink, 700)
        text(40, top+36, "Интервал левее черты" if upper else "Интервал правее нуля", 17, muted)
        text(936, top+36, "Среднее и 95%-й интервал", 17, muted, 700)
        text(1352, top+36, "Итог", 17, muted, 700, "end")
        lo = min([0.]+[v["low"] for _, v, limit in rows])
        hi = max([limit for _, _, limit in rows]+[v["high"] for _, v, _ in rows])
        unit = 10**floor(log10((hi-lo)/5))
        step = next(k*unit for k in (1, 2, 2.5, 5, 10) if k*unit >= (hi-lo)/6)
        left = min(-1, floor(lo/step))
        right = max(1, ceil(hi/step))
        def x(value):
            return round(385+505*(value/step-left)/(right-left), 2)
        y0 = top+50
        for i in range(left, right+1):
            u = x(step*i)
            line(u, y0, u, y0+len(rows)*52, "#d9e5eb")
            label = f"{step*i*1e6:g}".replace(".", ",").replace("-", "−")
            text(u, top+36, label, 15, muted, anchor="middle")
        for j, (label, v, bound) in enumerate(rows):
            passed = v["high"] < bound if upper else v["low"] > bound
            color = ok if passed else miss
            cy = y0+26+52*j
            if j:
                line(40, cy-26, 1352, cy-26, "#e2e9ee")
            text(40, cy+6, label, 18)
            line(x(bound), cy-20, x(bound), cy+20, ink, 2)
            a, mid, b = [x(v[k]) for k in ("low", "mean", "high")]
            line(a, cy, b, cy, color, 4)
            for u in (a, b):
                line(u, cy-6, u, cy+6, color, 2)
            svg.append(f'<circle cx="{mid}" cy="{cy}" r="7" fill="{color}" stroke="white" stroke-width="1.5"/>')
            values = number(v["mean"])+"  ["+number(v["low"])+" … "+number(v["high"])+"]"
            text(936, cy+6, values, 18, ink)
            text(1352, cy+6, "Да" if passed else "Нет", 18, color, 700, "end")
        return y0+len(rows)*52+53

    text(40, 42, "ANT   /   N6.6      •      256 СЕТЕЙ      •      10 000 ПАРНЫХ ВЫБОРОК", 16, muted, 700)
    text(40, 91, "Короткая память одиночных сигналов", 36, ink, 700)
    text(40, 132, "Разности Brier в миллионных долях. Точка показывает среднее, отрезок — 95%-й интервал.", 20)
    top = 193
    for i, (title, rows) in enumerate(panels(summary)):
        top = plot(top, title, rows, i >= 2)
    line(40, 1468, 1352, 1468, "#bdcfd9")
    text(40, 1501, "В группах 03 и 04 сравнение с уровнями. Допуски в миллионных долях — 50 за весь канал AC, 1 000 на истинных AC", 17, muted)
    text(40, 1531, "и 976,5625 при отсутствии AC. У каждой группы своя шкала. Решения рассчитаны до округления.", 17, muted)
    return "\n".join([*svg, "</g></svg>", ""])


if __name__ == "__main__":
    with FIGURE.open("x", encoding="utf8", newline="\n") as stream:
        stream.write(render(read(ROOT/"prefix"/"summary.json")))
