"""Compact, opt-in checkpoints next to trial_views in the reasoning bank.

The sync journal remains the only event list. Missing work is derived from it.
Checkpoints contain opaque version/receipt IDs and dispositions, no raw source
copies. A checkpoint and the optional opinion revision share one transaction.
"""
from __future__ import annotations

import json

from .answer42 import neutral_issue
from .common import canonical,digest
from .constraints42 import Review
from .edition_history import complete_catalogue
from .learning import hash_text,require
from .scope42 import continuous,key,kind,outside_change,partitions,whole
from .trail42 import _original

_SCHEMA="""CREATE TABLE IF NOT EXISTS trial_checks(
    ordinal INTEGER PRIMARY KEY, chain TEXT NOT NULL, prior TEXT NOT NULL,
    data TEXT NOT NULL, sha TEXT NOT NULL UNIQUE, UNIQUE(chain,prior))"""


def available(b):
    return b.db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='trial_checks'").fetchone()


def epoch(b):
    if not available(b):
        return 0
    return b.db.execute('SELECT COALESCE(MAX(ordinal),0) FROM trial_checks').fetchone()[0]


def markers(b,chain):
    """Do not silently start again on an unreadable or non-contiguous cursor."""
    prior=''
    out=[]
    if not available(b):
        return out
    for r in b.db.execute('SELECT * FROM trial_checks WHERE chain=? ORDER BY ordinal',(chain,)):
        data=json.loads(r['data'])
        require(digest(r['data'])==r['sha'] and data['bank']==b.identity
                and data['chain']==chain and data['prior']==r['prior']==prior
                and 0<data['through']<=data['checked_at']<=b.seq
                and data['receipt']==hash_text(b.history[data['through']-1])
                and (not out or out[-1]['through']<=data['through']),
                '上一次复核回执不完整。')
        prior=r['sha']
        out.append(dict(data,id=prior))
    return out


def last(b,view):
    marks=markers(b,view['chain'])
    require(marks and marks[-1]['version']==view['version'],'复核与观点版本不一致。')
    return marks[-1]


def append(b,chain,previous,version,scan,outcome,checks,inputs):
    """Use the caller's transaction. A repeated previous cursor loses the CAS."""
    b.db.execute(_SCHEMA)
    marks=markers(b,chain)
    prior=previous['id'] if previous else ''
    require(prior==(marks[-1]['id'] if marks else ''),'已由另一复核接续。')
    through=scan['through']
    body=canonical(dict(bank=b.identity,chain=chain,version=version,prior=prior,
                        through=through,checked_at=b.seq,day=scan['day'],
                        receipt=hash_text(b.history[through-1]),members=scan['members'],
                        inventory=scan['signature'],outcome=outcome,checks=checks,
                        inputs=sorted(set(inputs))))
    b.db.execute('INSERT INTO trial_checks(chain,prior,data,sha) VALUES(?,?,?,?)',
                 (chain,prior,body,digest(body)))
    return len(body.encode())


def openings(b):
    """Only opt-in discovery attempts. An interrupted first pass has no view.

    Its tiny reservation lives beside the per-view checks. No document IDs or
    titles are stored. An old reservation cannot move to a more recent sync.
    """
    if not available(b):
        return {}
    attempts={}
    for row in b.db.execute("SELECT DISTINCT chain FROM trial_checks WHERE chain LIKE 'opening:%'"):
        marks=markers(b,row['chain'])
        first=marks[0]
        rev=first['through']
        require(row['chain']=='opening:'+str(rev) and
                [r['outcome'] for r in marks] in (['started'],['started','finished']) and
                all(r['through']==rev and r['version']==first['version'] for r in marks),
                '发现进度不连续。')
        attempts[rev]=marks[-1]
    return attempts


def candidates(b):
    """Only eligible changes on the live sync can seed first discovery."""
    event=b.history[-1]
    if event['op']!='sync' or event['version']!=b.version:
        return set()
    return {d for d in event['changed'] if (n:=b.snap.notes.get(d))
            and len(n.lines)>n.front_end and _original(b,whole(n))
            and kind(n)=='original' and len(partitions(n))==1}


def reserved(b):
    # Point lookup via UNIQUE(chain,prior), not a scan of previous syncs.
    return bool(markers(b,'opening:'+str(b.seq)))


def reserve_opening(b):
    """The current writer owns both the sync receipt and its optional intent."""
    return 0 if reserved(b) or not candidates(b) else opening(b)


def opening(b,prior=None):
    """Called under the bank write guard, including the final batch commit."""
    rev=b.seq
    event=b.history[-1]
    require(event['op']=='sync' and event['version']==b.version,'首次查找要求当前同步。')
    version=hash_text(event)
    scan=dict(through=rev,day=b.version[2][1],members={},signature=version)
    if prior:
        require(prior['outcome']=='started' and prior['through']==rev
                and prior['version']==version,'不能转移先前的发现进度。')
    return append(b,'opening:'+str(rev),prior,version,scan,'finished' if prior else 'started',(),())


def _next_sync(b,scope,after):
    for revision,e in enumerate(b.history[after:],after+1):
        if e['op']!='sync':
            continue
        require(not e.get('sync_gap'),'原件有断档。')
        for doc,(old,new) in e['change_hashes'].items():
            current=b.archive.original(doc,e['version'][0],new) if new else None
            if not outside_change(b,doc,old,e['previous_generation'],current,**scope):
                return revision
    return None


def inspect_next(b,scope,mark=None):
    """Choose the first unhandled batch, not the most recent successful batch.

    Before replaying a missed batch we check current access and restrict the
    reader to still-intact editions that had arrived then. Even on a quiet day
    a start or end date may change the effective set. Day alone is not a reason
    to rewrite a view.
    """
    require(complete_catalogue(b),'原件历史不连续。')
    slot=_next_sync(b,scope,mark['through']) if mark else None
    through=slot or b.seq
    now=b.version[2][1]
    day=b.history[through-1]['version'][2][1] if slot else now
    request=scope if day==now else dict(scope,effective_on=day,known_on=day)
    cost={}
    view=Review(b,neutral_issue(scope['project']),'fact',request,640,cost,at_sync=slot)
    require(not view.gaps and not view.pending,'存在未能完整取证的材料。')
    members={key(b,d):b.cp['files'][d] for d in view.refs}
    signature=hash_text([members,b.version[2][0]])
    changed={k for k in members.keys() | (mark['members'].keys() if mark else set())
             if not mark or members.get(k)!=mark['members'].get(k)}
    return dict(through=through,at_sync=slot,day=day,scope=request,members=members,
                signature=signature,cost=cost,changed=changed,
                due=bool(mark and (slot or signature!=mark['inventory'])))


def pending(b,view):
    mark=last(b,view)
    return (not continuous(b,view['revision'],view['inputs']) or
            bool(mark['inputs']) and not continuous(b,mark['checked_at'],mark['inputs']) or
            inspect_next(b,view['scope'],mark)['due'])
