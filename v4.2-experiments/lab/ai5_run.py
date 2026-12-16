"""Real or offline foreground demonstrations. No arbitrary outgoing input."""
from __future__ import annotations

from argparse import ArgumentParser
from dataclasses import asdict, replace
from tempfile import TemporaryDirectory
from pathlib import Path
from contextlib import contextmanager

from lab.ai4_safety import opened
from lab.ai5_audit import validated
from lab.scenario42 import Sandbox
from lab.ai5_history import freeze
from lab.ai5_stories import DOCK, COLD, QUIET
from lab.ai5_wire import Channel, DELIVERY, CONTRACT, total, check, read_record
from vaks import ai5
from vaks.clarify42 import Declined
from vaks.common import canonical, digest, parse_message
from vaks.session42 import Reply,reconcile

ROOT = DELIVERY/'研究'
DAILY = ai5.Policy(rounds=3,full=True)
RESEARCH = replace(DAILY,challenge=True)
SAMPLES = {'dock':('叶渡纸偶节',DOCK),'cold':('山眠纸坊',COLD),'quiet':('箱册',QUIET)}

# v2 adds a field inventory after a separate, retained missing-delta failure.
# It neither supplies conclusions nor changes the tool or evidence budget.
FORMAT = ('检查每项必填字段。new 为 action,delta,kind,topic,idea,scope,risk,check,basis。'
          'revise 在此基础上加 target。counter 和 split 还须加 contrast。'
          'keep 与 withdraw 为 action,delta,target,basis。defer 为 action,delta,target。'
          '首次登记的 delta 也必须具体说明新增的判断或可核问题。没有新增可留空 actions。'
          '外层为 reason,actions，可选 next。basis 的每项是 id,quote,why。')
CHECK = ('编号 r 属于资料，永远不能作为 target。只可修订 fallible_notes 中已有的 v 编号。'
         '没有已存观点时，只能 new 或不给动作。revise 必须像 new 一样给出完整的 topic、kind、idea、'
         'scope、risk、check、basis、delta，并附 target。所有引用逐字复制。')


@contextmanager
def project():
    # Use the real host clock. Only the bytes in the ephemeral vault are invented.
    with TemporaryDirectory(prefix='ai5-') as d:
        yield Sandbox(d)


def load(s,g,notes):
    for n in notes:
        meta = dict(project=g.project,title=n.label)
        if g.world=='fiction':
            meta.update(type='script')
        s.put(n.tag,n.text,**meta)


class Reader:
    """Identity and accounting come from the host receipt, never the response."""
    def __init__(self,ch,project,lane):
        self.ch,self.project,self.lane = ch,project,lane
        self.signature = digest(canonical([CONTRACT,FORMAT,CHECK,project,lane]))

    def route(self,label):
        return digest(canonical([self.project,self.lane+'.'+label,CONTRACT]))

    def recover(self,b,grant,label):
        check(not self.ch.live and label in ('challenge','propose','explain',
              *('select'+str(i) for i in range(1,9))),'offline_recovery_only')
        path = self.ch.folder/(self.project+'--'+self.lane+'.'+label+'.json')
        check(path.parent==self.ch.folder and not path.is_symlink(),'invalid_receipt')
        r = validated(read_record(path))
        check(self.route(label)==digest(canonical([r['project'],r['slot'],r['contract']])),
              'different_slot')
        reply = Reply(parse_message(r['output']),'replay',digest(canonical(r)),r['output_bytes'],
                      r.get('usage'),r.get('amount'),wire=r)
        return reconcile(b,grant,reply,experimental=True)

    def prepare(self,label,data):
        if label=='propose' and (self.project,self.lane)!=('dock','p1'):
            data = dict(data,field_check=FORMAT)
            if self.project!='dock':
                data['field_check'] += CHECK
        return data

    def __call__(self,label,data):
        before = self.ch.reused
        value = self.ch.call(self.project,self.lane+'.'+label,data)
        rec = validated(self.ch.rows[-1])
        check(rec['status']=='complete' and rec['terminal_status']=='completed'
              and rec['echo_sha']==rec['input_sha'] and not rec['tools_used'], 'unchecked_receipt')
        return Reply(value,'fresh' if before==self.ch.reused else 'replay',digest(canonical(rec)),
                     rec['output_bytes'],rec.get('usage'),rec.get('amount'),wire=rec)


def compact(s,g,result,*,archive=False):
    with opened(s) as b:
        state = ai5.inspect(b,g,experimental=True,archive=archive)
    keys = ('id','proposal','decision','delta','revision','families','historical_only','meaning',
            'contrast','fact_authority','semantic_support_checked','usable_now')
    cards = [{**{k:v[k] for k in keys},
              'quotes':[dict(source=q['anchor']['doc_id'],quote=q['quote']) for q in v['quotes'].values()]}
             for v in state['views']]
    details = {k:v for k,v in result.items() if k not in ('project','receipt','stored_bytes','cost')}
    # A new bank in a disposable folder deliberately has different version IDs.
    # Compare the ordered original, abstention and proposal content on replay.
    return dict(cards=cards,report=details,uncovered=state['uncovered'],directions=state['directions'],
                read_steps=result['cost'].get('stages',[]),archive=archive)


def before_after(s):
    with opened(s) as b,b._access():
        return [b.seq,b.version[0],tuple(sorted(b.cp['files'].values())),
                {x.name:x.stat().st_mtime_ns for x in s.notes.glob('*.md')}]


def study(s,g,reader,policy=RESEARCH):
    stamp = before_after(s)
    with opened(s,write=True) as b:
        out = ai5.explore(b,reader,g,experimental=True,policy=policy)
    check(stamp==before_after(s),'research_changed_sources')
    return out


def daily(s,g,reader,notes,policy=DAILY):
    load(s,g,notes)
    result = ai5.ingest(s.notes,s.run,s.domain,s.domain,reader,g,experimental=True,policy=policy)
    return result['review']


def save_step(folder,key,lane,s,g,r,ch,first,live):
    out = compact(s,g,r)
    audit = compact(s,g,r,archive=True)['cards']
    paid = total(ch.rows[first:])
    payload = dict(snapshot=out,versions=audit,paid=paid)
    freeze(folder,key+'-'+lane,payload,live=live)
    print(key,lane,r['status'],'listed',r['listed'],'read',r['read'],'candidates',r.get('candidates'),
          'actions',r.get('decisions'),'rejected',r.get('skipped'),'calls',paid['calls'],
          'tokens',paid['totalTokens'],flush=True)
    return payload


def run(key,*,live=False,folder=ROOT):
    name,periods = SAMPLES[key]
    g = ai5.Grant(name)
    docs = [n for batch in periods for n in batch]
    freeze(folder,key+'-plan',dict(notes=[[asdict(n) for n in p] for p in periods],
           import_policy=asdict(DAILY),exploration_policy=asdict(RESEARCH),contract=CONTRACT,
           goals='版本和权限、未给方向的研究、无收益与重复调用均须留下。'),live=live)
    ch = Channel(folder/'wire',live=live,cap=52,allowed=[n.text for n in docs])
    freeze(folder,key+'-future-lock',dict(
        task_sha=digest(Path(__file__).with_name('ai5_forecast.py').read_bytes()),
        triggered='before first completed study'),live=live)
    freeze(folder,key+'-protocol',dict(field_check=FORMAT if key=='dock' else FORMAT+CHECK,
           first_failure='dock.p1' if key=='dock' else None),live=live)
    steps = {}
    with project() as s:
        def step(lane,work):
            start = len(ch.rows)
            try:
                r = work(Reader(ch,key,lane))
            except Declined:
                # No reinterpretation of a refusal. A subsequent real import
                # is a different batch, and must list this one as uncommitted.
                with opened(s) as b:
                    state = ai5.inspect(b,g,experimental=True)
                rec = ch.rows[start:]
                from vaks.common import parse_message
                propose = next(q for q in rec if q['slot']==lane+'.propose')
                sent = parse_message(propose['input'])['originals']
                candidates = parse_message(propose['output'])['actions']
                r = dict(status='declined',listed=state['listed'],batch=state['batch'],
                         read=len(sent),read_order=[p['id'] for p in sent],cost={},changes=0,
                         decisions=[],candidates=len(candidates),skipped=['missing_delta'])
            steps[lane] = save_step(folder,key,lane,s,g,r,ch,start,live)
        if key=='dock':
            step('p1',lambda read:daily(s,g,read,periods[0]))
            step('p2',lambda read:daily(s,g,read,periods[1]))
        else:
            load(s,g,periods[0])
            s.sync()
        with opened(s) as b:
            state = ai5.inspect(b,g,experimental=True)
        freeze(folder,key+'-M0',dict(batch=state['batch'],
               notes=[asdict(n) for batch in periods[:2] for n in batch],
               daily=[v['proposal'] for v in state['views']]),live=live)
        step('zero',lambda read:study(s,g,read))
        # If the model left a NEW direction, expose its status without buying
        # another study. Otherwise prove repeated execution makes no new call.
        state = steps['zero']['snapshot']
        freeze(folder,key+'-M1',dict(batch=state['report']['batch'],
               notes=[asdict(n) for batch in periods[:2] for n in batch],
               daily=[v['proposal'] for v in state['cards']]),live=live)
        if not state['uncovered'] and not state['directions']:
            def never(*_):
                raise AssertionError('重复运行不应产生调用')
            again = study(s,g,never)
            check(again['cost']['calls']==0,'duplicate')
            freeze(folder,key+'-repeat',dict(status=again['status'],cost=again['cost']),live=live)
        if key=='dock':
            step('p3',lambda read:daily(s,g,read,periods[2]))
    print(key,'fresh',len(ch.rows)-ch.reused,'replay',ch.reused,'physical',total(ch.rows))
    return steps


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument('project',choices=(*SAMPLES,'all'))
    p.add_argument('--live',action='store_true')
    args = p.parse_args()
    for key in SAMPLES if args.project=='all' else [args.project]:
        run(key,live=args.live)


if __name__=='__main__':
    main()
