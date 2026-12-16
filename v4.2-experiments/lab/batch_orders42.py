"""Vary file positions and split points while keeping the final raw collection fixed."""
from collections import defaultdict
from itertools import permutations
import json
from pathlib import Path

from lab.scenario42 import sandbox
from vaks.initiative42 import Inquiry, PROFILE
from vaks.notebook import Book
from vaks.workspace import Workspace


def orders():
    data=json.loads(Path(__file__).with_name('batch_live42.json').read_text(encoding='utf-8'))['input']
    expected=set(data['old']+data['arrivals'])
    readings=defaultdict(list)
    # Two identical receipts. Twelve distinct arrangements of the four files.
    # Keep slot d3 as the last-arriving trigger. Use the same generous first
    # window on both paths to isolate the same-receipt eligibility change.
    for order in sorted(set(permutations(data['arrivals']))):
        for split in range(4):
            with sandbox(domain='书院') as s:
                for i,raw in enumerate(data['old']):
                    s.put('old'+str(i),raw)
                for i,raw in enumerate(order[:split]):
                    s.put('d'+str(i),raw)
                s.sync()
                for i,raw in enumerate(order[split:],split):
                    s.put('d'+str(i),raw)
                e=s.sync()
                with Workspace.open(s.run,semantic='off') as ws:
                    for mode in ('ai1','ai2'):
                        t=Inquiry(Book(ws,s.domain),'d3',revision=e['revision'],
                                  **dict(PROFILE,initial=6,rounds=0,batch=mode=='ai2'))
                        rows=[r['text'] for r in t.packet()['materials'].values()]
                        readings[mode].append((split,set(rows)==expected,len(rows)>len(set(rows)),
                                                order[-1]==data['arrivals'][-1]))
    return {m:dict(n=len(rows),all=sum(r[1] for r in rows),duplicates=sum(r[2] for r in rows),
                   receipt_last=sum(r[3] for r in rows),receipt_full=sum(r[3] and r[1] for r in rows),
                   by_split=[sum(r[1] and r[0]==n for r in rows) for n in range(4)])
            for m,rows in readings.items()}


if __name__=='__main__':
    print(orders())
