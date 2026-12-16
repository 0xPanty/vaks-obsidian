"""Apply explicit, time-bounded corrections to ordinary searches.

The ledger is authoritative only for its registered subject, field, domain, and
day. String matches propose a lookup. They cannot manufacture a ledger value.
"""
from __future__ import annotations
from collections import defaultdict
import re

from . import timeline
from .common import VAULT_TZ
from .language import norm, terms, SKIP_QUERY
from .date_scope import current_clause, parse_scope
from .planning import classify
from .positions import locate
from .policy import cues,validity,domains


def _positions(label,question):
    word=norm(label).strip()
    if len(word)<2:
        return []
    pattern=re.escape(word)
    if word.isascii():
        pattern=r"(?<![a-z0-9])"+pattern+r"(?![a-z0-9])"
    return [match.span(1) for match in re.finditer("(?=("+pattern+"))",question)]


def _labels(subjects,text):
    # Suppress only the shorter spans contained in a longer mention.
    spans={name:_positions(name,text) for name in subjects}
    all_spans=set(pos for group in spans.values() for pos in group)
    return [name for name,group in spans.items() if any(
            not any(x<=a and b<=y and (x,y)!=(a,b) for x,y in all_spans) for a,b in group)]


def _overlap(a,b):
    return (a["doc_id"]==b["doc_id"] and a["start"]<=b["end"] and b["start"]<=a["end"])


def _other_clause(question, line, stale):
    """Return a lead only if a separate clause has its own query match.

    This only decides navigation. The returned evidence is the unedited line,
    still barred for memory and pending for citation checks.
    """
    clauses = [s for s in re.split(r"[。!?！？；;,，]|[.]\s+", norm(line)) if s.strip()]
    if len(clauses) < 2:
        return False
    excluded = set()
    for row in stale:
        value, field = norm(row["value"]), norm(row["field"])
        old = [c for c in clauses if value in c or field in c]
        if not old:
            return False
        excluded.update(old)
        excluded.update(norm(n) for n in [row["subject"], *row["aliases"]])
    tokens = {t for t in terms(SKIP_QUERY.sub(" ",question)) if not t.startswith(":") and not t.isnumeric()}
    tokens -= {"要求","规定","是什","哪里","现在","目前","地点","安排","在哪","是否","需要","还有"}
    for s in excluded:
        tokens.difference_update(terms(s))
    return bool(tokens) and any(tokens.intersection(terms(c)) for c in clauses if c not in excluded)


def _name_claims(started,live):
    """Keep superseded names for disambiguation only, never as evidence for a value."""
    rows={r["id"]:r for r in started}
    claimed={r["id"] for r in live if timeline._primary(r)}
    stack=[r for r in live if r["id"] in claimed]
    while stack:
        for key in stack.pop()["supersedes"]:
            if key in rows and key not in claimed:
                claimed.add(key)
                stack.append(rows[key])
    return claimed


def _unreviewed_changes(answers,hits):
    """Surface explicit change cues in returned evidence. Do not infer a new value."""
    for answer in answers:
        if answer["status"]!="confirmed":
            continue
        alternatives=[]
        for hit in hits:
            if hit.get("review_status"):
                continue
            # Require subject and field on one line with a change cue.
            for line in hit["text"].splitlines():
                text=norm(line)
                if (re.search(r"更正|改为|改至|取消|撤回|撤销|变更|作废|延期|另行通知|supersed|withdrawn|revised",text)
                    and _positions(answer["subject"],text) and _positions(answer["field"],text)):
                    alternatives.append(hit["ref"])
                    break
        if alternatives:
            answer["check_also"]=alternatives
            for hit in hits:
                if hit["ref"] in answer["refs"]:
                    hit["check_related_change"]=True
            yield f'{answer["subject"]} · {answer["field"]} 另有变更线索（{"、".join(alternatives)}）。请先核对原件与日期，以下登记值可能已变化。'


class ReviewMap:
    """One projection per query. No write to notes, events or preferences."""
    def __init__(self,history,req):
        self.snap=history.snapshot
        self.scope=req.domain or self.snap.space
        self.mode=classify(req.question,req.mode)
        self.allowed=set(req.restrict_to)
        self.blocked=defaultdict(list)
        self.answers=[]
        self.held=0
        self.unlocated=set()
        self.block_keys=set()
        self.ambiguous=False
        self.ambiguous_name=False
        self.scope_notes=[]
        self.date_scope=None
        self.question=norm(req.question)
        self.mixed=defaultdict(list)
        self.strict=set()
        if self.mode=="quote" or req.mode=="history":
            return
        rows=list(history._rows("AND domain=?",(self.scope,)))
        if not rows:
            return
        now=timeline.datetime.now(VAULT_TZ)
        day=now.date().isoformat()
        effective=known=day
        direct=set()
        if req.mode in ("auto","current","requirements"):
            scope=parse_scope(req.question,day)
            # A date in a generic search never limits the corpus to the ledger.
            def mentions(text):
                return any(timeline._primary(r) and _positions(r["field"],text) and
                           any(_positions(n,text) for n in [r["subject"], *r["aliases"]])
                           for r in rows)
            if scope and mentions(self.question) and not current_clause(req.question,mentions):
                self.date_scope=scope
                if scope.warning:
                    self.scope_notes.append(scope.warning)
                    return
                effective,known=scope.effective_on,scope.known_on
                # Before the first registration only echo a literal, unambiguous
                # name and field the question already supplies. Never infer an alias.
                direct={(r["subject"],r["field"]) for r in rows if timeline._primary(r)
                        and r["subject"] in req.question and r["field"] in req.question}
        if self.mode=="history" and not self.date_scope:
            return
        visible=timeline._visible(rows,effective,known,now)
        started,heads,live=visible
        superseded={r["id"] for r in started}-{r["id"] for r in heads}
        active={r["id"] for r in live}
        # Restrict blocking to signed positions. An expired date in one section
        # does not invalidate the other sections of that document.
        # For dated lookups only the signed results are ever emitted. A later
        # duplicate must not invalidate the original or reveal a future alias.
        for row in (started if self.date_scope else rows):
            if not timeline._primary(row) or row["id"] in active:
                continue
            for anchor in row["anchors"]:
                stale=row if row["id"] in superseded and row["status"]=="confirmed" else None
                self._hold(anchor,stale)
        if self.mode not in ("current","requirements") and req.mode!="auto":
            return
        text=self.question
        # A single mention must not combine fields from different subjects.
        # Fold spelling for collision detection only. Exact names still bind facts.
        claims=_name_claims(started,live)
        owners=defaultdict(set)
        subjects=defaultdict(set)
        for item in started:
            if not timeline._primary(item):
                continue
            for label in [item["subject"],*item["aliases"]]:
                if _positions(label,text):
                    subjects[label].add(item["field"])
                    if item["id"] in claims:
                        owners[norm(label).strip()].add(item["subject"])
        if not subjects and len(direct)==1:
            name,field=next(iter(direct))
            subjects[name].add(field)
        # Retain full mentions before substrings, including nested names.
        labels=_labels(subjects,text)
        # Treat an immediate "full name (alias)" as a single mention, never a
        # second subject. Do not suppress an independent occurrence elsewhere.
        described=defaultdict(set)
        for label in labels:
            if label not in owners[norm(label).strip()]:
                continue
            for _,end in _positions(label,text):
                paren=re.match(r"\s*\(\s*([^()]+?)\s*\)",text[end:])
                if not paren:
                    continue
                alias=paren.group(1)
                names=owners.get(alias)
                if not names:
                    continue
                if label not in names:
                    self.scope_notes.append("括号内外的名称属于不同事项，请核对全名后分别查询。")
                    for item in live:
                        if item["subject"] in names or item["subject"]==label:
                            for anchor in item["anchors"]:
                                self._hold(anchor)
                    return
                described[alias].add((end+paren.start(1),end+paren.end(1)))
                other={item["field"] for item in live if item["subject"] in names}
                for field in _labels(other,text):
                    if field in subjects[label]:
                        continue
                    self.scope_notes.append(f"{label} · {field} 在本次范围内未登记，不能套用同简称的其他事项。")
                    for item in live:
                        if item["field"]==field and item["subject"] in names:
                            for anchor in item["anchors"]:
                                self._hold(anchor)
        groups=defaultdict(set)
        display={}
        for label in labels:
            key=norm(label).strip()
            if key in described and set(_positions(label,text))<=described[key]:
                continue
            if len(owners[key])>1:
                self.ambiguous_name=True
                groups[display.setdefault(key,label)].update(subjects[label])
            else:
                groups[label].update(subjects[label])
        matched=[(label,field) for label,fields in groups.items() for field in _labels(fields,text)]
        if len(matched)>4:
            self.ambiguous=True
            return
        for label,field in sorted(matched):
            field_rows=[r for r in rows if r["field"]==field]
            names=owners[norm(label).strip()]
            if len(names)>1:
                response=dict(subject=label,field=field,status="conflict",reason="ambiguous",
                    subjects=sorted(names),effective_on=effective,known_on=known,value=None,hits=[],omitted_anchors=0,
                    answer=f"{label} · {field} 对应多个对象，请用各自的完整名称查询。")
            else:
                response=history._answer(self.scope,label,field,timeline._visible(field_rows,effective,known,now),
                                         effective,known,day,{})
            if self.allowed and response["reason"]!="ambiguous" and (not response["hits"] or any(h["doc_id"] not in self.allowed for h in response["hits"])):
                continue
            if any(self.scope not in domains(self.snap.notes[h["doc_id"]],self.snap.space) for h in response["hits"]):
                continue
            if response["status"]!="confirmed":
                # A conflict or a withdrawal cannot be settled by a preference.
                for r in field_rows:
                    if r["subject"] in response["subjects"] and timeline._primary(r):
                        for a in r["anchors"]:
                            self._hold(a)
            self.answers.append(response)

    def _hold(self,a,stale=None):
        d=a["doc_id"]
        key=(d,a["source_sha256"],a["start"],a["end"])
        if stale is None:
            self.strict.add(key)
        elif a["start"]==a["end"]:
            self.mixed[key].append(stale)
        if key in self.block_keys:
            return
        self.block_keys.add(key)
        positions=locate(self.snap.notes.get(d),a)
        if not positions:
            self.unlocated.add(d)
        for x,y in positions:
            self.blocked[d].append(dict(doc_id=d,start=x,end=y,key=key))

    def _leads(self,note,hit):
        if self.date_scope or self.ambiguous_name or self.ambiguous:
            return
        blocked=self.blocked.get(note.doc_id,[])
        for line in sorted({b["start"] for b in blocked if b["key"] in self.mixed
                            and hit["start"]<=b["start"]<=hit["end"]}):
            keys={b["key"] for b in blocked if b["start"]<=line<=b["end"]}
            if keys & self.strict or not keys.issubset(self.mixed):
                continue
            stale=[r for key in keys for r in self.mixed[key]]
            if _other_clause(self.question,note.excerpt(line,line),stale):
                yield note.hit(line,line,doc_score=hit.get("doc_score",0),
                               review_status="pending",memory_ids=[],mixed_fields=sorted({r["field"] for r in stale}))

    def overlaps(self,a):
        return any(_overlap(a,b) for b in self.blocked.get(a["doc_id"],[]))

    def bounds(self,hit):
        return [[a["start"],a["end"]] for a in self.blocked.get(hit["doc_id"],[])]

    def memory(self,fb):
        if self.date_scope:
            # Preferences have no historical knowledge date.
            return None
        if not self.blocked:
            return fb
        parent=self
        class Eligible:
            def recall(self,*a,**kw):
                def allowed(positions):
                    if any(parent.overlaps(pos) for pos in positions):
                        parent.held+=1
                        return False
                    return True
                return fb.recall(*a,accept_record=allowed,**kw)
        return Eligible()

    def apply(self,out,engine):
        info=out["diagnostics"]
        info["withheld_marks"]=self.held
        info["unlocated_old_sources"]=len(self.unlocated)
        if self.unlocated:
            out["warnings"].append("部分旧依据已改写或找不到原段。请核对当前原文和登记，不能按旧行号认定现况。")
        if self.held:
            out["warnings"].append("旧标记涉及已替代、撤回、失效或有冲突的记录，本次不提高优先级。")
        out["warnings"].extend(dict.fromkeys(self.scope_notes))
        if self.ambiguous_name:
            out["warnings"].append("名称对应多个对象，请用各自的完整名称查询。")
        if self.ambiguous:
            out["warnings"].append("同时匹配多个登记事项，请分别查询对象和字段。")
        dated=self.date_scope and not self.date_scope.warning
        if dated:
            effective,known=self.date_scope.effective_on,self.date_scope.known_on
            info["date_scope"]=dict(effective_on=effective,known_on=known)
            out["notice"]=f"按适用日 {effective}、登记截至 {known} 查阅。只列该时点的登记依据，登记日由复核人填写。"
            if not self.answers or all(a["status"]=="unknown" for a in self.answers):
                out["warnings"].append("所查日期及范围内没有可核对的登记。请核对对象、字段或改查原文。")
        elif not self.blocked and not self.answers:
            return
        # No unreviewed hits can establish what was known by a historical cutoff.
        ordinary=[] if dated else out["hits"]
        from .evidence import ranges_outside
        def ids(hit):
            return [m["id"] for m in info["memory"] if any(
                    _overlap(hit,loc) for loc in m.get("locations",[]))]
        protected=defaultdict(list)
        for answer in self.answers:
            for h in answer["hits"]:
                protected[h["doc_id"]].append((h["start"],h["end"]))
        retained=[]
        clipped=0
        for h in ordinary:
            reserve=protected[h["doc_id"]]
            barred=self.bounds(h)
            if not reserve and not barred:
                retained.append(h)
                continue
            clipped+=int(self.overlaps(h))
            note=self.snap.verify(h)
            retained.extend(self._leads(note,h))
            for a,b in ranges_outside(h["start"],h["end"],[*reserve,*barred]):
                if note.excerpt(a,b).strip():
                    cut=note.hit(a,b,doc_score=h.get("doc_score",0))
                    cut["memory_ids"]=ids(cut)
                    retained.append(cut)
        info["withheld_spans"]=clipped

        output=[]
        structured=[]
        ranks={}
        counts=defaultdict(int)

        def emit(hit):
            doc=hit["doc_id"]
            shared=next((x for x in output if x["doc_id"]==doc and x["start"]==hit["start"]
                        and x["end"]==hit["end"] and x["excerpt_sha256"]==hit["excerpt_sha256"]
                        and x.get("review_status")==hit.get("review_status")),None)
            if shared:
                return shared["ref"]
            if doc not in ranks and len(ranks)>=5 or counts[doc]>=2 or any(_overlap(hit,k) for k in output):
                return None
            note=self.snap.verify(hit)
            rank=ranks.setdefault(doc,len(ranks)+1)
            counts[doc]+=1
            ref=f"S{len(output)+1}"
            new=dict(hit,rank=rank,ref=ref,source_space=self.snap.space,validity=validity(note),
                     flags=cues(hit["text"]),role_hint=engine.meta[doc].role)
            new["memory_ids"]=ids(hit)
            if engine.graph:
                new["location"]=engine.graph.location(doc,hit["start"])
            if self.bounds(hit):
                new["review_barriers"]=self.bounds(hit)
            if dated:
                # Keep paging from silently attaching later notes to a dated receipt.
                new["review_barriers"]=self.bounds(hit)+ranges_outside(
                    note.front_end+1,len(note.lines),[(hit["start"],hit["end"])])
            output.append(new)
            return ref

        for a in self.answers:
            refs=[]
            for source in a["hits"]:
                ref=emit(dict(source,review_status=a["status"]))
                if ref:
                    refs.append(ref)
            safe=dict((key,a[key]) for key in ("subject","field","status","reason","effective_on","known_on"))
            full=bool(refs) and len(refs)==len(a["hits"]) and not a["omitted_anchors"]
            if full:
                safe.update(value=a["value"],answer=a["answer"])
            elif a["status"] in ("unknown","pending","conflict","retracted"):
                safe.update(value=None,answer=a["answer"])
            else:
                safe.update(value=None,status="pending",answer="现有片段未展示完整依据，请按对象和字段再查登记记录。")
            structured.append(dict(safe,refs=refs,complete_sources=full))
        preferred={m["id"] for m in info["memory"] if m["kind"]=="prefer"}
        for h in sorted(retained,key=lambda z:not bool(preferred.intersection(z["memory_ids"]))):
            emit(h)
        mixed=[h for h in output if h.get("mixed_fields")]
        if mixed:
            for h in mixed:
                fields="、".join(h["mixed_fields"])
                out["warnings"].append(f'{h["ref"]} 同一行另有事项，但「{fields}」已被替代或撤回。整行仅供查找线索，不能作为现况依据。')
        elif clipped:
            out["warnings"].append("本次已略过涉及失效或待核记录的原文行，可用沿革模式核对。")
        if any(h.get("review_status")=="confirmed" and self.overlaps(h) for h in output):
            out["warnings"].append("同一段原文还包含已失效或存疑的登记。仅所列字段可按所查日期采用，其他内容请核对沿革。")
        out["warnings"].extend(_unreviewed_changes(structured,output))
        out["hits"]=output
        out["reviewed"]=structured
        if structured and not dated:
            out["notice"]="登记事项按当前适用日核对。历史问题请指定适用日和登记截止日。"
        for item in info["memory"]:
            item["in_results"]=any(item["id"] in h["memory_ids"] for h in output)
            if item["kind"]=="prefer":
                for name in ("coverage","excluded_coverage"):
                    from .evidence import ranges_outside
                    for span in item.get(name,[]):
                        lines=[(h["start"],h["end"]) for h in output if h["doc_id"]==span["doc_id"]]
                        gaps=ranges_outside(span["start"],span["end"],lines)
                        span.update(missing_lines=gaps,can_expand=bool(gaps and lines) and span["source"]=="intact",
                            can_retrieve=bool(gaps) and span["source"]=="intact",
                            shown="full" if not gaps else "none" if gaps==[[span["start"],span["end"]]] else "partial")
                item["complete_positions"]=sum(c["shown"]=="full" for key in ("coverage","excluded_coverage")
                                                for c in item.get(key,[]))
        remaining=sum(m.get("positions",0)-m.get("complete_positions",0) for m in info["memory"])
        out["warnings"]=[w for w in out["warnings"] if not w.startswith("这次返回的片段未能完整覆盖")]
        if remaining:
            out["warnings"].append(f"这次返回的片段未能完整覆盖 {remaining} 处旧位置。请展开核对。")

