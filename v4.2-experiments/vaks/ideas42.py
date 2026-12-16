"""Opt-in review notebook. No operation in ai3.run reads a saved opinion.

Version table in the isolated reasoning database. No duplicate sync log, source
bodies, reader packets, prompts, approvals or external cache. Documents remain
in the existing catalogue and are reopened only through the live access check.
"""
from __future__ import annotations

from copy import deepcopy
from contextlib import closing, contextmanager
from dataclasses import asdict
import json
import sqlite3

from .answer42 import lookup, neutral_issue
from .batch42 import ERRORS
from .changefeed import _can_show
from .common import canonical, digest, open_db
from .constraints42 import Review
from .edition_history import complete_catalogue
from .initiative42 import NO_AUTHORITY, _hint, _line
from .inspection42 import value_text,world_label
from .learning import hash_text, require, sensitive_text
from .scope42 import continuous, key, kind
from .trail42 import _valid, remember

_SCHEMA = """CREATE TABLE IF NOT EXISTS trial_views (
    ordinal INTEGER PRIMARY KEY, chain TEXT NOT NULL, version TEXT NOT NULL UNIQUE,
    data TEXT NOT NULL, sha TEXT NOT NULL)"""
PAUSED = dict(status='unavailable', **NO_AUTHORITY)


def _history(book, chain):
    if not book.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='trial_views'").fetchone():
        return []
    rows=[]
    for row in book.db.execute('SELECT * FROM trial_views WHERE chain=? ORDER BY ordinal',(chain,)):
        require(digest(row['data'])==row['sha'],'版本记录的摘要不匹配。')
        data=json.loads(row['data'])
        require(data['chain']==chain and data['bank']==book.identity
                and hash_text(data)==row['version']
                and data['parent']==(rows[-1]['version'] if rows else None),
                '版本关系不完整。')
        rows.append(dict(data,version=row['version']))
    return rows


def view_epoch(book):
    from .progress42 import epoch
    if not book.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='trial_views'").fetchone():
        return epoch(book)
    return book.db.execute('SELECT COALESCE(MAX(ordinal),0) FROM trial_views').fetchone()[0]+epoch(book)


def _signature(book, scope, question, cost):
    # Material changes outside the proof DAG count, including still-unmatched
    # cancellations. A change to an explicitly different project does not.
    view=Review(book,question,'fact',scope,640,cost)
    return hash_text([sorted((key(book,d),book.cp['files'][d]) for d in view.refs),
                      sorted(view.gaps),sorted(view.pending),asdict(view.scope),book.version[2][0]])


def _pointer(book, ref, quote, role, *, interpretation=None):
    note=book.snap.verify(ref)
    text=note.excerpt(ref['start'],ref['end'])
    index=text.find(quote)
    require(quote and index>=0 and index==text.rfind(quote),'观点引文不能唯一定位。')
    pointer=dict(source=key(book,note.doc_id), sha=note.sha, start=ref['start'], end=ref['end'],
                 offset=index,length=len(quote),quote_hash=digest(quote),role=role)
    if interpretation:
        # A meaning fingerprint distinguishes two readings of one sentence
        # without keeping a second copy of the old clause or a reader's reply.
        pointer['meaning']=hash_text(interpretation)
    return pointer


def _restore(book, item, generation, docs):
    doc=docs[item['source']]
    note=book.archive.prior(doc,generation)
    require(note and note.sha==item['sha'] and _can_show(book,note)
            and kind(note)!='derived','历史来源无权查看。')
    ref=dict(note.anchor(item['start'],item['end']),relative_path=note.path)
    require(book.permits_navigation([ref],original=note),'历史原文已撤回。')
    raw=note.excerpt(item['start'],item['end'])
    quote=raw[item['offset']:item['offset']+item['length']]
    require(digest(quote)==item['quote_hash'] and not sensitive_text(quote),'历史引文已变化。')
    return dict(anchor=ref, quote=quote, role=item['role'])


def _changes(previous, proof):
    old=previous['proof'] if previous else {}
    by_value=lambda rows:{hash_text(r):tag for tag,r in rows.items()}
    a,b=by_value(old),by_value(proof)
    return dict(added=sorted(b[k] for k in b.keys()-a.keys()),
                retired=sorted(a[k] for k in a.keys()-b.keys()),
                kept=sorted(b[k] for k in b.keys()&a.keys()))


def _start(book, report, index):
    require(_valid(report) and type(index) is int and index>=0 and report.get('inputs')
            and report['status']=='complete' and report['mode']=='open','需要本次主动发现回执。')
    item=report['findings'][index]
    require(item['kind'] in ('proposal','transfer'),'需要待核观点。')
    row=item['review']
    require(_valid(row) and row['status']=='pending_review' and
            all(row[k] is False for k in NO_AUTHORITY),'不能登记已授权事实。')
    source={t:_pointer(book,ref,item['uses'][t]['quote'],item['uses'][t]['role'])
            for t,ref in row['evidence'].items()}
    idea={k:_line(row[k],360) for k in ('idea','scope','risk','check')}
    idea['basis']={t:_line(row['basis'][t],240) for t in source}
    # Identical pins with opposite interpretations are distinct proposals.
    ident=hash_text(['view/1',book.identity,source,idea['idea'],idea['scope']])
    return ident,idea,source


def _record(b, result, scope, chain, prev, start, origins, deps, signature):
    """One proof fingerprint and one exposure record for both review modes."""
    parent=prev['version'] if prev else None
    plan=result['inspection']
    def pointer(t):
        item=plan['checks'][t]
        meaning=[item.get('key'),sorted(item.get('needs',[])),item.get('value'),
                 sorted(key(b,result['anchors'][u]['doc_id']) for u in item.get('replaces',[]))]
        if item['role']=='value':
            meaning.append(plan.get('context_hash'))
        return _pointer(b,result['anchors'][t],item['quote'],item['role'],interpretation=meaning)
    proof={t:pointer(t) for t in plan['active']}
    counters={t:pointer(t) for t,v in plan['checks'].items()
              if t not in proof and t not in plan['superseded'] and
              v['role'] in ('failed','missing','limit','withdraw','unknown')}
    deps.update(result['inputs'])
    require(continuous(b,b.seq,deps),'实际阅读来源已不可见。')
    delta=_changes(prev,proof)
    # Passage identity and support roles matter. A paraphrase of
    # the same explanation does not create a second notification.
    meaning=hash_text([scope,plan['result'],sorted(plan['gaps']),
                       sorted((r['source'],r['role'],r['quote_hash'],r['meaning'])
                              for r in proof.values())])
    change=not prev or meaning!=prev['meaning']
    row=dict(bank=b.identity,chain=chain,parent=parent,scope=scope,
             generation=b.version[0], revision=b.seq, inventory=signature,
             inputs=sorted(deps),proposal=start,origins=origins,proof=proof,
             conclusion=result['draft']['answer'],result=plan['result'],gaps=plan['gaps'],
             families=plan['source_families'],branches=plan['branches'],
             supports=plan.get('supports',[]),counterexamples=counters,
             meaning=meaning,delta=delta,substantive=change)
    if plan['result']=='value':
        # Keep the signed positions, not a second copy of the quoted table.
        # This also tracks context beyond the reader's short numeric quote.
        refs=result['anchors']
        first=next(t for t in plan['active'] if plan['checks'][t]['role']=='value')
        tags=sorted((t for t,r in refs.items() if r['doc_id']==refs[first]['doc_id']
                     and t not in plan['superseded']),key=lambda t:refs[t]['start'])
        windows=[_pointer(b,refs[t],result['materials'][t]['text'],'context') for t in tags]
        row.update(conclusion=None,windows=windows,context_hash=plan['context_hash'])
    return row


@contextmanager
def _write(book, stamp):
    """Take the short catalogue reservation only after the reader has left."""
    require(not book.ws.read_only,'只读会话。')
    with closing(open_db(book.ws.run/'catalog.sqlite')) as catalogue:
        catalogue.execute('BEGIN IMMEDIATE')
        with book._access(write=True):
            book._project()
            require([book.seq,book.version]==stamp,'写入前来源、权限或日期已变化。')
            yield


def _append(book, row):
    require(continuous(book,row['revision'],row['inputs']),'写入前来源或权限已变化。')
    versions=_history(book,row['chain'])
    require((versions[-1]['version'] if versions else None)==row['parent'],'父版本已前进。')
    book.db.execute(_SCHEMA)
    data=canonical(row)
    version=hash_text(row)
    book.db.execute('INSERT INTO trial_views(chain,version,data,sha) VALUES(?,?,?,?)',
                    (row['chain'],version,data,digest(data)))
    return version,len(data.encode())


class Experiment:
    """Explicit prepare + compare-and-append. Nothing is written by preparing."""
    def __init__(self,book,*,enabled=False):
        require(enabled is True,'试验观点默认关闭。')
        self.book=book
        self._pending={}

    def prepare(self, reader, *, project=None, report=None, index=0, chain=None,
                parent=None, world='real', force=False):
        """Always recompute on originals. No previous answer enters a reader.

        The neutral question is formed from the host's project identifier.
        No future user question, scoring table or model-proposed premise is used.
        """
        b=self.book
        try:
            require(callable(reader) and type(force) is bool,'需要独立原文核读。')
            report=deepcopy(report)
            if chain is None:
                require(parent is None and report and remember(b,report),'需要可复查的新发现。')
            else:
                require(parent and report is None and project is None,'需要指定现有分支和父版本。')
            with b._access():
                b._project()
                require(complete_catalogue(b),'原件历史不完整。')
                stamp=[b.seq,b.version]
                start=None
                origins={}
                if chain is None:
                    require(report['revision']==b.seq and continuous(b,b.seq,report['inputs']),
                            '主动发现已过期。')
                    chain,start,origins=_start(b,report,index)
                    project=_line(project,96)
                    refs=report['findings'][index]['review']['evidence'].values()
                    require(any(b.snap.notes[r['doc_id']].meta.get('project') in (None,project)
                                for r in refs),'登记的领域与发现来源不符。')
                    scope=dict(project=project,world=world)
                    deps=set(report['inputs'])
                else:
                    scope=None
                    deps=set()
                history=_history(b,chain)
                prev=history[-1] if history else None
                require(not prev or not (prev.get('managed') or prev.get('ai5')),
                        '连续修订只能由整理入口接续。')
                if parent:
                    require(prev and parent==prev['version'] and continuous(b,prev['revision'],prev['inputs']),
                            '父版本已变化或不可见。')
                    scope=prev['scope']
                    # Only the chain identity and host-supplied scope are
                    # reused. The prior prose is never passed to the reader.
                question=neutral_issue(scope['project'])
                scan={}
                signature=_signature(b,scope,question,scan)
                if prev and signature==prev['inventory'] and not force:
                    require(continuous(b,prev['revision'],prev['inputs']),'不可恢复旧版本。')
                    return dict(status='unchanged',chain=chain,version=prev['version'],
                                cost=dict(scan,calls=0,input_bytes=0,output_bytes=0),**NO_AUTHORITY)
                require(bool(prev)==bool(parent),'新发现与已登记分支重复，请核对父版本。')
            # No SQLite transaction is held during reading.
            result=lookup(b,question,decide=reader,scope=scope,inspect=True,limit=8,chars=640)
            cost=dict(result['cost'],refresh_scan=scan)
            if result['status']!='unverified' or 'inspection' not in result:
                return dict(PAUSED,cost=cost)
            with b._access():
                b._project()
                require(stamp==[b.seq,b.version] and result['revision']==b.seq,'原件已变化。')
                row=_record(b,result,scope,chain,prev,start,origins,deps,signature)
                change=row['substantive']
                if prev and prev['inventory']==signature and not change:
                    return dict(status='unchanged',chain=chain,version=prev['version'],cost=cost,**NO_AUTHORITY)
                ticket=hash_text([stamp,row])
            b.confirm(stamp)
            self._pending={ticket:(stamp,row)}
            return dict(status='prepared',ticket=ticket,chain=chain,cost=cost,**NO_AUTHORITY)
        except (*ERRORS,sqlite3.Error):
            return PAUSED.copy()

    def commit(self,ticket):
        """CAS on the actual parent and source epoch, including an ACL round trip."""
        b=self.book
        try:
            stamp,row=self._pending.pop(ticket)
            require(not b.ws.read_only and hash_text([stamp,row])==ticket,'只读会话或凭据失效。')
            with _write(b,stamp):
                version,size=_append(b,row)
            return dict(status='saved',chain=row['chain'],version=version,
                        changed=row['substantive'], bytes=size, **NO_AUTHORITY)
        except (*ERRORS,sqlite3.Error):
            return PAUSED.copy()

    def history(self,chain):
        """Show only currently readable versions, with historical anchors."""
        b=self.book
        try:
            with b._access():
                b._project()
                require(complete_catalogue(b),'原件历史不完整。')
                stamp=[b.seq,b.version]
                records=_history(b,chain)
                require(not any(r.get('ai5') for r in records),'此版本须按原授权用途检查。')
                epoch=view_epoch(b)
                docs={key(b,d):d for d in b.cp['files']}
                items=[]
                for row in records:
                    if not continuous(b,row['revision'],row['inputs']):
                        continue
                    def unpack(field):
                        return {t:_restore(b,r,row['generation'],docs) for t,r in row[field].items()}
                    view={k:row[k] for k in ('version','parent','scope','revision','proposal','result',
                                              'conclusion','gaps','families','branches','delta','substantive')}
                    if row['result']=='value' and row.get('windows'):
                        spans=[_restore(b,w,row['generation'],docs) for w in row['windows']]
                        n=b.archive.prior(spans[0]['anchor']['doc_id'],row['generation'])
                        title=_hint(n)
                        context=value_text(title,(item['quote'] for item in spans))
                        require(title is not None and hash_text(context)==row['context_hash'],
                                '数值的限定范围无法原样核回。')
                        view['conclusion']=world_label('本轮原文记录为「'+context+'」',row['scope']['world'])
                        view['context_anchors']=[item['anchor'] for item in spans]
                    view.update(proof=unpack('proof'),origins=unpack('origins'),
                                supports=row.get('supports',[]),
                                counterexamples=unpack('counterexamples') if 'counterexamples' in row else {},
                                inputs_read=len(row['inputs']),historical_only=True, **NO_AUTHORITY)
                    if row.get('managed'):
                        view.update(reason=row['reason'],decision=row['decision'],checked_batch=row['through'],
                                    read_parent=row.get('read_parent',False),
                                    uses={t:v['role'] for t,v in row['origins'].items()},
                                    source_day=row['day'],managed=True)
                    if row['parent'] and (not items or items[-1]['version']!=row['parent']):
                        view.update(parent=None,delta={},earlier_view_unavailable=True)
                    items.append(view)
                stale=True
                scan={}
                if items and items[-1]['version']==records[-1]['version']:
                    scope=records[-1]['scope']
                    question=neutral_issue(scope['project'])
                    if records[-1].get('managed'):
                        from .progress42 import pending
                        # The version is historical even if a later batch
                        # cannot be recovered. Never promote an old survivor.
                        try:
                            stale=pending(b,records[-1])
                        except ERRORS:
                            stale=True
                    else:
                        stale=_signature(b,scope,question,scan)!=records[-1]['inventory']
            with b._access():
                require(stamp==[b.seq,b.version] and epoch==view_epoch(b),'显示前资料或版本已变化。')
            return dict(status='history',items=items,omitted=len(records)-len(items),cost=scan,
                        needs_review=stale,revision=stamp[0],view_epoch=epoch,**NO_AUTHORITY)
        except (*ERRORS,sqlite3.Error):
            return dict(PAUSED,items=[])

    def export(self,chain):
        """Permission-checked on demand, never a reusable export token."""
        return canonical(self.history(chain))
