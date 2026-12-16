"""Journal-scoped content addresses with full or one-hop inventory storage.

The card still binds the entire sorted fingerprint list. A delta is a physical
encoding only. Both its full base and its logical result must authenticate in
the same domain and journal. Writes and upgrades share the card transaction.
"""
from __future__ import annotations

import json
import re

from .common import IntegrityError, canonical, digest

_SHA = re.compile(r'[0-9a-f]{64}')
_VERSION = 'inventory.1'  # logical addresses, including all 4.0 objects
_DELTA = 'inventory.2'    # storage marker, upgraded on first delta only


def _check(ok):
    if not ok:
        raise IntegrityError('经验范围清单缺失、破损或版本不符')


def _sha(x):
    return isinstance(x, str) and _SHA.fullmatch(x)


def _validate(items, *, empty=False):
    _check(isinstance(items, list) and (empty or items) and
           all(_sha(x) for x in items) and
           all(a < b for a, b in zip(items, items[1:])))


def _address(binding, card, raw):
    return digest(canonical([_VERSION, binding, card['domain'], card['scope_hash'], digest(raw)]))


def _json(raw):
    _check(isinstance(raw, str))
    try:
        result = json.loads(raw)
        _check(canonical(result) == raw)
        return result
    except (ValueError, RecursionError) as exc:
        raise IntegrityError('经验范围清单格式异常') from exc


def _fetch(db, address):
    row = db.execute('SELECT data FROM inventories WHERE id=?', (address,)).fetchone()
    _check(row and isinstance(row[0], str))
    return row[0]


def _expand(db, binding, card, address, raw, cache=None):
    """Return the exact items and the full checkpoint for future writes.

    No recursion. A pointer to another delta, even one with a valid digest,
    is invalid. Cache is private to one Journal.rows cursor and never reused
    by a writer. It holds at most one checkpoint and one logical result.
    """
    value = _json(raw)
    if isinstance(value, list):
        _validate(value)
        _check(_address(binding, card, raw) == address)
        return value, (address, card['scope_hash'], value)

    _check(isinstance(value, dict) and set(value) == {'base', 'scope', 'add', 'drop'})
    base, scope = value['base'], value['scope']
    _check(_sha(base) and _sha(scope) and base != address)
    marker = db.execute("SELECT v FROM meta WHERE k='inventory_format'").fetchone()
    _check(marker and marker[0] == _DELTA)
    key = (binding, card['domain'], scope, base)
    if cache is not None and cache.get('base_key') == key:
        original = cache['base']
    else:
        source = _fetch(db, base)
        original = _json(source)
        _validate(original)
        context = dict(domain=card['domain'], scope_hash=scope)
        _check(_address(binding, context, source) == base)
        if cache is not None:
            cache.update(base_key=key, base=tuple(original))
    _validate(value['add'], empty=True)
    _validate(value['drop'], empty=True)
    before, add, drop = set(original), set(value['add']), set(value['drop'])
    _check((add or drop) and drop <= before and before.isdisjoint(add))
    items = sorted((before - drop) | add)
    _check(items and _address(binding, card, canonical(items)) == address)
    return items, (base, scope, original)


def _encode(db, binding, card, raw, before_seq):
    # Reuse only a checkpoint proven by the previous same-domain card. When
    # the difference grows too large, this revision becomes a new full base.
    sql = 'SELECT data,sha FROM cards WHERE domain=?'
    args = [card['domain']]
    if before_seq is not None:  # during inline migration later rows are still legacy
        sql += ' AND seq<?'
        args.append(before_seq)
    row = db.execute(sql + ' ORDER BY seq DESC LIMIT 1', args).fetchone()
    if not row:
        return raw
    _check(isinstance(row[0], str) and digest(row[0]) == row[1])
    prior = _json(row[0])
    _check(isinstance(prior, dict) and prior.get('domain') == card['domain'] and
           _sha(prior.get('scope_hash')) and _sha(prior.get('inventory_ref')))
    ref = prior['inventory_ref']
    _, (base, scope, original) = _expand(db, binding, prior, ref, _fetch(db, ref))
    before, now = set(original), set(card['inventory'])
    if before == now:
        return raw
    delta = canonical(dict(base=base, scope=scope, add=sorted(now-before), drop=sorted(before-now)))
    if 4 * len(delta) > len(raw):
        return raw
    db.execute("UPDATE meta SET v=? WHERE k='inventory_format' AND v=?", (_DELTA, _VERSION))
    _check(db.execute("SELECT 1 FROM meta WHERE k='inventory_format' AND v=?", (_DELTA,)).fetchone())
    return delta


def compact(db, binding, card, *, before_seq=None):
    """Return a storage copy. Never replace or repair an existing object."""
    _check(db.in_transaction)
    items = card['inventory']
    _validate(items)
    raw = canonical(items)
    address = _address(binding, card, raw)
    row = db.execute('SELECT data FROM inventories WHERE id=?', (address,)).fetchone()
    if row is not None:
        if row[0] != raw:
            restored, _ = _expand(db, binding, card, address, row[0])
            _check(restored == items)
    else:
        # A missing, previously referenced object indicates damage.
        if before_seq is None:
            ref = '"inventory_ref":"' + address + '"'
            _check(not db.execute('SELECT 1 FROM cards WHERE domain=? AND instr(data,?) LIMIT 1',
                                  (card['domain'], ref)).fetchone())
        encoded = _encode(db, binding, card, raw, before_seq)
        db.execute('INSERT INTO inventories(id,data) VALUES(?,?)', (address, encoded))
    stored = card.copy()
    del stored['inventory']
    stored['inventory_ref'] = address
    return canonical(stored)


def restore(db, binding, card, cache=None):
    """Verify even candidates and unaffected scopes, never share a mutable list."""
    if 'inventory_ref' not in card:
        _validate(card.get('inventory'))  # read-only legacy database
        return card
    address = card.pop('inventory_ref')
    _check('inventory' not in card and _sha(address) and _sha(card.get('scope_hash')))
    key = (binding, card['domain'], card['scope_hash'], address)
    if cache is not None and cache.get('key') == key:
        card['inventory'] = list(cache['items'])
        return card
    items, _ = _expand(db, binding, card, address, _fetch(db, address), cache)
    if cache is not None:
        cache.update(key=key, items=tuple(items))
    card['inventory'] = items
    return card


def prepare(db, binding, parse, write):
    """Read legacy and 4.0 without rewriting. Migrate inline cards atomically."""
    marker, exists = db.execute("""SELECT (SELECT v FROM meta WHERE k='inventory_format'),
        EXISTS(SELECT 1 FROM sqlite_master WHERE type='table' AND name='inventories')""").fetchone()
    if marker is not None:
        _check(marker in (_VERSION, _DELTA) and exists)
        return
    _check(not exists)
    if not write:
        return
    db.execute('CREATE TABLE inventories(id TEXT PRIMARY KEY, data TEXT NOT NULL) WITHOUT ROWID')
    db.execute("INSERT INTO meta VALUES ('inventory_format',?)", (_VERSION,))
    last = 0
    while True:
        rows = db.execute('SELECT * FROM cards WHERE seq>? ORDER BY seq LIMIT 32', (last,)).fetchall()
        if not rows:
            break
        for row in rows:
            card = parse(row)
            _check('inventory' in card and 'inventory_ref' not in card)
            last = row['seq']
            raw = compact(db, binding, card, before_seq=last)
            db.execute('UPDATE cards SET data=?,sha=? WHERE seq=?', (raw, digest(raw), last))
