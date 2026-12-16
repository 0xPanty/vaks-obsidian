"""Portable Markdown evidence cards. Fenced source text remains inert in the note."""
from __future__ import annotations
import re
from datetime import datetime
from .common import VAULT_TIMEZONE,VAULT_TZ,IntegrityError,simple_id


def literal(text):
    size=max([2]+[len(v) for v in re.findall(r"~+",text)])+1
    fence="~"*size
    return f"{fence}text\n{text}\n{fence}"


def excerpt_card(desk,packet_id,sources=None,*,graph=None):
    receipt=desk.get(packet_id)
    if sources is None:
        sources=[dict(ref=h["ref"]) for h in receipt["hits"]]
    if not isinstance(sources,list) or not 1<=len(sources)<=16:
        raise IntegrityError("请先选择需要留存的原文。")
    selected=[desk.resolve(packet_id,h) for h in sources]
    now=datetime.now(VAULT_TZ).isoformat(timespec="seconds")
    result=["---","type: vaks-evidence","status: pending","created: "+now,
            "snapshot_sha256: "+receipt["snapshot"],"---","","# 查阅摘录","",
            "> 仅保存本次所见原文。先核对上下文、时点和原件，勿把摘录当成已确认的结论。","",
            "## 原问题","",literal(receipt["question"]),"",
            "## 待核对的内容",""]
    for i,row in enumerate(receipt["checklist"],1):
        result.extend([f"- [ ] 第 {i} 项","",literal(row["request"]),""])
    for h in selected:
        title=h["ref"] if re.fullmatch("S[0-9]+",h["ref"]) else "原文"
        result.extend([f"## {title} · 第 {h['start']} 至 {h['end']} 行","",
                       literal(h["relative_path"]),""])
        if h.get("check_related_change"):
            result.extend(["> 同次查阅还发现了变更线索。请核对新通知和适用日期。",""])
        if any(a<=h["end"] and b>=h["start"] for a,b in h.get("review_barriers",[])):
            result.extend(["> 同一处原文还涉及失效或存疑的记录。请逐项核对当前适用范围。",""])
        if graph:
            location=graph.location(h["doc_id"],h["start"])
            link=location.get("wikilink")
            if link and link.startswith("[[") and link.endswith("]]") and not re.search(
                    r"[\r\n\x00-\x1f<>{}\x60\[\]\\!|]",link[2:-2]):
                result.extend([link,""])
        result.extend([literal(h["text"]),"","文档编号和校验值","",literal(
                "\n".join((simple_id(h["doc_id"]),h["source_sha256"],h["excerpt_sha256"]))),""])
    result.extend(["## 我的判断","","- [ ] 已核对原文和适用范围","- [ ] 已核对当前是否有更正或例外",
                   "","记录时区 "+VAULT_TIMEZONE,""])
    return "\n".join(result)

