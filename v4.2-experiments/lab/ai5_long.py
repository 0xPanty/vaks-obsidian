"""Three real simulated periods, one project. No repeated annual-growth claim."""
from argparse import ArgumentParser
from contextlib import ExitStack
from dataclasses import asdict
from pathlib import Path

from lab.ai4_safety import opened
from lab.ai5_active import paired_question, BASE
from lab.ai5_run import (Reader, FORMAT, CHECK, DAILY, ROOT as TWINDIR, project, load,
                         daily, compact)
from lab.ai5_twin import FIRST,SECOND,run as twin
from lab.ai5_stories import Note
from lab.ai5_history import freeze
from lab.ai5_wire import Channel, CONTRACT, DELIVERY, check, total
from vaks.ai5 import Grant
from vaks.common import digest
from vaks.inquiry5 import snapshot

ROOT = DELIVERY/'连续'
TASK_FILE = Path(__file__).with_name('ai5_period_tasks.py')
THIRD = [Note('d','复核回执','本季展务更正。山色组交作品仍以一号柜为准，只有加盖青戳的纸本可延至星期四中午。'
              '其他山色组作品沿用上次场务令。借出木架的归还时间改到下周二上午，仍交南仓。')]
PERIODS = [FIRST,SECOND,THIRD]
MAP = {'M0':'A','M1':'B','L':'C'}


def plan(live):
    freeze(ROOT,'plan',dict(periods=[[asdict(n) for n in p] for p in PERIODS],
           study=asdict(DAILY),lookup=asdict(BASE),contract=CONTRACT,format=FORMAT+CHECK,
           task_sha=digest(TASK_FILE.read_bytes()),independent_projects=1,
           purpose='三期短模拟。A 仅原件，B 从同一批现行原件重建，C 连续维护。外部纠错原件均共享。'),
           live=live)


def align(row):
    labels = {}
    for key,value in row['groups'].items():
        shared = value['answer_shared']
        labels[MAP[key]] = dict(value,search_shared='A',answer_shared=MAP[shared] if shared else None)
    return dict(row,groups=labels)


class Wire:
    """Trace names below are host-only. No arm name appears in the request."""
    def __init__(self,ch):
        self.ch = ch

    def call(self,key,slot,data):
        parts = slot.split('.')
        parts[1] = MAP.get(parts[1],parts[1])
        return self.ch.call(key,'.'.join(parts),data)


def costs(pre,rows,row):
    out = {}
    for name in ('A','B','C'):
        leader = row['groups'][name]['answer_shared'] or name
        q = 'q'+str(row['number'])+'.'
        local = [r for r in rows if r['slot'].startswith(q+'source.') or r['slot']==q+leader+'.judge']
        check(any(r['slot'].endswith('.judge') for r in local),'unpriced_period')
        out[name] = total(pre.get(name,[])+local)
    return out


def run(*,live=False,phase='all'):
    plan(live)
    # The first two C batches also constitute the explicitly unscored
    # same-file instrumentation. Their receipts are consumed, not reissued.
    twin(live=live)
    if phase=='twin':
        return
    grant = Grant('绮台夏展')
    allowed = [n.text for p in PERIODS for n in p]
    prior = Channel(TWINDIR/'wire',live=False,allowed=allowed)
    ch = Channel(ROOT/'wire',live=live,cap=32,allowed=allowed)
    cumulative = {k:[] for k in 'ABC'}
    answers = []
    with project() as running:
        for i,period in enumerate(PERIODS,1):
            section = ('first','second','third')[i-1]
            current = [v for p in PERIODS[:i] for v in p]
            prep = {}
            persist = prior if i<=2 else ch
            first = len(persist.rows)
            result_c = daily(running,grant,Reader(persist,'twin',section),period)
            prep['C'] = persist.rows[first:]
            with ExitStack() as stack:
                raw,rebuild = stack.enter_context(project()),stack.enter_context(project())
                load(raw,grant,current)
                raw.sync()
                if i==1:
                    shared = Channel(TWINDIR/'wire',live=False,allowed=allowed)
                    result_b = daily(rebuild,grant,Reader(shared,'twin','first'),current)
                    check(shared.reused==len(shared.rows) and shared.rows==prep['C'],'initial_not_shared')
                    prep['B'] = shared.rows
                else:
                    start = len(ch.rows)
                    result_b = daily(rebuild,grant,Reader(ch,'twin','rebuild'+str(i)),current)
                    prep['B'] = ch.rows[start:]
                arms = {'M0':raw,'M1':rebuild,'L':running}
                before = {k:stack.enter_context(opened(s)) for k,s in arms.items()}
                ctx = {k:snapshot(b,grant,experimental=True) for k,b in before.items()}
                check(all(c.pages==ctx['M0'].pages for c in ctx.values()) and
                      not ctx['M0'].hints,'inconsistent_sources')
                freeze(ROOT,'p'+str(i)+'-sealed',dict(
                       originals=[p.public() for p in ctx['M0'].pages],
                       B=compact(rebuild,grant,result_b),C=compact(running,grant,result_c),
                       versions=compact(running,grant,result_c,archive=True)['cards'],
                       used={k:total(v) for k,v in prep.items()},first_shared=i==1),live=live)
                from lab.ai5_period_tasks import TASKS
                trial = paired_question(before,ctx,grant,'twin',TASKS[i-1],i,Wire(ch),ctx['L'].hints)
                row = align(trial)
                row['logical'] = costs(prep,ch.rows,row)
                for name in 'ABC':
                    stem = 'q'+str(i)+'.'
                    lead = row['groups'][name]['answer_shared'] or name
                    cumulative[name].extend(prep.get(name,[]))
                    cumulative[name].extend(r for r in ch.rows if r['slot'].startswith(stem+'source.')
                                            or r['slot']==stem+lead+'.judge')
                row['cumulative'] = {k:total(v) for k,v in cumulative.items()}
                freeze(ROOT,'p'+str(i)+'-answer',row,live=live)
                answers.append(row)
                print('period',i,'B',result_b['status'],'C',result_c['status'],
                      {g:(v['result'].get('decision'),v['score']['screen'],v['answer_shared'])
                       for g,v in row['groups'].items()},flush=True)
    measured = dict(periods=len(answers),projects=1,
                    actual=total(prior.rows+ch.rows),logical=answers[-1]['cumulative'],
                    shared_receipts=[r['slot'] for r in prior.rows],
                    screen={k:sum(r['groups'][k]['score']['screen'] for r in answers) for k in 'ABC'})
    freeze(ROOT,'measured',measured,live=live)
    print('period runner fresh',len(ch.rows)-ch.reused,'prior or replay',len(prior.rows)+ch.reused,
          'unique',measured['actual'])
    return measured


if __name__=='__main__':
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('phase',choices=('twin','all'))
    cli.add_argument('--live',action='store_true')
    args = cli.parse_args()
    run(live=args.live,phase=args.phase)
