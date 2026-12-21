"""Draw the registered N6.7 late comparisons and every protection interval."""
import argparse
from collections import Counter
from html import escape
from pathlib import Path
from xml.etree import ElementTree as ET

from ant.n2.readout_experiment import read
from tools.n67_diagnostics import classify

ROOT = Path("results/n6/recheck")
FIGURE = ROOT.with_name("recheck_intervals.svg")
STYLES = {"inside": ("#c4eee1", "#07594c", "✓", "в допуске"),
          "above": ("#ffd7c9", "#92371b", "↑", "выше допуска"),
          "uncertain": ("#ffedb3", "#74500c", "?", "граница внутри интервала")}


def draw(report, cfg):
    ink, green, muted, line = "#152f45", "#007465", "#425f74", "#cddbe3"
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1240" height="1176" '
           'viewBox="0 0 1240 1176" role="img" aria-labelledby="title desc">',
           '<title id="title">ANT N6.7 · Двойная проверка правила передачи</title>',
           '<desc id="desc">Поздний выигрыш в mixed ABA и границы ущерба после каждой смены. '
           'По строкам показаны среды и сценарии, по столбцам — события.</desc>',
           '<rect width="1240" height="1176" fill="#f4f8fa"/>',
           '<g font-family="Arial, DejaVu Sans, sans-serif">']

    def text(x, y, value, size=19, color=ink, weight=400, anchor="start"):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
                   f'font-weight="{weight}" text-anchor="{anchor}">{escape(str(value))}</text>')

    def rect(x, y, w, h, fill, radius=0):
        svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" fill="{fill}"/>')

    text(48, 48, "ANT     /     N6.7                                      256 СЕТЕЙ     ·     10 000 ПАРНЫХ ВЫБОРОК", 16, green, 700)
    text(48, 101, "Что даёт вторая проверка правила передачи", 38, ink, 700)
    rect(32, 134, 1176, 272, "#ffffff", 16)
    text(60, 175, "Поздний прогноз в mixed ABA", 26, ink, 700)
    text(1178, 174, "Такты 4097–8192    /    prefix_half", 18, muted, 400, "end")
    text(60, 206, "Выигрыш repeat над контролем, миллионные доли Brier. Правее нуля лучше.", 18, muted)
    text(1178, 237, "Среднее  [95% интервал]", 17, muted, 400, "end")

    def x(v):
        return round(345 + 0.225*v, 2)

    for v in (0, 500, 1000, 1500, 2000):
        rect(x(v), 247, 2 if not v else 1, 134, muted if not v else line)
        text(x(v), 237, v, 16, muted, 400, "middle")
    for y, (key, label) in zip((272, 318, 364), (("gate", "Обычная проверка"),
                             ("delay", "Только ожидание"), ("thin", "Случайный отбор")), strict=True):
        r = report["effects"]["mixed_ABA"]["prefix_half"][key]
        low, mid, high = (r[k]*1e6 for k in ("low", "mean", "high"))
        text(60, y+7, label, 20)
        rect(x(low), y-2, x(high)-x(low), 4, green)
        for edge in (low, high):
            rect(x(edge)-1, y-8, 2, 16, green)
        svg.append(f'<circle cx="{x(mid)}" cy="{y}" r="8" fill="{green}"/>')
        text(1178, y+7, f"{mid:+.0f}   [{low:.0f}, {high:.0f}]", 20, green, 700, "end")

    rect(32, 424, 1176, 722, "#ffffff", 16)
    text(60, 466, "Защитные проверки относительно gate", 26, ink, 700)
    n = sum(report["checks"].values())
    text(1178, 466, f"Пройдено {n} из {len(report['checks'])}", 22, ink, 700, "end")
    text(60, 498, "Окна по 1024 такта после события. Последний столбец охватывает все 8192 такта.", 18, muted)
    text(60, 550, "Среда и сценарий", 18, muted, 700)
    for base, title in ((334, "AC есть"), (716, "AC отсутствует")):
        text(base+147, 537, title, 19, ink, 700, "middle")
        for i in range(8):
            text(base+42*i, 565, i+1, 16, muted, 400, "middle")
    text(1123, 537, "Общий", 18, ink, 700, "middle")
    text(1123, 563, "Brier", 17, muted, 400, "middle")
    counts = Counter()
    seen = set()
    for h, env in enumerate(("mixed", "balanced")):
        for j, (path, label) in enumerate((("AAA", "Без смен"), ("ABA", "Одна пара"),
                    ("repeat", "Повтор"), ("neighbor", "Сосед"), ("async", "Три соседа"))):
            case = env+"_"+path
            y = 593+41*j+224*h
            if j % 2 == 0:
                rect(50, y-19, 1140, 38, "#f4f8fa", 6)
            text(60, y+6, env, 17, green if not h else ink, 700)
            text(164, y+6, label, 17)
            for i in range(17):
                kind = ("positive", "negative", "brier")[i//8]
                field = "brier" if i == 16 else f"e{i%8}_{kind}"
                cx = 1123 if i == 16 else 334+382*(i//8)+42*(i%8)
                if field not in report["guards"][case]:
                    rect(cx-4, y-1, 8, 2, line)
                    continue
                r = report["guards"][case][field]
                status = classify(r, cfg[kind+"_margin"])
                check = case+"_"+field
                if report["checks"][check] != (status == "inside"):
                    raise ValueError(check)
                seen.add(check)
                counts[status] += 1
                bg, fg, symbol, _ = STYLES[status]
                low, mid, high = (r[k]*1e6 for k in ("low", "mean", "high"))
                svg.append(f'<g><title>{check} · {mid:+.1f} [{low:.1f}, {high:.1f}] × 10⁻⁶</title>')
                rect(cx-17, y-16, 34, 32, bg, 6)
                text(cx, y+7, symbol, 20, fg, 700, "middle")
                svg.append('</g>')
    if seen != set(report["checks"]) or len(seen) != 80:
        raise ValueError("incomplete N6.7 matrix")
    rect(60, 796, 1118, 1, line)
    for cx, status in zip((77, 387, 697), STYLES, strict=True):
        bg, fg, symbol, label = STYLES[status]
        rect(cx-17, 1023, 34, 32, bg, 6)
        text(cx, 1046, symbol, 20, fg, 700, "middle")
        text(cx+32, 1046, f"{counts[status]}  {label}", 18, ink, 700)
    text(60, 1089, "1–2 — первая смена и возврат. Далее идут пары событий по источникам. Прочерк — нет условия.", 17, muted)
    text(60, 1118, "Допуски для верхней границы 95% интервала ущерба по столбцам — 0,001, 1/1024 и 0,0001.", 17, muted)
    svg.append("</g></svg>")
    return "\n".join(svg)+"\n"


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("write", "verify"))
    args = p.parse_args()
    data = draw(read(ROOT/"summary.json"), read(ROOT/"config.json"))
    ET.fromstring(data)
    if args.mode == "write":
        with FIGURE.open("x", encoding="utf8", newline="\n") as f:
            f.write(data)
    if FIGURE.read_text(encoding="utf8") != data:
        raise ValueError("chart differs from N6.7 summary")
    print("N6.7 figure verified")
