"""Apply the active reasoning bank's disclosure policy at source and cache exits.

A plain workspace without a reasoning bank retains its original behaviour.
This is not an operating-system ACL or a global search across partitions.
"""
from __future__ import annotations

from contextlib import closing, contextmanager
from contextvars import ContextVar

from .common import IntegrityError, open_db
from .learning import sensitive_text
from .policy import validity
from .scope42 import generated, kind, partitions, whole

_current = ContextVar('vaks_book',default=None)


class Unavailable(IntegrityError):
    """The bank could not establish the current disclosure boundary."""


@contextmanager
def active(book):
    token=_current.set(book)
    try:
        yield
    finally:
        _current.reset(token)


@contextmanager
def _project(ws,domain):
    current=_current.get()
    if current and current.ws is ws and current.domain==domain:
        yield current
        return
    from .notebook import Book
    if not domain:
        yield None
        return
    b=Book(ws,domain,ws.banks.get(domain,'pilot'))
    if not b.path.is_file():
        yield None
        return
    try:
        with b._access():
            b._project()
            yield b
    except IntegrityError:
        raise Unavailable('本次查阅未能核实来源或登记版本。') from None


def _readable(b,h):
    n=b.snap.notes.get(h['doc_id'])
    if not n or validity(n)=='retracted' or generated(n) or sensitive_text(n.path):
        return False
    # Fresh receipts, surrounding text and titles all respect family withdrawal.
    if b.retracted and not b.permits_navigation([whole(n)]):
        return False
    return True


def validate(ws,packet):
    ws._current()
    with _project(ws,packet['domain']) as b:
        if b and not all(_readable(b,h) for h in packet['hits']):
            raise IntegrityError('旧依据不再允许查阅，请重新检索。')


def read_timeline(ws,args):
    """An archive's confirmed entry must not bypass a scoped withdrawal.

    Older workspaces without a reasoning bank retain their existing semantics.
    A managed archive can answer from a complete, readable set of anchors.
    Otherwise it must not reproduce the value, label, aliases or derived rows.
    """
    from .workspace import state
    from .constraints42 import Review
    from .changefeed import _can_show
    with _project(ws,args['domain']) as b:
        with state(ws.run,ws.snapshot) as (_,history):
            result=history.ask(**args)
        if not b:
            return result
        unavailable=dict(status='unavailable',answer='登记依据不可核对，请按当前读权重查。',
                         archive_only=True,fact_authority=False,hits=[],evidence=[],leads=[],value=None)
        rows=result['evidence']+result['leads']
        if result['stale_ids'] or result['unanchored_ids'] or any(not r.get('anchors') for r in rows):
            return unavailable
        refs=[a for r in rows for a in r['anchors']]
        if not refs:
            return unavailable if b.retracted else result
        groups=set()
        canonical_refs=[]
        for ref in refs:
            n=b.snap.notes.get(ref['doc_id'])
            if (not n or not _readable(b,ref) or not _can_show(b,n) or kind(n)!='original'
                    or not b.permits_navigation([ref])):
                return unavailable
            groups.add(tuple(sorted(partitions(n))))
            official=n.anchor(ref['start'],ref['end'])
            if any(ref.get(k)!=v for k,v in official.items()):
                return unavailable
            canonical_refs.append(dict(official,relative_path=n.path))
        refs=canonical_refs
        scope={k:result[k] for k in ('effective_on','known_on')}
        if len(groups)==1 and len(next(iter(groups)))==1:
            scope['project']=next(iter(groups))[0]
        review=Review(b,'按登记位置核对','fact',scope,640,{})
        review.complete(refs,'archive',inspect=True)
        if review.gaps or not all(review.can_read(r) for r in refs):
            return dict(unavailable,status='needs_source_check',answer='尚有原件未核，不能把旧登记当成当前结论。')
        return dict(result,fact_authority=False)


def filter_search(ws,out):
    with _project(ws,out['plan']['domain']) as b:
        if not b:
            return
        allowed=[h for h in out['hits'] if _readable(b,h)]
        if len(allowed)==len(out['hits']) and not b.retracted:
            return
        out['hits']=allowed
        # Opaque hints, paths, marks and diagnostics can themselves name a
        # removed source. Keep scalar counters only, not old free-form values.
        info=out['diagnostics']
        for k in list(info):
            if type(info[k]) not in (int,float,bool,type(None)):
                del info[k]
        info.update(memory=[],suggested_marks=[],memory_state='off')
        out.pop('reviewed',None)
        out['warnings']=['仅列本次允许查阅的原件，须另核适用性。']


def raw_boundary(run,snap):
    """Whole-store administrative dumps cannot preserve per-bank restrictions.

    Inspect only the supplied run. Unmanaged legacy exports are unchanged.
    A prior access cut, sign-off withdrawal, sync gap or deletion means use
    live, permission-checked evidence or view export instead of a raw dump.
    """
    from .notebook import _read
    from .learning import require
    versions={}
    message='本试验库有不可整包披露的记录，请按当前读权逐项查阅和导出。'
    for path in sorted(run.glob('reasoning42-*.sqlite')):
        require(not path.is_symlink() and path.is_file(),message)
        with closing(open_db(path,readonly=True)) as db:
            db.execute('BEGIN')
            row=db.execute('SELECT * FROM checkpoint').fetchone()
            require(row,message)
            cp=_read(row)
            require(cp.get('snapshot')==[snap.generation,snap.fingerprint],message)
            count=0
            for record in db.execute('SELECT * FROM events ORDER BY seq'):
                event=_read(record)
                count+=1
                require(record['seq']==count and not (event['op']=='withdraw' or event.get('removed')
                        or event.get('sync_gap')),message)
            require(count and count==cp.get('seq'),message)
            versions[path.name]=count
    if versions:
        require(not any(validity(n)=='retracted' or generated(n) for n in snap.notes.values()),message)
        from dataclasses import replace
        from .vault import properties,revision_text
        with closing(open_db(run/'catalog.sqlite',readonly=True)) as db:
            # A numerical edit is not a revocation. Inspect old headers too:
            # access can round-trip to an identical hash before a raw dump.
            for row in db.execute("""SELECT j.doc_id,j.action,j.content_hash,r.data,r.bytes
                    FROM journal j JOIN revision r USING(content_hash)
                    LEFT JOIN current_notes c ON c.doc_id=j.doc_id
                    WHERE j.action='removed' OR c.content_hash IS NULL
                       OR j.content_hash!=c.content_hash"""):
                current=snap.notes.get(row['doc_id'])
                require(current and row['action']!='removed',message)
                body=revision_text(row,historical=True)
                meta,front=properties(body)
                old=replace(current,meta=meta,lines=tuple(body.splitlines()),front_end=front)
                require(validity(old)!='retracted' and not generated(old),message)
    return versions
