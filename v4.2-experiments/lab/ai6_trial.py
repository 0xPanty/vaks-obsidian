"""Foreground only. Freeze, run once, or verify from full, unchanged wire receipts."""
from argparse import ArgumentParser
from dataclasses import asdict
from pathlib import Path
import subprocess

from lab.ai4_safety import opened
from lab.ai5_history import freeze
from lab.ai5_meter import decode, tally
from lab.ai5_run import project, load
from lab.ai5_wire import CONTRACT, DELIVERY, Channel, check, size, total
from lab.ai6_cases import BOOKS, TASKS
from lab.ai6_select import BANDS, FINAL, fits, prefix, select
from vaks.common import canonical, digest
from vaks.folio42 import Grant
from vaks.inquiry5 import decide, snapshot

ROOT = DELIVERY/'选材'
BASE = 'b00358723dbafbe88dcc30d8f4e2cfa56b4e47bb'
CAP = 150
LIMIT = dict(calls=7,input_bytes=48000,output_bytes=12000,totalTokens=34000)
STOP = 500000


def prepare(s,key):
    name,notes = BOOKS[key]
    grant = Grant(name,'fiction')
    load(s,grant,notes)
    s.sync()
    with opened(s) as b:
        ctx = snapshot(b,grant,experimental=True)
    check([(n.label,n.text) for n in notes]==[(p.label,p.text) for p in ctx.pages],'outside_fixture')
    by_tag = {n.tag:p for n,p in zip(notes,ctx.pages)}
    check(len(by_tag)==len(notes) and not fits(ctx.pages,BANDS[1]),'catalogue_size')
    for task in TASKS:
        if task.book!=key:
            continue
        for proof in task.proofs:
            evidence = [by_tag[i] for i in proof]
            check(fits(evidence,FINAL) and len(set(proof))==len(proof)
                  and all(fits(evidence+[p],BANDS[0]) for p in ctx.pages if p not in evidence),
                  'cannot_recover')
            if task.counter:
                check(task.counter in proof and task.clause in by_tag[task.counter].text,'bad_counter')
    return ctx


def schedule():
    for i,task in enumerate(TASKS,1):
        for j in (0,1) if i%2 else (1,0):
            for arm in ('ABC','BCA','CAB','ACB','CBA','BAC')[(2*i-2+j)%6]:
                yield f'q{i}',task,BANDS[j],arm


def plan():
    files = ['lab/ai6_'+n+'.py' for n in ('cases','select','trial')]
    files += ['docs/AI6试验约定.md','lab/ai5_wire.py','vaks/lens42.py','vaks/inquiry5.py']
    return dict(base=BASE,files={f:digest((DELIVERY.parent/f).read_bytes()) for f in files},
                books={k:[name,[asdict(n) for n in notes]] for k,(name,notes) in BOOKS.items()},
                tasks=[asdict(t) for t in TASKS],bands=[asdict(b) for b in BANDS],final=asdict(FINAL),
                contract=CONTRACT,limit=LIMIT,stop=STOP,cap=CAP,
                order=[[q,limit.slots,arm] for q,_,limit,arm in schedule()])


def guard_cost(rows,text):
    bill = total(rows)
    check(len(rows)<LIMIT['calls'] and bill['input_bytes']+size(text)<=LIMIT['input_bytes']
          and bill['output_bytes']<LIMIT['output_bytes'] and bill['totalTokens']<LIMIT['totalTokens'],
          'path_budget')


def run_one(b,ctx,q,task,limit,arm,live,paid):
    lane = str(limit.slots)+arm
    allowed = {p.text for p in ctx.pages}
    snippets = {p.id:prefix(p) for p in ctx.pages}
    ch = Channel(ROOT/'wire',live=live,cap=CAP,allowed=allowed)

    def ask(slot,data):
        check(all(v['text']==snippets[v['id']] for v in data.get('previews',[])),'bad_preview')
        guard_cost(ch.rows,canonical(data))
        check(total(paid+ch.rows)['totalTokens']<STOP,'run_stop')
        answer = ch.call(q,lane+'.'+slot,data)
        bill = total(ch.rows)
        check(bill['output_bytes']<=LIMIT['output_bytes'] and bill['totalTokens']<=LIMIT['totalTokens']
              and total(paid+ch.rows)['totalTokens']<=STOP,'response_limit')
        return answer

    packet = select(b,ctx,task.ask,arm,limit,ask)
    result = decide(b,packet,ask)
    check(result['request'].keys()=={'stage','instructions','question','originals'}
          and result['packet']==packet.route['packet'],'reader_leak')
    row = dict(route=packet.route,reader=result,bill=total(ch.rows),
               needs_review=bool(packet.route['review'] or packet.route['rejected']),
               receipts=[digest(canonical(r)) for r in ch.rows])
    freeze(ROOT,q+lane,row,live=live)
    paid.extend(ch.rows)
    print(q,lane,len(ch.rows),row['bill']['totalTokens'],'rejected',packet.route['rejected'],
          'review',packet.route['review'],flush=True)


def reconcile(rows,complete):
    records = [decode(p) for p in sorted((ROOT/'wire').glob('*--*.json'))]
    check(len(records)<=CAP,'count_limit')
    for k in ('thread_sha','turn_sha'):
        ids = [r[k] for r in records if r.get(k)]
        check(len(ids)==len(set(ids)),'session_reused')
    if complete:
        check(sorted(map(canonical,rows))==sorted(map(canonical,records)),'extra_or_missing_receipt')
    return dict(complete=complete,physical=tally(records),retries=0,
                projects={k:tally([r for r in records if TASKS[int(r['project'][1:])-1].book==k])
                          for k in BOOKS},
                stages={k:tally([r for r in records if r['stage']==k]) for k in ('locate','judge')},
                groups={str(n)+a:tally([r for r in records if r['slot'].startswith(str(n)+a+'.')])
                        for n in (6,8) for a in 'ABC'},
                snapshots={p.name:digest(p.read_bytes()) for p in sorted(ROOT.glob('*.json'))},
                wire={r['project']+'--'+r['slot']:digest(canonical(r)) for r in records})


def trial(seal=False,live=False):
    check(not (seal and live),'invalid_mode')
    if seal:
        check(not ROOT.exists(),'already_frozen')
        for key in BOOKS:
            with project() as s:
                prepare(s,key)
    sha = freeze(ROOT,'约定',plan(),live=seal)
    print('plan',sha,flush=True)
    if seal:
        return
    if live:
        check(not (DELIVERY/'中断账.json').exists(),'stopped')
        check(not (DELIVERY/'总账.json').exists(),'closed')
        auth = subprocess.run(['codex','login','status'],cwd='/',capture_output=True,timeout=8)
        check(auth.returncode==0 and (auth.stdout+auth.stderr).strip()==b'Logged in using ChatGPT',
              'subscription_required')
    paid = []
    try:
        for key in BOOKS:
            with project() as s:
                ctx = prepare(s,key)
                with opened(s) as b:
                    for q,task,limit,arm in schedule():
                        if task.book==key:
                            run_one(b,ctx,q,task,limit,arm,live,paid)
    except BaseException:
        if live:
            freeze(DELIVERY,'中断账',reconcile(paid,False),live=True)
        raise
    book = reconcile(paid,True)
    print('ledger',freeze(DELIVERY,'总账',book,live=live),book['physical'],flush=True)


if __name__=='__main__':
    cli = ArgumentParser(description=__doc__)
    phase = cli.add_mutually_exclusive_group()
    phase.add_argument('--seal',action='store_true')
    phase.add_argument('--live',action='store_true')
    trial(**vars(cli.parse_args()))
