"""Synthetic scope inventories. Run with python -m unittest tests.test_inventory4."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import guarded_loop
import second_opinion
from vaks.common import IntegrityError, canonical, digest
from vaks.indexing import index
from vaks.learning import slot
from vaks.loop import Loop
from vaks.workspace import Workspace


def payload_bytes(journal):
    """UTF-8 bytes of the old/new JSON plus both columns of each shared object.

    The unmodified card columns cancel out. This is not SQLite page usage.
    """
    db = journal.db
    cards = db.execute('SELECT * FROM cards').fetchall()
    old = sum(len(canonical(journal.decode(r)).encode()) for r in cards)
    new = sum(len(r['data'].encode()) for r in cards)
    shared = sum(len(k.encode()) + len(s.encode()) for k, s in db.execute('SELECT id,data FROM inventories'))
    return old, new + shared


class Inventory(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.notes = base/'notes'
        self.run = base/'state'
        self.notes.mkdir()
        self.origin = self.notes/'白桦.md'
        self.origin.write_text('白桦节入场需要胸卡。\n')
        self.other = self.notes/'他组.md'
        self.other.write_text('---\ndomain: 他组\n---\n白桦节入场需要白帽。\n')
        for i in range(15):
            (self.notes/f'背景{i}.md').write_text(f'书架位置在第{i}排。\n')
        self.sync()
        self.app = self.open()
        self.task = dict(domain='花园', topic='入场', subject='白桦节', question='白桦节入场需要什么？')

    def sync(self):
        index(self.notes, self.run, space='花园', frozen=False)

    def open(self, *, write=True, bank='unit', loop=Loop):
        ws = Workspace.open(self.run, semantic='off')
        self.addCleanup(ws.close)
        app = loop(ws, bank, write)
        self.addCleanup(app.close)
        return app

    def request(self, app, **kwargs):
        j = app.journal
        task = {**self.task, **kwargs}
        note = next(n for n in j.snap.notes.values() if n.path == self.origin.name)
        return dict(op='learn', snapshot=j.snap.fingerprint, ledger=j.ledger(task),
                    sources=[dict(note.anchor(1, 1), relative_path=note.path)],
                    outcome='success') | task

    def count(self, app):
        return app.journal.db.execute('SELECT COUNT(*) FROM inventories').fetchone()[0]

    def test_payload_bytes_and_duplicate(self):
        app = self.app
        for i in range(14):
            request = self.request(app, topic=f'事项{i}')
            rid = app.invoke(request)['id']
            self.assertEqual(rid, app.invoke(request)['id'])
        self.assertEqual(self.count(app), 1)
        old, new = payload_bytes(app.journal)
        # 16 hex digests in a compact list. Per-card ref replaces that list
        # with a quoted 64-byte address and four additional field-name bytes.
        size = 67 * 16 + 1
        self.assertEqual(old - new, 14 * (size - 70) - (size + 64))
        queries = []
        j = self.open(write=False).journal
        j.db.set_trace_callback(queries.append)
        rows = list(j.rows('花园'))
        self.assertEqual(len(rows), 14)
        self.assertEqual(sum('SELECT data FROM inventories' in sql for sql in queries), 1)
        rows[0][0]['inventory'].clear()
        self.assertEqual(len(rows[1][0]['inventory']), 16)
        self.assertEqual(self.count(self.open()), 1)

    def test_candidate_release_history_and_guarded_subclass(self):
        for cls in (Loop, guarded_loop.Loop):
            app = self.open(loop=cls)
            req = self.request(app, outcome='candidate')
            first = app.invoke(req)
            review = second_opinion.present(app.ws, self.task, req['sources'])
            later = second_opinion.release(app, self.task, first['id'], review['token'], 'allow')
            self.assertEqual(later['status'], 'active')
            reader = self.open(loop=cls, write=False)
            cards = reader.invoke(dict(op='list', domain='花园'))['cards']
            self.assertEqual([x['status'] for x in cards], ['active', 'superseded'])
            self.assertEqual(cards[0]['prior'], first['id'])
            self.assertFalse(any('inventory' in k for c in cards for k in c))
            self.assertEqual(self.count(reader), 1)
            self.assertTrue(reader.invoke(dict(op='ask', **self.task))['ok'])

    def test_domain_revision_independent_of_global_snapshot(self):
        self.app.invoke(self.request(self.app))
        self.other.write_text('---\ndomain: 他组\n---\n白桦节取消。')
        self.sync()
        app = self.open()
        app.invoke(self.request(app, topic='异域更新'))
        self.assertEqual(self.count(app), 1)
        rows = list(app.journal.rows('花园'))
        self.assertEqual({s for _, s in rows}, {'active'})
        self.assertEqual(len({c['snapshot'] for c, _ in rows}), 2)
        # Truly new objects are allowed. Supersession in an unlinked notice
        # is not, even when no byte changed in the source of the original card.
        (self.notes/'新页.md').write_text('榕树节开放。')
        self.sync()
        app = self.open()
        app.invoke(self.request(app, topic='新增事项'))
        self.assertEqual(self.count(app), 2)
        self.assertEqual({s for _, s in app.journal.rows('花园')}, {'active'})
        (self.notes/'新通知.md').write_text('白桦节活动取消。')
        self.assertEqual({s for _, s in app.journal.rows('花园')}, {'sync_required'})
        self.sync()
        app = self.open(write=False)
        self.assertEqual({s for _, s in app.journal.rows('花园')}, {'scope_changed'})
        self.origin.unlink()
        self.sync()
        self.assertEqual({s for _, s in self.open(write=False).journal.rows('花园')}, {'stale_source'})

    def test_rename_unquoted_member(self):
        self.app.invoke(self.request(self.app))
        (self.notes/'背景1.md').rename(self.notes/'另一名称.md')
        self.sync()
        self.assertEqual(next(self.open(write=False).journal.rows('花园'))[1], 'scope_changed')

    def test_unlinked_alias_change_cannot_reuse_the_old_location(self):
        self.origin.write_text('晨光剧社（CG）晚会集合点在北门。')
        self.sync()
        app = self.open()
        task = dict(self.task, subject='晨光剧社', topic='集合', question='CG 晚会在哪里集合？')
        app.invoke(self.request(app, **task))
        self.assertEqual(next(app.journal.rows('花园'))[1], 'active')
        # Each revision adds just one note relative to the learned snapshot.
        notice = self.notes/'新页.md'
        for update in ('CG 晚会集合点改到西门。', 'CG 晚會集合點改為西門。', 'CG 晚会取消。',
                       'CG 晚會延期。', 'CG meeting moved to the west entrance.',
                       'CG meeting cancelled.', 'CG event postponed.', 'CG meeting rescheduled.'):
            with self.subTest(update=update):
                notice.write_text(update)
                self.sync()
                reader = self.open(write=False)
                self.assertEqual(next(reader.journal.rows('花园'))[1], 'scope_changed')
                answer = reader.invoke(dict(op='ask', mode='explain', **task))
                self.assertEqual(answer['memory']['state'], 'suspended')
                self.assertFalse(any(h['origin'] in ('path', 'method') for h in answer['hits']))

    def make_legacy(self):
        """Restore the pre-upgrade schema and literal card JSON in a throwaway DB."""
        app = self.app
        first = app.invoke(self.request(app, outcome='candidate'))
        app.invoke(self.request(app, replace=first['id']))
        app.invoke(self.request(app, topic='材料', outcome='candidate'))
        j = app.journal
        app.invoke(dict(op='revoke', id=j.head(slot(self.task))['id']))
        rows = j.db.execute('SELECT * FROM cards ORDER BY seq').fetchall()
        for row in rows:
            raw = canonical(j.decode(row))
            j.db.execute('UPDATE cards SET data=?,sha=? WHERE id=?', (raw, digest(raw), row['id']))
        j.db.execute('DROP TABLE inventories')
        j.db.execute("DELETE FROM meta WHERE k='inventory_format'")
        return j

    def test_read_only_legacy_then_atomic_upgrade(self):
        j = self.make_legacy()
        report = j.report({'domain': '花园'})
        raw = [canonical(j.decode(r)) for r in j.db.execute('SELECT * FROM cards ORDER BY seq')]
        reader = self.open(write=False)
        self.assertEqual(reader.journal.report({'domain': '花园'}), report)
        self.assertIsNone(j.db.execute("SELECT 1 FROM sqlite_master WHERE name='inventories'").fetchone())
        upgraded = self.open()
        self.assertEqual(self.count(upgraded), 1)
        self.assertEqual([canonical(j.decode(r)) for r in j.db.execute('SELECT * FROM cards ORDER BY seq')], raw)
        self.assertEqual(reader.journal.report({'domain': '花园'}), report)
        upgraded.invoke(self.request(upgraded, topic='新写入'))
        self.assertEqual(self.count(upgraded), 1)
        self.assertEqual(len(list(reader.journal.rows('花园', history=True))), 4)

    def test_corrupt_legacy_rolls_back_the_whole_upgrade(self):
        j = self.make_legacy()
        j.db.execute("UPDATE cards SET sha='bad' WHERE seq=3")
        before = list(j.db.execute('SELECT * FROM cards ORDER BY seq'))
        with self.assertRaises(IntegrityError):
            self.open()
        self.assertEqual(before, list(j.db.execute('SELECT * FROM cards ORDER BY seq')))
        self.assertIsNone(j.db.execute("SELECT 1 FROM sqlite_master WHERE name='inventories'").fetchone())

    def test_damaged_inventory_even_if_scope_unchanged(self):
        self.app.invoke(self.request(self.app))
        self.app.invoke(self.request(self.app, topic='待核事项', outcome='candidate'))
        reader = self.open(write=False)
        self.assertEqual(len(list(reader.journal.rows('花园'))), 2)
        db = self.app.journal.db
        db.execute("UPDATE inventories SET data='[]'")
        for topic in ('入场', '待核事项'):
            with self.assertRaises(IntegrityError):
                list(reader.journal.rows('花园', topic))
        with self.assertRaises(IntegrityError):
            self.app.invoke(self.request(self.app, topic='另一个事项'))
        self.assertEqual(db.execute('SELECT count(*) FROM cards').fetchone()[0], 2)
        db.execute('DELETE FROM inventories')
        with self.assertRaises(IntegrityError):
            reader.journal.head(slot(self.task))
        with self.assertRaises(IntegrityError):
            self.app.invoke(self.request(self.app, topic='不能静默补回'))
        self.assertEqual(self.count(self.app), 0)
        db.execute('DROP TABLE inventories')
        with self.assertRaises(IntegrityError):
            self.open()

    def test_valid_foreign_revision_cannot_be_substituted(self):
        self.app.invoke(self.request(self.app))
        (self.notes/'新页.md').write_text('白桦节取消。')
        self.sync()
        app = self.open()
        app.invoke(self.request(app, topic='更新'))
        db = app.journal.db
        old, new = [json.loads(r[0]) for r in db.execute('SELECT data FROM cards ORDER BY seq')]
        old['inventory_ref'] = new['inventory_ref']
        raw = canonical(old)
        db.execute('UPDATE cards SET data=?,sha=? WHERE seq=1', (raw, digest(raw)))
        with self.assertRaises(IntegrityError):
            list(app.journal.rows('花园'))
