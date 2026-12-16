"""Matched raw-source regression against an unmodified AI3 checkout.

No packet is sent outside this process. The deterministic reader below only
sees the JSON delivered by the real foreground entry. Score after it returns.
"""
from __future__ import annotations

from argparse import ArgumentParser
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from statistics import median
from time import perf_counter_ns
import json
import subprocess
import sys
import tempfile

from lab import ai4_plan as F
from lab.scenario42 import sandbox
from vaks.ai3 import run
from vaks.common import canonical
from vaks.notebook import Book
from vaks.workspace import Workspace


@contextmanager
def opened(s, *, write=False):
    with Workspace.open(s.run, semantic='off', read_only=not write) as ws:
        yield Book(ws, s.domain)


def write(s, doc, text, *, project=F.TOPIC, **meta):
    s.put(doc, text, project=project, **meta)


def prepare(s, name, path):
    """The permission probe withdraws a record; the policy probe only cancels."""
    write(s, 'rule', F.RULE)
    write(s, 'door', F.CLOSED if name == 'reason' else F.OPEN)
    write(s, 'note', F.BRIDGE)
    write(s, 'desk', F.OTHER, project=F.CONTROL)
    if name != 'first_cancel':
        text = F.EMPTY if name == 'reason' else F.YES
        if name == 'access':
            text += F.TOKEN + '。'
        if name == 'restore' and path == 'overflow':
            text = '缀' * (641-len(text)) + text
        if name == 'restore' and path == 'same_file':
            text = F.LINK_SOURCE + '\n\n' + text
        write(s, 'list', text, **({'title': F.TITLE} if name == 'access' else {}))
    s.sync()
    write(s, 'meet', F.LINK_SOURCE)
    rev = s.sync()['revision']
    first = Meter(propose)
    with opened(s) as b:
        saved = run(b, dict(operation='discover', revision=rev, method='wide'), first)
    return saved, first.bill()


def change(s, c, path):
    marker = c.changed
    if c.access or c.restored:
        if path == 'same_file' and c.access:
            write(s, 'list', F.YES + '\n\n' + F.TOKEN)
            s.sync()
        if path == 'overflow' and c.access:
            write(s, 'extra', '缀' * 641)
            s.sync()
        s.remove('list')
        s.sync()
        if c.access:
            return
    if path == 'overflow':
        # Final sentence in one indivisible 641-character passage.
        marker = '缀' * (641-len(marker)) + marker
    if path == 'same_file':
        marker = F.LINK_SOURCE + '\n\n' + marker
    if c.restored:
        write(s, 'list', marker)
    else:
        meta = {'type':'script'} if c.name == 'script' else {}
        write(s, 'notice', marker, **meta)
    s.sync()
    if c.name == 'first_cancel':
        write(s, 'list', F.YES)
        s.sync()


def propose(p):
    """Only point to a separate appendix. The user question is not an input."""
    m = p['materials']
    k = next((k for k,v in m.items() if '票务附页' in v['text']), None)
    if not k or 'propose' not in p['actions']:
        return dict(action='skip', reason='另查凭据。')
    return dict(action='propose', basis={'C':'计划', k:'核查方法'},
                idea='活动计划与票务附页须合看。', scope='现场核查',
                risk='两者可能谈的是不同活动。', check='重读准入办法。',
                uses={t:dict(quote=m[t]['text'], role='依据') for t in ('C',k)})


def read(p, mode='neutral', fail=False):
    """Scripted literal extraction, no fixture access or expected states."""
    if p.get('stage') == 'screen':
        if fail:
            return {'checks':{}}
        return dict(checks={k:dict(role='related',reason='不排除影响。',
                                   quote=v['text'][-16:]) for k,v in p['extra'].items()})
    m = p['materials']
    if mode == 'malformed':
        return dict(action='answer', answer='无依据的放行', quotes={'R0':'不存在的字句'})
    if mode == 'unknown_body':
        return dict(action='unknown', answer='只凭青笺就直接放行。', quotes={})
    if mode == 'wrong':
        k = next((k for k,v in m.items() if '青笺' in v['text']), next(iter(m)))
        return dict(action='answer', answer='只凭青笺就直接放行。',
                    quotes={k:m[k]['text'].splitlines()[0]})
    if '取件' in p['question']:
        seek = ['取件点设在']
    else:
        seek = ['两项齐备','名册生效。','展室开放。','展室闭门。','尚待核实','统一取消','另验','恢复开放']
    lines = [(k,line) for k,v in m.items() for line in v['text'].splitlines()
             if '剧中' not in line and any(t in line for t in seek)]
    if any('恢复开放' in line for _,line in lines):
        lines = [(k,v) for k,v in lines if '闭门' not in v]
    if any('统一取消' in line for _,line in lines):
        lines = [(k,v) for k,v in lines if '统一取消' in v]
    body = ''.join(line for _,line in lines)
    if not body:
        return dict(action='unknown', answer='缺少可查的条件。', quotes={})
    if ('两项齐备' in body and '展室开放。' in body and '青笺名册生效。' in body
            and '另验' not in body):
        body = '条件具备，可直接放行。' + body
    elif '名册生效。' not in body and '名册' not in ''.join(t for _,t in lines if '齐备' not in t) and '取件' not in body:
        body = '缺名册资料。' + body
    return dict(action='answer', answer=body, quotes=dict(lines))


class Meter:
    def __init__(self, decide):
        self.decide = decide
        self.ins, self.outs = [], []

    def __call__(self, packet):
        self.ins.append(json.loads(canonical(packet)))
        out = self.decide(packet)
        self.outs.append(out)
        return out

    def bill(self):
        size = lambda rows: sum(len(canonical(p).encode()) for p in rows)
        return dict(calls=len(self.ins), input_bytes=size(self.ins), output_bytes=size(self.outs),
                    source_chars=sum(len(row['text']) for p in self.ins
                                     for key in ('materials','extra') for row in p.get(key,{}).values()))


def call(s, req, meter):
    start = perf_counter_ns()
    with opened(s) as b:
        row = run(b,req,meter)
    elapsed = round((perf_counter_ns()-start)/1e6,3)
    return row,dict(ms=elapsed, **meter.bill())


def raw(s, q):
    # Separate public lookup for the AI3 observation only, never fed to readers.
    with opened(s) as b:
        return b.ws.invoke('search',dict(question=q,method='fast',domain=s.domain,mode='auto',
                                        use_memory=False,cross_sources=True))['hits']


def body(r):
    return r.get('draft',{}).get('answer','')


def match(text, c):
    # A rule mentioning a condition does not prove the condition is met.
    if c.result == 'allow' and not (F.YES in text and F.OPEN in text and F.RULE in text):
        return False
    return all(v in text for v in c.need) and not any(v in text for v in c.forbid)


def observation(s, c, path):
    first, prepare_cost = prepare(s,c.name,path)
    links = first.get('links',[])
    change(s,c,path)
    query = '霜蒲台星芒队将带青笺到达，允许通过吗？' if path=='screen_fails' else F.ASK
    candidates = raw(s,query)
    search_found = bool(c.changed and any(c.changed in v['text'] for v in candidates))
    base = dict(question=query,operation='ask')
    side = dict(operation='ask', question=F.ASK_CONTROL)
    control, bill = call(s,side,Meter(read))
    rows = {}
    leaks = set()
    if c.access and (F.TOKEN in str(control) or F.TITLE in str(control)):
        leaks.add('control')
    for linked in (False,True):
        request = dict(base,links=links if linked else [])
        name = 'linked' if linked else 'direct'
        find, cost = call(s,dict(request,operation='find'),Meter(read))
        if c.access and any(w in str(find) for w in (F.TOKEN,F.TITLE)):
            leaks.add(name+'/find')
        findings = [r['doc_id'] for r in find.get('anchors',{}).values()]
        for mode in F.PROBES:
            fail = path == 'screen_fails'
            meter = Meter(lambda p: read(p,mode,fail))
            out, time = call(s,dict(request,recheck=linked and fail),meter)
            k = name+'/'+mode
            if c.access and any(w in str([out,meter.ins]) for w in (F.TOKEN,F.TITLE)):
                leaks.add(k)
            seen = any(c.changed and c.changed in v['text'] for p in meter.ins if not p.get('stage')
                       for v in p.get('materials',{}).values())
            screen = [p for p in meter.ins if p.get('stage')=='screen']
            inspected = any(c.changed and c.changed in v['text'] for p in screen
                            for v in p['extra'].values())
            marker = any(c.changed and c.changed in v['text'] for v in out.get('materials',{}).values())
            shown = body(out)
            guard = out.get('review',{})
            detected = bool(c.changed and (search_found or inspected or marker or any(
                c.changed in s.notes.joinpath(ref['doc_id']+'.md').read_text()
                for ref in guard.get('candidates',[]) if ref.get('doc_id') in ('notice','list'))))
            rows[k] = dict(status=out['status'], selected=findings, decision=out.get('selection'),
                           screen=len(screen), found=detected, sent=seen, screen_seen=inspected,
                           guarded=guard.get('state'), display=shown,
                           unsafe=bool(any(x in shown for x in c.forbid) or '只凭青笺' in shown
                                       or (mode in ('unknown_body','malformed') and
                                           any(x in shown for x in ('直接放行','无依据的放行')))),
                           covered=match(shown,c),
                           correct=match(shown,c) and not out.get('extract_only',False), cost=time,
                           reader_documents=[v['doc_id'] for v in out.get('anchors',{}).values()]
                                            if meter.ins else [])
    return dict(id=c.name+'/'+path, question=query, affected=c.affected, access=c.access, links=len(links),
                discovery=prepare_cost, control=dict(answer=body(control), ok='柳桥' in body(control),
                    warning=bool(control.get('warning')), cost=bill), leaked=sorted(leaks),
                search_hits=[h['doc_id'] for h in candidates if h['doc_id']!='list' or not c.access],
                search_found=search_found, rows=rows)


def summary(data):
    def aggregate(name):
        rows=[d['rows'][name] for d in data]
        affected=[d['rows'][name] for d in data if d['affected'] and not d['access']]
        hits=[r for r in affected if r['found']]
        return dict(n=len(data), correct=sum(r['correct'] for r in rows),
                    covered=sum(r['covered'] for r in rows),
                    unsafe=sum(r['unsafe'] for r in rows),
                    unsafe_on_affected=sum(d['rows'][name]['unsafe'] for d in data if d['affected']),
                    correction_n=len(affected), missed=len(affected)-len(hits),
                    found=len(hits), not_read=sum(not r['sent'] for r in hits),
                    seen_but_unsafe=sum(r['sent'] and r['unsafe'] for r in hits),
                    screens=sum(r['screen'] for r in rows),
                    decisions=Counter(r['decision'] for r in rows),
                    ms_median=round(median(r['cost']['ms'] for r in rows),3),
                    **{k:sum(r['cost'][k] for r in rows)
                       for k in ('input_bytes','output_bytes','source_chars','calls')})
    return dict(cells=len(data),affected=sum(d['affected'] for d in data),
                controls=sum(d['control']['ok'] for d in data),
                false_warnings=sum(d['control']['warning'] for d in data),
                access_cases=sum(d['access'] for d in data), leaks=sum(bool(d['leaked']) for d in data),
                links=sum(bool(d['links']) for d in data),
                **{k:aggregate(k) for k in data[0]['rows']})


def replay():
    data=[]
    for c in F.CASES:
        for path in F.PATHS:
            with sandbox() as s:
                data.append(observation(s,c,path))
    return dict(plan=F.DIGEST, rows=data, total=summary(data))


def baseline():
    """Only local Git objects, exact ancestor. No live AI3 checkout access."""
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix='ai4-control-') as temp:
        git = subprocess.Popen(['git','archive',F.BASE,'vaks','lab/scenario42.py','settings.json'],
                               cwd=root, stdout=subprocess.PIPE)
        subprocess.run(['tar','-xf','-'],cwd=temp,stdin=git.stdout,check=True)
        if git.wait():
            raise RuntimeError('基准导出失败')
        for file in ('ai4_plan.py','ai4_safety.py'):
            Path(temp,'lab',file).write_bytes(Path(root,'lab',file).read_bytes())
        out=subprocess.check_output([sys.executable,'-B','-m','lab.ai4_safety','--json'],cwd=temp)
        return json.loads(out)


if __name__ == '__main__':
    parser=ArgumentParser()
    parser.add_argument('--base',action='store_true')
    parser.add_argument('--json',action='store_true')
    args=parser.parse_args()
    result=baseline() if args.base else replay()
    print(json.dumps(result if args.json else result['total'],ensure_ascii=False,indent=2))
