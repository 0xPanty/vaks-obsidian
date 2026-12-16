"""Source admission is independent of rank, reader output and proof status.

Dates are local days. The catalogue's sync day is a lower bound on knowledge.
We never reconstruct missing editions as if they were still readable.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
import unicodedata
import yaml

from .association import _allowed, document_withdrawn
from .cellproof import markup_risks
from .changefeed import _can_show, _withdrawn, iso_day
from .date_scope import parse_scope
from .language import norm
from .learning import clean, hash_text, require, sensitive_text, text_of
from .policy import domains, validity
from .vault import _MetadataLoader
from .workspace import params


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
           'candidate', 'model', '推论', '回答', '助手', '摘要', '提案'}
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


def whole(note):
    return dict(note.anchor(note.front_end+1,len(note.lines)),relative_path=note.path)


def lead(book, note):
    """A narrow reading exception for questions. No proof or proposal privilege.

    Keep the original visibility tests. Relax only a pending marker on a plain
    source, never a draft/hidden section, a revoked source or an expired rule.
    """
    from .initiative42 import _hint
    if (not note or len(note.lines)<=note.front_end or generated(note)
            or book.domain not in domains(note,book.snap.space) or _hint(note) is None
            or sensitive_text(note.path) or _withdrawn(book,note.doc_id)
            or note.doc_id in book.view.unlocated or document_withdrawn(note)
            or set(labels(note)) & (FICTION | CONTEXT | {'draft','草稿','archive','历史'})):
        return None
    ref = whole(note)
    body = text_of(book.snap,ref)
    state = _label(str(note.meta.get('status','')))
    if (state not in PENDING | {'','published','current','active','有效','现行'}
            or 'effective' in note.meta and 'valid_from' in note.meta
            or kind(note)!='question'
            or any(w in norm(body) for w in ('草案','建议稿','讨论稿','初稿','草稿','draft','作废','撤回'))
            or sensitive_text(body) or markup_risks(note,ref['start'],ref['end'])
            or book.view.overlaps(ref) or not book.permits_navigation([ref])):
        return None
    safe = replace(note, meta={k:v for k,v in note.meta.items() if k!='status'})
    if not _allowed(safe,book.domain,book.snap.space):
        return None
    book.snap.verify(ref)
    return ref


def key(book, doc):
    return hash_text([book.identity,doc])


def partitions(note):
    """Only a host-maintained project partition can separate two scopes."""
    p=note.meta.get('project')
    values=p if isinstance(p,list) else [p]
    if not values or not all(isinstance(v,str) and v.strip() and v==v.strip() for v in values):
        return set()
    return set(values)


def separate(note,project,world='real'):
    """No negative semantic inference from a search miss or missing label."""
    p=partitions(note)
    return bool(project and p and project not in p or world=='real' and kind(note)=='fiction')


def outside_change(book,doc,old,generation,current,project,world='real'):
    """Compare both sides, including moves and edits. Never expose old text."""
    if current and not separate(current,project,world):
        return False
    if old:
        try:
            before=book.archive.original(doc,generation,old)
        except (ValueError,KeyError,OSError):
            return False
        if not separate(before,project,world):
            return False
    return bool(current or old)


def exposure(book, refs):
    """Opaque identifiers for actual reader inputs. Never raw text/paths."""
    return sorted({key(book,r['doc_id']) for r in refs})


def continuous(book, revision, keys):
    """Check disclosure, including unquoted inputs and intermediate revisions."""
    if not (type(revision) is int and 0 < revision <= book.seq and keys):
        return False
    docs = {key(book,d):d for d in book.cp['files']}
    if not set(keys) <= docs.keys():
        return False
    touched = {docs[k] for k in keys}
    ledger = book.history[revision-1]['version'][2][0]
    if ledger != book.version[2][0]:
        return False
    for e in book.history[revision:]:
        if e['version'][2][0] != ledger or e.get('sync_gap') or touched.intersection(e.get('removed',())):
            return False
        # An edit can hide and restore the same bytes between two checks.
        # Inspect permissions of *each* intervening version, not its prose.
        for d in touched.intersection(e.get('changed',())):
            old = book.archive.original(d,e['version'][0],e['change_hashes'][d][1])
            if not _can_show(book,old) or generated(old) or document_withdrawn(old):
                return False
    for d in touched:
        n = book.snap.notes[d]
        if (len(n.lines)<=n.front_end or generated(n) or
                not (_can_show(book,n) and not document_withdrawn(n) or lead(book,n)) or
                not book.permits_navigation([whole(n)])):
            return False
    return True


@dataclass(frozen=True)
class Scope:
    project: str
    world: str
    effective_on: str
    known_on: str
    dated: bool

    @classmethod
    def bind(cls, book, question, purpose, request=None):
        spec = {} if request is None else request
        params(spec, (), ('project','world','effective_on','known_on'))
        today = book.version[2][1]
        day = parse_scope(question,today)
        require(not day or not day.warning,'适用日期或登记截止日不明确。')
        effective = iso_day(spec.get('effective_on',day.effective_on if day else today))
        known = iso_day(spec.get('known_on',day.known_on if day else today))
        require(known<=today and (not day or (day.effective_on,day.known_on)==(effective,known)),
                '指定日期和问题不一致。')
        project = clean(spec['project']) if 'project' in spec else ''
        world = spec.get('world','creative' if purpose=='creative' else 'real')
        require(world in ('real','fiction','creative','context') and
                (world=='creative') == (purpose=='creative'), '查证用途不符。')
        return cls(project,world,effective,known,bool(day or 'known_on' in spec or 'effective_on' in spec))

    def admits(self, note, *, question=False):
        role = kind(note)
        if role=='derived' or role=='question' and not question:
            return False
        if question:
            if self.world!='real' or role!='question':
                return False
            role='original'
        if self.world!='creative' and role != {'real':'original','fiction':'fiction','context':'context'}[self.world]:
            return False
        # Explicit project partitions only. No label is not proof of irrelevance.
        p = partitions(note)
        return not self.project or not p or self.project in p

    def permit_day(self, note, received):
        return bool(received and received<=self.known_on and
                    validity(note,date.fromisoformat(self.effective_on))=='no_explicit_exclusion')


def received_days(book):
    """When this exact live edition entered the controlled bank, not publication."""
    days = {}
    for e in book.history:
        if e['op']!='sync':
            continue
        if not days and e['version'][0]==1:
            days.update(dict.fromkeys(book.cp['files'],e['version'][2][1]))
        for d in e['removed']:
            days.pop(d,None)
        for d in e['changed']:
            days[d]=e['version'][2][1]
    return days
