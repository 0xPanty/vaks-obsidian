"""Bind each claim to the material actually delivered in this session.

These checks reject stale and fabricated coordinates, not unsound reasoning.
A pass is explicitly a provenance check, never a certificate of truth.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date
import math
import re
import secrets
import time
from collections import OrderedDict
from threading import RLock

from .cellproof import markup_risks, table_proof
from .media_proof import transcript_proof
from .intake import _CUES
from .common import IntegrityError, digest, canonical
from .policy import domains
from .vault import Snapshot
from .blocks import inferred_role
from .policy import cues, validity, UNUSABLE, LEADS
from .language import norm, query_terms, terms


def ranges_outside(start:int,end:int,visible):
    """Subtract a union of inclusive ranges. Exact gaps, including internal lines."""
    if not (type(start) is type(end) is int and 1<=start<=end):
        raise IntegrityError("invalid requested bounds")
    gaps=[]
    cursor=start
    for a,b in sorted(tuple(x) for x in visible):
        if b<cursor:
            continue
        if a>end:
            break
        if a>cursor:
            gaps.append([cursor,min(end,a-1)])
        cursor=max(cursor,b+1)
        if cursor>end:
            return gaps
    if cursor<=end:
        gaps.append([cursor,end])
    return gaps


def coverage(snapshot:Snapshot, anchors, hits):
    """Source condition and answer-window completeness are independent facts."""
    report=[]
    for anchor in anchors:
        key=anchor["doc_id"]
        source=snapshot.notes.get(key)
        if source is None:
            state="missing"
        elif source.sha!=anchor["source_sha256"] or not snapshot.current(key):
            state="changed"
        else:
            try:
                snapshot.verify(anchor,reread=False)
                state="intact"
            except IntegrityError:
                state="invalid"
        ranges=[]
        if state=="intact":
            for h in hits:
                if h["doc_id"]==key and h["source_sha256"]==anchor["source_sha256"]:
                    snapshot.verify(h,reread=False)
                    ranges.append((h['start'],h['end']))
        gaps=ranges_outside(anchor["start"],anchor["end"],ranges)
        missing=sum(y-x+1 for x,y in gaps)
        state2="full" if not gaps else "none" if missing==anchor["end"]-anchor["start"]+1 else "partial"
        report.append(dict(doc_id=key,start=anchor["start"],end=anchor["end"],source=state,
                           shown=state2,missing_lines=gaps,
                           can_expand=state=="intact" and bool(gaps) and bool(ranges),
                           can_retrieve=state=="intact" and bool(gaps)))
    return report


_NUMERIC=re.compile(
    r"(?<!\d)(?P<sign>[+\-−]?)(?P<num>(?:\d{1,3}(?:,\d{3})+(?!\d)|\d+)(?:\.\d+)?)"
    r"(?:[ \t]*)(?P<unit>[%‰]|万亿|亿|万|千|million\b|billion\b|thousand\b)?"
)


def numeric_literals(text):
    """Surface-form check only. Never infer a conversion or a sign from a range."""
    result=set()
    for match in _NUMERIC.finditer(norm(text)):
        digits=match['num'].replace(",","")
        sign=match['sign'].replace("−","-")
        result.add(sign+digits+(match['unit'] or ""))
    return result


def _scalar(s):
    return " ".join(norm(s).split())


def support_map(facets, hits):
    """Find leads per requested item. No semantic pass/fail is inferred from proximity."""
    corpus=[set(terms(h['text'])) for h in hits]
    rows=[]
    for i,f in enumerate(facets,1):
        weights=query_terms(f,expand=False)
        keys=[k for k in weights if not k.startswith(":")]
        if not keys:
            keys=list(weights)
        mass=max(.001,sum(weights[k] for k in keys))
        ranked=[]
        for h,tokens in zip(hits,corpus):
            score=sum(weights[k] for k in keys if k in tokens)/mass
            if score>0:
                ranked.append((h['ref'],score))
        ranked.sort(key=lambda x:-x[1])
        rows.append({"item":i,"request":f,"candidate_refs":[k for k,v in ranked[:3]],
                     "status":"review" if ranked else "no_lexical_lead"})
    return rows


@dataclass(frozen=True)
class Packet:
    id: str
    digest: str
    created: float
    payload: str
    def unpack(self):
        import json
        if digest(self.payload)!=self.digest:
            raise IntegrityError("session evidence altered")
        return json.loads(self.payload)


def _registration(row,a,b):
    """Bind a status to the complete originally reviewed interval, not its neighbours."""
    origin=row.get("review_origin")
    status=row.get("origin_status") or row.get("review_status")
    if not origin and status:
        origin=[row["start"],row["end"]]
    if not origin or not status or b<origin[0] or a>origin[1]:
        return dict(review_status=None,check_related_change=False)
    return dict(review_status=status if [a,b]==origin else None,
                origin_status=status,review_origin=origin,
                check_related_change=row.get("check_related_change",False))


class EvidenceDesk:
    """Short-lived local cache. Consumers cannot replace citations by sending text."""
    def __init__(self, snapshot: Snapshot, capacity=96, ttl=2700, clock=time.monotonic, *, validate=None):
        if not 1<=capacity<=4096 or ttl<=0:
            raise ValueError("invalid packet capacity or lifetime")
        self.snapshot=snapshot
        self.ttl=ttl
        self.capacity=capacity
        self.clock=clock
        self.validate=validate
        self._issued=OrderedDict()
        self.lock=RLock()

    def issue(self, question:str, result:dict, *, method="vaks") -> dict:
        if result["snapshot"]!=self.snapshot.fingerprint or result["space"]!=self.snapshot.space:
            raise IntegrityError("mismatched evidence collection")
        hits=result["hits"]
        seen=set()
        media_cache={}
        for h in hits:
            if not isinstance(h.get("ref"),str) or not h["ref"] or h["ref"] in seen:
                raise IntegrityError("each source requires a unique identifier")
            seen.add(h["ref"])
            note=self.snapshot.verify(h)
            if h["start"]<=note.front_end:
                raise IntegrityError("metadata is not body evidence")
            if result["plan"]["domain"] not in domains(note,self.snapshot.space):
                raise IntegrityError("citation outside requested domain")
            proof=transcript_proof(self.snapshot.root,note,h["start"],h["end"],media_cache,
                                   inferred_role(note)=="transcript" or "transcription" in cues(h["text"]))
            if proof:
                h.update(proof)
                warnings=result.setdefault("warnings",[])
                warnings.extend(w for w in proof["transcript_warnings"] if w not in warnings)
        packet=dict(question=question,method=method,ledger=result.get("ledger"),repair=result.get("repair"),
                    suggested_marks=result.get("diagnostics",{}).get("suggested_marks",[]),query_key=result.get("query_key",""),mode=result["mode"],space=self.snapshot.space,
                    snapshot=self.snapshot.fingerprint,hits=hits,domain=result["plan"]["domain"],
                    requested_mode=result.get("requested_mode","auto"),
                    scope_warning=result.get("scope_warning",""),
                    checklist=support_map(result["plan"]["checklist"],hits))
        payload=canonical(packet)
        if self.validate:
            self.validate(packet)
        p=Packet(secrets.token_urlsafe(22),digest(payload),self.clock(),payload)
        with self.lock:
            self._issued[p.id]=p
            while len(self._issued)>self.capacity:
                self._issued.popitem(last=False)
        return {"packet_id":p.id,"packet_sha256":p.digest,"checklist":packet["checklist"]}

    def clear(self):
        with self.lock:
            self._issued.clear()

    def get(self, packet_id: str):
        if not isinstance(packet_id,str):
            raise IntegrityError("missing evidence receipt")
        with self.lock:
            p=self._issued.get(packet_id)
            if p is None or self.clock()-p.created>=self.ttl:
                self._issued.pop(packet_id,None)
                raise IntegrityError("依据单已过期，请重新查询。")
            packet=p.unpack()
        if self.validate:
            try:
                self.validate(packet)
            except (ValueError,OSError):
                with self.lock:
                    self._issued.pop(packet_id,None)
                raise
        return packet

    def resolve(self, packet_id:str, source:dict):
        """A citation may narrow an actual excerpt. It cannot grow or change it."""
        if not isinstance(source,dict) or set(source)-{"ref","start","end","quote"}:
            raise IntegrityError("引用只接受本次编号、行号和可选逐字原句。")
        saved=self.get(packet_id)
        row=next((h for h in saved["hits"] if h["ref"]==source.get("ref")),None)
        if row is None:
            raise IntegrityError("引用编号不属于本次检索。")
        note=self.snapshot.verify(row)
        a,b=source.get("start",row["start"]),source.get("end",row["end"])
        if not (type(a) is type(b) is int and row["start"]<=a<=b<=row["end"]):
            raise IntegrityError("引用超出本次实际给出的原文行。")
        text=note.excerpt(a,b)
        if "quote" in source:
            quote=source["quote"]
            if not isinstance(quote,str) or not quote.strip() or quote not in text:
                raise IntegrityError("引号内文字在所选范围找不到。")
        return note.hit(a,b,ref=row["ref"],role_hint=inferred_role(note),
                        source_space=self.snapshot.space,validity=validity(note),flags=cues(text),
                        context_flags=cues(row["text"]+"\n"+note.title),
                        review_barriers=row.get("review_barriers",[]),**_registration(row,a,b))

    def read(self,packet_id,ref,*,before=8,after=8,direction="around"):
        """Read surrounding lines explicitly. The added text needs a fresh receipt."""
        if any(type(n) is not int or not 0<=n<=40 for n in (before,after)):
            raise IntegrityError("最多各展开 40 行。")
        saved=self.get(packet_id)
        old=self.resolve(packet_id,{"ref":ref})
        note=self.snapshot.notes[old["doc_id"]]
        low,high=note.front_end+1,len(note.lines)
        for x,y in old.get("review_barriers",[]):
            if y<old["start"]:
                low=max(low,y+1)
            elif x>old["end"]:
                high=min(high,x-1)
        if direction=="around":
            a,b=max(low,old["start"]-before),min(high,old["end"]+after)
            # A single, indivisible old line can itself exceed the context limit.
            while len(note.excerpt(a,b))>12000 and (a<old["start"] or b>old["end"]):
                if a<old["start"]:
                    a+=1
                if b>old["end"]:
                    b-=1
        elif direction=="next":
            a=old["end"]+1
            while a<=high and not note.lines[a-1].strip():
                a+=1
            if a>high:
                raise IntegrityError("已经读到可用正文的末尾。")
            b=min(high,a+max(1,after)-1)
            while b>a and len(note.excerpt(a,b))>12000:
                b-=1
        elif direction=="previous":
            b=old["start"]-1
            while b>=low and not note.lines[b-1].strip():
                b-=1
            if b<low:
                raise IntegrityError("已经读到可用正文的开头。")
            a=max(low,b-max(1,before)+1)
            while a<b and len(note.excerpt(a,b))>12000:
                a+=1
        else:
            raise IntegrityError("请选择前后文、上一段或下一段。")
        more_before=any(line.strip() for line in note.lines[low-1:a-1])
        more_after=any(line.strip() for line in note.lines[b:high])
        h=note.hit(a,b,ref="S1",role_hint=inferred_role(note),source_space=self.snapshot.space,
                   validity=validity(note),flags=cues(note.excerpt(a,b)),
                   review_barriers=old.get("review_barriers",[]),**_registration(old,a,b))
        envelope={"ledger":saved.get("ledger"),"query_key":saved["query_key"],"snapshot":saved["snapshot"],"space":saved["space"],"mode":saved["mode"],
                  "requested_mode":saved["requested_mode"],"plan":{"domain":saved["domain"],
                  "checklist":[r["request"] for r in saved["checklist"]]},"hits":[h]}
        # A new line range cannot resolve an ambiguous date in the original question.
        warning=saved.get("scope_warning")
        message="可按新编号继续读上一段或下一段。" if more_before or more_after else "已到可用范围边界。"
        if warning:
            envelope["scope_warning"]=warning
            message=warning+" "+message
        receipt=self.issue(saved["question"],envelope,method="expanded")
        return {**receipt,"hit":h,
                **({"scope_warning":warning,"warnings":[warning,*envelope.get("warnings",[])]} if warning else {}),
                "parent_ref":ref,"parent_packet_id":packet_id,"direction":direction,
                "changed":(a,b)!=(old["start"],old["end"]),"more_before":more_before,"more_after":more_after,
                "message":message}

    def check(self, packet_id:str, claims:list[dict]):
        """Review coordinates and high-risk mismatches. Never certify semantic entailment."""
        packet=self.get(packet_id)
        items={v["item"] for v in packet["checklist"]}
        if not isinstance(claims,list) or len(claims)>48:
            raise IntegrityError("结论列表格式不正确。")
        addressed=set()
        details=[]
        media_cache={}
        markup_cache={}
        contexts={h["ref"]:h.get("transcript_time") for h in packet["hits"]}
        warning=packet.get("scope_warning")
        for claim in claims:
            if not isinstance(claim,dict) or set(claim)-{"item","text","status","sources","limit"}:
                raise IntegrityError("结论格式不正确。")
            i=claim.get("item")
            status=claim.get("status")
            if type(i) is not int or i not in items or status not in ("supported","partial","missing","conflict","lead"):
                raise IntegrityError("请为本次每个核对点注明结论状态。")
            text=claim.get("text")
            if not isinstance(text,str) or not text.strip() or len(text)>2500:
                raise IntegrityError("每项都要填写简短的回答或缺口。")
            refs=claim.get("sources",[])
            if not isinstance(refs,list) or len(refs)>16:
                raise IntegrityError("引用格式错误。")
            hits=[self.resolve(packet_id,r) for r in refs]
            errors=[]
            notes=[warning] if warning else []
            for h in hits:
                note=self.snapshot.notes[h["doc_id"]]
                key=(note.doc_id,h["start"],h["end"])
                if key not in markup_cache:
                    markup_cache[key]=markup_risks(note,h["start"],h["end"])
                flags=markup_cache[key]
                if flags:
                    notes.append(f'{h["ref"]} 所引行涉及{"、".join(flags)}，请另核正文，不能直接当作有效陈述。')
                proof=transcript_proof(self.snapshot.root,note,h["start"],h["end"],media_cache,
                                       h["role_hint"]=="transcript" or "transcription" in h["flags"],
                                       contexts[h["ref"]])
                if proof:
                    h.update(proof)
                    notes.extend(proof["transcript_warnings"])
            cells=[]
            if status!="missing" and not hits:
                errors.append("此项缺少本次提供的原文。")
            if status=="conflict" and len({(h["doc_id"],h["start"],h["end"]) for h in hits})<2:
                errors.append("冲突需要至少两个不同的证据位置。")
            if status in {"missing","partial","lead","conflict"} and (not isinstance(claim.get("limit"),str) or not claim["limit"].strip()):
                errors.append("请明确说明缺失的内容或尚待核对的部分。")
            if status in {"supported","partial"}:
                if any(h.get("check_related_change") for h in hits):
                    notes.append("本次还找到了变更线索，需核对两份原件和适用日期。")
                if any(a<=h["end"] and b>=h["start"] for h in hits for a,b in h.get("review_barriers",[])):
                    notes.append("同一处原文也涉及已失效或存疑的记录，请分别核对所引字段与最新登记。")
                if any(_CUES["withdrawal"].search(h["text"]) for h in hits):
                    notes.append("引文涉及撤回、取消或失效，提到的旧值不能据此认定为现行安排。")
                raw="\n".join(h["text"] for h in hits)
                missing=numeric_literals(text)-numeric_literals(raw)
                cells,cell_warnings=table_proof(self.snapshot,packet["hits"],hits,text)
                notes.extend(cell_warnings)
                if any(set(h["context_flags"])-set(h["flags"]) for h in hits):
                    notes.append("所引片段之外的上下文仍有限制、来源或版本提示，请核对整段。")
                if missing:
                    notes.append("原文中未直接匹配的数字，需核对推算或格式："+"、".join(sorted(missing)))
                for q in re.findall(r"[“「]([^”」\n]{2,})[”」]",text):
                    if not any(q in h["text"] for h in hits):
                        errors.append("引号内文字不是本次摘录中的逐字原句。")
                if hits and all(h["role_hint"]=="transcript" or "transcription" in h["flags"] for h in hits):
                    notes.append("只有转录文字，须注明仅作定位，原话待回听。")
                if any(h.get("origin_status") in ("conflict","retracted","pending") for h in hits):
                    errors.append("这条记录存在冲突、待核或已撤回。请说明当前限制，不能沿用旧结论。")
                if packet["mode"] in ("requirements","current") and hits:
                    if not any(h["validity"] not in UNUSABLE|{"draft"} and h["role_hint"] not in LEADS for h in hits):
                        errors.append("仅有线索、草稿或过期材料，不能确认现行要求或完成状态。")
                    if all("self_report" in h["context_flags"] for h in hits):
                        errors.append("只有自述，不能确认外部完成状态。")
                if hits and all("possible_limit" in h["context_flags"] or "possible_supersession" in h["context_flags"] for h in hits):
                    notes.append("各段均有缺项或版本提示，请核对限制是否保留。")
            addressed.add(i)
            keys=("doc_id","start","end","ref","excerpt_sha256","transcript_time","audio")
            details.append({"item":i,"status":status,"errors":errors,"review":list(dict.fromkeys(notes)),
                            "sources":[{k:h[k] for k in keys if k in h} for h in hits],
                            **({"table_cells":cells} if cells else {})})
        missing=sorted(items-addressed)
        bad=bool(missing or any(r["errors"] for r in details))
        review=any(r["review"] for r in details)
        return {"packet_id":packet_id,"missing_items":missing,"items":details,
                **({"scope_warning":warning} if warning else {}),
                "citation_status":"incomplete" if bad else "review" if review else "positions_checked",
                "semantic_verified":False,"notice":"只核验实际给出的原文、出处和部分明显风险。结论是否成立仍需读原文。"}

