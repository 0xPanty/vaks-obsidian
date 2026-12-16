"""Foreground AI3 API. Read an existing isolated bank; no background or writes.

One line of JSON from the trusted host selects the operation. Only request
packets may be forwarded to a trusted, local, tool-free reader. Results are
local objects and can include quotes as well as filesystem locations.
"""
from __future__ import annotations

from argparse import ArgumentParser
from pathlib import Path
import sqlite3
import sys

from .answer42 import lookup
from .batch42 import ERRORS
from .common import canonical, parse_message
from .discovery42 import discover
from .initiative42 import NO_AUTHORITY, _stdin
from .learning import require
from .notebook import Book
from .revisit42 import revisit
from .trail42 import remember
from .workspace import Workspace, params


def run(book, request, read):
    """Application entry. The extra-call and replacement experiments are omitted."""
    require(isinstance(request,dict) and isinstance(request.get('operation'),str)
            and callable(read), '请提供操作和阅读者。')
    operation = request['operation']
    if operation == 'discover':
        params(request, ('operation','revision'), ('method',))
        with book._access():
            stamp = [book.seq, book.version]
        report = discover(book, request['revision'], read, method=request.get('method','wide'))
        if report['status'] != 'complete':
            return report
        links = remember(book, report)
        try:
            book.confirm(stamp)
        except ERRORS:
            return dict(status='unavailable', cost=report['cost'], **NO_AUTHORITY)
        return dict(status='complete', report=report, links=links, **NO_AUTHORITY)
    if operation == 'revisit':
        params(request, ('operation','report','index'))
        return revisit(book, request['report'], request['index'], read)
    require(operation in ('find','ask'), '只读接口不允许其他操作。')
    params(request, ('operation','question'), ('purpose','links','recheck','scope','inspect','cue','slots'))
    links = request.get('links', [])
    rescreen = request.get('recheck', False)
    require(type(rescreen) is bool and (not rescreen or operation == 'ask'), '补核选项无效。')
    # First try an inexpensive wider direct read. If one slot is free, a
    # still-valid link may fill it; a link cannot evict an existing source.
    return lookup(book, request['question'], decide=read if operation == 'ask' else None,
                  method='linked' if links else 'direct', links=links,
                  limit=request.get('slots',8), chars=640, purpose=request.get('purpose','fact'),
                  check=read if rescreen else None, scope=request.get('scope'),
                  inspect=request.get('inspect',False),cue=request.get('cue'))


def main():
    p = ArgumentParser(description='只读已同步试验副本。从标准输入读取一个任务并按需发送阅读请求。')
    p.add_argument('--run', required=True, type=Path)
    p.add_argument('--domain', required=True)
    p.add_argument('--bank', default='pilot')
    args = p.parse_args()
    try:
        line = sys.stdin.buffer.readline(2_000_001)
        require(line.endswith(b'\n') and len(line) <= 2_000_000, '请求缺少换行或过长。')
        with Workspace.open(args.run, read_only=True, semantic='off') as ws:
            result = run(Book(ws,args.domain,args.bank), parse_message(line), _stdin)
    except (*ERRORS, sqlite3.Error):
        result = dict(status='unavailable', **NO_AUTHORITY)
    print(canonical(dict(result=result)), flush=True)
    if result['status'] in ('unavailable','incomplete','paused','stale_batch','reading'):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
