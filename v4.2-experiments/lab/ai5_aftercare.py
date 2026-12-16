"""Unscored, once-only study after the three sealed periods. No fourth task."""
from argparse import ArgumentParser
from dataclasses import asdict

from lab.ai4_safety import opened
from lab.ai5_audit import locked
from lab.ai5_history import freeze
from lab.ai5_long import PERIODS,ROOT as PERIOD_DIR
from lab.ai5_run import ROOT,RESEARCH,Reader,project,daily,study,save_step,compact
from lab.ai5_wire import CONTRACT,Channel,check,total
from vaks import ai5

SEALED = '4c583d5c417cd55005ad57bb73df37d0934a9bc326fb220cc435bfa6eac20084'


def restore(s,g):
    """Reconstruct C from its own earlier import receipts. Never open a question."""
    prior = []
    for n,(lane,notes) in enumerate(zip(('first','second','third'),PERIODS),1):
        complete = [note.text for batch in PERIODS[:n] for note in batch]
        ch = Channel((PERIOD_DIR if n==3 else ROOT)/'wire',live=False,allowed=complete)
        r = daily(s,g,Reader(ch,'twin',lane),notes)
        snapshot = locked(PERIOD_DIR/('p'+str(n)+'-sealed.json'))
        check(compact(s,g,r)==snapshot['payload']['C'] and len(ch.rows)==ch.reused,
              'different_previous_run')
        prior.extend(ch.rows)
    check(snapshot['sha']==SEALED,'different_cutoff')
    return snapshot['payload'],prior


def run(*,live=False,prepare=False):
    g = ai5.Grant('绮台夏展')
    with project() as s:
        frozen,pre = restore(s,g)
        plan = dict(scored=False,cutoff=SEALED,policy=asdict(RESEARCH),contract=CONTRACT,
                    repeated=total(pre),originals=frozen['originals'],
                    intent='冻结三期之后同批自主复核一次。无题、无指定文件或观点。不反馈、不改分。'
                           '核对有无新证据、旧观点是否增加可验证条件，记录重复、空收获与失败。')
        freeze(ROOT,'twin-after-plan',plan,live=prepare or live)
        print('already paid import calls restored',len(pre),'new requests during setup',0,flush=True)
        if prepare:
            return
        ch = Channel(ROOT/'wire',live=live,cap=52,allowed=[p['text'] for p in frozen['originals']])
        with opened(s) as b:
            before = ai5.inspect(b,g,experimental=True)
        try:
            r = study(s,g,Reader(ch,'twin','zero'))
        except (ValueError,KeyError,TypeError) as e:
            with opened(s) as b:
                now = ai5.inspect(b,g,experimental=True)
            check(now['views']==before['views'] and now['batch']==before['batch'],'partial_commit')
            from vaks.common import parse_message
            raw = [parse_message(row['input'])['originals'] for row in ch.rows]
            proposals = [parse_message(row['output']).get('actions',[]) for row in ch.rows
                         if row.get('output') and row['stage']=='propose']
            r = dict(status='declined',listed=now['listed'],batch=now['batch'],read=max(map(len,raw),default=0),
                     cost={},changes=0,decisions=[],candidates=sum(map(len,proposals)),skipped=[type(e).__name__])
        step = save_step(ROOT,'twin','zero',s,g,r,ch,0,live)
        check(r['batch']==before['batch'] and len(ch.rows)<=RESEARCH.rounds+2,'changed_or_over_budget')
        if not step['snapshot']['uncovered'] and not step['snapshot']['directions']:
            def never(*_):
                raise AssertionError('不该重复调用')
            again = study(s,g,never)
            check(again['cost']['calls']==0,'duplicate')
            freeze(ROOT,'twin-repeat',dict(status=again['status'],cost=again['cost']),live=live)
        print('new',len(ch.rows)-ch.reused,'replay',ch.reused,'physical',total(ch.rows))
        return step


if __name__=='__main__':
    cli = ArgumentParser(description=__doc__)
    group = cli.add_mutually_exclusive_group()
    group.add_argument('--prepare',action='store_true',help='重建旧记录并封存诊断条件，零实模调用。')
    group.add_argument('--live',action='store_true',help='仅执行一次未计分研究。')
    a = cli.parse_args()
    run(live=a.live,prepare=a.prepare)
