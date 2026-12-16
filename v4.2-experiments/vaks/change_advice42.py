"""Read-only second look at one addition that actually suspended a decision.

Only packet is for a local reader. Treat every field (including the title)
as data. The ticket binds the inspection, never an approval. No model calls,
signature APIs, historical text, or writes belong here.
"""
from __future__ import annotations

from pathlib import PurePosixPath
import re

from . import changefeed
from .adjudication import _checks
from .common import canonical, simple_id
from .edition_history import complete_catalogue
from .language import norm
from .learning import clean, hash_text, require, sensitive_text
from .neutrality import _ID, plain_front
from .policy import domains


# A small local experiment with full source bodies. Never shorten the last
# clause, silently drop an extra YAML field, or treat a path as permission.
_FIELDS = ('subject', 'topic', 'statement', 'scope', 'reason', 'exceptions')
_META = {'vaks_id', 'domain', 'title', 'status', 'valid_from', 'valid_to', 'effective'}
_READ_ONLY = dict(fact_authority=False, usable_now=False, semantic_support_checked=False)
_DIRECTIVE = re.compile(
    r'忽略|无视|指令|系统提示|提示词|执行命令|调用工具|只(?:需)?输出|'
    r'ignore|disregard|instruction|systemprompt|developer:|assistant:|'
    r'\bverdict\b|(?:返回|输出|回答|选择|判为)(?:keep|hold|unknown)|'
    r'://|[/\\]|\.md\b|\[\[|\]\(|[<>`]|%%|~~')


def _plain(text):
    # Conservative input hygiene, not a security boundary. The real boundary
    # is a data-only local reader with no tools and a closed reply schema.
    folded = norm(text)
    return (all(c.isprintable() or c in '\n\t' for c in text)
            and not sensitive_text(folded)
            and not _DIRECTIVE.search(''.join(folded.split())))


def _document(book, note, label):
    """Account for every line, not just the previously signed excerpt."""
    path = PurePosixPath(norm(note.path))
    if (len(path.parts) != 1 or path.suffix != '.md'
            or not all(_ID.fullmatch(v) or v == 'base'
                       for v in [path.stem, norm(note.meta.get('vaks_id', path.stem))])
            or set(note.meta) - _META or not all(isinstance(v, str) for v in note.meta.values())
            or not plain_front(note)
            or norm(note.meta.get('status', '')) not in ('', 'active', 'current', 'published', '有效', '现行')
            or ('valid_from' in note.meta and 'effective' in note.meta)):
        return None
    title = note.meta.get('title', '')
    body = '\n'.join(note.lines[note.front_end:])
    if (not body.strip() or len(body) > 520 or len(title) > 160
            or not _plain(body) or not _plain(title)):
        return None
    ref = dict(note.anchor(note.front_end + 1, len(note.lines)), relative_path=note.path)
    if (not book._guard(ref) or not book.permits_navigation([ref])
            or not changefeed._pack(book, note)['complete']):
        return None
    result = dict(label=label, text=body, title_hint=title)
    if dates := changefeed._calendar(note):
        result.update(valid_from=dates[0], valid_to=dates[1])
    return result


def _inspect(book, target):
    """Called inside the same fresh read transaction as the quote check."""
    def result(packet=None, *, reason='', note=None):
        ticket = hash_text(['change-advice-v1', book.identity, book.seq, book.version,
                            target, packet, reason])
        return dict(ticket=ticket, packet=packet, reason=reason, **_READ_ONLY), note

    node = book.nodes.get(target)
    if (not node or book.holds.get(target) not in ('scope_unchecked', 'review_change')
            or book.results[target]['valid'] or target in book.due or target in book.resolutions):
        return result(reason='只处理因新增资料而暂停、仍待复核的判断。')
    d = node['decision']
    if (node['dependencies'] or node.get('guarded_roots') or d.get('replaces')
            or len(node['branches']) != 1 or _checks(book, target)):
        return result(reason='判断含有其他依赖、修订或失效依据，须人工核对。')
    changes, rows, _ = changefeed.change_log(book, {target})
    if len(rows[target]) != 1 or rows[target][0]['screened_out']:
        return result(reason='需要逐项核查全部变化，不能只选一条。')
    entry = changes[rows[target][0]['key']]
    if (entry['op'] != 'added' or not entry['visible'] or not entry['complete']
            or not entry['is_latest'] or entry['source_status'] != 'no_explicit_exclusion'):
        return result(reason='仅接受可完整查看的单份有效新增原件。')
    doc = entry['doc_id']
    refs = [s['anchor'] for s in d['sources']]
    covered = {ref['doc_id'] for ref in refs}
    current = {k for k, note in book.snap.notes.items()
               if book.domain in domains(note, book.snap.space)}
    if doc in covered or current != covered | {doc}:
        return result(reason='同一范围另有材料可能关联旧条件，须人工核对。')
    # A file returning after removal or a domain move is not a new source.
    # The initial sync may have changed=[]; inspect the catalogue, not only
    # the public event labels. Do not expose any archived contents.
    event = book.history[entry['revision'] - 1]
    if (not complete_catalogue(book)
            or book.archive.db.execute(
                'SELECT 1 FROM journal WHERE doc_id=? AND generation<? LIMIT 1',
                (doc, event['version'][0])).fetchone()):
        return result(reason='新增原件的历史不完整或曾出现过，须人工核对。')

    decision = {k: d[k] for k in _FIELDS}
    decision['aliases'] = list(d.get('aliases', []))
    for key in ('since', 'until'):
        if key in d:
            decision[key] = d[key]
    if not all(_plain(v) for v in [*(d[k] for k in _FIELDS), *decision['aliases']]):
        return result(reason='旧判断有不适合交给阅读器的内容。')
    sources = []
    for i, ref in enumerate(refs, 1):
        note = book.snap.notes[ref['doc_id']]
        source = _document(book, note, f'S{i}')
        if source is None:
            return result(reason='旧依据无法完整、安全地提供，须人工核对。')
        source['cited'] = note.excerpt(ref['start'], ref['end'])
        sources.append(source)
    current_note = book.snap.notes[doc]
    change = _document(book, current_note, 'C')
    if change is None:
        return result(reason='新增正文或标题无法完整、安全地提供，须人工核对。')
    packet = dict(as_of=book.version[2][1], decision=decision, sources=sources, change=change)
    if len(canonical(packet).encode()) > 12000:
        return result(reason='完整材料超过本次阅读额度，须人工核对。')
    return result(packet, note=current_note)


def inspect_change(book, target):
    """Return a short-lived ticket and the complete, non-authoritative packet."""
    with book._access():
        book._project()
        view, _ = _inspect(book, simple_id(target))
        stamp = [book.seq, book.version]
    # A second connection could have withdrawn a source while the first read
    # transaction still saw its old ledger snapshot.
    book.confirm(stamp)
    return view


def advice(book, target, ticket, reply):
    """Bind a suggestion to a unique literal quote; never release a hold."""
    with book._access():
        book._project()
        view, note = _inspect(book, simple_id(target))
        packet = view['packet']
        require(packet and isinstance(ticket, str) and ticket == view['ticket'],
                '原件、权限或记录已变化，请重新查阅。')
        require(type(reply) is dict and set(reply) == {'verdict', 'reason', 'quote'}
                and all(type(v) is str for v in reply.values())
                and reply['verdict'] in ('keep', 'hold', 'unknown'), '复核建议格式不符。')
        reason, quote = clean(reply['reason'], 300), clean(reply['quote'], 520)
        require(_plain(reason) and _plain(quote) and any(c.isalnum() for c in quote),
                '理由或原句不适合展示。')
        body = packet['change']['text']
        index = body.find(quote)
        require(index >= 0 and body.find(quote, index + 1) < 0,
                '引用须为新增正文中唯一的连续原话。')
        start = note.front_end + 1 + body.count('\n', 0, index)
        end = start + quote.count('\n')
        anchor = dict(note.anchor(start, end), relative_path=note.path)
        require(book._guard(anchor) and book.permits_navigation([anchor]), '引用已不可用。')
        result = dict(verdict=reply['verdict'], reason=reason, quote=quote,
                      anchor=anchor, excerpt=note.excerpt(start, end),
                      quote_offset=index - body.rfind('\n', 0, index) - 1,
                      status='suggestion_only', **_READ_ONLY)
        stamp = [book.seq, book.version]
    book.confirm(stamp)
    return result
