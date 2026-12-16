"""Small, locally held, read-only views of sync differences. No evidence authority.

Use catalog revisions already held in the isolated index. A hash in a change
event does not grant permission to read material outside today's perimeter.
"""
from __future__ import annotations

from datetime import date
from dataclasses import replace
from difflib import SequenceMatcher
import re

from .association import _allowed, _body_rows
from .cellproof import markup_risks
from .common import digest, open_db
from .impact import DISJOINT, _CONSTRAINT, _DIRECTIVE, _RISKY, _record
from .language import norm
from .learning import hash_text, require, sensitive_text
from .policy import validity
from .vault import Note, properties, revision_text

LIMIT, MAX_CLAUSES = 4096, 96
PIECES = re.compile(r'[^，。！？；,!?\n;]+[，。！？；,!?;]*|[，。！？；,!?;]+')
WHY = {
    'different_partition':'原件及本次指定的事项范围明确分开，变更前后均无交叉。',
    'proof_condition':'判断或上游依据含有条件、定义、例外或缺口，须核对新材料是否触发。',
    'activity_observation':'仅见已完成的摄影、排练或实物记录，未触及已核业务条件',
    'craft_observation': '完整的创作或练习经过，未涉及所核业务条件',
    'field_observation': '完整的自然观察与图片记录，不改变所核业务',
    'decor_observation': '仅陈述实物外观，没有适用条件交集',
    'scene_observation': '纯景物描写，没有适用条件交集',
    'direct_source': '判断引用的文件发生了变化，须重取原文',
    'named_subject': '变动文件提到了相同主体或登记别名',
    'possible_constraint': '无法排除新要求、期限或适用范围变化',
    'unclassified': '有内容无法确认为无关描述，保留待核',
    'shared_context': '和已审判断或依据有共同用词，关系尚未核实',
    'previous_version_unchecked': '未核清改动前的内容',
    'removed': '文件已移除或离开本范围，不能从删除推断规定失效',
    'still_held': '暂停后又有变动，须连同中间版本核查',
    'future_notice': '新时限尚未生效，生效当天重新核查。期间删改仍须核对',
    'calendar_boundary': '跨过已登记的生效日或截止日，须重新核对',
    'interrupted_sync': '存在未完整核对的中间索引版本',
    'creative_report': '按原筛查保留的创作描述',
    'activity_log': '按原筛查保留的活动记录',
    'separate_activity': '按原筛查保留的不同活动',
    'local_invitation': '按原筛查保留的局部邀请',
}


def iso_day(value):
    require(isinstance(value, str) and len(value) == 10, '须指定完整 ISO 日期')
    try:
        result = date.fromisoformat(value).isoformat()
    except ValueError:
        result = None
    require(result == value, '无效日期')
    return value


def _calendar(note):
    """Policy's actual interval is half-open. Never infer it from free text."""
    start = note.meta.get('valid_from', note.meta.get('effective'))
    end = note.meta.get('valid_to')
    try:
        # Source files must use exactly the formats accepted by policy.validity,
        # including basic ISO and ISO week dates. Operator inputs remain strict.
        start=date.fromisoformat(start).isoformat() if start else None
        end=date.fromisoformat(end).isoformat() if end else None
    except (ValueError,TypeError):
        return None
    return [start, end] if (start or end) and not (start and end and end <= start) else None


def _withdrawn(book, doc):
    return any(book.leaves[key]['ref']['doc_id'] == doc for key in book.retracted)


def _can_show(book, note):
    if (not note or not _archive_allowed(note,book)
            or note.doc_id in book.view.unlocated or _withdrawn(book, note.doc_id)
            or sensitive_text(note.path)):
        return False
    if len(note.lines) > note.front_end:
        bounds = dict(doc_id=note.doc_id, start=note.front_end + 1, end=len(note.lines),
                      source_sha256=note.sha)
        if book.view.overlaps(bounds):
            return False
    return True


def _archive_allowed(note, book):
    # A calendar end only restricts current use. A revocation, a change of
    # domain or an explicit archive/draft decision still prevents disclosure.
    if validity(note)=='expired' and note.meta.get('valid_to'):
        note = replace(note,meta={k:v for k,v in note.meta.items() if k!='valid_to'})
    return _allowed(note,book.domain,book.snap.space)


def receipt_visible(book,record):
    """A sign-off may summarize several files. Never disclose a partial reason."""
    refs=[record[k] for k in ('citation','fallback') if k in record]
    refs.extend(record.get('additional_citations',()))
    if not book.permits_navigation(refs):
        return False
    generation=record['version'][0]
    touched={r['doc_id'] for r in refs}
    for key in record.get('checked',()):
        if key.startswith('gap:'):
            return False
        touched.add(key.split(':',2)[2] if key.startswith('date:') else key.split(':',1)[1])
    for doc in touched:
        note=book.snap.notes.get(doc)
        if not _can_show(book,note) or not book.archive.uninterrupted(doc,generation):
            return False
        previous=book.archive.prior(doc,generation)
        if not previous or (previous.sha,previous.path)!=(note.sha,note.path):
            return False
    return True


def _part(text, position):
    folded = norm(text).strip()
    for pat in (_DIRECTIVE, _CONSTRAINT, _RISKY):
        m = pat.search(folded)
        if m:
            return 'rule_hint', m[0]
    kind = _record(folded.rstrip('，。！？；,!?;').strip(), position == 0)
    return ('unrecognized' if kind == 'unknown' else 'description'), None


def _pack(book, note):
    """Do not retain front matter, concealed rows, or silently cut a clause."""
    item = dict(doc_id=note.doc_id, content=note.sha, path_hash=digest(note.path),
                ledger=book.version[2][0], dates=_calendar(note), lines=[],
                complete=False, meta_hash=hash_text(list(note.lines[:note.front_end])))
    if not _can_show(book, note):
        return item
    rows, blocked = _body_rows(note)
    if blocked:
        return item
    used = 0
    item['complete'] = True
    for line, raw in enumerate(note.lines[note.front_end:], note.front_end + 1):
        if not raw.strip():
            continue
        if (line not in rows or sensitive_text(raw) or markup_risks(note, line, line)
                or '\0' in raw or not book.permits_navigation([note.anchor(line, line)],original=note)):
            item['complete'] = False
            continue
        if len(raw) + used > LIMIT:
            item['complete'] = False
            break
        for m in PIECES.finditer(raw):
            if len(item['lines']) >= MAX_CLAUSES:
                item['complete'] = False
                return item
            item['lines'].append([line, m.start(), m[0]])
        used += len(raw)
    return item


class Archive:
    """Read the catalogue's original copy, pin to both generation and path hash."""
    def __init__(self, book):
        self.book, self.db = book, None
        self.cache = {}

    def close(self):
        if self.db is not None:
            self.db.close()
        self.cache.clear()

    def prior(self, doc, generation):
        """An internal comparison only. Never publish text read this way."""
        if self.db is None:
            self.db = open_db(self.book.ws.run/'catalog.sqlite', readonly=True)
            self.db.execute('BEGIN')
        row = self.db.execute("""
            SELECT rel, content_hash, action FROM journal
            WHERE doc_id=? AND generation<=? ORDER BY generation DESC LIMIT 1
        """,(doc,generation)).fetchone()
        if row is None or row['action']=='removed':
            return None
        return self.original(doc,generation,hash_text([row['content_hash'],row['rel']]))

    def original(self, doc, generation, expected):
        ck = (doc,generation,expected)
        if ck in self.cache:
            return self.cache[ck]
        require(type(generation) is int and 0 < generation <= self.book.snap.generation,
                '历史原件版本不符')
        if self.db is None:
            self.db = open_db(self.book.ws.run/'catalog.sqlite', readonly=True)
            self.db.execute('BEGIN')
        row = self.db.execute("""
            SELECT j.rel, j.content_hash, j.identity, j.action, r.data, r.bytes
            FROM journal j JOIN revision r USING(content_hash)
            WHERE j.doc_id=? AND j.generation<=? ORDER BY j.generation DESC LIMIT 1
        """,(doc,generation)).fetchone()
        require(row is not None and row['action']!='removed' and
                hash_text([row['content_hash'], row['rel']]) == expected,
                '缺少已登记的历史原件或摘要不符')
        body = revision_text(row, historical=True)
        meta, front = properties(body)
        note = Note(doc,row['rel'],meta.get('title',row['rel']),row['content_hash'],
                    tuple(body.splitlines()),meta,row['identity'],front)
        self.cache[ck] = note
        return note

    def uninterrupted(self, doc, after):
        return not any(doc in event.get('removed', ()) or event.get('sync_gap')
                       for event in self.book.history if event['op']=='sync'
                       and event['version'][0] > after)


def capture(book, now, changed, removed, initial):
    """Only calendar boundaries need to be persisted in addition to existing hashes."""
    calendar = book.cp.setdefault('calendar', {})
    for doc in (sorted(now) if initial else changed + removed):
        calendar.pop(doc, None)
        if doc in now:
            days = _calendar(book.snap.notes[doc])
            if days:
                calendar[doc] = days


def boundaries(book, since):
    today = book.version[2][1]
    return [(doc, day) for doc, days in book.cp.get('calendar', {}).items()
            for day in days if day and since < day <= today]


def _describe(item, indexes):
    out = []
    for i in indexes:
        line, start, raw = item['lines'][i]
        kind, hit = _part(raw, i)
        out.append(dict(line=line, offset=start, text=raw, signal=kind, match=hit))
    return out


def _diff(old, new):
    before = [x[2] for x in old['lines']] if old else []
    after = [x[2] for x in new['lines']]
    result = []
    for kind, i, j, k, l in SequenceMatcher(a=before, b=after, autojunk=False).get_opcodes():
        if kind != 'equal':
            result.append(dict(kind=kind, before=_describe(old, range(i, j)) if old else [],
                               after=_describe(new, range(k, l))))
    return result


def display(book, event, doc):
    """Never cache a permission decision across calls, even for a fixed pair."""
    note = book.snap.notes.get(doc)
    old_hash, new_hash = event['change_hashes'][doc]
    info = dict(doc_id=doc, at=event['at'], hashes=[old_hash, new_hash],
                op='removed' if not new_hash else 'edit' if old_hash else 'added',
                visible=False, complete=False, changes=[], shadow_format_only=False,
                note='无权查看、已移除、已过期或资料不全，保留摘要，不推断正文。')
    if (not new_hash or not _can_show(book, note)
            or event['version'][2][0] != book.version[2][0]
            or event.get('previous_ledger') != book.version[2][0]
            or not book.archive.uninterrupted(doc, event['version'][0])):
        return info
    old = (_pack(book, book.archive.original(doc, event['previous_generation'], old_hash))
           if old_hash else None)
    new = _pack(book, book.archive.original(doc, event['version'][0], new_hash))
    current = _pack(book, note)
    if (not current['complete'] or not current['lines']
            or not new['complete'] or (old and not old['complete'])):
        return info
    for capsule in [old, new]:
        if capsule and any(capsule['path_hash'] != current['path_hash'] or
                           not book.permits_navigation([dict(doc_id=doc, start=line, end=line,
                               source_sha256=capsule['content'], excerpt_sha256=digest(text))])
                           for line, _, text in capsule['lines']):
            return info
    changes = _diff(old, new)
    metadata = bool(old and old['meta_hash'] != new['meta_hash'])
    shape = bool(old and not metadata and not changes and old['path_hash'] == new['path_hash'])
    info.update(path=note.path, changes=changes, visible=True, complete=not old_hash or bool(old),
                meta_changed=metadata, dates=new['dates'], source_status=validity(note),
                current_source_sha256=note.sha,
                source_sha256=new['content'], previous_sha256=old['content'] if old else None,
                shadow_format_only=shape,
                is_latest=not any(e['op']=='sync' and e['version'][0]>event['version'][0]
                                  and doc in e.get('change_hashes', {}) for e in book.history),
                note=('正文片段未变，仅作格式变化提示，仍须核原件。' if shape else
                      '属性也有变动，另核原件。' if metadata else
                      '显示本次差异，分句提示仅供定位。'))
    return info


def describe_reason(signal):
    return dict(signal=signal, screened_out=signal in DISJOINT or signal=='future_notice')


def _date_change(book,key,doc,day):
    note=book.snap.notes.get(doc)
    item=dict(key=key,doc_id=doc,op='date',day=day,visible=False,
              complete=False,changes=[],note='按当地日期重新核对生效范围。')
    if not _can_show(book,note):
        return item
    packed=_pack(book,note)
    if not packed['complete'] or not packed['lines']:
        return item
    begins=day==book.cp['calendar'][doc][0]
    lines=_describe(packed,range(len(packed['lines'])))
    return dict(item,path=note.path,visible=True,complete=True,dates=packed['dates'],
                source_sha256=note.sha,source_status=validity(note),
                boundary='start' if begins else 'end',
                changes=[dict(kind='date',before=[],after=lines)],
                note=('登记的生效日已到，核对本次适用对象。' if begins else
                      '登记的截止日已到，下列原句仅供核对历史，不能据此恢复旧判断。'))


def change_log(book, targets):
    """Factor identical notices out of all decisions, preserving chronology."""
    targets = sorted(targets)
    starts, releases, earliest = {}, {}, {}
    for i, event in enumerate(book.history, 1):
        key = event.get('id')
        if key in targets and event['op'] in ('approve', 'recheck'):
            starts[key], releases[key] = i, event['version'][2][1]
            earliest.pop(key, None)
        for node in event.get('hold', {}):
            if node in targets:
                earliest.setdefault(node, event['at'])
    rows = {k: [] for k in targets}
    changes = {}
    for i, e in enumerate(book.history, 1):
        if e['op'] != 'sync':
            continue
        for doc in e['changed'] + e['removed']:
            uid = f'{i}:{doc}'
            for k in targets:
                if i <= starts.get(k, i):
                    continue
                if uid not in changes:
                    changes[uid] = dict(key=uid, revision=i, **display(book, e, doc))
                tag = e.get('screening', {}).get(k, {}).get(doc, 'still_held')
                rows[k].append(dict(key=uid, **describe_reason(tag)))
        if e.get('sync_gap'):
            uid = f'gap:{i}'
            for k in targets:
                if i <= starts.get(k,i):
                    continue
                changes[uid] = dict(key=uid, doc_id=None, op='gap', visible=False, complete=False,
                                    changes=[], note='中间存在未完成核对的索引版本，请重新核证。')
                rows[k].append(dict(key=uid, **describe_reason('interrupted_sync')))
    for k in targets:
        for doc, day in boundaries(book, releases[k]):
            key = f'date:{day}:{doc}'
            if key not in changes:
                changes[key] = _date_change(book,key,doc,day)
            rows[k].append(dict(key=key, **describe_reason('calendar_boundary')))
    return changes, rows, earliest
