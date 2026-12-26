"""Boundaries on how an archived source may be used. No automatic promotion."""
from __future__ import annotations
from .common import VAULT_TZ
from datetime import date, datetime
import re

from .language import norm
from .vault import Note


def declared_domains(note: Note) -> frozenset[str]:
    labels=note.meta.get("domain",[])
    if isinstance(labels,str):
        labels=[labels]
    return frozenset(s.strip() for s in labels if s.strip())


def domains(note: Note,space:str) -> frozenset[str]:
    return declared_domains(note) or frozenset([space])


def validity(note: Note, on: date|None = None) -> str:
    """Only explicit metadata can mark a file out of date. A title is not a receipt."""
    on = on or datetime.now(VAULT_TZ).date()
    if any(k in note.meta and not isinstance(note.meta[k],str)
           for k in ("status","valid_from","valid_to","effective")):
        return "dates_uncertain"
    state = norm(str(note.meta.get("status",""))).strip()
    if state in {"retracted","withdrawn","deleted","revoked","撤销","撤回","已撤回","废止"}:
        return "retracted"
    if state in {"expired","archived","superseded","obsolete","历史","旧版","已过期","作废","已替代"}:
        return "superseded"
    try:
        start=note.meta.get("valid_from",note.meta.get("effective"))
        end=note.meta.get("valid_to")
        first=date.fromisoformat(start) if start else None
        last=date.fromisoformat(end) if end else None
        if first and last and last<=first:
            return "dates_uncertain"
        if first and on<first:
            return "scheduled"
        if last and on>=last:
            return "expired"
    except (TypeError,ValueError):
        return "dates_uncertain"
    if state in {"draft","proposal","pending","suggestion","草拟","待核","草稿","初稿","提议","候选"}:
        return "draft"
    return "no_explicit_exclusion"


UNUSABLE = frozenset({"retracted","superseded","scheduled","expired","dates_uncertain"})
LEADS = frozenset({"transcript","index","draft","summary","archive","note"})


def exclusion(status:str, mode:str) -> bool:
    return status in UNUSABLE and mode in {"requirements","current"}


def cues(text: str) -> list[str]:
    # Navigation labels, not facts. A whole-file status still wins over a snippet.
    flags=[]
    for label,pattern in (
        ("possible_limit",r"未能|未见|没[有能]|未核|不代表|待核|未确认|未知|缺失|尚缺|待補|待补|缺件|缺原件|待查|无法|不能确认|尚未|unverified|not (yet|known|available)|pending"),
        ("self_report",r"用户(确认|自述|表示|说|反馈)|本人(自述|表示)|据本人|我[已说]|自述|self.report"),
        ("possible_supersession",r"旧[稿版本]|已废[止弃]|原定|作废|已替[换代]|更正|撤销|supersed|withdrawn|retract"),
        ("transcription",r"机器[听稿]|未回听|未人工|转录|逐字稿|听写|ASR|transcript"),
        ("draft",r"草案|建议稿|讨论稿|初稿|草稿|待确认|待讨论|draft|proposal"),
    ):
        if re.search(pattern,text,re.I):
            flags.append(label)
    return flags

