"""Rebuild the N7.1 interval chart and offline comparison from the released evidence."""
import argparse
from json import dumps
from pathlib import Path

from ant.n2.readout_experiment import read
from ant.n4.common import load_rows
from ant.n71.analysis import TESTS
from ant.n71.memory import ARMS
from tools.n71_diagnostics import ROOT

LABELS = dict(fixed="Срок 40", uniform="По пользе", blind="Случайно",
              confidence="По повтору", shuffle="Перестановка", slow="Срок 96",
              all="Все полезные", permuted="Без квоты", confirmed="Повтор + польза")
INK, MUTED, GOOD, WARN = "#163b38", "#496761", "#087966", "#af4729"


def ru(value, places=2):
    return f"{value:+.{places}f}".replace(".", ",").replace("-", "−")


def chart(report):
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 752" '
           'width="1200" height="752" role="img" aria-labelledby="title desc">',
           '<title id="title">N7.1. Эффект продления по повтору и пользе</title>',
           '<desc id="desc">Слева выигрыш в сохранении после паузы, справа снижение отклонения. '
           'Внизу три проверки побочных эффектов. Интервалы 95 процентов.</desc>',
           '<rect width="1200" height="752" fill="#f7f7ef"/>',
           '<g font-family="Arial,DejaVu Sans,sans-serif" fill="#163b38">']

    def label(x, y, s, size=17, color=INK, weight=400, anchor="start"):
        out.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
                   f'font-weight="{weight}" text-anchor="{anchor}">{s}</text>')

    def line(x, y, x2, y2, color, width=1):
        out.append(f'<path d="M{x:.2f} {y} L{x2:.2f} {y2}" stroke="{color}" '
                   f'stroke-width="{width}" stroke-linecap="round"/>')

    label(40, 43, "ANT    /    N7.1      •      256 СЕТЕЙ      /      ПАРНЫЕ ИНТЕРВАЛЫ 95%", 15, GOOD, 700)
    label(1160, 44, f'Выполнено {report["passed"]} из 13 условий', 18, WARN, 700, "end")
    label(40, 90, "Что даёт продление по повтору и пользе", 33, INK, 700)
    label(40, 125, "Для выигрыша весь интервал должен быть правее нуля. Зелёный цвет отмечает выполненные условия.", 18, MUTED)
    label(40, 177, "Сравнение", 18, MUTED, 700)
    effects, checks = report["contrasts"]["both"], report["checks"]
    for j, m in enumerate(TESTS):
        y = 251 + j*53
        if not j % 2:
            out.append(f'<rect x="30" y="{y-24}" width="1140" height="48" rx="6" fill="#eaf0e9"/>')
        label(41, y+6, LABELS[m], 18, INK, 700)
        label(206, y+5, m, 14, MUTED)
    for x, key, title, low, high, ticks, factor, digits in (
        (340, "retention", "Верный ответ после паузы, п. п.", -40, 70, (-40, 0, 40, 70), 100, 2),
        (770, "cost", "Снижение отклонения, ед.", -.01, .03, (-.01, 0, .01, .02, .03), 1, 4),
    ):
        def px(value):
            return x + (value-low) * 268 / (high-low)
        label(x, 177, title, 19, INK, 700)
        for v in ticks:
            line(px(v), 220, px(v), 488, "#74938b" if v == 0 else "#d4e0da", 2 if v == 0 else 1)
            label(round(px(v), 2), 209, str(v).replace(".", ",").replace("-", "−"), 14, MUTED, 400, "middle")
        for j, m in enumerate(TESTS):
            y = 251 + j*53
            v = effects[m][key]
            color = GOOD if checks[key+"/"+m] else WARN
            a, b, c = (px(v[t]*factor) for t in ("low", "mean", "high"))
            line(a, y, c, y, color, 3)
            for edge in (a, c):
                line(edge, y-6, edge, y+6, color, 2)
            out.append(f'<circle cx="{b:.2f}" cy="{y}" r="6.5" fill="{color}"/>')
            label(x+378, y+6, ru(v["mean"]*factor, digits), 18, color, 700, "end")
    line(40, 511, 1160, 511, "#bfcec6")
    label(40, 551, "Побочные эффекты относительно срока 40", 23, INK, 700)
    for j, (k, title, factor, unit, limit) in enumerate((
            ("background", "Сильные ответы на фон", 100, "п. п.", 2),
            ("neutral", "Ответы на нейтральный образ", 100, "п. п.", 2),
            ("forget", "Задержка смены реакции", 1, "эп.", 8))):
        x = 40 + j*383
        z = effects["fixed"][k]
        color = GOOD if checks[k+"/fixed"] else WARN
        label(x, 598, title, 18, INK, 700)
        label(x, 636, ru(z["mean"]*factor, 3 if k == "forget" else 2)+" "+unit, 27, color, 700)
        label(x, 666, f'Верхняя граница {ru(z["high"]*factor)} при допуске +{limit}', 15, MUTED)
    label(40, 721, "10 000 выборок сетей с возвращением. Обе фазы имеют равный вес. Срок отказа измерен после обмена ролями.", 16, MUTED)
    return "\n".join([*out, "</g>", "</svg>", ""])


def figures():
    root = ROOT/"retention-confirm"
    report = read(root/"summary.json")
    post = [r for r in load_rows(root) if r["case"] == "after"]
    cdf = {m: [sum(r["model"] == m and r["reached"] and r["forget"] <= t for r in post)
               for t in range(0, 257, 8)] for m in ARMS}
    payload = dict(labels=LABELS, cdf=cdf, stats=report, diagnostic=read(ROOT/"opportunity.json"))
    template = Path(__file__).with_name("n71_lab.template.html").read_text(encoding="utf-8")
    return {"retention_intervals.svg": chart(report),
            "retention_lab.html": template.replace("__PAYLOAD__", dumps(payload, ensure_ascii=False,
                                                                       separators=(",", ":")))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for name, text in figures().items():
        path = ROOT/name
        if args.check:
            if path.read_bytes() != text.encode():
                raise ValueError(f"stale figure {path}")
            print("Verified", path)
        else:
            path.write_text(text, encoding="utf-8", newline="\n")
