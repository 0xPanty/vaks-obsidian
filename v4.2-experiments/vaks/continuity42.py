"""Explicit foreground experiment. Nothing here runs on normal sync or ask.

Find live proposals in this reasoning bank. Recheck each affected chain at
its earliest unfinished sync, never by a supplied target, question or answer.
Decisions and checkpoints commit together. No opinion is a proof leaf.
"""
from __future__ import annotations

import sqlite3
from time import perf_counter_ns

from . import ai3,progress42 as progress
from .batch42 import ERRORS
from .flow import sync
from .ideas42 import (Experiment,_append,_history,_record,_start,_write,view_epoch)
from .initiative42 import NO_AUTHORITY,_line
from .learning import require
from .notebook import Book
from .repair42 import Reader,envelope,impact,original_read,revise
from .scope42 import continuous,key,kind,partitions
from .trail42 import _pack
from .workspace import Workspace


def _heads(b):
    """A failed lookup must propagate. Only a genuinely empty store returns []."""
    exists=b.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='trial_views'").fetchone()
    if not exists:
        require(not progress.available(b) or not b.db.execute(
            "SELECT 1 FROM trial_checks WHERE chain NOT LIKE 'opening:%'").fetchone(),'缺少观点表。')
        return []
    rows=[]
    for item in b.db.execute('SELECT DISTINCT chain FROM trial_views ORDER BY chain'):
        latest=_history(b,item['chain'])[-1]
        if latest.get('managed'):
            progress.last(b,latest)
            rows.append(latest)
    return rows


def _save(b,stamp,*args,**kwargs):
    with _write(b,stamp):
        return _store(b,stamp,*args,**kwargs)


def _store(b,stamp,previous,mark,scan,action,inputs,*,row=None,checks=()):
    """Compare source epoch, old observation, and old cursor, in one write."""
    chain=(previous or row)['chain']
    parent=previous['version'] if previous else None
    records=_history(b,chain)
    require((records[-1]['version'] if records else None)==parent,'观点已被改写。')
    if previous:
        require(continuous(b,previous['revision'],previous['inputs'])
                and progress.last(b,previous)['id']==mark['id'],'旧观点或检查结果已失效。')
    require(not inputs or continuous(b,stamp[0],inputs),'读权已变化。')
    version,size=_append(b,row) if row else (parent,0)
    size+=progress.append(b,chain,mark,version,scan,action,checks,inputs)
    return dict(status=action,chain=chain,parent=parent,version=version,
                bytes=size,checked_batch=scan['through'],day=scan['day'],
                seen=len(set(inputs)),checks=len(checks),written=bool(row))


def _begin(b,report,index,reader,state):
    """Single-purpose proposals only. A role on the outer report is mandatory."""
    item=report['findings'][index]
    draft=item['review']
    with b._access():
        b._project()
        stamp=[b.seq,b.version]
        require(report['revision']==b.seq and continuous(b,b.seq,report['inputs']),
                '发现已过期。')
        chain,idea,origins=_start(b,report,index)
        note=b.snap.notes[draft['evidence']['C']['doc_id']]
        projects=partitions(note)
        require(len(projects)==1 and item['kind']=='proposal'
                and all(v['role']!='启发' for v in origins.values())
                and all(kind(b.snap.notes[r['doc_id']])=='original'
                        for r in draft['evidence'].values()),'没有可绑定的单一原件范围。')
        scope=dict(project=_line(next(iter(projects)),96),world='real')
        require(not _history(b,chain),'已经登记过该观点。')
        scan=progress.inspect_next(b,scope)
        require(all(r['source'] in scan['members'] for r in origins.values()),'初始依据不在范围内。')
    state['phase']='initial_read'
    result=original_read(b,scan,reader)
    with b._access():
        b._project()
        require(stamp==[b.seq,b.version],'读中变更。')
        row=_record(b,result,scope,chain,None,idea,origins,set(report['inputs']),scan['signature'])
        supported={r['source'] for r in row['proof'].values()}
        require(all(r['source'] in supported for r in origins.values()),'初始观点的原件未获核读。')
        row.update(managed=True,envelope=envelope(draft),decision='proposed',
                   through=scan['through'],day=scan['day'],reason='主动发现后另查当期获准原件，保留待核假设。')
    return scan,row


def _advance(b,chain,reader,state):
    with b._access():
        b._project()
        stamp=[b.seq,b.version]
        previous=_history(b,chain)[-1]
        mark=progress.last(b,previous)
        require(continuous(b,previous['revision'],previous['inputs']),'旧观点曾读取的来源已不可用。')
        scan=progress.inspect_next(b,previous['scope'],mark)
        if not scan['due']:
            return None
        state.update(phase='inventory',batch=scan['through'],parent=previous['version'])
    if not scan['changed']:
        # e.g. a future edition. The receipt records "not applicable",
        # never a successful read. The next day is evaluated afresh.
        return _save(b,stamp,previous,mark,scan,'not_applicable',[])
    state['phase']='retrieve'
    result=original_read(b,scan)
    refs=result['anchors']
    inputs={key(b,r['doc_id']) for r in refs.values()} | set(previous['inputs'])
    state.update(phase='impact',selected=len(refs))
    ask=reader.bound(b,stamp)
    judged=impact(b,previous,scan,result,ask)
    state['route']=judged['route']
    row=None
    action='kept'
    if judged['reread']:
        state['phase']='originals'
        fresh=original_read(b,scan,reader)
        require(fresh['anchors']==refs and result['materials']==fresh['materials'],
                '读到的原件发生变化。')
        state['phase']='revise'
        proposal,pointers,reason=revise(b,previous,judged,fresh,ask)
        action='revised' if proposal else 'abandoned'
        with b._access():
            b._project()
            require(stamp==[b.seq,b.version],'阅读期间原件变化。')
            row=_record(b,fresh,previous['scope'],chain,previous,proposal,pointers,
                        inputs,scan['signature'])
            row.update(managed=True,decision=action,through=scan['through'],day=scan['day'],
                       reason=reason,substantive=True,read_parent=True)
            if not proposal:
                row.update(conclusion='已放弃该判断，需要另找原件。',result='pending',
                           gaps=['没有现行判断'],supports=[],branches=[])
            # A mere paraphrase or reimport must not create another opinion.
            before=previous['proposal']
            if not (before or proposal) or (proposal and before and row['meaning']==previous['meaning']
                    and not judged['implicated']
                    and {r['source'] for r in previous['origins'].values()}.isdisjoint(scan['changed'])):
                row=None
                action='kept'
    state['phase']='write'
    out=_save(b,stamp,previous,mark,scan,action,inputs,row=row,checks=judged['checks'])
    return dict(out,route=judged['route'],delivered=len(refs),
                replayed=scan['through']<stamp[0],implicated=len(judged['implicated']))


def _reserve(b,synced):
    """Reserve before a lookup or reader can fail. Never synthesize old receipts."""
    with b._access():
        b._project()
        stamp=[b.seq,b.version]
        # A late ingest must not start discovery for someone else's plain sync.
        require(synced is None or synced==b.seq,'整理请求对应的批次已变。')
        possible=progress.candidates(b)
        if not possible or progress.reserved(b):
            return stamp,possible,0
        require(synced is None,'缺少同步时登记的整理回执。')
    # Standalone organize is itself a new, explicit request for this live sync.
    with _write(b,stamp):
        size=progress.reserve_opening(b)
    return stamp,possible,size


def _discover(b,existing,reader,results,state,stamp,possible,attempt):
    """All initial proposals and the completed receipt share one transaction."""
    state.update(phase='discovery_lookup',batch=stamp[0])
    projects={r['scope']['project'] for r in existing}
    starts={d for d in possible if partitions(b.snap.notes[d]).isdisjoint(projects)}
    prepared=[]
    if starts:
        state['phase']='discover'
        result=ai3.run(b,dict(operation='discover',revision=stamp[0]),reader)
        require(result['status']=='complete','未能完成主动查找。')
        report=result['report']
        for i,item in enumerate(report['findings']):
            if item['kind']!='proposal' or item['review']['evidence']['C']['doc_id'] not in starts:
                continue
            # Validate this finding independently. An unrelated successful
            # link in the batch cannot supply its missing provenance.
            pins=sorted(_pack(b,r) for r in item['review']['evidence'].values())
            require(any(link['purpose']=='fact' and link['pins']==pins for link in result['links']),
                    '本项的用途或凭据无效。')
            prepared.append(_begin(b,report,i,reader,state))
    state['phase']='initial_write'
    with _write(b,stamp):
        saved=[_store(b,stamp,None,None,scan,'proposed',row['inputs'],row=row)
               for scan,row in prepared]
        size=progress.opening(b,attempt)
    results.extend(saved)
    return size


def organize(book,read,*,experimental=False,_synced=None):
    """Bounded, explicit foreground pass. Neither IDs nor a query are arguments."""
    require(experimental is True and not book.ws.read_only and callable(read),'需显式启用本地整理试验。')
    reader=Reader(read)
    start=perf_counter_ns()
    rows=[]
    errors=[]
    heads=None
    state=dict(phase='lookup')
    if _synced is not None:
        state['batch']=_synced
    opening_bytes=0
    try:
        stamp,possible,opening_bytes=_reserve(book,_synced)
        with book._access():
            book._project()
            require(stamp==[book.seq,book.version],'登记后原件或时间变化。')
            pending={rev:mark for rev,mark in progress.openings(book).items() if mark['outcome']=='started'}
            attempt=pending.pop(book.seq,None) if possible else None
            errors.extend(dict(phase='initial_gap',batch=rev) for rev in sorted(pending))
            heads=_heads(book)
            epoch=view_epoch(book)
        for head in heads:
            chain=head['chain']
            # A blocked chain cannot advance to a later event. Independent
            # chains may proceed. Mismatched receipts never mean "no match".
            while True:
                state=dict(phase='lookup',chain=chain)
                try:
                    out=_advance(book,chain,reader,state)
                except (*ERRORS,sqlite3.Error):
                    errors.append(dict(state))
                    break
                if not out:
                    break
                rows.append(out)
        state=dict(phase='discovery_lookup')
        if attempt:
            opening_bytes+=_discover(book,heads,reader,rows,state,stamp,possible,attempt)
            epoch+=1
        state=dict(phase='return_check')
        with book._access():
            require([book.seq,book.version]==stamp and view_epoch(book)==epoch+sum(
                (2 if x['written'] else 1) for x in rows),
                '执行期间版本已有变化。')
    except (*ERRORS,sqlite3.Error):
        errors.append(dict(state))
    cost=dict(reader.cost,opening_bytes=opening_bytes,
              stored_bytes=opening_bytes+sum(x.get('bytes',0) for x in rows),
              stages=reader.by_stage,elapsed_us=(perf_counter_ns()-start)//1000)
    return dict(status='pending' if errors else 'checked',events=rows,pending=errors,
                candidates=len(heads) if heads is not None else None,cost=cost,**NO_AUTHORITY)


def ingest(folder,run,space,domain,read,*,experimental=False,bank='pilot'):
    """No scheduler. This opt-in import is the only combined entry point."""
    require(experimental is True and callable(read),'需要显式开启隔离的整理试验。')
    incoming=sync(folder,run,space,domain,bank=bank,defer=True,_trial_opening=True)
    with Workspace.open(run,semantic='off',read_only=False) as ws:
        result=organize(Book(ws,domain,bank),read,experimental=True,_synced=incoming['revision'])
    # Charge the existing reservation exactly once despite its earlier write.
    size=incoming['metrics'].pop('opening_bytes')
    result['cost']['opening_bytes']+=size
    result['cost']['stored_bytes']+=size
    return dict(sync=incoming,review=result)


def edit(book,chain,parent,idea,reason,*,experimental=False):
    """Manual wording change, not approval. It does not close an unseen batch."""
    require(experimental is True,'需要显式开启隔离的整理试验。')
    with book._access():
        book._project()
        stamp=[book.seq,book.version]
        previous=_history(book,chain)[-1]
        require(previous.get('managed') and previous['version']==parent and previous['proposal']
                and continuous(book,previous['revision'],previous['inputs']),'不可改写旧的或失权的观点。')
        mark=progress.last(book,previous)
        row={k:v for k,v in previous.items() if k not in ('version','envelope')}
        row.update(parent=parent,revision=book.seq,proposal=dict(row['proposal'],idea=_line(idea,360)),
                   reason=_line(reason,300),decision='manual',substantive=True,read_parent=True,
                   delta=dict(added=[],retired=[],kept=sorted(row['proof'])))
    return _save(book,stamp,previous,mark,dict(mark,signature=mark['inventory']),
                 'manual',row['inputs'],row=row)


def current(book,*,experimental=False):
    """Unapproved suggestions for review only. Never return the last survivor."""
    xp=Experiment(book,enabled=experimental)
    with book._access():
        book._project()
        heads=_heads(book)
        stamp=[book.seq,book.version,view_epoch(book)]
        paused=sum(mark['outcome']=='started' for mark in progress.openings(book).values())
    items=[]
    for head in heads:
        history=xp.history(head['chain'])
        if history.get('needs_review',True) or not history['items']:
            paused+=1
            continue
        latest=history['items'][-1]
        if latest['version']==head['version'] and latest['proposal']:
            items.append(dict(chain=head['chain'],version=head['version'],
                              proposal=latest['proposal'],reason=latest['reason'],
                              origins=latest['origins'],pending_review=True,**NO_AUTHORITY))
    with book._access():
        require(stamp==[book.seq,book.version,view_epoch(book)],'展示前版本变化。')
    return dict(status='suggestions',items=items,paused=paused,view_epoch=stamp[2],
                revision=stamp[0],**NO_AUTHORITY)
