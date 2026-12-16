"""Narrow calendar evidence for a future deadline and an explicit return.

Neither predicate signs a change. The caller owns provenance, preceding holds,
the live calendar, access checks and, for a temporary rule, the expiry receipt.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date
import re

from .language import norm, numbers
from .policy import validity


# A single recognizable deadline, not an arbitrary sentence containing a time.
_ACTION = r'收件|交件|取件|报名|登记|报到|签到|入场|入馆|收稿|投稿|提交|申请|办理|收货'
_NUMBER = r'(?:[0-9]{1,2}|[〇零两]|[一二三四五六七八九]|[二三四五]?十[一二三四五六七八九]?)'
_TIME = rf'(?:[0-9]{{1,2}}:[0-9]{{2}}|{_NUMBER}[点时](?:半|{_NUMBER}分|零[一二三四五六七八九]分)?)'
_CUTOFF = re.compile(
    rf'(?:(?:在|于|改为|调整为|提前至|延至)?({_TIME})(?:停止|截止)({_ACTION})'
    rf'|({_ACTION})(?:截止(?:时间)?|时限)(?:为|是|定为|改至|改为|调整为|提前至|延至)?({_TIME}))'
)
_SCOPE = re.compile(r'[\u3400-\u9fffA-Za-z0-9]{1,64}')
_TEMPORAL = re.compile(
    r'今天|昨日|近日|当前|即日|现在|现已|立即|从即|起算|追溯|提前|取消|作废|废止|撤回|撤销|'
    r'日前|生效|有效|适用|例外|除外|临时|截止|时限|停止|不得|必须|须|尚未|无需|仅限|'
    r'[0-9一二三四五六七八九十〇零昨今明本当上下来去前后次][年月日]'
)
# Titles and paths are also assertions. Deliberately admit only neutral labels
# and simple document numbers. No calendar signal overrides an opaque title.
_LABEL = re.compile(
    r'(?:(?:future|upcoming|planned|plan|next|schedule|scheduled|notice|rule|announcement|'
    r'memo|circular|bulletin|预告|预通知|生效预告|通知|公告|通告|安排|时限|时间表)'
    r'(?:[-_ ]?(?:notice|rule|schedule|通知|公告|安排))?|[a-z]{1,2})[-_]?[0-9]{0,3}'
)
_FULL_DATE = re.compile(r'[0-9]{4}(?:-[0-9]{2}-[0-9]{2}|[0-9]{4}|-W[0-9]{2}-[1-7]|W[0-9]{2}[1-7])')
_DATE_PREFIX = re.compile(r'(?:自|从)([0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日)起,?')
_RETURN = re.compile(r'(?:期满后|到期后|届满后|结束后|节后),?(?:即|仍|重新)?恢复(?:至|为|到)?(?:原时限,|原来的|原有的|原)?')


def _plain(text):
    if not isinstance(text, str) or len(text) > 240 or not text.isprintable():
        return ''
    return re.sub(r'[。.]\Z', '', norm(text.strip()))


def _cutoff(text):
    match = _CUTOFF.fullmatch(text)
    if not match:
        return None
    hm = clock_parts(match[1] or match[4])
    return (match[2] or match[3], *hm) if hm else None


def clock_parts(text):
    value = numbers(text)
    clock = re.fullmatch(r'([0-9]+)(?:[:点时])([0-9]+分?|半)?', value)
    if not clock:
        return None
    hour = int(clock[1])
    minute = 30 if clock[2] == '半' else int((clock[2] or '0').rstrip('分'))
    if hour < 24 and minute < 60:
        return hour, minute
    return None


def _basis(decision):
    if not isinstance(decision, Mapping):
        return None
    subject, scope, claim = (_plain(decision.get(k)) for k in ('subject', 'scope', 'statement'))
    if not (_SCOPE.fullmatch(subject) and _SCOPE.fullmatch(scope)
            and scope.startswith(subject) and not _TEMPORAL.search(scope)):
        return None
    local = scope[len(subject):].removeprefix('的')
    if not local:
        return None
    for prefix in (subject + '的' + local, subject + local):
        if claim.startswith(prefix):
            parsed = _cutoff(claim[len(prefix):].removeprefix('的'))
            if parsed:
                return subject, local, parsed
    return None


def _registered_day(note, today, calendar):
    """Check the original header too. The vault parser drops unknown fields."""
    if not isinstance(today, str) or not isinstance(calendar, Mapping):
        return None
    meta = note.meta
    keys = set(meta) & {'valid_from', 'effective'}
    if len(keys) != 1 or set(meta) - keys - {'vaks_id'}:
        return None
    if 'vaks_id' in meta and meta['vaks_id'] != note.doc_id:
        return None
    front = note.lines[:note.front_end]
    if len(front) != len(meta) + 2 or front[0] != '---' or front[-1] != '---':
        return None
    for raw in front[1:-1]:
        key, _, value = raw.partition(': ')
        known = meta.get(key)
        if not isinstance(known, str) or value.strip(' ') not in (known, f'"{known}"', f"'{known}'"):
            return None
    raw_start = meta[keys.pop()]
    if not isinstance(raw_start, str) or not _FULL_DATE.fullmatch(raw_start):
        return None
    try:
        now = date.fromisoformat(today)
        start = date.fromisoformat(raw_start)
    except (TypeError, ValueError):
        return None
    day = start.isoformat()
    if (today != now.isoformat() or start <= now or calendar.get(note.doc_id) != [day, None]
            or validity(note, on=now) != 'scheduled'
            or validity(note, on=start) != 'no_explicit_exclusion'):
        return None
    return day


def _new_cutoff(text, subject, local, day):
    when = _DATE_PREFIX.match(text)
    if when:
        text = text[when.end():]
    if not text.startswith(subject):
        return None
    tail = text[len(subject):]
    tail = re.sub(r'^(?:管理处|办公室)?(?:更正|通知|公告|通告)[:,]', '', tail)
    if not when:
        when = _DATE_PREFIX.match(tail)
        if when:
            tail = tail[when.end():]
    if when:
        d = date.fromisoformat(day)
        if when[1] not in (day, f'{d.year}年{d.month}月{d.day}日',
                           f'{d.year}年{d.month:02d}月{d.day:02d}日'):
            return None
    tail = tail.removeprefix('的')
    if not tail.startswith(local):
        return None
    return _cutoff(tail[len(local):].removeprefix('的'))


def deferred_start(note, today, *, added, direct, calendar, decision):
    """Return the registered future start, or None to require normal review.

    Call after changefeed.capture, only for a first addition (not a replacement,
    reappearance or move). Do not mark the file permanently disjoint. The live
    calendar blocks use when last_review < day <= book.version[2][1].
    """
    if added is not True or direct is not False or note is None:
        return None
    basis = _basis(decision)
    if not basis:
        return None
    day = _registered_day(note, today, calendar)
    if not day:
        return None
    labels = (note.path.removesuffix('.md'), note.title.removeprefix('/').removesuffix('.md'))
    if not all(s.isprintable() and _LABEL.fullmatch(norm(s)) for s in labels):
        return None
    if 'vaks_id' in note.meta and not _LABEL.fullmatch(norm(note.doc_id)):
        return None
    lines = [v for v in note.lines[note.front_end:] if v.strip()]
    if len(lines) != 1 or lines[0].startswith('    '):
        return None
    subject, local, old = basis
    new = _new_cutoff(_plain(lines[0]), subject, local, day)
    return day if new and new[0] == old[0] else None


def explicit_return(back, decision):
    """Recognize an adjacent, unconditional return to exactly the old cutoff.

    Preserve the caller's same-document, two-line, duration and re-sign checks.
    This does not recognize a bare clock, a new event, or a different scope.
    """
    basis = _basis(decision)
    text = _plain(back)
    match = _RETURN.match(text)
    if not basis or not match or re.search(r'提前|改[为至]|调整|延至', text):
        return False
    subject, local, old = basis
    tail = text[match.end():]
    for prefix in ('', local, subject + local, subject + '的' + local):
        if tail.startswith(prefix) and _cutoff(tail[len(prefix):]) == old:
            return True
    return False
