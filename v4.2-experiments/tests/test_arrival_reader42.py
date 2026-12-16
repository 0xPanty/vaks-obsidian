"""A changed paragraph must not silently turn into an unchanged heading."""
from unittest import TestCase

from lab.scenario42 import ROOT, sandbox
from tests.test_initiative42 import A, B, C, combine
from tests.test_draft42 import E, create
from vaks.common import IntegrityError
from vaks.learning import sensitive_text


def inquire(s, doc='c'):
    request = dict(doc_id=doc, revision=s.sync()['revision'])
    return request, s.call('inquire', request)


def propose(s, request, packet):
    turn = dict(packet_sha256=packet['packet_sha256'], action=combine('N1'))
    return s.call('inquire', **request, turns=[turn])


class ArrivalTest(TestCase):
    def test_long_unmodified_prefix_and_tail_are_not_the_change(self):
        with sandbox() as s:
            prefix = '本次展览水墨画区的参展者请遵守秩序。' * 27
            suffix = '此处是参观登记区。' * 44
            s.put('a', A)
            s.put('c', prefix + '\n' + ROOT + '\n' + suffix)
            s.sync()
            text = ROOT.replace('十七', '十五')
            s.put('c', prefix + '\n' + text + '\n' + suffix)
            request, view = inquire(s)
            c = view['request']['materials']['C']
            self.assertEqual(c['text'], text)
            self.assertIn('编辑', c['reading_limit'])
            self.assertNotIn(ROOT, str(view))
            draft = propose(s, request, view)
            ref = draft['evidence']['C']
            self.assertEqual(ref['start'], ref['end'])
            self.assertEqual(ref['start'], 5)
            self.assertEqual(draft['reading_limits']['C'], c['reading_limit'])
            s.put('e', E)
            s.sync()
            packet = s.call('draft-impact', draft=draft)['packet']
            self.assertEqual(packet['premises']['C']['reading_limit'], c['reading_limit'])

    def test_insert_keeps_exact_position_with_new_front_matter(self):
        with sandbox() as s:
            s.put('a', A)
            s.put('c', A + '\n' + B)
            s.sync()
            s.put('c', A + '\n' + C + '\n' + B, title='复习新方法')
            request, view = inquire(s)
            c = view['request']['materials']['C']
            self.assertEqual(c['title_hint'], '复习新方法')
            self.assertEqual(c['text'], C)
            self.assertEqual(propose(s, request, view)['evidence']['C']['start'], 6)

    def test_multiple_changes_need_one_complete_safe_window(self):
        with sandbox() as s:
            s.put('a', A)
            s.put('c', A + '\n中间一行。\n' + B)
            s.sync()
            text = C + '\n中间一行。\n新的例外。'
            s.put('c', text)
            _, view = inquire(s)
            self.assertEqual(view['request']['materials']['C']['text'], text)

    def test_deletion_only_title_only_and_incomplete_edits_do_not_trigger_old_line(self):
        for old, new in [(A + '\n' + B, A), (A, A), (A, A + '\n办公电话 123456789'),
                         (A, A + '\n' + B * 60), (A, A + '\n草稿：下期变更。')]:
            with self.subTest(length=len(new)), sandbox() as s:
                s.put('a', C)
                s.put('c', old)
                s.sync()
                s.put('c', new, title='新版本')
                with self.assertRaises(IntegrityError):
                    inquire(s)

    def test_partial_new_source_marked_even_if_all_old_sources_fit(self):
        with sandbox() as s:
            s.put('a', A)
            s.sync()
            s.put('c', C + '\n' + B * 70)
            _, reply = inquire(s)
            row = reply['request']['materials']['C']
            self.assertEqual(row['text'], C)
            self.assertIn('一段', row['reading_limit'])
            self.assertEqual(reply['strategy'], 'compact')

    def test_iso_day_in_three_readers_and_literal_quote(self):
        with sandbox() as s:
            key = s.start()
            raw = '2026-12-29松湾展览社的北馆普通展板改在十五点停止收件。'
            s.put('memo', raw)
            _, view = inquire(s, 'memo')
            self.assertEqual(view['request']['materials']['C']['text'], raw)
            v = s.call('change-advice', target=key)
            self.assertEqual(v['packet']['change']['text'], raw)
            result = s.call('change-advice', target=key, ticket=v['ticket'],
                            reply=dict(verdict='hold', reason='有新的收件时间。', quote=raw))
            self.assertEqual(result['quote'], raw)
            self.assertFalse(result['usable_now'])
        with sandbox() as s:
            draft = create(s)
            raw = '2026-12-29 ' + E
            s.put('e', raw)
            s.sync()
            p = s.call('draft-impact', draft=draft)['packet']
            self.assertEqual(p['E']['text'], raw)

    def test_only_well_formed_iso_day_exempt_from_long_number_filter(self):
        self.assertFalse(sensitive_text('2024-02-29 局部修订。'))
        for text in ('2025-02-29', '2026-12-291', '2026-12-29-1', '编号 ABC2026-12-29',
                     '2026-12-29 联系方式 12345678', '口令：2026-12-29', '联系 abc@example.net'):
            self.assertTrue(sensitive_text(text))
            with self.subTest(text=text), sandbox() as s:
                s.put('a', A)
                s.sync()
                s.put('c', text)
                with self.assertRaises(IntegrityError):
                    inquire(s)
