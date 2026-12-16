"""One snapshot, separate evidence receipts, explicit feedback and human-reviewed events."""
from __future__ import annotations
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from threading import RLock
import time

from .common import canonical,digest,ROOT, DEFAULT_DATA, DEFAULT_RUN, IntegrityError, open_db, read_json
from .evidence import EvidenceDesk
from .assist import LocalTerms
from .feedback import Feedback
from .timeline import Timeline
from .planning import Request,make_plan,query_key
from .policy import domains,validity,cues
from .search import Engine,Tuning
from .indexing import separate

READ_OPS=frozenset({"health","search","expand","check","timeline"})


def params(args,required=(),optional=()):
    if (not isinstance(args,dict) or not set(required)<=args.keys() or
        args.keys()-set(required)-set(optional)):
        raise ValueError("参数缺失或超出范围。")
    return args


@contextmanager
def state(run,snapshot,*,write=False):
    """Read requests never create a persistent user journal."""
    path=run/"personal.sqlite"
    exists=path.exists()
    readonly=exists and not write
    db=open_db(path if exists or write else ":memory:",readonly=readonly)
    try:
        fb=Feedback(db,snapshot,readonly=readonly)
        timeline=Timeline(db,snapshot,readonly=readonly)
        yield fb,timeline
    finally:
        db.close()


class Workspace:
    @classmethod
    def open(cls,run:Path=DEFAULT_RUN,*,read_only=True,semantic="auto"):
        if semantic not in {"auto","off","required"} or type(read_only) is not bool:
            raise ValueError("invalid workspace options")
        if Path(run).is_symlink():
            raise IntegrityError("索引目录不能使用软链接。")
        path=Path(run).resolve(strict=True)
        engine=Engine.load(path,semantic=semantic,rerank_policy="auto")
        separate(path,engine.snapshot.root)
        return cls(engine,path,read_only=read_only)

    def __init__(self,engine,run,*,read_only=True):
        self.engine=engine
        self.snapshot=engine.snapshot
        self.run=Path(run)
        self.read_only=read_only
        from .disclosure42 import validate
        self.banks={}
        self.desk=EvidenceDesk(self.snapshot,validate=lambda packet:validate(self,packet))
        self.lock=RLock()
        self.closed=False
        self.helper=LocalTerms()
        self.baseline=None
        self.sample=(self.snapshot.root==DEFAULT_DATA.resolve() and self.snapshot.space=="PPRG-test")
        cfg=read_json(ROOT/"settings.json")
        self.revision="2.3"
        self.auto_cross=cfg.get("auto_cross",False)
        self.auto_reading=cfg.get("auto_reading",False)
        self.reading=tuple(cfg.get("reading",(1.,.07,1.7)))
        self.options={k:Tuning(**cfg[k]) for k in ("raw","planned","fast","deep")}

    def __enter__(self):
        return self

    def __exit__(self,*_):
        self.close()

    def close(self):
        with self.lock:
            self.desk.clear()
            self.engine=None
            self.baseline=None
            self.helper=None
            self.closed=True

    def _current(self):
        if self.closed:
            raise IntegrityError("本次会话已关闭。")
        db=open_db(self.run/"catalog.sqlite",readonly=True)
        try:
            check=dict(db.execute("SELECT key,value FROM settings WHERE key IN ('generation','fingerprint','root','space')"))
            s=self.snapshot
            if check!=dict(generation=str(s.generation),fingerprint=s.fingerprint,root=str(s.root),space=s.space):
                self.desk.clear()
                raise IntegrityError("索引版本已改变，请重新打开后检索。")
        finally:
            db.close()

    def _check_version(self,packet_id):
        saved=self.desk.get(packet_id)
        if saved.get("ledger") is not None:
            with state(self.run,self.snapshot) as (_,history):
                if saved["ledger"]!=history.version():
                    raise IntegrityError("已登记新事项或日期已变化，请重新查阅原文。")
        return saved

    def _baseline(self,req):
        if not self.sample or req.restrict_to or req.domain not in ("",self.snapshot.space):
            raise IntegrityError("原版 BM25 对照仅供完整的冻结样本。")
        first=self.baseline is None
        if first:
            from study.control import check_files,load_control
            check_files()
            self.baseline=load_control("bm25")
        started=time.perf_counter()
        p=make_plan(req,self.snapshot.space,expand=False)
        rows=self.baseline(req.question,req.terms)["hits"]
        hits=[]
        for source in rows:
            d=source["doc_id"]
            note=self.snapshot.notes[d]
            a,b=source["start"],source["end"]
            if a<=note.front_end or not self.snapshot.current(d):
                continue
            hit=note.hit(a,b,ref=f"S{len(hits)+1}",rank=source["rank"],role_hint=self.engine.meta[d].role,
                         source_space=self.snapshot.space,flags=cues(source["text"]),validity=validity(note),
                         location=self.engine.graph.location(d,a) if self.engine.graph else None,memory_ids=[])
            if hit["text"]!=source["text"]:
                raise IntegrityError("对照原文有变化。")
            hits.append(hit)
        return dict(space=self.snapshot.space,snapshot=self.snapshot.fingerprint,mode=p.mode,
                    requested_mode=req.mode,plan=p.public(),notice="普通检索只按原句和可选关键词查找。",hits=hits,
                    diagnostics=dict(memory=[],semantic=False,rerank=False,initial_build=first,changed_files=[]),
                    warnings=[],elapsed_ms=round(1000*(time.perf_counter()-started),3))

    def _search(self,args):
        params(args,("question",),("terms","mode","facets","domain","restrict_to","use_memory","method","brief","supplement","mark_cursor","cross_sources"))
        brief=args.get("brief",False)
        if type(brief) is not bool:
            raise ValueError("brief 只能为布尔值。")
        extra=args.get("supplement",False)
        if type(extra) is not bool:
            raise ValueError("supplement 只能为布尔值。")
        method=args.get("method","vaks")
        cursor=args.get("mark_cursor")
        if "mark_cursor" in args and (not isinstance(cursor,str) or len(cursor)!=64
                or not args.get("use_memory") or not args.get("supplement",True)
                or method=="bm25" or brief):
            raise ValueError("翻阅标记需开启参考标记，使用上次完整查找返回的翻页编号。")
        if method not in ("vaks","bm25","fast","deep","standard","bilingual","reading","classic"):
            raise ValueError("未知检索方式。")
        from .cross import likely_multi
        cross=args.get("cross_sources",False)
        if type(cross) is not bool or (cross and method=="bm25"):
            raise ValueError("跨文件检索需要 VAKS 和布尔开关。")
        start=time.perf_counter()
        req=Request(**{"use_memory":False,**{k:v for k,v in args.items() if k not in ("method","brief","supplement","mark_cursor","cross_sources")}})
        if "cross_sources" not in args:
            cross=(self.auto_cross and method=="vaks" and not brief and "supplement" not in args
                   and not cursor and likely_multi(req.question))
        req,assist=self.helper.prepare(req,"vaks" if method in ("reading","classic") else method)
        view=None
        if method=="bm25":
            with state(self.run,self.snapshot) as (_,history):
                version=history.version()
            out=self._baseline(req)
            out["ledger"]=version
        else:
            profile=("fast" if req.automatic_terms else "planned" if req.terms else "raw")
            if method in ("fast","deep"):
                profile=method
            opt=self.options[profile]
            if req.automatic_terms and (method=="reading" or (method=="vaks" and self.auto_reading)):
                opt=replace(opt,reading=self.reading)
            if opt.rerank_k and self.engine.reranker is None:
                from .rerank import Reranker
                try:
                    self.engine.reranker=Reranker()
                except (OSError,ImportError,RuntimeError,IntegrityError):
                    pass  # search() marks the fallback explicitly.
            from .reviewed import ReviewMap
            with state(self.run,self.snapshot) as (fb,history):
                version=history.version()
                view=ReviewMap(history,req)
                out=self.engine.search(req,options=opt,feedback=view.memory(fb) if req.use_memory else None)
                view.apply(out,self.engine)
                if view.date_scope and view.date_scope.warning:
                    out["scope_warning"]=view.date_scope.warning
                if out["diagnostics"]["memory"] or extra or cursor or cross:
                    from .supplement import complete
                    follow=req
                    if (cross and not req.terms and not req.automatic_terms and method=="vaks" and out["hits"] and out["mode"]!="history"
                            and not out["diagnostics"]["memory"] and self.engine.dense is not None):
                        follow,extra_info=self.helper.prepare(req,"bilingual")
                        out["diagnostics"]["cross_assistance"]=extra_info
                    complete(out, self.engine, follow, view,
                             marked=args.get("supplement",True), related=extra and not brief, cursor=cursor,
                             cross=cross,automatic="cross_sources" not in args)
                if version!=history.version():
                    raise IntegrityError("查询期间有新登记，请重试。")
                out["ledger"]=version
            out["profile"]=profile
            out["diagnostics"]["reading"]=any(opt.reading)
        info=out["diagnostics"]
        info["assistance"]=assist
        if assist["source"] in ("failed","empty"):
            out["warnings"].append("本机未产生可用的英文检索词，已用原问查找。")
        info["memory_state"]=("unavailable" if method=="bm25" else
                "off" if not req.use_memory else "applied" if info["memory"] else
                "suggested" if info.get("suggested_marks") else "unmatched")
        out["query_key"]=query_key(req)
        from .disclosure42 import filter_search
        filter_search(self,out)
        if brief:
            from .brief import limit_display
            limit_display(out,method,view,req.question)
        # Issue just once, after projecting the visible evidence and before returning it.
        packet=self.desk.issue(req.question,out,method=method)
        out["total_ms"]=round((time.perf_counter()-start)*1000,3)
        return {**out,**packet,"method":method,"question":req.question,"revision":self.revision}

    def _health(self):
        s=self.snapshot
        labels=sorted({k for note in s.notes.values() for k in domains(note,s.space)})
        db=open_db(self.run/"catalog.sqlite",readonly=True)
        try:
            created=db.execute("SELECT created_at FROM snapshots WHERE generation=?",(s.generation,)).fetchone()[0]
            origin=db.execute("SELECT value FROM settings WHERE key='source_kind'").fetchone()[0]
        finally:
            db.close()
        return dict(indexed_at=created,source_kind=origin,space=s.space,generation=s.generation,snapshot=s.fingerprint,documents=len(s.notes),
                    passages=len(self.engine.passages),semantic=self.engine.dense is not None,
                    domains=labels,read_only=self.read_only,sample=self.sample,revision=self.revision,
                    warnings=self.engine.warnings,local=True)

    def _suggestion(self,args):
        params(args,("packet_id","id","revision"))
        saved=self.desk.get(args["packet_id"])
        choice=next((v for v in saved["suggested_marks"] if v["id"]==args["id"]
                     and type(args["revision"]) is int and v["revision"]==args["revision"]),None)
        if choice is None:
            raise IntegrityError("只能查看本次检索给出的候选。")
        from .reviewed import ReviewMap
        req=Request(saved["question"],mode=saved["requested_mode"],domain=saved["domain"])
        with state(self.run,self.snapshot) as (fb,history):
            if saved["ledger"]!=history.version():
                raise IntegrityError("登记记录已改变，请重新搜索。")
            view=ReviewMap(history,req)
            current=view.memory(fb).recall(saved["question"],domain=saved["domain"],mode=req.mode,
                           query_key=saved["query_key"],diagnostics=True)
            old=next((r for r in current if r["id"]==args["id"] and r["revision"]==args["revision"]
                      and r["kind"]=="prefer" and r["match"]<1),None)
            coords=lambda a:(a["doc_id"],a["start"],a["end"])
            if old is None or list(map(coords,old["anchors"]))!=list(map(coords,choice["positions"])):
                raise IntegrityError("候选已撤销、过期或变化，请重新搜索。")
            if old["excluded_anchors"]:
                raise IntegrityError("候选中存在已降权的位置，需重新核对全文。")
            hits=[]
            for i,a in enumerate(old["anchors"],1):
                note=self.snapshot.verify(a)
                if saved["mode"] not in ("history","quote") and validity(note)!="no_explicit_exclusion":
                    raise IntegrityError("候选不在适用期内。")
                hits.append(note.hit(a["start"],a["end"],ref=f"S{i}",rank=i,source_space=saved["space"],
                              role_hint=self.engine.meta[a["doc_id"]].role,flags=cues(note.excerpt(a["start"],a["end"])),
                              validity=validity(note),review_barriers=view.bounds(a),memory_ids=[]))
        result={k:saved[k] for k in ("ledger","query_key","space","snapshot","mode","requested_mode")}
        result.update(plan=make_plan(req,saved["space"]).public(),hits=hits)
        packet=self.desk.issue(req.question,result,method="suggestion")
        return {**result,**packet,"method":"suggestion","question":req.question,
                "notice":"这些是相似问题的旧位置。可核对后再标记，本次尚未改变排序。"}

    def _mark(self,args):
        params(args,("packet_id","sources","confirmed","kind"),("ttl_days","renew"))
        if args["confirmed"] is not True or not isinstance(args["sources"],list) or not 1<=len(args["sources"])<=16:
            raise IntegrityError("请明确确认要标记的原文。")
        original=self.desk.get(args["packet_id"])
        anchors=[self.desk.resolve(args["packet_id"],source) for source in args["sources"]]
        with state(self.run,self.snapshot,write=True) as (fb,history):
            def guard():
                if original.get("ledger")!=history.version():
                    raise IntegrityError("登记有变化，请先重新搜索。")
            return fb.remember(original["question"],anchors,mode=original["requested_mode"],
                  domain=original["domain"],confirmed=True,kind=args["kind"],
                  ttl_days=args.get("ttl_days"),renew=args.get("renew",False),query_key=original["query_key"],guard=guard)

    def _reposition(self,args,save):
        from .reviewed import ReviewMap
        from .planning import classify
        if save:
            params(args,("packet_id","confirmed"))
            saved=self._check_version(args["packet_id"])
            if args["confirmed"] is not True or saved["method"]!="repair" or not saved.get("repair"):
                raise IntegrityError("请先查看并确认原文新位置。")
            mark=saved["repair"]
        else:
            params(args,("id","revision"))
            mark=args
        with state(self.run,self.snapshot,write=save) as (fb,history):
            version=history.version()
            old_context=[]
            def safe(row,old):
                from .positions import previous_context
                old_context.extend(previous_context(self.run,self.snapshot,old))
                if save and (saved["ledger"]!=history.version() or
                             row["id"]!=mark["replacement"]):
                    raise IntegrityError("标记或登记有变化，请重新核对。")
                req=Request(row["cue"],mode=row["mode"],domain=row["domain"])
                view=ReviewMap(history,req)
                if any(view.overlaps(a) or validity(self.snapshot.notes[a["doc_id"]])!="no_explicit_exclusion"
                       for a in row["anchors"]):
                    raise IntegrityError("位置涉及失效或有冲突的资料，请重新查找。")
            row=fb.reposition(mark["id"],mark["revision"],confirm=save,guard=safe)
            if save:
                return dict(replaced=mark["id"],mark=row)
            req=Request(row["cue"],mode=row["mode"],domain=row["domain"])
            hits=[]
            contexts=[]
            for i,a in enumerate(row["anchors"],1):
                note=self.snapshot.verify(a)
                hits.append(note.hit(a["start"],a["end"],ref=f"S{i}",source_space=self.snapshot.space,
                                     flags=cues(note.excerpt(a["start"],a["end"])),role_hint=self.engine.meta[note.doc_id].role))
                x,y=max(note.front_end+1,a["start"]-3),min(len(note.lines),a["end"]+3)
                contexts.append(note.hit(x,y))
            result=dict(ledger=version,repair={**args,"replacement":row["id"]},
                mode=classify(req.question,req.mode),requested_mode=req.mode,plan=make_plan(req,self.snapshot.space).public(),
                hits=hits,snapshot=self.snapshot.fingerprint,space=self.snapshot.space,query_key=row.get("query_key",""))
            receipt=self.desk.issue(req.question,result,method="repair")
            return dict(question=req.question,kind=row["kind"],hits=hits,contexts=contexts,previous=old_context,**receipt)

    def _revoke(self,args):
        params(args,("id","revision","confirmed"))
        if args["confirmed"] is not True or type(args["revision"]) is not int:
            raise IntegrityError("请重新核对要撤销的标记。")
        with state(self.run,self.snapshot,write=True) as (fb,_):
            return fb.revoke(args["id"],expected_revision=args["revision"])

    def _review(self,args,save=False):
        from . import intake
        params(args,("packet_id","source","edits","confirmed"),("replaces","withdraw"))
        if args["confirmed"] is not True or not isinstance(args["edits"],dict):
            raise IntegrityError("需要逐项复核原文和登记信息。")
        row=self.desk.resolve(args["packet_id"],args["source"])
        saved=self.desk.get(args["packet_id"])
        edits=args["edits"]
        if edits.get("domain")!=saved["domain"]:
            raise IntegrityError("不能从其他领域登记。")
        literal=edits.get("value")
        dates,_=intake._dates(row["text"])
        if len(dates)==1 and literal and dates[0]["iso"]==literal:
            literal=dates[0]["raw"]
        candidate=intake.register(self.snapshot,row["doc_id"],start=row["start"],end=row["end"],
                        text=row["text"],field=edits.get("field"),value=literal)
        withdraw=args.get("withdraw",False)
        targets=args.get("replaces",[])
        if (type(withdraw) is not bool or not isinstance(targets,list) or len(targets)>16 or
            any(not isinstance(t,str) for t in targets) or len(set(targets))!=len(targets)):
            raise IntegrityError("请明确选择原登记。")
        if withdraw:
            event=intake.withdrawal(self.snapshot,candidate,edits=edits,targets=targets)
        else:
            event=intake.review(self.snapshot,candidate,edits=edits,confirmed=True)
            if targets:
                if event["status"]!="confirmed":
                    raise IntegrityError("待核线索不能替代旧记录。")
                event["supersedes"]=sorted(targets)
                event["id"]="change-"+digest(canonical(event))
        result=dict(event=event,saved=False)
        if not save:
            with state(self.run,self.snapshot) as (_,timeline):
                timeline.check_user_event(event)
                result["linked_targets"]=timeline.linked_targets(event)
        if save:
            with state(self.run,self.snapshot,write=True) as (_,timeline):
                if saved.get("ledger") is None:
                    raise IntegrityError("本次检索没有登记版本，无法写入。")
                result.update(summary=timeline.add([event],expected_version=saved["ledger"]),saved=True)
        return result

    def invoke(self,name:str,args:dict) -> dict:
        if not isinstance(name,str) or not isinstance(args,dict):
            raise ValueError("操作格式有误。")
        with self.lock:
            self._current()
            if self.read_only and name not in READ_OPS:
                raise IntegrityError("只读会话禁止此操作。")
            if name in ('marks','links','entries','impact','repair_preview','repair_mark',
                        'suggestion','preview','record'):
                from .disclosure42 import raw_boundary
                raw_boundary(self.run,self.snapshot)
            if name=="health":
                params(args)
                return self._health()
            if name=="search":
                return self._search(args)
            if name in ("expand","check","mark","preview","suggestion","card"):
                self._check_version(args.get("packet_id"))
            if name=="expand":
                params(args,("packet_id","ref"),("before","after","direction"))
                return self.desk.read(**args)
            if name=="check":
                params(args,("packet_id","claims"))
                return self.desk.check(**args)
            if name=="timeline":
                params(args,("domain","subject","field"),("effective_on","known_on"))
                from .disclosure42 import read_timeline
                return read_timeline(self,args)
            if name=="card":
                params(args,("packet_id",),("sources",))
                from .notes import excerpt_card
                return {"markdown":excerpt_card(self.desk,graph=self.engine.graph,**args)}
            if name=="suggestion":
                return self._suggestion(args)
            if name=="mark":
                return self._mark(args)
            if name in ("repair_preview","repair_mark"):
                return self._reposition(args,name=="repair_mark")
            if name=="revoke":
                return self._revoke(args)
            if name=="marks":
                params(args,(),("domain",))
                with state(self.run,self.snapshot) as (fb,_):
                    data=fb.status(**args)
                    data["titles"]={a["doc_id"]:self.snapshot.notes[a["doc_id"]].title
                        for item in data["active"]+data["pending"] for a in item["anchors"]
                        if a["doc_id"] in self.snapshot.notes}
                    return data
            if name=="links":
                params(args)
                return self.engine.graph.audit()
            if name=="entries":
                params(args)
                with state(self.run,self.snapshot) as (_,history):
                    rows=history.export()
                    replaced=history.replaced_ids(rows)
                    return dict(events=[dict(r,replaced=r["id"] in replaced) for r in rows],
                                version=history.version())
            if name=="impact":
                params(args)
                with state(self.run,self.snapshot) as (_,history):
                    return history.impact()
            if name in ("preview","record"):
                return self._review(args,save=name=="record")
            raise ValueError("不支持此操作。")

