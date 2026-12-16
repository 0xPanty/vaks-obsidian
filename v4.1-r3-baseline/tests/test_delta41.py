"""One-hop scope inventory storage, using only throwaway databases."""
import json
from unittest import TestCase

from tests import test_inventory4
from vaks import inventory
from vaks.common import IntegrityError, canonical, digest, open_db, transaction
from vaks.learning import SCHEMA


class Delta(TestCase):
    def setUp(self):
        self.db = db = open_db(':memory:')
        self.addCleanup(db.close)
        db.executescript(SCHEMA)
        with transaction(db):
            inventory.prepare(db, 'bank', None, True)
        self.fingerprints = [digest(f'page{i}') for i in range(336)]

    def insert(self, label, items, domain='garden'):
        card = dict(domain=domain, scope_hash=digest(label), id=label, inventory=sorted(items))
        raw = inventory.compact(self.db, 'bank', card)
        self.db.execute('INSERT INTO cards(id,slot,domain,topic,data,sha) VALUES(?,?,?,?,?,?)',
                        (label, label, domain, label, raw, digest(raw)))
        return json.loads(raw)

    def obj(self, card):
        row = self.db.execute('SELECT data FROM inventories WHERE id=?', (card['inventory_ref'],)).fetchone()
        return json.loads(row[0])

    def restore(self, card, binding='bank', cache=None):
        return inventory.restore(self.db, binding, card.copy(), cache)['inventory']

    def marker(self):
        return self.db.execute("SELECT v FROM meta WHERE k='inventory_format'").fetchone()[0]

    def test_checkpoints_and_unbounded_number_of_edits(self):
        rows = []
        with transaction(self.db):
            for i in range(100):
                items = self.fingerprints[i:] + [digest(f'change{j}') for j in range(i)]
                card = self.insert(str(i), items)
                rows.append((card, sorted(items)))
        full, delta, cache = set(), 0, {}
        for card, expected in rows:
            obj = self.obj(card)
            if isinstance(obj, list):
                full.add(card['inventory_ref'])
            else:
                self.assertIn(obj['base'], full)
                delta += 1
            restored = self.restore(card, cache=cache)
            self.assertEqual(restored, expected)
            restored.clear()
            self.assertEqual(self.restore(card, cache=cache), expected)
        self.assertGreaterEqual(len(full), 2)
        self.assertGreater(delta, 90)
        self.assertLessEqual(len(cache), 4)

    def test_bases_bound_to_domain_and_journal(self):
        with transaction(self.db):
            a = self.insert('original', self.fingerprints)
            x = self.insert('other', self.fingerprints, 'another')
            b = self.insert('changed', self.fingerprints[1:])
        obj = self.obj(b)
        self.assertEqual(obj['base'], a['inventory_ref'])
        cache = {}
        self.restore(b, cache=cache)
        for wrong in (dict(b, domain='another'), dict(b, scope_hash=a['scope_hash'])):
            with self.assertRaises(IntegrityError):
                self.restore(wrong, cache=cache)
        with self.assertRaises(IntegrityError):
            self.restore(b, binding='foreign', cache=cache)
        obj.update(base=x['inventory_ref'], scope=x['scope_hash'])
        self.db.execute('UPDATE inventories SET data=? WHERE id=?', (canonical(obj), b['inventory_ref']))
        with self.assertRaises(IntegrityError):
            self.restore(b)

    def test_reject_invalid_deltas_even_when_looking_up_candidate(self):
        with transaction(self.db):
            a = self.insert('a', self.fingerprints)
            b = self.insert('b', self.fingerprints[1:])
            c = self.insert('c', self.fingerprints[2:])
        obj = self.obj(c)
        variants = ['{', 'null', '[]', ' '+canonical(obj), canonical(dict(obj, add='bad')),
                    canonical(dict(obj, bad=[])), canonical(dict(obj, drop=[])),
                    canonical(dict(obj, drop=[digest('absent')])),
                    canonical(dict(obj, drop=list(reversed(obj['drop'])))),
                    canonical(dict(obj, add=[self.fingerprints[2]])),
                    canonical(dict(obj, base=c['inventory_ref'])),
                    canonical(dict(obj, base=b['inventory_ref'], scope=b['scope_hash'],
                                   drop=[self.fingerprints[1]]))]
        for raw in variants:
            with self.subTest(raw=raw):
                self.db.execute('UPDATE inventories SET data=? WHERE id=?', (raw, c['inventory_ref']))
                with self.assertRaises(IntegrityError):
                    self.restore(c)
                with self.assertRaises(IntegrityError), transaction(self.db):
                    self.insert('c', self.fingerprints[2:])
        self.db.execute('DELETE FROM inventories WHERE id=?', (a['inventory_ref'],))
        with self.assertRaises(IntegrityError):
            self.restore(b)
        with self.assertRaises(IntegrityError), transaction(self.db):
            self.insert('a', self.fingerprints)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM cards').fetchone()[0], 3)

    def test_first_delta_and_marker_rollback(self):
        with transaction(self.db):
            self.insert('base', self.fingerprints)
        self.assertEqual(self.marker(), 'inventory.1')
        with self.assertRaises(RuntimeError), transaction(self.db):
            self.insert('new', self.fingerprints + [digest('new')])
            self.assertEqual(self.marker(), 'inventory.2')
            raise RuntimeError('interrupted')
        self.assertEqual(self.marker(), 'inventory.1')
        for table in ('cards', 'inventories'):
            self.assertEqual(self.db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0], 1)
        with transaction(self.db):
            new = self.insert('new', self.fingerprints + [digest('new')])
        self.assertEqual(len(self.restore(new)), 337)
        self.db.execute("UPDATE meta SET v='inventory.1' WHERE k='inventory_format'")
        with self.assertRaises(IntegrityError):
            self.restore(new)

    def test_inline_migration_with_many_versions(self):
        expected = []
        with transaction(self.db):
            self.db.execute('DROP TABLE inventories')
            self.db.execute("DELETE FROM meta WHERE k='inventory_format'")
            for i in range(35):
                label = f'legacy{i}'
                card = dict(domain='garden', id=label, scope_hash=digest(label),
                            inventory=sorted(self.fingerprints[i:]))
                raw = canonical(card)
                expected.append(raw)
                self.db.execute('INSERT INTO cards(id,slot,domain,topic,data,sha) VALUES(?,?,?,?,?,?)',
                                (label, label, 'garden', label, raw, digest(raw)))
        def parse(row):
            return json.loads(row['data'])
        with transaction(self.db):
            inventory.prepare(self.db, 'bank', parse, True)
        self.assertEqual(self.marker(), 'inventory.2')
        rows = self.db.execute('SELECT data FROM cards ORDER BY seq')
        actual = [canonical(inventory.restore(self.db, 'bank', parse(row))) for row in rows]
        self.assertEqual(actual, expected)

    def test_new_notice_suspends_card_having_delta_inventory(self):
        # Share the synthetic 4.0 fixture without re-registering its tests.
        fixture = test_inventory4.Inventory()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        for i in range(30):
            (fixture.notes/f'标本{i}.md').write_text(f'第{i}册')
        fixture.sync()
        app = fixture.open()
        app.invoke(fixture.request(app, topic='原稿'))
        (fixture.notes/'标本2.md').write_text('第2册改稿')
        fixture.sync()
        app = fixture.open()
        app.invoke(fixture.request(app, topic='改后'))
        self.assertEqual(app.journal.db.execute("SELECT v FROM meta WHERE k='inventory_format'").fetchone()[0],
                         'inventory.2')
        self.assertEqual(next(app.journal.rows('花园','改后'))[1], 'active')
        (fixture.notes/'无链接新通知.md').write_text('白桦节活动全部取消。')
        self.assertEqual(next(app.journal.rows('花园','改后'))[1], 'sync_required')
        fixture.sync()
        reader = fixture.open(write=False)
        self.assertEqual(next(reader.journal.rows('花园','改后'))[1], 'scope_changed')
