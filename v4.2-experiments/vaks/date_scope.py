"""Conservative date routing for requests about a registered subject and field.

A bare calendar day asks what applied then using today's ledger. An explicit
knowledge cutoff alone asks what the ledger supported *on that day*. Never
guess a year, choose between dates, or apply these rules to document lookups.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import re

from .language import norm, numbers


@dataclass(frozen=True)
class DateScope:
    effective_on: str = ""
    known_on: str = ""
    warning: str = ""


_DAY = re.compile(
    r"(?<![a-z0-9])([0-9]{4})\s*(?:年\s*([0-9]{1,2})\s*月\s*([0-9]{1,2})\s*[日号]"
    r"|([-./])\s*([0-9]{1,2})\s*\4\s*([0-9]{1,2}))(?![0-9a-z]|[-./][0-9])")
_PARTIAL = re.compile(r"(?:19|20)\d{2}\s*年|\d{1,2}\s*月\s*\d{1,2}\s*[日号]|"
                      r"\d{4}\s*[-./]\s*\d{1,2}\s*[-./]\s*\d{1,2}")
# A cutoff includes the complete local day. Treat open-ended ranges and
# ambiguous "before / after" separately, never as an inclusive upper bound.
_KNOWN = re.compile(
    r"(?:截至|截止到|(?:登记|录入|记入|记录|已知|所知|获知)\s*"
    r"(?:(?:截止|截至)(?:日期|日)?|(?:日期|日)?\s*(?:到|至|不晚于|不迟于|最晚到|最晚至)|日期|日)"
    r"|known[_ ](?:on|by)|recorded (?:by|through)|as of)"
    r"\s*(?:为|是|到|至|[:=])?\s*$")
_AFTER = re.compile(
    r"^\s*(?:时|为止|当天)?\s*(?:当时)?\s*"
    r"(?:已知|所知|所掌握|(?:已经|已)(?:登记|录入|记录|记入|获知|入账)|"
    r"(?:为|作为)?(?:登记|录入)(?:为止|截止(?:日)?\s*(?:[,。;?]|$)))")
_LOWER_OR_OPEN = re.compile(r"(?:早于|(?<!不)晚于|(?<!不)迟于|不早于|从|自|before|after|since)\s*$")
_RELATIVE = re.compile(r"^\s*(?:的)?(?:[之以]?[前后]|起(?:算|至|的|[ ,。;?]|$)|至|到)")
_COMPARE = re.compile(r"比较|比对|对比|对照|分别|区别|相同|不同|沿革|历次|变化|变迁|新旧|前后|"
                      r"版本|原话|原文|逐字|录音|转录|回放|源文件|(?:和|与|跟|到|至|及)(?:今天|现在|目前)|compare|quote|history")
_TIME = re.compile(r"(?:\d{1,2}\s*:\s*\d{2}|[0-9一二三四五六七八九十两]{1,3}\s*(?:点钟|时整)|"
                   r"(?:上午|中午|下午|晚上|凌晨|早上)\s*[0-9一二三四五六七八九十两]{1,3}\s*[时点])")
_CAUTION = "日期或用途不明确，未按今天的登记作答。请分开查询，注明完整适用日和登记截止日。"


_NOW = re.compile(r"现在|目前|现行|当前|当下|如今|今天|今日|此刻|最新|\b(?:now|today|current(?:ly)?)\b")
_TEMPORAL = re.compile(r"截至|截止到|适用|生效|当时|那天|那时|当天|已知|登记|录入|记入|所知|获知|"
                       r"记录(?:到|至|截止)|before|after|since|known[_ ]by|recorded (?:by|through)|"
                       r"(?:按|以|自|从)\s*\d{4}|known[_ ]on|effective[_ ]on|as of")
_SPLIT = re.compile(r"[,。;!?()\n]|[.]\s+|但是?|不过|可是|然而|(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])")
_PRESENT = re.compile(r"(?:" + _NOW.pattern + r")\s*(?:适用|生效)")


def _time_instruction(text):
    # "目前适用" describes today's situation, unlike "按某日生效".
    return _TEMPORAL.search(_PRESENT.sub(" ", text))


def current_clause(question, mentions):
    """A separate, explicit present-tense request need not inherit a document date.

    Both the name and field must be inside the undated clause. Do not discard
    instructions about a cutoff or a comparison in another clause.
    """
    text = numbers(norm(question))
    if _COMPARE.search(text) or _time_instruction(text):
        return False
    for clause in _SPLIT.split(text):
        if _NOW.search(clause) and not (_DAY.search(clause) or _PARTIAL.search(clause)) and mentions(clause):
            return True
    return False


def parse_scope(question: str, today: str) -> DateScope | None:
    text = numbers(norm(question))
    days = list(_DAY.finditer(text))
    if not days and not _PARTIAL.search(text):
        return None
    if _COMPARE.search(text):
        return DateScope(warning="本次只查原文或比对多个时点，未选定单一登记值。")
    if _NOW.search(text) and not _time_instruction(text):
        # The caller may still identify an independent, explicitly current clause.
        # Otherwise never silently choose an old day when the request says "now".
        return DateScope(warning=_CAUTION)
    if _TIME.search(text):
        return DateScope(warning="登记查询只能精确到日，不能把整天登记当成某个时刻已知的内容。")
    if not days or len(days) > 2 or _PARTIAL.search(_DAY.sub(" ",text)):
        return DateScope(warning=_CAUTION)
    parsed = []
    for i, m in enumerate(days):
        y, month, d, _, month2, d2 = m.groups()
        try:
            iso = date(int(y), int(month or month2), int(d or d2)).isoformat()
        except ValueError:
            return DateScope(warning=_CAUTION)
        left = text[days[i-1].end() if i else 0:m.start()]
        right = text[m.end():days[i+1].start() if i+1<len(days) else None]
        if _LOWER_OR_OPEN.search(left) or _RELATIVE.search(right):
            return DateScope(warning="日期范围不明确。请指定单一适用日和登记截止日，截止日包含当天。")
        if (re.search(r"(?:编号|单号|文号|文件名|发布日期|截止日期|截止日|日期是|日期为)\s*[:为是]?\s*$",left)
                and not _KNOWN.search(left)) or re.match(r"\s*(?:的)?(?:通知|公告|邮件|文件|文档|原件)",right):
            return DateScope(warning=_CAUTION)
        known = bool(_KNOWN.search(left) or _AFTER.search(right))
        parsed.append((iso, known))
    if len(parsed) == 1:
        effective, cutoff = parsed[0]
        known_then = re.search(r"当时(?:已知|所知|已登记|知道)|那时(?:已知|已登记)", text)
        known = effective if cutoff or known_then else today
    else:
        if parsed[0][1] == parsed[1][1]:
            return DateScope(warning=_CAUTION)
        effective = next(day for day, cutoff in parsed if not cutoff)
        known = next(day for day, cutoff in parsed if cutoff)
    if known > today:
        return DateScope(warning="登记截止日不能晚于今天，无法判断未来会登记什么。")
    return DateScope(effective, known)
