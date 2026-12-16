"""One foreground run. With no flags replay the sealed wire, never go online."""
import argparse
from contextlib import contextmanager
from pathlib import Path
import re
import subprocess
from time import perf_counter_ns

from lab.ai5_history import freeze
from lab.ai5_meter import tally, decode
from lab.ai5_wire import Channel, CONTRACT, DELIVERY, check, size, total, validated, Unfinished
from lab.ai9_guard import host, marks, refs, alerts, originals
from lab.ai9_cases import BASE, STREAMS, KEYS
from vaks.common import canonical, digest, write_json, parse_message

ROOT = DELIVERY/'全读'
LIMIT = dict(calls=15,totalTokens=105000,input_bytes=225000,output_bytes=58000)
CAP = 70
STAGES = ('build','update','ask','file','lint')
COMMON = ('虚构项目。只根据 originals 全部可读原件及其中的通知，历史可查。Wiki 若有仅供参考。'
          '关键依据在文字旁逐件标 [编号]，只作历史说明的标 [旧编号]。')
EDIT = ('你自主维护一个精简的 Markdown Wiki。把有价值的联系和综合判断写清，修订有关旧页，'
        '保留不确定之处。用 [[页名]] 互链，index 为带简述的目录，log 为本次追加的一行日志。'
        '回单层 JSON，键是页名，值是 Markdown 字符串。只交新增或改动页的完整正文，'
        '含所需 index 和 log。页名不带扩展名，删除页用 null，尽量简洁。')
TASK = dict(build='初次整理。',update='有新件入库，请更新。',file='请把你认为值得留存的回答或新联系纳入资料库。',
            lint='请做一次跨页体检并自行纠错，看看有无矛盾、过时判断、孤页或缺失的联系。')
ASK = ('简要回答问题并说明依据。不足则说明缺口。回 JSON，answer 为带引证的回答字符串。')
OPTION = ('若你认为本次回答或发现值得留给以后，自行决定是否写回，另给布尔字段 file。'
          '若确实用到某页的已有综合判断，可另给 used 字符串写页名和用法。')


def plan():
    paths = ['lab/ai9_cases.py','lab/ai9_guard.py','lab/ai9_trial.py','docs/AI9约定.md',
             'lab/ai5_wire.py','lab/ai7_source.py','lab/ai5_history.py','lab/ai5_meter.py',
             'vaks/folio42.py','vaks/policy.py','vaks/lens42.py']
    return dict(base=BASE,contract=CONTRACT,limit=LIMIT,cap=CAP,streams=STREAMS,keys=KEYS,
                files={p:digest((DELIVERY.parent/p).read_bytes()) for p in paths})


def request(key,t,stage,wiki=None,flags=(),question=None,answer=None):
    task = ASK + (OPTION if wiki is not None else '') if stage=='ask' else EDIT+TASK[stage]
    data = dict(project=STREAMS[key][0],stage='judge' if stage=='ask' else 'learn',
                instructions=COMMON+task,originals=originals(key,t))
    if wiki is not None:
        data['wiki'] = wiki
    if stage in ('build','update'):
        data['arrival'] = list(STREAMS[key][1][t-1])
    if flags:
        data['VAKS原件核对'] = flags
    if question is not None:
        data['question'] = question
    if answer is not None:
        data['answer'] = answer
    return data


def edited(old,reply):
    new = dict(old)
    issues = []
    for name,txt in reply.items():
        name = name.removesuffix('.md')
        if name=='log' and isinstance(txt,str):
            new[name] = (old.get('log','')+'\n'+txt).strip()
        elif txt is None and name!='log':
            new.pop(name,None)
        elif isinstance(txt,str) and name and name!='log':
            new[name] = txt
        else:
            issues.append(name)
    return new,issues


def restore(row):
    # Never rewrite a bad receipt. Only tolerate terminal JSON packaging errors.
    check(row.get('error') in ('JSONDecodeError','non_object','ValueError')
          and row.get('output'), 'incomplete')
    validated(dict(row,status='complete'))
    s = row['output'].strip()
    raw = re.sub(r'^\x60{3}(?:json)?\s*|\s*\x60{3}$','',s)
    for candidate in [raw,raw[:-1] if raw.endswith('}}') else '']:
        try:
            out = parse_message(candidate)
            if isinstance(out,dict):
                return out
        except ValueError:
            pass
    return {'answer':s} if row['stage']=='judge' else {}


def charge(rows,key,arm,stage=None):
    return [r for r in rows if r['project'].startswith(key+'-') and arm in r['slot']
            and (not stage or r['project'].endswith('-'+stage))]


def budget(rows,key,arms,text=None):
    for arm in arms:
        bill = total(charge(rows,key,arm))
        for name,cap in LIMIT.items():
            reserve = 0 if text is None else dict(input_bytes=size(text)).get(name,1)
            check(bill[name] is not None and bill[name]+reserve<=cap,'budget_'+name)


def groups(order,inputs,split):
    todo = [a for a in order if a in inputs]
    while todo:
        first = todo.pop(0)
        if not split and first in 'BC' and todo and all(a in inputs for a in 'BC') and inputs['B']==inputs['C']:
            todo.remove('C' if first=='B' else 'B')
            yield 'BC'
        else:
            yield first


class Round:
    def __init__(self,ch,key,t,order,books,split,timing):
        self.ch,self.key,self.t,self.order,self.books = ch,key,t,order,books
        self.label,self.split,self.timing = key+str(t),split,timing
        self.flags,self.events = [],[]

    def snapshot(self,name):
        for a,wiki in self.books.items():
            label = self.label+'-'+a+'-'+name
            freeze(ROOT,label,wiki,live=self.ch.live)
            content = '\n\n'.join('# '+k+'\n'+v for k,v in sorted(wiki.items()))+'\n'
            path = ROOT/(label+'.md')
            if self.ch.live:
                with path.open('x',encoding='utf-8') as f:
                    f.write(content)
            check(path.read_text()==content,'markdown_drift')

    def audit(self,tag,parts):
        start = perf_counter_ns()
        rows = self.inspect(parts)
        if self.ch.live:
            self.timing[self.label+'-'+tag] = perf_counter_ns()-start
        warnings = alerts(rows)
        self.events.append(dict(check=tag,marks=parts,rows=rows,warnings=warnings))
        return warnings

    def step(self,stage,arms='BC',q=None,answers=None):
        inputs = {}
        for a in arms:
            inp = request(self.key,self.t,stage,self.books.get(a),
                          self.flags if a=='C' else [],q,answers.get(a) if answers else None)
            inputs[a] = inp
        if ('B' in inputs or 'C' in inputs) and inputs.get('B')!=inputs.get('C'):
            self.split = True
        replies = {}
        for slot in groups(self.order,inputs,self.split):
            data = inputs[slot[0]]
            project = self.key+'-'+str(self.t)+'-'+stage
            budget(self.ch.rows,self.key,slot,canonical(data))
            try:
                out = self.ch.call(project,slot,data)
            except (ValueError,Unfinished):
                if not self.ch.rows or (self.ch.rows[-1]['project'],self.ch.rows[-1]['slot'])!=(project,slot):
                    raise
                out = restore(self.ch.rows[-1])
            budget(self.ch.rows,self.key,slot)
            row = self.ch.rows[-1]
            print(project,slot,row['status'],row['usage']['totalTokens'],flush=True)
            self.events.append(dict(stage=stage,slot=slot,request=row['input_sha'],output=row['output_sha']))
            for a in slot:
                replies[a] = out
        if stage=='ask':
            return replies
        for a,out in replies.items():
            self.books[a],issues = edited(self.books[a],out)
            self.events.append(dict(edit=stage,arm=a,delta=out,invalid=issues))
        if 'C' in arms:
            self.flags = self.audit(stage,marks(self.books['C']))
        self.snapshot(stage)

    def run(self):
        start = perf_counter_ns()
        with host(self.key,self.t) as (info,self.inspect):
            if self.ch.live:
                self.timing[self.label+'-host'] = perf_counter_ns()-start
            freeze(ROOT,self.label+'-sources',info,live=self.ch.live)
            self.flags = self.audit('prior',marks(self.books['C']))
            if self.t<=4:
                self.step('build' if self.t==1 else 'update')
            if self.t==4:
                self.snapshot('beforeLint')
                self.step('lint')
            self.snapshot('beforeAsk')
            q = KEYS[self.key][self.t-1][0]
            answers = self.step('ask','ABC',q)
            body = {a:r.get('answer','') for a,r in answers.items()}
            found = refs(str(body['C']))
            warnings = self.audit('ask',{'answer':found})
            if not found:
                warnings.append('未定位引证')
            self.events.append(dict(raw=answers,checked_C=dict(answer=body['C'],warnings=warnings)))
            freeze(ROOT,self.label+'-answers',self.events,live=self.ch.live)
            save = ''.join(a for a in 'BC' if answers[a].get('file') is True and body[a])
            if save:
                self.step('file',save,q,body)
            self.snapshot('after')
            freeze(ROOT,self.label+'-events',self.events,live=self.ch.live)
        return self.split


def account(rows):
    def stats(items):
        return dict(full=tally(items),**{s:total(r for r in items if r['project'].endswith('-'+s))
                                         for s in STAGES})
    return dict(physical=stats(rows),**{a:stats([r for r in rows if a in r['slot']]) for a in 'ABC'})


def ledger(ch,done):
    rows = [decode(p) for p in sorted((ROOT/'wire').glob('*.json'))]
    if done:
        check(sorted(map(canonical,rows))==sorted(map(canonical,ch.rows)),'wire_diff')
    for field in ('thread_sha','turn_sha'):
        ids = [r[field] for r in rows if r.get(field)]
        check(len(set(ids))==len(ids),'reuse')
    return dict(complete=done,cost=account(rows),
                projects={k:account([r for r in rows if r['project'].startswith(k+'-')]) for k in STREAMS},
                files={str(p.relative_to(ROOT)):digest(p.read_bytes()) for p in sorted(ROOT.rglob('*'))
                       if p.is_file()})


def trial(seal=False,live=False):
    if seal:
        check(not ROOT.exists(),'occupied')
    print('plan',freeze(ROOT,'约定',plan(),live=seal),flush=True)
    if seal:
        return
    if live:
        check({p.name for p in ROOT.iterdir()}=={'约定.json'} and not (DELIVERY/'总账.json').exists(),
              'already_started')
        auth = subprocess.run(['codex','login','status'],cwd='/',capture_output=True,timeout=8)
        check(auth.returncode==0 and (auth.stdout+auth.stderr).strip()==b'Logged in using ChatGPT',
              'subscription_required')
    allowed = {r['text'] for k in STREAMS for r in originals(k,5)}
    ch = Channel(ROOT/'wire',live=live,cap=CAP,allowed=allowed)
    timing = {}
    start = perf_counter_ns()
    try:
        for n,key in enumerate(STREAMS):
            books = dict(B={},C={})
            split = False
            for t in range(1,6):
                order = ('ABC','BCA','CAB','CBA','ACB','BAC')[(n*5+t-1)%6]
                split = Round(ch,key,t,order,books,split,timing).run()
        if live:
            write_json(ROOT/'timing.json',dict(wall_ns=perf_counter_ns()-start,guard_ns=timing))
        final = ledger(ch,True)
        print('ledger',freeze(DELIVERY,'总账',final,live=live),final['cost']['physical']['full'])
    except BaseException:
        if live:
            freeze(DELIVERY,'中断账',ledger(ch,False),live=True)
        raise


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--seal',action='store_true')
    modes.add_argument('--live',action='store_true')
    trial(**vars(parser.parse_args()))
