"""Create the Russian summary from the CSV files, no external fonts or data."""
from pathlib import Path
import argparse
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
from matplotlib.lines import Line2D
from analyse import rows,ROOT,PRIMARY
navy='#142b44';muted='#465f73';teal='#007a70';blue='#385da2';amber='#ac5226';faint='#dde6ea'
def fmt(x,n=2):return f'{x:.{n}f}'.replace('.',',').replace('-','−')
def make(out):
    base=ROOT/'results'
    q={(r['world'],r['mode'],r['window']):r for r in rows(base/'pilot.csv') if r['subset']=='all'}
    h={r['world']:r for r in rows(base/'common_intervals.csv') if r['subset']=='all' and r['window']=='full' and r['metric']=='vs_first_perm'}
    fig=plt.figure(figsize=(14,10),facecolor='#fafcfb')
    def label(x,y,t,size=12,c=navy,b=False,**kw):
        fig.text(x,y,t,color=c,fontsize=size,weight='bold' if b else 'normal',**kw)
    def line(y):
        fig.add_artist(Line2D([.046,.956],[y,y],lw=1,transform=fig.transFigure,color=faint))
    label(.046,.955,'ANT   /   N7.14     •     ПИЛОТ НА 32 ОТЛАДОЧНЫХ СЕТЯХ',11,teal,True)
    label(.046,.902,'Когда полезно переносить опыт с первого хода?',23,navy,True)
    label(.046,.863,'Сравнение на одних и тех же сетях. Слева важна полная стоимость, справа — восстановление после смены датчика.',12,muted)
    line(.835)
    left=.27;right=.676
    label(left,.791,'Потери за эпизод',15,navy,True)
    label(left,.761,'Шесть тарифных сценариев  ·  меньше лучше',10.7,muted)
    label(right,.791,'Полезный датчик первым',15,navy,True)
    label(right,.761,'Конец swap  ·  больше лучше',10.7,muted)
    def axis(bounds,limits,ticks,formatter):
        a=fig.add_axes(bounds,facecolor='none');a.set_xlim(*limits)
        a.set_xticks(ticks);a.xaxis.set_major_formatter(FuncFormatter(formatter))
        a.grid(axis='x',color=faint,linewidth=.9,zorder=0)
        for sp in a.spines.values():sp.set_visible(False)
        a.tick_params(length=0,labelsize=10,colors=muted,pad=8)
        a.set_yticks([]);return a
    l=axis([left,.498,.295,.241],(1.781,1.808),[1.782,1.788,1.794,1.800,1.806],lambda x,pos:fmt(x,3))
    r=axis([right,.498,.26,.241],(0,.85),[0,.2,.4,.6,.8],lambda x,pos:fmt(100*x,0)+'%')
    modes=['half','static50',PRIMARY,'no_transfer','parts','predict_by_first']
    colors=[blue,teal,amber,muted,muted,muted]
    labelnames=['Среднее двух прогнозов','Половинный перенос','Выбор по пользе','Без переноса','Полный перенос','Выбор по точности']
    for a in (l,r):a.set_ylim(5.5,-.5)
    for j,(m,name,c) in enumerate(zip(modes,labelnames,colors)):
        y=.739-(j+.5)*.241/6
        label(.046,y,name,11.8,c,j<3,va='center')
        loss=float(q['six',m,'full']['loss']);signal=float(q['swap',m,'late']['signal'])
        l.scatter(loss,j,s=86,c=c,zorder=4)
        l.annotate(fmt(loss,5),(loss,j),xytext=(10,0),textcoords='offset points',color=c,weight='bold',va='center',fontsize=11)
        r.barh(j,signal,height=.37,color=c,zorder=3)
        r.annotate(fmt(100*signal,2)+'%',(signal,j),xytext=(7,0),textcoords='offset points',color=c,va='center',weight='bold',fontsize=11)
    line(.438)
    label(.046,.395,'Даёт ли выбор момента дополнительный выигрыш?',16,navy,True)
    label(.046,.361,'На общей истории сравнили выбор по пользе с перестановкой вероятностей внутри одной и той же первой команды.',11.5,muted)
    a=axis([.27,.121,.56,.212],(-.0016,.0062),[-.001,0,.001,.002,.003,.004,.005,.006],lambda v,p:fmt(v,3))
    a.axvline(0,color=navy,lw=1.2);a.set_ylim(5.5,-.5)
    for j,(name,world) in enumerate([('Обычный тариф','stable'),('Платная кнопка','motor'),('Иной тариф второго хода','cross'),('Обычный → иной','shift'),('Иной → обычный','return'),('Обычный → платная кнопка','reverse')]):
        row=h[world];v,lo,hi=[float(row[x]) for x in ('mean','lo','hi')]
        c=teal if lo>0 else (amber if hi<0 else muted)
        y=.333-(j+.5)*.212/6
        label(.046,y,name,11,navy,va='center')
        label(.866,y,('+' if v>0 else '')+fmt(v,5),11,c,True,va='center')
        a.plot([lo,hi],[j,j],color=c,lw=2.9,solid_capstyle='round')
        a.scatter(v,j,color=c,s=55,zorder=4)
    label(.046,.049,'Справа от нуля выбор момента снижает ожидаемые потери второго хода. Отрезки показывают 95%-е интервалы по сетям.',10.6,muted)
    label(.046,.022,'В swap доля рассчитана по всем последним 256 эпизодам. Результаты пилота требуют отдельной проверки.',10.6,muted)
    fig.savefig(out,dpi=155,facecolor=fig.get_facecolor(),metadata={'Title':'ANT N7.14'})
    plt.close(fig)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('dest',type=Path);make(p.parse_args().dest)
