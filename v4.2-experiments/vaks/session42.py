"""Foreground experimental receipts in the existing, transactional Book bank.

There is one budget chain per project, even across scope restrictions, import
and exploration, planning and writing, failed jobs and interrupted retries.
A submission is reserved before calling a reader. Only a matched terminal
receipt can unlock the next submission. No model is ever called under SQLite.
"""
from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass
import fcntl
import os
import re
import time

from .common import canonical, digest, parse_message
from .folio42 import Grant, catalogue, exposed
from .ideas42 import _write, view_epoch
from .initiative42 import NO_AUTHORITY
from .learning import hash_text, require
from .scope42 import key

JOURNAL = """CREATE TABLE IF NOT EXISTS ai5_events (
 ordinal INTEGER PRIMARY KEY, project TEXT NOT NULL, prior TEXT NOT NULL,
 data TEXT NOT NULL, seal TEXT NOT NULL UNIQUE, UNIQUE(project,prior))"""
CACHE = """CREATE TABLE IF NOT EXISTS ai5_replies (
    reservation TEXT PRIMARY KEY, value TEXT NOT NULL)"""
LIMITS = dict(calls=64, input_bytes=240000, output_bytes=60000)


class Interrupted(ValueError):
    """Cancelled, superseded, or awaiting a terminal receipt. No automatic retry."""


@dataclass(frozen=True)
class Reply:
    value: dict
    mode: str
    receipt: str
    output_bytes: int
    usage: dict | None = None
    amount: float | None = None
    complete: bool = True
    # Temporary transport attestation. Only a digest and measured fields
    # survive the transaction. The Book never stores the input envelope.
    wire: dict | None = None


def _bytes(data):
    return len(canonical(data).encode())


def project_key(b,grant):
    require(type(grant) is Grant,'需要明确的项目授权。')
    return hash_text(['ai5-budget/1',b.identity,grant.project])


def events(b,grant):
    """Even deletion of the last row must not silently reset the allowance."""
    project = project_key(b,grant)
    bound = b.cp.get('ai5',{}).get(project,'')
    prior, rows = '', []
    if b.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ai5_events'").fetchone():
        for row in b.db.execute('SELECT * FROM ai5_events WHERE project=? ORDER BY ordinal',(project,)):
            raw = row['data']
            require(row['prior']==prior and row['seal']==hash_text([project,prior,raw]),
                    '研究回执不连续。')
            data = parse_message(raw)
            rev = data['seq']
            require(0 < rev <= b.seq and data['batch']==hash_text(b.history[rev-1]),'研究批次不符。')
            prior = row['seal']
            rows.append(dict(data,seal=prior))
    require(bound==prior,'研究记录缺失，不可重置用量。')
    return rows


def record(b,grant,op,**fields):
    project = project_key(b,grant)
    prior = b.cp.setdefault('ai5',{}).get(project,'')
    data = canonical(dict(op=op,scope=grant.ident(b),seq=b.seq,
                          batch=hash_text(b.history[b.seq-1]),**fields))
    seal = hash_text([project,prior,data])
    b.db.execute(JOURNAL)
    b.db.execute('INSERT INTO ai5_events(project,prior,data,seal) VALUES(?,?,?,?)',
                 (project,prior,data,seal))
    b.cp['ai5'][project] = seal
    return seal


def scoped(b,grant,rows):
    scope = grant.ident(b)
    return [r for r in rows if r['scope']==scope]


def account(rows):
    submissions = {r['seal']:r for r in rows if r['op']=='submit'}
    terminal = [r for r in rows if r['op']=='return']
    confirmed = {r['reservation'] for r in terminal}
    require(len(terminal)==len(confirmed) and confirmed<=submissions.keys(),'调用回执与预留不符。')
    missing = len(submissions)-len(terminal)
    known = sum(r['output_bytes'] for r in terminal)
    # Replayed usage belongs to the original run. It cannot be counted as
    # another paid request. Never infer a token or price from byte lengths.
    fresh = [r for r in terminal if r['mode']=='fresh']
    meters = ('inputTokens','outputTokens','totalTokens','cachedInputTokens',
              'cacheWriteInputTokens','reasoningOutputTokens')
    # A recovered terminal receipt records the source's usage. It proves
    # neither a fresh call on retry nor that the interrupted call was free.
    settled = [r for r in terminal if r.get('recovered')]
    def measured(k,bucket):
        values = [(r.get('usage') or {}).get(k) for r in bucket]
        return (sum(values) if bucket and
                all(type(x) is int and x>=0 for x in values) else None)
    return dict(calls=len(submissions),complete=len(terminal),unresolved=missing,
                known_output_bytes=known,output_bytes=None if missing else known,
                input_bytes=sum(r['input_bytes'] for r in submissions.values()),
                fresh=len(fresh),fresh_usage={k:None if missing else measured(k,fresh) for k in meters},
                known_fresh_usage={k:measured(k,fresh) for k in meters},
                settled_from_receipt=len(settled),settled_usage={k:measured(k,settled) for k in meters},
                replay=sum(r['mode']=='replay' for r in terminal),
                fixtures=sum(r['mode']=='fixture' for r in terminal),
                recovered=sum(r['op']=='reuse' for r in rows),
                repeated=sum(r['repeat'] for r in submissions.values()),
                elapsed_ms=None if missing else sum(r['elapsed_ms'] for r in terminal),
                amount=None if missing or settled or not fresh or any(r.get('amount') is None for r in fresh)
                else sum(r['amount'] for r in fresh))


def reserve_import(b,grant,changed,removed):
    """Inside the explicit sync transaction. No synthetic change and no reader."""
    events(b,grant)
    cat = catalogue(b,grant,persist=True)
    if not changed and not removed:
        return None
    return record(b,grant,'batch',signature=cat.token,stamp=cat.stamp,
                  changed=sorted(key(b,d) for d in changed+removed))


def paused(rows):
    return next((r['op']!='resume' for r in reversed(rows)
                 if r['op'] in ('pause','cancel','resume')),False)


def cancelled(rows,job):
    return any(r['op']=='cancel' and job in r['jobs'] for r in rows)


def open_jobs(rows):
    closed = {r['job'] for r in rows if r['op'] in ('finish','abandon')}
    closed.update(job for r in rows if r['op']=='cancel' for job in r['jobs'])
    return {r['job']:r for r in rows if r['op']=='begin' and r['job'] not in closed}


def _forget(b,rows,job):
    if b.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ai5_replies'").fetchone():
        b.db.executemany('DELETE FROM ai5_replies WHERE reservation=?',
                         [(r['seal'],) for r in rows if r.get('job')==job and r['op']=='submit'])


def control(b,grant,action,*,experimental=False):
    """Explicit foreground control. Cancellation cannot refund an in-flight request."""
    require(experimental is True and action in ('pause','resume','cancel') and not b.ws.read_only,
            '仅可显式启停前台研究。')
    with b._access(write=True):
        b._project()
        all_rows = events(b,grant)
        rows = scoped(b,grant,all_rows)
        jobs = sorted(open_jobs(rows)) if action=='cancel' else []
        for job in jobs:
            _forget(b,rows,job)
        record(b,grant,action,jobs=jobs)
        return dict(status=action,jobs=len(jobs),cost=account(all_rows),**NO_AUTHORITY)


@contextmanager
def foreground(b):
    """Non-blocking exclusion via the *existing* run directory, never a lock file.

    This is only a courtesy against duplicate operators. The durable reservation
    and compare-and-append checks remain authoritative if the process dies.
    """
    require(not b.ws.read_only,'需要可写的隔离试验会话。')
    fd = os.open(b.ws.run,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd,fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True
    finally:
        os.close(fd)


def _validate(b,grant,job,rows,*,allow_paused=False):
    local = scoped(b,grant,rows)
    plan = open_jobs(local).get(job)
    if not plan or cancelled(local,job) or not allow_paused and paused(local):
        raise Interrupted('该轮已取消、暂停或结束。')
    require(plan['stamp']==[b.seq,b.version] and plan['epoch']==view_epoch(b),
            '批次、权限、截止日或父版本已变化。')
    cat = catalogue(b,grant)
    require(plan['signature']==cat.token and (not plan['inputs'] or
            exposed(b,grant,plan['seq'],plan['inputs'])),'可读原件或授权已变化。')
    return cat


def finish(b,grant,plan,rows,summary):
    """Call only in the same transaction as views and progress markers."""
    _forget(b,rows,plan['job'])
    return record(b,grant,'finish',job=plan['job'],mode=plan['mode'],
                  signature=plan['signature'],epoch=view_epoch(b),summary=summary)


def abandon(b,grant,rows,job):
    _forget(b,rows,job)
    return record(b,grant,'abandon',job=job,reason='stale_snapshot')


def _attest(reply,submission,rows):
    require(type(reply) is Reply and reply.complete is True and type(reply.value) is dict and
            reply.mode in ('fixture','fresh','replay') and type(reply.receipt) is str and
            reply.receipt and type(reply.output_bytes) is int and reply.output_bytes>0,
            '未收到可核回执。')
    if reply.mode=='fixture':
        require(reply.wire is None and reply.output_bytes==_bytes(reply.value),'离线用量不符。')
        return {}
    w = reply.wire
    require(type(w) is dict and w.get('status')=='complete' and w.get('submitted') is True
            and w.get('terminal_status')=='completed' and w.get('truncation')=='no_signal'
            and hash_text(w)==reply.receipt and submission.get('route')==hash_text(
                [w['project'],w['slot'],w['contract']])
            and digest(w['input'])==w['input_sha']==w['echo_sha']==submission['request']
            and len(w['input'].encode())==submission['input_bytes']==w['input_bytes']
            and digest(w['output'])==w['output_sha'] and parse_message(w['output'])==reply.value
            and len(w['output'].encode())==reply.output_bytes==w['output_bytes']
            and reply.usage==w.get('usage') and reply.amount==w.get('amount')
            and not w['tools_used'] and not w['previous_turns']
            and not any(r['op']=='return' and r['receipt']==reply.receipt for r in rows),
            '模型回执与本次预留不符。')
    contract = w['contract']
    require(type(contract) is dict and all(type(contract.get(k)) is str and contract[k]
            for k in ('client','model','effort','tier')) and type(w.get('provider')) is str
            and w['provider'] and all(w.get('verified_'+k)==contract[k] for k in ('model','effort','tier'))
            and all(w.get(k)==[] for k in ('roots','instructions','environments','tools_used'))
            and w.get('sandbox')==dict(type='readOnly',networkAccess=False),
            '模型、档位或只读通道与回执不一致。')
    identifiers = {k:w.get(k) for k in ('thread_sha','turn_sha')}
    require(all(type(v) is str and re.fullmatch('[a-f0-9]{64}',v) and not any(
                r['op']=='return' and r.get(k)==v for r in rows) for k,v in identifiers.items()),
            '回执缺少独立会话，或该轮已经记账。')
    return identifiers


def _complete(b,g,plan,rows,ticket,reply,ms,*,recovered=False):
    cost = account(rows)
    local = scoped(b,g,rows)
    submissions = [r for r in local if r['op']=='submit' and r['seal']==ticket and r['job']==plan['job']]
    require(cost['unresolved']==1 and len(submissions)==1 and not any(
        r.get('reservation')==ticket for r in rows),'重复或缺失的完成回执。')
    identifiers = _attest(reply,submissions[0],rows)
    raw = canonical(reply.value)
    usable = (cost['known_output_bytes']+reply.output_bytes <= plan['limits']['output_bytes']
              and not cancelled(local,plan['job']) and [b.seq,b.version]==plan['stamp']
              and plan['epoch']==view_epoch(b))
    if usable:
        _validate(b,g,plan['job'],rows,allow_paused=True)
        b.db.execute(CACHE)
        b.db.execute('INSERT INTO ai5_replies VALUES (?,?)',(ticket,raw))
    else:
        _forget(b,local,plan['job'])
    record(b,g,'return',job=plan['job'],reservation=ticket,mode=reply.mode,
           output=digest(raw),output_bytes=reply.output_bytes,elapsed_ms=ms,recovered=recovered,
           receipt=reply.receipt,usage=reply.usage,amount=reply.amount,usable=usable,**identifiers)
    return usable,paused(local)


def reconcile(b,grant,reply,*,experimental=False):
    """A terminal host receipt survived but the process died before recording it.

    Never invokes a reader, issues another submit or releases an unmatched
    reservation. A stale or cancelled reply can settle cost but cannot be read.
    """
    require(experimental is True and type(reply) is Reply and reply.mode=='replay' and
            type(reply.wire) is dict,'只能用已经核验的本地终态回执恢复。')
    with foreground(b) as available:
        require(available,'仍有研究在运行。')
        with b._access(write=True):
            b._project()
            rows = events(b,grant)
            local = scoped(b,grant,rows)
            finished = {r['reservation'] for r in rows if r['op']=='return'}
            pending = [r for r in local if r['op']=='submit' and r['seal'] not in finished]
            require(len(pending)==1,'没有当前范围内唯一待核的预留。')
            one = pending[0]
            plan = next(r for r in local if r['op']=='begin' and r['job']==one['job'])
            ms = reply.wire.get('elapsed_ms')
            require(type(ms) is int and ms>=0,'缺少完整计时。')
            usable,_ = _complete(b,grant,plan,rows,one['seal'],reply,ms,recovered=True)
            return dict(status='restored' if usable else 'accounted_only',fresh_calls=0,**NO_AUTHORITY)


class Session:
    """No implicit provider. Ordinary dict callbacks are always offline fixtures."""
    def __init__(self,b,grant,plan,read):
        self.b,self.grant,self.plan,self.read = b,grant,plan,read
        self.job = plan['job']
        self.stage = dict(calls=0,reused=0,input_bytes=0,output_bytes=0,stages=[])

    def _reserve(self,label,data):
        b,g = self.b,self.grant
        size, request = _bytes(data),hash_text(data)
        with _write(b,self.plan['stamp']):
            rows = events(b,g)
            _validate(b,g,self.job,rows)
            cost = account(rows)
            if cost['unresolved']:
                raise Interrupted('本项目仍有未确认的调用，不自动重发。')
            old = [r for r in rows if r['op']=='submit' and r['job']==self.job and r['label']==label]
            if old:
                require(len(old)==1 and old[0]['request']==request,'恢复时输入有变化。')
                res = old[0]['seal']
                entry = next(r for r in rows if r['op']=='return' and r['reservation']==res)
                require(entry['usable'],'没有可恢复的已授权结果。')
                cached = b.db.execute('SELECT value FROM ai5_replies WHERE reservation=?',(res,)).fetchone()
                require(cached and digest(cached['value'])==entry['output'],'已保存的调用回执缺失。')
                record(b,g,'reuse',job=self.job,reservation=res)
                self.stage['reused'] += 1
                return None,parse_message(cached['value'])
            limits = self.plan['limits']
            require(cost['calls'] < limits['calls'] and
                    cost['input_bytes']+size <= limits['input_bytes'] and
                    cost['known_output_bytes'] < limits['output_bytes'],'项目总预算已用完。')
            repeated = any(r['op']=='submit' and r['request']==request for r in rows)
            route = getattr(self.read,'route',None)
            ticket = record(b,g,'submit',job=self.job,label=label,request=request,
                            route=route(label) if callable(route) else None,
                            input_bytes=size,repeat=repeated)
            self.stage['calls'] += 1
            self.stage['input_bytes'] += size
            return ticket,None

    def __call__(self,label,data):
        prepare = getattr(self.read,'prepare',None)
        request = prepare(label,deepcopy(data)) if prepare else data
        require(type(request) is dict and all(request.get(k)==v for k,v in data.items()),
                '适配器不可替换任务或原件。')
        ticket,cached = self._reserve(label,request)
        # Preserve the protocol-level trace across adapters. The durable
        # submission binds the final, expanded bytes charged to this project.
        self.stage['stages'].append(dict(label=label,request=hash_text(data),cached=not ticket))
        if not ticket:
            return cached
        started = time.monotonic()
        reply = self.read(label,deepcopy(request))
        ms = round((time.monotonic()-started)*1000)
        if type(reply) is dict:
            reply = Reply(reply,'fixture',hash_text(reply),_bytes(reply))
        b,g = self.b,self.grant
        with b._access(write=True):
            b._project()
            rows = events(b,g)
            usable,on_hold = _complete(b,g,self.plan,rows,ticket,reply,ms)
            self.stage['output_bytes'] += reply.output_bytes
        if not usable or on_hold:
            raise Interrupted('已记入用量，权限、版本、取消状态或预算阻止继续。')
        return deepcopy(reply.value)
