"""Command-line entry point. No installation or model download on use."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import sys
from .common import DEFAULT_RUN,DEFAULT_DATA,IntegrityError,read_json


def emit(obj):
    print(json.dumps(obj,ensure_ascii=False,allow_nan=False,indent=2))


def parser():
    p=argparse.ArgumentParser(description="VAKS · 本地原文检索和查证工具")
    p.add_argument("--run",type=Path,default=DEFAULT_RUN,help="索引和使用记录目录，与资料分开")
    sub=p.add_subparsers(dest="cmd",required=True)
    init=sub.add_parser("index",help="只读同步 Markdown，首次建库或笔记变化后运行")
    init.add_argument("--folder",type=Path)
    init.add_argument("--space")
    init.add_argument("--semantic",action="store_true",help="增量准备离线语义索引")
    init.add_argument("--threads",type=int,default=2)
    init.add_argument("--allow-large-removal",action="store_true",help="确认资料库中大批文件已移除")
    search=sub.add_parser("search",help="查原文，默认不读取个人标记")
    search.add_argument("question")
    search.add_argument("--method",choices=("vaks","deep","fast","bm25","standard","bilingual","reading","classic"),default="vaks")
    search.add_argument("--mode",choices=("auto","current","requirements","quote","history","explain"),default="auto")
    search.add_argument("--terms",default="")
    search.add_argument("--facet",action="append",default=[])
    search.add_argument("--doc",action="append",default=[])
    search.add_argument("--domain",default="")
    search.add_argument("--memory",action="store_true")
    search.add_argument("--cross-sources",action=argparse.BooleanOptionalAction,default=None,
                        help="保留首批结果，同时至多跨文件补读三段")
    search.add_argument("--format",choices=("text","json","markdown"),default="text")
    tl=sub.add_parser("timeline",help="查已登记的决定和状态")
    for field in ("domain","subject","field"):
        tl.add_argument(field)
    tl.add_argument("--effective-on",help="哪一天适用")
    tl.add_argument("--known-on",help="截至哪一天已经登记")
    sub.add_parser("health",help="检查版本、文档、可用的检索方式")
    sub.add_parser("impact",help="检查来源变动影响哪些已登记事项")
    sub.add_parser("links",help="核对索引内的本地链接")
    marks=sub.add_parser("marks",help="查看已确认位置和失效原因")
    marks.add_argument("--domain")
    export=sub.add_parser("backup",help="备份 Markdown 和标记、时间线。附件需另行保留")
    export.add_argument("dest",type=Path)
    export.add_argument("--include-history",action="store_true",help="含失效引用对应的旧版全文，可能含已删除资料。只用于确需保留的历史。")
    restore=sub.add_parser("restore",help="恢复为新目录中的冻结副本")
    restore.add_argument("bundle",type=Path)
    restore.add_argument("dest",type=Path)
    for name in ("events","history"):
        e=sub.add_parser(name,help="查看已登记事项" if name=="events" else "查看笔记变更轨迹")
        if name=="history":
            e.add_argument("doc_id")
    ui=sub.add_parser("ui",help="打开仅限本机的试用界面")
    ui.add_argument("--no-browser",action="store_true")
    ui.add_argument("--auto-cross",action="store_true",help="仅本次会话尝试自动跨文件补读")
    ui.add_argument("--idle",type=int,default=1800)
    return p


def driver(a):
    if a.cmd=="ui":
        from .webapp import serve
        return serve(a.run,open_browser=not a.no_browser,idle=a.idle,auto_cross=a.auto_cross)
    if a.cmd=="index":
        from .indexing import index
        if a.folder is None:
            if a.space:
                raise ValueError("自选资料请同时给出 --folder 和 --space。")
            folder,space,frozen=DEFAULT_DATA,"PPRG-test",True
            # An existing custom run always refreshes its own bound vault.
            if (a.run/"catalog.sqlite").is_file():
                from .common import open_db
                db=open_db(a.run/"catalog.sqlite",readonly=True)
                try:
                    state=dict(db.execute("SELECT key,value FROM settings"))
                finally:
                    db.close()
                if state.get("root"):
                    folder,space,frozen=Path(state["root"]),state["space"],state["source_kind"]=="frozen"
        else:
            if not a.space:
                raise ValueError("自选资料需要 --space。")
            folder,space,frozen=a.folder,a.space,False
        result=index(folder,a.run,space=space,frozen=frozen,semantic=a.semantic,threads=a.threads,
                     allow_large_removal=a.allow_large_removal)
        result["sync"].pop("changes",None)
        emit(result)
        return
    if a.cmd in ("backup","restore"):
        from .portable import backup,restore
        emit(backup(a.run,a.dest,include_history=a.include_history) if a.cmd=="backup" else restore(a.bundle,a.dest))
        return
    from .workspace import Workspace,state
    need_model=a.cmd in ("health","search") and getattr(a,"method","") not in ("fast","bm25")
    with Workspace.open(a.run,semantic="auto" if need_model else "off") as ws:
        if a.cmd in ('history','links','marks','events','impact'):
            from .disclosure42 import raw_boundary
            raw_boundary(ws.run,ws.snapshot)
        if a.cmd=="search":
            query=dict(question=a.question,terms=a.terms,method=a.method,domain=a.domain,
                       facets=a.facet,mode=a.mode,restrict_to=a.doc,use_memory=a.memory)
            if a.cross_sources is not None:
                query["cross_sources"]=a.cross_sources
            result=ws.invoke("search",query)
            if a.format=="json":
                emit(result)
            elif a.format=="markdown":
                from .notes import excerpt_card
                print(excerpt_card(ws.desk,result["packet_id"],graph=ws.engine.graph))
            else:
                print(result["plan"]["mode_label"],"·",result["notice"])
                for note in result["warnings"]:
                    print("提示",note)
                for hit in result["hits"]:
                    print(f"\n[{hit['ref']}] {hit['relative_path']} · 第 {hit['start']}–{hit['end']} 行")
                    print(hit["text"])
            return
        if a.cmd in ("timeline","health"):
            payload={k:v for k,v in vars(a).items() if k not in ("run","cmd")}
            emit(ws.invoke(a.cmd,payload))
        elif a.cmd=="history":
            from .common import open_db
            from .vault import Catalog
            db=open_db(a.run/"catalog.sqlite",readonly=True)
            try:
                emit(Catalog(db,readonly=True).history(a.doc_id))
            finally:
                db.close()
        elif a.cmd=="links":
            emit(ws.engine.graph.audit())
        else:
            with state(ws.run,ws.snapshot) as (fb,tl):
                if a.cmd=="marks":
                    emit(fb.status(domain=a.domain))
                elif a.cmd=="events":
                    emit(tl.export())
                else:
                    emit(tl.impact())


if __name__=="__main__":
    os.umask(0o077)
    try:
        driver(parser().parse_args())
    except (ValueError, OSError, RuntimeError) as e:
        print("未完成，"+str(e),file=sys.stderr)
        sys.exit(2)

