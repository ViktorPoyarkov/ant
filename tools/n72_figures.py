"""Publish a reproducible, offline N7.2 lab and an at-a-glance comparison."""
import argparse
import json
from pathlib import Path

from ant.n2.readout_experiment import read
from ant.n4.common import load_rows
from ant.n72.memory import ARMS
from ant.n72.world import CASES
from tools.verify_n72 import ROOT

NAMES = dict(fixed="Срок 40", slow="Срок 96", blind="Случайный выбор",
             confidence="Любые повторы", confirmed="Повтор и польза", effect="Повтор эффекта",
             confirmed_guard="Польза с отменой", effect_guard="Эффект с отменой")
COLORS = ("#145e55", "#b75733")


def diagram(summary):
    data = summary["means"]
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="1240" height="781" viewBox="0 0 1240 781" '
           'role="img" aria-labelledby="title desc">',
           '<title id="title">N7.2. Сохранение, нейтральные действия и цена управления</title>',
           '<desc id="desc">Восемь правил хранения при двух способах принятия решения. '
           'На графике показаны средние на 256 новых сетях.</desc>',
           '<rect width="1240" height="781" fill="#f7f7f1"/>',
           '<g font-family="Arial,DejaVu Sans,sans-serif" fill="#183c39">']

    def text(x, y, label, size=17, weight=400, color="#183c39", align="start"):
        out.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
                   f'fill="{color}" text-anchor="{align}">{label}</text>')

    def bar(x, y, w, color, h):
        out.append(f'<rect x="{x}" y="{y}" width="{w:.2f}" height="{h}" rx="{h/2}" fill="{color}"/>')

    def fmt(value, digits):
        return f"{value:.{digits}f}".replace(".", ",")

    text(35, 44, "ANT    /    N7.2      •      256 СЕТЕЙ", 16, 700, COLORS[0])
    text(1200, 44, f'Выполнено {summary["passed"]} из 16 условий', 18, 700, COLORS[1], "end")
    text(35, 96, "Что сеть помнит и когда действует", 38, 700)
    text(35, 134, "Обычная частота событий. Каждое правило сравнивается на одних и тех же входах.", 19)
    for x, label, color in ((36, "Любой ненулевой прогноз", COLORS[0]),
                            (365, "Прогноз от 0,10 по модулю", COLORS[1])):
        bar(x, 165, 30, color, 9)
        text(x+42, 176, label, 17, 600, color)
    for x, title, note in ((35, "Память", "правило продления"), (277, "После паузы", "сильный верный ответ"),
                           (565, "Старый образ", "принят после смены"),
                           (892, "Отклонение", "меньше — лучше")):
        text(x, 227, title, 21, 700)
        text(x, 252, note, 16, 400, "#4b6961")
    peak = max(data["both"][m][f"natural_{gate}_cost"] for gate in ("sign", "threshold") for m in ARMS)
    for i, m in enumerate(ARMS):
        y = 292+i*52
        if i % 2 == 1:
            bar(23, y-25, 1194, "#e9f0e9", 50)
        text(35, y+6, NAMES[m], 18, 700)
        z = data["both"][m]["retention"]
        bar(277, y-6, 161, "#d7e1dc", 12)
        bar(277, y-6, z*161, "#366c89", 12)
        text(524, y+6, fmt(z*100, 1)+"%", 17, 600, "#2d5a74", "end")
        for j, mode in enumerate(("sign", "threshold")):
            key = f"natural_{mode}_"
            y0 = y-10+j*20
            a = data["swap"][m][key+"acceptance"]
            loss = data["both"][m][key+"cost"]
            for x, w, label in ((565, 195*a, fmt(100*a, 1)+"%"),
                                (892, 200*loss/peak, fmt(loss, 4))):
                bar(x, y0-4, 195 if x == 565 else 200, "#dae3dd", 8)
                bar(x, y0-4, w, COLORS[j], 8)
                text(x+284, y0+6, label, 16, 600, COLORS[j], "end")
    text(35, 723, "Память и отклонение усреднены по двум фазам. Старый образ после обмена не меняет температуру.", 17)
    text(35, 752, "Для него показана доля принятых предложений на шагах 97–256 второй фазы. Нейтральное действие бесплатно.", 17)
    return "\n".join([*out, "</g>", "</svg>", ""])


def build():
    root = ROOT/"separation-confirm"
    result = read(root/"summary.json")
    rows = load_rows(root)
    buckets = {}
    # Exact numerator at each deadline. Unreached networks stay outside the curve.
    for case in ("swap", "quiet", "reverse"):
        for arm in ARMS:
            group = [r for r in rows if r["case"] == case and r["model"] == arm]
            for key, flag in (("forget", "reached"), ("sign_time", "sign_reached")):
                buckets[case+"-"+arm+"-"+key] = [
                    sum(r[flag] and r[key] <= t for r in group) for t in range(0, 257, 8)]
    data = dict(names=NAMES, cases=CASES[1:], cdf=buckets, networks=result["networks"],
                means=result["means"], passed=result["passed"])
    base = Path(__file__).with_name("n72_lab.template.html").read_text(encoding="utf8")
    return {"separation_lab.html": base.replace("__N72__", json.dumps(data, ensure_ascii=False,
                                                                      separators=(",", ":"))),
            "separation.svg": diagram(result)}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    for filename, content in build().items():
        path = ROOT/filename
        if args.check:
            if path.read_bytes() != content.encode():
                raise ValueError(f"stale plot {path}")
            print("Verified", path)
        else:
            path.write_bytes(content.encode())
