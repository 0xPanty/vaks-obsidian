"""Optional first-document view. Project ranked results before issuing evidence."""
from __future__ import annotations

import re
from .policy import UNUSABLE
from .language import norm


def _keep_all(out,method,view):
    info=out["diagnostics"]
    if method=="bm25":
        return "普通检索对照"
    if info.get("cross_sources"):
        return "正在对照多份资料"
    if out["mode"]=="history":
        return "沿革查询"
    if (out.get("reviewed") or info.get("withheld_spans") or info.get("unlocated_old_sources")
            or (view and (view.scope_notes or view.ambiguous_name or view.ambiguous))
            or any(h.get("review_status") or h.get("review_barriers") for h in out["hits"])):
        return "涉及登记、变更或名称歧义"
    if info.get("memory") or info.get("suggested_marks") or info.get("withheld_marks"):
        return "涉及个人标记"
    if info.get("changed_files") or any(h.get("validity") in UNUSABLE for h in out["hits"]):
        return "资料版本或适用期需核对"
    return ""


def limit_display(out,method,view,question):
    """A navigation entry has no excerpt, coordinates or citation identifier."""
    out.update(brief_applied=False,next_documents=[])
    reason=_keep_all(out,method,view)
    if not reason and re.search(
            r"更正|修订|改期|作废|延期|推迟|改动|变更|撤回|取消|例外|豁免|除外|另有规定|"
            r"分别对照|所有来源|全部通知|supersed|withdrawn|corrections?|exceptions?|exempt|"
            r"postpon|reschedul|revis(ed|ion)|cancel(l?ed|lation)|延迟|延后|顺延",norm(question)):
        reason="问题需要核对变更、例外或多份依据"
    if reason:
        out["brief_notice"]=f"{reason}，已保留本次全部检索结果。"
        return
    hits=out["hits"]
    if not hits:
        out["brief_notice"]="本次没有可展示的原文。"
        return
    first=hits[0]["doc_id"]
    visible=[]
    remaining={}
    for hit in hits:
        doc=hit["doc_id"]
        if doc==first:
            visible.append(hit)
        elif doc not in remaining:
            remaining[doc]={k:hit[k] for k in ("doc_id","relative_path","title")}
    if not remaining:
        out["brief_notice"]="仅命中一篇，已展示本次全部片段。"
        return
    # Only return a warning, never quote the hidden text or imply it has been read.
    if any("possible_supersession" in h.get("flags",[]) for h in hits if h["doc_id"]!=first):
        out["warnings"].append("未展开的候选中有版本变化提示。查现况前请展开全部结果，核对更正和日期。")
    # Both the selector and the review projection emit at most two hits per document.
    out.update(hits=visible,brief_applied=True,next_documents=list(remaining.values()),
               brief_notice=f"只展示首篇原文，另有 {len(remaining)} 篇未展开。核对变更、例外或多份资料时，请去掉 brief 完整重查。")
