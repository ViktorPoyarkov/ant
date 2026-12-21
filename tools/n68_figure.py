"""Plot the registered decision and compare repeat and ER on exactly the same networks."""
import argparse
from collections import Counter
from html import escape
from math import ceil, floor, log10
from pathlib import Path
from xml.etree import ElementTree as ET

from ant.n2.readout_experiment import read

ROOT = Path("results/n6")
INK, NOTE, SEA, LINE = "#172f46", "#476077", "#066c63", "#ccd9e3"
COLORS = {"inside":"#137769", "uncertain":"#ad6600", "above":"#b33e2b"}
SYMBOL = {"inside":"✓", "uncertain":"?", "above":"↑"}
PALE = {"inside":"#d0f0e7", "uncertain":"#ffedc1", "above":"#ffdfd6"}


class Page:
    def __init__(self, height, title, subtitle):
        self.body = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="{height}" '
                     f'viewBox="0 0 1280 {height}" role="img" aria-labelledby="title desc">',
                     f'<title id="title">{escape(title)}</title><desc id="desc">{escape(subtitle)}</desc>',
                     '<g font-family="Arial, DejaVu Sans, sans-serif">']
        self.rect(0,0,1280,height,"#f2f6f9")
        self.text(50,46,"ANT     /     N6.8      •      256 СЕТЕЙ",17,SEA,700)
        self.text(1230,46,"10 000 парных выборок     /     prefix_half",17,NOTE,400,"end")
        self.text(50,99,title,37,INK,700)
        self.text(50,137,subtitle,20,NOTE)

    def text(self,x,y,s,size=18,color=INK,weight=400,anchor="start"):
        self.body.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
                         f'font-weight="{weight}" text-anchor="{anchor}">{escape(str(s))}</text>')

    def rect(self,x,y,w,h,fill,r=0):
        self.body.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}"/>')

    def done(self):
        source = "\n".join(self.body+["</g></svg>",""])
        ET.fromstring(source)
        return source


def signed(x):
    return f"{x*1e6:+.0f}".replace("-","−")


def overview(s,d):
    p = Page(1120,"Когда клетке стоит менять правило передачи",
             "ER допускает раннее принятие и снижает порог различий при повторной победе.")
    p.rect(32,166,1216,470,"white",16)
    p.text(60,209,"Поздний выигрыш ER в шумной среде",26,INK,700)
    p.text(1218,208,"mixed ABA    /    такты 4097–8192",18,NOTE,400,"end")
    p.text(60,245,"Миллионные доли Brier. Правее нуля ошибка ER меньше. Линии показывают 95% интервалы.",18,NOTE)
    items = [("Исходный gate","gate"),("Двойная проверка","repeat"),("Ожидание без проверки","delay"),
             ("Случайный отбор","rate"),("Те же пропуски","skip"),("Сверх половины выигрыша","retention")]
    stats = dict(s["late"]["mixed_ABA"],retention=s["retention"])
    lo = min(0,min(a["low"]*1e6 for a in stats.values()))
    hi = max(0,max(a["high"]*1e6 for a in stats.values()))
    tick = 10**floor(log10(max(hi-lo,1)/5))
    tick = next(z*tick for z in (1,2,5,10) if z*tick >= (hi-lo)/6)
    low, high = floor(lo/tick)*tick, ceil(hi/tick)*tick
    if low == high:
        high = low+tick

    def pos(x):
        return round(384+515*(x-low)/(high-low),2)

    p.text(1218,284,"Среднее  [95% интервал]",17,NOTE,400,"end")
    for i in range(round((high-low)/tick)+1):
        z = low+i*tick
        p.rect(pos(z),296,2 if z == 0 else 1,299,NOTE if z == 0 else LINE)
        p.text(pos(z),284,f"{z:.0f}".replace("-","−"),16,NOTE,400,"middle")
    for i,(title,key) in enumerate(items):
        r = stats[key]
        color = SEA if r["low"] > 0 else COLORS["above"] if r["high"] < 0 else COLORS["uncertain"]
        y = 320+49*i+12*(i==5)
        if i == 5:
            p.rect(60,y-35,1156,1,LINE)
        a,x,b = [pos(r[k]*1e6) for k in ("low","mean","high")]
        p.text(60,y+6,title,19,INK,700 if i in (0,5) else 400)
        p.rect(a,y-2,b-a,4,color)
        for edge in (a,b):
            p.rect(edge-1,y-8,2,16,color)
        p.body.append(f'<circle cx="{x}" cy="{y}" r="8" fill="{color}"/>')
        nums = [signed(r[k]) for k in ("mean","low","high")]
        p.text(1218,y+6,f"{nums[0]}   [{nums[1]}, {nums[2]}]",19,color,700,"end")
    p.text(60,618,"Последняя строка — выигрыш ER над gate за вычетом половины выигрыша repeat над gate.",17,NOTE)

    p.rect(32,656,1216,432,"white",16)
    p.text(60,702,"Какие защитные условия выполнены",26,INK,700)
    p.text(1218,701,"Одинаковые сети и границы для repeat и ER",18,NOTE,400,"end")
    for x,state,label in [(60,"inside","В допуске"),(271,"uncertain","Интервал пересекает границу"),
                          (671,"above","Весь интервал выше допуска")]:
        p.rect(x,729,18,18,COLORS[state],3)
        p.text(x+29,744,label,17,NOTE)
    for j,(kind,label) in enumerate((("positive","AC есть"),("negative","AC отсутствует"),("brier","Общий Brier"))):
        for i,m in enumerate(("repeat","candidate")):
            counts = d["counts"][m][kind]
            total = sum(counts.values())
            y = 789+92*j+36*i
            if not i:
                p.text(60,y+24,label,20,INK,700)
            p.text(276,y+6,"repeat" if not i else "ER",17,NOTE if not i else INK,700 if i else 400)
            x = 375
            for state,color in COLORS.items():
                n = counts.get(state,0)
                width = 688*n/total
                if width > 0:
                    p.rect(x,y-13,width,26,color,2)
                    p.text(x+width/2,y+6,n,16,"white",700,"middle")
                    x += width
            p.text(1218,y+6,f"{counts.get('inside',0)} из {total}",18,INK,700,"end")
    p.text(60,1064,"Проверки зависимы. Для принятия ER должны выполняться оба критерия выигрыша и все 80 условий.",17,NOTE)
    return p.done()


def matrix(d):
    p = Page(1410,"Все 80 проверок на одной выборке",
             "В каждой паре сверху repeat, снизу ER. Сравниваем дополнительную ошибку относительно gate.")
    p.rect(32,162,1216,1215,"white",16)
    for x,state,label in [(80,"inside","В допуске"),(355,"uncertain","Граница внутри интервала"),
                          (805,"above","Интервал выше допуска")]:
        p.rect(x-16,190,32,30,PALE[state],5)
        p.text(x,212,SYMBOL[state],20,COLORS[state],700,"middle")
        p.text(x+32,212,label,18,INK)
    p.text(61,277,"Сценарий",18,NOTE,700)
    p.text(274,277,"Правило",18,NOTE,700,"middle")
    for u,label in enumerate(("AC есть","AC отсутствует")):
        x = 362+392*u
        p.text(x+154,261,label,20,INK,700,"middle")
        for i in range(8):
            p.text(x+44*i,290,i+1,16,NOTE,400,"middle")
    p.text(1165,260,"Общий",18,INK,700,"middle")
    p.text(1165,287,"Brier",17,NOTE,400,"middle")
    seen = Counter()
    for h,(w,caption) in enumerate((("mixed","Редкий AC с шумом"),("balanced","Выровненные частоты A и B"))):
        top = 308+448*h
        p.rect(52,top,1176,38,"#e6eef4",4)
        p.text(67,top+26,f"{w}     /     {caption}",18,INK,700)
        for j,(path,label) in enumerate((("AAA","Без смен"),("ABA","Одна пара"),("repeat","Повтор"),
                                        ("neighbor","Другой сосед"),("async","Три соседа"))):
            c = w+"_"+path
            y = top+65+80*j
            p.text(67,y+21,label,18)
            p.rect(60,y+55,1158,1,LINE)
            for q,m in enumerate(("repeat","candidate")):
                cy = y+33*q
                p.text(274,cy+6,"repeat" if not q else "ER",17,NOTE if not q else INK,700 if q else 400,"middle")
                for i in range(17):
                    field = "brier" if i == 16 else f"e{i%8}_"+("positive" if i < 8 else "negative")
                    cx = 1165 if i == 16 else 362+(i//8)*392+44*(i%8)
                    if field not in d["guards"][c]:
                        p.rect(cx-4,cy-1,8,2,LINE)
                        continue
                    record = d["guards"][c][field]
                    state = record[m]
                    r = record[m+"_gate"]
                    nums = [signed(r[k]) for k in ("mean","low","high")]
                    info = f"{c} / {field} / {m} − gate = {nums[0]} [{nums[1]}, {nums[2]}] × 10⁻⁶"
                    p.body.append(f"<g><title>{info}</title>")
                    p.rect(cx-17,cy-14,34,28,PALE[state],4)
                    p.text(cx,cy+6,SYMBOL[state],18,COLORS[state],700,"middle")
                    p.body.append("</g>")
                    seen[m] += 1
    if seen != {"candidate":80,"repeat":80}:
        raise ValueError("incomplete guard matrix")
    p.text(65,1235,"1–2 — первая смена и возврат. Затем идут пары по источникам. Прочерк означает отсутствие условия.",18,NOTE)
    p.text(65,1271,"Каждое окно длится 1024 такта. Первые две границы в четырёх сценариях каждой среды совпадают.",18,NOTE)
    p.text(65,1307,"Допуски для верхней границы 95% интервала — 0,001 при AC и 1/1024 без AC.",18,NOTE)
    p.text(65,1343,"Последний столбец оценивает весь период из 8192 тактов. Допуск составляет 0,0001.",18,NOTE)
    return p.done()


def render(s,d):
    return {"selective_intervals.svg":overview(s,d),"selective_guards.svg":matrix(d)}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("write","verify"))
    args = cli.parse_args()
    data = render(read(ROOT/"selective"/"summary.json"),read(ROOT/"selective_context.json"))
    for name,svg in data.items():
        path = ROOT/name
        if args.mode == "write":
            with path.open("x",encoding="utf8",newline="\n") as f:
                f.write(svg)
        if path.read_text(encoding="utf8") != svg:
            raise ValueError(name)
    print("Verified both N6.8 figures")
