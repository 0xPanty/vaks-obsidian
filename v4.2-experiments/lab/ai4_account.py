"""Per-fork accounting, shared by the diagnostic and the six-path trial."""
from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from time import perf_counter_ns

from lab.ai4_plan import PLAN
from lab.ai4_trial_reader import local
from vaks import ai4
from vaks.common import canonical, digest
from vaks.ideas42 import Experiment
from vaks.learning import require
from vaks.notebook import Book
from vaks.workspace import Workspace

LIMIT=PLAN['comparison']['budget']
TOTALS=('calls','input_bytes','output_bytes','source_chars','elapsed_us','scan_bytes',
        'scan_docs','searches','retrieved_chars','stored_bytes','cue_searches','cue_hits',
        'reader_searches','review_bytes','retries','new_views','changed_views','pointer_writes','unread','truncated')


def size(x):
    return len(canonical(x).encode())


def checksum(x):
    return digest(canonical(x))


def elapsed(start):
    return (perf_counter_ns()-start)//1000


@contextmanager
def bank(s,write=False):
    with Workspace.open(s.run,semantic='off',read_only=not write) as ws:
        yield Book(ws,s.domain)


class Ledger:
    """All charges include failed calls. Hard cap per independent route/fork."""
    def __init__(self,reader=local):
        self.rows=[]
        self.totals=dict.fromkeys(TOTALS,0)
        self.reader=reader
        self.ins=[]
        self.outs=[]
        self.overflow=False

    def charge(self,key,n):
        self.row[key]=self.row.get(key,0)+n
        self.totals[key]+=n
        if key in ('input_bytes','output_bytes','calls') and self.totals[key]>LIMIT[key]:
            self.overflow=True
            raise ValueError('比较预算耗尽，不能继续该路径。')

    def start(self,phase):
        self.clock=perf_counter_ns()
        self.row=dict(phase=phase)
        self.ins=[]
        self.outs=[]

    def stop(self,status='ok',cost=None,**tags):
        cost=cost or {}
        for scan in (cost,cost.get('refresh_scan',{})):
            for field,src in [('scan_bytes','control_bytes'),('scan_docs','control_docs'),
                              ('reader_searches' if 'retrieval_calls' in scan else 'searches','searches'),
                              ('searches','retrieval_calls'),
                              ('retrieved_chars','inspected_chars'),('retrieved_chars','retrieved_chars'),
                              ('cue_searches','cue_searches'),('cue_hits','cue_hits')]:
                if scan.get(src):
                    self.charge(field,scan[src])
        if self.ins:
            self.row.update(packet_hash=checksum(self.ins),reply_hash=checksum(self.outs),
                            max_slots=max(len(p.get('materials',{}))+len(p.get('extra',{})) for p in self.ins),
                            max_chars=max(self.chars(p) for p in self.ins))
        self.row.update(status=status,**tags)
        self.charge('elapsed_us',elapsed(self.clock))
        self.rows.append(self.row)

    @staticmethod
    def chars(p):
        return sum(len(r['text'])+len(r.get('title_hint','')) for group in ('materials','extra')
                   for r in p.get(group,{}).values())

    def __call__(self,p):
        require(not self.overflow,'已停止该路径。')
        self.charge('calls',1)
        self.charge('input_bytes',size(p))
        self.charge('source_chars',self.chars(p))
        self.ins.append(deepcopy(p))
        out=self.reader(p)
        self.charge('output_bytes',size(out))
        self.outs.append(deepcopy(out))
        return out

    def arrive(self,c,r,s,stage,perturb=None):
        self.start('sync/'+stage)
        rev=c.sync(s,stage,r,perturb=perturb)
        self.stop(revision=rev)
        return rev

    def snapshot(self):
        return dict(**self.totals,real_model_cost=None,human_review_minutes=None,
                    budget_exhausted=self.overflow)

    def discover(self,s,rev,phase,*,retain=False):
        self.start('discover/'+phase)
        with bank(s) as b:
            reply=ai4.run(b,dict(operation='discover',revision=rev,method='wide'),self)
        links=reply.get('links',[])
        if retain and links:
            self.charge('stored_bytes',size(links))
            self.charge('pointer_writes',len(links))
        self.stop(reply['status'],reply.get('report',reply).get('cost'),pointers=len(links))
        return reply

    def view(self,s,c,phase,*,first=None,prev=None):
        self.start('review/'+phase)
        with bank(s,write=True) as b:
            xp=Experiment(b,enabled=True)
            if first:
                args=dict(report=first['report'],**c.scope())
            else:
                args=dict(chain=prev['chain'],parent=prev['version'])
            draft=xp.prepare(self,**args)
            if draft.get('status')=='prepared':
                saved=xp.commit(draft['ticket'])
                if saved.get('status')=='saved':
                    self.charge('stored_bytes',saved['bytes'])
                    self.charge('new_views',1)
                    self.charge('changed_views',int(saved['changed']))
                    prev=saved
            else:
                saved=draft
        self.stop(saved['status'],draft.get('cost'))
        return prev

    def history(self,s,prev,phase):
        self.start('history/'+phase)
        with bank(s) as b:
            out=Experiment(b,enabled=True).history(prev['chain'])
        self.charge('review_bytes',size(out))
        self.stop(out['status'],out.get('cost'),visible=len(out['items']),omitted=out.get('omitted'))
        return out


def describe(result):
    """Only selected, anchored reasons count. Inspection delivery is separate."""
    inspect=result.get('inspection',{})
    usable=result.get('status')=='unverified' and 'active' in inspect
    anchors=result.get('anchors',{})
    reasons={anchors[t]['doc_id']:dict(role=inspect['checks'][t]['role'],
                quote=inspect['checks'][t]['quote'],start=anchors[t]['start'],
                end=anchors[t]['end'],sha=anchors[t]['source_sha256']) for t in inspect.get('active',[])}
    control=result.get('review',{})
    return dict(status=result['status'],result=inspect['result'] if usable else None,
                answer=result.get('draft',{}).get('answer'),reason=reasons,
                gaps=inspect.get('gaps',[]),coverage=control.get('state'),
                candidates=[v['doc_id'] for v in control.get('candidates',[])],
                direct=result.get('direct',[]),read=[r['doc_id'] for r in anchors.values()],
                selected=result.get('selection'),characters=result.get('chars',0),
                missing=control.get('omitted',0),limits=control.get('gaps',[]),
                current_use=usable,inputs=len(result.get('inputs',[])),authority=False)
