"""Unscored, predeclared diagnosis of two changes grounded in one new original."""
from argparse import ArgumentParser
from dataclasses import asdict

from lab.ai5_run import Reader, FORMAT, CHECK, ROOT, DAILY
from lab.ai5_run import daily,project,save_step
from lab.ai5_stories import Note
from lab.ai5_history import freeze
from lab.ai5_wire import Channel, CONTRACT, total
from vaks.ai5 import Grant

FIRST = [
    Note('a','现场凭单','绮台夏展的山色组使用栗色签单，作品交入一号柜。各组按本季签单颜色对应的时限交接。'),
    Note('b','场务令','绮台夏展的栗色签单作品须在星期四中午前签入展柜。'),
]
SECOND = [
    Note('c','场务补充','绮台夏展最新场务令。只把山色组栗色签单作品的一号柜签入截止改为星期三傍晚六点。'
         '另设工具借还安排，本展所有借出木架须在下周一上午交还南仓，交作品时不用还架。'),
]


def run(live=False):
    g = Grant('绮台夏展')
    freeze(ROOT,'twin-plan',dict(scored=False,notes=[asdict(n) for n in FIRST+SECOND],
           policy=asdict(DAILY),format=FORMAT+CHECK,model=CONTRACT,
           criterion='后批同一份新原件的不同条文分别直接支持修改原观点、另开新观点。缺一个就算未完成。'),
           live=live)
    ch = Channel(ROOT/'wire',live=live,cap=52,allowed=[n.text for n in FIRST+SECOND])
    with project() as s:
        for lane,notes in (('first',FIRST),('second',SECOND)):
            start = len(ch.rows)
            result = daily(s,g,Reader(ch,'twin',lane),notes)
            out = save_step(ROOT,'twin',lane,s,g,result,ch,start,live)
        linked = [v for v in out['versions'] if v['revision']==result['batch'] and
                  any(q['source']=='c' for q in v['quotes'])]
        both = all(any(v['decision']==k for v in linked) for k in ('revise','new'))
        freeze(ROOT,'twin-diagnosis',dict(both=both,decisions=[v['decision'] for v in linked],
               paid=total(ch.rows)),live=live)
        print('same new original',both,'fresh',len(ch.rows)-ch.reused,'replay',ch.reused,total(ch.rows))
        return both


if __name__=='__main__':
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('--live',action='store_true')
    run(cli.parse_args().live)
