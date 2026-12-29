"""Illustrate the registered single-intervention contrast in the final window."""
import argparse
import csv
from html import escape
from math import ceil
from pathlib import Path


def render(summary, out):
    with summary.open(encoding="ascii",newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["metric"]=="last"]
    if [r["arm"] for r in rows] != ["joint","parts","tempo","no_transfer","transfer_only"]:
        raise ValueError("wrong intervention roster")
    colors = ("#af442d","#31577d")
    peak = max((float(r[k]) for r in rows if r["defined"]!="0" for k in ("buy","wait")),default=0.)
    cap = max(1,ceil(10*peak))
    left,top,width,height = 235,150,680,390

    def label(x,y,s,size=19,anchor="start",color="#203b50",weight="normal"):
        return (f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" fill="{color}" '
                f'font-size="{size}" font-weight="{weight}">{escape(str(s))}</text>')

    def rect(x,y,w,h,c):
        return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{c}"/>'

    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="1090" height="625" viewBox="0 0 1090 625" role="img">',
             '<title>ANT N7.13. Последние покупки после одного раннего выбора</title>',
             rect(0,0,1090,625,"#fff"),'<g font-family="Arial, sans-serif">',
             label(54,56,"Последние покупки после одного раннего выбора",33,weight="bold"),
             label(54,91,"ANT N7.13 · tri · доля всех эпизодов 1 793–2 048"),
             rect(54,113,20,13,colors[0]),label(83,126,"В начале назначили покупку"),
             rect(480,113,20,13,colors[1]),label(509,126,"В начале назначили ожидание")]
    for tick in range(cap+1):
        x = left+tick/cap*width
        parts.extend((rect(x,top,1,height,"#ccdce1"),label(x,top+height+28,f"{10*tick}%",anchor="middle")))
    for idx,r in enumerate(rows):
        y = top+12+76*idx
        parts.extend((label(54,y+15,r["arm"],21,weight="bold"),label(54,y+42,f'{r["defined"]}/{r["eligible"]} сетей',16)))
        if r["defined"]=="0":
            parts.append(label(left+10,y+25,"Нет подходящего эпизода"))
            continue
        for j,k in enumerate(("buy","wait")):
            q = float(r[k])
            length = width*q*10/cap
            pos = y+27*j
            percent = f"{100*q:.2f}%".replace(".",",")
            parts.extend((rect(left,pos,length,19,colors[j]),label(left+length+8,pos+16,percent,18,color=colors[j],weight="bold")))
    parts.extend(("</g>","</svg>"))
    with out.open("x",encoding="utf-8",newline="\n") as f:
        f.write("\n".join(parts)+"\n")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("summary",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    render(a.summary,a.out)
