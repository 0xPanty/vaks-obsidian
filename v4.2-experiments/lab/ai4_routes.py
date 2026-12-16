"""C. Six independent end-to-end routes and costs from the first sync."""
from __future__ import annotations

from time import perf_counter_ns
from lab.ai4_account import Ledger,LIMIT,bank,describe,elapsed,size
from lab.ai4_plan import PLAN
from lab.scenario42 import sandbox
from vaks.ai4 import run,present
from vaks.answer42 import neutral_issue
from vaks.learning import require


def route(c,related,path,question_supplier):
    """No call to question_supplier until all pre-work is complete.

    P retains the latest sync's pointers only, matching L's discovery window.
    Q is the cheapest neutral host cue. D is Q plus the isolated review trail,
    never D's conclusion as an answer input. All six reuse current originals.
    """
    require(path in PLAN['comparison']['paths'],'未知比较路径。')
    meter=Ledger()
    slots=LIMIT['direct_slots' if path=='W' else 'wide_slots']
    cue=saved=None
    links=[]
    totals={}
    outputs=[]
    with sandbox() as s:
        for stage in ('start','C','E','U','F'):
            rev=meter.arrive(c,related,s,stage)
            if stage=='start':
                continue
            if path=='P':
                links=meter.discover(s,rev,stage,retain=True).get('links',[])
            if path in ('Q','D') and stage=='C':
                meter.start('neutral/C')
                cue=neutral_issue(c.project)
                meter.charge('stored_bytes',size(cue))
                meter.stop()
            if path=='D':
                first=meter.discover(s,rev,stage) if stage=='C' else None
                saved=meter.view(s,c,stage,first=first,prev=saved)
        totals['0']=meter.snapshot()
        # Only after the unprompted work has been billed. Late discovery has
        # no access to the question, either. Each reuse is a real fresh call.
        q=question_supplier(c)
        for n in range(1,6):
            clock=perf_counter_ns()
            if path=='L':
                links=meter.discover(s,rev,'F'+str(n)).get('links',[])
            review={}
            if path=='D':
                h=meter.history(s,saved,str(n))
                review=dict(accessible=len(h['items']),omitted=h.get('omitted'),
                            needs_review=h.get('needs_review'))
            meter.start('answer/'+str(n))
            req=dict(operation='ask',scope=c.scope(),question=q,slots=slots,links=links)
            if cue:
                req['cue']=cue
            with bank(s) as b:
                reply=run(b,req,meter)
                show=present(b,reply)
            row=describe(reply)
            if not row['current_use']:
                meter.charge('unread',1)
            if row['missing']:
                meter.charge('truncated',1)
            meter.stop(reply['status'],reply.get('cost'),selection=row['selected'],shown=show['status'])
            require(row['result']==show.get('result') and
                    (not row['current_use'] or row['answer']==show.get('answer')),
                    '实际展示和内部结果不符。')
            # No packet may carry the experiment's hidden advice.
            require(all('unverified_hint' not in p and len(p['materials'])<=slots
                        and meter.chars(p)<=LIMIT['read_chars'] for p in meter.ins),
                    '答复额外读了未经允许的材料。')
            outputs.append(dict(result=row,review=review,latency_us=elapsed(clock),
                                packet_hash=meter.row.get('packet_hash')))
            if n in PLAN['comparison']['repeats']:
                totals[str(n)]=meter.snapshot()
        require(all(v['result']==outputs[0]['result'] for v in outputs),
                '相同输入的重复结果发生变化。')
        require(all(r.get('max_slots',0)<=LIMIT['wide_slots'] and r.get('max_chars',0)<=LIMIT['read_chars']
                    for r in meter.rows),'发现或补查的单包额度超标。')
        require(not meter.overflow,'超过声明的比较预算。')
        return dict(id=c.name,related=related,path=path,slots=slots,totals=totals,
                    output=outputs[0]['result'],review=outputs[0]['review'],
                    reader_packets=[x['packet_hash'] for x in outputs],
                    latency_us=[x['latency_us'] for x in outputs],ledger=meter.rows)
