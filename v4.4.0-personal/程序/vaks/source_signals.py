"""Source labels and Markdown review signals shared by the Wiki and research tools."""
from __future__ import annotations

import re
import unicodedata

import yaml

from .blocks import HEADER
from .cellproof import markup_lines
from .language import norm, terms
from .links import _visible
from .policy import cues, validity
from .vault import _MetadataLoader

def _label(value):
    return ''.join(c for c in unicodedata.normalize('NFKC', norm(value)).casefold() if c.isalnum())


def labels(note):
    for k in ('kind','type'):
        values = note.meta.get(k, [])
        for v in values if isinstance(values,list) else [values]:
            if isinstance(v,str):
                yield _label(v)


FICTION = {'script','fiction','roleplay','剧本','劇本','小说','虚构','设定','世界观'}
CONTEXT = {'memoir','transcript','recollection','memory','opinion','回忆','转录','口述','观点'}
PENDING_WORDS = ('待确认','待確認','待核','尚未确定','有待查证','仍需核实','待核实',
                 '待补','待補','待查','未决','未定')
PENDING = {'pending','question','unresolved','问题',*map(_label,PENDING_WORDS)}
DERIVED = {'answer', 'assistant', 'generated', 'ai', 'inference', 'proposal', 'summary',
           'candidate', 'model', '推论', '回答', '助手', '摘要', '提案',
           'derived', 'wiki', 'concept', 'analysis', 'synthesis', 'digest', 'skill',
           '概念', '分析', '知识页', '汇总', '导读', '成品', '推导',
           '概念页', '分析页', 'wikipage', 'skills', 'draft', '草稿', '初稿'}
MACHINE = {who + what for who in ('ai', 'model', 'machine', '模型', '机器')
           for what in ('generated', 'generatedtext', 'assistant', 'summary', 'answer',
                        'output', '生成', '生成内容', '回答', '摘要', '助手')}


def generated(note):
    if not note.front_end:
        return False
    try:
        fields = yaml.load('\n'.join(note.lines[1:note.front_end-1]), Loader=_MetadataLoader) or {}
    except (yaml.YAMLError, ValueError, RecursionError):
        return True
    if not isinstance(fields, dict):
        return True
    for key, value in fields.items():
        field = _label(str(key))
        if field in ('kind','type','origin','sourcekind','source','vaksorigin'):
            for v in value if isinstance(value,list) else [value]:
                if not isinstance(v,str):
                    return True
                label = _label(v)
                # "source" can also be an identifier, e.g. a journal called Summary.
                if label in MACHINE or label in ({'ai','assistant','助手'} if field=='source' else DERIVED):
                    return True
    return False


def kind(note):
    tags = set(labels(note))
    if generated(note):
        return 'derived'
    # Headings and open questions may narrow proof privileges, never grant
    # accuracy, irrelevance, authority or permission. Preserve the qualification
    # in the inspection rather than silently ignoring a missing prerequisite.
    if (tags & PENDING or _label(str(note.meta.get('status',''))) in PENDING
            or any(w in str(note.meta.get('title','')) for w in PENDING_WORDS)
            or any(w in raw for raw in note.lines[note.front_end:] for w in PENDING_WORDS)):
        return 'question'
    if tags & FICTION:
        return 'fiction'
    if tags & CONTEXT:
        return 'context'
    return 'original'


FILLER=frozenset(terms("english chinese sentence original text find exact lecture teacher help copy read version "
    "look question ask tell date example list file slide quote group project report ppt guideline course "
    "outline minute second time hour document data see need first paper source school class information"))
_STALE = re.compile(r"已撤[回销]|已过期|已废止|已失效|作废|已被替代|旧版|旧通知|"
                    r"\b(?:withdrawn|retracted|revoked|superseded|expired|obsolete)\b")
# Only explicit, document-wide declarations. A bus cancellation, quotation
# about an old notice, or an example does not revoke the surrounding notice.
_WHOLE = re.compile(
    r"^(?:#{1,6}\s+|[-+]\s+)?(?:\*\*|【|\[)?\s*(?:"
    r"(?:(?:本|此|这|整份)(?:份|则|篇|条)?(?:通知|公告|通告|公文|文件|文档|说明|规定|文|页|版本)|全文)"
    r"\s*(?:自?即日起|现|已经|已|正式|予以?|被){0,5}(?:撤回|撤销|废止|作废|失效|不再有效|无效|被替代)"
    r"|(?:this|the entire)\s+(?:notice|announcement|document|circular|policy)"
    r"\s+(?:(?:has been|is|was|hereby|now|officially)\s+)*(?:withdrawn|retracted|revoked|void|superseded|no longer valid)"
    r")\s*(?=$|[。.!！；;,，:：\]】*]|(?:as of|effective|since)\b)")
# In a new announcement, an explicit object after the withdrawal verb can
# identify the *older* rule. This does not override a whole-document marker.
_PRIOR = r"(?:旧|原|此前|先前|上次|前一)(?:版|份|则)?(?:通知|公告|通告|规[则定]?|安排|文件)"
_REVISES_PRIOR = re.compile(
    r"(?:撤回|撤销|废止|作废|替代|取代)\s*" + _PRIOR +
    r"|" + _PRIOR + r"[现已被]{0,4}(?:撤回|撤销|废止|作废|失效).{0,40}(?:改为|现行|调整为|新规|新通知)"
    r"|\b(?:withdraws?|retracts?|revokes?|supersedes?) (?:the )?(?:old|previous|prior) (?:notice|rule|policy)\b")
_GENERIC = FILLER | set(terms("通知 例外 除外 规定 原文 适用 条件 相关 内容 如果 要求 说明 时间 日期 必须 "
                              "请查 另见 参考 注意 文件 通用 报告 登记 需要 可以 资料 更新 更正 "
                              "notice new must only except exception unless required updated correction"))


def _words(text):
    return {w for w in terms(text) if len(w) >= 2 and not w.startswith(":")
            and not w[0].isnumeric() and w not in _GENERIC}


def _body_rows(note):
    """Read visible status markers before dropping mixed-markup evidence."""
    rows = dict(_visible(note))
    start = note.front_end
    blocked_level = None
    for i, (raw, risks) in enumerate(markup_lines(note.lines[start:]), start + 1):
        if i not in rows:
            continue
        shown = rows[i].replace("\0", " ")
        heading = HEADER.match(shown)
        folded = norm(shown).strip()
        if "删除线" not in risks and _WHOLE.match(folded):
            return {}, True
        bad = "draft" in cues(shown) or (_STALE.search(folded) and not _REVISES_PRIOR.search(folded))
        if heading and (not blocked_level or len(heading[1]) <= blocked_level):
            blocked_level = len(heading[1]) if bad else None
        if bad or blocked_level or risks or "\0" in rows[i] or "`" in raw:
            rows.pop(i, None)
    return rows, False


def document_withdrawn(note) -> bool:
    """Explicit whole-document withdrawal only. Keep all other validity checks."""
    return validity(note) in {"retracted", "superseded"} or _body_rows(note)[1]
