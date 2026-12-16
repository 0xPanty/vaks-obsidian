"""Text-free, revocable, one-hop hints for an experimental source search.

A hint is a local bookmark, not a signed object. Only accept it from the
trusted host that ran discovery. A checksum detects accidental edits. A
fully fabricated hint still cannot add text or grant any fact authority.
"""
from __future__ import annotations

from datetime import date

from .arrival42 import context
from .batch42 import ERRORS
from .draft42 import _premises
from .edition_history import complete_catalogue
from .initiative42 import NO_AUTHORITY, _distinct, _latest, _metadata, _readable
from .scope42 import generated as _generated, key as _key, kind, continuous, lead
from .learning import hash_text, require, text_of
from .policy import validity
from .workspace import params

FORMAT = 'source-trail/1'
PURPOSES = ('fact', 'creative')
MAX_ADDITIONS = 8


class Originals:
    """Apply the additional source exclusion to AI3 without mutating Book."""
    def __init__(self, book):
        self._book = book

    def __getattr__(self, name):
        return getattr(self._book, name)

    def _guard(self, ref, *, proof=True):
        note = self._book.snap.notes.get(ref['doc_id'])
        return bool(note and not _generated(note) and self._book._guard(ref, proof=proof))

    def question_ref(self, doc):
        return lead(self._book,self._book.snap.notes.get(doc))


def _original(book, ref):
    return not _generated(book.snap.notes[ref['doc_id']]) and _readable(book, ref)


def _valid(row):
    return (type(row) is dict and row.get('checksum') ==
            hash_text({k:v for k,v in row.items() if k != 'checksum'}))


def _unapproved(row):
    return all(row.get(k) is False for k in NO_AUTHORITY)


def _pack(book, ref):
    anchor = {k:v for k,v in ref.items() if k != 'text'}
    return [_key(book, anchor['doc_id']), anchor['start'], anchor['end'], hash_text(anchor)]


def remember(book, result):
    """Return only compact pointers. No AI prose, raw excerpt, question or path."""
    links = []
    try:
        if not (_valid(result) and _unapproved(result) and result.get('status') == 'complete'):
            return []
        with book._access():
            book._project()
            event = _latest(book)
            if (not event or event is not book.history[-1] or event['version'] != book.version
                    or book.seq != result['revision'] or hash_text(event) != result['receipt']
                    or event.get('sync_gap') or event['removed'] or not complete_catalogue(book)):
                return []
            if result.get('inputs') and not continuous(book,book.seq,result['inputs']):
                return []
            for item in result['findings']:
                if item['kind'] not in ('proposal', 'transfer'):
                    continue
                draft = item['review']
                joint = len(event['changed']) > 1
                if (not _valid(draft) or draft['status'] != 'pending_review' or not _unapproved(draft)
                        or not _unapproved(item) or draft['revision'] != book.seq
                        or (draft.get('stage') == 'joint') != joint
                        or draft['ticket'] != hash_text([book.identity, book.seq, book.version])
                        or not _premises(book, draft, event, {'changed': []}, joint)):
                    continue
                evidence = draft['evidence']
                refs = [{k:v for k,v in r.items() if k != 'text'} for r in evidence.values()]
                # Never turn a partial line, a changed excerpt, or a same-document
                # self-loop into a shortcut past a potentially missing exception.
                if (len({r['doc_id'] for r in refs}) != len(refs)
                        or any(not _original(book, r) or context(book.snap.notes[r['doc_id']], r,
                                                                  edited=False) for r in refs)):
                    continue
                creative = (item['kind']=='transfer'
                            or any(kind(book.snap.notes[r['doc_id']])!='original' for r in refs)
                            or any(
                    x['role'] == '启发' for x in item['uses'].values()))
                pins = sorted(_pack(book, r) for r in refs)
                row = dict(format=FORMAT, revision=book.seq, receipt=result['receipt'],
                           purpose='creative' if creative else 'fact', pins=pins,
                           inputs=result.get('inputs') or sorted(p[0] for p in pins))
                link = dict(row, checksum=hash_text(row))
                if link not in links:
                    links.append(link)
            stamp = [book.seq, book.version]
        book.confirm(stamp)
        return links
    except ERRORS:
        return []


def _changed(book, row):
    """Refuse resurrection, including delete-and-restore and ledger round trips.

    Later additions are handled as new context, never silently deemed unrelated.
    No earlier edition is passed to an answering model.
    """
    rev = row['revision']
    require(type(rev) is int and 0 < rev <= book.seq, '回执无效。')
    event = book.history[rev-1]
    require(event['op'] == 'sync' and hash_text(event) == row['receipt']
            and not event['removed'] and not event.get('sync_gap'), '来源批次不符。')
    ledger, day = event['version'][2]
    require(ledger == book.version[2][0], '登记已变化。')
    if day != book.version[2][1]:
        before = date.fromisoformat(day)
        now = date.fromisoformat(book.version[2][1])
        require(not any(validity(book.snap.notes[k], before) != validity(book.snap.notes[k], now)
                        for k in book.cp['files']), '适用日期已变化。')
    newer = []
    for e in book.history[rev:]:
        require(e['version'][2][0] == ledger, '登记有过变化。')
        if e['op'] != 'sync':
            continue
        require(not e['removed'] and not e['sync_gap']
                and not any(e['change_hashes'][k][0] for k in e['changed']),
                '原件有撤回、编辑或断档。')
        newer.extend(e['changed'])
        require(len(newer) <= MAX_ADDITIONS, '新原件太多，需要重新发现。')
    return set(event['changed']), newer


def _resolve(book, row, purpose, reader, keys):
    params(row, ('format', 'revision', 'receipt', 'purpose', 'pins', 'checksum'), ('inputs',))
    require(row['format'] == FORMAT and _valid(row)
            and row['purpose'] in PURPOSES and (purpose == 'creative' or row['purpose'] == 'fact'),
            '用途或完整性不符。')
    original, newer = _changed(book, row)
    if 'inputs' in row:
        require(continuous(book,row['revision'],row['inputs']),'上游输入已不可读。')
    pins = row['pins']
    require(isinstance(pins, list) and 2 <= len(pins) <= 12 and pins == sorted(pins), '关联数量错误。')
    refs, docs = [], set()
    for key, a, b, digest in pins:
        doc = keys[key]
        note = book.snap.notes[doc]
        require(type(a) is type(b) is int and note.front_end < a <= b <= len(note.lines)
                and doc in reader.allowed and doc not in docs
                and (purpose=='creative' or kind(note)=='original'), '原件不可用。')
        ref = dict(note.anchor(a, b), relative_path=note.path)
        require(digest == hash_text(ref) and _original(book, ref)
                and not context(note, ref, edited=False) and _distinct(reader, ref, refs),
                '原件身份、可见内容或来源不符。')
        refs.append(ref)
        docs.add(doc)
    require(docs & original and not docs.intersection(newer), '缺少起点。')
    return refs, newer


def resolve(book, links, purpose, reader):
    """For use inside an existing projected Book._access() transaction."""
    if not links or not complete_catalogue(book):
        return []
    keys = {_key(book, d):d for d in reader.allowed}
    found = []
    for row in links:
        try:
            pair = _resolve(book, row, purpose, reader, keys)
            if pair not in found:
                found.append(pair)
        except ERRORS:
            continue
    return found


def material(book, ref):
    n = book.snap.notes[ref['doc_id']]
    return dict(text=text_of(book.snap, ref), **_metadata(n), **context(n, ref, edited=False))
