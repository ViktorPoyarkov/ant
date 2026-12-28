"""Draw the registered swap recovery curve from the confirmed 64-episode blocks."""
import argparse
import csv
from pathlib import Path
from html import escape


def plot(source, destination):
    with source.open(encoding="ascii", newline="") as f:
        rows = list(csv.DictReader(f))
    traces = {m: [r for r in rows if r["world"] == "swap" and r["mode"] == m]
              for m in ("joint", "no_clock")}
    if any([int(r["end"]) for r in series] != list(range(64, 2049, 64)) for series in traces.values()):
        raise ValueError("missing swap blocks")
    n = int(traces["joint"][0]["episodes"]) // 64
    left, top, width, height = 115, 160, 1000, 335

    def x(t):
        return left + t/2048*width

    def y(p):
        return top + height*(1-p)

    def label(tx, ty, value, size=19, anchor="start", color="#274154", weight="normal"):
        return (f'<text x="{tx:.1f}" y="{ty:.1f}" text-anchor="{anchor}" fill="{color}" '
                f'font-size="{size}" font-weight="{weight}">{escape(str(value))}</text>')

    def line(x0, yy, x1, y1, stroke="#ccdce1", more=""):
        return f'<line x1="{x0:.1f}" y1="{yy:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" stroke="{stroke}" {more}/>'

    output = ['<svg xmlns="http://www.w3.org/2000/svg" width="1210" height="635" viewBox="0 0 1210 635" role="img">',
              '<title>ANT N7.12. Восстановление выбора датчика после смены ролей</title>',
              '<rect width="1210" height="635" fill="white"/>', '<g font-family="Arial, sans-serif">',
              label(73, 61, "ANT N7.12 · Восстановление выбора датчика", 35, weight="bold"),
              label(73, 96, f"Мир swap, {n} сетей. Полезный датчик первым ходом, доля всех эпизодов в блоке."),
              f'<rect x="{x(1792):.1f}" y="{top}" width="{x(2048)-x(1792):.1f}" height="{height}" fill="#e1f0eb"/>']
    for p in range(0, 101, 20):
        ty = y(p/100)
        output.extend((line(left, ty, left+width, ty), label(left-14, ty+6, f"{p}%", anchor="end")))
    for t in range(0, 2049, 256):
        output.append(label(x(t), top+height+29, str(t).replace("1024", "1 024"), anchor="middle"))
    output.extend((line(x(1024), top, x(1024), top+height, "#284757", 'stroke-dasharray="6 5" stroke-width="2"'),
                   label(x(1024)+12, top+23, "Смена ролей", weight="bold"),
                   label(x(1920), top+23, "Последние 256", anchor="middle", weight="bold"),
                   label(x(1024), top+height+63, "Номер эпизода", anchor="middle")))
    for mode, color, label_text, tx, dash in (("no_clock", "#ae492d", "Надбавка отключена после смены", 455, 'stroke-dasharray="9 6"'),
                                             ("joint", "#007c70", "С надбавкой", 115, "")):
        points = [(x(int(r["end"])-32), y(float(r["signal_all"]))) for r in traces[mode]]
        points_text = " ".join(f"{a:.1f},{b:.1f}" for a,b in points)
        output.append(f'<polyline points="{points_text}" fill="none" stroke="{color}" stroke-width="4" {dash}/>')
        output.extend(f'<circle cx="{a:.1f}" cy="{b:.1f}" r="3.4" stroke="{color}" stroke-width="2" fill="white"/>' for a,b in points)
        output.extend((line(tx, 597, tx+44, 597, color, f'stroke-width="4" {dash}'), label(tx+56, 603, label_text)))
    output.extend(("</g>", "</svg>"))
    with destination.open("x", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(output)+"\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("curve", type=Path)
    p.add_argument("chart", type=Path)
    a = p.parse_args()
    plot(a.curve, a.chart)
