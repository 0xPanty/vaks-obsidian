"""Single local entry point for the isolated VAKS 4 integration."""
from __future__ import annotations
import argparse
from pathlib import Path
import sqlite3
import sys
import time
from .common import canonical, DEFAULT_RUN, simple_id, parse_message
from .indexing import index
from .notebook import Book
from .workspace import Workspace, params
from .learning import require


def sync(folder, run, space, domain, *, bank='pilot', max_chars=1600, bootstrap=False, frozen=False,
         defer=False, _trial_opening=False, _ai5=None):
    """Commit the catalogue first. Until Book.sync succeeds, earlier reviews stay unavailable."""
    start = time.monotonic()
    progress = index(Path(folder), Path(run), space=space, frozen=frozen)
    with Workspace.open(run, semantic='off') as ws:
        result = Book(ws,domain,bank).sync(max_chars=max_chars,bootstrap=bootstrap,defer=defer,
                                          _trial_opening=_trial_opening, _ai5=_ai5)
    result['metrics'].update(index_seconds=progress['elapsed_s'],
                             total_seconds=round(time.monotonic()-start,5))
    return dict(ok=True, **result)


def run_local(ws, domain, bank, command, payload):
    book = Book(ws,domain,bank)
    if command in ('inquire','change-advice','draft-impact'):
        from .reader42 import READERS
        return READERS[command](book,payload)
    if command=='pending':
        return book.queue()
    if command in ('history','status'):
        return book.status(history=command=='history')
    if command == 'trace':
        from .trace import trace
        return trace(book, payload)
    if command in ('triage','resolve'):
        from .adjudication import triage, resolve
        return (triage if command == 'triage' else resolve)(book, payload)
    if command=='compare':
        from .pipeline import compare
        params(payload,('doc_id','method'),('budget','packet_budget','selection_budget'))
        return compare(book,**payload)
    if command=='recheck':
        params(payload,('target',),('token','reviewer','reason'))
        return book.recheck(**payload)
    if command=='preview':
        return book.review(payload)
    if command=='approve':
        params(payload,('decision','token','reviewer'))
        require(bool(payload['token']),'缺少审核凭据')
        return book.review(**payload)
    if command=='withdraw':
        params(payload,('target','revision','reason'))
        return book.withdraw(**payload)
    if command=='ask':
        from .session import Session
        app=Session(ws,bank)
        try:
            params(payload,('question','topic','subject'),('budget','strategy','mode','method','scope','filter_drafts'))
            return app.invoke(dict(op='ask',domain=domain,**payload))
        finally:
            app.close()
    raise ValueError('不支持的指令')


def main():
    p=argparse.ArgumentParser(description='VAKS 4.2 AI2 隔离试验。inquire 只读取原文并提出想法，审批单独进行。')
    p.add_argument('--run',type=Path,default=DEFAULT_RUN)
    p.add_argument('--domain',required=True)
    p.add_argument('--bank',type=simple_id,default='pilot')
    sub=p.add_subparsers(dest='command',required=True)
    ini=sub.add_parser('sync',help='初次建立基准，再次运行分析新增和修改')
    ini.add_argument('--folder',type=Path,required=True)
    ini.add_argument('--space',required=True)
    ini.add_argument('--max-chars',type=int,default=1600)
    ini.add_argument('--bootstrap',action='store_true',help='首次也分析全部原件')
    ini.add_argument('--defer',action='store_true',help='维护失效状态，推迟关联检索到查询时')
    for name in ('inquire','change-advice','draft-impact',
                 'recheck','compare','status','pending','history','ask','preview','approve','withdraw',
                 'trace','triage','resolve'):
        sub.add_parser(name)
    args=p.parse_args()
    try:
        if args.command=='sync':
            out=sync(args.folder,args.run,args.space,args.domain,bank=args.bank,
                     max_chars=args.max_chars,bootstrap=args.bootstrap,defer=args.defer)
        else:
            payload={} if args.command in ('pending','status','history') else parse_message(sys.stdin.read())
            with Workspace.open(args.run,semantic='off') as ws:
                out=run_local(ws,args.domain,args.bank,args.command,payload)
        print(canonical({'ok':True, **out}))
    except (ValueError, TypeError, KeyError, IndexError, sqlite3.Error, OSError, RecursionError) as e:
        print(canonical(dict(ok=False,error=str(e))))
        raise SystemExit(1)


if __name__=='__main__':
    main()
