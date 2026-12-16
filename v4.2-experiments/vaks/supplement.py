"""A separately metered, read-only second pass. Never overwrite the initial hits.

Marked evidence: direct missing positions, same query key, approved original scope.
Optional continuation: read whole lines after the initial excerpts. Never promote
a weak match to a registered fact. Both go through the ordinary receipt issuer.
"""
import re
from collections import defaultdict
from time import perf_counter

from .blocks import MAX_CHARS, inferred_role
from .common import canonical, digest, IntegrityError
from .evidence import ranges_outside
from .language import norm
from .planning import query_key
from .policy import cues, domains, validity

MAX_EXTRA = 3
# Navigation priorities only. A correction cue never changes the validity of a source.
CHANGE = re.compile(r"作废|撤回|更正|改为|取消|延期|变更|撤销|修订|取代|不再适用|"
                    r"\b(?:correct(?:ed|ion)|revis(?:ed|ion)|cancel\w*|postpon\w*|supersed\w*|retract\w*)\b")
EXCEPTION = re.compile(r"除外|但凡|但是|例外|除非|豁免|不适用|\b(?:except\w*|unless|exempt\w*)\b")


def _priority(note,a,b):
    text=norm(note.excerpt(a,b))
    return 0 if CHANGE.search(text) else 1 if EXCEPTION.search(text) else 2

def _position_report(out,snapshot):
    by_doc=defaultdict(list)
    for h in out["hits"]:
        by_doc[h["doc_id"]].append((h["start"],h["end"]))
    missing=0
    absent=0
    for mark in out["diagnostics"]["memory"]:
        if mark["kind"]!="prefer":
            continue
        mark["in_results"]=any(mark["id"] in h.get("memory_ids",()) for h in out["hits"])
        total=0
        for pos in mark["coverage"]+mark["excluded_coverage"]:
            d=pos["doc_id"]
            ranges=by_doc[d]
            a,b=pos["start"],pos["end"]
            gaps=ranges_outside(a,b,ranges)
            accessible=bool(gaps) and pos["source"]=="intact"
            pos.update(relative_path=snapshot.notes[d].path,missing_lines=gaps,
                       can_expand=accessible and bool(ranges),can_retrieve=accessible,
                       shown="full" if not gaps else "none" if gaps==[[a,b]] else "partial")
            missing+=bool(gaps)
            absent+=not bool(ranges)
            total+=not gaps
        mark["complete_positions"]=total
    out["warnings"]=[s for s in out["warnings"] if not s.startswith("这次返回的片段未能完整覆盖")]
    if missing:
        out["warnings"].append(f"这次返回的片段未能完整覆盖 {missing} 处旧位置。"
                               +("有整篇未展示，请翻批或按路径另查。" if absent else "请核对标出的缺失行。"))
    return missing


def _pieces(note,a,b):
    """Inclusive nonoverlapping whole lines. Leave oversized lines visibly missing."""
    while a<=b:
        if not note.lines[a-1].strip() or len(note.lines[a-1])>MAX_CHARS:
            a+=1
            continue
        end=a
        size=len(note.lines[a-1])
        while end<b and size+1+len(note.lines[end])<=MAX_CHARS:
            size+=1+len(note.lines[end])
            end+=1
        yield a,end
        a=end+1


def complete(out,engine,req,view,*,marked,related,cursor=None,cross=False,automatic=False):
    """Append to this receipt only. Excluded votes never trigger reads."""
    start=perf_counter()
    snapshot=engine.snapshot
    info=out["diagnostics"]
    hits=out["hits"]
    report=dict(initial=len(hits),initial_characters=sum(len(h["text"]) for h in hits),
                added=0,characters=0,limit=MAX_EXTRA,per_span=MAX_CHARS)
    info["supplement"]=report
    report["missing_before"]=_position_report(out,snapshot)
    seen=defaultdict(list)
    ranks={}
    for h in hits:
        d=h["doc_id"]
        seen[d].append((h["start"],h["end"]))
        ranks.setdefault(d,h.get("rank",len(ranks)+1))
    def valid(d):
        n=snapshot.notes.get(d)
        return bool(n and (not req.restrict_to or d in req.restrict_to)
                    and out["plan"]["domain"] in domains(n,snapshot.space)
                    and validity(n)=="no_explicit_exclusion" and inferred_role(n)!="draft"
                    and d not in view.unlocated and not view.blocked.get(d)
                    and snapshot.current(d))
    def append(d,a,b,kind,ids):
        note=snapshot.notes[d]
        if (report["added"]>=MAX_EXTRA or a<=note.front_end or
            any(a<=y and x<=b for x,y in seen[d]) or not valid(d)):
            return
        text=note.excerpt(a,b)
        if len(text)>MAX_CHARS or not text.strip():
            return
        rank=ranks.setdefault(d,len(ranks)+1)
        h=note.hit(a,b,source_space=snapshot.space,role_hint=inferred_role(note),
                   flags=cues(text),validity=validity(note),memory_ids=ids,
                   rank=rank,ref=f"S{len(hits)+1}",supplement=kind)
        snapshot.verify(h)
        if engine.graph:
            h["location"]=engine.graph.location(d,a)
        hits.append(h)
        seen[d].append((a,b))
        report["added"]+=1
        report["characters"]+=len(text)

    unsafe=(view.date_scope or view.ambiguous or view.ambiguous_name or view.scope_notes
            or view.answers or info.get("changed_files") or info.get("withheld_marks"))
    # Rebuild the allowed positions on every page. A cursor never supplies a path,
    # offset or an authority to read. An edit, revocation or scope change invalidates it.
    if not unsafe and marked and info["memory"]:
        queued=defaultdict(list)
        pending=[]
        positions=[(pos["doc_id"],pos["start"],pos["end"],m["id"])
                   for m in info["memory"] if m["kind"]=="prefer"
                   for pos in m["coverage"] if pos["can_retrieve"]]
        for d,left,right,mid in sorted(positions):
            if not valid(d):
                continue
            note=snapshot.notes[d]
            for a,b in ranges_outside(left,right,seen[d]+queued[d]):
                for x,y in _pieces(note,a,b):
                    pending.append((_priority(note,x,y),d,x,y,mid))
                    queued[d].append((x,y))
        pending.sort()
        if pending:
            key=digest(canonical([snapshot.fingerprint,req.question,query_key(req),req.mode,
                    out["mode"],out["plan"]["domain"],out.get("ledger"),pending,
                    [(m["id"],m["revision"]) for m in info["memory"]],dict(seen)]))
            pages=[digest(f"{key}/{i}") for i in range(0,len(pending),MAX_EXTRA)]
            if cursor is not None and cursor not in pages:
                raise IntegrityError("标记或查询范围有变化，请重新查找。")
            idx=pages.index(cursor) if cursor else 0
            report.update(page=idx+1,pages=len(pages),
                          previous_page=pages[idx-1] if idx else None,
                          next_page=pages[idx+1] if idx+1<len(pages) else None)
            for _,d,a,b,mid in pending[idx*MAX_EXTRA:(idx+1)*MAX_EXTRA]:
                n=len(hits)
                append(d,a,b,"marked",[mid])
                if len(hits)==n:
                    raise IntegrityError("标记原文有变化，请重新查找。")
    if cursor is not None and "page" not in report:
        raise IntegrityError("当前没有可续读的标记，请重新查找。")
    if cross and not unsafe and not (info["memory"] or info.get("suggested_marks") or
            view.blocked or view.unlocated or out.get("reviewed")) and hits and out["mode"]!="history":
        from .cross import additional
        pointers=additional(engine,req,out,valid,seen)
        used=[]
        for d,a,b,kind,ref in pointers:
            before=len(hits)
            append(d,a,b,kind,[])
            if len(hits)>before:
                if ref:
                    hits[-1]["linked_from"]=ref
                used.append(hits[-1]["ref"])
            if report["added"]>=MAX_EXTRA:
                break
        info["cross_sources"]=dict(automatic=automatic,added=used)
        if used:
            out["warnings"].append("已另查其他文件。核对对象、版本和限制后再引用，不能据此断言没有其他例外。")
    elif cross:
        info["cross_skipped"]=True
    if not unsafe and related and not cross and not info["memory"] and hits and out["mode"]!="history":
        def continuation():
            for hit in hits[:report["initial"]]:
                d=hit["doc_id"]
                if not valid(d):
                    continue
                lines=snapshot.notes[d].lines
                a=hit["end"]+1
                while a<=len(lines) and not lines[a-1].strip():
                    a+=1
                end=min([x-1 for x,y in seen[d] if y>=a]+[len(lines)])
                if end<a or len(lines[a-1])>MAX_CHARS:
                    continue
                pair=next(_pieces(snapshot.notes[d],a,end),None)
                if pair:
                    yield d,*pair
        for d,a,b in continuation():
            append(d,a,b,"continuation",[])
            if report["added"]>=MAX_EXTRA:
                break
    report["missing_after"]=_position_report(out,snapshot)
    report["elapsed_ms"]=round((perf_counter()-start)*1000,3)
    if report["added"]:
        out["warnings"].append(f"首批之外另读了 {report['added']} 段、{report['characters']} 字。"
                               "补读仅是线索，不表示已确认。")

