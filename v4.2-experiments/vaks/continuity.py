"""Bind material premises across human-reviewed amendments.

A governing rule and proof that a particular case meets it are separate
inputs. Changing one never silently discharges the other.
"""
from __future__ import annotations

from .changefeed import _calendar
from .learning import clean, require, hash_text
from .policy import validity
from .workspace import params


def unchanged(a,b):
    return all(a.get(k)==b.get(k) for k in ('subject','topic','scope','statement',
                                           'exceptions','since','until'))


def prior_routes(node):
    guarded=set(node.get('guarded_roots',()))
    return [dict(rules=sorted(set(branch)&guarded),premises=sorted(set(branch)-guarded))
            for branch in node['branches'] if guarded.intersection(branch)]


def _successor(book,old,new):
    # Same semantics and an actual chain, not an unrelated assertion with
    # coincidentally matching prose. A changed intermediate claim breaks it.
    base=book.nodes[old]['decision']
    key=new
    while key and key!=old:
        d=book.nodes[key]['decision']
        if not unchanged(base,d):
            return False
        key=d.get('replaces')
    return key==old


def _change_map(book,node,decision,entry,guards,prior):
    supplied=decision.get('evidence_updates')
    if supplied is None:
        require('evidence_updates' not in decision,'依据重绑须明确列出')
        return {}
    require(prior and isinstance(supplied,list) and 1<=len(supplied)<=32,'仅有原证明的修订可重核配套依据')
    labels={'S'+str(i):leaf for i,leaf in enumerate(entry,1)}
    previous={key for path in prior for key in path['premises']}
    result={}
    for row in supplied:
        params(row,('prior','replacement','grounds'))
        old,new=row['prior'],row['replacement']
        clean(row['grounds'],600)
        require(isinstance(old,str) and old in previous and old not in result
                and isinstance(new,str) and new not in result.values() and new not in guards
                and any(new in branch for branch in decision['branches']),'配套依据编号重复、缺失或与裁定混用')
        if old in node['dependencies']:
            require(new in book.nodes and book.results[new]['valid'] and _successor(book,old,new)
                    and (new!=old or book.results[new]['roots']!=node['dependencies'][old]),
                    '上游须为同一判断的新有效证明，内容或范围改变不能只改绑定')
        else:
            require(new in labels and labels[new] not in node['sources']
                    and labels[new] not in {k for group in node['dependencies'].values() for k in group},
                    '须为配套依据另选新原句，不能借用旧的另一条依据')
            replacement=entry[labels[new]]
            original=book.leaves[old]
            require(replacement['ref']!=original['ref'],'原句未变，无需重绑')
            for label in guards:
                ref=entry[labels[label]]['ref']
                require(replacement['ref']['excerpt_sha256']!=ref['excerpt_sha256']
                        and replacement['family']!=entry[labels[label]]['family'],
                        '裁定或它的同源副本不能冒充配套证明')
        result[old]=new
    return result


def check_routes(book,node,decision,entry,qualified,inherited):
    """For each new branch check one intact old path, never a union of fragments."""
    prior=prior_routes(node)
    labels={'S'+str(i):leaf for i,leaf in enumerate(entry,1)}
    changes=_change_map(book,node,decision,entry,qualified|inherited,prior)
    used=set()
    def backed(key,branch,ids):
        if key in changes:
            return changes[key] in branch
        if key not in ids:
            return False
        if key in node['dependencies']:
            return book.results[key]['valid'] and book.results[key]['roots']==node['dependencies'][key]
        return True
    for branch in decision['branches']:
        ids={labels.get(label,label) for label in branch}
        current=qualified.intersection(branch)
        retained=inherited.intersection(branch)
        if not prior:
            require(current,'每条证明都须有对应事项的新裁定，旧版、转载和无关材料不能放行')
            continue
        possible=[]
        for route in prior:
            if not all(backed(key,branch,ids) for key in route['premises']):
                continue
            missing=set(route['rules'])-ids
            # One new ruling can replace one prior ruling. Where several were
            # necessary together, an additional condition may not disappear.
            if (current and len(missing)<=len(current)) or (retained and not missing):
                possible.append(route)
        require(possible,'每条证明须保留完整的配套依据，或逐项指向经重核的新依据，另核新裁定')
        for route in possible:
            used.update(set(route['premises'])&changes.keys())
    require(used==set(changes),'有未参与证明的重绑说明')


def notice_stamp(book,doc):
    note=book.snap.notes[doc]
    dates=_calendar(note)
    if not dates or not dates[0]:
        return None
    return dict(doc_id=doc,source=hash_text([note.sha,note.path]),day=dates[0])


def pending_start(book,node,view,decision):
    """A note-only approval may explicitly keep one new future notice pending.

    This permission cannot overcome a confirmed hold. New content, a new path,
    or a different effective day invalidates the receipt.
    """
    if not unchanged(node['decision'],decision):
        return None
    if not view['changes']:
        return node.get('pending_start')
    if len(view['changes'])!=1:
        return None
    change=view['changes'][0]
    doc=change['doc_id']
    if (change['op']!='added' or doc not in book.snap.notes
            or validity(book.snap.notes[doc])!='scheduled'
            or change['key'] not in decision.get('change_notes',{})):
        return None
    return notice_stamp(book,doc)
