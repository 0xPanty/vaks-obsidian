"""Bounded, veto-only inventory audit for decisions. No historical text is returned."""
from __future__ import annotations

from datetime import date, datetime
import sqlite3

from .common import VAULT_TZ, open_db
from .continuity import notice_stamp
from .learning import hash_text
from .policy import validity, domains
from .rule_binding import prior_value, quoted_value

MAX_GENERATIONS = 4096
MAX_EDITS = 8192
MAX_BYTES = 32 * 1024 * 1024
_INVENTORY = object()
UNCONFIRMED = '当前范围的历史原件或同步记录未完整核实，请核对历史版本和复核额度。'


def _inventory(book):
    """Recover the first in-scope inventory from the checkpoint and signed deltas.

    The baseline sync normally has an empty changed list. Do not infer a
    missing edition from a second, unchanged call to sync. A catalogue first
    indexed at generation one and adopted unchanged is also a real baseline.
    """
    history = {}
    latest = 0
    for e in book.history:
        if e['op'] != 'sync':
            continue
        generation, fingerprint, _ = e['version']
        if e['sync_gap'] or generation > MAX_GENERATIONS:
            return None
        if generation == latest and latest:
            if (e['previous_generation'] != latest or history[latest]['version'][1] != fingerprint
                    or e['change_hashes'] or e['changed'] or e['removed']):
                return None
            continue
        if generation != latest + 1 or e['previous_generation'] != (latest or 1):
            return None
        history[generation] = e
        latest = generation
    if not latest or history[latest]['version'][:2] != book.version[:2]:
        return None

    archive = book.archive
    if archive.db is None:
        archive.db = open_db(book.ws.run/'catalog.sqlite', readonly=True)
        archive.db.execute('BEGIN')
    db = archive.db
    if len(book.cp['files']) > MAX_EDITS:
        return None
    files = dict(book.cp['files'])
    remaining, budget = MAX_EDITS, MAX_BYTES
    editions = []
    next_day = date.max
    for gen in reversed(history):
        event = history[gen]
        snapshot = db.execute('SELECT fingerprint, created_at FROM snapshots WHERE generation=?',
                              (gen,)).fetchone()
        if not snapshot or snapshot['fingerprint'] != event['version'][1]:
            return None
        created = datetime.fromisoformat(snapshot['created_at'])
        if not created.tzinfo:
            return None
        received = created.astimezone(VAULT_TZ).date()
        if received > next_day or received > date.fromisoformat(event['version'][2][1]):
            return None
        next_day = received
        delta = event['change_hashes']
        if (len(delta) > remaining or set(delta) != set(event['changed']) | set(event['removed'])
                or set(event['removed']) != {k for k,v in delta.items() if not v[1]}):
            return None
        if gen == 1:
            if len(files) > remaining:
                return None
            initial = {doc:[None, stamp] for doc, stamp in files.items()}
            if delta and delta != initial:
                return None
            delta = initial
        remaining -= len(delta)
        for doc, (before, after) in delta.items():
            if files.get(doc) != after or before == after:
                return None
            row = db.execute("""
                SELECT j.action, j.rel, j.content_hash, r.bytes
                FROM journal j LEFT JOIN revision r USING(content_hash)
                WHERE j.generation=? AND j.doc_id=?
            """, (gen, doc)).fetchone()
            expected = ('removed',) if not after else ('added',) if not before else ('moved','updated')
            if (not row or row['action'] not in expected or
                    hash_text([row['content_hash'], row['rel']]) != (after or before)):
                return None
            if before:
                files[doc] = before
            else:
                del files[doc]
            if not after:
                continue
            if type(row['bytes']) is not int or not 0 <= row['bytes'] <= budget:
                return None
            budget -= row['bytes']
            note = archive.original(doc, gen, after)
            if book.domain not in domains(note, book.snap.space):
                return None
            editions.append((note, before, received))
    return tuple(editions) if not files else None


def _checked(book):
    # Book._access creates a new Archive for every transaction, including
    # the actual signature. Never carry this result from preview to signing.
    cache = book.archive.cache
    if _INVENTORY not in cache:
        try:
            cache[_INVENTORY] = _inventory(book)
        except (ValueError, TypeError, KeyError, IndexError, OSError, sqlite3.Error):
            cache[_INVENTORY] = None
    return cache[_INVENTORY]


def complete_catalogue(book):
    """No change to read/ask paths. Call only when vetting a replacement."""
    return _checked(book) is not None


def _registered_notice(book, old, ref, first):
    """An existing pending receipt, or one subsequently screened future addition."""
    doc = ref['doc_id']
    node = book.nodes[old]
    signed = node['version']
    stamp = notice_stamp(book, doc)
    if not stamp or stamp['day'] != first or stamp['source'] != hash_text(
            [ref['source_sha256'], ref['relative_path']]):
        return False
    pending = node.get('pending_start')
    if pending and pending != stamp:
        return False
    if signed[:2] == book.version[:2]:
        return True
    if book.version[0] != signed[0] + 1:
        return False
    later = [e for e in book.history if e['op'] == 'sync' and e['version'][0] > signed[0]
             and (e['changed'] or e['removed'])]
    if len(later) != 1:
        return False
    event = later[0]
    return (event['previous_generation'] == signed[0] and event['version'][:2] == book.version[:2]
            and event['previous_ledger'] == event['version'][2][0] == signed[2][0]
            and signed[2][1] <= event['version'][2][1] < first
            and event['change_hashes'] == {doc:[None, stamp['source']]}
            and (pending == stamp or event['screening'].get(old, {}).get(doc) == 'future_notice'))


def _covers_delay(book, old, decision):
    """No intervening write since onset. Recheck both dates on the same originals."""
    first, today = decision['since'], book.version[2][1]
    if first == today:
        return True
    node = book.nodes[old]
    if (first > today or any(e['version'][2][1] >= first for e in book.history)
            or node.get('dependencies') or any(label in book.nodes
                for branch in decision['branches'] for label in branch)):
        return False
    day = date.fromisoformat(first)
    for claim in (node['decision'], decision):
        if (claim.get('since', first) > first or
                claim.get('until') and claim['until'] <= today):
            return False
        for source in claim['sources']:
            anchor = source['anchor']
            note = book.snap.notes.get(anchor['doc_id'])
            if (not note or note.sha != anchor['source_sha256']
                    or note.path != anchor['relative_path']
                    or validity(note, day) != 'no_explicit_exclusion'
                    or validity(note) != 'no_explicit_exclusion'
                    or not book._guard(anchor)):
                return False
    return True


def calendar_fresh(book, old, decision, ref, raw):
    """A scheduled document is not a new ruling on an intervening dispute."""
    from .adjudication import _document_key, _preexisting
    signed = book.nodes[old]['version']
    first = decision['since']
    if (signed[2][0] != book.version[2][0] or not _registered_notice(book, old, ref, first)
            or not signed[2][1] < first or not _covers_delay(book, old, decision)
            or any(e.get('id') == old and e['op'] in ('recheck','resolve','withdraw')
                   for e in book.history)):
        return False
    items = _checked(book)
    if items is None:
        return False
    value = quoted_value(decision) or quoted_value(dict(decision, statement=raw))
    found = False
    for note, previous, received in items:
        if note.doc_id == ref['doc_id']:
            if (found or previous or note.sha != ref['source_sha256']
                    or note.path != ref['relative_path']
                    or validity(note, received) != 'scheduled'
                    or validity(note, date.fromisoformat(signed[2][1])) != 'scheduled'
                    or validity(note) != 'no_explicit_exclusion'):
                return False
            found = True
        elif (_preexisting(raw, (_document_key(note),)) or value and prior_value(note, decision, value)):
            return False
    return found
