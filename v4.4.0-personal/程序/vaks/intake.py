"""Local Markdown intake. No database writes, model calls or inferred authority."""
from __future__ import annotations
from .common import VAULT_TZ

import re
from datetime import date, datetime

from .common import IntegrityError, canonical, digest
from .timeline import _normalize, _recorded
from .vault import Note, Snapshot


_REQUIRED = ("domain", "subject", "field", "value", "role", "valid_from", "recorded_at")
_ALLOWED = {*_REQUIRED, "id", "status", "valid_to"}
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_MONTH = (r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
          r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?")
_DATES = re.compile(
    r"(?<!\d)(?:"
    r"(?P<ymd>\d{4}(?:年\d{1,2}月\d{1,2}[日号]?|[-./]\d{1,2}[-./]\d{1,2}))"
    rf"|(?P<english>(?:{_MONTH}\s+\d{{1,2}}|\d{{1,2}}\s+{_MONTH}),?\s+\d{{4}})"
    r"|(?P<partial>\d{1,2}月\d{1,2}[日号]?|\d{1,2}(?:/\d{1,2}(?:/\d{2,4})?|-\d{1,2}-\d{2,4})"
    r"|明天|今天|昨天|下周[一二三四五六日天]?|\b(?:tomorrow|yesterday|today|next week)\b)"
    r")(?!\d)", re.I)
# Capture the *literal*, including a scale, currency and both endpoints. No math.
_GAP = r"[ \t\u00a0\u3000]*"
_NUMBER = r"(?>\d+(?:[,，]\d+)*(?:\.\d+)?)"
_CN_SCALE = r"(?:[万萬][亿億]|[十百千万萬亿億兆])"
_EN_SCALE = r"(?:hundred|thousand|million|billion|trillion|mn|bn|[kmbt])(?![a-z])"
_SIZE = rf"(?:{_CN_SCALE}(?:{_GAP}{_NUMBER}{_GAP}{_CN_SCALE}){{0,4}}|{_EN_SCALE})"
_QUANTITY = rf"[-+−]?{_NUMBER}(?:{_GAP}{_SIZE})?"
_CODE = r"(?:HKD|USD|CNY|RMB|港币|港幣|港元|美元|人民币|人民幣)"
_PREFIX = rf"(?:HK\$|US\$|{_CODE}|[$¥￥])"
_SUFFIX = rf"(?:港元|美元|元|{_CODE})"
_BARE = rf"(?<![\d.,]){_QUANTITY}"
_MONEY = rf"(?:[-+−]?{_PREFIX}{_GAP}{_QUANTITY}(?:{_GAP}{_SUFFIX})?|{_BARE}{_GAP}{_SUFFIX})"
_RANGE = rf"{_GAP}(?:至|到|[-–—~～－]|to){_GAP}"
_AMOUNT = re.compile(
    rf"(?P<interval>{_MONEY}{_RANGE}(?:{_MONEY}|{_BARE})|{_BARE}{_RANGE}{_MONEY})"
    rf"|(?P<single>{_MONEY})", re.I)
_UNRESOLVED_TAIL = re.compile(
    rf"{_GAP}(?:[0-9a-z十百千万萬亿億兆]|[.，,]\d|[-–—~～－至到/每+±％%])", re.I)
_QUALIFIER = re.compile(
    r"每(?:位|人|名|月|年|季|周|週|日|天|次|份|件)|(?:或)?以[上下]|[约約达達近]|[≤≥<>]"
    r"|不(?:多于|多於|超过|超過|少于|少於)|至少|至多|\b(?:per|each|monthly|annually|yearly|"
    r"at least|at most|no more than|up to|about|approx(?:imately)?|between)\b", re.I)
_DEADLINE = re.compile(r"截止|截至|限期|到期|最迟|最遲|\b(?:deadline|due|no later than|submit by)\b", re.I)
_EFFECTIVE = re.compile(r"生效|施行|适用期|適用期|\b(?:effective|takes effect|valid from)\b", re.I)
_TIME = re.compile(
    r"\d{1,2}[:：]\d{2}(?:[:：]\d{2})?|(?:上午|下午|中午|正午|凌晨|午夜|傍晚|晚上|早上|午後|午后)|"
    r"[零〇一二三四五六七八九十两兩\d]{1,3}[点點时時](?:半|一刻|三刻|[零〇一二三四五六七八九十\d]{1,3}分?)?|"
    r"香港[时時][间間]|(?<![a-z])(?:noon|midnight|midday|hkt|(?:utc|gmt)(?:[+-]\d{1,2}(?::\d\d)?)?"
    r"|\d{0,2}[ \t]?[ap]\.?m\.?)(?![a-z])", re.I)
_PROGRESS = re.compile(
    r"提交|交付|递交|遞交|完成|审核|審核|通过|通過|获批|批准|受理|签署|簽署|上线|上線|"
    r"进度|進度|处理中|處理中|跟进|跟進|已发|已發|已交|交了|确认|確認|延期|改期|\[[ xX]\]|"
    r"\b(?:progress|status|submitted|submit|submission|completed?|done|paid|approved|confirmed|"
    r"delivered|released|uploaded|sent|signed|blocked|pending|in progress|postponed|extended)\b", re.I)
_NOTICE = re.compile(r"通知|公告|通告|\b(?:notice|announcement|circular)\b", re.I)
_DECISION = re.compile(r"决定|決定|决议|決議|\bdecision\b", re.I)
# These are warning cues, never proof of who authored a passage.
_CUES = {
    "transcript": r"转录|轉錄|转写|轉寫|逐字稿|录音|錄音|语音识别|(?<![a-z])(?:ASR|transcript(?:ion)?)(?![a-z])",
    "self_report": r"自述|自报|自報|我|本人|用户口述|(?<![a-z])(?:self|user)[- _]report(?:ed)?(?![a-z])|"
                   r"\b(?:I|we|my)\b|^user$",
    "secondary": r"笔记|筆記|摘要|整理稿|转述|轉述|\b(?:summary|notes?|hearsay|OCR)\b",
    "withdrawal": r"撤回|撤销|撤銷|取消|作废|作廢|废止|廢止|失效|"
                  r"\b(?:withdrawn?|withdrew|retract(?:ed|ion)?|revoked|cancelled|canceled|void)\b",
    "old_version": r"旧版|舊版|历史版|歷史版|旧通知|舊通知|过期|過期|已被替代|"
                   r"\b(?:obsolete|superseded|previous version|old version|outdated|expired|archived)\b",
    "negative": r"未|尚无|尚無|没有|沒有|无法|無法|冇|唔|并非|並非|绝非|絕非|"
                r"不(?:再|予|是|适用|適用|通过|通過|成立|需|得|可)|"
                r"拒绝|拒絕|失败|失敗|\b(?:not|never|no|without|rejected|failed|denied|\w+n['’]t)\b",
    "example": r"示例|範例|范例|样例|樣例|仅供演示|僅供演示|\b(?:example|sample|illustrative)\b",
    "struck": r"~~",
    "tentative": r"计划|計劃|拟|擬|预计|預計|草稿|待定|待核|待批|待办|待确认|待確認|可能|将于|將於|\[ \]|[?？]|"
                 r"\b(?:plan(?:ned)?|proposed?|expected|draft|tentative|pending|maybe|will|might|TBC)\b",
    "multiple": r"[、；;]|(?:和|与|與).{1,12}(?:均|都|各|分别|分別|完成|提交)|\b(?:and|respectively)\b",
}
_CUES = {key: re.compile(pattern, re.I) for key, pattern in _CUES.items()}
_MESSAGES = {
    "transcript": "含录音或转录线索，请查原件。",
    "self_report": "可能是自述，请找独立凭据。",
    "secondary": "可能是笔记、摘要或识别结果，请找原件。",
    "withdrawal": "涉及撤回或失效，请另行核对被撤回的记录。",
    "old_version": "可能是旧版本，请核对适用范围。",
    "negative": "含否定表述，请核对事件是否发生。",
    "example": "示例不能用作正式依据。",
    "struck": "本行含删除线，请另找完整有效的原文。",
    "tentative": "含计划、疑问或未决表述，请核对实际进度。",
    "multiple": "可能有多个主体或事项，逐项核对归属。",
    "invalid_date": "日期无效，不推算正确日期。",
    "partial_date": "日期不完整、相对或顺序不明，不猜年份和月日。",
    "future_date": "含未来日期，请区分安排和已发生的事情。",
    "multiple_dates": "多个日期可能分别指发布、截止或生效。",
    "time": "保留完整表述，请核对时刻和时区。",
    "invalid_time": "时刻写法有误，请核对原通知。",
    "amount": "核对币种、单位、付款人和款项性质。",
    "multiple_amounts": "多个金额需分别核对归属。",
    "amount_range": "这是范围，不能当成一个确定的金额。",
    "qualified_amount": "有单价、周期、估算或上下限等条件，请核对适用范围。",
    "unclear_amount": "金额、单位或范围不明确，保留整段供核对。",
    "partial_value": "建议值缺少原文中的金额、单位、日期、时刻或时区。",
}
_BLOCKED = set(_MESSAGES) - {"amount", "time"}
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_HEADING = re.compile(r"^ {0,3}(#{1,6})\s+")
_LABEL = re.compile(r"^[\s>*-]*(?:(?:信息|消息|资料|資料|内容|內容|原文)?(?:来源|來源)|source)\s*[:：]", re.I)
_PREVIOUS = re.compile(r"上(?:一|面|述)?(?:行|条|條|项|項|句)|以上|前一(?:行|条|條|项|項|句)|"
                       r"\b(?:above|previous|preceding)\b", re.I)
_GENERIC = re.compile(r"^ {0,3}#{1,6}\s+(?:通知|公告|工作进度|工作進度|进度|進度|"
                      r"notice|announcement|progress|status|deadline)[ #]*$", re.I)


def _dates(text: str) -> tuple[list, set]:
    result, flags = [], set()
    for m in _DATES.finditer(text):
        raw, iso = m.group(), None
        if m["partial"]:
            flags.add("partial_date")
        elif m["ymd"] and "年" not in raw and len(set(re.findall(r"[-./]", raw))) != 1:
            flags.add("invalid_date")
        else:
            nums = list(map(int, re.findall(r"\d+", raw)))
            if m["english"]:
                month = re.search(_MONTH, raw, re.I).group()[:3].lower()
                nums = [nums[1], _MONTHS.index(month) + 1, nums[0]]
            try:
                day = date(*nums)
                iso = day.isoformat()
                if day > datetime.now(VAULT_TZ).date():
                    flags.add("future_date")
            except ValueError:
                flags.add("invalid_date")
        result.append({"raw": raw, "iso": iso})
    if len(result) > 1:
        flags.add("multiple_dates")
    return result, flags


def _amounts(text: str) -> tuple[list, set]:
    matches = list(_AMOUNT.finditer(text))
    if not matches:
        return [], set()
    flags = {"amount"}
    if any(m.lastgroup == "interval" for m in matches):
        flags.add("amount_range")
    if _QUALIFIER.search(text):
        return [text], flags | {"qualified_amount"}
    if len(matches) > 1:
        flags.add("multiple_amounts")
    elif _UNRESOLVED_TAIL.match(text, matches[0].end()):
        # A new or unfamiliar magnitude after the match must not be discarded.
        return [text], flags | {"unclear_amount"}
    return [m.group() for m in matches], flags


_DATE_FIELD=re.compile(r"日期|截止|到期|生效|限期|期限|日子|何时|时间|時間|deadline|due date|effective date|\bdate\b",re.I)


def _retains_literals(text, dates, amounts, value, field=""):
    """Do not let a custom span or later edit silently shorten a protected value."""
    if not isinstance(value, str) or (amounts and _amounts(value)[0] != amounts):
        return False
    if _DATE_FIELD.search(str(field)) or (dates and (_DEADLINE.search(text) or _EFFECTIVE.search(text))):
        # A prefix like 2024-05-1 can itself be parsed as a valid *different*
        # day. Match the entire parsed date, not a substring of the raw line.
        supplied, flags = _dates(value)
        if (not dates or len(dates)!=1 or not dates[0]["iso"] or len(supplied)!=1
                or supplied[0]["iso"]!=dates[0]["iso"] or flags):
            return False
    times = [m.group().strip() for m in _TIME.finditer(text)]
    return not times or (times == [m.group().strip() for m in _TIME.finditer(value)]
                         and all(d["raw"] in value for d in dates))


_OPEN = re.compile(r"<!--|%%|~~")


def _visibility(line: str, closing: str) -> tuple[str, bool]:
    """Scan delimiters without rewriting offsets. Exclude whole comment lines."""
    i, comment, visible = 0, closing in ("-->", "%%"), False
    while i < len(line):
        if closing:
            j = line.find(closing, i)
            if j < 0:
                break
            i, closing = j + len(closing), ""
        else:
            marker = _OPEN.search(line, i)
            content = line[i:marker.start()] if marker else line[i:]
            visible |= bool(content.strip())
            if not marker:
                break
            closing = "-->" if marker.group() == "<!--" else marker.group()
            comment |= closing != "~~"
            i = marker.end()
    return closing, visible and not comment


def _body(note: Note):
    """Yield eligible physical lines. Delay one to catch an explicit correction."""
    headings, labels, fence, closing, previous = [], {}, "", "", None
    blank_rows=[]
    for i in range(note.front_end, len(note.lines)):
        line = note.lines[i]
        marker = _FENCE.match(line)
        if fence:
            if marker and marker[1].startswith(fence) and not line[marker.end():].strip():
                fence = ""
            continue
        if marker and not closing:
            fence = marker[1]
            continue
        if not line.strip() and not closing:
            # A Markdown paragraph break is not evidence that a subsequent
            # explicit correction refers to some other item.
            blank_rows.append((i+1,[]))
            continue
        else:
            closing, visible = _visibility(line, closing)
        if not visible:
            continue
        if previous:
            if _PREVIOUS.search(line) and _CUES["withdrawal"].search(line):
                previous[1].append(("下一行", line))
            yield previous
        yield from blank_rows
        blank_rows.clear()
        if h := _HEADING.match(line):
            level = len(h[1])
            headings = [(n, s) for n, s in headings if n < level]
            labels = {n: s for n, s in labels.items() if n < level}
            headings.append((level, line))
        if _LABEL.match(line):
            labels[headings[-1][0] if headings else 0] = line
        context = [("小标题", s) for _, s in headings] + [("来源标签", s) for s in labels.values()]
        previous = (i + 1, context)
    if previous:
        yield previous
    yield from blank_rows


def _source(note: Note, context: list, text: str) -> tuple[str, list, set]:
    meta = note.meta
    sources = [("标题", note.title), ("路径", note.path)]
    sources += [(k, str(meta[k])) for k in ("kind", "type", "source", "status") if k in meta]
    sources.extend(dict.fromkeys(context))
    sources.append(("选段", text))
    flags, clues = set(), []
    for where, line in sources:
        if where == "小标题" and line != text:
            dates, warnings = _dates(line)
            flags.update(warnings)
            clues.extend({"where": where, "cue": d["raw"]} for d in dates)
        for key, pattern in _CUES.items():
            if key in ("negative", "multiple") and where in ("路径", "标题"):
                continue
            if m := pattern.search(line):
                flags.add(key)
                clues.append({"where": where, "cue": m.group()})
        for pattern in (_NOTICE, _DECISION):
            if m := pattern.search(line):
                clues.append({"where": where, "cue": m.group()})
    if "transcript" in flags:
        hint = "transcript"
    elif "self_report" in flags:
        hint = "user"
    elif "secondary" in flags:
        hint = "note"
    elif any(_NOTICE.search(s) for _, s in sources):
        hint = "notice"
    elif any(_DECISION.search(s) for _, s in sources):
        hint = "decision"
    else:
        hint = "note"
    return hint, clues, flags


def _candidate(snapshot, note, start, end, context, *, custom=None):
    hit = note.hit(start, end, space=snapshot.space)
    text = hit["text"]
    if custom is None and _GENERIC.fullmatch(text):
        return None
    dates, flags = _dates(text)
    if _TIME.search(text):
        flags.add("time")
    for h, m in re.findall(r"(?<!\d)(\d{1,2})[:：](\d{2})(?!\d)", text):
        if int(h) > 23 or int(m) > 59:
            flags.add("invalid_time")
    date_value = dates[0]["raw"] if len(dates) == 1 and "time" not in flags else text
    amounts, money_flags = _amounts(text)
    flags.update(money_flags)
    if custom is not None:
        field, value = custom
        if not all(isinstance(s, str) and s.strip() and s.isprintable() for s in custom) or value not in text:
            raise IntegrityError("助手提议需要单行字段和值，值须摘自选中原文")
    elif _CUES["withdrawal"].search(text):
        field, value = "撤回提示", text
    elif _DEADLINE.search(text) and (dates or not amounts):
        field, value = "截止日期", date_value
    elif _EFFECTIVE.search(text):
        field, value = "生效日期", date_value
    elif amounts:
        field, value = "金额", amounts[0] if len(amounts) == 1 else text
    elif _PROGRESS.search(text):
        field, value = "工作进度", text
    elif _NOTICE.search(text) or _DECISION.search(text) or dates or _CUES["old_version"].search(text):
        field, value = "通知或日期", text
    else:
        return None
    if not _retains_literals(text, dates, amounts, value, field):
        flags.add("partial_value")
    hint, clues, source_flags = _source(note, context, text)
    flags.update(source_flags)
    if custom is None and flags & {"negative", "struck", "example", "withdrawal"}:
        value = text  # Showing only the date or amount would hide the qualification.
    warnings = ["请核对主体、来源和字段含义。", "生效和登记时间要分别填写。"]
    warnings += [_MESSAGES[f] for f in sorted(flags)]
    item = dict(hit, origin="assistant" if custom else "rules", status="pending",
                subject=None, subject_needs_review=True, field=field, value=value,
                dates=dates, amounts=amounts, source_hint=hint, source_clues=clues,
                valid_from=None, valid_to=None, recorded_at=None, required_edits=list(_REQUIRED),
                flags=sorted(flags), ambiguities=warnings, pending_only=bool(_BLOCKED & flags))
    scope = digest(canonical([str(snapshot.root), snapshot.space]))
    item["candidate_id"] = digest(canonical(["intake.1", scope, item]))
    return item


def _note(snapshot: Snapshot, doc_id: str) -> Note:
    if not isinstance(doc_id, str) or doc_id not in snapshot.notes:
        raise IntegrityError("请选择当前资料库中的一份文档")
    return snapshot.notes[doc_id]


def suggest(snapshot: Snapshot, doc_id: str) -> list[dict]:
    """Find possible events. Never merge across lines or infer a subject."""
    note = _note(snapshot, doc_id)
    result = []
    for num, context in _body(note):
        if note.lines[num - 1].strip():
            item = _candidate(snapshot, note, num, num, context)
            if item:
                result.append(item)
    if not snapshot.current(doc_id):
        raise IntegrityError("原文已变化或无法读取，请重新同步")
    return result


def _selected(snapshot, doc_id, start, end, text, *, custom):
    note = _note(snapshot, doc_id)
    snapshot.verify({**note.anchor(start, end), "text": text})
    if start != end and len(text) > 520:
        raise IntegrityError("多行选段不超过 520 字，请缩小范围")
    contexts = []
    count = 0
    for n, context in _body(note):
        if n > end:
            break
        if n >= start:
            contexts.extend(context)
            count += 1
    if count != end - start + 1 or (custom is None and start != end):
        raise IntegrityError("请选择连续正文，避开属性、注释、整行删除线和代码围栏")
    return _candidate(snapshot, note, start, end, contexts, custom=custom)


def register(snapshot: Snapshot, doc_id: str, *, start: int, end: int, text: str,
             field: str, value: str) -> dict:
    """Bind an assistant's suggestion to a specific verbatim selection. No persistence."""
    return _selected(snapshot, doc_id, start, end, text, custom=(field, value))


def validate(snapshot: Snapshot, candidate: dict) -> dict:
    """Rebuild from current source, rejecting altered locations, labels and warnings."""
    if not isinstance(candidate, dict):
        raise IntegrityError("需要单条候选")
    custom = None
    if candidate.get("origin") == "assistant":
        custom = candidate.get("field"), candidate.get("value")
    fresh = _selected(snapshot, candidate.get("doc_id"), candidate.get("start"),
                      candidate.get("end"), candidate.get("text"), custom=custom)
    if fresh is None or candidate != fresh:
        raise IntegrityError("候选已变化，请从当前原文重新选择")
    return fresh


def review(snapshot: Snapshot, candidate: dict, *, edits: dict, confirmed: bool = False) -> dict:
    """Prepare one event for Timeline.add([event]). No write and no supersession."""
    if confirmed is not True:
        raise IntegrityError("请先逐条核对并明确确认")
    item = validate(snapshot, candidate)
    if not isinstance(edits, dict) or edits.keys() - _ALLOWED:
        raise IntegrityError("仅接受复核字段，不允许指定原文、别名或替代关系")
    missing = [key for key in _REQUIRED if key not in edits]
    if missing:
        raise IntegrityError("请明确填写 " + "、".join(missing))
    status = edits.get("status", "pending")
    if status not in ("pending", "confirmed"):
        raise IntegrityError("此入口不处理撤回或替代")
    if status == "confirmed" and (item["pending_only"] or edits["role"] not in ("original", "decision")):
        raise IntegrityError("该来源或表述只可登记为待核线索，请另找明确原件或决定")
    if status == "confirmed" and not _retains_literals(item["text"], item["dates"], item["amounts"], edits["value"], edits["field"]):
        raise IntegrityError("确认时请保留原文的金额、单位和带时区的完整日期时间")
    if status=="confirmed" and edits["value"] not in item["text"] and not (
            len(item["dates"])==1 and item["dates"][0]["iso"]==edits["value"]):
        raise IntegrityError("确认值须来自所选原文或同一完整日期的规范写法。")
    note = snapshot.notes[item["doc_id"]]
    anchor = note.anchor(item["start"], item["end"])
    row = _normalize({"id": "draft", **edits, "anchors": [anchor]}, snapshot.space)
    # A declared source domain may restrict use, but cannot supply user consent.
    from .policy import declared_domains, validity
    domains = declared_domains(note)
    if domains and row["domain"] not in domains:
        raise IntegrityError("复核领域与原文的 domain 标注不符，请核对原文归属")
    if status == "confirmed" and validity(note, date.fromisoformat(row["valid_from"])) != "no_explicit_exclusion":
        raise IntegrityError("该原文在指定生效日不可作为正式依据，请先核对资料状态及有效期")
    if "id" not in edits:
        row["id"] = "intake-" + digest(canonical([item["candidate_id"], row]))
    if _recorded(row["recorded_at"]) > datetime.now(VAULT_TZ):
        raise IntegrityError("登记时间不能在未来")
    if status == "confirmed" and row["valid_from"] > datetime.now(VAULT_TZ).date().isoformat():
        raise IntegrityError("尚未生效的事项只可登记为待核线索")
    return row


def withdrawal(snapshot,candidate,*,edits,targets):
    """Separate explicit workflow. A mention of an old date cannot cancel an event."""
    item=validate(snapshot,candidate)
    unchanged=re.search(r"维持|維持|不[变變改]|照[旧舊常]|保留|仍然|不受影[响響]|不作调整|不作調整|"
                        r"\b(?:unchanged|maintain(?:ed)?|remains?|unaffected|as scheduled)\b",item["text"],re.I)
    if (not targets or unchanged or not _CUES["withdrawal"].search(item["text"]) or
        set(item["flags"]) & (_BLOCKED-{"withdrawal"}) or
        edits.get("role") not in ("original","decision") or edits.get("status")!="confirmed"
        or not _CUES["withdrawal"].search(edits.get("value","")) or edits.get("valid_to")):
        raise IntegrityError("撤回需指定原登记，另选有明确撤回字样的正式依据并核对全文。")
    row=review(snapshot,item,edits={**edits,"status":"pending"},confirmed=True)
    if (row["valid_from"]>datetime.now(VAULT_TZ).date().isoformat() or
        edits["value"] not in item["text"] or edits["value"]!=item["value"]):
        raise IntegrityError("请核对撤回原文和生效日期。")
    from .policy import validity
    if validity(snapshot.notes[item["doc_id"]],date.fromisoformat(row["valid_from"]))!="no_explicit_exclusion":
        raise IntegrityError("撤回依据不可用于指定日期。")
    row.update(status="retracted",value=None,supersedes=sorted(targets))
    row["id"]="withdraw-"+digest(canonical(row))
    return _normalize(row,snapshot.space)

