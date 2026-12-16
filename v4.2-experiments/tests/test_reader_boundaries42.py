"""Public reproductions of withdrawal failures found during development."""
from unittest import TestCase

from lab.scenario42 import sandbox, ROOT
from tests.test_initiative42 import B, C, combine
from tests.test_draft42 import E
from vaks.common import IntegrityError
from vaks.initiative42 import follow_sync


def revoke(s, key):
    root = s.card(key)['roots'][0]
    s.call('withdraw', target=root, revision=s.call('status')['revision'], reason='已撤回整条依据。')


class WithdrawalTests(TestCase):
    def test_last_decision_invalidates_even_an_earlier_completed_item(self):
        with sandbox() as s:
            key = s.start()
            root = s.card(key)['roots'][0]
            s.put('c', C)
            s.put('d', B)
            seen = []

            def decide(packet):
                seen.append(packet)
                if len(seen) == 2:
                    s.call('withdraw', target=root, revision=s.call('status')['revision'], reason='撤回原件。')
                return combine('N1')

            result = follow_sync(s.notes, s.run, s.domain, s.domain, decide)
            self.assertEqual(len(seen), 2)
            self.assertIn(ROOT, str(seen[0]))
            self.assertNotIn(ROOT, str(result))
            self.assertEqual(result['status'], 'stale_batch')
            self.assertEqual(result['reviews'], {})
            self.assertFalse(result['sync']['current'])
            self.assertGreater(s.call('status')['revision'], result['sync']['revision'])
            self.assertFalse(s.card(key)['valid'])

    def test_unsynced_edit_also_closes_the_whole_batch(self):
        with sandbox() as s:
            s.start()
            s.put('c', C)

            def decide(packet):
                s.put('base', B)
                return combine('N1')

            result = follow_sync(s.notes, s.run, s.domain, s.domain, decide)
            self.assertEqual(result['status'], 'stale_batch')
            self.assertNotIn(ROOT, str(result))

    def test_provenance_at_signature_survives_later_edit_or_removal(self):
        for mode in ('same', 'edit', 'remove', 'id_change'):
            with self.subTest(mode=mode), sandbox() as s:
                s.put('base', ROOT, source_id='origin1')
                s.sync()
                revoke(s, s.approve())
                if mode == 'remove':
                    s.remove('base')
                elif mode in ('edit', 'id_change'):
                    s.put('base', ROOT + '又改了一段。', source_id='origin2' if mode == 'id_change' else 'origin1')
                s.put('b', '另一处转录的版本。', source_id='origin1')
                s.put('unrelated', '会场在旧车站旁边。', source_id='independent')
                s.sync()
                s.put('c', C)
                event = s.sync()
                view = s.call('inquire', doc_id='c', revision=event['revision'])
                self.assertNotIn('转录', str(view))
                self.assertIn('会场在旧车站旁边', str(view))
                self.assertNotIn(ROOT, str(view))

    def test_cached_revocation_does_not_escape_in_title_or_within_a_line(self):
        with sandbox() as s:
            revoke(s, s.start())
            s.put('b', B, title='转存的通知 ' + ROOT)
            s.put('x', '同事记道「' + ROOT + '」无需重印。')
            s.put('old', '会场前有几排展板。')
            s.sync()
            s.put('c', C)
            payload = dict(doc_id='c', revision=s.sync()['revision'])
            view = s.call('inquire', payload)
            self.assertNotIn(ROOT, str(view))
            self.assertEqual(set(view['request']['materials']), {'C', 'N1'})
            draft = s.call('inquire', **payload, turns=[dict(packet_sha256=view['packet_sha256'],
                                                            action=combine('N1'))])
            s.put('e', E, title=ROOT)
            s.sync()
            impact = s.call('draft-impact', draft=draft)
            self.assertIsNone(impact['packet'])
            self.assertNotIn(ROOT, str(impact))

    def test_change_title_cannot_republish_a_retracted_quote(self):
        with sandbox() as s:
            revoke(s, s.start())
            s.remove('base')
            updated = ROOT.replace('十七', '十九')
            s.put('a', updated)
            s.sync()
            new = s.approve('a', topic='北馆收件时点', statement=updated)
            s.put('memo', '松湾展览社的北馆普通展板改在十五点停止收件。', title=ROOT)
            s.sync()
            view = s.call('change-advice', target=new)
            self.assertNotIn(ROOT, str(view))
            self.assertIsNone(view['packet'])

    def test_repeated_copy_cannot_become_the_new_trigger(self):
        with sandbox() as s:
            revoke(s, s.start())
            s.put('c', '供查阅。' + ROOT)
            event = s.sync()
            with self.assertRaises(IntegrityError):
                s.call('inquire', doc_id='c', revision=event['revision'])
