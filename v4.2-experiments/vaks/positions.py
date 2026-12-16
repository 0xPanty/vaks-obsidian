"""Find literal excerpts after an edit. A match is never authority to reattach a claim."""
from __future__ import annotations
from .common import digest, IntegrityError


def locate(note,anchor,*,rescan=False):
    """Closed ranges within the original document only. Keep all duplicate matches."""
    if note is None or note.doc_id!=anchor["doc_id"]:
        return []
    if not rescan and note.sha==anchor["source_sha256"]:
        return [(anchor["start"],anchor["end"])]
    length=anchor["end"]-anchor["start"]+1
    lo=note.front_end+1
    hi=len(note.lines)-length+1
    if length<1 or hi<lo:
        return []
    if length*sum(len(line)+1 for line in note.lines)>80_000_000:
        return []  # refuse an unbounded rescan. A fresh citation is needed.
    result=[]
    for i in range(lo,hi+1):
        j=i+length-1
        if digest(note.excerpt(i,j))==anchor["excerpt_sha256"]:
            result.append((i,j))
    return result


def match_set(snapshot,positions):
    result=[]
    for a in positions:
        note=snapshot.notes.get(a["doc_id"])
        candidates=locate(note,a)
        if len(candidates)!=1:
            raise IntegrityError("旧段落已改写、找不到或出现多次。请重新搜索并核对，暂不迁移标记。")
        if not snapshot.current(note.doc_id):
            raise IntegrityError("原文又有变化，请同步后重试。")
        result.append(note.anchor(*candidates[0]))
    if len({(r["doc_id"],r["start"],r["end"]) for r in result})!=len(positions):
        raise IntegrityError("多处旧标记不能合并到同一处，请单独核对。")
    if list(positions)==result:
        raise IntegrityError("这些原文位置没有变化。")
    return result

def previous_context(run,snapshot,old):
    """Uniqueness must hold in both revisions. Never choose by first occurrence."""
    from contextlib import closing
    from .archive import _read_prior
    from .common import open_db
    from .vault import Note,properties
    prior={}
    result=[]
    with closing(open_db(run/"catalog.sqlite",readonly=True)) as db:
        for a in old["anchors"]:
            doc,sha=a["doc_id"],a["source_sha256"]
            if (doc,sha) not in prior:
                current=snapshot.notes[doc]
                if current.sha==sha:
                    previous=current
                else:
                    raw=_read_prior(db,doc,sha)
                    meta,end=properties(raw)
                    previous=Note(doc,"","",sha,tuple(raw.splitlines()),meta,"previous",front_end=end)
                prior[doc,sha]=previous
            note=prior[doc,sha]
            if locate(note,a,rescan=True)!=[(a["start"],a["end"])]:
                raise IntegrityError("原版本有重复文字，无法确认是哪一处。请查找新原文后另行标记。")
            i,j=max(note.front_end+1,a["start"]-3),min(len(note.lines),a["end"]+3)
            result.append(dict(start=i,end=j,text=note.excerpt(i,j)))
    return result
