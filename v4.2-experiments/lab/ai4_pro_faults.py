"""Interleaving and failure measurements. No timings or sleeps select order."""
from __future__ import annotations

import subprocess
import sys
from time import perf_counter_ns
from unittest.mock import patch

from lab.ai4_pro_adapter import local
from lab.ai4_pro_material import E1,E2,F,GROUPS,MAIN,Z,add,start
from lab.ai4_pro_scopes import query,value_reader
from lab.ai4_safety import opened
from lab.scenario42 import sandbox
from vaks import ai4,continuity42 as trial,progress42
from vaks.ideas42 import Experiment


def review(s,reader=local):
    with opened(s,write=True) as b:
        return trial.organize(b,reader,experimental=True)


def opening_gaps():
    """Extra diagnostic, outside the fixed twelve groups and denominators."""
    runs=[]
    for mode in ('lookup','read','finish'):
        for later in (False,True):
            with sandbox() as s:
                batch=start(s)
                write=progress42.opening
                def stop(b,prior=None):
                    if prior:
                        raise OSError('synthetic interruption before completing first pass')
                    return write(b)
                def fail(packet):
                    raise ValueError('synthetic discovery failure')
                if mode=='lookup':
                    with patch.object(trial,'_heads',side_effect=OSError('synthetic lookup failure')):
                        missed=review(s)
                elif mode=='read':
                    missed=review(s,fail)
                else:
                    with patch.object(progress42,'opening',side_effect=stop):
                        missed=review(s)
                visible=active(s)
                if later:
                    add(s,E1,E2)
                retry=review(s)
                again=review(s)
                final=active(s)
                runs.append(dict(mode=mode,later=later,batch=batch,missed=missed,
                    visible_at_failure=len(visible['items']),awaiting=visible['paused'],
                    retry=retry,again=again,visible=len(final['items']),paused=final['paused']))
    return runs


def history(s,a):
    with opened(s) as b:
        return Experiment(b,enabled=True).history(a['chain'])


def active(s):
    with opened(s) as b:
        return ai4.present(b,ai4.run(b,dict(operation='suggestions',experimental=True),local))


def receipts(s,first):
    with opened(s) as b,b._access():
        return [dict(batch=r['through'],outcome=r['outcome'],version=r['version'])
                for r in progress42.markers(b,first['chain'])]


def race(mode):
    with sandbox() as s:
        start(s)
        first=review(s)['events'][0]
        add(s,E1,E2)
        did=[]
        with opened(s) as b:
            cached=ai4.run(b,dict(operation='history',experimental=True,chain=first['chain']),local)
        def during(p):
            r=local(p)
            if p.get('stage')=='revise':
                if mode=='writer':
                    did.append(review(s)['events'][0]['version'])
                if mode=='manual':
                    with opened(s,write=True) as b:
                        change=trial.edit(b,first['chain'],first['version'],
                                          '先查教员的记录。','人工要求重新核对。',experimental=True)
                    did.append(change['version'])
                if mode=='withdraw':
                    s.remove('vol0b')
                    did.append(s.sync()['revision'])
            return r
        late=review(s,during)
        stored=receipts(s,first)
        prior=history(s,first)
        with opened(s) as b:
            old=ai4.present(b,cached)
        retry=review(s)
        return dict(action=mode,changed=did,late=late,
                    old_display=old['status'],after_change=stored,visible=len(prior.get('items',[])),
                    visible_decisions=[x['decision'] for x in prior['items']],
                    leaked=mode=='withdraw' and ('白藤' in str(prior) or '原题' in str(old)),
                    retry=retry,final=receipts(s,first),current=len(active(s)['items']))


def failures():
    """Fail the target even while another chain records both successful checks."""
    with sandbox() as s:
        start(s)
        original=review(s)['events'][0]
        start(s,GROUPS[1])
        control=review(s)['events'][0]
        add(s,E1,E2)
        with patch.object(trial,'_heads',side_effect=OSError('synthetic lookup failure')):
            missing=review(s)
        def fail(p):
            if (p.get('stage')=='impact' and MAIN in p['previous']['proposal']['scope']):
                raise TimeoutError('synthetic interruption')
            return local(p)
        a=review(s,fail)
        add(s,F)
        b=review(s,fail)
        gap=receipts(s,original)
        surviving=receipts(s,control)
        visible=active(s)
        packets=[]
        def monitored(p):
            packets.append(p)
            return local(p)
        recovered=review(s,monitored)
        split=next((n for n,p in enumerate(packets[1:],1) if p.get('stage')=='impact'),len(packets))
        return dict(lookup=missing,first_failure=a,later=b,hole=gap,other=surviving,
                    current_while_pending=[r['proposal']['scope'] for r in visible['items']],
                    recovered=recovered,complete=receipts(s,original),repeat=review(s),
                    future_in_first=F in str(packets[:split]),future_in_second=F in str(packets[split:]),
                    parent_link=all(z['parent']==x['version'] for x,z in zip(
                        recovered['events'],recovered['events'][1:])))


# Only ever called below with a fresh sandbox and no process holding the bank.
# Terminate in the real SQLite transaction after inserting the view but before
# writing its receipt, without running Python cleanup handlers.
INTERRUPT="""
import os,sys
from lab.scenario42 import as_day
from lab.ai4_pro_adapter import local
from vaks import continuity42,progress42
from vaks.notebook import Book
from vaks.workspace import Workspace

def stop(b,*fields):
    if (b.db.in_transaction and
            b.db.execute('SELECT COUNT(*) FROM trial_views').fetchone()[0]==2 and
            b.db.execute('SELECT COUNT(*) FROM trial_checks WHERE chain=?',(fields[0],)).fetchone()[0]==1):
        os._exit(73)
    raise RuntimeError('did not reach commit window')

progress42.append=stop
with as_day(sys.argv[3]),Workspace.open(sys.argv[1],semantic='off',read_only=False) as ws:
    continuity42.organize(Book(ws,sys.argv[2]),local,experimental=True)
"""


def interrupt():
    from lab.scenario42 import CLOCK
    with sandbox() as s:
        start(s)
        first=review(s)['events'][0]
        add(s,E1,E2)
        t=perf_counter_ns()
        status=subprocess.run([sys.executable,'-B','-c',INTERRUPT,str(s.run),s.domain,CLOCK],
                              capture_output=True,timeout=30).returncode
        elapsed=(perf_counter_ns()-t)//1000
        before=receipts(s,first)
        visible=len(history(s,first)['items'])
        retry=review(s)
        return dict(process_exit=status,elapsed_us=elapsed,checkpoint_before_retry=before,
                    views_before_retry=visible,first_retry=retry,again=review(s),final=receipts(s,first))


def invalid():
    with sandbox() as s:
        start(s)
        original=review(s)['events'][0]
        add(s,E1,E2)
        review(s)
        add(s,F)
        attempts=[]
        for kind in ('missing','duplicate','wrong_id','read_error','bad_source','old_only'):
            def wrong(p):
                r=local(p)
                if p.get('stage')=='impact':
                    rows=r['checks']
                    if kind=='missing':
                        rows.pop()
                    elif kind=='duplicate':
                        rows[0]=rows[-1]
                    elif kind=='wrong_id':
                        rows[-1]['id']='Z9'
                    elif kind=='read_error':
                        raise TimeoutError('synthetic')
                if p.get('stage')=='revise':
                    if kind=='bad_source':
                        next(iter(r['uses'].values()))['quote']='不在任何一张原件中。'
                    if kind=='old_only':
                        r.update(basis={'D':'原先的结论。'},uses={'D':dict(role='依据',quote='原判断。')})
                return r
            out=review(s,wrong)
            attempts.append(dict(probe=kind,report=out,through=receipts(s,original)[-1]['batch']))
        return dict(rejected=attempts,success=review(s),again=review(s),final=receipts(s,original))


def unrelated():
    with sandbox() as s:
        start(s)
        original=review(s)['events'][0]
        add(s,Z)
        clean=review(s)
        s.put('desk','柳桥取书。',project='书铺')
        s.sync()
        partition=review(s)
        add(s,E1,E2)
        def none(p):
            if p.get('stage')=='revise':
                return dict(action='abandon',reason='原判断已无保留价值。')
            return local(p)
        abandoned=review(s,none)
        # The explicitly disjoint desk still has an answer. Check unlabelled
        # arrivals in the same domain individually rather than skipping them.
        def reader(p):
            r=value_reader(p)
            for item in r['checks'].values():
                if '取书' not in item['quote']:
                    item.pop('value')
                    item['role']='apart'
            return r
        other=query(s,reader,'书铺')
        return dict(unrelated=clean,partition=partition,abandoned=abandoned,
                    history=[x['decision'] for x in history(s,original)['items']],
                    current=len(active(s)['items']),other=other)


if __name__=='__main__':
    from vaks.common import canonical
    print(canonical(opening_gaps()))
