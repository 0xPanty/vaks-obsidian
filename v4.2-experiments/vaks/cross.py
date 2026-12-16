"""Reserve room for the different sources requested in one question.

All signals here are navigational. They cannot alter eligibility, ledger decisions,
scope, document identity or line boundaries. Never read text from another vault.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
import re

import numpy as np

from .language import norm, numbers, terms, course_keys, date_keys, query_terms
from .planning import PPRG_NAMES,make_plan
from .blocks import MAX_CHARS


# Names in either language can refer to the same form of evidence.
_KINDS = {
    "大纲":r"大纲|纲要|教学计划|课程纲领|syllabus|outline",
    "指引":r"指引|细则|指南|说明书|guidelines?|guidance",
    "评分表":r"评分表|评分准则|评分标准|rubric",
    "课件":r"课件|投影片|幻灯|课本|讲义|slides?|ppt|powerpoint",
    "阅读":r"指定阅读|阅读材料|阅读文章|原著|阅读原文|阅读全文|readings?|文献原文",
    "转录":r"逐字|转录|转写|回听|录音|口头|原话|课堂上说|上课时说|老师.{0,5}(?:说|讲|提)|听课|钉钉|transcript|recording|录播",
    "整理":r"整理|复习|温习|课堂重点|摘要|蒸馏|课堂笔记|精读|课堂小结|summary",
    "通知":r"通告|公告|通知|notice|announcement",
    "邮件":r"电邮|邮件|来信|回信|email|e-mail",
    "日历":r"校历|日历|课程表|时间表|calendar|timetable",
    "核对":r"核对记录|校正|复核记录|核验记录|查证记录|补证",
    "变更":r"更正|订正|补充|改期|修订|延期|延长|豁免|例外|除外|不计入|撤回|取消|变动|勘误|特殊情况|调整通知|变更|例外情况|exceptions?|postpon\w*|amendment|correction|revis\w*|extension",
    "索引":r"索引|目录|导航|清单|索引表|index",
}
KINDS=tuple((k,re.compile(v)) for k,v in _KINDS.items())
MULTI=re.compile(r"对照|对比|分(?:别|开)|各自|两份|两个|两边|两门|两次|两堂|不同|多个|每个|逐一|还要|再查|再看|再对|另[一外]|同时|比较|区别|核对|查全|补充|前后|变[动化]|变更|矛盾|冲突|一致|例外|除外|更正|但[是凡]|除非|除了|豁免|限制|例子|遗漏|仅限|哪些情况|compare|both|except|unless|changes?")
SOURCE=re.compile(r"原文|原件|英文|全文|原话|书面|完整提取|原始|准确措辞|逐字|原句|正式文件")
RAW=re.compile(r"全文|原文|原件|完整提取|完整文字|原始文[件字]|structured extraction|full text|课件文字|正式课程文件|raw\b")
NEG=re.compile(r"例外|除外|除非|不适用|不计入|更正|改期|变更|豁免|延期|取消|撤回|修订|仅限|但须|except\w*|unless|exempt\w*|postpon\w*|correct(?:ion|ed)|supersed\w*|no longer|not (?:includ|apply|count)|exclud\w*")
_TITLE=re.compile(r"[《「『“](.{2,80}?)[》」』”]")
_PART=re.compile(r"(?:lecture|week|第)\s*0*(\d{1,2})(?:\s*[周讲堂节课]|(?!\d))")
_SPLIT=re.compile(r"[?？。!！;；\n，,]|(?=还要|另[一外]|再(?:查|看|找|翻|对|问)|同时|以及|并且)")
_CLEAN=re.compile(r"[\W_]+")
_ORDINARY=frozenset(terms("什么 哪些 要求 有没有 需要 是否 这次 安排 目前 进行 相关 怎么 如何 课程 课堂 学校 老师 资料 如果 情况"))
def kinds(text):
    return frozenset(k for k,pattern in KINDS if pattern.search(text))


def likely_multi(question):
    q=norm(question)
    return bool(MULTI.search(q) or len(kinds(q))>=2 or len(course_keys(q))>1
                or len(date_keys(q))>1 or len(_TITLE.findall(q))>1
                or len([c for c in _SPLIT.split(q) if len(c.strip())>=6])>=2)


def _parts(text):
    return frozenset(m[1] for m in _PART.finditer(numbers(text)))


@dataclass(frozen=True)
class Profile:
    kinds: frozenset
    original: bool
    compact: str
    parts: frozenset
    changes: bool


@lru_cache(maxsize=4096)
def _profile(path,headers):
    title=norm(path.rsplit("/",1)[-1][:-3]+" "+headers)
    if re.search(r"^(?:raw|全文|原文)",title):
        title+=" "+norm(path.rsplit("/",2)[-2] if "/" in path else "")
    original=bool(RAW.search(title) or RAW.search(norm(path)))
    ks=kinds(title)
    if original and "转录" not in ks and "阅读" not in ks and re.search(r"lecture\s*\d+",title):
        ks=ks|{"课件"}
    if "转录" in ks and re.search(r"质量|校正|校验|核对|索引|速览",title) and not re.search(r"完整机器|完整转录|逐字稿全文",title):
        ks=ks-{"转录"}
    return Profile(ks,original,_CLEAN.sub("",title),_parts(title),bool(NEG.search(title)))


def profile(note):
    # Short heading strings are routing hints only.
    start=note.front_end
    hdr=" ".join(line[:125] for line in note.lines[start:start+8] if line.startswith("#"))
    return _profile(note.path,hdr[:300])


def _courses(plan,space):
    if plan.explicit_courses or space!="PPRG-test":
        return plan.courses
    # Unambiguous abbreviations of local course labels, e.g. removing 公共.
    labels=defaultdict(set)
    for code,names in PPRG_NAMES.items():
        for name in names:
            if not re.fullmatch(r"[\u3400-\u9fff]{3,}",name):
                continue
            for label in {name,name.removeprefix("公共"),name.removesuffix("课")}:
                if len(label)>=3:
                    labels[label].add(code)
    return plan.courses|{next(iter(ids)) for label,ids in labels.items()
                         if len(ids)==1 and label in plan.norm}


def _bindings(engine,candidates,query):
    """Reward unbroken identifiers, not arbitrary runs of adjacent query words.

    Distinguish similar names by repeated, specific spans in titles. Headings
    may establish an association, never a confirmation of the text below.
    """
    ids=defaultdict(set)
    for d in candidates:
        name=engine.meta[d].name
        for run in re.findall(r"[\u3400-\u9fff]{3,}|[a-z]+[-_]?[0-9]+[a-z0-9-]*|[a-z]{4,}",name):
            if run[0].isascii():
                if re.search(r"(?<![a-z\d])"+re.escape(run)+r"(?![a-z\d])",query):
                    ids[run].add(d)
            else:
                for i in range(len(run)-2):
                    for size in range(min(10,len(run)-i),2,-1):
                        token=run[i:i+size]
                        if token in query:
                            ids[token].add(d)
                            break
    spans={}
    for word,docs in sorted(ids.items(),key=lambda x:(-len(x[0]),x[0])):
        if len(docs)>max(12,len(candidates)*.35) or any(word in t for t in spans):
            continue
        if kinds(word) and len(word)<=4:
            continue
        spans[word]=docs
        if len(spans)>=8:
            break
    return spans


_INTRO=re.compile(r"^(?:(?:请问|想问|请|麻烦|找一下|帮我|查一下|帮忙|看看|关于|想知道|我想|能否|能不能|可以|查查|核对|对一下|查一查|查|一下|了解|咨询|告诉我|对比|比较|[，, ：:])+)")
_NON_SUBJECT=re.compile(r"^(?:这个|那个|这两个|哪[些个]|是否|所有|学校的|本次|学生的|对照|如果|假如|哪些|分别|课程的|老师的|老师说|第一|现在的|目前的|什么时候|需要|为什么|哪里|请问)")
def _shared_subject(engine,docs,q,values):
    """Allow a repeated opening name to link a terse addendum to the main rule.

    Require an exact contiguous phrase in multiple independent documents. Avoid
    inferring equivalence from partial code matches, dates or different courses.
    """
    lead=_INTRO.sub("",q.strip())
    runs=re.findall(r"[\u3400-\u9fff]{3,}|[a-z]{2,}[-_ ]?\d+[a-z\d-]*",lead)
    if not runs or _NON_SUBJECT.match(runs[0]):
        return set()
    first=runs[0]
    if first[0].isascii() or lead.find(first)>2:
        return set()
    stem=first[:10]
    seen=defaultdict(set)
    for d in docs:
        note=engine.snapshot.notes[d]
        best=sorted(engine.grouped[d],key=lambda j:-values[j])[:3]
        pieces=[engine.meta[d].name,*(engine.passages[j].clean[:700] for j in best)]
        text=norm("\n".join(pieces))
        for n in range(3,len(stem)+1):
            token=stem[:n]
            if token not in text:
                break
            if not kinds(token) and not _CONDITION.search(token):
                seen[token].add(d)
    # Prefer the longest phrase backed by at least two documents, without
    # dropping separate addenda that use the same shorter name.
    possible=[k for k,v in seen.items() if 2<=len(v)<=max(8,len(docs)*.25)]
    if not possible:
        return set()
    choice=max(possible,key=lambda k:(min(len(seen[k]),4),len(k)))
    return seen[choice]


def order(engine,plan,ranked,values,initial,links):
    """Score only new sources. Give each unanswered clause room in the extra batch."""
    q=plan.norm
    requested=kinds(q)
    courses=_courses(plan,engine.snapshot.space)
    dates=plan.dates
    quoted=[_CLEAN.sub("",x) for x in _TITLE.findall(q)]
    parts=_parts(q)
    candidates=[d for d,_ in ranked]
    if not candidates:
        return []
    inferred=set()
    if re.search(r"几周|哪周|日期|时间|上课|哪[一二三四五六七八九十]?天|每周|安排|课程|预习|第几|期限|规定|要求|允许|作业|占比|成绩|多少|考核|评核|占几|时长|迟交|要交|上限|限制|计入|申报|分数|能否|能不能|展示|报告",q):
        inferred.update(("大纲","指引","评分表"))
    if re.search(r"课上|课堂|老师|说过|那天|听过|提过|口头",q):
        inferred.add("转录")
    if re.search(r"(?:第|那)[一二三四五六七八九十0-9]+讲|投影|第几步|幻灯|概念",q):
        inferred.add("课件")
    if re.search(r"配套阅读|原著|文章|读物|作者",q):
        inferred.add("阅读")
    inferred-=requested
    bindings=_bindings(engine,candidates,q)
    shared=_shared_subject(engine,candidates,q,values) if not courses and not quoted else set()
    if not courses:
        # Use cohort agreement only as a weak hint if the user gave no code.
        support=[engine.meta[d].courses for d in candidates[:3]]
        if len(support)>=2 and support[0] and support[0]==support[1] and len(support[0])==1:
            courses=support[0]
    pool=set(candidates)
    mask=np.asarray([d in pool for d in engine.doc_ids])[engine.index]
    clauses=list(plan.request.facets) or [s.strip() for s in _SPLIT.split(q) if len(s.strip())>=5]
    signals=[]
    # A long question can bury a less-frequent request. Give each clause one vote.
    for clause in list(dict.fromkeys(clauses))[:6] if len(clauses)>1 else ():
        tokens=query_terms(clause,expand=False)
        core={k:w for k,w in tokens.items() if not k.startswith(":") and k not in _ORDINARY}
        if not core:
            continue
        scores=engine.lexical.score(core,titles=.42,headings=.6)
        best=np.zeros(len(engine.doc_ids),dtype=np.float32)
        np.maximum.at(best,engine.index,np.where(mask,scores,0.))
        if best.max()>0:
            signals.append(best/best.max())
    weights={}
    features={}
    raw=dict(ranked)
    peak=max(1e-8,max(raw.values()))
    for d in candidates:
        i=engine.mapping[d]
        note=engine.snapshot.notes[d]
        meta=engine.meta[d]
        data=profile(note)
        wanted=data.kinds&requested
        match=courses&meta.courses
        conflict=courses and meta.courses and not match
        same_day=dates&meta.dates
        seq=parts&data.parts
        exact={v for v in quoted if len(v)>=3 and v in data.compact}
        anchors=[w for w,docs in bindings.items() if d in docs]
        strength=raw[d]/peak
        f={('kind',k):1. for k in wanted}
        f.update({('anchor',k):1. for k in anchors})
        f.update({('code',k):1. for k in match})
        f.update({('day',k):1. for k in same_day})
        f.update({('title',k):1. for k in exact})
        for n,signal in enumerate(signals):
            f['clause',n]=float(signal[i])**2
        if data.original:
            f.update({('implied',k):1. for k in data.kinds&inferred})
            f.update({('primary',k):1. for k in wanted})
        if match:
            f.update({('pair',c,k):1. for k in wanted for c in match})
        # Distinguish a named source type from a summary merely mentioning it.
        extra=(.11*bool(match)+.08*bool(same_day)+.27*bool(seq and wanted)
               +.25*bool(exact)+.06*bool(wanted)+.14*bool(data.original and wanted)
               +.09*bool(data.original and SOURCE.search(q)))
        if data.original and data.kinds&inferred:
            extra+=.20
        if same_day and "转录" in data.kinds and "转录" in (requested|inferred):
            extra+=.20
        if data.original and match:
            extra+=.17
        if not wanted and meta.role in ("summary","index"):
            extra-=.10
        if d in shared:
            extra+=.61
            if any(NEG.search(norm(engine.passages[j].clean)) for j in engine.grouped[d][:2]):
                extra+=.14
        if anchors:
            extra+=min(.46,.095*max(len(word) for word in anchors))
        if "转录" in wanted and meta.role=="transcript":
            extra+=.16
        if "变更" in wanted and data.changes:
            extra+=.09
        if conflict:
            extra*=.25
            f={k:v*.25 for k,v in f.items()}
        if "变更" in requested and not conflict:
            # Check the strongest body matches, even when the memo title is generic.
            best=sorted(engine.grouped[d],key=lambda j:-values[j])[:3]
            if any(NEG.search(norm(engine.passages[j].clean)) for j in best):
                extra+=.12
                f['risk','body']=1.
        if d in links:
            extra+=1.55
        weights[d]=strength+extra
        features[d]=f
    covered=defaultdict(float)
    costs={'kind':.25,'code':.27,'day':.25,'title':.42,'clause':.24,
           'implied':.24,'primary':.40,'pair':.22,'anchor':.24,'risk':.15}
    chosen=[]
    def add(d):
        chosen.append(d)
        for key,x in features.get(d,{}).items():
            covered[key]=max(covered[key],x)
    for d in initial:
        if d in pool:
            add(d)
    remaining=[d for d in candidates if d not in initial]
    start=len(chosen)
    while remaining and len(chosen)<start+8:
        def score(d):
            gain=sum(costs[k[0]]*max(0.,features[d][k]-covered[k]) for k in sorted(features[d]))
            return weights[d]+gain
        top=max(remaining,key=score)
        remaining.remove(top)
        add(top)
    return chosen[start:]


# Navigation within the file is intentionally separate from file selection.
_CONDITION=re.compile(r"例外|限制|要求|必须|除外|除非|更正|撤回|延期|变动|前提|条件|能否|能不能|可不可以|允许|是否|不算|不计|不得|豁免|取消|特殊|可否|except|unless|exclud|restrict",re.I)
_GUARD=re.compile(r"不得|不包括|不允许|不能|不需要|也要|只能|无须|无需|否则|但是|须经|未获|禁止|不可|不必|须于|不适合|但[凡如若需]|may not|only if|must not|not allowed|prohibit|not required|without|provided that|however|otherwise",re.I)


def line_focus(plan,note,index,idf,scores):
    """Reward qualified statements near factual query terms and avoid naked timecodes."""
    if len(scores)<8:
        return scores
    from .reading import LOW
    magnitude=scores.max(initial=0.)
    if not magnitude:
        return scores
    use_conditions=bool(_CONDITION.search(plan.norm))
    hot=np.zeros(len(scores))
    for term,weight in plan.tokens.items():
        if term.startswith(":") or term.isdigit() or term in LOW or term in index.path:
            continue
        rows=index.post.get(term)
        if not rows:
            continue
        val=weight*(.5+idf(term))**.65*(len(scores)/(len(rows)+1))**.27
        for i,_ in rows:
            hot[i]+=val
    power=hot.max(initial=0.)
    if power:
        hot/=power
    timed=sum(index.timed)>3
    result=scores+.67*magnitude*hot
    for i,t in enumerate(index.clean):
        if not t or i<note.front_end:
            continue
        # A huge indivisible line must not win just by accumulating unrelated terms.
        if len(note.lines[i])>MAX_CHARS:
            result[i]*=(MAX_CHARS/len(note.lines[i]))**1.5
        if i<min(len(scores)//7,12) and (index.head[i] or "https:" in t or "/users/" in t):
            result[i]*=.38
        if timed and index.timed[i] and len(t)<=32:
            result[i]*=.26
            if i+1<len(scores) and not index.timed[i+1]:
                result[i]+=.18*result[i+1]
        if not use_conditions:
            continue
        weight=1.0 if NEG.search(norm(t)) else .55 if _GUARD.search(norm(t)) else 0.
        if weight:
            relevance=max(hot[max(0,i-2):i+3],default=0.)
            result[i]+=.52*weight*magnitude*(.08+relevance)
    return result


def additional(engine,req,out,valid,seen):
    """An independent search of other documents, after the regular evidence projection."""
    from .policy import validity,domains
    from .selection import candidates as windows
    snapshot=engine.snapshot
    p=make_plan(req,snapshot.space,profile=PPRG_NAMES if snapshot.space=="PPRG-test" else None)
    if not p.tokens:
        return
    allowed=set(req.restrict_to)
    base=list(seen)
    originals={snapshot.notes[d].sha for d in base}
    scope=[d for d,n in snapshot.notes.items() if (not allowed or d in allowed)
           and p.domain in domains(n,snapshot.space)
           and validity(n)=="no_explicit_exclusion" and engine.meta[d].role not in {"draft","archive"}]
    pool=set(scope)
    links={}
    if engine.graph:
        for d,kind,line,ref in engine.graph.visible_targets(out["hits"]):
            if d in pool and d not in seen and d not in links and len(links)<24:
                links[d]=(ref,line if kind!="file" else None)
    values=engine.lexical.score(p.tokens,titles=.42,headings=.60)
    best=np.zeros(len(engine.doc_ids),dtype=np.float32)
    np.maximum.at(best,engine.index,values)
    candidates=[(d,float(best[engine.mapping[d]])) for d in scope if
                best[engine.mapping[d]]>0 or d in links]
    ranked=sorted(candidates,key=lambda pair:(-pair[1],pair[0]))
    for d in order(engine,p,ranked,values,base,links):
        note=snapshot.notes[d]
        if note.sha in originals or not valid(d):
            continue
        ref,target=links.get(d,(None,None))
        idx=engine.selector.get(note)
        scores=line_focus(p,note,idx,engine.lexical.idf,idx.line_scores(p,engine.lexical.idf))
        if ref:
            pivot=target or next((i+1 for i,l in enumerate(note.lines) if i>=note.front_end and l.strip()),None)
            if pivot:
                scores[pivot-1]+=max(1.,float(scores.max(initial=0.)))*(3. if target else .12)
        available=windows(note,idx,scores,[])
        available=[(a,b,w) for a,b,w in available if idx.start[b]-idx.start[a]-1<=MAX_CHARS]
        if not available:
            continue
        a,b,w=max(available,key=lambda row:row[2])
        originals.add(note.sha)
        yield d,a+1,b,"linked" if ref else "cross",ref
