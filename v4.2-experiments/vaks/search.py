"""A deterministic local retrieval engine. Every exposed span is checked against disk."""
from __future__ import annotations
from collections import OrderedDict, defaultdict
from dataclasses import dataclass
from pathlib import Path
import time
import threading
import re
import math

import numpy as np

from .blocks import Passage, collect
from .common import DEFAULT_RUN, IntegrityError, open_db, digest
from .dense import DenseIndex
from .language import norm, terms, query_terms
from .lexical import Sparse, lexical_id
from .planning import query_key, Plan, Request, DocSignals, make_plan, PPRG_NAMES
from .selection import Selector
from .policy import validity, exclusion, cues
from .vault import Catalog, Snapshot

@dataclass(frozen=True)
class Tuning:
    alpha: float=.37
    fusion: str="blend"
    rrf_k: int=32
    title_weight: float=.42
    heading_weight: float=.52
    name_weight: float=.56
    role_weight: float=.85
    graph_weight: float=0.
    facet_weight: float=.12
    diversity: float=.13
    context: float=.32
    paired: bool=False
    structure: float=0.
    complement: float=0.
    focus: float=0.
    phrase: float=0.
    reading: tuple=(0.,0.,0.)
    expansion: bool=True
    profile: bool=True
    refine: bool=True
    rerank_k: int=0
    rerank_weight: float=.33
    rerank_pattern: str='wide'

    def __post_init__(self):
        if self.rerank_pattern not in {"wide","paired","balanced","passages"}:
            raise ValueError("unknown candidate policy")
        if self.fusion not in {"blend","rrf","minmax"} or not 0<=self.alpha<=1:
            raise ValueError("invalid fusion settings")


def normalized(x:np.ndarray, eligible:np.ndarray, *, lower=0.0, positive=False):
    result=np.zeros_like(x,dtype=np.float32)
    selected=x[eligible]
    if not len(selected):
        return result
    m,M=float(np.quantile(selected,lower)),float(np.max(selected))
    if positive and m>0:
        m=0.
    if M-m>1e-8:
        result[eligible]=np.maximum(0,(selected-m)/(M-m))
    elif M>0:
        result[eligible]=1.
    return result


def ranks(x,mask,*,k:int,limit=256):
    idx=np.flatnonzero(mask)
    result=np.zeros(len(x),np.float32)
    idx=idx[np.argsort(-x[idx],kind="stable")[:limit]]
    result[idx]=(k+1)/(k+1+np.arange(len(idx)))
    return result


def fuse(lex,semantic,eligible,tuning):
    a=tuning.alpha
    if semantic is None or a<=0:
        return normalized(lex,eligible,positive=True)
    if tuning.fusion=="rrf":
        l=ranks(lex,eligible & (lex>0),k=tuning.rrf_k)
        r=ranks(semantic,eligible,k=tuning.rrf_k)
    else:
        l=normalized(lex,eligible,positive=True)
        r=normalized(semantic,eligible,lower=.55 if tuning.fusion=="blend" else 0.)
    return (1-a)*l+a*r


def choose_raw(ps):
    chosen=[]
    for p,s in ps:
        if not any(p.start<=b and p.end>a for a,b,_ in chosen):
            chosen.append((p.start-1,p.end,s))
            if len(chosen)==2:
                break
    return chosen


class Engine:
    def __init__(self, snapshot:Snapshot, passages:list[Passage], lexical:Sparse,
                 dense:DenseIndex|None=None, *, graph=None, reranker=None, warnings=(),
                 semantic_policy='auto', rerank_policy='required'):
        self.snapshot=snapshot
        self.passages=passages
        self.lexical=lexical
        self.dense=dense
        self.graph=graph
        self.semantic_policy=semantic_policy
        self.rerank_policy=rerank_policy
        self.reranker=reranker
        self.warnings=list(warnings)
        self.selector=Selector(cache_size=35)
        self.lock=threading.RLock()
        self._vectors=OrderedDict()
        self.doc_ids=list(snapshot.notes)
        self.mapping={d:i for i,d in enumerate(self.doc_ids)}
        self.index=np.asarray([self.mapping[p.doc_id] for p in passages],dtype=np.int32)
        self.grouped=defaultdict(list)
        for i,p in enumerate(passages):
            self.grouped[p.doc_id].append(i)
        self.meta={k:DocSignals.from_note(note,snapshot.space) for k,note in snapshot.notes.items()}
        self._names={d:set(terms(s.name)) for d,s in self.meta.items()}
        self._parents={d:set(terms(snapshot.notes[d].path)) for d in self.doc_ids}

    @classmethod
    def load(cls, run:Path=DEFAULT_RUN, *, semantic="auto",links=True,reranker=None,rerank_policy='required'):
        db=open_db(run/"catalog.sqlite",readonly=True)
        try:
            snap=Catalog(db,readonly=True).load()
        finally:
            db.close()
        ps=collect(snap)
        graph=None
        if links:
            from .links import LinkGraph
            graph=LinkGraph(snap)
        index=Sparse.load(run/"sparse.npz",lexical_id(snap,ps))
        d=None
        warnings=[]
        if semantic!="off":
            try:
                d=DenseIndex(snap,ps,run/"vectors.sqlite")
            except Exception as e:
                if semantic=="required":
                    raise
                warnings.append("语义索引未就绪，已改用词法检索。可在更新索引时启用语义模式。")
        return cls(snap,ps,index,d,graph=graph,reranker=reranker,warnings=warnings,
                   semantic_policy=semantic,rerank_policy=rerank_policy)

    def _semantic(self,question):
        if self.dense is None:
            return None
        key=digest(question)
        if key in self._vectors:
            self._vectors.move_to_end(key)
            return self._vectors[key]
        vector=self.dense.scores(question)
        if vector.shape!=(len(self.passages),) or not np.isfinite(vector).all():
            raise IntegrityError("invalid dense output")
        self._vectors[key]=vector
        if len(self._vectors)>180:
            self._vectors.popitem(last=False)
        return vector

    def _memory(self,feedback,plan,eligible_docs):
        if not feedback or not plan.request.use_memory:
            return [],{},[]
        rows=feedback.recall(plan.request.question,domain=plan.domain,mode=plan.request.mode,
                             diagnostics=True,query_key=query_key(plan.request))
        proposed=[]
        by_doc=defaultdict(list)
        valid=[]
        for row in rows:
            # A single stale source excludes the entire previous group.
            all_positions=row["anchors"]+row.get("excluded_anchors",[])
            if any(a["doc_id"] not in self.mapping or
                   not eligible_docs[self.mapping[a["doc_id"]]] for a in all_positions):
                continue
            try:
                for a in all_positions:
                    self.snapshot.verify(a)
            except IntegrityError:
                continue
            if plan.mode not in ("history","quote") and any(
                validity(self.snapshot.notes[a["doc_id"]])!="no_explicit_exclusion" for a in all_positions):
                continue
            if row["match"]<1:
                if row["kind"]=="prefer":
                    proposed.append(dict(id=row["id"],revision=row["revision"],
                       positions=[dict(doc_id=a["doc_id"],start=a["start"],end=a["end"],
                                       title=self.snapshot.notes[a["doc_id"]].title) for a in row["anchors"]]))
                continue
            valid.append(row)
            for a in row["anchors"]:
                by_doc[a["doc_id"]].append((a,row["score"],row["kind"]))
        return valid,by_doc,proposed

    def _direction(self,values,by_doc):
        for doc_id,anchors in by_doc.items():
            for i in self.grouped[doc_id]:
                p=self.passages[i]
                pos=neg=0.
                for anchor,score,kind in anchors:
                    a,b=anchor["start"],anchor["end"]
                    overlap=max(0,min(p.end,b)-max(p.start,a)+1)/(b-a+1)
                    if overlap:
                        if kind=="avoid":
                            neg=max(neg,score*overlap)
                        else:
                            pos=max(pos,1.15*math.sqrt(score)*(.25+.75*overlap))
                values[i]=max(0.,values[i]*(1-.40*neg)+pos)

    def _contexts(self,plan,eligible,values,options):
        if not plan.facets or not (options.facet_weight or options.diversity):
            return []
        scores=[]
        for f in plan.facets:
            tokens=query_terms(f,expand=options.expansion)
            s=self.lexical.score(tokens,titles=options.title_weight,headings=options.heading_weight)
            if not np.any(s[eligible]>0):
                continue
            scores.append(normalized(s,eligible,positive=True))
        if scores and options.facet_weight:
            best=np.maximum.reduce(scores)
            values[:]=(1-options.facet_weight)*values+options.facet_weight*best
        return scores

    def _doc_scores(self,plan,eligible_docs,values,options,facets):
        weights={k:w*self.lexical.idf(k)**.91 for k,w in plan.tokens.items()}
        total=max(.001,sum(weights.values()))
        raw=np.zeros(len(self.doc_ids),np.float32)
        np.maximum.at(raw,self.index,values)
        out={}
        feature={}
        for n,doc_id in enumerate(self.doc_ids):
            if not eligible_docs[n] or raw[n]<=0:
                continue
            meta=self.meta[doc_id]
            name=self._names[doc_id]
            parent=self._parents[doc_id]
            affinity=sum(w if k in name else .36*w for k,w in weights.items() if k in name or k in parent)/total
            multiplier=meta.gain(plan)**options.role_weight
            imp=(float(raw[n])+options.name_weight*affinity)*multiplier
            imp/=1+.035*math.log1p(len(self.grouped[doc_id]))
            out[doc_id]=imp
            if facets:
                ids=self.grouped[doc_id]
                feature[doc_id]=np.array([max(s[ids],default=0.) for s in facets])
        if self.graph and options.graph_weight and out:
            neighbors=defaultdict(float)
            for d,v in sorted(out.items(),key=lambda x:(-x[1],x[0]))[:8]:
                for other in self.graph.neighbors(d):
                    if other in out:
                        neighbors[other]=max(neighbors[other],v)
            for d,v in neighbors.items():
                out[d]+=options.graph_weight*min(out[d],v)
        ordered=sorted(out,key=lambda k:(-out[k],k))
        if options.diversity and facets:
            pool=ordered[:24]
            selected=[]
            covered=np.zeros(len(facets),dtype=np.float32)
            while pool and len(selected)<7:
                def final(d):
                    extra=np.maximum(feature[d]-covered,0.)
                    return out[d]+options.diversity*float(extra.sum())/math.sqrt(len(facets))
                choice=max(pool,key=final)
                pool.remove(choice)
                selected.append(choice)
                covered=np.maximum(feature[choice],covered)
            ordered=selected+[d for d in ordered if d not in selected]
        return [(d,out[d]) for d in ordered]

    def _rerank(self,plan,options,ranked,values):
        if not self.reranker or options.rerank_k==0 or not ranked:
            return []
        selected=[]
        for doc_id,_ in ranked[:options.rerank_k]:
            best=sorted(self.grouped[doc_id],key=lambda i:-values[i])[:(5 if options.rerank_pattern=="passages" else 2)]
            selected.append(best)
        if options.rerank_pattern=="passages":
            pool=selected[:max(5,options.rerank_k//4)]
            selection=[row[k] for k in range(5) for row in pool if k<len(row)][:options.rerank_k]
        elif options.rerank_pattern=="paired":
            selection=[i for row in selected for i in row][:options.rerank_k]
        elif options.rerank_pattern=="balanced":
            n=max(1,round(options.rerank_k*.65))
            selection=([row[0] for row in selected[:n]]+
                       [row[1] for row in selected[:n] if len(row)>1]+
                       [row[0] for row in selected[n:]])[:options.rerank_k]
        else:
            selection=[a[k] for k in (0,1) for a in selected if k<len(a)][:options.rerank_k]
        pairs=[(plan.request.question,self.passages[i].text_for_model(self.snapshot.notes[self.passages[i].doc_id]).removeprefix("passage: ")) for i in selection]
        raw=self.reranker.score(pairs)
        if len(raw)!=len(selection) or not np.isfinite(raw).all():
            raise IntegrityError("invalid re-ranker outputs")
        mix=options.rerank_weight
        delta=float(np.max(raw)-np.min(raw))
        if delta>1e-6:
            calibrated=(raw-np.min(raw))/delta
            values*=(1-mix)
            values[selection]+=mix*calibrated
        return [{"coordinate":self.passages[i].coordinate(),"logit":round(float(v),5)}
                for i,v in zip(selection,raw)]

    def search(self, request:Request, *, options:Tuning|None=None, feedback=None, trace=False):
        with self.lock:
            return self._search(request,options or Tuning(),feedback,trace)

    def _search(self,req,options,feedback,trace):
        started=time.perf_counter()
        snapshot=self.snapshot
        profile=PPRG_NAMES if options.profile and snapshot.space=="PPRG-test" else None
        p=make_plan(req,snapshot.space,expand=options.expansion,profile=profile)
        allowed=set(req.restrict_to)
        scope=[d for d in self.doc_ids if self.meta[d].eligible(p) and (not allowed or d in allowed)]
        eligibility={d:validity(snapshot.notes[d]) for d in scope}
        omitted={d:status for d,status in eligibility.items() if exclusion(status,p.mode)}
        eligible_docs=np.array([d in eligibility and d not in omitted for d in self.doc_ids],dtype=bool)
        eligible=eligible_docs[self.index]
        warnings=[w for w in self.warnings if options.alpha or not w.startswith("语义索引未就绪")]
        if omitted:
            warnings.append(f"按明确的状态或有效期跳过 {len(omitted)} 份资料。可用沿革模式回查。")
        result=dict(mode=p.mode,requested_mode=req.mode,notice=p.warnings[0],plan=p.public(),hits=[],warnings=warnings,
                    generation=snapshot.generation,space=snapshot.space,snapshot=snapshot.fingerprint,
                    diagnostics={"eligible_documents":int(eligible_docs.sum()),"memory":[],
                                 "semantic":False,"rerank":False,"changed_files":[]})
        info=result["diagnostics"]
        info["excluded_by_time"]=omitted
        if not eligible.any() or not p.tokens:
            result["notice"]="本次范围内没有可检索的材料或检索词。"
            result["elapsed_ms"]=round((time.perf_counter()-started)*1000,3)
            return result
        lex=self.lexical.score(p.tokens,headings=options.heading_weight,titles=options.title_weight)
        try:
            sem=self._semantic(req.question) if self.dense and options.alpha else None
            if sem is not None and (sem.shape!=lex.shape or not np.isfinite(sem).all()):
                raise IntegrityError("invalid dense output")
        except Exception as exc:
            if self.semantic_policy!="auto":
                raise
            sem=None
            warnings.append("语义计算失败，本次使用词法检索。原因 "+type(exc).__name__)
        if sem is not None and eligible.sum()>1 and float(np.ptp(sem[eligible])) < 1e-7:
            warnings.append("语义结果没有区分度，改用词法检索。")
            sem=None
        info["semantic"]=sem is not None
        if not np.any(lex[eligible]):
            warnings.append("没有词法匹配。语义相近只供查阅，不能直接确认。")
        values=fuse(lex,sem,eligible,options)
        if trace:
            def leading(signal):
                if signal is None:
                    return []
                ids=np.flatnonzero(eligible & (signal>0))
                return [self.passages[i].coordinate() for i in ids[np.argsort(-signal[ids],kind="stable")[:40]]]
            info.update(raw_sparse=leading(lex),raw_semantic=leading(sem))
        facets=self._contexts(p,eligible,values,options)
        ranked=self._doc_scores(p,eligible_docs,values,options,facets)
        if trace:
            info["before_rerank"]=[d for d,_ in ranked[:20]]
        rescored=[]
        if options.rerank_k:
            try:
                if self.reranker is None:
                    raise IntegrityError("requested reranker is unavailable")
                working=values.copy()
                rescored=self._rerank(p,options,ranked,working)
                values=working
            except Exception as exc:
                if self.rerank_policy!="auto":
                    raise
                warnings.append("复排失败，保留首次排序。原因 "+type(exc).__name__)
        info["rerank"]=bool(rescored)
        if trace:
            info["reranked"]=rescored
        recalled,by_doc,proposed=self._memory(feedback,p,eligible_docs)
        info["suggested_marks"]=proposed
        if proposed:
            warnings.append("有相似的旧问题，仅供手动核对，本次没有因此改变排序。")
        self._direction(values,by_doc)
        if recalled or rescored:
            ranked=self._doc_scores(p,eligible_docs,values,options,facets)
        if trace:
            info["candidates"]=[{"doc_id":k,"score":round(v,5)} for k,v in ranked[:30]]
        hits=result["hits"]
        seen=set()
        for d,doc_score in ranked:
            note=snapshot.notes[d]
            if note.sha in seen:
                continue
            if not snapshot.current(d):
                info["changed_files"].append(d)
                continue
            local=sorted(((self.passages[i],float(values[i])) for i in self.grouped[d] if values[i]>0),
                         key=lambda x:-x[1])
            marked=by_doc.get(d,[])
            if options.refine:
                windows=self.selector.choose(note,p,self.lexical.idf,local,marked,
                                              context=options.context,paired=options.paired,
                                              structure=options.structure,complement=options.complement,
                                              focus=options.focus,phrase=options.phrase,reading=options.reading)
            else:
                windows=choose_raw(local)
            selected=[]
            for start,end,value in windows:
                used=[row["id"] for row in recalled if any(a["doc_id"]==d and a["end"]>start and
                     a["start"]<=end for a in row["anchors"])]
                hit=note.hit(start+1,end,doc_score=round(doc_score,5),rank=len(seen)+1,
                             role_hint=self.meta[d].role,source_space=snapshot.space,
                             memory_ids=used)
                hit["validity"]=eligibility[d]
                hit["flags"]=cues(hit["text"])
                if self.graph:
                    hit["location"]=self.graph.location(d,start+1)
                selected.append(hit)
            if selected:
                seen.add(note.sha)
                hits.extend(selected)
            if len(seen)==5:
                break
        # A concurrently changed source cannot be used even if another marked note stayed valid.
        if recalled and any(not snapshot.current(a["doc_id"]) for row in recalled
                            for a in row["anchors"]+row.get("excluded_anchors",[])):
            again=self._search(req,options,None,trace)
            again["warnings"].append("已撤销失效位置对这次排序的影响。")
            return again
        stale={h["doc_id"] for h in hits if not snapshot.current(h["doc_id"])}
        if stale:
            result["hits"]=hits=[h for h in hits if h["doc_id"] not in stale]
            info["changed_files"].extend(sorted(stale))
        info["memory"]=[{"id":r["id"],"kind":r["kind"],"revision":r.get("revision",1),"score":round(r["score"],4),
                              "locations":[{k:a[k] for k in ("doc_id","start","end")} for a in r["anchors"]],
                              "in_results":any(r["id"] in h["memory_ids"] for h in hits)} for r in recalled]
        if recalled:
            from .evidence import coverage
            partial=0
            omitted_votes=0
            for item,row in zip(info["memory"],recalled):
                if row["kind"]=="prefer":
                    item["coverage"]=coverage(snapshot,row["anchors"],hits)
                    excluded=coverage(snapshot,row.get("excluded_anchors",[]),hits)
                    item["excluded_coverage"]=excluded
                    item["excluded_count"]=len(excluded)
                    item["retained_positions"]=len(item["coverage"])
                    item["complete_positions"]=sum(c["shown"]=="full" for c in item["coverage"]+excluded)
                    omitted_votes+=len(excluded)
                    item["positions"]=len(row["anchors"])+len(excluded)
                    partial+=item["positions"]-item["complete_positions"]
            if omitted_votes:
                warnings.append(f"{omitted_votes} 处旧位置与降权或其他标记重叠，已取消这些位置的额外加权。")
            if partial:
                warnings.append(f"这次返回的片段未能完整覆盖 {partial} 处旧位置。需要时展开原文复核。")
        if info["changed_files"]:
            warnings.append("部分来源发生变化，已跳过旧正文。请刷新索引。")
        if not hits:
            result["notice"]="没有找到可核对的片段。不能由此推断事实不存在。"
        for i,h in enumerate(hits):
            h["ref"]=f"S{i+1}"
        result["elapsed_ms"]=round((time.perf_counter()-started)*1000,3)
        return result

