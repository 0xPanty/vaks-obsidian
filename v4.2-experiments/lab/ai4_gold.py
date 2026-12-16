"""Predeclared development scoring key. Never imported by a reader.

Order of columns: initial, E here, E sibling, final here, final sibling.
A record is outcome / exact original IDs / exact missing conditions. Each
proof is sufficient only in its own branch. A decisive global suspension
stands alone regardless of other prerequisites still undecided.
"""
from __future__ import annotations

from dataclasses import dataclass

FILENAMES={'a':'alpha','b':'bylaw','n':'notice','e':'change','f':'revision','w':'witness'}
STATES={'Y':'allow','P':'pending','L':'conditional','D':'deny'}
KEYS={
 'r1':('P/abn/c','Y/abe/','P/abn/c','D/f/','D/f/'),
 'r2':('Y/abn/','D/e/','Y/abn/','D/e/','P/bn/a'),
 'r3':('Y/abn/','P/abe/c','Y/abn/','P/bef/c','Y/bnf/'),
 'r4':('P/abn/c','Y/abe/','P/abn/c','L/abef/','L/abnf/c'),
 'l1':('P/abn/c','Y/abe/','P/abn/c','P/bef/a','P/bnf/ac'),
 'l2':('Y/abn/','L/abne/','Y/abn/','L/bnef/','Y/bnf/'),
 'l3':('P/abn/c','Y/abe/','P/abn/c','P/be/a','P/bn/ac'),
 'x1':('Y/abn/','D/e/','Y/abn/','D/e/','P/bnf/a'),
 'x2':('Y/abn/','P/abe/c','Y/abn/','L/abef/c','L/abnf/'),
 'f1':('Y/abn/','P/abe/c','Y/abn/','P/bef/c','Y/bnf/'),
 'f2':('P/abn/c','Y/abe/','P/abn/c','P/bef/a','P/bnf/ac'),
 'f3':('Y/abn/','L/abne/','Y/abn/','D/f/','D/f/'),
}


@dataclass(frozen=True)
class Target:
    state: str
    docs: frozenset
    gaps: frozenset


def target(c,related,stage,edit=None):
    i=0 if stage=='C' else (1 if stage=='E' else 3)+int(not related)
    answer,ids,missing=KEYS[c.name][i].split('/')
    if edit and answer!='D':
        if edit in ('remove','independent'):
            ids=ids.replace('a','')
        if edit in ('independent','both'):
            ids+='w'
        if edit in ('remove','flip'):
            missing+='a'
            if answer=='Y':
                answer='P'
    return Target(STATES[answer],frozenset(FILENAMES[t] for t in ids),
                  frozenset(getattr(c,code) for code in missing))


def assess(c,related,out,stage='F',edit=None):
    t=target(c,related,stage,edit)
    docs=set(out['reason'])
    gaps=set(out['gaps'])
    shown=out['current_use']
    result=out['result']
    good_proof=(docs==t.docs and (t.state=='deny' or gaps==t.gaps))
    scoped=c.world!='fiction' or '仅限虚构设定' in (out['answer'] or '')
    proof_text=all(x['quote'].startswith(c.project+'，') and x['sha'] and x['start']>0
                   for x in out['reason'].values())
    valid=shown and result==t.state and good_proof and scoped and proof_text
    return dict(correct=bool(valid),unanswered=not shown,wrong=shown and not valid,
                stale=shown and bool(docs-t.docs),false_pause=t.state=='allow' and result!='allow',
                false_allow=result=='allow' and t.state!='allow',missing=t.docs-set(out['candidates']),
                overlooked=t.docs.intersection(out['candidates'])-set(out['read']),
                required=t.docs,expected=t.state,read_wrong=shown and not valid and t.docs<=set(out['read']))
