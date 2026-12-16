"""Public, disposable regression for a foreground import interrupted at commit.

Run with python -B -m lab.ai4_receipt_probe. The same driver runs on the AI4
ancestor. Real SQLite commits and a deterministic local reader, no sleep.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, nullcontext
import json
import subprocess
import sys
from threading import Barrier
from time import perf_counter_ns

from lab.ai4_pro_adapter import local
from lab.ai4_pro_faults import active,review
from lab.ai4_pro_material import GROUPS,MAIN,Z,first,start
from lab.ai4_safety import opened
from lab.scenario42 import CLOCK,as_day,sandbox
from vaks.common import open_db
from vaks.continuity42 import ingest
from vaks.learning import require

CASES=('plain','before','resume','redeliver','later','withdraw','tomorrow',
       'other','withdraw_other','race','normal')
TITLE='斑雨练习的当日记录'

# Wrap the real bank transaction in this child alone. The catalogue is already
# committed in both cases. Exit 74 still has an uncommitted bank transaction.
# Exit 75 follows the actual COMMIT, before Book.sync can return to the caller.
CHILD="""
from contextlib import contextmanager
import os,sys
from lab.scenario42 import as_day
from vaks import continuity42,flow,notebook

notes,run,domain,day,scenario=sys.argv[1:]
original=notebook.transaction
@contextmanager
def boundary(db):
    with original(db) as tx:
        yield tx
        if not db.in_transaction or db.execute('SELECT MAX(seq) FROM events').fetchone()[0]!=2:
            os._exit(80)
        if scenario=='before':
            os._exit(74)
    os._exit(75 if not db.in_transaction else 81)

notebook.transaction=boundary
with as_day(day):
    if scenario=='plain':
        flow.sync(notes,run,domain,domain,defer=True)
    else:
        continuity42.ingest(notes,run,domain,domain,lambda _:os._exit(82),experimental=True)
"""


def inspect_bank(path):
    # Read only this sandbox's counters, even after a deliberately failed sync
    # leaves the catalogue ahead of the bank and regular reads closed.
    with closing(open_db(path,readonly=True)) as db:
        tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        checks=[r[0] for r in db.execute('SELECT data FROM trial_checks ORDER BY ordinal')
                ] if 'trial_checks' in tables else []
        marks=[json.loads(raw) for raw in checks]
        return dict(revision=db.execute('SELECT MAX(seq) FROM events').fetchone()[0],
            versions=db.execute('SELECT COUNT(*) FROM trial_views').fetchone()[0] if 'trial_views' in tables else 0,
            openings=[[r['through'],r['outcome']] for r in marks if r['chain'].startswith('opening:')],
            stored_bytes=sum(len(s.encode()) for s in checks),
            source_in_check=any(TITLE in s or first()[2] in s for s in checks))


def visible(s):
    v=active(s)
    return dict(paused=v['paused'],items=len(v['items']),
                other=any(GROUPS[1] in r['proposal']['scope'] for r in v['items']),
                original=any(MAIN in r['proposal']['scope'] for r in v['items']),
                contains_source=TITLE in str(v) or first()[2] in str(v))


def compact(report):
    return dict(status=report['status'],pending=report['pending'],
                saved=[e['checked_batch'] for e in report['events'] if e['written']],
                **{k:report['cost'][k] for k in ('calls','input_bytes','output_bytes',
                    'opening_bytes','stored_bytes','elapsed_us')})


def run(case):
    require(case in CASES,'未知回归路径。')
    with sandbox() as s:
        a,b,c=first()
        s.put('glass',a,project=MAIN)
        s.put('brush',b,project=MAIN)
        s.sync()
        with opened(s) as book:
            path=book.path
        s.put('bamboo',c,title=TITLE,project=MAIN)
        requests=[]
        def read(packet):
            requests.append(packet)
            return local(packet)
        def send():
            return ingest(s.notes,s.run,s.domain,s.domain,read,experimental=True)['review']
        start_ns=perf_counter_ns()
        reports=[]
        if case=='normal':
            reports.append(send())
            code=None
        else:
            code=subprocess.run([sys.executable,'-B','-c',CHILD,str(s.notes),str(s.run),
                                 s.domain,CLOCK,case],capture_output=True,timeout=30).returncode
            require(code==(74 if case=='before' else 75),'未命中预设提交边界。')
        out=dict(case=case,exit_code=code,import_us=(perf_counter_ns()-start_ns)//1000,
                 reopened=inspect_bank(path))
        if case=='before':
            s.sync()  # Catch up the catalogue without requesting organization.
            out['ordinary_retry']=inspect_bank(path)
        out['before_retry']=visible(s)
        if case in ('later','plain'):
            s.put('stamp',Z)
            s.sync()
        elif case in ('withdraw','withdraw_other'):
            s.remove('bamboo')
            s.sync()
        if case in ('other','withdraw_other'):
            start(s,GROUPS[1])
        with as_day('2026-12-30') if case=='tomorrow' else nullcontext():
            out['before_call']=inspect_bank(path)
            if case=='race':
                gate=Barrier(2,timeout=15)
                def concurrent(packet):
                    reply=read(packet)
                    if packet.get('stage')=='inspect':
                        gate.wait()
                    return reply
                with ThreadPoolExecutor(max_workers=2) as pool:
                    runs=[pool.submit(review,s,concurrent) for _ in range(2)]
                    reports.extend(r.result() for r in runs)
            elif case in ('redeliver','before'):
                reports.append(send())
            elif case not in ('plain','normal'):
                reports.append(review(s,read))
            if case!='plain':
                reports.append(review(s,read))
            out.update(reports=[compact(r) for r in reports],final=inspect_bank(path),visible=visible(s),
                       source_sent=TITLE in str(requests) or c in str(requests),
                       calls=len(requests),approved=len(s.call('status')['cards']))
        return out


if __name__=='__main__':
    print(json.dumps([run(c) for c in CASES],ensure_ascii=False,indent=2))
