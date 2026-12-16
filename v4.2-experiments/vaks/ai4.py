"""Foreground AI4 application. Uses the same discovery and lookup as ai3.

No model transport, approval verbs or opinion writes. Only the host may opt in
to the separate two-step experiment. A local reader sees the request only.
"""
from __future__ import annotations

from argparse import ArgumentParser
from copy import deepcopy
import hmac
import json
from pathlib import Path
import secrets
import sqlite3
import sys

from . import ai3
from .batch42 import ERRORS
from .common import canonical,parse_message
from .ideas42 import Experiment, _signature, view_epoch
from .initiative42 import NO_AUTHORITY, _line, _stdin
from .learning import hash_text, require
from .notebook import Book
from .scope42 import continuous
from .workspace import Workspace, params

_DISPLAY_KEY=secrets.token_bytes(32)


def _ticket(book,row):
    # A plain checksum is reproducible by a caller. This tag binds a deferred
    # local display to a checked result for the lifetime of this process only.
    data=canonical([book.identity,book.seq,book.version,row]).encode()
    return hmac.digest(_DISPLAY_KEY,data,'sha256').hex()


def _one(book,request,reader):
    request=deepcopy(request)
    if request['operation']=='ask' and request.get('purpose','fact')=='fact':
        request.setdefault('inspect',True)
    return ai3.run(book,request,reader)


def _many(book,items,reader):
    """At most one fresh pass on changed issues. No old snapshot validates itself."""
    require(isinstance(items,list) and 1<=len(items)<=8,'请逐项核对一至八个事项。')
    requests=[]
    for item in items:
        params(item,('question','scope'))
        _line(item['question'],240)
        requests.append(dict(item,operation='ask',inspect=True))
    bills=[]
    results=[None]*len(requests)
    before={}
    def pass_once(b):
        with b._access():
            b._project()
            stamp=[b.seq,b.version]
            for i,q in enumerate(requests):
                scan={}
                value=_signature(b,q['scope'],q['question'],scan)
                bills.append(dict(scan,stage='inventory',item=i))
                old=results[i]
                if (old and old.get('inspection') and before.get(i)==value
                        and continuous(b,old['revision'],old['inputs'])):
                    old['checked_at']=b.seq
                else:
                    results[i]=None
                before[i]=value
        for i,q in enumerate(requests):
            if results[i] is None:
                b.confirm(stamp)
                results[i]=_one(b,q,reader)
                bills.append(dict(results[i]['cost'],stage='lookup',item=i))
        b.confirm(stamp)
        return stamp
    try:
        stamp=pass_once(book)
    except (*ERRORS,sqlite3.Error):
        try:
            with Workspace.open(book.ws.run,semantic='off',read_only=True) as fresh:
                b=Book(fresh,book.domain,book.ws.banks[book.domain])
                require(b.identity==book.identity,'工作区已变化。')
                stamp=pass_once(b)
        except (*ERRORS,sqlite3.Error):
            return dict(status='unavailable',items=[],bills=bills,**NO_AUTHORITY)
    status='complete' if all(v['status']=='unverified' for v in results) else 'partial'
    return dict(status=status,items=results,revision=stamp[0],checked_epoch=hash_text(stamp),
                bills=bills,**NO_AUTHORITY)


def _run(book,request,reader):
    """Structured inspection by default for facts; legacy AI3 remains callable."""
    require(isinstance(request,dict) and isinstance(request.get('operation'),str)
            and callable(reader),'需要请求和本地阅读者。')
    op=request['operation']
    if op=='ask_many':
        params(request,('operation','items'))
        return _many(book,deepcopy(request['items']),reader)
    if op=='suggestions':
        from .continuity42 import current
        params(request,('operation','experimental'))
        try:
            return current(book,experimental=request['experimental'])
        except (*ERRORS,sqlite3.Error):
            return dict(status='unavailable',items=[],**NO_AUTHORITY)
    if op in ('history','export'):
        params(request,('operation','chain','experimental'))
        xp=Experiment(book,enabled=request['experimental'])
        return xp.history(request['chain']) if op=='history' else json.loads(xp.export(request['chain']))
    return _one(book,request,reader)


def _render(result):
    """A source-only answer has no affirmative host text. Hide stale assertions."""
    row=deepcopy(result)
    if 'items' in row and row.get('status') in ('partial','complete'):
        return dict(status=row['status'],items=[_render(v) for v in row['items']],**NO_AUTHORITY)
    if 'inspection' not in row and 'review' not in row:
        return row
    status=row['status']
    out=dict(status=status,**NO_AUTHORITY)
    if 'cost' in row:
        out['cost']=row['cost']
    if 'review' in row:
        out['scope']=row['review']['scope']
        out['coverage']=row['review']['state']
    if 'revision' in row:
        out['revision']=row['revision']
    if status in ('no_source','needs_source_check','unavailable'):
        out['notice']=row.get('warning','没有可用原件，请核对读权、版本或范围。')
        out['gaps']=row.get('review',{}).get('gaps',[])
        out['sources']=[dict(anchor=r,text=row['materials'][t]['text'],current_use=False)
                        for t,r in row.get('anchors',{}).items()]
        return out
    inspection=row.get('inspection')
    draft=row.get('draft')
    if inspection:
        out.update(result=inspection['result'],answer=draft['answer'],gaps=inspection['gaps'],
                   supports=inspection.get('supports',[]),
                   sources=[dict(tag=t,anchor=row['anchors'][t],quote=inspection['checks'][t]['quote'],
                                 role=inspection['checks'][t]['role']) for t in inspection['active']],
                   notice='由本轮本地阅读者判读，仍需核对来源和适用性。')
    elif draft:
        tags=list(draft['quotes'])+draft.get('context_only',[])
        out.update(draft=draft,sources=[dict(anchor=row['anchors'][t],text=row['materials'][t]['text'],
                                             quoted_by_reader=t in draft['quotes'],current_use=False)
                                        for t in tags])
    else:
        out.update(sources=[dict(anchor=r,text=row['materials'][t]['text'],current_use=False)
                            for t,r in row.get('anchors',{}).items()])
        if row.get('warning'):
            out['notice']=row['warning']
    return out


def run(book,request,reader):
    """Bind even a deferred display to the checked bank, scope and source epoch."""
    result=_run(book,request,reader)
    try:
        with Workspace.open(book.ws.run,semantic='off',read_only=True) as ws:
            live=Book(ws,book.domain,book.ws.banks[book.domain])
            with live._access():
                require(live.identity==book.identity,'资料范围已变。')
                if 'view_epoch' in result:
                    require(result['view_epoch']==view_epoch(live),'观点已变动。')
                if 'checked_epoch' in result:
                    require(result['checked_epoch']==hash_text([live.seq,live.version]),
                            '多事项的来源、时间或登记版本已变化。')
                else:
                    require(getattr(book,'version',None)==live.version and book.seq==live.seq,
                            '显示前的时间或来源已变。')
                revision=result.get('revision',result.get('report',{}).get('revision'))
                if revision is not None:
                    require(revision==live.seq,'显示前资料已变化。')
                return dict(result,display_ticket=_ticket(live,result))
    except (*ERRORS,sqlite3.Error):
        return dict(status='unavailable',**NO_AUTHORITY)


def present(book,result):
    """Format only a fresh result. Never trust a cached report or old hash alone."""
    try:
        row=deepcopy(result)
        ticket=row.pop('display_ticket')
        with Workspace.open(book.ws.run,semantic='off',read_only=True) as ws:
            live=Book(ws,book.domain,book.ws.banks[book.domain])
            with live._access():
                if 'view_epoch' in row:
                    require(row['view_epoch']==view_epoch(live),'观点已更新。')
                require(type(ticket) is str and hmac.compare_digest(ticket,_ticket(live,row)),
                        '显示凭据已过期。')
                return _render(row)
    except (*ERRORS,sqlite3.Error):
        return dict(status='unavailable',**NO_AUTHORITY)


def main():
    p=ArgumentParser(description='隔离副本只读试验。按行交换 JSON，仅向受控的本地阅读者发送 request。')
    p.add_argument('--run',type=Path,required=True)
    p.add_argument('--domain',required=True)
    p.add_argument('--bank',default='pilot')
    args=p.parse_args()
    try:
        line=sys.stdin.buffer.readline(2_000_001)
        require(line.endswith(b'\n') and len(line)<=2_000_000,'请求行长度不合规。')
        with Workspace.open(args.run,semantic='off',read_only=True) as ws:
            b=Book(ws,args.domain,args.bank)
            result=present(b,run(b,parse_message(line),_stdin))
    except (*ERRORS,sqlite3.Error):
        result=dict(status='unavailable',**NO_AUTHORITY)
    print(canonical(dict(result=result)),flush=True)
    if result['status'] in ('unavailable','incomplete','paused','stale_batch','reading'):
        raise SystemExit(1)


if __name__=='__main__':
    main()
